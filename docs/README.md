# Persona Score documentation

## Use the app

- [Score your first hosted project](guides/first-project.md) or [read a worked scoring example](../examples/landing-page/README.md).
- [Understand grading agreement and research confidence](design/grading-agreement.md).
- [Read the product design](design/v1.md), including [content optimization](design/content-optimization.md) and the [project overview](design/project-overview.md).
- [Look up the shared domain vocabulary](design/domain-vocabulary.md).

## Use the CLI

- [Install and run the CLI](design/cli.md#install-from-the-website).
- [Work locally with files or a portable workspace](design/cli.md#running-the-cli).
- [Use a personal hosted session](design/cli.md#personal-hosted-sessions).
- [Submit a native document and retrieve the result](design/cli.md#scoring-a-native-document).

## Integrate

| Credential | Use it for | Start here |
| --- | --- | --- |
| Personal CLI login | Interactive commands as your signed-in account. | [Hosted CLI session](design/cli.md#personal-hosted-sessions) |
| Scoped API key | Server-side REST or unattended document scoring against the selected project or workspace. | [Developer quickstart](https://app.personascore.app/developers#score) and [OpenAPI](api/v1/openapi.json) |
| MCP grant | An agent explicitly approved by a workspace owner. | [Agent setup](operations/agent-setup.md) and [connection design](design/agent-connections.md) |

See [public API design](design/public-api.md) for native document submission and [semantic IDs](design/semantic-ids.md) for references shared by REST and MCP.

## Operate

- [Compare deployments and run your own instance](operations/self-hosting.md).
- [Configure the installation](operations/configuration.md) and look up fields in the [settings reference](operations/settings-reference.md).
- [Troubleshoot a deployment and rehearse a restore](operations/troubleshooting.md).
- [Understand where drafts, research and scoring evidence go](operations/data-lifecycle.md).
- [Deploy native document intake](../ops/document-intake/README.md).
- [Read release notes](releases.md).
- [Read the dated Google Cloud dependency audit](operations/gcp-dependencies.md).

## Contribute

- [Set up a checkout and contribute a patch](../CONTRIBUTING.md).
- [Follow the engineering practices](engineering/practices.md) and [interface conventions](design/visual-system.md).
- [Trace a score through the application](engineering/architecture.md).
- [Report security issues privately](../SECURITY.md).
