"""python -m results            print every headline number and the function behind it
python -m results --list     list the result functions
python -m results --code F   print the source of function F
python -m results F          print the output of function F
"""

from __future__ import annotations

import argparse
import sys
import warnings

import pandas as pd

import results


def main(argv=None) -> int:
    warnings.filterwarnings("ignore")
    pd.set_option("display.width", 160)
    pd.set_option("display.max_columns", 20)
    ap = argparse.ArgumentParser(prog="results", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?", help="one result function to run")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--code", metavar="F")
    a = ap.parse_args(argv)
    if a.list:
        for n in results.names():
            doc = (getattr(results, n).__doc__ or "").strip().splitlines()[0]
            print(f"{n:24s} {doc}")
        return 0
    if a.code:
        results.show_code(a.code)
        return 0
    if a.name:
        print(getattr(results, a.name)())
        return 0
    print(results.scorecard().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
