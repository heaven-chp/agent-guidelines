"""Machine and terminal views of command outcomes."""

import json

from .models import Error, Plan


def result(command, mode, plan: Plan | None = None, error: Error | None = None) -> dict:
    changes = plan.changes if plan else []
    status, code = "ok", 0
    diagnostics = []
    if error:
        status, code = ("recovery-required", 3) if error.code == "E_RECOVERY" else ("error", 2)
        diagnostics.append(dict(code=error.code, reason=error.reason, **error.details))
    elif changes:
        if mode == "check":
            status, code = "drift", 1
        elif mode == "apply":
            status = "applied" if any(c["action"] != "remove-pending" for c in changes) else "changes"
        else:
            status = "changes"
    return dict(command=command, mode=mode, status=status, exit_code=code,
                plan_id=plan.plan_id if plan else None, changes=changes, diagnostics=diagnostics)


def emit(outcome: dict, as_json: bool, preview: str | None = None):
    if as_json:
        print(json.dumps(outcome, sort_keys=True))
        return
    print(outcome["status"])
    for entry in outcome["diagnostics"]:
        print(json.dumps(entry, sort_keys=True))
    for entry in outcome["changes"]:
        print(entry["action"], entry["path"])
    if preview:
        print(preview.rstrip())
    if outcome["plan_id"]:
        print("plan_id:", outcome["plan_id"])
