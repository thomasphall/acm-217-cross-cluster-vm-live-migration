#!/usr/bin/env python3
"""Run a command until it exits 0 or the timeout elapses."""

import argparse
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise SystemExit("usage: wait_for.py --timeout SECONDS --interval SECONDS -- command...")
    deadline = time.time() + args.timeout
    attempt = 0
    while True:
        attempt += 1
        print(f"[wait {attempt}] {' '.join(command)}", flush=True)
        completed = subprocess.run(command, check=False)
        if completed.returncode == 0:
            return
        remaining = deadline - time.time()
        if remaining <= 0:
            raise SystemExit(f"timed out after {args.timeout}s: {' '.join(command)}")
        time.sleep(min(args.interval, remaining))


if __name__ == "__main__":
    main()
