"""python -m issues.ground_decline {fetch,check,run}"""

import sys

import pandas as pd

from . import analysis, inputs

OUT = __import__("pathlib").Path(__file__).resolve().parent / "out"


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "run"
    if cmd == "fetch":
        inputs.fetch(force="--force" in argv)
        return 0
    if cmd == "check":
        return 0 if inputs.check() else 1
    if cmd == "run":
        if not inputs.check():
            return 1
        OUT.mkdir(exist_ok=True)
        pd.set_option("display.width", 200)
        pd.set_option("display.max_columns", 20)
        for f in analysis.TABLES:
            t = f()
            t.to_csv(OUT / f"{f.__name__}.csv", index=False)
            print(f"\n== {f.__name__}: {(f.__doc__ or '').strip().splitlines()[0]}")
            print(t.to_string())
        print(f"\nwrote {len(analysis.TABLES)} tables to {OUT}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
