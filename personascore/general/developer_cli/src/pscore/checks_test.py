"""The repository rules: layer boundaries, test layout and web test tags, each on a small made-up tree."""

from pathlib import Path

import pytest

from pscore import checks, env

LAYERS = """
[[tool.pscore.boundaries.layer]]
name = "ontology"
paths = ["app/ontology"]

[[tool.pscore.boundaries.layer]]
name = "platform"
paths = ["app/general/backend/store", "app/general/frontend/ui"]

[[tool.pscore.boundaries.layer]]
name = "domain"
paths = ["app/personas", "app/sites"]
independent = true

[[tool.pscore.boundaries.layer]]
name = "wiring"
paths = ["app/general"]
"""

TAGS = """
[tags.unit]
dimension = "level"
description = "u"

[tags.component]
dimension = "level"
description = "c"

[tags.dom]
dimension = "needs"
description = "d"
"""


def tree(root: Path, files: dict[str, str]) -> Path:
    """Write a small repository under `root` and return its package folder."""
    (root / "pyproject.toml").write_text(LAYERS)
    (root / "test-tags.toml").write_text(TAGS)
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root / "app"


def boundaries(root: Path, files: dict[str, str]) -> list[str]:
    package = tree(root, files)
    return [str(f) for f in checks.check_boundaries(root, package, checks.load_layers(root / "pyproject.toml"))]


@pytest.mark.unit
def test_layers_load_bottom_first_with_their_independence(tmp_path):
    tree(tmp_path, {})
    layers = checks.load_layers(tmp_path / "pyproject.toml")
    assert [(layer.index, layer.name, layer.independent) for layer in layers] == [
        (0, "ontology", False),
        (1, "platform", False),
        (2, "domain", True),
        (3, "wiring", False),
    ]


@pytest.mark.unit
def test_the_longest_declared_path_places_a_file(tmp_path):
    tree(tmp_path, {})
    layers = checks.load_layers(tmp_path / "pyproject.toml")

    def name(path: str) -> str | None:
        placed = checks.layer_of(path, layers)
        return placed[0].name if placed else None

    assert name("app/general/backend/store/projects.py") == "platform"
    assert name("app/general/backend/api/app.py") == "wiring"
    assert name("app/general/frontend/ui/Button.tsx") == "platform"
    assert name("app/personas/backend/research.py") == "domain"
    # A declared path places what is under it, not a sibling whose name merely starts the same.
    assert name("app/personas_extra/x.py") is None
    assert name("elsewhere/x.py") is None


@pytest.mark.component
def test_importing_downward_and_within_a_module_is_allowed(tmp_path):
    assert (
        boundaries(
            tmp_path,
            {
                "app/ontology/ids.py": "",
                "app/general/backend/store/projects.py": "from app.ontology.ids import X\n",
                "app/personas/backend/a.py": "from app.personas.backend import b\nimport app.general.backend.store\n",
                "app/personas/backend/b.py": "",
                "app/general/backend/api/app.py": "from app.personas.backend import a\n",
                "app/personas/frontend/Screen.tsx": 'import { Button } from "@/general/frontend/ui/Button";\n',
            },
        )
        == []
    )


@pytest.mark.component
def test_importing_a_layer_above_is_reported_in_python_and_typescript(tmp_path):
    found = boundaries(
        tmp_path,
        {
            "app/ontology/ids.py": "from app.general.backend.store import projects\n",
            "app/general/backend/store/projects.py": "import app.personas.backend.a\n",
            "app/general/frontend/ui/Button.tsx": 'import { x } from "@/personas/frontend/Screen";\n',
            "app/general/frontend/ui/Lazy.tsx": 'const S = () => import("@/general/frontend/App");\n',
        },
    )
    assert len(found) == 4
    assert any("app/ontology/ids.py" in f and "'platform', above it" in f for f in found)
    assert any("store/projects.py" in f and "'domain'" in f for f in found)
    assert any("ui/Button.tsx" in f and "'domain'" in f for f in found)
    assert any("ui/Lazy.tsx" in f and "'wiring'" in f for f in found)


