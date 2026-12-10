"""Build the release frontend, check its layout and accessibility, and compare its screens with the last version."""

import shutil
import tempfile
from pathlib import Path

from pscore import env
from pscore.ui import baseline
from pscore.ui.review import review


def touches_ui(paths: list[str]) -> bool:
    """Select changes to web modules and frontend dependencies."""
    return any("/frontend/" in path or path in {"package.json", "pnpm-lock.yaml", "tsconfig.json"} for path in paths)


def _vite_build(out: Path) -> int:
    return env.run(
        [
            *env.pnpm(),
            "exec",
            "vite",
            "build",
            "--config",
            "personascore/general/frontend/vite.config.ts",
            "--outDir",
            str(out),
        ]
    )


def run(*, compare: bool = False, base: str | None = None, design_review: bool = False) -> int:
    """Keep builds isolated from developers' dist and reuse the app's installed Chromium.

    With `compare`, every screen is also captured from the last version (`base`, or where this work leaves trunk:
    baseline.last_version) and the differences are reported in .local/ui-diffs. They never fail the run.
    """
    root = env.REPO_ROOT
    with tempfile.TemporaryDirectory(prefix="pscore-ui-") as temp:
        build = Path(temp) / "build"
        status = _vite_build(build)
        if status:
            return status
        options: list[str] = []
        if compare or design_review:
            commit = baseline.last_version(root, base)
            if commit is None:
                print(f"No last version to compare with{f' ({base})' if base else ''}; checking this version alone.")
            else:
                name = baseline.describe(root, commit)
                cache = baseline.captures_dir(root, baseline.capture_key(root, commit))
                options += ["--compare-cache", str(cache), "--base-name", name]
                if not (cache / "complete").is_file():
                    # A part-filled set from an interrupted run would mix two runs' captures.
                    shutil.rmtree(cache, ignore_errors=True)
                    status = baseline.build(root, commit, Path(temp) / "base")
                    if status:
                        print(f"The last version ({name}) did not build; checking this version alone.")
                        options = []
                    else:
                        options += ["--base-build", str(Path(temp) / "base")]
                        historical_driver = (
                            Path(temp) / "base-source" / Path(__file__).with_name("browser_driver.py").relative_to(root)
                        )
                        if historical_driver.is_file():
                            options += ["--base-driver", str(historical_driver)]
        report = env.LOCAL_DIR / "ui-diffs"
        shutil.rmtree(report, ignore_errors=True)
        captures = Path(temp) / "review"
        captures.mkdir()
        status = env.run(
            [
                "uv",
                "run",
                "python",
                str(Path(__file__).with_name("browser_driver.py")),
                str(build),
                "--report",
                str(report),
                *options,
                *(["--review-dir", str(captures)] if design_review else []),
            ]
        )
        if design_review:
            review(sorted(captures.glob("*.png")))
        return status
