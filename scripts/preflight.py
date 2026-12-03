#!/usr/bin/env python3
"""Report whether the hub and the two clusters are ready for the canary move."""

import argparse
import json
import subprocess
import sys

from configlib import CONFIG_PATH, load

WARNINGS = []
ERRORS = []

OPENSHIFT_FLOOR = "4.22"
VIRT_FLOOR = "4.22"
MTV_FLOOR = "2.12"


def run(args):
    completed = subprocess.run(args, check=False, text=True, capture_output=True)
    return completed.returncode, completed.stdout, completed.stderr


def oc(context, *args):
    return run(["oc", "--context", context, *args])


def say(message):
    print(message, flush=True)


def warn(message):
    WARNINGS.append(message)
    say(f"WARN  {message}")


def error(message):
    ERRORS.append(message)
    say(f"ERROR {message}")


def ok(message):
    say(f"ok    {message}")


def version_tuple(text):
    numbers = []
    for piece in text.lstrip("vV").replace("-", ".").split("."):
        if piece.isdigit():
            numbers.append(int(piece))
        elif numbers:
            break
    return tuple(numbers[:3])


def csv_versions(document):
    found = []
    for item in document.get("items", []):
        version = item.get("spec", {}).get("version", "")
        name = item.get("metadata", {}).get("name", "")
        phase = item.get("status", {}).get("phase", "")
        if version:
            found.append((name, version, phase))
    return found


def check_floor(label, found, floor, needle, strict):
    matches = [item for item in found if needle in item[0]]
    detail_missing = f"{label}: no {needle} ClusterServiceVersion found"
    if not matches:
        error(detail_missing) if strict else warn(detail_missing)
        return ""
    name, version, phase = matches[0]
    current = version_tuple(version)
    needed = version_tuple(floor)
    detail = f"{label}: {name} {version} ({phase}), floor {floor}"
    if phase != "Succeeded":
        message = detail + ", phase is not Succeeded"
        error(message) if strict else warn(message)
    elif current and current < needed:
        message = detail + ", older than the documented floor"
        error(message) if strict else warn(message)
    else:
        ok(detail)
    return version


def cluster_version(context):
    code, stdout, stderr = oc(context, "get", "clusterversion", "version", "-o", "json")
    if code != 0:
        return "", stderr.strip() or "ClusterVersion is not readable"
    document = json.loads(stdout)
    history = document.get("status", {}).get("history") or []
    for item in history:
        if item.get("state") == "Completed" and item.get("version"):
            return item["version"], ""
    desired = (document.get("status", {}).get("desired") or {}).get("version", "")
    if desired:
        return desired, ""
    return "", "ClusterVersion has no completed or desired version"


def check_openshift(context, label, strict):
    version, problem = cluster_version(context)
    if not version:
        message = f"{label}: {problem}"
        error(message) if strict else warn(message)
        return ""
    current = version_tuple(version)
    needed = version_tuple(OPENSHIFT_FLOOR)
    if current and needed and current < needed:
        error(f"{label}: OpenShift {version} is older than {OPENSHIFT_FLOOR}")
    else:
        ok(f"{label}: OpenShift {version} (floor {OPENSHIFT_FLOOR})")
    return version


def feature_gate(context, cluster_label, strict):
    code, stdout, stderr = oc(
        context,
        "get",
        "hyperconverged",
        "kubevirt-hyperconverged",
        "-n",
        "openshift-cnv",
        "-o",
        "json",
    )
    if code != 0:
        message = f"{cluster_label}: HyperConverged is not readable ({stderr.strip() or 'missing'})"
        error(message) if strict else warn(message)
        return
    document = json.loads(stdout)
    gates = document.get("spec", {}).get("featureGates") or {}
    value = gates.get("decentralizedLiveMigration", None)
    if value is False:
        error(f"{cluster_label}: spec.featureGates.decentralizedLiveMigration is false")
    elif value is True:
        ok(f"{cluster_label}: decentralizedLiveMigration is explicitly enabled")
    else:
        message = (
            f"{cluster_label}: set spec.featureGates.decentralizedLiveMigration "
            "on HyperConverged. MTV 2.12 still requires the gate on both clusters."
        )
        error(message) if strict else warn(message)
    code, stdout, _stderr = oc(context, "get", "kubevirt", "-n", "openshift-cnv", "-o", "json")
    if code == 0 and "DecentralizedLiveMigration" in stdout:
        ok(f"{cluster_label}: KubeVirt CR mentions DecentralizedLiveMigration")
    elif code == 0:
        warn(f"{cluster_label}: KubeVirt CR has no DecentralizedLiveMigration string; confirm the effective gate before the talk")


