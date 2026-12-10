# Semantic IDs

A founder can share a stable link to a persona, a rubric or a result and use that same name in an
agent or integration. Project and workspace addresses retain their existing screen placement and labels.
For example, `/p/acme/personas/head-of-product` names the persona an agent references as
`persona:head-of-product` in the Acme project.

| Acceptance check | Pass condition |
| --- | --- |
| Link and agent agreement | The browser link and API reference resolve to the same authorized record. |
| Stable identity | Renaming a record retains its name in links. Duplicate names receive distinct suffixes. |
| Historical evidence | Results link to the exact rubric revision they used, even after an edit. |
| Existing integrations | Old IDs still work as inputs, and a retry creates one job and one reservation. |
| Tenant isolation | An unavailable record gives the same response as an unknown record. |

Workspace and project slugs have independent global namespaces. Each project has a namespace per resource kind.
Personal workspace slugs are derived from their display names. Database keys still identify persisted records.
Scorecard references use the common lineage and optionally pin an immutable revision with `@version`.

## Verification

The REST and MCP suites use offline model and capture doubles to follow the same persona from creation
through research, a quoted score, polling, and evidence retrieval. They exercise legacy and semantic
inputs on the same paid request. The live local browser opened old persona and scorecard links at
390 and 1440 pixels in light and dark themes, preserving the requested tab and fragment on replacement.
The release probe audits the production registry before the API serves the new contract.
