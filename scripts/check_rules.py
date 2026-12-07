#!/usr/bin/env python3
"""Check rule frontmatter, Canon pointers, and shipped plugin copies."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Iterable

REQUIRED_FIELDS = (
    "title",
    "type",
    "date_established",
    "status",
    "origin",
    "authored_by",
    "audience",
)
ALLOWED_VALUES = {
    "type": ("reglament", "protocol", "decision", "concept"),
    "status": ("active", "superseded", "deferred"),
    "audience": ("human", "agent", "both"),
}
KEY_VALUE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s*(.*))?$")
CANON_POINTER = re.compile(r"Canon:\s*`([^`]*)`")
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TEMPLATE_MIRRORS = (
    "decision-memo-template.md",
    "declined-decisions-template.md",
    "rule-template.md",
)


def _value_without_comment(value: str) -> str:
    """Remove a YAML-style inline comment from the flat values used here."""
    return re.split(r"\s+#", value, maxsplit=1)[0].strip()


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _parse_frontmatter(text: str) -> tuple[dict[str, str] | None, list[str]]:
    """Return fields and validation messages; None fields means no frontmatter."""
    lines = text.splitlines()
    if not lines or lines[0].lstrip("\ufeff").strip() != "---":
        return None, []

    closing = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if closing is None:
        return {}, ["frontmatter: missing closing '---' delimiter"]

    fields: dict[str, str] = {}
    errors: list[str] = []
    for line_number, line in enumerate(lines[1:closing], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = KEY_VALUE.match(line)
        if not match:
            errors.append(f"frontmatter: malformed line {line_number}")
            continue
        key, raw_value = match.groups()
        value = _value_without_comment(raw_value or "")
        if key in fields:
            errors.append(f"{key}: duplicate field")
        fields[key] = value

    for field in REQUIRED_FIELDS:
        if field not in fields:
            errors.append(f"{field}: missing required field")
        elif not fields[field]:
            errors.append(f"{field}: value must not be empty")

    for field, allowed in ALLOWED_VALUES.items():
        if field not in fields or not fields[field]:
            continue
        value = _unquote(fields[field])
        if value not in allowed:
            errors.append(
                f"{field}: unknown value {value!r}; expected one of {', '.join(allowed)}"
            )
    return fields, errors


def _markdown_files(inputs: Iterable[str]) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    errors: list[str] = []
    seen: set[Path] = set()

    for raw_path in inputs:
        path = Path(raw_path)
        if not path.exists():
            errors.append(f"{path}: input path does not exist")
            continue
        if path.is_file():
            candidates = [path] if path.suffix.lower() == ".md" else []
            if not candidates:
                errors.append(f"{path}: expected a Markdown file or directory")
        elif path.is_dir():
            candidates = sorted(
                candidate
                for candidate in path.rglob("*")
                if candidate.is_file() and candidate.suffix.lower() == ".md"
            )
        else:
            errors.append(f"{path}: input is not a file or directory")
            continue

        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(candidate)
    return files, errors


def check_frontmatter(inputs: Iterable[str]) -> int:
    files, errors = _markdown_files(inputs)
    checked = 0
    skipped = 0

    for path in files:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{path}: file: could not read ({exc})")
            continue

        _fields, file_errors = _parse_frontmatter(text)
        if _fields is None:
            skipped += 1
            continue
        checked += 1
        errors.extend(f"{path}: {message}" for message in file_errors)

    for error in errors:
        print(error, file=sys.stderr)
    print(f"Frontmatter: {checked} checked, {skipped} skipped, {len(errors)} error(s)")
    return 1 if errors else 0


def check_pointers(index_file: str, rules_dir: str) -> int:
    index_path = Path(index_file)
    rules_path = Path(rules_dir)
    errors: list[str] = []
    pointers: list[tuple[int, str]] = []

    try:
        lines = index_path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        errors.append(f"{index_path}: could not read index ({exc})")
        lines = []

    for line_number, line in enumerate(lines, start=1):
        pointers.extend((line_number, match.group(1).strip()) for match in CANON_POINTER.finditer(line))

    resolved = 0
    for line_number, name in pointers:
        candidate = rules_path / name
        candidates = [candidate]
        if not name.lower().endswith(".md"):
            candidates.append(Path(f"{candidate}.md"))
        if any(path.is_file() for path in candidates):
            resolved += 1
        else:
            errors.append(
                f"{index_path}:{line_number}: unresolved Canon pointer {name!r}"
            )

    print(f"{len(pointers)} pointers, {resolved} resolved")
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors or not pointers or resolved != len(pointers) else 0


def _mirror_errors(root: Path) -> tuple[list[str], int]:
    errors: list[str] = []
    pairs = (
        (root / "docs" / "SPEC.md", root / "plugin" / "skills" / "rules-as-files" / "SPEC.md"),
    )
    for source, mirror in pairs:
        if not source.is_file():
            errors.append(f"{source.relative_to(root)}: source file is missing")
        elif not mirror.is_file():
            errors.append(f"{mirror.relative_to(root)}: mirror file is missing")
        elif source.read_bytes() != mirror.read_bytes():
            errors.append(f"{mirror.relative_to(root)}: differs from {source.relative_to(root)}")

    source_templates = root / "templates"
    plugin_templates = root / "plugin" / "skills" / "rules-as-files" / "templates"
    if not plugin_templates.is_dir():
        errors.append(f"{plugin_templates.relative_to(root)}: mirror directory is missing")
        return errors, 0

    expected = set(EXPECTED_TEMPLATE_MIRRORS)
    for name in EXPECTED_TEMPLATE_MIRRORS:
        source = source_templates / name
        mirror = plugin_templates / name
        if not source.is_file():
            errors.append(f"{source.relative_to(root)}: source template is missing")
        elif not mirror.is_file():
            errors.append(f"{mirror.relative_to(root)}: mirror file is missing")
        elif source.read_bytes() != mirror.read_bytes():
            errors.append(f"{mirror.relative_to(root)}: differs from {source.relative_to(root)}")

    for mirror in sorted(path for path in plugin_templates.rglob("*") if path.is_file()):
        if mirror.relative_to(plugin_templates).as_posix() not in expected:
            errors.append(f"{mirror.relative_to(root)}: no expected source template mapping")
    return errors, len(EXPECTED_TEMPLATE_MIRRORS)


def check_mirror(root: Path = REPOSITORY_ROOT) -> int:
    errors, template_count = _mirror_errors(root)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(f"Mirror check failed: {len(errors)} mismatch(es)")
        return 1
    print(f"Mirror check passed: SPEC.md and {template_count} plugin template(s) match")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)

    frontmatter_parser = subparsers.add_parser(
        "frontmatter", help="validate Markdown rule frontmatter"
    )
    frontmatter_parser.add_argument("directories", nargs="+", metavar="DIR")

    pointers_parser = subparsers.add_parser("pointers", help="resolve Canon pointers")
    pointers_parser.add_argument("index_file", metavar="INDEX-FILE")
    pointers_parser.add_argument("rules_dir", metavar="RULES-DIR")

    subparsers.add_parser("mirror", help="check the shipped plugin copies")

    args = parser.parse_args(argv)
    if args.mode == "frontmatter":
        return check_frontmatter(args.directories)
    if args.mode == "pointers":
        return check_pointers(args.index_file, args.rules_dir)
    return check_mirror()


if __name__ == "__main__":
    raise SystemExit(main())
