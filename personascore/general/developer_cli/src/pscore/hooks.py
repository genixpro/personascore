"""Install the shared commit policy while preserving user-managed Git hooks."""

import os
import subprocess
from pathlib import Path

from pscore import env


def install(root: Path) -> None:
    """Install into the repository's hooks directory, shared by its linked worktrees."""
    if not (root / ".git").exists():
        return  # An extracted source archive must not modify any enclosing checkout.
    # A configured hooksPath may be global and shared with unrelated repositories.
    configured = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=root, capture_output=True, check=False)
    if configured.returncode == 0:
        msg = "A custom core.hooksPath is active. Integrate the pscore commit-msg hook there before installing."
        raise ValueError(msg)
    directory = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-path", "hooks"], cwd=root)
    hook = Path(os.fsdecode(directory).strip()) / "commit-msg"
    source = (env.CLI_PROJECT / "githooks" / "commit-msg").read_bytes()
    hook.parent.mkdir(exist_ok=True)
    try:
        with hook.open("xb") as file:
            file.write(source)
    except FileExistsError:
        if hook.read_bytes() != source:
            msg = f"Existing hook at {hook} differs from the pscore hook. Preserve it and integrate the two."
            raise ValueError(msg) from None
    hook.chmod(0o755)
    subprocess.run(["git", "config", "--local", "commit.template", ".gitmessage"], cwd=root, check=True)
