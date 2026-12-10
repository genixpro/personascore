"""Build the release frontend and check its layout, accessibility and optional screenshot references."""

import tempfile
from pathlib import Path

from pscore import env, gates
from pscore.ui.review import review


def touches_ui(paths: list[str]) -> bool:
    """Select changes to web modules, frontend dependencies and screenshot references."""
    return any(
        "/frontend/" in path
        or path.startswith("docs/ui-snapshots/")
        or path in {"package.json", "pnpm-lock.yaml", "tsconfig.json"}
        for path in paths
    )


def run(*, snapshots: bool = False, update: bool = False, design_review: bool = False) -> int:
    """Keep builds isolated from developers' dist and reuse the app's installed Chromium."""
    with tempfile.TemporaryDirectory(prefix="pscore-ui-") as build:
        status = env.run(
            [
                *env.pnpm(),
                "exec",
                "vite",
                "build",
                "--config",
                "personascore/general/frontend/vite.config.ts",
                "--outDir",
                build,
            ]
        )
        if status:
            return status
        driver = Path(__file__).with_name("browser_driver.py")
        captures = Path(build) / "review"
        captures.mkdir()
        status = env.run(
            [
                "uv",
                "run",
                "python",
                str(driver),
                build,
                *(["--snapshots"] if snapshots else []),
                *(["--update"] if update else []),
                *(["--review-dir", str(captures)] if design_review else []),
            ]
        )
        if design_review:
            latest = {p.name: p for p in captures.glob("*.png")}
            for name in gates.changed(env.REPO_ROOT):
                path = env.REPO_ROOT / name
                if name.startswith("docs/ui-snapshots/") and path.suffix == ".png" and path.is_file():
                    latest.setdefault(path.name, path)
            review(list(latest.values()))
        return status
