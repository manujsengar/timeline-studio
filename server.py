#!/usr/bin/env python3
"""Backwards-compatible entrypoint shim (prefer `python3 main.py`)."""

from main import main

if __name__ == "__main__":
    main()
