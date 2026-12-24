"""Handle the v1 subset of inline Markdown links outside code."""
import posixpath
import re
from urllib.parse import unquote

from .models import Error


def lines(text):
    """Yield (line including newline, inside fenced code)."""
    fence = ""
    for line in text.splitlines(keepends=True):
        mark = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence:
            yield line, True
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif mark:
            fence = mark[1]
            yield line, True
        else:
            yield line, False


_TOKEN = re.compile(r"(?P<ticks>`+).*?(?P=ticks)|\]\((?P<url>[^)\n]*)\)")


def rewrite(text, origin, visit, *, strict=True):
    """Call visit(root_relative_path) for each local link, preserving fragments."""
    def fail():
        raise Error("E_SOURCE", "missing_reference", path=origin)

    def substitute(match):
        url = match["url"]
        if not url or url.startswith("#") or re.match(r"[a-zA-Z][\w+.-]*:", url):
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

    parts = []
    for line, code in lines(text):
        if not code:
            if strict and re.match(r" {0,3}\[[^]]+\]:", line):
                fail()
            line = _TOKEN.sub(substitute, line)
        parts.append(line)
    return "".join(parts)
