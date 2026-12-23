# Security and operating limits

The default configuration is for one trusted operator on loopback. Keep that configuration private.

The hosted demo runs with `PUBLIC_DEMO=1` over HTTPS in a dedicated ephemeral instance. It accepts only built-in sample reports, disables provider calls and separates visitors using a random Secure, HttpOnly, SameSite=Strict session cookie issued by GET /api/lab. It limits concurrent investigations to one per session and eight overall, and prunes old reports as the table reaches 500 rows. Use a separate database for this mode, leave CHECKOUT_URL and credentials unset and run one worker. This anonymous sandbox is for synthetic examples only. Session isolation does not establish user identity or provide abuse protection against distributed traffic.

## Trust boundaries

- The browser accepts a lab ID and up to 800 characters of report text. Treat reports, logs, retrieved content and model responses as untrusted. Dynamic free text is escaped for the dashboard. Use JSON viewers for exported reports.
- The API accepts only approve or reject at the decision endpoint. Mutation requests require a custom header and cross-origin access is disabled by default. This limits ordinary cross-site browser submissions. The header is public and does not authenticate a person. Local programs can submit approvals. One SQLite state transition claims each pending decision.
- No diagnostic or remediation accepts a command, script, filesystem path or URL from a model or incident. The provider has no tool interface. Invalid votes are discounted, and a valid but misleading vote can only influence ordering. References are checked for key existence, not semantic entailment. Independent probe confirmation is mandatory.
- A fix changes predefined fields of a new simulation object. Actions such as open_port or rollback are symbolic labels. No firewall, host service, cloud resource or container engine is changed. The benchmark and test drivers explicitly simulate operator consent only on test replicas. The standalone smoke driver starts and terminates its own fixed Uvicorn processes. It never receives model commands.
- The Docker network isolates the three services from host ports. Containers drop capabilities and use a non-root user and read-only root filesystem. Only the console writes the reports volume. No host paths or Docker socket are mounted. The console has an additional network for its published port.

## Data handling

Use invented incident text only. Reports, tool results and traces remain in a plaintext SQLite file or Docker volume until removed by the operator. Local logs contain trace events. Demo scripts capture the visible queue. Do not share screenshots of private data. Avoid credentials in reports, repository files, URLs, build arguments or browser code.

Offline use requires no key. Leave model and external tracing variables unset. Live mode transmits the report, initial observations and retrieved notes to the configured endpoint. The API key is supplied as a bearer header from the server environment. Use a scoped key and a trusted HTTPS base URL. A maliciously configured endpoint could receive that key. The server process and its environment are trusted. Never enable verbose HTTP logging with secrets present. Revoke exposed keys immediately and review provider usage.

## Remaining work before shared deployment

Require an authenticated gateway, authorization per action, a separate approver identity, TLS, request limits, billing quotas, durable job processing, audit retention, encrypted storage, secret management and network egress controls. Add operator identity and expiring signed approvals before any integration with real systems. Review dependency and image updates regularly. The current lab has no multi-tenant boundary, production telemetry connectors or production change executor.
