# Release notes

Use these notes to identify changes that affect setup, workflows, or integrations. The [operator runbook](operations/troubleshooting.md#deploy-and-roll-back) covers preparing and validating a deployment.

## December 24, 2026

- Parallel persona research searches a larger set of candidates across evidence types and publishers. A separate evidence review checks findings and supporting excerpts before saving the report. See [targeted persona evidence](design/v1.md#targeted-persona-evidence).

- Set `PARALLEL_API_KEY` to retrieve persona evidence through targeted Parallel searches. The configured research model writes from those excerpts, and each saved finding links to a retrieved source. See [targeted persona evidence](operations/configuration.md#targeted-persona-evidence).

- Workspace → Team is one list of people and pending invitations. Invite from its first row, change a role or remove someone from the row's menu, and rename the workspace from the header. See [Team](design/v1.md#team).

- Workspace → Judges shows each Judge as a panel of models, thinking levels and scores. Owners build and edit a Judge in five steps, with the credits for each model beside it. Saved Judges, their prices and the `judge` commands are unchanged. See [the design](design/v1.md).

- Set `MODEL_RESEARCH` to select a model for persona research independently of card authoring. When omitted, research uses `MODEL_ANALYSIS`. See the [model settings](operations/settings-reference.md).

- The web app waits for a backend that is still starting and says so, in place of an error after a gateway timeout. A static host can publish the public sign-in settings in the page so sign-in is available during that wait. The API still serves the web app for local and self-hosted installations, and no setup changes. See [starting while the backend is asleep](design/visual-system.md#starting-while-the-backend-is-asleep).

- The persona API and portable definitions accept an optional purchase context for the internal consumer pilot. Consumer research and described scorecards use personal or household buying decisions. See [the pilot](design/v1.md#internal-consumer-pilot).

## December 10, 2026

- The website installer and fresh-clone guide support the unified installation configuration. Start with the [CLI guide](design/cli.md#install-from-the-website) or [configuration guide](operations/configuration.md).
- Browser login connects a person's terminal to their hosted or self-hosted account. Use `pscore context use --org WORKSPACE` to select a workspace on the active installation. Unattended REST and document jobs use scoped credentials. See [which credential to use](README.md#integrate).
- The local and self-hosted presets can use an operator's own grading provider. The [deployment matrix](operations/self-hosting.md#compare-installations) explains how they differ from the hosted Standard Judge.
- Scoring and optimization results show grading agreement, and assessed persona findings show research confidence. See [how to read each measure](design/grading-agreement.md).
- Portable scoring reports use `evaluations` with `scorecard`, `scorecard_revision_id`, `sample_scores`, and `criterion_results`. See the [CLI scoring workflow](design/cli.md#running-the-cli).

For future releases, add entries when setup steps, supported deployment choices, user workflows, or public contracts change. Link to the current instructions and record any action the release requires.
