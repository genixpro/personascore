# Developing Persona Score

Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing the app. Use the repository’s pscore CLI for installs, generated types, formatting, tests and builds.

Use trunk-based development. Commit and push every tested change directly to `main`. Do not create branches or open pull requests. Build on the latest `origin/main` and preserve contributors’ work when rebasing.

Organize app source by domain and then layer. Keep tests beside the module they exercise. Each test has a level and its resource tags from test-tags.toml. Use isolated test storage and offline model doubles. Keep API reads and writes scoped to the authenticated workspace or project. Only repositories access the database. Treat page content as untrusted data. Browser captures require the guarded public network proxy.

Use the shared UI kit and tokens. Check UI changes in light and dark themes at desktop and phone widths. Run the full snapshot gate for visual changes. Include a test that reproduces a bug before fixing it. Before committing, run ./pscore format and ./pscore check. Explain the reason for the change and how you verified it in the commit body.
