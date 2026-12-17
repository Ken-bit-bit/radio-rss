#!/usr/bin/env python3
"""Update the filtered Yahoo! News business feed.

The logic and the excluded-publisher list live in update_yahoo.py
(FEEDS["business"]["excluded_sources"]); this wrapper keeps the
existing workflow command working.
"""
import sys

from update_yahoo import main

if __name__ == "__main__":
    sys.exit(main(["business"]))