def provider_ready(config, strict):
    code, stdout, stderr = oc(
        config["hub_context"],
        "get",
        "providers.forklift.konveyor.io",
        "-n",
        config["provider_namespace"],
        "-o",
        "json",
    )
    if code != 0:
        message = f"MTV providers are not readable in {config['provider_namespace']} ({stderr.strip()})"
        error(message) if strict else warn(message)
        return
    document = json.loads(stdout)
    wanted = {config["source_provider"], config["destination_provider"]}
    seen = set()
    for item in document.get("items", []):
        name = item["metadata"]["name"]
        if name not in wanted:
            continue
        seen.add(name)
        conditions = item.get("status", {}).get("conditions") or []
        ready = next((condition for condition in conditions if condition.get("type") == "Ready"), None)
        if ready and ready.get("status") == "True":
            ok(f"provider {name} Ready")
        else:
            reason = "" if ready is None else ready.get("reason", "")
            warn(f"provider {name} is not Ready yet ({reason or 'no Ready condition'})")
    for name in sorted(wanted - seen):
        message = f"provider {name} is not in namespace {config['provider_namespace']}"
        error(message) if strict else warn(message)


def storage_class(context, name, label, strict):
    if not name or name == "REPLACE_ME":
        message = f"{label}: set storage_class in demo.config.yaml"
        error(message) if strict else warn(message)
        return
    code, _stdout, stderr = oc(context, "get", "storageclass", name)
    if code != 0:
        message = f"{label}: StorageClass {name} is missing ({stderr.strip()})"
        error(message) if strict else warn(message)
    else:
        ok(f"{label}: StorageClass {name}")


