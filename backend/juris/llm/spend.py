"""A hard cap on money spent with paid providers.

Every live call to a paid provider must fit two limits before it is sent:

- the **total cap**, kept in the ledger itself (``scripts/spend.py set --total-cap``), so it holds
  for every script, session and worktree that shares the data directory;
- the **run cap** (``JURIS_LLM_MAX_USD`` or ``run_experiment.py --max-usd``): what this one run of
  a script, or one API run, may spend.

Both are required: with either missing, a paid call is refused. Cache hits and local models cost
nothing and are never checked.

A call first *reserves* its worst case (its prompt, plus every output token it is allowed) and is
*settled* at the real cost when the response arrives, so parallel calls cannot overshoot together.
A call that failed before the provider started answering is released. One that failed later, or
whose process died, may have been billed, so it stays counted at its worst case until
``scripts/spend.py clear-reserved`` removes it (check the console first). The prompt is estimated
at 2 bytes per token, on the high side for English, so an overshoot is at most what that misses.
"""

import asyncio
import sqlite3
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from juris.config import Settings, TokenPrice
from juris.llm.cost import cost_usd
from juris.llm.errors import SpendCapReached
from juris.llm.types import ProviderRequest

BYTES_PER_TOKEN = 2
PROMPT_OVERHEAD_TOKENS = 500
_WAIT_SECONDS = 0.1


@dataclass(frozen=True)
class SpendState:
    opening: float
    settled: float
    reserved: float
    total_cap: float | None

    @property
    def total(self) -> float:
        return self.opening + self.settled + self.reserved

    @property
    def left(self) -> float | None:
        return None if self.total_cap is None else max(0.0, self.total_cap - self.total)


class SpendLedger:
    """SQLite, one connection per operation: safe across threads and processes."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """A transaction that holds the write lock from the start, so check and reserve are one."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS spend ("
                " id INTEGER PRIMARY KEY,"
                " at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                " run TEXT NOT NULL,"
                " model TEXT NOT NULL,"
                " status TEXT NOT NULL CHECK (status IN ('opening', 'reserved', 'settled')),"
                " usd REAL NOT NULL CHECK (usd >= 0))"
            )
            conn.execute("CREATE TABLE IF NOT EXISTS caps (name TEXT PRIMARY KEY, usd REAL)")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def state(self) -> SpendState:
        with self._write() as conn:
            return self._state(conn)

    @staticmethod
    def _state(conn: sqlite3.Connection) -> SpendState:
        sums = dict(conn.execute("SELECT status, SUM(usd) FROM spend GROUP BY status").fetchall())
        cap = conn.execute("SELECT usd FROM caps WHERE name = 'total'").fetchone()
        return SpendState(
            opening=sums.get("opening", 0.0),
            settled=sums.get("settled", 0.0),
            reserved=sums.get("reserved", 0.0),
            total_cap=cap[0] if cap else None,
        )

    def run_total(self, run: str) -> float:
        with self._write() as conn:
            return self._run_total(conn, run)

    @staticmethod
    def _run_total(conn: sqlite3.Connection, run: str) -> float:
        row = conn.execute("SELECT SUM(usd) FROM spend WHERE run = ?", (run,)).fetchone()
        return float(row[0] or 0.0)

    def by_model(self) -> list[tuple[str, str, int, float]]:
        with self._write() as conn:
            return conn.execute(
                "SELECT model, status, COUNT(*), SUM(usd) FROM spend"
                " WHERE status != 'opening' GROUP BY model, status ORDER BY model, status"
            ).fetchall()

    def set_opening(self, usd: float) -> None:
        """What was spent before this ledger existed (replaces an earlier value)."""
        with self._write() as conn:
            conn.execute("DELETE FROM spend WHERE status = 'opening'")
            conn.execute(
                "INSERT INTO spend (run, model, status, usd) VALUES ('', '', 'opening', ?)", (usd,)
            )

    def set_total_cap(self, usd: float) -> None:
        with self._write() as conn:
            conn.execute("INSERT OR REPLACE INTO caps (name, usd) VALUES ('total', ?)", (usd,))

    def clear_reserved(self) -> int:
        with self._write() as conn:
            return conn.execute("DELETE FROM spend WHERE status = 'reserved'").rowcount

    def reserve(
        self, run: str, model: str, usd: float, run_cap: float, waiting_on: float = 0.0
    ) -> tuple[int | None, str | None]:
        """(row id, None) when ``usd`` fits both caps. Otherwise (None, why), or (None, None) when
        it would fit once ``waiting_on`` (the caller's own calls in flight) is settled at 0."""
        with self._write() as conn:
            state = self._state(conn)
            if state.total_cap is None:
                return None, "no total cap is set (scripts/spend.py set --total-cap USD)"
            used = self._run_total(conn, run)
            for name, spent, cap in (
                ("total", state.total, state.total_cap),
                ("run", used, run_cap),
            ):
                if spent + usd > cap:
                    if spent - waiting_on + usd <= cap:
                        return None, None
                    return None, (
                        f"{name} cap ${cap:.4f}: ${spent:.4f} spent or reserved, "
                        f"and the next call could cost ${usd:.4f}"
                    )
            row = conn.execute(
                "INSERT INTO spend (run, model, status, usd) VALUES (?, ?, 'reserved', ?)",
                (run, model, usd),
            ).lastrowid
            return row, None

    def settle(self, row: int, usd: float) -> None:
        with self._write() as conn:
            conn.execute("UPDATE spend SET status = 'settled', usd = ? WHERE id = ?", (usd, row))

    def release(self, row: int) -> None:
        with self._write() as conn:
            conn.execute("DELETE FROM spend WHERE id = ?", (row,))


