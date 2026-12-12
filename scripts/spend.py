"""Show or set the cap on paid model calls (juris.llm.spend). Makes no model calls.

    uv run scripts/spend.py show
    uv run scripts/spend.py set --opening 60.25 --total-cap 95
    uv run scripts/spend.py clear-reserved

``--opening`` is what was spent before the ledger existed; ``--total-cap`` is the most that may
ever be spent, opening included. A paid run also needs its own cap: ``run_experiment.py --max-usd``
or ``JURIS_LLM_MAX_USD``. ``clear-reserved`` drops calls that were cut off and are still counted at
their worst case; check the provider's console first, and run it only when no run is in progress.
"""

import argparse
import sys

from juris.config import get_settings
from juris.llm.spend import SpendLedger


def show(ledger: SpendLedger) -> None:
    s = ledger.state()
    print(f"ledger            {ledger.path}")
    print(f"before the ledger ${s.opening:.2f}")
    print(f"settled calls     ${s.settled:.4f}")
    print(f"reserved          ${s.reserved:.4f}  (in flight, or cut off and not cleared)")
    print(f"total             ${s.total:.4f}")
    if s.total_cap is None:
        print("total cap         not set: paid calls are refused")
    else:
        print(f"total cap         ${s.total_cap:.2f}  (left: ${s.left:.4f})")
    for model, status, calls, usd in ledger.by_model():
        print(f"  {model}: {calls} calls {status}, ${usd:.4f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    sub.add_parser("clear-reserved")
    setter = sub.add_parser("set")
    setter.add_argument("--opening", type=float)
    setter.add_argument("--total-cap", type=float)
    args = ap.parse_args(argv)

    ledger = SpendLedger(get_settings().llm_spend_path)
    if args.command == "set":
        for value in (args.opening, args.total_cap):
            if value is not None and value < 0:
                ap.error("amounts must not be negative")
        if args.opening is not None:
            ledger.set_opening(args.opening)
        if args.total_cap is not None:
            ledger.set_total_cap(args.total_cap)
    elif args.command == "clear-reserved":
        print(f"cleared {ledger.clear_reserved()} reserved calls")
    show(ledger)
    return 0


if __name__ == "__main__":
    sys.exit(main())