@pytest.mark.component
def test_independent_peers_may_not_import_each_other(tmp_path):
    found = boundaries(
        tmp_path,
        {
            "app/personas/backend/a.py": "from app.sites.backend import capture\n",
            "app/sites/backend/capture.py": "",
        },
    )
    assert found == ["app/personas/backend/a.py: app/personas and app/sites are independent peers in layer 'domain'"]


@pytest.mark.component
def test_tests_and_test_helpers_are_exempt_from_the_layer_rule(tmp_path):
    assert (
        boundaries(
            tmp_path,
            {
                "app/ontology/ids_test.py": "from app.general.backend.store import projects\n",
                "app/ontology/ids_testing.py": "from app.general.backend.store import projects\n",
                "app/conftest.py": "",
                "app/general/frontend/ui/Button_test.tsx": 'import { x } from "@/personas/frontend/Screen";\n',
            },
        )
        == []
    )


@pytest.mark.component
def test_tests_must_sit_beside_their_code_with_the_house_name(tmp_path):
    package = tree(
        tmp_path,
        {
            "app/personas/backend/research_test.py": "",
            "app/personas/backend/test_research.py": "",
            "app/personas/backend/tests/research_test.py": "",
            "app/personas/frontend/Screen.test.tsx": "",
            "app/personas/frontend/Screen.spec.ts": "",
            "app/personas/frontend/Screen_test.tsx": "",
            "app/node_modules/pkg/x.test.ts": "",
        },
    )
    found = {f.path: f.message for f in checks.check_test_layout(tmp_path, package)}
    assert found == {
        "app/personas/backend/test_research.py": "name it research_test.py",
        "app/personas/backend/tests/research_test.py": "tests live beside the code they test, not in a tests/ folder",
        "app/personas/frontend/Screen.test.tsx": "name it Screen_test.tsx",
        "app/personas/frontend/Screen.spec.ts": "name it Screen_test.ts",
    }


@pytest.mark.component
def test_a_web_test_needs_exactly_one_known_level_tag(tmp_path):
    package = tree(
        tmp_path,
        {
            "app/a/frontend/Good_test.tsx": "// @vitest-environment jsdom\n// @module-tag component\n// @module-tag dom\n",
            "app/a/frontend/None_test.tsx": "// @module-tag dom\n",
            "app/a/frontend/Two_test.ts": "// @module-tag unit\n// @module-tag component\n",
            "app/a/frontend/Unknown_test.ts": "// @module-tag unit\n// @module-tag speedy\n",
            "app/a/frontend/NotATest.tsx": "",
        },
    )
    found = [str(f) for f in checks.check_web_test_tags(tmp_path, package, tmp_path / "test-tags.toml")]
    assert found == [
        "app/a/frontend/None_test.tsx: needs exactly one `// @module-tag <level>` header line, has none",
        "app/a/frontend/Two_test.ts: needs exactly one `// @module-tag <level>` header line, has component, unit",
        "app/a/frontend/Unknown_test.ts: unknown test tag(s) speedy (test-tags.toml)",
    ]


@pytest.mark.policy
@pytest.mark.component
def test_this_repository_follows_its_own_rules():
    repo, package = env.REPO_ROOT, env.PACKAGE
    layers = checks.load_layers(repo / "pyproject.toml")
    assert layers, "pyproject.toml declares the layers"
    assert checks.check_boundaries(repo, package, layers) == []
    assert checks.check_test_layout(repo, package) == []
    assert checks.check_web_test_tags(repo, package, repo / "test-tags.toml") == []


@pytest.mark.policy
@pytest.mark.unit
def test_every_declared_layer_path_exists_or_is_a_module_still_to_come():
    # A typo in a platform or wiring path would silently move its files to another layer, so those must exist.
    for layer in checks.load_layers(env.REPO_ROOT / "pyproject.toml"):
        if layer.name in {"ontology", "platform", "wiring"}:
            for path in layer.paths:
                assert (env.REPO_ROOT / path).exists(), f"layer '{layer.name}' names {path}, which does not exist"
