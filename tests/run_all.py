"""Run every check from one command. The mutation harness calls a runner by path.

The suite runs in about a second, so the whole of it is the oracle.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    import pytest

    return pytest.main(["-q", "-p", "no:cacheprovider", os.path.join(ROOT, "tests")])


if __name__ == "__main__":
    raise SystemExit(main())
