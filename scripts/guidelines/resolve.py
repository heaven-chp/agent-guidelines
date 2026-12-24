"""Select applicable catalog entries. Document links are not dependency edges."""

from graphlib import CycleError, TopologicalSorter

from .models import Error
from .source import validate_catalog


def rank(rule):
    return ("common", "language", "framework", "type").index(rule["selector"].split(":")[0])


def select(catalog: dict, config: dict, review=None) -> list[dict]:
    """review is a trusted test input. No CLI argument can set it."""
    validate_catalog(catalog)
    rules = {r["id"]: r for r in catalog["rules"]}
    selectors = {"common", "type:" + config["project"]["type"]}
    selectors.update("language:" + lang for lang in config["languages"])
    selectors.update("framework:" + fw for fw in config["frameworks"])
    active = {i for i, r in rules.items() if r["selector"] in selectors}

    def conflict(reason, *ids):
        raise Error("E_RULE_CONFLICT", reason, rule_ids=list(ids), path="AGENTS.md",
                    sources=[rules[i]["source"] for i in ids if i in rules])

    for relation in ("requires", "overrides", "conflicts"):
        graph = {i: sorted(set(rules[i].get(relation, ()))) for i in sorted(rules)}
        for i, refs in graph.items():
            for other in refs:
                if other not in rules:
                    conflict("invalid_override" if relation == "overrides" else "dependency_missing",
                             i, other)
                if relation == "conflicts" and i == other:
                    conflict("mandatory_conflict", i)
        if relation != "conflicts":
            try:
                TopologicalSorter(graph).prepare()
            except CycleError as exc:
                conflict("dependency_cycle" if relation == "requires" else "invalid_override",
                         *exc.args[1])

    replacements = {}
    for i in sorted(active):
        for other in sorted(set(rules[i].get("overrides", ()))):
            if (other not in active or rules[other]["level"] not in ("SHOULD", "SHOULD NOT")
                    or rank(rules[i]) <= rank(rules[other]) or other in replacements
                    or rules[other].get("overrides") or review != "valid"):
                conflict("invalid_override", i, other)
            replacements[other] = i

    active.difference_update(replacements)
    parents = {i: [] for i in active}
    for i in sorted(active):
        for other in sorted(set(rules[i].get("requires", ()))):
            if other not in active:
                conflict("dependency_scope", i, other)
            parents[other].append(i)
        for other in sorted(set(rules[i].get("conflicts", ()))):
            if other in active:
                conflict("mandatory_conflict", i, other)

    # All selection paths are recoverable from the selector and incoming edges.
    selected = [dict(rules[i], required_by=tuple(parents[i])) for i in active]
    return sorted(selected, key=lambda r: (rank(r), r["order"], r["id"]))
