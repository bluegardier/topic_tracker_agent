"""`uv run python -m tracker.api [--port 8000]`: sobe a API só em 127.0.0.1 (acesso local)."""

import argparse
import logging

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "google_genai", "langsmith"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    uvicorn.run("tracker.api.app:create_app", factory=True, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
