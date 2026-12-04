#!/usr/bin/env python3
"""Check that everything the app needs is in place, and say what to do when it is not.

    python3 scripts/doctor.py            the full report
    python3 scripts/doctor.py --quiet    only what is wrong (a Codespace runs this every time it starts)
    python3 scripts/doctor.py --json     the same checks as JSON

It reads apps/api/.env like the API does, so it checks the settings the API will really use. It works before
the Python packages are installed (it then says they are missing). Exit code 1 when something that must work does not.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))


def load_env(path: Path) -> None:
    """Put KEY=VALUE lines of a .env file into the environment, without overriding what is already set."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quiet", action="store_true", help="print only warnings and failures")
    parser.add_argument("--json", action="store_true", help="print the checks as JSON")
    args = parser.parse_args(argv)

    load_env(ROOT / "apps" / "api" / ".env")
    from app.config import get_settings
    from app.system_check import FAIL, OK, WARN, run_checks, summarize

    checks = run_checks(get_settings())
    summary = summarize(checks)
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if summary["ok"] else 1

    marks = {OK: "ok  ", WARN: "warn", FAIL: "FAIL"}
    shown = [c for c in checks if not (args.quiet and c.status == OK)]
    if not (args.quiet and not shown):
        print("System check")
    for check in shown:
        print(f"  {marks[check.status]}  {check.label}: {check.detail}")
        if check.status != OK and check.fix:
            print(f"        what to do: {check.fix}")
    if summary["ok"]:
        if not args.quiet:
            print(f"\nNothing that must work is broken ({summary['warnings']} optional item(s) to look at).")
    else:
        print(f"\n{summary['failed']} thing(s) must be fixed before the app can do its work.")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
