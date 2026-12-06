"""Entry point: ``python -m guesstimer --config config.json``."""

import argparse
import secrets
import sys

import uvicorn

from guesstimer.config import ConfigError, load_config
from guesstimer.pictures import PictureError, load_pictures
from guesstimer.server import create_app


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="guesstimer", description="Run the GuessTimer server.")
    parser.add_argument("--config", default="config.json", help="path to config.json")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        pictures = load_pictures(config.pictures_dir, config.year_min, config.year_max)
    except (ConfigError, PictureError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    host_key = config.host_key or secrets.token_urlsafe(12)
    shown_host = "localhost" if config.bind_host in ("127.0.0.1", "0.0.0.0", "::") else config.bind_host
    base_url = f"http://{shown_host}:{config.port}"

    print(
        "\n"
        "  GuessTimer is starting\n"
        f"  Pictures   : {len(pictures)} loaded from {config.pictures_dir}\n"
        f"  Player URL : {base_url}/\n"
        f"  Host URL   : {base_url}/host#key={host_key}\n"
        "  (Keep the host URL to yourself - it controls the game.)\n",
        flush=True,
    )

    uvicorn.run(create_app(config, host_key, pictures),host=config.bind_host, port=config.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
