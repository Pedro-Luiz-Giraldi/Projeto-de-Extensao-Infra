#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ANSIBLE_DIR="$ROOT_DIR/iac/Ansible"
INVENTORY_FILE="$ANSIBLE_DIR/inventory.yml"

check_requirements() {
  local command_name

  for command_name in python3 ansible-playbook terraform aws; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
      echo "Erro: '$command_name' não encontrado no PATH." >&2
      exit 1
    fi
  done

  if ! aws sts get-caller-identity >/dev/null 2>&1; then
    echo "Aviso: AWS CLI não autenticado. Informe suas credenciais:" >&2
    aws configure
    if ! aws sts get-caller-identity >/dev/null 2>&1; then
      echo "Erro: AWS CLI continua sem autenticação após 'aws configure'." >&2
      exit 1
    fi
  fi

  if [[ ! -f "$ROOT_DIR/.env" ]]; then
    echo "Erro: arquivo .env não encontrado em $ROOT_DIR." >&2
    exit 1
  fi
}

show_alb_dns() {
  local alb_dns

  if alb_dns="$(aws elbv2 describe-load-balancers \
    --names sax-alb \
    --region us-east-1 \
    --query 'LoadBalancers[0].DNSName' \
    --output text 2>/dev/null)"; then
    if [[ -n "$alb_dns" && "$alb_dns" != "None" ]]; then
      echo "==> ALB: http://$alb_dns"
      return
    fi
  fi

  echo "Aviso: não foi possível consultar o DNS do ALB 'sax-alb' (us-east-1)." >&2
}

check_requirements

echo "==> atualizando imagens"
python3 "$SCRIPT_DIR/update-images.py"

echo "==> criando infraestrutura"
"$SCRIPT_DIR/terraform.sh" up

echo "==> instalando docker"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/docker_tasks.yml"

echo "==> configurando swarm"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/swarm_tasks.yml"

echo "==> realizando deploy da stack"
ansible-playbook -i "$INVENTORY_FILE" "$ANSIBLE_DIR/deploy_tasks.yml"

show_alb_dns
