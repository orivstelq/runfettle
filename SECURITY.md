# Security

Report a vulnerability privately to the repository maintainer. Include the version, environment and affected component, with operational data and credentials removed.

| Boundary | Control |
| --- | --- |
| Authentication | Individual local accounts with salted scrypt password hashes, expiring server-side sessions, cookie controls, form tokens and a sign-in attempt limit. The process binds to numeric loopback. |
| Permissions | Version changes require a developer. Deploy and effect review require separate named actors with review permission. State transitions and session checks run inside SQLite write transactions. |
| Untrusted text | Connector evidence and request notes enter structured model context as data. Model output passes a schema and label allowlist. The model cannot grant permissions or prepare arbitrary executable tool calls. |
| Tool isolation | The worker runs a fixed MCP subprocess with a minimal environment. Data is read by validated key from the configured connector SQLite file. The ordinary MCP endpoint exposes read tools. The internal writer is reachable only from the approved dispatch branch or by the operating-system owner. |
| Side effects | Compare-and-set checks the ticket revision. A durable operation digest binds approval to payload and state. Receipts preserve completed effects across retries. A closed or expired run exposes the last known state. |
| Web and resource boundaries | Bound SQL parameters, autoescaped templates, CSP, validated Host, request limits, queue limits and execution budgets. Model and console addresses are loopback. |
| Secrets | Configuration contains the model endpoint, alias and identity metadata. The local model receives bounded evidence, with no connector credentials or session tokens. Operational text can itself contain sensitive material. Use only authorized records. |

The OS owner can read or alter both SQLite databases and can configure or impersonate a loopback model. The worker validates the advertised alias. The operator is responsible for checking the weight file and runtime checksums. This trust model does not provide host sandboxing, SSO, MFA, multi-tenant isolation or a cryptographically independent audit witness. Production deployments need TLS, separate data for independent organizational trust domains and controlled access to backups.

## Operating boundary

Use a dedicated OS account and protected local directory. The bundled
stdio connector trusts the launching host owner. Anyone able to execute
arbitrary commands as that owner can modify the stores or start an
internal writer. MCP client isolation applies to the ordinary read session.
Local model HTTP has no independent server authentication. Do not share
the host with untrusted processes or expose either service to a network.

Sessions expire after eight hours. Disable a compromised account to revoke
its sessions. Sign-in is rate limited in each console process. Requests
use Strict SameSite cookies, CSRF checks and origin checks when provided.
Host checks restrict names. The default console uses loopback HTTP and
does not provide encrypted transport. Keep it on loopback.

Operator, reviewer and developer roles separate actions. Authenticated
users can read operational evidence in the single workspace. A combined
administrator role is privileged and must still obey self-review checks.
The operator owns the original request. A reviewer cannot approve a
deployment they authored or evaluated, or a ticket they requested.

Treat exports, model requests, backups and connector contents as sensitive.
They can contain free text and identifiers. Never commit live exports or
serve them through the demo. Digests detect accidental changes and validate
internal consistency. A host owner can rewrite a trace and its digest.
A model can be misled by malicious evidence. Typed tools, review and
revision checks bound the consequences of a bad classification.
