"""Deterministic Markdown generation with no filesystem writes."""
import posixpath
import re

from . import links
from .models import Error

BEGIN = "<!-- agent-guidelines:begin v1 -->"
END = "<!-- agent-guidelines:end v1 -->"
AGENTS = "AGENTS.md"
CLAUDE = "CLAUDE.md"
IMPORT = b"@AGENTS.md\n"


def decode(data, path):
    try:
        return data.decode("utf-8")
    except UnicodeError:
        raise Error("E_OWNERSHIP", "encoding", path=path) from None


def check_import(data):
    if data is None or not re.fullmatch("\ufeff?@AGENTS[.]md(?:\r?\n)?", decode(data, CLAUDE)):
        raise Error("E_OWNERSHIP", "custom_import", path=CLAUDE)


def _region(text):
    markers = []
    heading = None
    offset = int(text.startswith("\ufeff"))
    for line, code in links.lines(text[offset:]):
        body = line.rstrip("\r\n")
        if re.search(r"<!--\s*agent-guidelines:", line):
            if code or body not in (BEGIN, END):
                raise Error("E_OWNERSHIP", "marker", path=AGENTS)
            markers.append((body, offset))
        offset += len(line)
        if heading is None and not code and line.startswith("# "):
            heading = offset
    if not markers:
        return None, heading
    if [key for key, _ in markers] != [BEGIN, END]:
        raise Error("E_OWNERSHIP", "marker", path=AGENTS)
    return slice(markers[0][1], markers[1][1] + len(END)), heading


def _newline(text):
    remaining = text.replace("\r\n", "")
    if "\r" in remaining or ("\n" in remaining and "\r\n" in text):
        raise Error("E_OWNERSHIP", "encoding", path=AGENTS)
    return "\r\n" if "\r\n" in text else "\n"


def block(data):
    text = decode(data, AGENTS)
    _newline(text)
    span, _ = _region(text)
    return text[span].encode() if span else None


def insert(data, section):
    text = decode(data, AGENTS)
    nl = _newline(text)
    section = section.replace("\n", nl)
    span, heading = _region(text)
    if span:
        return (text[:span.start] + section + text[span.stop:]).encode()
    if heading is None:
        bom = text[:int(text.startswith("\ufeff"))]
        rest = text[len(bom):]
        return (bom + section + nl + (nl + rest if rest else "")).encode()
    prefix, rest = text[:heading], text[heading:]
    if not prefix.endswith(nl):
        prefix += nl
    separator = nl if rest and not rest.startswith(nl) else ""
    return (prefix + nl + section + nl + separator + rest).encode()


def documents(src, rules, previous):
    """Walk public links, including template back-links, once per source."""
    dest = {r["source"]: f".agent-guidelines/rules/{r['id']}.md" for r in rules}
    dest.update({p: ".agent-guidelines/" + p for p in src.catalog["templates"]})
    pending = []
    files = {}

    def transform(text, origin, target):
        def visit(path):
            if path not in dest:
                raise Error("E_SOURCE", "missing_reference", path=origin)
            pending.append(path)
            return posixpath.relpath(dest[path], posixpath.dirname(target) or ".")
        return links.rewrite(text, origin, visit)

    section = [BEGIN, "## 공통 작업 규칙"]
    for rule in rules:
        path = rule["source"]
        if rule["mode"] == "reference":
            continue
        paragraphs = src.files[path].decode().split("\n\n")
        if len(paragraphs) < 2:
            raise Error("E_SOURCE", "invalid_catalog", path=path)
        if rule["mode"] == "inline":
            content = transform(" ".join(paragraphs[1].splitlines()), path, AGENTS)
        else:
            pending.append(path)
            content = f"[{paragraphs[0][2:]}]({dest[path]}) — {rule['when']}"
        section.append("- " + content)

    while pending:
        path = pending.pop()
        target = dest[path]
        if target not in files:
            files[target] = transform(src.files[path].decode(), path, target).encode()
    for rule in rules:
        if (rule["level"].startswith("MUST") and rule["mode"] == "reference"
                and dest[rule["source"]] not in files):
            raise Error("E_SOURCE", "missing_reference", rule_ids=[rule["id"]])
    files[AGENTS] = insert(previous or b"", "\n".join([*section, END]))
    return files
