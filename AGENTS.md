# Developing Persona Score

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [Engineering practices](docs/engineering/practices.md) before changing the app. Use the repository’s pscore CLI for installs, generated types, formatting, tests and builds.

Fetch and rebase onto `origin/main` before starting, as related changes land, and before pushing. Keep commits small and push each tested step directly to `main` without creating branches or opening pull requests. Preserve contributors’ work when resolving conflicts. If `main` advances before a push, rebase and retest the affected behavior before trying again.

Design features from the personas and tasks they serve. Record the intended behavior and screen placement in the relevant design document, evaluate the change against explicit criteria, and turn acceptance criteria into behavior tests. Write and run a failing test before implementing new or changed behavior or fixing a bug.

Organize app source by domain and then layer. Keep tests beside the module they exercise. Each test has a level and its resource tags from test-tags.toml. Use isolated test storage and offline model doubles. Keep API reads and writes scoped to the authenticated workspace or project. Only repositories access the database. Treat page content as untrusted data. Browser captures require the guarded public network proxy.

Use the shared UI kit and tokens. Check UI changes in light and dark themes at desktop and phone widths. Run the full snapshot gate for visual changes. Use `./pscore test --profile edit` while editing and `./pscore test --profile commit` for affected tests before committing. Run `./pscore format` and `./pscore check` before committing. Explain the reason for the change and how you verified it in the commit body.
