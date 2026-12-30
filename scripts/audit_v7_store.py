"""Audit: are two stores the same, table by table and value by value?   python scripts/audit_v7_store.py <store> <other store>"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def read(store, name):
    one, many = store / "tables" / f"{name}.parquet", store / "tables" / name
    return pd.read_parquet(one) if one.exists() else pd.concat([pd.read_parquet(f) for f in sorted(many.glob("*.parquet"))], ignore_index=True)


def main(a, b):
    names = lambda s: {p.stem for p in (s / "tables").iterdir()}
    print("only in the first:", sorted(names(a) - names(b)), "| only in the second:", sorted(names(b) - names(a)))
    bad = 0
    for name in sorted(names(a) & names(b)):
        x, y = read(a, name), read(b, name)
        cols = [c for c in x if c in y]
        order = lambda f, cols=cols: f[cols].astype(str).agg("|".join, axis=1).argsort() if len(f) < 50000 else f.sort_values([c for c in ("session_key", "driver_number", "date", "lap_number") if c in f], kind="stable").index
        x, y = (f.loc[f.index[order(f)] if len(f) < 50000 else order(f)].reset_index(drop=True) for f in (x, y))
        differ = {}
        if len(x) == len(y):
            for c in cols:
                p, q = x[c], y[c]
                same = (p.isna() & q.isna()) | (p == q).fillna(False)
                if pd.api.types.is_float_dtype(p) and pd.api.types.is_float_dtype(q):
                    same |= np.isclose(p, q, rtol=0, atol=1e-9)
                if not same.all():
                    differ[c] = int((~same).sum())
        ok = len(x) == len(y) and not differ and set(x) == set(y)
        bad += not ok
        print(f"{name:14} {len(x):>9} {len(y):>9}", "same" if ok else f"DIFFERENT {differ} columns {set(x) ^ set(y)}")
    print(bad, "tables differ")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
