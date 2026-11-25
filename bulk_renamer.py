#!/usr/bin/env python3
"""Rename many files at once, with a preview before anything changes."""

import os
import re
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
        flags = re.IGNORECASE if rules.ignore_case else 0
        if rules.regex:
            stem = re.sub(rules.find, rules.replace, stem, flags=flags)
        elif rules.ignore_case:
            stem = re.sub(re.escape(rules.find), lambda _: rules.replace, stem, flags=flags)
        else:
            stem = stem.replace(rules.find, rules.replace)
    if rules.case:
        stem = CASES[rules.case](stem)
    if rules.number_start is not None:
        stem = f"{rules.number_start + index:0{rules.number_width}d}{rules.number_sep}{stem}"
    return f"{rules.prefix}{stem}{rules.suffix}{ext}"


def plan(paths, rules):
    """Return [(old_path, new_path)] for every file whose name changes.

    Raises RenameError if the result would be invalid or would lose a file.
    """
    paths = [Path(p) for p in paths]
    renames = []
    for index, path in enumerate(paths):
        target = new_name(path.name, index, rules)
        if not target or target in (".", "..") or "/" in target or os.sep in target or "\0" in target:
            raise RenameError(f"{path.name!r} would get an invalid name {target!r}")
        if target != path.name:
            renames.append((path, path.with_name(target)))

    sources = {path for path, _ in renames}
    targets = {}
    for source, target in renames:
        if target in targets:
            raise RenameError(f"{targets[target].name!r} and {source.name!r} would both become {target.name!r}")
        targets[target] = source
        if target.exists() and target not in sources and not _same_file(source, target):
            raise RenameError(f"{source.name!r} -> {target.name!r} would overwrite an existing file")
    return renames


def apply(renames):
    """Perform the renames. Goes through temporary names so swaps and chains work.

    If a rename fails, files that were already moved are put back where possible
    and the original OSError is re-raised.
    """
    staged = []  # (source, temp, target)
    done = []  # (source, target)
    try:
        for source, target in renames:
            temp = _temp_name(source)
            source.rename(temp)
            staged.append((source, temp, target))
        while staged:
            source, temp, target = staged[0]
            temp.rename(target)
            staged.pop(0)
            done.append((source, target))
    except OSError:
        # Completed renames go back to temporary names first, because in a swap their
        # original names are taken; then every temporary file returns to its source.
        pending = [(source, temp) for source, temp, _ in staged]
        for source, target in done:
            temp = _temp_name(source)
            if _try_rename(target, temp):
                pending.append((source, temp))
        for source, temp in pending:
            _try_rename(temp, source)
        raise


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
