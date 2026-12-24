"""Command parsing, dispatch and exit status."""

import argparse
from pathlib import Path
import sys

from . import apply, config, diagnostics, paths, plan, validate
from .lockfile import HASH, TOOL_VERSION
from .models import Error


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse errors can quote user input, including untrusted values.
        raise Error("E_CONFIG", "invalid_arguments")


def parser():
    top = Parser(prog="guide.py", description="Manage local agent guidelines.", allow_abbrev=False)
    top.add_argument("--version", action="version", version=TOOL_VERSION)
    top.add_argument("--json", action="store_true", help="emit a single JSON result")
    commands = top.add_subparsers(dest="command", required=True)
    for name in ("init", "sync", "validate"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--target", required=True, type=Path, help="target project directory")
        cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name == "validate":
            continue
        cmd.add_argument("--source", required=True, type=Path, help="local source repository")
        cmd.add_argument("--snapshot", action="store_true", help="use local files for self or isolated tests")
        cmd.add_argument("--expect-plan", help="preview plan ID, required for --apply")
        if name == "sync":
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--check", dest="mode", action="store_const", const="check")
            group.add_argument("--dry-run", dest="mode", action="store_const", const="dry-run")
        else:
            cmd.add_argument("--name", help="logical project name")
            cmd.add_argument("--profile", required=True, choices=config.PROFILES)
            cmd.set_defaults(mode="preview")
            group = cmd
        group.add_argument("--apply", dest="mode", action="store_const", const="apply")
    return top


def directory(path):
    if not path.is_dir() or path.is_symlink():
        raise Error("E_CONFIG", "invalid_path")
    return path.resolve(strict=True)


def dispatch(args):
    if args.command != "validate":
        if args.mode == "apply":
            if not HASH.fullmatch(args.expect_plan or ""):
                raise Error("E_CONFIG", "invalid_arguments")
        elif args.expect_plan is not None:
            raise Error("E_CONFIG", "invalid_arguments")
    root = directory(args.target)
    initial = apply.check_state(root)
    if args.command == "validate":
        validate.validate(root)
        apply.check_state(root, initial)
        return None

    src = directory(args.source)

    def build():
        return plan.build(root, src, args.snapshot, getattr(args, "profile", None),
                          getattr(args, "name", None))

    def verify():
        if args.command == "init":
            config.parse(paths.read(root, ".agent-guidelines.toml") or b"", root)
        else:
            validate.validate(root)

    if args.mode == "apply":
        return apply.execute(root, args.expect_plan, build, verify)
    candidate = build()
    apply.check_state(root, initial)
    return candidate


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    command = argv[0] if argv and argv[0] in ("init", "sync", "validate") else None
    mode = None
    preview = None
    try:
        if as_json and any(a in argv for a in ("--help", "-h", "--version")):
            raise Error("E_CONFIG", "invalid_arguments")
        args = parser().parse_args(argv)
        command, mode = args.command, getattr(args, "mode", "validate")
        candidate = dispatch(args)
        outcome = diagnostics.result(command, mode, candidate)
        if mode == "preview":
            preview = candidate.preview
    except Error as exc:
        outcome = diagnostics.result(command, mode, error=exc)
    except (OSError, UnicodeError, RecursionError):
        outcome = diagnostics.result(command, mode, error=Error("E_IO", "read"))
    diagnostics.emit(outcome, as_json, preview)
    return outcome["exit_code"]
