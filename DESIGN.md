# Runfettle interface proposal

**Revision 1 · Pending approval**
Applies to the authenticated local console, public documentation and recorded demo.
[Baseline observations and primary sources](docs/gap-assessment.md) explain the choices.

The most important screen is a decision on a specific revision. An operator
should be able to follow one object from its pinned version through the read,
prediction, review and receipt without losing the original evidence.

## Visual specification

One light theme. The workspace label is plain text. No graphical mark in the
header, decorative badges, shadows, gradients, illustrations or remote assets.

| Token | Value | Use |
| --- | --- | --- |
| canvas | #F7F7F4 | Workspace and public page |
| surface | #FFFFFF | Tables, inputs and open inspectors |
| quiet | #EFEFEB | Navigation, table headings and code |
| ink | #202321 | Body and headings |
| secondary | #555D58 | Labels, dates and supporting text |
| line | #D7DBD6 | 1px separators |
| control | #79827C | 1px input borders and essential boundaries |
| accent | #006454 | Primary action, links, selection marker and focus |
| accent-hover | #004D41 | Hovered or pressed primary action |
| selected | #E1F1EB | Selected row or current destination |
| warning | #795000 | Pending, stale or uncertain status text only |
| error | #A12723 | Invalid, blocked or failed status text only |

Use white text on filled accent buttons. Underline inline links. Pair status
words with their object or event. Neutral ink for completed work. Reserve
teal for interaction. A 3px inset edge and current-state text identify selection.
Reject is an outlined, explicitly named action. Color alone never conveys a decision.

System UI sans-serif (system-ui, -apple-system, "Segoe UI", sans-serif) keeps
first paint local and follows platform preferences. Use ui-monospace, SFMono-Regular,
Menlo, Consolas, monospace for IDs, timestamps, structured output and technical
values. Tabular figures for comparable measures. Sizes below are px equivalents
at the default root size, implemented in rem.

| Use | Size / line height | Weight |
| --- | --- | --- |
| Metadata, code | 12 / 18 | 400 |
| Tables and compact labels | 13 / 20 | 400, 600 for headings |
| Navigation, body, buttons | 14 / 20 | 400 or 600 |
| Section titles, mobile inputs | 16 / 24 | 600 or 400 |
| Workspace titles | 22 / 28 | 600 |
| Public guide text | 16 / 26 | 400 |
| Public headline only | 36 / 42 desktop, 28 / 34 mobile | 600 |

Use 4, 8, 12, 16, 20, 24, 32 and 48px spacing. Square tables and panes,
4px controls and code blocks, 6px outer screenshot frame. Rows are at least
40px tall with 8px vertical and 12px horizontal padding. Controls are at
least 36px high on desktop and 44px on touch layouts. Prose wraps at 66ch.
No stacked card shells. Separate sections with rules and alignment.

## Shell and navigation

From 1280px up, reserve a 196px left rail and 24px content gutters. Keep
the role, account and sign-out at the bottom. Put the page title, contextual
action and last update above the filter row. Use the full remaining width.
At 1920px keep the evidence column readable and leave space for long values.
At 960–1279px use a 48px horizontal navigation bar with the workspace and
account menu. Show list and detail together where both fit. Below 960px
use a labeled Menu disclosure and full-width list or detail. At 768px use
20px gutters and allow two fields per row. Below 600px use 12px gutters,
one field per row and summary rows with explicit labels. At 375px the
object, state, version and time stay visible. Detail replaces the list with
a Back to results link. Restore the originating row, scroll and filters.
Only a wide data region may scroll horizontally, with a label and keyboard focus.

| Destination | First view and next action |
| --- | --- |
| Overview | Worker heartbeat and model readiness, active deployments, queue counts, oldest wait and recent failures. Counts link to their filtered records. No inferred uptime. |
| Agents | Agent and active revision, evaluation and deployment state. Select to see version history, compare or create a revision. |
| Runs | Searchable history and linked inspector. Queue against an eligible deployment. |
| Approvals | Pending first, then history and uncertain effects. A count reflects open requests only. |
| Evaluations | Dataset, fingerprint, version, timestamp, raw and checked results. Open case comparison. |
| Connectors | Local records, revisions, allowed read tools, separate internal write permission, validation and MCP discovery. |
| Settings | Runtime diagnostics, workspace and recovery instructions. Restrict account operations to authorized administrators or identify the owner CLI command. |

Use the same detail view when entering from Overview, a run or an approval.
Keep authenticated links bookmarkable. Keep sensitive text and credentials
out of URLs. Show a reason for an unavailable action. Only render actions
the user can perform. Always recheck authorization on the server.

## Create, evaluate and release

Show a labeled form with name, workflow, instruction, required reader,
optional ticket routing, output tokens, tool calls, attempts and deadline
with units. Selecting the workflow changes the valid tools and example key.
Show the configured model alias, fingerprint and policy before saving.
Edit by creating a new immutable revision. Preserve the submitted values
and associate field errors with their controls.

