#!/bin/sh
# Loads the two Nivaran workflows and their demo-inbox credential into the running n8n container, and publishes them.
# Run from the repo root after: docker compose --profile automation up -d
# Safe to run again: it replaces the workflows and the credential with the versions in this folder.
set -e
export MSYS_NO_PATHCONV=1   # Git Bash on Windows would rewrite the container paths below
n8n="docker compose --profile automation exec -T n8n n8n"
$n8n import:credentials --input=/nivaran-n8n/credentials/demo-inbox.json
for id in nivaranWorkOrder1:department-work-order nivaranCitizenMsg1:citizen-message; do
  $n8n import:workflow --input=/nivaran-n8n/workflows/${id#*:}.json
  $n8n publish:workflow --id=${id%%:*}
done
echo "Done. Work orders and escalations: http://localhost:5678/webhook/nivaran-work-order"
echo "      Messages to citizens:      http://localhost:5678/webhook/nivaran-citizen-message"
echo "      Emails arrive at:          http://localhost:8025"
