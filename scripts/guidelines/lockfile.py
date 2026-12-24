"""Serialize deterministic records and validate untrusted ownership metadata."""
import hashlib
import json
import re

from . import render
from .config import VERSION
from .models import Error

LOCK = ".agent-guidelines/lock.json"
TOOL_VERSION = "0.1.0"
HASH = re.compile("[a-f0-9]{64}")
OUTPUT = re.compile(
    r"AGENTS\.md|CLAUDE\.md|\.agent-guidelines/"
    r"(?:rules/[A-Z]{3}-[0-9]{3}|templates/(?:agents|workflows)/[a-z0-9-]+)\.md")
SOURCE = re.compile(
    r"(?:governance|rules|agents|workflows|languages|project-types|frameworks)"
    r"(?:/[a-z0-9-]+)+\.md")


def sha(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def owned_digest(path, data):
    if path == render.AGENTS:
        block = render.block(data or b"")
        if block is None:
            raise Error("E_OWNERSHIP", "marker", path=path)
        return sha(block)
    return sha(data)


def require(ok):
    if not ok:
        raise Error("E_OWNERSHIP", "lock", path=LOCK)


def _unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result))
    return result


def parse(data):
    try:
        record = json.loads(data.decode(), object_pairs_hook=_unique)
        require(record.keys() == {"schema_version", "tool_version", "source",
                                  "config_digest", "rules", "outputs"})
        require(type(record["schema_version"]) is int and record["schema_version"] == 1)
        require(VERSION.fullmatch(record["tool_version"]) and HASH.fullmatch(record["config_digest"]))
        src = record["source"]
        require(src.keys() == {"version", "kind", "revision", "digest"})
        require(VERSION.fullmatch(src["version"]) and HASH.fullmatch(src["digest"]))
        if src["kind"] == "git":
            require(re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", src["revision"]))
        else:
            require(src["kind"] == "snapshot" and src["revision"] is None)
        ids, paths = set(), set()
        require(isinstance(record["rules"], list) and record["rules"])
        for entry in record["rules"]:
            require(entry.keys() == {"id", "source", "digest"})
            require(re.fullmatch("[A-Z]{3}-[0-9]{3}", entry["id"]))
            require(SOURCE.fullmatch(entry["source"]) and HASH.fullmatch(entry["digest"]))
            require(entry["id"] not in ids and entry["source"] not in paths)
            ids.add(entry["id"])
            paths.add(entry["source"])
        outputs = []
        require(isinstance(record["outputs"], list))
        for entry in record["outputs"]:
            require(entry.keys() == {"path", "scope", "digest"})
            path = entry["path"]
            require(OUTPUT.fullmatch(path) and HASH.fullmatch(entry["digest"]))
            require(entry["scope"] == ("block" if path == render.AGENTS else "file"))
            outputs.append(path)
        require(render.AGENTS in outputs and sorted(set(outputs)) == outputs)
        return record
    except (AttributeError, TypeError, ValueError, RecursionError, KeyError):
        raise Error("E_OWNERSHIP", "lock", path=LOCK) from None


def encode(src, cfg, rules, files, retained):
    inputs = {"catalog.toml"} | {r["source"] for r in rules}
    inputs.update(t for t in src.catalog["templates"] if ".agent-guidelines/" + t in files)
    hashes = {p: sha(src.files[p]) for p in inputs}
    source = dict(version=src.catalog["version"], kind=src.kind, revision=src.revision,
                  digest=digest(sorted(hashes.items())))
    entries = [dict(id=r["id"], source=r["source"], digest=hashes[r["source"]]) for r in rules]
    outputs = [dict(path=p, scope="block" if p == render.AGENTS else "file",
                    digest=owned_digest(p, data)) for p, data in files.items()]
    record = dict(schema_version=1, tool_version=TOOL_VERSION, source=source,
                  config_digest=digest(cfg), rules=entries,
                  outputs=sorted(outputs + retained, key=lambda item: item["path"]))
    return (json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