In Compare, use a field column and two revision columns, active first by
default. Wrap changed instructions and align tools, limits, model and
evaluation outcomes. On small screens stack the labeled values by field.
Show the latest evaluation ID, dataset digest, passing evidence, eligibility
reason and deployment history next to the review. Allow a separate reviewer
to deploy, reject with a note or roll back to an eligible prior release.
An intervening evaluation requires review of the new evidence.

On Evaluations, compare only aligned cases from the same dataset. Show
expected, raw, validated, extraction, abstention, elapsed time and result.
Select a row for evidence, structured output and validation errors. Show
unavailable values explicitly, including legacy runs. Never imply that a
deterministic correction improved the original model's accuracy.

## Runs and inspector

At 1440px the rail and gutters leave 1196px. With a selection, allocate
roughly 40% to results and 60% to detail. Use a 208px event list inside
detail when at least 680px is available. Otherwise expand one event inline.
Without a selection use the full width for the table.

~~~text
Runs                     Search ID or key                    Queue run
Agent   Version   Workflow   State   From / to UTC       Clear filters
─────────────────────────────────────────────────────────────────────
Object   Agent / version   State   UTC │ Object · version · run ID
                                      │ State · elapsed · deadline
Selected result                       │ Timeline      Selected event
                                      │ Read          Source and revision
                                      │ Inference     Request and response
                                      │ Review        Decision and actor
                                      │ Write         Receipt and revision
                                      │ Replay        Export trace
~~~

Show attempts, retry schedule, elapsed time, tool calls and reserved versus
reported tokens. Keep the chronological event sequence stable. Selecting
inference exposes the actual request, raw structured prediction, validated
result and named checks. Never label output as private reasoning. A receipt
shows effect ID, revision transition and changed or no-op. Replay steps
through recorded events locally, with no inference or connector dispatch.
Warn that exports can contain sensitive source text.

## Approvals

A 36% queue lists object, agent version, requester, expiry and state. Order
pending requests by nearest expiry. The review surface starts with the
source key, observed revision, current revision, requester and absolute UTC
deadline. Show the evidence and request note as untrusted text. Show an
aligned comparison of current route and proposed route, then the complete
effect ID. Label the expected revision separately from any committed result.

Place a required reason and **Reject routing** and **Approve routing** after
the comparison. No default approval, shortcut or optimistic success. On a
narrow screen stack current and proposed values in reading order above
the decision. Never obscure evidence with a fixed action bar. Expired,
self-requested, already decided, stale or unverifiable items explain why
approval is unavailable. Show who decided, when and why. Distinguish
approved, dispatched, confirmed and uncertain. For uncertainty, show the
receipt lookup and reconciliation instructions. Never offer blind redispatch.

## Website and recorded demonstration

The public header has a plain Runfettle text link, Overview, Interactive Demo,
Documentation, GitHub and Installation. Use a left-aligned headline
“Agent deployment. Controlled execution.” followed by one short sentence
describing local operation. **Try Demo** is primary and **Install** secondary.
Place an actual console capture beside the copy on wide screens and below
it on narrow screens. Follow with one annotated example from version review
through receipt, a verified release installation command and links to the
architecture and limitations. Use project-relative links and real page
entry points. No embedded live console, external tracking or model requests.

The demo opens on recorded ticket evidence with a persistent **Recorded
example · no live inference** notice. Reuse the run list, stage detail,
review comparison and evaluation table. Select document, investigation,
ticket, blocked run, interrupted recovery or version comparison. Support
agent and version selection, filters, evidence, raw output and stepwise
replay. Keep **Reset demo** visible. Label both decision controls as
simulations. Keep simulated decisions in memory, separate from the original
record. Show recorded receipts only on their actual execution path. A
simulated branch can never create a receipt. Reset restores the initial
selection and clears all simulated decisions.

## Interaction and verification

Use 150ms ease-out only for disclosure, inspector and navigation changes.
Never delay a navigation or animate the initial load. Disable transitions
and smooth scrolling with reduced motion. Use landmarks, a skip link,
native forms, table headers, visible labels and a 2px accent focus outline
with 2px offset. Use a white inner gap on filled controls. Maintain logical
Tab order, Enter to open links, Escape to close a disclosure and focus
return to the trigger. Never move focus on refresh.

Show loading text in the affected region, an empty state with the next
permitted action, and an inline error with safe retry. Keep the prior
snapshot and last successful update during connectivity failures. Refresh
only visible active work, back off on errors and stop at terminal states.
Keep notes, filters, event selection and focus intact. Announce significant
status changes politely and avoid announcing each tick.

Verify WCAG AA contrast, keyboard access, 200% zoom, touch, reduced motion,
long identifiers, stale decisions, network failures and overflow. Review
actual captures at 375, 768, 1024, 1440 and 1920px and run automated
accessibility and interaction checks on console, website and demo.
