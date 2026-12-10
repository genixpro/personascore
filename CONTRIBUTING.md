# Contributing to Persona Score

Use an issue for a feature proposal or reproducible bug. Include the command or screen, version, expected result and a small synthetic input. For security issues, follow [private reporting](SECURITY.md).

We use trunk-based development. Commit and push small, tested changes directly to `main`. Do not create branches or open pull requests. Fetch and rebase onto `origin/main` before starting and before pushing. See [Engineering practices](docs/engineering/practices.md) for the daily workflow, feature design and test-first development.

Contributions are welcome. We keep pull requests disabled and restrict repository writes to reduce the risk of supply-chain attacks through GitHub Actions. If you’d like write access to merge a change, open an issue describing the change and the access you need. The maintainer will review your request.

Contributors without write access can attach a proposed patch to an issue, for example with `git format-patch -1 --stdout > change.patch`. Indicate that you have the right to contribute your changes under MIT. The maintainer reviews the patch, checks its provenance and tests, and lands accepted work directly on `main`. Include the failing test for a bug fix. Tests live beside the code and must run without live model calls.

Install with `./pscore install`. Run targeted tests while editing. Before committing, run `./pscore format`, `./pscore test --profile commit` and `./pscore check`. Use `./pscore check --snapshots` for UI changes. Verify the staged diff before committing. Explain the reason, behavior change and verification in the commit body.

The visual gate captures every screen in both themes at desktop and phone widths, once from your working tree and once from the last version: where your work leaves `origin/main`, or the parent commit when there is nothing uncommitted on trunk. Both are captured on the same machine, so nothing is recorded or committed. `./pscore ui snapshot` lists the screens that changed and writes their before, after and diff images to `.local/ui-diffs/`; pass `--base <commit>` to compare with another version. Changed screens are a report to review, not a failure. CI keeps the same report as the `ui-diffs` artifact of each run.
