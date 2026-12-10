# Engineering practices

[Contributing](../../CONTRIBUTING.md) covers setup, the local test gate and how to submit patches. The [repository instructions](../../AGENTS.md) describe module placement, tenancy and test requirements.

A release runs the backend, frontend and CLI tests, checks generated types against the API, measures coverage by module, compares rendering at desktop and phone widths, and scans dependencies. Use `./pscore analyze security` to inspect the application environment and `./pscore check --snapshots` for the complete source gate. Review lockfiles and published artifact notices when dependencies change.
