#!/usr/bin/env python3
"""Update only the Yahoo domestic filtered feed (see update_yahoo.py)."""
import sys

from update_yahoo import main

if __name__ == "__main__":
    sys.exit(main(["domestic"]))
