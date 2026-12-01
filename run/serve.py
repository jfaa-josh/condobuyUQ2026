"""Starts the local API server (condobuyuq2026.server) on http://127.0.0.1:8000 -- the GUI at /, the API under /api,
interactive API docs at /docs. Local only (binds to 127.0.0.1).

Run with: uv run python run/serve.py            (port 8000)
          uv run python run/serve.py --port 8001
"""

import argparse

import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start the condobuyUQ2026 API server.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run("condobuyuq2026.server:app", host="127.0.0.1", port=args.port)
