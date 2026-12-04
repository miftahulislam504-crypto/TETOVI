#!/usr/bin/env python3
"""Run a command and report how long it took and the most memory it and everything it started used at once.

    python3 scripts/run_measured.py out/render10.json -- npx remotion render ...

Memory is the sum of the resident memory of the command and all its descendants (Chrome starts many processes),
sampled twice a second. It is the number that decides whether a GitHub runner has enough.
"""
import json
import os
import subprocess
import sys
import threading
import time


def descendants(root: int) -> list:
    children = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat") as handle:
                rest = handle.read().rsplit(")", 1)[1].split()
            children.setdefault(int(rest[1]), []).append(int(entry))
        except (OSError, IndexError):
            continue
    found, queue = [root], [root]
    while queue:
        for child in children.get(queue.pop(), []):
            found.append(child)
            queue.append(child)
    return found


def resident_mb(pids: list) -> float:
    total = 0
    for pid in pids:
        try:
            with open(f"/proc/{pid}/statm") as handle:
                total += int(handle.read().split()[1])
        except (OSError, IndexError):
            continue
    return total * os.sysconf("SC_PAGE_SIZE") / 1024 / 1024


def main() -> int:
    if "--" not in sys.argv:
        print(__doc__)
        return 2
    split = sys.argv.index("--")
    report_path, command = sys.argv[1], sys.argv[split + 1:]
    peak = {"mb": 0.0}
    stop = threading.Event()
    process = subprocess.Popen(command)

    def sample():
        while not stop.is_set():
            peak["mb"] = max(peak["mb"], resident_mb(descendants(process.pid)))
            stop.wait(0.5)

    watcher = threading.Thread(target=sample, daemon=True)
    started = time.monotonic()
    watcher.start()
    code = process.wait()
    seconds = time.monotonic() - started
    stop.set()
    watcher.join()
    report = {"command": " ".join(command), "exit_code": code, "wall_seconds": round(seconds, 1),
              "peak_memory_mb": round(peak["mb"]), "cpu_cores": os.cpu_count()}
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
