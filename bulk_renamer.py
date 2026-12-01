#!/usr/bin/env python3
"""Rename many files at once, with a preview before anything changes."""

import argparse
import fnmatch
import os
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

CASES = {"lower": str.lower, "upper": str.upper, "title": str.title}


class RenameError(Exception):
    """A rename plan that cannot be applied safely."""


@dataclass
class Rules:
    find: str | None = None
    replace: str = ""
    regex: bool = False
    ignore_case: bool = False
    prefix: str = ""
    suffix: str = ""
    case: str | None = None
    number_start: int | None = None
    number_width: int = 1
    number_sep: str = "_"
    include_ext: bool = False


def split_name(name, include_ext=False):
    """Split 'photo.jpg' into ('photo', '.jpg'). Dotfiles like '.bashrc' have no extension."""
    if include_ext:
        return name, ""
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        return name, ""
    return stem, "." + ext


def new_name(name, index, rules):
    """Apply the rules to one file name. ``index`` is the file's 0-based position, for numbering."""
    stem, ext = split_name(name, rules.include_ext)
    if rules.find:
        stem = _find_replace(stem, rules)
    if rules.case:
        stem = CASES[rules.case](stem)
    if rules.number_start is not None:
        stem = f"{rules.number_start + index:0{rules.number_width}d}{rules.number_sep}{stem}"
    return f"{rules.prefix}{stem}{rules.suffix}{ext}"


def _find_replace(text, rules):
    """Replace rules.find with rules.replace in text: as a regex, or literally."""
    if rules.regex:
        flags = re.IGNORECASE if rules.ignore_case else 0
        return re.sub(rules.find, rules.replace, text, flags=flags)
    if rules.ignore_case:
        # A function replacement keeps backslashes in the literal text from being expanded.
        return re.sub(re.escape(rules.find), lambda _: rules.replace, text, flags=re.IGNORECASE)
    return text.replace(rules.find, rules.replace)


def plan(paths, rules):
    """Return [(old_path, new_path)] for every file whose name changes.

    Raises RenameError if the result would be invalid or would lose a file.
    """
    renames = []
    for index, path in enumerate(map(Path, paths)):
        target = new_name(path.name, index, rules)
        if not _is_valid_name(target):
            raise RenameError(f"{path.name!r} would get an invalid name {target!r}")
        if target != path.name:
            renames.append((path, path.with_name(target)))
    _check_conflicts(renames)
    return renames


def _is_valid_name(name):
    """True if name can be used as a single file name inside the same folder."""
    return bool(name) and name not in (".", "..") and not any(c in name for c in ("/", os.sep, "\0"))


def _check_conflicts(renames):
    """Raise RenameError if two files would get the same name or an untouched file would be overwritten."""
    sources = {path for path, _ in renames}
    targets = {}
    for source, target in renames:
        if target in targets:
            raise RenameError(f"{targets[target].name!r} and {source.name!r} would both become {target.name!r}")
        targets[target] = source
        # lexists: a dangling symlink is still a file that the rename would replace.
        if os.path.lexists(target) and target not in sources and not _same_file(source, target):
            raise RenameError(f"{source.name!r} -> {target.name!r} would overwrite an existing file")


def apply(renames):
    """Perform the renames. Goes through temporary names so swaps and chains work.

    If a rename fails, files that were already moved are put back where possible
    and the original OSError is re-raised.
    """
    staged = []  # (source, temp, target), in the order the files were moved to temp
    finished = 0  # how many staged files have reached their target
    try:
        for source, target in renames:
            temp = _temp_name(source)
            source.rename(temp)
            staged.append((source, temp, target))
        for _, temp, target in staged:
            temp.rename(target)
            finished += 1
    except OSError:
        _roll_back(staged, finished)
        raise


