# Agent development and connector integration

Register a named agent in Agents. Each save creates a revision. **New
version** copies the selected revision into an editable form. Compare
instructions, tools, budgets, model fingerprints and aligned case results
before requesting a deployment decision. Only the newest passing assessment
on the current dataset and model is eligible. An intervening assessment
invalidates a stale review form.

| Workflow | Required reader | Result |
| --- | --- | --- |
| document | `document_read` | Invoice, purchase order or goods receipt, with supported fields or review required |
| investigation | `signal_read` | Stock variance, supplier delay or healthy, checked against typed facts |
| ticket | `ticket_read` | Billing, fulfillment or access recommendation, or abstention |

Ticket routing is optional and requires a separate authorization for each
effect. The typed configuration permits 1–12 tool calls (at least 2 with
routing), 32–512 total reserved output tokens, 1–4 attempts per stage and
20–3600 seconds for the whole run. The worker reserves up to 64 output
tokens per generation. Failed attempts also use reserved capacity.

## Canonical data

Save a JSON array like this as `batch.json`.

```json
[
  {"key":"DOC-900","type":"document","title":"Invoice","body":"INVOICE AB-51. Pay USD 13.02.","facts":null},
  {"key":"SIG-900","type":"investigation","title":"Recount","body":"Two cartons missing.","facts":{"book_units":10,"counted_units":8,"supplier_late_hours":0}},
  {"key":"TCK-900","type":"ticket","title":"Lost parcel","body":"Please check the shipment tracking.","facts":null}
]
```

```sh
runfettle import-objects batch.json --check
runfettle import-objects batch.json
```

Use one to 300 unique keys per batch and at most 1,000,000 bytes.
Identifiers start with an ASCII letter or digit and permit dots, dashes
and underscores thereafter, up to 60 characters. Titles are limited to
160 characters and bodies to 1200. Counts range from zero to 1,000,000
and late hours from zero to 8760. Changes advance the record revision.
Unchanged imports do not. Changing an existing key's type aborts the batch.

Document extraction recognizes English uppercase-style reference prefixes
with a letter code, dash and digits. Amounts require USD, CAD, EUR or GBP
and two decimal places. Quantities follow Ship or Received. This is a
narrow text contract. Review other formats, taxes, adjustments, mixed
documents and conflicting sources manually. An unambiguous keyword match
can allow a ticket recommendation but cannot authorize a write. This
heuristic can miss synonyms or accept misleading text.

## MCP

Configure a trusted local client to launch the installed `runfettle`
executable with arguments `--state`, the absolute workspace directory,
and `mcp-stdio`. Use stdio initialization followed by `tools/list`.
Expect exactly the three readers above. Call a reader with one argument,
for example `{"key":"SIG-900"}`. Inspect structured content and the revision.
The local reader can see all records of its supported types. Grant access
only to clients approved for that data. The owner controls the filesystem.

Check the registered schemas under Connectors. The internal ticket writer
is never listed on public stdio. A custom external writer is outside this
contract. It would need independent authorization, revision checking and
a transactional receipt or an explicit reconciliation procedure.
