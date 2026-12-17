#!/usr/bin/env python3
"""Update the filtered Yahoo! News world feed.

The logic and the excluded-publisher list live in update_yahoo.py
(FEEDS["world"]["excluded_sources"]).
"""
import sys

from update_yahoo import main

if __name__ == "__main__":
    sys.exit(main(["world"]))
