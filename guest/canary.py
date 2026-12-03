#!/usr/bin/env python3
"""HTTP canary that runs inside the guest.

A client compares boot_id, pid, and mem_counter across the move. Those stay
continuous when KubeVirt transfers the running guest. They reset when the
guest boots again, which is what a cold or warm cutover does.
"""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"
STATE_DIR = "/var/lib/canary"
STATE_FILE = os.path.join(STATE_DIR, "counter")
PORT = 8080

boot_id = open(BOOT_ID_PATH, encoding="utf-8").read().strip()
pid = os.getpid()
started = time.time()
mem_counter = 0


def disk_tick():
    mounted = os.path.ismount(STATE_DIR)
    path = STATE_FILE if mounted else "/tmp/canary-counter"
    try:
        with open(path, encoding="utf-8") as handle:
            value = int(handle.read().strip() or "0")
    except (OSError, ValueError):
        value = 0
    value += 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(str(value))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    return value, mounted


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        global mem_counter
        mem_counter += 1
        disk_counter, mounted = disk_tick()
        payload = {
            "vm": os.environ.get("CANARY_NAME", "canary"),
            "boot_id": boot_id,
            "pid": pid,
            "mem_counter": mem_counter,
            "disk_counter": disk_counter,
            "state_disk": "mounted" if mounted else "missing",
            "uptime_seconds": int(time.time() - started),
            "hostname": os.uname().nodename,
        }
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


def main():
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
