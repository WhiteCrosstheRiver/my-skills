"""RC demo adapter. Launch with run_job.py from a disposable example project root."""
from decimal import Decimal, localcontext
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "F-001"
sys.path.insert(0, str(SOURCE))
from candidate import voltage


def grid():
    got = voltage("0")
    yield dict(id="start", value=got, passed=Decimal(got) == 5)
    for key, t in [("negative", "-1"), ("off-grid", "0.03")]:
        try:
            voltage(t)
        except ValueError:
            yield dict(id=key, input=t, passed=True)
        else:
            yield dict(id=key, input=t, passed=False)


def accuracy():
    from reference import reference
    spec = json.loads((SOURCE / "contract.json").read_text(encoding="utf8"))
    with localcontext() as ctx:
        ctx.prec = 100
        for sample in spec["cases"]:
            a, b = reference(sample["t"]), voltage(sample["t"])
            diff = abs(Decimal(b) - Decimal(a))
            bound = Decimal(spec["atol"]) + Decimal(spec["rtol"]) * abs(Decimal(a))
            yield dict(id=sample["id"], input=sample["t"], unit=spec["unit"],
                       reference=a, actual=b, error=str(diff),
                       limit=str(bound), passed=diff <= bound)


if __name__ == "__main__":
    run = json.loads(os.environ["ENGINEERING_RUN"])
    name = run["name"]
    path = HERE / (name + ".json")
    rows = list({"grid": grid, "accuracy": accuracy}[name]())
    receipt = dict(fingerprint=os.environ["ENGKIT_CHECK"], run_id=run["run_id"], rows=rows)
    # Use a fresh copy or archive prior output first. Never replace an earlier artifact.
    with path.open("x", encoding="utf8") as out:
        json.dump(receipt, out, ensure_ascii=False, indent=2)
    sys.exit(0 if rows and all(row["passed"] for row in rows) else 1)
