#!/usr/bin/env python3
"""Merge ACM virtualization components into a MultiClusterHub by name.

Reads a MultiClusterHub JSON document on stdin. Writes a JSON merge patch to
stdout. The patch contains the full components list so the merge replaces
that array with an equivalent list, instead of dropping unrelated overrides.
"""

import json
import sys

WANTED = ("cnv-mtv-integrations", "fine-grained-rbac")


def merge(document):
    components = list(
        document.get("spec", {}).get("overrides", {}).get("components") or []
    )
    merged = []
    seen = set()
    notes = []
    for entry in components:
        if not isinstance(entry, dict) or "name" not in entry:
            merged.append(entry)
            continue
        name = entry["name"]
        if name in WANTED:
            updated = dict(entry)
            was = updated.get("enabled")
            updated["enabled"] = True
            merged.append(updated)
            seen.add(name)
            notes.append(f"{name}: enabled (was {was})")
        else:
            merged.append(entry)
            notes.append(f"{name}: unchanged")
    for name in WANTED:
        if name not in seen:
            merged.append({"name": name, "enabled": True})
            notes.append(f"{name}: added")
    if len(merged) < len(components):
        raise SystemExit("refusing to write a shorter MultiClusterHub components list")
    return {"spec": {"overrides": {"components": merged}}}, notes


def main():
    document = json.load(sys.stdin)
    patch, notes = merge(document)
    print("MultiClusterHub components after merge:", file=sys.stderr)
    for note in notes:
        print(f"  {note}", file=sys.stderr)
    json.dump(patch, sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
