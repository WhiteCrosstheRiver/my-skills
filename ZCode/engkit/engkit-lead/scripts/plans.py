"""Freeze approved planning inputs without changing the active plan."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

import board
import team


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=board.unique_keys)


def freeze(path, reason, participants=None):
    plan = load(path)
    board.schedule(plan)
    board.require(board.filled(reason) and "roadmap" in plan, "provide roadmap and revision reason")
    m = plan["roadmap"]
    directory = path.resolve().parent / "plans"
    directory.mkdir(exist_ok=True)
    board.require(directory.resolve() == directory and not directory.is_symlink(), "linked plan history")
    target = directory / f"v{m['version']}-r{m['revision']}.json"
    data = {"plan": plan, "fingerprint": board.digest(plan), "reason": reason, "board": path.name,
            "participants": team.validate(participants if participants is not None else team.unknown("lead"), "lead"),
            "frozen_at": datetime.now(timezone.utc).isoformat()}
    with target.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return target


def draft(snapshot, output):
    record = load(snapshot)
    plan = record["plan"]
    board.require(record["fingerprint"] == board.digest(plan), "changed snapshot")
    plan["roadmap"]["revision"] += 1
    plan.pop("queue", None)  # authorization belongs to the published revision only
    for task in plan["tasks"]:
        for key in ("proof", "approval", "owner", "attempt", "baseline", "run_id", "workspace", "relay", "delegation"):
            task.pop(key, None)
        if task["state"] != "blocked":
            task["state"] = "todo"
    board.schedule(plan)
    with output.open("x", encoding="utf8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    team.options(cli)
    choices = cli.add_mutually_exclusive_group(required=True)
    choices.add_argument("--freeze", metavar="REASON")
    choices.add_argument("--draft", type=Path, metavar="NEW_FILE")
    a = cli.parse_args()
    try:
        print(freeze(a.input, a.freeze, team.actual(a, "lead")) if a.freeze is not None else draft(a.input, a.draft))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        sys.exit(f"plans: {exc}")
