#!/usr/bin/env python3
"""Probe the canary and report the client gap and whether the guest kept running.

With a source URL and a destination URL, the probe stays on the source until
several requests fail, then follows the destination Route. Ctrl-C prints the summary.
"""

import argparse
import csv
import json
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from configlib import CONFIG_PATH, ROOT, load

SAMPLES = []
STOP = False


def now():
    return time.time()


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).astimezone().strftime("%H:%M:%S.%f")[:-3]


def request_once(url, timeout):
    started = now()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read().decode("utf-8")
        payload = json.loads(body)
        return {
            "t": started,
            "url": url,
            "ok": True,
            "boot_id": str(payload.get("boot_id", "")),
            "pid": str(payload.get("pid", "")),
            "mem": int(payload.get("mem_counter", 0)),
            "disk": int(payload.get("disk_counter", 0)),
            "state_disk": str(payload.get("state_disk", "")),
            "error": "",
        }
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
        return {
            "t": started,
            "url": url,
            "ok": False,
            "boot_id": "",
            "pid": "",
            "mem": "",
            "disk": "",
            "state_disk": "",
            "error": str(exc).replace("\n", " "),
        }


def summarize(samples):
    successes = [sample for sample in samples if sample["ok"]]
    failures = [sample for sample in samples if not sample["ok"]]
    lines = []
    lines.append("Canary probe")
    lines.append(f"  samples: {len(samples)} ({len(successes)} ok, {len(failures)} failed)")
    if not successes:
        lines.append("  longest gap: n/a")
        lines.append("  guest kept running state: no (no successful response)")
        return "\n".join(lines)

    longest = 0.0
    pair = None
    for previous, current in zip(successes, successes[1:]):
        delta = current["t"] - previous["t"]
        if delta > longest:
            longest = delta
            pair = (previous, current)
    if pair is None:
        lines.append("  longest gap: n/a (only one success)")
    else:
        lines.append(
            f"  longest gap between successes: {longest:.2f}s"
            f" ({stamp(pair[0]['t'])} -> {stamp(pair[1]['t'])})"
        )

    boot_ids = sorted({sample["boot_id"] for sample in successes})
    pids = sorted({sample["pid"] for sample in successes})
    mems = [sample["mem"] for sample in successes]
    disks = [sample["disk"] for sample in successes if sample["state_disk"] == "mounted"]
    lines.append(f"  boot_id values: {', '.join(boot_ids)}")
    lines.append(f"  pid values: {', '.join(pids)}")
    lines.append(f"  mem_counter: {mems[0]} -> {mems[-1]}")
    if disks:
        lines.append(f"  disk_counter: {disks[0]} -> {disks[-1]} (state disk mounted)")
    else:
        lines.append("  disk_counter: state disk was not mounted")

    mem_continued = all(current > previous for previous, current in zip(mems, mems[1:])) or len(mems) == 1
    disk_continued = all(current > previous for previous, current in zip(disks, disks[1:])) or len(disks) <= 1
    kept = len(boot_ids) == 1 and len(pids) == 1 and mem_continued and disk_continued
    if kept:
        lines.append("  guest kept running state: yes")
    else:
        reasons = []
        if len(boot_ids) != 1:
            reasons.append("boot_id changed")
        if len(pids) != 1:
            reasons.append("pid changed")
        if not mem_continued:
            reasons.append("mem_counter reset")
        if not disk_continued:
            reasons.append("disk_counter reset")
        lines.append(f"  guest kept running state: no ({', '.join(reasons)})")
    lines.append("  A running guest can still drop client connections at cutover. The gap above is that loss.")
    return "\n".join(lines)


def write_csv(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=("timestamp", "url", "ok", "boot_id", "pid", "mem_counter", "disk_counter", "state_disk", "error"),
        )
        writer.writeheader()
        for sample in samples:
            writer.writerow(
                {
                    "timestamp": stamp(sample["t"]),
                    "url": sample["url"],
                    "ok": sample["ok"],
                    "boot_id": sample["boot_id"],
                    "pid": sample["pid"],
                    "mem_counter": sample["mem"],
                    "disk_counter": sample["disk"],
                    "state_disk": sample["state_disk"],
                    "error": sample["error"],
                }
            )


