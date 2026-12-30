"""Klaten Favorite Basket — sandbox handoff for the bind receipt.

The offline grader expects one artifact: PREDICTED.json in the output
folder. That file is the signed bind receipt proving which predicted.gg
agent this repository belongs to, so the entrypoint forwards it
unchanged from the bot directory to the output directory. Trading logic
lives in bot.py and never runs inside the sandbox.
"""

import os
import shutil
import sys
from pathlib import Path

RECEIPT_NAME = "PREDICTED.json"


def deliver_receipt() -> int:
    """Copy the bind receipt into place; return a process exit code."""
    source_dir = Path(os.getenv("MAKEFUN_BOT_DIR") or "/bot")
    target_dir = Path(os.getenv("MAKEFUN_OUTPUT_DIR") or "/output")
    origin = source_dir / RECEIPT_NAME
    destination = target_dir / RECEIPT_NAME
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, destination)
    except OSError as problem:
        sys.stderr.write(f"could not deliver bind receipt: {problem}\n")
        return 1
    sys.stdout.write(f"bind receipt delivered to {destination}\n")
    return 0


if __name__ == "__main__":
    sys.exit(deliver_receipt())
