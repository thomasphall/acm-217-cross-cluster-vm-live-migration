# Speaker notes

Fifteen minutes. The slides are the blog post. This repo is what you run.

Say this first: we are moving one powered-on canary, and we are going to measure two different things. Whether the guest kept running, and how long the client lost service.

## 1. Which move this is

Show the table in the post. This demo is the second row. MTV's Forklift controller builds the plan and prepares the destination. OpenShift Virtualization transfers the running guest. It is not an in-cluster node migration, and it is not an MTV cold or warm copy.

The lab is OpenShift 4.22 or newer on the hub and both clusters, OpenShift Virtualization 4.22 or newer at the same minor version, and MTV 2.12 or newer. Cross-cluster live migration is generally available as of OpenShift Virtualization 4.21.1. MTV 2.9 and earlier still turn this plan into a cold migration.

## 2. What was enabled from Git

Open `gitops/hub/multiclusterhub-components.yaml`.

Say: these two entries get merged by name into the hub `MultiClusterHub`. We do not replace `spec.overrides.components`, because that drops every other override. `fine-grained-rbac` is there because the Fleet Virtualization roles need it, and it wants a self-managed hub with the same identities everywhere.

Open `gitops/hub/managedcluster-virt-east.patch.yaml`.

Say: this label is how the pair opts in. ACM installs OpenShift Virtualization on a labeled managed cluster and MTV on the hub. The `~1` is the JSON patch escape for the slash in the label. If ACM owns registration, the playbook labels the live objects instead of rendering them.

You already ran `./demo day-before`. If you want a receipt:

```bash
oc --context hub get managedclusters -l 'acm/cnv-operator-install=true'
oc --context hub get clustermanagementaddon mtv-operator kubevirt-hyperconverged kubevirt-hyperconverged-operator
oc --context hub -n openshift-mtv get forkliftcontroller
oc --context virt-east -n openshift-cnv get hco
oc --context virt-west -n openshift-cnv get hco
```

Mention the migration network in one sentence. The clusters being `Available` in ACM does not mean the nodes can transfer guest memory.

## 3. The canary

Curl the source Route once, or show the last line from `./demo canary`.

Point at `boot_id`, `pid`, and `mem_counter`. Those are the proof the process was not restarted. `disk_counter` is the proof the state disk came along.

## 4. Three windows

Start these before you create the Migration.

```bash
./demo probe
./demo watch-hub
./demo watch-both
```

Say what each window is for.

- Hub: the plan and the migration. Inventory, permissions, and destination prep fail here.
- Each cluster: `vmi` and `vmim`. The destination VMI becomes Ready. The source VMI stops after the transfer.
- Laptop: timestamps. This is the client, outside both clusters.

Then:

```bash
./demo migrate
```

Press Enter. Stay quiet until the probe switches from the source Route to the destination Route. The switch is several failed requests, then successes again.

If you would rather start the plan in the console, the object to create is the same `Migration` in `rendered/start/migration.yaml`. The wizard path is: both providers are OpenShift Virtualization, network and storage maps are done, migration type is Live. If Live is missing, stop. Do not relabel a cold plan as a success.

## 5. Read the result

Ctrl-C the probe. Read the summary out loud.

- Longest gap between successes. That is the client outage.
- One `boot_id` and one `pid`, with `mem_counter` still climbing. The guest kept running.
- If `boot_id` changed, the guest rebooted. That is a cold or warm outcome, or a live plan that did not stay live. Say so.

A running guest can still reset client connections. Both numbers belong in the write-up.

## 6. Stop

Do not start the source virtual machine. The destination is the copy that has been taking writes. A return trip is a new plan after you decide which copy is authoritative.

If GitOps manages the canary, say that you paused it. Otherwise it will try to start the source again.