def canary(config, strict):
    code, stdout, _stderr = oc(
        config["source_context"],
        "get",
        "vmi",
        config["vm_name"],
        "-n",
        config["canary_namespace"],
        "-o",
        "json",
    )
    if code != 0:
        message = "canary VMI is not running on the source"
        error(message) if strict else warn(message)
        return
    document = json.loads(stdout)
    phase = document.get("status", {}).get("phase", "")
    if phase == "Running":
        ok(f"canary VMI phase is {phase}")
    else:
        message = f"canary VMI phase is {phase or 'unknown'}"
        error(message) if strict else warn(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    config = load(args.config)

    code, stdout, stderr = run(["oc", "config", "get-contexts", "-o", "name"])
    if code != 0:
        error(stderr.strip() or "oc config get-contexts failed")
        return finish()
    contexts = set(stdout.split())
    for key in ("hub_context", "source_context", "destination_context"):
        name = config[key]
        if name in contexts:
            ok(f"kubeconfig context {name}")
        else:
            error(f"kubeconfig is missing context {name}")

    if ERRORS:
        return finish()

    code, stdout, stderr = oc(config["hub_context"], "get", "managedclusters", "-o", "json")
    if code != 0:
        error(f"cannot list ManagedClusters ({stderr.strip()})")
        return finish()
    clusters = json.loads(stdout)
    available = {}
    for item in clusters.get("items", []):
        name = item["metadata"]["name"]
        conditions = item.get("status", {}).get("conditions") or []
        joined = next((condition.get("status") for condition in conditions if condition.get("type") == "ManagedClusterConditionAvailable"), "")
        available[name] = joined
    for key in ("source_cluster", "destination_cluster"):
        name = config[key]
        if available.get(name) == "True":
            ok(f"ManagedCluster {name} is Available")
        elif name in available:
            error(f"ManagedCluster {name} is not Available")
        else:
            error(f"ManagedCluster {name} is not on the hub")

    code, stdout, stderr = oc(
        config["hub_context"],
        "get",
        "multiclusterhub",
        "multiclusterhub",
        "-n",
        "open-cluster-management",
        "-o",
        "json",
    )
    if code != 0:
        message = f"MultiClusterHub is not readable ({stderr.strip()})"
        error(message) if args.strict else warn(message)
    else:
        components = json.loads(stdout).get("spec", {}).get("overrides", {}).get("components") or []
        enabled = {entry.get("name"): entry.get("enabled") for entry in components if isinstance(entry, dict)}
        for name in ("cnv-mtv-integrations", "fine-grained-rbac"):
            if enabled.get(name) is True:
                ok(f"MultiClusterHub component {name} is enabled")
            else:
                message = f"MultiClusterHub component {name} is not enabled"
                error(message) if args.strict else warn(message)

    code, stdout, stderr = oc(
        config["hub_context"],
        "get",
        "forkliftcontroller",
        "forklift-controller",
        "-n",
        "openshift-mtv",
        "-o",
        "json",
    )
    if code != 0:
        message = "ForkliftController is not in openshift-mtv yet"
        error(message) if args.strict else warn(message)
    else:
        flag = json.loads(stdout).get("spec", {}).get("feature_ocp_live_migration")
        if str(flag).lower() == "true":
            ok("ForkliftController feature_ocp_live_migration=true")
        else:
            message = f"ForkliftController feature_ocp_live_migration={flag!r}. The enable playbook sets it to true. An existing controller is not updated by the ACM addon."
            error(message) if args.strict else warn(message)

    cluster_versions = {}
    for context, label in (
        (config["hub_context"], "hub"),
        (config["source_context"], "source"),
        (config["destination_context"], "destination"),
    ):
        cluster_versions[context] = check_openshift(context, label, args.strict)

    provider_ready(config, args.strict)
    feature_gate(config["source_context"], config["source_cluster"], args.strict)
    feature_gate(config["destination_context"], config["destination_cluster"], args.strict)

    operator_versions = {}
    for context, namespace, label, needle, floor in (
        (config["hub_context"], "openshift-mtv", "MTV", "mtv-operator", MTV_FLOOR),
        (config["source_context"], "openshift-cnv", "source OpenShift Virtualization", "kubevirt-hyperconverged-operator", VIRT_FLOOR),
        (config["destination_context"], "openshift-cnv", "destination OpenShift Virtualization", "kubevirt-hyperconverged-operator", VIRT_FLOOR),
    ):
        code, stdout, stderr = oc(context, "get", "csv", "-n", namespace, "-o", "json")
        if code != 0:
            message = f"{label}: cannot list ClusterServiceVersions ({stderr.strip()})"
            error(message) if args.strict else warn(message)
            operator_versions[(context, needle)] = ""
            continue
        operator_versions[(context, needle)] = check_floor(
            label, csv_versions(json.loads(stdout)), floor, needle, args.strict
        )

    for context, label in (
        (config["source_context"], "source"),
        (config["destination_context"], "destination"),
    ):
        cluster = cluster_versions.get(context, "")
        virt = operator_versions.get((context, "kubevirt-hyperconverged-operator"), "")
        if not cluster or not virt:
            continue
        if version_tuple(cluster)[:2] != version_tuple(virt)[:2]:
            message = (
                f"{label}: OpenShift {cluster} and OpenShift Virtualization {virt} "
                "are different minor versions"
            )
            error(message) if args.strict else warn(message)
        else:
            ok(f"{label}: OpenShift and OpenShift Virtualization minor versions match")

    storage_class(config["source_context"], config["storage_class"], "source", args.strict)
    storage_class(config["destination_context"], config["destination_storage_class"], "destination", args.strict)
    canary(config, args.strict)

    say("")
    say("This demo expects OpenShift 4.22 or newer, OpenShift Virtualization 4.22 or newer at the same minor, and MTV 2.12 or newer.")
    say("ACM management connectivity does not create the KubeVirt state-transfer path between the nodes.")
    say("MTV 2.9 and earlier treat an OpenShift Virtualization migration as cold even when the plan says live.")
    return finish()


def finish():
    say("")
    say(f"{len(ERRORS)} error(s), {len(WARNINGS)} warning(s)")
    if ERRORS:
        raise SystemExit(1)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
