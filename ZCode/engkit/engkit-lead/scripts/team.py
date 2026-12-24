"""Record actual participants separately from the planned delegation on a card."""

MODES = {"guided": "分步指导", "standard": "常规执行", "autonomous": "目标委托"}


def options(parser):
    parser.add_argument("--model", default="unknown", help="actual model ID or unknown")
    parser.add_argument("--effort", default="unknown", help="actual reasoning effort or unknown")
    parser.add_argument("--participant", nargs=3, action="append", default=[],
                        metavar=("ROLE", "MODEL", "EFFORT"), help="additional actual contributor (repeatable)")


def field(value, limit=160):
    return (isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and all(c.isprintable() for c in value))


def validate(rows, role):
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected participants")
    for row in rows:
        if not isinstance(row, dict) or not all(field(row.get(k)) for k in ("role", "model", "effort")):
            raise ValueError("each participant needs role, model and effort. Use unknown if unavailable")
    if rows[0]["role"] != role:
        raise ValueError("primary participant role does not match the record")
    return rows


def unknown(role):
    return [dict(role=role, model="unknown", effort="unknown")]


def actual(args, role):
    return validate([dict(role=r, model=m, effort=e)
                     for r, m, e in [(role, args.model, args.effort), *args.participant]], role)


def label(rows):
    return " · ".join(f"{p['role']} {p['model']} / {p['effort']}" for p in rows)


def validate_delegation(d):
    if (not isinstance(d, dict) or d.get("mode") not in tuple(MODES)
            or not all(field(d.get(k)) for k in ("model", "effort"))
            or not all(field(d.get(k), 1000) for k in ("basis", "instructions"))):
        raise ValueError("delegation needs mode, model, effort, basis and instructions")
    if d["mode"] == "autonomous" and any(d[k].casefold() in ("unknown", "未知", "待定")
                                         for k in ("model", "effort")):
        raise ValueError("autonomous delegation requires a known model and effort")


def brief(d):
    return (f"{MODES[d['mode']]} · 预计 {d['model']} / {d['effort']}。"
            f"依据 · {d['basis']}。执行 · {d['instructions']}")


def effective(task, actor):
    d = task.get("delegation", {})
    mode = d.get("mode", "standard")
    if mode == "autonomous" and any(d[k] != actor[k] for k in ("model", "effort")):
        return "standard"
    return mode
