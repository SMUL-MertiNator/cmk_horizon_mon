#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# set_platform_header.py - unify the platform line in the file headers
# Version 0.1.8 - Checkmk 2.4 and 2.5 / helper script
#
# Purpose:
#   Every Python and PowerShell file of the extension starts with a
#   header line of the form
#       # Version <x.y.z> - Checkmk 2.4 / <API information>
#   This script rewrites the platform part to "Checkmk 2.4 and 2.5" and,
#   on request, the version number. The text behind the "/" stays as it
#   is. No other line of a file is changed.
#
# Usage:
#   python3 set_platform_header.py                   dry run, root ~/local
#   python3 set_platform_header.py --version 0.1.8   dry run incl. version
#   python3 set_platform_header.py --version 0.1.8 --apply
#   python3 set_platform_header.py --check           exit code 1 if a
#                                                    file would change
#
# Safety:
#   - Dry run is the default. Files are written only with --apply.
#   - Before a file is written, a copy is stored in a backup folder
#     outside the root (default ~/horizon_mon_header_backup_<time>).
#   - Line endings (LF or CRLF) and a UTF-8 BOM are kept.
#   - After writing, the script reads the file again and checks that
#     only the header line differs.
#   - Only report, never change: wrong "File:" path, CRLF line endings
#     in .py files, trailing whitespace, version in the .po header.
#     (Trailing whitespace inside help texts would change a msgid.)

import argparse
import re
import shutil
import sys
import time
from pathlib import Path

HEADER_LINES = 40
BOM = b"\xef\xbb\xbf"
SKIP_DIRS = {"__pycache__"}
KNOWN_DIRS = ("agent_based", "rulesets", "graphing", "bakery")

# "# Version 0.1.8 - <rest>" - the first such line in the header.
VERSION_LINE = re.compile(r"^(#\s*Version\s+)(\d+(?:\.\d+){1,3})(\s+-\s+)(.*)$")
# "Checkmk 2.4" or "Checkmk 2.4 and 2.5" at the start of <rest>.
PLATFORM_TEXT = re.compile(r"^Checkmk\s+2\.4(?:\s+and\s+2\.5)?(?![\w.])")


def find_files(root: Path):
    """Python and PowerShell files named horizon_mon*, plus the .po."""
    for path in sorted(root.rglob("horizon_mon*")):
        if not path.is_file() or SKIP_DIRS & set(path.parts):
            continue
        if path.suffix in (".py", ".ps1", ".po"):
            yield path


def read_text(path: Path):
    raw = path.read_bytes()
    has_bom = raw.startswith(BOM)
    body = raw[len(BOM):] if has_bom else raw
    return body.decode("utf-8"), has_bom


def write_text(path: Path, text: str, has_bom: bool):
    data = text.encode("utf-8")
    if has_bom:
        data = BOM + data
    tmp = path.with_name(path.name + ".tmp_header")
    tmp.write_bytes(data)
    shutil.copymode(path, tmp)
    tmp.replace(path)


def new_header_line(line: str, platform: str, version):
    """Return (new_line, status). status: ok, change, no-version, no-platform."""
    core = line.rstrip("\r")
    eol = line[len(core):]
    match = VERSION_LINE.match(core)
    if not match:
        return line, "no-version"
    head, old_version, dash, rest = match.groups()
    platform_match = PLATFORM_TEXT.match(rest)
    if not platform_match:
        return line, "no-platform"
    new_rest = platform + rest[platform_match.end():]
    new_core = head + (version or old_version) + dash + new_rest
    if new_core == core:
        return line, "ok"
    return new_core + eol, "change"


def header_file_path(lines):
    """Text of the '# File:' entry (same line or the following lines)."""
    for index, line in enumerate(lines[:HEADER_LINES]):
        match = re.match(r"#\s*File:\s*(.*)$", line.rstrip("\r"))
        if not match:
            continue
        parts = [match.group(1).strip()] if match.group(1).strip() else []
        if not parts:
            for following in lines[index + 1:HEADER_LINES]:
                core = following.rstrip("\r")
                text = core.lstrip("#").strip()
                if not core.startswith("#") or not text:
                    break
                parts.append(text)
        return "".join(parts)
    return None


def report_notes(path: Path, root: Path, lines, text: str):
    """Checks that are only reported, never fixed."""
    notes = []
    rel = path.relative_to(root).as_posix()
    if path.suffix == ".py":
        file_path = header_file_path(lines)
        if file_path is None:
            notes.append("WARN  no '# File:' entry in the header")
        else:
            if path.name not in file_path:
                notes.append(f"WARN  '# File:' does not name {path.name}")
            for folder in KNOWN_DIRS:
                if folder in path.parts and f"/{folder}/" not in file_path:
                    notes.append(f"WARN  '# File:' lacks the folder {folder}/")
            if "bakery" in path.parts:
                notes.append(f"INFO  '# File:' says {file_path}")
                notes.append(f"INFO  actual place: {rel}")
        crlf = text.count("\r\n")
        if crlf:
            notes.append(f"WARN  {crlf} CRLF line endings (expected LF on the server)")
    trailing = [number for number, line in enumerate(lines, 1)
                if line.rstrip("\r") != line.rstrip("\r").rstrip()]
    if trailing:
        shown = ", ".join(str(n) for n in trailing[:5])
        more = " ..." if len(trailing) > 5 else ""
        notes.append(f"WARN  trailing whitespace in {len(trailing)} lines "
                     f"(first: {shown}{more}); not changed")
    return notes


