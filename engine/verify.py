"""Compare deterministic outputs while allowing machine-dependent costs."""
import csv
import sys
from pathlib import Path

def outcomes(path):
    with Path(path).open(encoding="utf-8",newline="") as f:
        return [{k:v for k,v in row.items() if not k.endswith("_ms")} for row in csv.DictReader(f)]

def main():
    a,b=map(outcomes,sys.argv[1:3])
    if not a or len(a)!=len(b):
        raise SystemExit("Missing trials or mismatched trial counts")
    for i,(x,y) in enumerate(zip(a,b)):
        if x!=y:
            raise SystemExit(f"Trial {i} differs on {sorted(k for k in x if x[k]!=y.get(k))}")
    print(f"Matched {len(a)} trials excluding timing columns.")

if __name__=="__main__":
    main()

