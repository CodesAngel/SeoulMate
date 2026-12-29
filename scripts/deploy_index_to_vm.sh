#!/usr/bin/env bash
# Copy training/faiss_index to the VM and restart the API.
# Used by the GitHub catalog workflow as: update_catalog.py --restart-cmd "bash scripts/deploy_index_to_vm.sh"
# On a failed health check update_catalog.py restores the previous index and calls this
# again, so the VM gets the old index back.
# Needs VM_HOST, VM_USER and VM_SSH_KEY_FILE; the host key must be in ~/.ssh/known_hosts.
set -euo pipefail
: "${VM_HOST:?}" "${VM_USER:?}" "${VM_SSH_KEY_FILE:?}"

cd "$(dirname "$0")/.."
target="$VM_USER@$VM_HOST"
remote=SeoulMate/training
ssh_opts=(-i "$VM_SSH_KEY_FILE" -o BatchMode=yes -o ConnectTimeout=30)

ssh "${ssh_opts[@]}" "$target" "rm -rf $remote/faiss_index.incoming && mkdir $remote/faiss_index.incoming"
scp -q "${ssh_opts[@]}" training/faiss_index/* "$target:$remote/faiss_index.incoming/"
# Swap folders, then restart; the previous index stays in faiss_index.before-deploy.
# deploy_server.sh takes the same lock, so a code update and a catalog release never overlap.
ssh "${ssh_opts[@]}" "$target" "exec 9>~/.seoulmate-deploy.lock && flock -w 900 9 && cd $remote \
  && rm -rf faiss_index.before-deploy \
  && mv faiss_index faiss_index.before-deploy \
  && mv faiss_index.incoming faiss_index \
  && sudo -n systemctl restart seoulmate-api"
echo "Index copied to the VM and the API restarted."