def _roll_back(staged, finished):
    """Best-effort undo of a partly applied plan: the first `finished` staged files are at their target."""
    # Finished renames go back to temporary names first, because in a swap their
    # original names are taken; then every temporary file returns to its source.
    pending = [(source, temp) for source, temp, _ in staged[finished:]]
    for source, _, target in staged[:finished]:
        temp = _temp_name(source)
        if _try_rename(target, temp):
            pending.append((source, temp))
    for source, temp in pending:
        _try_rename(temp, source)


def _temp_name(path):
    return path.with_name(f".bulk-rename-{uuid.uuid4().hex}")


def _try_rename(src, dst):
    try:
        src.rename(dst)
        return True
    except OSError:
        return False


def _same_file(a, b):
    """True when a and b are the same file, e.g. a case-only rename on a case-insensitive filesystem."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def list_files(directory, pattern="*", include_hidden=False):
    """Regular files in directory (not recursive) matching a glob pattern, sorted by name."""
    files = []
    for entry in os.scandir(directory):
        if not include_hidden and entry.name.startswith("."):
            continue
        if entry.is_file() and fnmatch.fnmatch(entry.name, pattern):
            files.append(Path(entry.path))
    return sorted(files, key=lambda p: p.name)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Rename many files at once. Shows a preview unless --apply is given.")
    parser.add_argument("directory", nargs="?", default=".", help="folder containing the files (default: .)")
    parser.add_argument("-g", "--glob", default="*", help="only rename files matching this pattern, e.g. '*.jpg'")
    parser.add_argument("--hidden", action="store_true", help="include hidden files")
    parser.add_argument("-r", "--replace", nargs=2, metavar=("OLD", "NEW"), help="replace OLD with NEW")
    parser.add_argument("--regex", action="store_true", help="treat OLD as a regular expression")
    parser.add_argument("-i", "--ignore-case", action="store_true", help="case-insensitive matching")
    parser.add_argument("--prefix", default="", help="text to add before the name")
    parser.add_argument("--suffix", default="", help="text to add after the name (before the extension)")
    parser.add_argument("--case", choices=sorted(CASES), help="change the case of the name")
    parser.add_argument("-n", "--number", type=int, metavar="START", help="number files in order, starting at START")
    parser.add_argument("--width", type=int, default=1, help="zero-pad numbers to this width (default: 1)")
    parser.add_argument("--sep", default="_", help="separator after the number (default: _)")
    parser.add_argument("--include-ext", action="store_true", help="also apply rules to the extension")
    parser.add_argument("--apply", action="store_true", help="actually rename the files")
    return parser


def parse_args(argv=None):
    """Parse and validate the command line; exits with a usage error on bad options."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.width < 1:
        parser.error("--width must be at least 1")
    if args.replace and args.regex:
        try:
            re.compile(args.replace[0])
        except re.error as error:
            parser.error(f"invalid regular expression: {error}")
    return args


def rules_from_args(args):
    return Rules(
        find=args.replace[0] if args.replace else None,
        replace=args.replace[1] if args.replace else "",
        regex=args.regex,
        ignore_case=args.ignore_case,
        prefix=args.prefix,
        suffix=args.suffix,
        case=args.case,
        number_start=args.number,
        number_width=args.width,
        number_sep=args.sep,
        include_ext=args.include_ext,
    )


def main(argv=None):
    args = parse_args(argv)
    rules = rules_from_args(args)
    try:
        files = list_files(args.directory, args.glob, args.hidden)
    except OSError as error:
        print(f"error: cannot read {args.directory}: {error.strerror or error}", file=sys.stderr)
        return 2
    try:
        renames = plan(files, rules)
    except (RenameError, re.error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if not renames:
        print("Nothing to rename.")
        return 0
    width = max(len(source.name) for source, _ in renames)
    for source, target in renames:
        print(f"{source.name:<{width}}  ->  {target.name}")

    if not args.apply:
        print(f"\n{len(renames)} file(s) would be renamed. Run again with --apply to rename them.")
        return 0
    try:
        apply(renames)
    except OSError as error:
        print(f"error: rename failed, changes were rolled back: {error}", file=sys.stderr)
        return 1
    print(f"\nRenamed {len(renames)} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
