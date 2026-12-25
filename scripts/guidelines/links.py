"""Handle the v1 subset of inline Markdown links outside code."""
from collections import Counter
import posixpath
import re
from urllib.parse import unquote

from .models import Error


def lines(text, *, list_fences=False):
    """Yield (line including newline, inside fenced code)."""
    fence = ""
    indent = 0
    for line in text.splitlines(keepends=True):
        if list_fences and line.strip():
            # A dedent ends the list item, including any unclosed fence.
            if indent and not line.startswith(" " * indent):
                indent = 0
                fence = ""
            if not fence and (item := _ITEM.match(line)):
                indent = item.end()
        candidate = line[indent:]
        mark = re.match(r" {0,3}(`{3,}|~{3,})", candidate)
        if fence:
            yield line, True
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif mark:
            fence = mark[1]
            yield line, True
        else:
            yield line, False


_QUOTE = re.compile(r"(?: {0,3}>[ \t]?)*")
_ITEM = re.compile(r" {0,3}(?:[-+*]|[0-9]{1,9}[.)])(?:\s|$)")
_HEADING = re.compile(r" {0,3}#{1,6}(?:\s|$)")
_BREAK = re.compile(r" {0,3}(?:=+|-+|([*_-])(?:[ \t]*\1){2,})\s*$")
_TICKS = re.compile(r"`+")
_TOKEN = re.compile(r"\]\((?P<url>[^)\n]*)\)")


def _inline_parts(paragraph):
    # Only open a span if an equally long, complete run can close it.
    remaining = Counter(ticks for line in paragraph for ticks in _TICKS.findall(line))
    opener = None
    for line in paragraph:
        parts = []
        start = 0
        for match in _TICKS.finditer(line):
            ticks = match[0]
            remaining[ticks] -= 1
            if opener is None:
                # A backslash can escape the first tick only outside code.
                position = match.start()
                while position and line[position - 1] == "\\":
                    position -= 1
                escaped = (match.start() - position) % 2
                ticks = ticks[escaped:]
                if not ticks or not remaining[ticks]:
                    continue
                parts.append((line[start:match.start() + escaped], False))
                start = match.start() + escaped
                opener = ticks
            elif ticks == opener:
                parts.append((line[start:match.end()], True))
                start = match.end()
                opener = None
        parts.append((line[start:], opener is not None))
        yield line, parts


def link_lines(text):
    """Yield each original line and its (fragment, inside code) pairs."""
    paragraph = []
    depth = 0
    # List continuations can indent fenced examples beyond three spaces.
    for line, code in lines(text, list_fences=True):
        quote = _QUOTE.match(line)[0]
        current_depth = quote.count(">")
        body = line[len(quote):]
        isolated = code or not body.strip() or _HEADING.match(body) or _BREAK.match(body)
        if isolated or depth != current_depth or _ITEM.match(body):
            yield from _inline_parts(paragraph)
            paragraph.clear()
        depth = current_depth
        if code:
            yield line, [(line, True)]
        elif isolated:
            yield from _inline_parts([line])
        else:
            paragraph.append(line)
    yield from _inline_parts(paragraph)


def rewrite(text, origin, visit, *, strict=True):
    """Call visit(root_relative_path) for each local link, preserving fragments."""
    def fail():
        raise Error("E_SOURCE", "missing_reference", path=origin)

    def substitute(match):
        url = match["url"]
        if (not url or url.startswith("#") or re.match(r"[a-zA-Z][\w+.-]*:", url)
                or re.match(r"//[^/?#\s\\]+(?:[/?#]|$)", url)):
            return match[0]
        path, sep, fragment = url.partition("#")
        if strict and (re.search(r"[\s()<>?%]", path) or not path):
            fail()
        path = posixpath.normpath(posixpath.join(posixpath.dirname(origin), unquote(path)))
        if (path.startswith("/") or path == ".." or path.startswith("../")
                or "\\" in path or "\x00" in path or ".git" in path.split("/")):
            fail()
        result = visit(path)
        return match[0] if result is None else f"]({result}{sep}{fragment})"

    output = []
    for line, parts in link_lines(text):
        if strict and not parts[0][1] and re.match(r" {0,3}\[[^]]+\]:", line):
            fail()
        for part, code in parts:
            output.append(part if code else _TOKEN.sub(substitute, part))
    return "".join(output)
