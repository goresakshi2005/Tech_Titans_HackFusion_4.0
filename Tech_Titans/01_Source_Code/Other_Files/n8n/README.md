# n8n automation

n8n is the delivery layer. It decides nothing: the route, the status rules and the safety rules stay in the API.

| It receives | It does |
|---|---|
| A work order from the API (`work_order.created`) | Emails it to the demo inbox with three buttons: Accept, Start work, Work finished |
| A click on a button | Reports it to the API, which applies the same rules as for any department report, and shows the result |
| An escalation from the API (`escalation.raised`) | Emails a supervisor inbox: ticket id, department, priority, level, due date, estimated risk, reason |
| A message for a citizen (`citizen.notification`, second workflow) | Emails the fixed status text to the citizen's address |
| Any other event | Answers "received" and does nothing |

What it never gets: the citizen's name, phone or the unredacted complaint. The work order carries the redacted
summary and a broad place only; the escalation email carries no complaint text at all. A sensitive complaint produces
no work order and no email, so it never reaches n8n.

The citizen's email address reaches n8n only when you set `N8N_NOTIFY_WEBHOOK_URL`, and only in the second workflow,
together with the ticket id and the status text. That workflow is set to keep no record of its runs: n8n marks each
run deleted when it ends and removes it in its next clean-up pass.

What it cannot do: close or reject a complaint. "Work finished" moves a routine complaint to "waiting for the citizen
to confirm"; only the citizen closes it. Each button link carries a signature tied to one ticket.

If n8n does not answer, the API sends the work order to its built-in receiver instead and writes that to the audit log.

## Run it

```
docker compose --profile automation up -d      # starts n8n (3.7.4) and the demo inbox (Mailpit) next to the rest
sh n8n/setup.sh                                # imports and publishes the workflow
```

Then set in `.env` and restart the API:

```
WEBHOOK_MODE=n8n
N8N_WEBHOOK_URL=http://n8n:5678/webhook/nivaran-work-order
N8N_NOTIFY_WEBHOOK_URL=http://n8n:5678/webhook/nivaran-citizen-message    # optional: emails to citizens
```

When the API runs on the host instead of in Docker (see "Develop" in the main README), use
`http://localhost:5678/...` in both addresses and set `N8N_API_URL=http://host.docker.internal:8010`
before starting n8n. With Docker Desktop that is enough; on Linux also start the API with `--host 0.0.0.0`
so that the container can reach it.

- Demo inbox: http://localhost:8025. Every email lands there and nowhere else; the addresses end in `.invalid`.
- n8n editor: http://localhost:5678. It asks you to create a local owner account the first time. The workflows are
  "Nivaran: department work order and escalation" and "Nivaran: message to the citizen"; runs of the first are under "Executions".

The buttons in an email open n8n at `N8N_PUBLIC_URL` (default `http://localhost:5678`), so they work on the machine
that runs n8n. n8n refuses clicks from programs that do not look like a browser, so a mail scanner cannot press them.

## Send real email instead

In the n8n editor open Credentials, "Nivaran demo inbox", and enter your SMTP server (for Gmail: `smtp.gmail.com`,
port 465, SSL on, and an app password). Set `N8N_MAIL_TO`, `N8N_ESCALATION_TO` and `N8N_MAIL_FROM` and start n8n again. The secret stays in
n8n; it is not in this repository.

## Files

- `workflows/department-work-order.json`: work orders, button clicks and escalation alerts.
- `workflows/citizen-message.json`: emails to citizens.
- `credentials/demo-inbox.json`: points at the Mailpit container. It holds no secret.
- `setup.sh`: imports all three and publishes the workflows.
