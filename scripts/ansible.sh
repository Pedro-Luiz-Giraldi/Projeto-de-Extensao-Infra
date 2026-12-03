#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ANSIBLE_DIR="$ROOT_DIR/iac/Ansible"
INVENTORY_FILE="$ANSIBLE_DIR/inventory.yml"

check_requirements() {
  local command_name

  for command_name in python3 ansible-playbook; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
      echo "Erro: '$command_name' não encontrado no PATH." >&2
      exit 1
    fi
  done

  if [[ ! -f "$INVENTORY_FILE" ]]; then
    echo "Erro: arquivo de inventário não encontrado em $INVENTORY_FILE." >&2
    echo "Execute 'scripts/terraform.sh up' (ou 'scripts/deploy.sh') antes para gerá-lo." >&2
    exit 1
  fi
}

check_requirements

echo "==> atualizando imagens"
python3 "$SCRIPT_DIR/update-images.py"

echo "==> instalando docker"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/docker_tasks.yml"

echo "==> configurando swarm"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/swarm_tasks.yml"

echo "==> realizando deploy da stack"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/deploy_tasks.yml"