def discover_route(context, namespace, name):
    completed = subprocess.run(
        [
            "oc",
            "--context",
            context,
            "-n",
            namespace,
            "get",
            "route",
            name,
            "-o",
            "jsonpath={.spec.host}",
        ],
        check=False,
        text=True,
        capture_output=True,
    )
    host = completed.stdout.strip()
    if completed.returncode != 0 or not host:
        detail = completed.stderr.strip() or "route has no host"
        raise SystemExit(f"could not read route {name} in {namespace} on context {context}: {detail}")
    return f"http://{host}/"


def finish(output):
    print()
    print(summarize(SAMPLES))
    if output and SAMPLES:
        write_csv(output, SAMPLES)
        print(f"  wrote {output}")


def handle_signal(signum, _frame):
    del signum
    global STOP
    STOP = True


def self_test():
    base = 1_700_000_000.0
    steady = [
        {"t": base + index, "ok": True, "boot_id": "boot", "pid": "10", "mem": index + 1, "disk": index + 1, "state_disk": "mounted", "url": "http://src", "error": ""}
        for index in range(4)
    ]
    steady_text = summarize(steady)
    if "guest kept running state: yes" not in steady_text:
        raise SystemExit("self-test failed: steady guest should count as kept running")

    migrated = [
        {"t": base, "ok": True, "boot_id": "boot", "pid": "10", "mem": 20, "disk": 20, "state_disk": "mounted", "url": "http://src", "error": ""},
        {"t": base + 0.2, "ok": False, "boot_id": "", "pid": "", "mem": "", "disk": "", "state_disk": "", "url": "http://src", "error": "refused"},
        {"t": base + 3.4, "ok": True, "boot_id": "boot", "pid": "10", "mem": 21, "disk": 21, "state_disk": "mounted", "url": "http://dst", "error": ""},
    ]
    migrated_text = summarize(migrated)
    if "guest kept running state: yes" not in migrated_text or "3.40s" not in migrated_text:
        raise SystemExit(f"self-test failed: live cutover\n{migrated_text}")

    rebooted = [
        {"t": base, "ok": True, "boot_id": "boot-a", "pid": "10", "mem": 20, "disk": 20, "state_disk": "mounted", "url": "http://src", "error": ""},
        {"t": base + 8, "ok": True, "boot_id": "boot-b", "pid": "11", "mem": 1, "disk": 21, "state_disk": "mounted", "url": "http://dst", "error": ""},
    ]
    rebooted_text = summarize(rebooted)
    if "guest kept running state: no" not in rebooted_text or "boot_id changed" not in rebooted_text:
        raise SystemExit(f"self-test failed: reboot should be visible\n{rebooted_text}")
    print("probe self-test passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--source", default="")
    parser.add_argument("--dest", default="")
    parser.add_argument("--interval", default="")
    parser.add_argument("--fail-threshold", type=int, default=5)
    parser.add_argument("--duration", type=float, default=0)
    parser.add_argument("--output", default="")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return

    config = load(args.config)
    source = args.source or discover_route(config["source_context"], config["canary_namespace"], config["vm_name"])
    dest = args.dest or discover_route(config["destination_context"], config["canary_namespace"], config["vm_name"])
    interval = float(args.interval or config["probe_interval"])
    output = Path(args.output) if args.output else ROOT / "logs" / f"probe-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    timeout = min(1.0, max(interval, 0.2))

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    print(f"source {source}")
    print(f"destination {dest}")
    print(f"interval {interval}s, switch after {args.fail_threshold} consecutive source failures")
    print("Ctrl-C prints the gap, boot_id, pid, and counters")

    current = source
    failures = 0
    switched = False
    started = now()
    while not STOP:
        if args.duration and now() - started >= args.duration:
            break
        sample = request_once(current, timeout)
        SAMPLES.append(sample)
        if sample["ok"]:
            failures = 0
            print(
                f"{stamp(sample['t'])} ok boot={sample['boot_id'][:8]} pid={sample['pid']}"
                f" mem={sample['mem']} disk={sample['disk']} disk_state={sample['state_disk']}",
                flush=True,
            )
        else:
            failures += 1
            print(f"{stamp(sample['t'])} FAIL {sample['error']}", flush=True)
            if not switched and current == source and failures >= args.fail_threshold:
                current = dest
                switched = True
                failures = 0
                print(f"{stamp(now())} following destination {dest}", flush=True)
        elapsed = now() - sample["t"]
        remaining = interval - elapsed
        if remaining > 0 and not STOP:
            time.sleep(remaining)
    finish(output)


if __name__ == "__main__":
    main()
