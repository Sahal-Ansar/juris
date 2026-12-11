"""Typed, layered configuration.

Two layers:

- ``Settings``: machine and secret settings from the environment and ``.env``
  (database, provider keys, paths, cache mode) plus default models and budget.
- ``PipelineProfile``: a named YAML file in ``configs/pipeline/`` describing one
  system configuration (IDEA_final §5): which stages run and with what parameters.
  It may override the default models and budget.

``resolve_run_config`` merges both into a ``RunConfig`` that holds no secrets and
is what goes into the run manifest (PLAN 0.5).
"""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self
from urllib.parse import quote

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPELINE_CONFIGS_DIR = REPO_ROOT / "configs" / "pipeline"


def main_checkout(repo_root: Path = REPO_ROOT) -> Path:
    """The main checkout when ``repo_root`` is a git worktree (its ``.git`` is a file saying
    ``gitdir: <main>/.git/worktrees/<name>``), else ``repo_root`` itself."""
    git = repo_root / ".git"
    if git.is_file():
        text = git.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            gitdir = Path(text.removeprefix("gitdir:").strip())
            if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                return gitdir.parent.parent.parent
    return repo_root


def env_files(repo_root: Path = REPO_ROOT) -> tuple[Path, ...]:
    """``.env`` files to read, lowest priority first: the main checkout's (shared by every
    worktree), then the worktree's own, which overrides it. Missing files are skipped."""
    main = main_checkout(repo_root)
    return (main / ".env", repo_root / ".env") if main != repo_root else (repo_root / ".env",)


class Role(StrEnum):
    """Every LLM-backed role; each can get its own model."""

    ISSUE_FRAMER = "issue_framer"
    RESEARCHER = "researcher"
    COUNSEL = "counsel"
    PRECEDENT_ANALYST = "precedent_analyst"
    VERIFIER = "verifier"
    CROSS_EXAMINER = "cross_examiner"
    JUROR = "juror"
    JUDGE = "judge"
    BASELINE = "baseline"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ModelSpec(_Strict):
    provider: str = "anthropic"
    name: str = "claude-opus-5-5"
    # Thinking depth / token spend on Claude models that support it. Opus 5.5
    # defaults to "medium" when unset, so set it explicitly (D-006).
    effort: Effort | None = "high"


class ModelsConfig(_Strict):
    """A default model plus optional per-role overrides."""

    default: ModelSpec = ModelSpec()
    roles: dict[Role, ModelSpec] = Field(default_factory=dict)

    def for_role(self, role: Role) -> ModelSpec:
        return self.roles.get(role, self.default)


class BudgetConfig(_Strict):
    """Per-case limits; ``None`` means unlimited."""

    max_tokens_per_case: int | None = Field(default=None, gt=0)
    max_usd_per_case: float | None = Field(default=None, gt=0)


