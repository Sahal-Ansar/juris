"""The spending cap: no paid call is sent unless its worst case fits both caps."""

import asyncio
import contextlib
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import BaseModel, SecretStr, ValidationError

from juris.baselines.dummy import DummySystem, EchoProvider
from juris.config import (
    DEFAULT_PRICES,
    ModelSpec,
    Settings,
    TokenPrice,
    load_profile,
    resolve_run_config,
)
from juris.eval.juris_eval import load_split
from juris.eval.runner import ExperimentSpec, GatewayFactory, run_experiment
from juris.llm import ChatMessage, LLMGateway, ProviderError, RefusalError, TransientProviderError
from juris.llm.cache import ResponseCache
from juris.llm.cost import cost_usd
from juris.llm.errors import SpendCapReached
from juris.llm.providers import AnthropicProvider, OpenAICompatProvider
from juris.llm.providers.anthropic import THINKING_ALLOWANCE
from juris.llm.spend import SpendGuard, SpendLedger, estimate_prompt_tokens
from juris.llm.types import ProviderRequest, ProviderResponse

MODEL = ModelSpec(provider="paid", name="m")
PRICES = {"m": TokenPrice(input=0.0, output=1_000_000.0)}  # $1 per output token
ASK = [ChatMessage(role="user", content="hello")]


class Answer(BaseModel):
    x: int


class PaidProvider:
    """Costs ``output_tokens`` dollars a call; a canned exception is raised instead."""

    name = "paid"
    paid = True

    def __init__(
        self, output_tokens: int = 1, text: str = "ok", errors: list[BaseException] | None = None
    ) -> None:
        self.output_tokens = output_tokens
        self.text = text
        self.errors = errors or []
        self.calls = 0
        self.stop_reason = "end_turn"
        self.active = self.peak = 0

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self.calls += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0.01)
        finally:
            self.active -= 1
        if self.errors:
            raise self.errors.pop(0)
        return ProviderResponse(
            text=self.text,
            input_tokens=0,
            output_tokens=self.output_tokens,
            stop_reason=self.stop_reason,
        )


@pytest.fixture
def ledger(tmp_path: Path) -> SpendLedger:
    ledger = SpendLedger(tmp_path / "spend.sqlite")
    ledger.set_total_cap(100)
    return ledger


def guarded(
    provider: PaidProvider, ledger: SpendLedger, run_cap: float | None = 50, **kwargs: Any
) -> LLMGateway:
    async def no_sleep(_: float) -> None: ...

    return LLMGateway(
        {"paid": provider},
        prices=PRICES,
        guard=SpendGuard(ledger, PRICES, run_cap),
        sleep=no_sleep,
        **kwargs,
    )


async def ask(gateway: LLMGateway, max_tokens: int = 10, text: str = "hello") -> Any:
    return await gateway.complete(
        [ChatMessage(role="user", content=text)], model=MODEL, max_tokens=max_tokens
    )


async def test_a_paid_call_is_settled_at_its_real_cost(ledger: SpendLedger) -> None:
    gateway = guarded(PaidProvider(output_tokens=3), ledger)
    await ask(gateway)
    state = ledger.state()
    assert (state.settled, state.reserved, state.left) == (3.0, 0.0, 97.0)


@pytest.mark.parametrize("missing", ["guard", "run cap", "total cap", "price"])
async def test_a_paid_call_without_a_cap_is_refused(tmp_path: Path, missing: str) -> None:
    ledger = SpendLedger(tmp_path / "s.sqlite")
    if missing != "total cap":
        ledger.set_total_cap(100)
    prices = {} if missing == "price" else PRICES
    guard = SpendGuard(ledger, prices, None if missing == "run cap" else 50)
    provider = PaidProvider()
    gateway = LLMGateway(
        {"paid": provider}, prices=prices, guard=None if missing == "guard" else guard
    )
    with pytest.raises(SpendCapReached):
        await ask(gateway)
    assert provider.calls == 0 and gateway.spend_refused
    assert ledger.state().total == 0


async def test_the_worst_case_must_fit_before_anything_is_sent(ledger: SpendLedger) -> None:
    provider = PaidProvider(output_tokens=1)
    gateway = guarded(provider, ledger, run_cap=9)
    with pytest.raises(SpendCapReached, match="run cap"):
        await ask(gateway, max_tokens=10)  # could cost $10
    assert provider.calls == 0
    with pytest.raises(SpendCapReached):  # stopped for good, even for a call that would fit
        await ask(gateway, max_tokens=1)
    assert provider.calls == 0


async def test_the_total_cap_holds_across_runs_and_counts_the_opening(ledger: SpendLedger) -> None:
    ledger.set_opening(60)
    ledger.set_opening(61)  # replaces, does not add
    first = guarded(PaidProvider(output_tokens=10), ledger)
    for n in range(3):
        await ask(first, text=str(n))
    provider = PaidProvider()
    second = guarded(provider, SpendLedger(ledger.path))  # another process: its own run cap
    with pytest.raises(SpendCapReached, match="total cap"):
        await ask(second, max_tokens=10)  # 61 + 30 + 10 > 100
    assert provider.calls == 0 and ledger.state().total == 91


