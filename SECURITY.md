# Security policy

FlowOps is maintained as a portfolio project, not an authenticated multi-tenant service. Use fictional data in a dedicated demo database.

Do not post credentials, private records, or exploit payloads in public issues. Use the repository's private vulnerability reporting feature if enabled. A maintainer must configure a private reporting channel before release; no contact address is invented here.

If a credential is exposed, revoke or rotate it before any Git cleanup. Removing a file from the latest tree does not remove it from Git history. See [operational boundaries](docs/security.md) and the [release checklist](docs/release-checklist.md).
