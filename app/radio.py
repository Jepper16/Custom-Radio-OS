#!/usr/bin/env python3
"""Radio OS – start de volledig-scherm radio-app."""

import argparse
import logging
import logging.handlers
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def setup_logging():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    path = os.path.join(base, "radio-os")
    handlers = [logging.StreamHandler()]
    try:
        os.makedirs(path, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            os.path.join(path, "radio.log"), maxBytes=512 * 1024, backupCount=2))
    except OSError:
        pass
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")


def main():
    ap = argparse.ArgumentParser(description="Radio OS")
    ap.add_argument("--windowed", action="store_true", help="in een venster draaien (om te testen)")
    ap.add_argument("--size", default="1024x600", help="venstergrootte bij --windowed")
    args = ap.parse_args()
    setup_logging()
    from radio_os.ui import App
    size = tuple(int(x) for x in args.size.lower().split("x"))
    App(windowed=args.windowed, size=size).run()


if __name__ == "__main__":
    main()