@dataclass
class SpendGuard:
    """The caps as one run sees them. Shared by every gateway of that run, in one event loop."""

    ledger: SpendLedger
    prices: Mapping[str, TokenPrice]
    run_cap: float | None
    run: str = field(default_factory=lambda: uuid.uuid4().hex)
    tripped: str | None = None  # why the run was stopped; nothing paid is sent after that
    _in_flight: dict[int, float] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: Settings) -> "SpendGuard":
        return cls(SpendLedger(settings.llm_spend_path), settings.llm_prices, settings.llm_max_usd)

    async def reserve(self, request: ProviderRequest, max_output_tokens: int) -> int:
        worst = cost_usd(
            request.model.name, estimate_prompt_tokens(request), max_output_tokens, self.prices
        )
        while True:
            if self.tripped is None and worst is None:
                self.tripped = f"{request.model.name} has no price, so it cannot be capped"
            if self.tripped is None and self.run_cap is None:
                self.tripped = "no run cap is set (JURIS_LLM_MAX_USD, or --max-usd)"
            if self.tripped is not None:
                raise SpendCapReached(self.tripped)
            assert worst is not None and self.run_cap is not None
            row, why = self.ledger.reserve(
                self.run,
                request.model.name,
                worst,
                self.run_cap,
                waiting_on=sum(self._in_flight.values()),
            )
            if row is not None:
                self._in_flight[row] = worst
                return row
            if why is None:  # our own calls in flight hold more than they will cost
                await asyncio.sleep(_WAIT_SECONDS)
                continue
            self.tripped = why

    def settle(self, row: int, request: ProviderRequest, input_tokens: int, output: int) -> None:
        usd = cost_usd(request.model.name, input_tokens, output, self.prices)
        assert usd is not None  # reserve() refuses unpriced models
        self.ledger.settle(row, usd)
        self._in_flight.pop(row, None)

    def failed(self, row: int, *, billed: bool) -> None:
        """``billed``: the provider may charge for the failed call, so it stays counted."""
        if not billed:
            self.ledger.release(row)
        self._in_flight.pop(row, None)

    def spent(self) -> float:
        return self.ledger.run_total(self.run)


def estimate_prompt_tokens(request: ProviderRequest) -> int:
    text = (request.system or "") + "".join(m.content for m in request.messages)
    if request.json_schema is not None:
        text += str(request.json_schema)
    return len(text.encode("utf-8")) // BYTES_PER_TOKEN + PROMPT_OVERHEAD_TOKENS
