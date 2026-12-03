#!/usr/bin/env python3
"""Load the flat demo.config.yaml used by the playbooks and scripts."""

import argparse
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "demo.config.yaml"

REQUIRED = (
    "hub_context",
    "source_context",
    "destination_context",
    "source_cluster",
    "destination_cluster",
    "provider_namespace",
    "source_provider",
    "destination_provider",
    "canary_namespace",
    "vm_name",
    "plan_name",
    "container_disk",
    "storage_class",
    "destination_storage_class",
    "storage_access_mode",
    "network_type",
    "source_network",
    "destination_network",
    "source_network_namespace",
    "destination_network_namespace",
    "probe_interval",
)


def load(path=CONFIG_PATH):
    path = Path(path)
    if not path.is_file():
        raise SystemExit(f"Missing {path}. Start from demo.config.yaml in the repo root.")
    data = {}
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            raise SystemExit(f"{path}:{line_number}: expected key: value")
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip("'\"")
    missing = [key for key in REQUIRED if key not in data]
    if missing:
        raise SystemExit(f"{path} is missing keys: {', '.join(missing)}")
    if not data["source_provider"]:
        data["source_provider"] = data["source_cluster"] + "-mtv"
    if not data["destination_provider"]:
        data["destination_provider"] = data["destination_cluster"] + "-mtv"
    if not data["destination_storage_class"]:
        data["destination_storage_class"] = data["storage_class"]
    return data


def shell(data):
    lines = []
    for key in REQUIRED:
        lines.append(f"{key}={shlex.quote(data[key])}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", action="store_true", help="print sh assignments")
    parser.add_argument("--config", default=str(CONFIG_PATH))
    args = parser.parse_args()
    data = load(args.config)
    if args.shell:
        print(shell(data))
        return
    for key in REQUIRED:
        print(f"{key}={data[key]}")


if __name__ == "__main__":
    main()