async def test_parallel_calls_never_pass_the_cap(ledger: SpendLedger) -> None:
    provider = PaidProvider(output_tokens=10)  # every call costs its worst case
    gateway = guarded(provider, ledger, run_cap=45, max_concurrency=8)
    results = await asyncio.gather(
        *(ask(gateway, text=str(n)) for n in range(20)), return_exceptions=True
    )
    assert provider.calls == 4  # the fifth could reach $50
    assert sum(isinstance(r, SpendCapReached) for r in results) == 16
    assert ledger.state().total == 40


async def test_cheap_calls_wait_for_each_other_instead_of_tripping(ledger: SpendLedger) -> None:
    provider = PaidProvider(output_tokens=1)  # worst case $10, real cost $1
    gateway = guarded(provider, ledger, run_cap=25, max_concurrency=8)
    await asyncio.gather(*(ask(gateway, text=str(n)) for n in range(8)))
    assert provider.calls == 8 and provider.peak <= 2
    assert ledger.state().total == 8


def test_reserving_is_atomic_across_threads(ledger: SpendLedger) -> None:
    granted: list[int] = []

    def work() -> None:
        own = SpendLedger(ledger.path)
        for _ in range(10):
            row, _why = own.reserve("r", "m", 1.0, run_cap=30)
            if row is not None:
                granted.append(row)

    threads = [threading.Thread(target=work) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(granted) == 30 and ledger.run_total("r") == 30


async def test_failures_that_cannot_be_billed_are_released(ledger: SpendLedger) -> None:
    provider = PaidProvider(
        errors=[TransientProviderError("rate limited"), ProviderError("bad request")]
    )
    with pytest.raises(ProviderError):
        await ask(guarded(provider, ledger))
    assert provider.calls == 2 and ledger.state().total == 0


async def test_failures_that_may_be_billed_stay_counted(ledger: SpendLedger) -> None:
    provider = PaidProvider(errors=[TransientProviderError("cut off", billed=True)])
    gateway = guarded(provider, ledger)
    await ask(gateway)  # the retry answers
    state = ledger.state()
    assert (state.reserved, state.settled) == (10.0, 1.0)
    assert ledger.clear_reserved() == 1 and ledger.state().total == 1


async def test_a_cancelled_call_stays_counted(ledger: SpendLedger) -> None:
    task = asyncio.create_task(ask(guarded(PaidProvider(), ledger)))
    await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert ledger.state().reserved == 10


async def test_refusals_and_repairs_are_counted(ledger: SpendLedger) -> None:
    refusing = PaidProvider()
    refusing.stop_reason = "refusal"
    with pytest.raises(RefusalError):
        await ask(guarded(refusing, ledger))
    assert ledger.state().settled == 1
    bad = guarded(PaidProvider(text="not json"), ledger)
    with pytest.raises(Exception, match="invalid after one repair"):
        await bad.complete(ASK, model=MODEL, response_model=Answer, max_tokens=10)
    assert ledger.state().settled == 3  # the answer and its repair


async def test_cache_hits_need_no_cap(tmp_path: Path, ledger: SpendLedger) -> None:
    cache = ResponseCache(tmp_path / "c.sqlite")
    await ask(guarded(PaidProvider(), ledger, cache=cache))
    provider = PaidProvider()
    result = await ask(LLMGateway({"paid": provider}, prices=PRICES, cache=cache))
    assert result.cached and provider.calls == 0 and ledger.state().total == 1


def test_which_providers_are_paid() -> None:
    key = SecretStr("k")
    assert AnthropicProvider(key).paid
    assert OpenAICompatProvider(key).paid
    assert OpenAICompatProvider(key, "https://api.example.com/v1").paid
    assert OpenAICompatProvider(key, "http://localhost.example.com/v1").paid
    for local in ("http://localhost:11434/v1", "http://127.0.0.1:8000/v1", "http://[::1]:1/v1"):
        assert not OpenAICompatProvider(key, local).paid


def test_the_worst_case_includes_thinking_and_the_prompt() -> None:
    request = ProviderRequest(
        model=ModelSpec(), messages=tuple(ASK), system="s" * 1000, max_tokens=3000
    )
    assert AnthropicProvider(None).max_output_tokens(request) == 3000 + THINKING_ALLOWANCE
    assert estimate_prompt_tokens(request) == (1000 + 5) // 2 + 500


async def test_real_gateways_are_guarded(tmp_path: Path) -> None:
    """Built from settings, with no cap set: refused before the client is even created."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        ANTHROPIC_API_KEY=SecretStr("not-a-key"),
        data_dir=tmp_path,
        llm_cache="off",
    )
    for gateway in (LLMGateway.from_settings(settings), GatewayFactory.from_settings(settings)()):
        with pytest.raises(SpendCapReached, match="JURIS_LLM_MAX_USD"):
            await gateway.complete(ASK, model=ModelSpec())
        provider = gateway._providers["anthropic"]
        assert isinstance(provider, AnthropicProvider) and provider._client is None


def _error_after(started: bool, make: Callable[[], Exception]) -> Any:
    class Stream:
        async def __aenter__(self) -> Any:
            if not started:
                raise make()

            async def get_final_message() -> Any:
                raise make()

            return SimpleNamespace(get_final_message=get_final_message)

        async def __aexit__(self, *_: object) -> None: ...

    return SimpleNamespace(messages=SimpleNamespace(stream=lambda **_: Stream()))


@pytest.mark.parametrize("started", [False, True])
async def test_anthropic_marks_errors_after_the_answer_started(started: bool) -> None:
    http = httpx2.Request("POST", "https://api.anthropic.com")
    provider = AnthropicProvider(SecretStr("k"))
    request = ProviderRequest(model=ModelSpec(), messages=tuple(ASK))
    cases: list[Callable[[], Exception]] = [
        lambda: anthropic.APIConnectionError(request=http),
        lambda: anthropic.InternalServerError(
            "x", response=httpx2.Response(500, request=http), body=None
        ),
        lambda: anthropic.RateLimitError(
            "x", response=httpx2.Response(429, request=http), body=None
        ),
        lambda: anthropic.BadRequestError(
            "x", response=httpx2.Response(400, request=http), body=None
        ),
    ]
    for make in cases:
        provider._client = _error_after(started, make)
        with pytest.raises((TransientProviderError, ProviderError)) as caught:
            await provider.complete(request)
        assert caught.value.billed is started
    # No answer before the timeout does not mean no work was done.
    provider._client = _error_after(started, lambda: anthropic.APITimeoutError(request=http))
    with pytest.raises(TransientProviderError) as timeout:
        await provider.complete(request)
    assert timeout.value.billed


def test_long_prompts_pay_the_long_price() -> None:
    haiku = {"h": DEFAULT_PRICES["claude-haiku-5-5"]}
    assert cost_usd("h", 100_000, 1_000_000, haiku) == pytest.approx(0.01 + 0.5)
    assert cost_usd("h", 100_001, 1_000_000, haiku) == pytest.approx(0.0500005 + 2.5)
    with pytest.raises(ValidationError, match="go together"):
        TokenPrice(input=1, output=1, long_above=5)


def test_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JURIS_LLM_MAX_USD", "")
    blank = Settings(_env_file=None, data_dir=tmp_path)  # type: ignore[call-arg]
    assert blank.llm_max_usd is None
    assert blank.llm_spend_path == tmp_path / "cache" / "spend.sqlite"
    monkeypatch.setenv("JURIS_LLM_MAX_USD", "2.5")
    assert Settings(_env_file=None).llm_max_usd == 2.5  # type: ignore[call-arg]


class PaidEcho(EchoProvider):
    paid = True

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self.calls += 1
        answer = await super().complete(request)
        return answer.model_copy(update={"input_tokens": 0, "output_tokens": 1})


class Swallowing(DummySystem):
    """Carries on when a call fails, as a fallback path in an agent might."""

    async def run(self, ctx: Any) -> None:
        with contextlib.suppress(SpendCapReached):
            await super().run(ctx)


@pytest.mark.parametrize("system", [DummySystem, Swallowing])
async def test_an_experiment_stops_at_the_cap_and_resumes(
    tmp_path: Path, system: type[DummySystem]
) -> None:
    items = load_split("dev")[:3]
    config = resolve_run_config(
        Settings(_env_file=None),  # type: ignore[call-arg]
        load_profile("dummy"),
    )
    spec = ExperimentSpec("e", "dummy", "dummy", "dev", tuple(i.id for i in items), (0,))
    specs = (config.models.default, *config.models.roles.values())
    prices = {m.name: TokenPrice(input=0, output=0.001) for m in specs}
    ledger = SpendLedger(tmp_path / "spend.sqlite")
    ledger.set_total_cap(100)
    echo = PaidEcho()
    cache = ResponseCache(tmp_path / "c.sqlite")

    async def go(cap: float) -> Any:
        factory = GatewayFactory(
            {"dummy": echo}, prices=prices, cache=cache, guard=SpendGuard(ledger, prices, cap)
        )
        return await run_experiment(
            spec,
            items,
            config,
            system=system(),
            gateways=factory,
            results_dir=tmp_path / "out",
            concurrency=1,
        )

    stopped = await go(1e-12)  # nothing fits
    assert stopped.stopped is not None and echo.calls == 0
    assert [o.status for o in stopped.outcomes] == ["stopped"] * 3
    out = tmp_path / "out"
    assert not list(out.glob("e/runs/*/scores.json"))
    assert not (out / "results.csv").exists() and not (out / "e" / "summary.json").exists()

    resumed = await go(50)
    assert resumed.stopped is None and echo.calls == 3
    assert [o.status for o in resumed.outcomes] == ["completed"] * 3
    assert (out / "results.csv").exists()
