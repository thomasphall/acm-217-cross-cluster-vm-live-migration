# ACM 2.17 cross-cluster VM live migration demo

Cloneable lab for the walkthrough in [Cross-Cluster VM Live Migration with ACM 2.17](https://thomasphall.github.io/posts/acm-217-cross-cluster-vm-live-migration/).

## What this proves

That a running VM can be live migrated between two ACM-managed OpenShift Virtualization clusters, and that two separate questions can be measured while it happens: whether the guest kept its running state (boot ID, process and counters from the in-guest canary) and how long the client lost service (the probe's longest gap between successes).

The demo moves one running canary from `virt-east` to `virt-west` and answers the two questions in the post:

- Did the guest keep its running state?
- How long did the client lose service?

Run this on OpenShift 4.22 or newer. The hub and both managed clusters need that floor. OpenShift Virtualization must be 4.22 or newer and the same minor version as the cluster it runs on. MTV 2.12 is the release whose support matrix includes OpenShift 4.22, so use MTV 2.12 or newer. Cross-cluster live migration is generally available as of OpenShift Virtualization 4.21.1. MTV 2.9 and earlier still perform a cold migration when the source and destination are OpenShift Virtualization, even if the plan says live.

## What you need

- An ACM 2.17 hub on OpenShift 4.22 or newer. `fine-grained-rbac` expects a self-managed hub and the same user and group identities on the hub and the managed clusters.
- Two managed clusters on OpenShift 4.22 or newer, with OpenShift Virtualization at the same minor version. The sample names are `virt-east` and `virt-west`.
- kubeconfig contexts named in `demo.config.yaml`. The sample contexts are `hub`, `virt-east`, and `virt-west`.
- A StorageClass on each cluster for a 1Gi state disk.
- Room for a 2 vCPU, 2Gi Fedora guest, and a route from your laptop to both cluster apps domains.
- A migration network between the nodes. ACM management connectivity does not create that path.
- `oc` and `python3` on the machine you present from.

Labeling a managed cluster `acm/cnv-operator-install=true` makes ACM install OpenShift Virtualization there, and enabling `cnv-mtv-integrations` installs MTV on the hub. If another subscription already owns either operator, reconcile that owner before you opt in.

MTV 2.12 still requires `spec.featureGates.decentralizedLiveMigration: true` on the `HyperConverged` object of both clusters. `./demo day-before` fails its strict preflight until that field is true. Set it through the configuration that owns `HyperConverged`, or merge it on each cluster:

```bash
oc --context virt-east -n openshift-cnv patch hyperconverged kubevirt-hyperconverged \
  --type=merge -p '{"spec":{"featureGates":{"decentralizedLiveMigration":true}}}'
oc --context virt-west -n openshift-cnv patch hyperconverged kubevirt-hyperconverged \
  --type=merge -p '{"spec":{"featureGates":{"decentralizedLiveMigration":true}}}'
```

## Day before the meetup

Edit `demo.config.yaml`. Set `storage_class` to a class that exists on the source. Set `destination_storage_class` when the destination class has a different name.

```bash
./demo setup
./demo preflight
./demo day-before
```

`day-before` merges the hub component list, labels the two managed clusters, waits for MTV and OpenShift Virtualization, starts the canary, and creates the live `Plan`. It does not create the `Migration`.

Operator install is the long step. Give it time before you are in front of the room.

Confirm the canary with the URL printed at the end of `./demo canary`. A healthy body looks like this:

```json
{"vm":"canary","boot_id":"...","pid":742,"mem_counter":12,"disk_counter":12,"state_disk":"mounted","uptime_seconds":40,"hostname":"canary"}
```

`boot_id` and `pid` come from the running guest. `mem_counter` lives in that process. `disk_counter` is on the state PVC. A live move keeps all of them. A reboot changes `boot_id` and `pid` and starts `mem_counter` over.

## During the talk

Use three terminals.

```bash
./demo probe
./demo watch-hub
./demo watch-both
```

When the probe is printing successes, start the move:

```bash
./demo migrate
```

`probe` stays on the source Route until several requests fail, then follows the destination Route. Ctrl-C prints the longest gap between successes and whether the guest kept its running state.

`watch-hub` is `oc get plan,migration -w` in the MTV provider namespace. `watch-source` and `watch-destination` are `oc get vmi,vmim -w` on each cluster. `watch-both` polls both when you only have one extra terminal.

`./demo status` prints the same objects once.

The client gap and the guest result are different facts. The guest can keep running while connections reset at cutover.

## After the destination is serving writes

Leave the source virtual machine stopped. Starting it again creates a second guest with its own disk. A move back needs a new preflight and a decision about which copy is authoritative.

If OpenShift GitOps owns the canary, pause that Application or set `runStrategy: Manual` before the cutover. With `Always`, a reconcile can start the source after MTV stops it.

## GitOps notes from the post

`gitops/hub/multiclusterhub-components.yaml` shows the two component entries. The enable playbook does not apply that file. It reads the live `MultiClusterHub` and writes back the full `spec.overrides.components` list with `cnv-mtv-integrations` and `fine-grained-rbac` enabled, so other overrides stay.

`gitops/hub/managedcluster-virt-east.patch.yaml` and `managedcluster-virt-west.patch.yaml` are the JSON patches from the post. Put them on the overlay that already contains those `ManagedCluster` objects. This patch needs an existing `metadata.labels` map. The `~1` escapes the slash in `acm/cnv-operator-install`.

```yaml
patches:
  - target:
      group: cluster.open-cluster-management.io
      version: v1
      kind: ManagedCluster
      name: virt-east
    path: managedcluster-virt-east.patch.yaml
  - target:
      group: cluster.open-cluster-management.io
      version: v1
      kind: ManagedCluster
      name: virt-west
    path: managedcluster-virt-west.patch.yaml
```

When registration owns the objects, `./demo enable` labels them directly.

ACM registers each labeled cluster as an MTV `Provider` named `<cluster>-mtv` in the `mtv-integrations` namespace. The plan, network map, and storage map point at those providers. `spec.type: live` is what makes the plan a live migration.

Forklift only turns on `feature_ocp_live_migration` when ACM creates the `ForkliftController`. If the controller already existed, the enable playbook sets that field to `"true"`.

## Access

A cluster-admin on the hub can run the demo. For the Fleet Virtualization roles in the ACM 2.17 security guide, bind:

| Role | Where | Scope |
| --- | --- | --- |
| `acm-vm-fleet:admin` | Hub | ClusterRoleBinding |
| `acm-vm-cluster-migration:view` | Source and destination | ClusterRoleBinding |
| `kubevirt.io:admin` | Source and destination | RoleBinding in the canary namespace |
| `acm-vm-extended:admin` | Source and destination | RoleBinding in the canary namespace |

The MTV plan webhook checks the caller's `UserPermission` for `managedcluster:admin` or `kubevirt.io:admin` on the destination namespace. A denied `Plan` is that check.

## Layout

| Path | Purpose |
| --- | --- |
| `demo` | setup, day-before, probe, watch, migrate |
| `demo.config.yaml` | cluster names, contexts, storage class, disk image |
| `guest/` | the in-guest HTTP canary |
| `gitops/hub/` | MultiClusterHub fragment and ManagedCluster label patches |
| `ansible/playbooks/` | enable, canary, plan, migrate, status |
| `scripts/probe.py` | client timestamps, gap, boot_id, counters |
| `rendered/` | manifests generated at apply time, not committed |

`./demo render` writes `rendered/` without applying anything. Speaker notes are in `DEMO.md`.

## References

- [ACM 2.17 Virtualization](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.17/html/virtualization/index)
- [OpenShift 4.22 live migration](https://docs.redhat.com/en/documentation/openshift_container_platform/4.22/html/virtualization/live-migration)
- [MTV 2.12, migrating virtual machines](https://docs.redhat.com/en/documentation/migration_toolkit_for_virtualization/2.12/html/migrating_your_virtual_machines_to_red_hat_openshift_virtualization/)
- [MTV 2.12 live migration](https://docs.redhat.com/en/documentation/migration_toolkit_for_virtualization/2.12/html/planning_your_migration_to_red_hat_openshift_virtualization/assembly_live-migration_mtv)

## License

Code in this repository is licensed under the [Apache License 2.0](LICENSE).
