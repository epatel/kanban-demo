"""`python -m app.run` — start the dev server with uvicorn."""
import argparse

import uvicorn

from . import config


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Doodle Together")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    prefix = config.PATH_PREFIX or ""
    print(f"🎨 Doodle Together → http://{args.host}:{args.port}{prefix}/")
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
