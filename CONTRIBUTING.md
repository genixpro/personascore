# Contributing to Persona Score

Use an issue for a feature proposal or reproducible bug. Include the command or screen, version, expected result and a small synthetic input. For security issues, follow [private reporting](SECURITY.md).

External contributors can attach a proposed patch to an issue, for example with `git format-patch -1 --stdout > change.patch`. Indicate that you have the right to contribute your changes under MIT. The maintainer reviews the patch, checks its provenance and tests, and lands accepted work directly on main. Include the failing test for a bug fix. Tests live beside the code and must run without live model calls.

Install with `./pscore install`. Run the affected tests using `./pscore test`, then `./pscore format` and `./pscore check`. Use `./pscore check --snapshots` for UI changes. Verify the staged diff before committing. Explain the reason, behavior change and verification in the commit body.

The visual gate compares Chromium screenshots and control positions with references for the host platform. The top-level fixtures in `docs/ui-snapshots/` were recorded on macOS. The `linux/` fixtures were recorded on the Ubuntu 24.04 CI runner. For intentional UI changes, run `./pscore ui snapshot --update` on both platforms and review both sets.
