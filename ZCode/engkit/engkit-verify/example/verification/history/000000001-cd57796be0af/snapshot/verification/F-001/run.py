"""Regenerate the demo's observations after reviewing the two local implementations."""
import hashlib
import json
import os
from pathlib import Path
import sys
from candidate import voltage
from reference import reference

ROOT = Path(__file__).resolve().parent


def main():
    spec = json.loads((ROOT / "contract.json").read_text(encoding="utf8"))
    if "ENGINEERING_RUN" not in os.environ:
        sys.exit("Run via run_job.py with an assigned CPU/GPU budget")
    process = json.loads(os.environ["ENGINEERING_RUN"])
    if any(process.get(k) != v for k, v in spec["process"].items()):
        sys.exit("process allocation differs from contract")
    names = ["contract.json", "reference.py", "candidate.py", "run.py", "derivation.md"]
    hashes = {name: hashlib.sha256((ROOT / name).read_text(encoding="utf8").encode()).hexdigest()
              for name in names}
    rows = [{"id": c["id"], "reference": reference(c["t"]), "candidate": voltage(c["t"])}
            for c in spec["cases"]]
    data = {"id": spec["id"], "unit": "V", "environment": "Python " + sys.version.split()[0],
            "materials": hashes, "process": process, "rows": rows}
    output = ROOT / "observations.json"
    if output.is_symlink():
        raise ValueError("unexpected link")
    output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
