"""Read a catalog and registered inputs from a single local revision."""

import os
from pathlib import Path
import re
import subprocess
import tomllib

from . import paths
from .config import PROFILES, VERSION
from .models import Error, Source

ID = re.compile(r"[A-Z]{3}-[0-9]{3}")
RULE = re.compile(r"(?:governance|rules|agents|workflows|languages|project-types|frameworks)(?:/[a-z0-9-]+)+\.md")
TEMPLATE = re.compile(r"templates/(?:agents|workflows)/[a-z0-9-]+\.md")
RELATIONS = ("requires", "overrides", "conflicts")


def require(condition):
    if not condition:
        raise Error("E_SOURCE", "invalid_catalog")


def validate_catalog(catalog: dict) -> None:
    require(set(catalog) == {"schema_version", "version", "rules", "templates"})
    require(type(catalog["schema_version"]) is int and catalog["schema_version"] == 1)
    require(isinstance(catalog["version"], str) and VERSION.fullmatch(catalog["version"]))
    templates = catalog["templates"]
    require(isinstance(templates, list) and all(isinstance(t, str) and TEMPLATE.fullmatch(t)
                                               for t in templates))
    require(len(templates) == len(set(templates)))
    require(isinstance(catalog["rules"], list) and catalog["rules"])
    keys = {"id", "source", "selector", "level", "mode"}
    ids, sources = set(), set()
    for rule in catalog["rules"]:
        require(isinstance(rule, dict) and keys | {"order"} <= rule.keys())
        require(not rule.keys() - keys - {"order", "when", *RELATIONS})
        require(all(isinstance(rule[k], str) for k in keys))
        require(ID.fullmatch(rule["id"]) and rule["id"] not in ids)
        require(RULE.fullmatch(rule["source"]) and rule["source"] not in sources)
        ids.add(rule["id"])
        sources.add(rule["source"])
        require(rule["level"] in ("MUST", "MUST NOT", "MAY", "SHOULD", "SHOULD NOT"))
        require(rule["selector"] in ("common", "type:guidelines", "type:library", "language:go"))
        require(type(rule["order"]) is int and rule["order"] >= 0)
        require(rule["mode"] in ("inline", "reference", "link"))
        if rule["mode"] == "link":
            text = rule.get("when")
            require(isinstance(text, str) and text.strip() and len(text.splitlines(True)) == 1
                    and not re.search(r"[\r\n]|<!-- agent-guidelines:", text))
        else:
            require("when" not in rule)
        for key in RELATIONS:
            refs = rule.get(key, [])
            require(isinstance(refs, list) and all(isinstance(i, str) and ID.fullmatch(i) for i in refs))


def _git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")
    proc = subprocess.run(["git", *args], cwd=root, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    if proc.returncode:
        raise Error("E_SOURCE", "missing_source")
    return proc.stdout


def load(root: Path, snapshot: bool, profile: str | None = None) -> Source:
    revision = None
    if not snapshot:
        if _git(root, "rev-parse", "--show-prefix").strip():
            raise Error("E_SOURCE", "missing_source")
        revision = _git(root, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", revision):
            raise Error("E_SOURCE", "missing_source")
    files = {}

    def fetch(rel):
        if revision:
            meta = _git(root, "ls-tree", "-z", revision, "--", rel)
            if not meta.startswith((b"100644 blob ", b"100755 blob ")):
                raise Error("E_SOURCE", "missing_source", path=rel)
            data = _git(root, "cat-file", "blob", revision + ":" + rel)
        else:
            data = paths.read(root, rel)
        if data is None:
            raise Error("E_SOURCE", "missing_source", path=rel)
        files[rel] = data
        return data.decode("utf-8")

    try:
        catalog = tomllib.loads(fetch("catalog.toml"))
        validate_catalog(catalog)
        for rule in catalog["rules"]:
            body = fetch(rule["source"])
            heading, _, rest = body.partition("\n\n")
            prefix = f"# {rule['id']} "
            if (not heading.startswith(prefix) or not heading[len(prefix):].strip()
                    or heading.splitlines() != [heading] or not rest.partition("\n")[0].strip()
                    or "\r" in body or not body.endswith("\n") or body.endswith("\n\n")
                    or "<!-- agent-guidelines:" in body):
                raise Error("E_SOURCE", "invalid_catalog", path=rule["source"])
        for template in catalog["templates"]:
            fetch(template)
        if profile is not None:
            if profile not in PROFILES:
                raise Error("E_CONFIG", "unknown_value", field="profile")
            fetch(f"profiles/{profile}.toml")
    except (ValueError, RecursionError):
        raise Error("E_SOURCE", "invalid_catalog") from None
    return Source(catalog, files, "snapshot" if snapshot else "git", revision)