class TokenPrice(_Strict):
    """USD per million tokens. A prompt over ``long_above`` tokens pays the long prices."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)
    long_above: int | None = Field(default=None, gt=0)
    long_input: float | None = Field(default=None, ge=0)
    long_output: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _long_prices_together(self) -> Self:
        if len({v is None for v in (self.long_above, self.long_input, self.long_output)}) > 1:
            raise ValueError("long_above, long_input and long_output go together")
        return self


# Anthropic first-party list prices (per MTok), checked 2026-09-25.
DEFAULT_PRICES: dict[str, TokenPrice] = {
    "claude-opus-5-5": TokenPrice(input=4.0, output=20.0),
    "claude-opus-5": TokenPrice(input=5.0, output=25.0),
    "claude-sonnet-5": TokenPrice(input=2.0, output=10.0),
    "claude-haiku-4-5": TokenPrice(input=1.0, output=5.0),
    # Added 2026-11-25, from Anthropic's model reference; not checked against a bill.
    "claude-haiku-5-5": TokenPrice(
        input=0.1, output=0.5, long_above=100_000, long_input=0.5, long_output=2.5
    ),
}

CacheMode = Literal["read_write", "read_only", "off"]
StageMode = Literal["on", "off", "passthrough"]


class StagesConfig(_Strict):
    """Pipeline stages S0-S10 (IDEA_final §6). Used by ``kind: juris`` profiles."""

    s0_issue_framing: StageMode = "on"
    s1_research: StageMode = "on"
    s2_opening: StageMode = "on"
    s3_precedent: StageMode = "on"
    s4_verify: StageMode = "on"
    s5_rebuttal: StageMode = "on"
    s6_cross_exam: StageMode = "on"
    s7_verify: StageMode = "on"
    s8_jury: StageMode = "on"
    s9_judge: StageMode = "on"
    s10_final_verify: StageMode = "on"


class DeliberationParams(_Strict):
    """Defaults from IDEA_final §6.2."""

    max_issues: int = Field(default=4, ge=1)
    positions_per_issue: int = Field(default=2, ge=2, le=3)
    evidence_per_issue_min: int = Field(default=10, ge=1)
    evidence_per_issue_max: int = Field(default=25, ge=1)
    rebuttal_rounds: int = Field(default=1, ge=0, le=2)
    extra_searches_per_counsel: int = Field(default=3, ge=0)
    jurors: int = Field(default=3, ge=1)
    # Counsel's evidence list cut to this many characters (S2, S5) for a small-context model;
    # None shows the whole pool (D-052: 28,000 on the local 7B).
    max_evidence_chars: int | None = Field(default=None, gt=0)
    # The no_opponent ablation (PLAN 7.12): one counsel per issue, for the first position (A/B
    # labels are seeded at random, D-050), and no rebuttal.
    single_counsel: bool = False
    # The revision made after the main comparison (docs/eval/revision.md). All off in the frozen
    # profiles (juris_full and the ablations), which behave as they did at the freeze.
    # S6: counsel may narrow a claim instead of conceding it, and a conceded objection makes a
    # claim fall only if it attacks the claim's support or the claim has no verified citation.
    narrow_concessions: bool = False
    # S9 and S10: the final answer in plain words: no claim, objection or question labels, one
    # line for unverified treatment, the assumptions not repeated as limitations.
    plain_answer: bool = False
    # S9: a second call reviews the Judge's draft and, if it finds problems, a third revises it.
    judge_review: bool = False
    # S10: a sentence whose citations fail or only partly support it is rewritten once by the
    # Judge and checked again; one that still fails is removed. Nothing is flagged or patched.
    final_repair: bool = False

    @model_validator(mode="after")
    def _evidence_range(self) -> Self:
        if self.evidence_per_issue_min > self.evidence_per_issue_max:
            raise ValueError("evidence_per_issue_min must be <= evidence_per_issue_max")
        if self.judge_review and not self.plain_answer:
            raise ValueError("judge_review needs plain_answer (its prompts are the plain ones)")
        return self


class BaselineParams(_Strict):
    """Knobs of the single-agent baselines B1 and B2 (PLAN 6.3, 6.4); ``kind: b1``/``b2``."""

    queries: Literal["llm", "question"] = "llm"  # "llm": one call writes the search queries
    max_queries: int = Field(default=5, ge=1)
    evidence_k: int = Field(default=20, ge=1)  # chunks put in the prompt
    rerank: bool = False  # D-037: no consistent gain, so off by default
    repair_quotes: bool = False  # one call to fix quotes that are not in their chunk
    # B2 only (PLAN 6.4): draft -> (critique -> revise) rounds, the first critique also writing
    # follow-up queries for a second search. Ignored by B1.
    max_rounds: int = Field(default=2, ge=0)  # critique-revise rounds at most
    target_tokens: int | None = Field(default=None, gt=0)  # no new round once spent (estimate)
    follow_up_queries: int = Field(default=3, ge=0)  # second search; 0 turns it off
    follow_up_k: int = Field(default=8, ge=0)  # new chunks the second search may add
    revise_evidence_k: int = Field(default=14, ge=1)  # chunks shown to critique and revise


ProfileKind = Literal["juris", "b0", "b1", "b2", "dummy"]  # dummy: tests the runner (PLAN 5.5)


class PipelineProfile(_Strict):
    """One named system configuration, loaded from ``configs/pipeline/<name>.yaml``."""

    name: str
    description: str = ""
    kind: ProfileKind
    seed: int = 0
    models: ModelsConfig | None = None
    budget: BudgetConfig | None = None
    stages: StagesConfig = StagesConfig()
    params: DeliberationParams = DeliberationParams()
    baseline: BaselineParams = BaselineParams()


class Settings(BaseSettings):
    """Environment settings. Secrets come only from env or ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="JURIS_",
        env_file=env_files(),  # main checkout's .env, then this worktree's (D-042)
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        populate_by_name=True,
    )

    # Database: shares its variables with docker-compose.yml.
    postgres_host: str = Field(default="127.0.0.1", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, validation_alias="POSTGRES_PORT")
    postgres_user: str = Field(default="juris", validation_alias="POSTGRES_USER")
    postgres_password: SecretStr = Field(
        default=SecretStr("juris"), validation_alias="POSTGRES_PASSWORD"
    )
    postgres_db: str = Field(default="juris", validation_alias="POSTGRES_DB")

    # Provider keys.
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    # Any OpenAI-compatible endpoint (OpenAI, a local server, a gateway).
    openai_base_url: str | None = Field(default=None, validation_alias="OPENAI_BASE_URL")

    # Defaults that profiles may override.
    models: ModelsConfig = ModelsConfig()
    budget: BudgetConfig = BudgetConfig()

    # LLM gateway flags.
    llm_cache: CacheMode = "read_write"
    llm_max_concurrency: int = Field(default=4, ge=1)
    llm_max_retries: int = Field(default=5, ge=0)
    llm_prices: dict[str, TokenPrice] = Field(default_factory=lambda: dict(DEFAULT_PRICES))
    # The most one run of a script (or one API run) may spend on paid models. Unset: paid calls
    # are refused. The total cap over all runs is in the ledger (scripts/spend.py).
    llm_max_usd: float | None = Field(default=None, gt=0)

    # Paths. data_dir can live outside the repo (JURIS_DATA_DIR); runs_dir, llm_cache_path
    # and llm_spend_path follow it unless set explicitly.
    data_dir: Path = REPO_ROOT / "data"
    runs_dir: Path = Field(default=None, validate_default=False)  # type: ignore[assignment]
    llm_cache_path: Path = Field(default=None, validate_default=False)  # type: ignore[assignment]
    llm_spend_path: Path = Field(default=None, validate_default=False)  # type: ignore[assignment]
    pipeline_configs_dir: Path = PIPELINE_CONFIGS_DIR

    # REST API (PLAN 9.1-9.3): origins the browser may call from, runs executed at once, the
    # seconds of quiet after which the event stream sends a keep-alive comment; live (Postgres,
    # the real pipeline) or mock (the 2.4 fixtures), and how much faster mock runs replay.
    api_cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    api_concurrency: int = Field(default=1, ge=1)
    api_sse_ping_seconds: float = Field(default=15.0, gt=0)  # keep-alive on a quiet stream
    api_mode: Literal["live", "mock"] = "live"
    api_mock_speed: float = Field(default=10.0, gt=0)

    @model_validator(mode="after")
    def _derived_paths(self) -> Self:
        if self.runs_dir is None:
            self.runs_dir = self.data_dir / "runs"
        if self.llm_cache_path is None:
            self.llm_cache_path = self.data_dir / "cache" / "llm.sqlite"
        if self.llm_spend_path is None:
            self.llm_spend_path = self.data_dir / "cache" / "spend.sqlite"
        return self

    @field_validator(
        "anthropic_api_key", "openai_api_key", "openai_base_url", "llm_max_usd", mode="before"
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        """``ANTHROPIC_API_KEY=`` in .env means no key, not an empty one."""
        return None if isinstance(value, str) and not value.strip() else value

    def database_url(self, driver: str | None = "psycopg") -> str:
        """SQLAlchemy URL (``postgresql+psycopg://``), or a libpq URI if ``driver`` is None."""
        scheme = f"postgresql+{driver}" if driver else "postgresql"
        user = quote(self.postgres_user, safe="")
        password = quote(self.postgres_password.get_secret_value(), safe="")
        return (
            f"{scheme}://{user}:{password}@{self.postgres_host}:{self.postgres_port}"
            f"/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_profile(
    name_or_path: str | Path, configs_dir: Path = PIPELINE_CONFIGS_DIR
) -> PipelineProfile:
    """Load a profile by name (``juris_full``) or by path to a YAML file."""
    path = Path(name_or_path)
    if path.suffix not in {".yaml", ".yml"}:
        path = configs_dir / f"{name_or_path}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return PipelineProfile.model_validate(data)


class RunConfig(_Strict):
    """Fully resolved, secret-free configuration for one run."""

    profile: PipelineProfile
    models: ModelsConfig
    budget: BudgetConfig
    llm_cache: CacheMode
    llm_max_concurrency: int

    def model_for(self, role: Role) -> ModelSpec:
        return self.models.for_role(role)


def resolve_run_config(settings: Settings, profile: PipelineProfile) -> RunConfig:
    """Profile values win over settings defaults; ``models`` and ``budget`` replace wholesale."""
    return RunConfig(
        profile=profile,
        models=profile.models or settings.models,
        budget=profile.budget or settings.budget,
        llm_cache=settings.llm_cache,
        llm_max_concurrency=settings.llm_max_concurrency,
    )
