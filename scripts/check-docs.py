"""Check repository-relative file paths in inline Markdown links."""

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit


def main():
    root = Path(__file__).resolve().parents[1]
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.md", ":(exclude)tests/fixtures/*/*"],
        cwd=root,
    )
    checked = missing = 0
    for name in files.decode().split("\0"):
        if not name:
            continue
        document = root / name
        if document.is_symlink() or not document.is_file() or document.resolve() != document:
            print(f"{name}: invalid Markdown source")
            missing += 1
            continue
        fence = None
        for number, line in enumerate(document.read_text(encoding="utf-8").splitlines(), 1):
            if fence:
                if line.strip().startswith(fence):
                    fence = None
                continue
            if line.lstrip().startswith(("```", "~~~")):
                fence = line.lstrip()[:3]
                continue
            for target in re.findall(r"\]\(([^\s)]+)\)", re.sub(r"`[^`]*`", "", line)):
                url = urlsplit(target)
                if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                    continue
                checked += 1
                path = (document.parent / unquote(url.path)).resolve()
                if not path.is_relative_to(root) or not path.exists():
                    print(f"{name}:{number}: invalid relative link {target}")
                    missing += 1
    print(f"Checked {checked} relative links, {missing} invalid")
    return 1 if missing or not checked else 0


if __name__ == "__main__":
    raise SystemExit(main())
