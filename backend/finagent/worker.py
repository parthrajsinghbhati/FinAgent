"""Process pending and interrupted U.S. research investigations."""

import argparse
import logging
from threading import Event


def run_investigation_worker(stop: Event, *, once: bool = False) -> int:
    from finagent.investigations import process_pending

    while not stop.is_set():
        try:
            process_pending()
        except Exception as exc:
            logging.warning("Investigation queue unavailable (%s)", type(exc).__name__)
            if once:
                return 1
        if once:
            break
        stop.wait(2)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--investigations", action="store_true", help="Run the investigation queue worker.")
    parser.add_argument("--once", action="store_true", help="Process one investigation queue pass.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    return run_investigation_worker(Event(), once=args.once)


if __name__ == "__main__":
    raise SystemExit(main())
