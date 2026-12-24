#!/usr/bin/env python3
"""CLI entry point. Read-only calls must not create local bytecode files."""

import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from guidelines.cli import main

    sys.exit(main())
