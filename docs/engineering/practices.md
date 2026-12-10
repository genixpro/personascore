# Engineering practices

[Contributing](../../CONTRIBUTING.md) covers setup and how to submit patches. The [repository instructions](../../AGENTS.md) summarize the development, tenancy and testing rules.
See the [interface conventions](../design/visual-system.md) when planning web changes.

## Work directly on main

- **Stay in sync.** Run `git fetch origin` and `git rebase origin/main` before starting, when related work lands, and before every push. Keep history linear. Resolve conflicts by preserving the intent of both changes, then test both affected areas. Never force-push `main`.
- **Land small, complete changes.** Commit a coherent step when its tests and local checks pass, then push it promptly. Use `git push origin HEAD:main` from a linked worktree. If the push is rejected because `main` moved, fetch, rebase and rerun affected tests. Rerun the full gate if resolving conflicts changes the patch or upstream changes affect the area you verified.
- **Explain each commit.** Use the [commit template](../../.gitmessage) to record why the change was needed, what behavior changed, how you checked it and where it fits in the work.

## Design from personas and tasks

Start by naming the persona, the task they need to complete and what success looks like. Use the relevant persona scorecard when one exists. Define explicit acceptance criteria for the task when the available scorecard leaves a gap. Evaluate the feature against those criteria before release.

Record the intended behavior and where users find it in the relevant [product design document](../design/v1.md). Use `./pscore design placements` to check existing screens and routes. Fit the feature into the established navigation, terminology and module ownership. If the feature needs a different placement or a new screen, document that decision and update the screen inventory with the implementation.

## Test first and check locally

1. **Start with a failing behavior test.** For a feature or behavior change, turn an acceptance criterion into a test. For a bug, reproduce the failure. Watch the test fail for the intended reason, implement the smallest change that passes it, then refactor while it stays green.
2. **Run the narrowest useful tests while editing.** Run a test by path or use `./pscore test --profile edit`. Keep tests beside the code, tag their level and resources, and use offline doubles for model calls. Assert the behavior a caller or user can observe.
3. **Run the local gates before committing.** Run `./pscore format`, `./pscore test --profile commit` and `./pscore check`. Use `./pscore check --snapshots` for UI changes. Widen the affected test run when a change touches shared setup or a contract that the selection does not cover. CI provides a second check after the local gates pass.

Fix a failing test at the source. If a failure predates the change, preserve the earlier work and keep its fix in a separate commit. Update assertions when behavior intentionally changes and explain the change in the commit message.

Run `./pscore docs check` for a quick check of local Markdown links, assets and heading anchors. The same check is part of `./pscore check` and runs in CI.

## Release checks

A release runs the backend, frontend and CLI tests, checks generated types against the API, measures coverage by module, compares rendering at desktop and phone widths, and scans dependencies. Use `./pscore analyze security` to inspect the application environment and `./pscore check --snapshots` for the complete source gate. Review lockfiles and published artifact notices when dependencies change.

Record changes to setup, workflows, and public contracts in the [release notes](../releases.md). When refreshing the website installer, use a commit already published on `main` and check the checksum against the exact archive the installer downloads. In a temporary home, run a fresh install and a same-version rerun. Verify that the pinned CLI supports the commands in the [site's setup guide](../operations/agent-setup.md), including configuration validation, signed-out command help, and workspace selection in the active hosted context.