def check_po(path: Path, version):
    text, _ = read_text(path)
    match = re.search(r'Project-Id-Version:\s*([^\\"]+?)\\n', text)
    found = match.group(1).strip() if match else "(not found)"
    state = "ok"
    if version and not found.endswith(version):
        state = "WARN"
    return found, state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__ or "")
    parser.add_argument("--root", default="~/local", help="folder to search (default ~/local)")
    parser.add_argument("--version", help="set this version number too, e.g. 0.1.8")
    parser.add_argument("--platform", default="Checkmk 2.4 and 2.5",
                        help='platform text (default "Checkmk 2.4 and 2.5")')
    parser.add_argument("--apply", action="store_true", help="write the changes")
    parser.add_argument("--check", action="store_true",
                        help="dry run; exit code 1 if a file would change")
    parser.add_argument("--backup-dir", help="folder for the backups (with --apply)")
    args = parser.parse_args()

    if args.version and not re.fullmatch(r"\d+(?:\.\d+){1,3}", args.version):
        print(f"ERROR: --version '{args.version}' is not a version number")
        return 2

    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"ERROR: {root} is not a folder")
        return 2

    backup_dir = None
    if args.apply:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup_dir = Path(args.backup_dir).expanduser() if args.backup_dir else (
            Path("~").expanduser() / f"horizon_mon_header_backup_{stamp}")
        try:
            backup_dir.resolve().relative_to(root)
            print(f"ERROR: backup folder {backup_dir} lies inside {root}")
            return 2
        except ValueError:
            pass

    counts = {"ok": 0, "change": 0, "skip": 0, "error": 0}
    pending = 0
    files = list(find_files(root))
    if not files:
        print(f"No horizon_mon files found under {root}")
        return 2

    print(f"Root: {root}")
    print(f"Mode: {'APPLY' if args.apply else 'dry run'}; platform '{args.platform}'"
          + (f"; version {args.version}" if args.version else "; version unchanged"))
    print()

    for path in files:
        rel = path.relative_to(root).as_posix()
        if path.suffix == ".po":
            try:
                found, state = check_po(path, args.version)
            except (OSError, UnicodeDecodeError) as exc:
                print(f"ERROR {rel}: {exc}")
                counts["error"] += 1
                continue
            print(f"INFO  {rel}\n      Project-Id-Version: {found} ({state}); not changed")
            continue

        try:
            text, has_bom = read_text(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"ERROR {rel}: {exc}")
            counts["error"] += 1
            continue

        lines = text.split("\n")
        target = None
        for index, line in enumerate(lines[:HEADER_LINES]):
            if VERSION_LINE.match(line.rstrip("\r")):
                target = index
                break

        if target is None:
            print(f"SKIP  {rel}\n      no '# Version x.y.z - ...' line in the first "
                  f"{HEADER_LINES} lines")
            counts["skip"] += 1
            for note in report_notes(path, root, lines, text):
                print(f"      {note}")
            continue

        old_line = lines[target]
        new_line, status = new_header_line(old_line, args.platform, args.version)

        if status == "no-platform":
            print(f"SKIP  {rel}\n      version line has no 'Checkmk 2.4' text: "
                  f"{old_line.rstrip()}")
            counts["skip"] += 1
        elif status == "ok":
            print(f"ok    {rel}")
            counts["ok"] += 1
        else:
            print(f"CHANGE {rel}")
            print(f"      - {old_line.rstrip()}")
            print(f"      + {new_line.rstrip()}")
            counts["change"] += 1
            pending += 1
            if args.apply:
                target_backup = backup_dir / rel
                target_backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target_backup)
                new_lines = list(lines)
                new_lines[target] = new_line
                write_text(path, "\n".join(new_lines), has_bom)
                check_text, _ = read_text(path)
                check_lines = check_text.split("\n")
                differing = [i for i, (a, b) in enumerate(zip(lines, check_lines)) if a != b]
                if len(check_lines) != len(lines) or differing != [target]:
                    print(f"ERROR {rel}: verification failed, restoring the backup")
                    shutil.copy2(target_backup, path)
                    counts["error"] += 1
                    counts["change"] -= 1
                    continue
        for note in report_notes(path, root, lines, text):
            print(f"      {note}")

    print()
    print(f"Files: {counts['ok']} ok, {counts['change']} "
          f"{'changed' if args.apply else 'to change'}, {counts['skip']} skipped, "
          f"{counts['error']} errors")
    if args.apply and counts["change"]:
        print(f"Backups: {backup_dir}")
    if not args.apply and pending:
        print("Dry run only. Repeat with --apply to write the changes.")
    if counts["error"]:
        return 2
    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
