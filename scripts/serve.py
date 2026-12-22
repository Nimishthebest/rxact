"""Run the web page and its API on this machine only (127.0.0.1): there is no authentication yet.

    python scripts/serve.py                 # open http://127.0.0.1:8000 (API test page: /docs)
    python scripts/serve.py --port 8001
    python scripts/serve.py --allow-origin https://my-app.example   # a browser UI hosted elsewhere

A dataset loads on its first question (a few seconds), then answers come from memory.
The host is fixed on purpose: exposing the API (0.0.0.0, a tunnel, a server) waits for an API key
and rate limits, otherwise anyone who finds the URL spends the Anthropic credits in .env.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--allow-origin", action="append", default=[], help="extra browser origin (repeatable)")
    args = parser.parse_args()
    if not (ROOT / "data" / "sample").exists():
        sys.exit("data/sample not found: run scripts/generate_synthetic_data.py first")

    import uvicorn

    from pharmasql.api import create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(create_app(extra_origins=args.allow_origin), host=HOST, port=args.port)


if __name__ == "__main__":
    main()
