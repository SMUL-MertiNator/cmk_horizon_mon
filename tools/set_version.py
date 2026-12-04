#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# set_version.py - Set the common extension version in the file headers
#
# Usage (as the Checkmk site user, from any directory):
#   python3 set_version.py --check                 # show the current versions
#   python3 set_version.py 0.1.4                   # dry run: show what would change
#   python3 set_version.py 0.1.4 --apply           # write the changes
#   python3 set_version.py 0.1.4 --apply --base /path/to/site/home
#
# What is changed (per file, exactly one place each):
#   - the header line "# Version X.Y.Z - ..." within the first 40 lines
#   - in horizon_mon.po additionally "Project-Id-Version: horizon_mon X.Y.Z"
#
# What is NOT changed on purpose:
#   - the historical remarks in the header ("As of 0.1.3, ...")
#   - any other text in the files
# Line endings (LF/CRLF) and a possible UTF-8 BOM stay as they are.

import argparse
import re
import sys
from pathlib import Path

PY_BASE = "local/lib/python3/cmk_addons/plugins/horizon_mon"

FILES = [
    "local/lib/python3/cmk/base/cee/plugins/bakery/horizon_mon_bakery_config.py",
    PY_BASE + "/agent_based/horizon_mon_machine_states.py",
    PY_BASE + "/agent_based/horizon_mon_pool_usage.py",
    PY_BASE + "/agent_based/horizon_mon_uag.py",
    PY_BASE + "/agent_based/horizon_mon_licence.py",
    PY_BASE + "/agent_based/horizon_mon_maintenance.py",
    PY_BASE + "/rulesets/horizon_mon_bakery_rule.py",
    PY_BASE + "/rulesets/horizon_mon_machine_states_rules.py",
    PY_BASE + "/rulesets/horizon_mon_uag_rule.py",
    PY_BASE + "/rulesets/horizon_mon_licence.py",
    PY_BASE + "/rulesets/horizon_mon_maintenance.py",
    PY_BASE + "/graphing/horizon_mon_pools.py",
    PY_BASE + "/graphing/horizon_mon_uag.py",
    PY_BASE + "/graphing/horizon_mon_licence.py",
    "local/share/check_mk/agents/windows/plugins/horizon_mon_pool_usage.ps1",
    "local/share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/horizon_mon.po",
]

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
HEADER_RE = re.compile(r"^(#\s*Version\s+)(\d+\.\d+\.\d+)(\s+-\s.*)$")
PO_RE = re.compile(r'^("Project-Id-Version:\s*horizon_mon\s+)(\d+\.\d+\.\d+)(\\n".*)$')
HEADER_LINES = 40


def split_eol(line):
    """Split a line into text and its line ending (keeps LF/CRLF)."""
    for eol in ("\r\n", "\n", "\r"):
        if line.endswith(eol):
            return line[: -len(eol)], eol
    return line, ""


def process(text, new_version, is_po):
    """Return (new_text, found_versions). found_versions = [(line_no, old)]."""
    lines = text.splitlines(keepends=True)
    found = []
    header_done = False
    for idx, raw in enumerate(lines):
        body, eol = split_eol(raw)
        if not header_done and idx < HEADER_LINES:
            m = HEADER_RE.match(body.lstrip("\ufeff"))
            if m:
                bom = "\ufeff" if body.startswith("\ufeff") else ""
                found.append((idx + 1, m.group(2)))
                lines[idx] = bom + m.group(1) + new_version + m.group(3) + eol
                header_done = True
                continue
        if is_po:
            m = PO_RE.match(body)
            if m:
                found.append((idx + 1, m.group(2)))
                lines[idx] = m.group(1) + new_version + m.group(3) + eol
    return "".join(lines), found


def main():
    ap = argparse.ArgumentParser(description="Set the horizon_mon version in all file headers.")
    ap.add_argument("version", nargs="?", help="new version, e.g. 0.1.4")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--check", action="store_true", help="only show the current versions")
    ap.add_argument("--base", default=str(Path.home()), help="site home directory (default: ~)")
    args = ap.parse_args()

    if not args.check:
        if not args.version or not VERSION_RE.match(args.version):
            ap.error("please give a version like 0.1.4 (or use --check)")

    base = Path(args.base)
    errors = 0
    seen = set()

    for rel in FILES:
        path = base / rel
        name = path.name
        if not path.is_file():
            print(f"MISSING   {rel}")
            errors += 1
            continue
        text = path.read_bytes().decode("utf-8")
        is_po = name.endswith(".po")
        new_text, found = process(text, args.version or "0.0.0", is_po)
        expected = 2 if is_po else 1
        if len(found) != expected:
            print(f"ERROR     {name}: found {len(found)} version place(s), expected {expected}")
            errors += 1
            continue
        old_versions = sorted({v for _, v in found})
        seen.update(old_versions)
        where = ", ".join(f"line {n}: {v}" for n, v in found)
        if args.check:
            print(f"{','.join(old_versions):8}  {name}  ({where})")
            continue
        if new_text == text:
            print(f"UNCHANGED {name}  (already {args.version})")
            continue
        print(f"{'WRITE    ' if args.apply else 'WOULD    '} {name}  ({where} -> {args.version})")
        if args.apply:
            path.write_bytes(new_text.encode("utf-8"))

    if args.check:
        if len(seen) > 1:
            print(f"\nINCONSISTENT: versions found: {', '.join(sorted(seen))}")
            return 1
        print(f"\nAll files carry the same version: {', '.join(sorted(seen)) or '-'}")
    elif not args.apply:
        print("\nDry run only. Add --apply to write the changes.")
    else:
        print("\nDone. Next steps: recompile the .mo (if you ship the .po), then run: cmk -R")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

