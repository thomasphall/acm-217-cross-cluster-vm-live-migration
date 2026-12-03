#!/usr/bin/env python3
"""Render demo manifests from demo.config.yaml into a destination directory."""

import argparse
from pathlib import Path

from configlib import CONFIG_PATH, ROOT, load

GUEST = ROOT / "guest"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def literal(text: str, indent: int) -> str:
    pad = " " * indent
    body = text.replace("\r\n", "\n")
    if body.startswith("\n"):
        body = body[1:]
    if not body.endswith("\n"):
        body += "\n"
    lines = body.split("\n")[:-1]
    rendered = "\n".join(pad + line if line else "" for line in lines)
    return "|\n" + rendered + "\n"


def network_entry(name, network_type, namespace, indent):
    lines = [f"{' ' * indent}type: {network_type}", f"{' ' * indent}name: {name}"]
    if network_type == "multus":
        if not namespace:
            raise SystemExit(f"network_type multus requires a namespace for network {name}")
        lines.append(f"{' ' * indent}namespace: {namespace}")
    return "\n".join(lines)


def render(config, dest: Path) -> None:
    namespace = config["canary_namespace"]
    vm_name = config["vm_name"]
    plan = config["plan_name"]
    provider_namespace = config["provider_namespace"]
    header = (
        "# Generated from demo.config.yaml by scripts/render.py.\n"
        "# Playbooks apply the copy under rendered/. Edit demo.config.yaml and re-render.\n"
    )

    write(
        dest / "both" / "namespace.yaml",
        f"""{header}apiVersion: v1
kind: Namespace
metadata:
  name: {namespace}
  labels:
    app: {vm_name}
""",
    )
    write(
        dest / "both" / "service.yaml",
        f"""{header}apiVersion: v1
kind: Service
metadata:
  name: {vm_name}
  namespace: {namespace}
  labels:
    app: {vm_name}
spec:
  selector:
    app: {vm_name}
  ports:
    - name: http
      port: 8080
      targetPort: 8080
""",
    )
    write(
        dest / "both" / "route.yaml",
        f"""{header}apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: {vm_name}
  namespace: {namespace}
  labels:
    app: {vm_name}
spec:
  to:
    kind: Service
    name: {vm_name}
  port:
    targetPort: http
""",
    )
    write(
        dest / "source" / "persistentvolumeclaim.yaml",
        f"""{header}apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {vm_name}-state
  namespace: {namespace}
spec:
  accessModes:
    - {config["storage_access_mode"]}
  resources:
    requests:
      storage: 1Gi
  storageClassName: {config["storage_class"]}
""",
    )

    service = (GUEST / "canary.service").read_text(encoding="utf-8")
    service = service.replace("CANARY_NAME=canary", f"CANARY_NAME={vm_name}")
    program = (GUEST / "canary.py").read_text(encoding="utf-8")
    bootstrap = (GUEST / "bootstrap.sh").read_text(encoding="utf-8")
    user_data = "\n".join(
        [
            "#cloud-config",
            f"hostname: {vm_name}",
            "manage_etc_hosts: true",
            "package_update: false",
            "ssh_pwauth: false",
            "write_files:",
            "  - path: /usr/local/bin/canary.py",
            "    permissions: '0755'",
            "    content: " + literal(program, 6),
            "  - path: /etc/systemd/system/canary.service",
            "    content: " + literal(service, 6),
            "  - path: /usr/local/bin/canary-bootstrap.sh",
            "    permissions: '0755'",
            "    content: " + literal(bootstrap, 6),
            "runcmd:",
            "  - [ /usr/local/bin/canary-bootstrap.sh ]",
            "",
        ]
    )
    write(
        dest / "source" / "virtualmachine.yaml",
        f"""{header}# Applied once to the source cluster. runStrategy stays Always so the canary
# is powered on for the demo. If OpenShift GitOps owns this VirtualMachine,
# set runStrategy to Manual or pause that Application before cutover.
# Otherwise GitOps can start the source again after MTV stops it, and the
# two guests will diverge.
apiVersion: kubevirt.io/v1
kind: VirtualMachine
metadata:
  name: {vm_name}
  namespace: {namespace}
  labels:
    app: {vm_name}
spec:
  runStrategy: Always
  template:
    metadata:
      labels:
        app: {vm_name}
        kubevirt.io/vm: {vm_name}
    spec:
      domain:
        cpu:
          cores: 2
        resources:
          requests:
            memory: 2Gi
        memory:
          guest: 2Gi
        devices:
          interfaces:
            - name: default
              masquerade: {{}}
              ports:
                - name: http
                  port: 8080
                  protocol: TCP
          disks:
            - name: rootdisk
              bootOrder: 1
              disk:
                bus: virtio
            - name: cloudinit
              disk:
                bus: virtio
            - name: state
              serial: canarystate
              disk:
                bus: virtio
      networks:
        - name: default
          pod: {{}}
      volumes:
        - name: rootdisk
          containerDisk:
            image: {config["container_disk"]}
        - name: cloudinit
          cloudInitNoCloud:
            userData: {literal(user_data, 14)}
        - name: state
          persistentVolumeClaim:
            claimName: {vm_name}-state
""",
    )

    source_net = network_entry(
        config["source_network"],
        config["network_type"],
        config["source_network_namespace"],
        8,
    )
    dest_net = network_entry(
        config["destination_network"],
        config["network_type"],
        config["destination_network_namespace"],
        8,
    )
    write(
        dest / "plan" / "networkmap.yaml",
        f"""{header}apiVersion: forklift.konveyor.io/v1beta1
kind: NetworkMap
metadata:
  name: {plan}
  namespace: {provider_namespace}
spec:
  provider:
    source:
      name: {config["source_provider"]}
      namespace: {provider_namespace}
    destination:
      name: {config["destination_provider"]}
      namespace: {provider_namespace}
  map:
    - source:
{source_net}
      destination:
{dest_net}
""",
    )
    write(
        dest / "plan" / "storagemap.yaml",
        f"""{header}apiVersion: forklift.konveyor.io/v1beta1
kind: StorageMap
metadata:
  name: {plan}
  namespace: {provider_namespace}
spec:
  provider:
    source:
      name: {config["source_provider"]}
      namespace: {provider_namespace}
    destination:
      name: {config["destination_provider"]}
      namespace: {provider_namespace}
  map:
    - source:
        name: {config["storage_class"]}
      destination:
        storageClass: {config["destination_storage_class"]}
        accessMode: {config["storage_access_mode"]}
""",
    )
    write(
        dest / "plan" / "plan.yaml",
        f"""{header}apiVersion: forklift.konveyor.io/v1beta1
kind: Plan
metadata:
  name: {plan}
  namespace: {provider_namespace}
spec:
  type: live
  targetNamespace: {namespace}
  provider:
    source:
      name: {config["source_provider"]}
      namespace: {provider_namespace}
    destination:
      name: {config["destination_provider"]}
      namespace: {provider_namespace}
  map:
    network:
      name: {plan}
      namespace: {provider_namespace}
    storage:
      name: {plan}
      namespace: {provider_namespace}
  vms:
    - name: {vm_name}
      namespace: {namespace}
""",
    )
    write(
        dest / "start" / "migration.yaml",
        f"""{header}# Creating this object starts the live migration. Apply it when the probe is running.
apiVersion: forklift.konveyor.io/v1beta1
kind: Migration
metadata:
  name: {plan}
  namespace: {provider_namespace}
spec:
  plan:
    name: {plan}
    namespace: {provider_namespace}
""",
    )

    for cluster, filename in (
        (config["source_cluster"], "managedcluster-source.patch.yaml"),
        (config["destination_cluster"], "managedcluster-destination.patch.yaml"),
    ):
        write(
            dest / "hub" / filename,
            f"""# JSON patch for ManagedCluster {cluster}.
# Cluster registration owns this object. Put the patch in the overlay that
# already lists the ManagedCluster as a resource. The enable playbook labels
# the live object directly so the demo does not replace that object.
# Target:
#   group: cluster.open-cluster-management.io
#   version: v1
#   kind: ManagedCluster
#   name: {cluster}
- op: add
  path: /metadata/labels/acm~1cnv-operator-install
  value: "true"
""",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--dest", default=str(ROOT / "rendered"))
    args = parser.parse_args()
    config = load(args.config)
    dest = Path(args.dest)
    render(config, dest)
    print(f"rendered manifests in {dest}")


if __name__ == "__main__":
    main()
