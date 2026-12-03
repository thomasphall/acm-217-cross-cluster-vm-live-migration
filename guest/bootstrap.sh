#!/bin/bash
# First-boot setup for the canary guest. Idempotent so a live-migrated guest
# does not reformat the state disk if cloud-init runs again.
set -euxo pipefail

DEV=""
for _ in $(seq 1 60); do
  for candidate in /dev/disk/by-id/virtio-canarystate /dev/disk/by-id/*canarystate*; do
    if [ -e "${candidate}" ]; then
      DEV=${candidate}
      break
    fi
  done
  if [ -n "${DEV}" ]; then
    break
  fi
  sleep 1
done

if [ -z "${DEV}" ] && [ -e /dev/vdc ]; then
  if ! blkid /dev/vdc | grep -q 'TYPE="iso9660"'; then
    DEV=/dev/vdc
  fi
fi

if [ -n "${DEV}" ]; then
  if ! blkid "${DEV}" | grep -q 'TYPE="ext4"'; then
    mkfs.ext4 -F -L canary-state "${DEV}"
  fi
  mkdir -p /var/lib/canary
  if ! grep -q 'LABEL=canary-state' /etc/fstab; then
    echo 'LABEL=canary-state /var/lib/canary ext4 defaults,nofail 0 2' >> /etc/fstab
  fi
  mount /var/lib/canary || mount "${DEV}" /var/lib/canary
fi

restorecon -v /usr/local/bin/canary.py || true
systemctl daemon-reload
systemctl enable --now canary.service
