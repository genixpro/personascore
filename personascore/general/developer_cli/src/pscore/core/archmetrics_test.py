"""Architecture metrics measure coupling, stability, cohesion, encapsulation and change coupling correctly."""

import ast
from pathlib import Path

import pytest

from pscore.core import archmetrics
from pscore.core.archmetrics import UnitMetrics

# Metrics computed from in-memory source or small files in tmp_path.
pytestmark = pytest.mark.unit


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_martin_metrics_follow_their_definitions():
    """I = Ce/(Ca+Ce), A = abstract/all, D = |A + I - 1|."""
    m = UnitMetrics("a/backend", ca=3, ce=1, abstract=1, concrete=3)
    assert m.instability == 0.25, f"expected I=0.25, got {m.instability}"
    assert m.abstractness == 0.25, f"expected A=0.25, got {m.abstractness}"
    assert m.distance == 0.5, f"expected D=0.5, got {m.distance}"


def test_units_count_cross_unit_imports_and_abstractions(tmp_path: Path):
    """Ca and Ce count files across units; Protocols count as abstract; a stable unit depending up breaks SDP."""
    root = write(
        tmp_path,
        {
            "personascore/base/backend/ports.py": (
                "from typing import Protocol\nclass Port(Protocol):\n    def go(self) -> None: ...\n"
            ),
            "personascore/base/backend/impl.py": "from personascore.top.backend.app import run\ndef helper(): pass\n",
            "personascore/mid/backend/svc.py": "from personascore.base.backend.ports import Port\ndef svc(): pass\n",
            "personascore/top/backend/app.py": (
                "from personascore.mid.backend.svc import svc\n"
                "from personascore.base.backend.ports import Port\n"
                "def run(): pass\n"
            ),
        },
    )
    source = archmetrics.load(root)
    metrics = {m.unit: m for m in archmetrics.unit_metrics(source)}
    base = metrics["base/backend"]
    assert (base.ca, base.ce, base.abstract, base.concrete) == (2, 1, 1, 1), f"unexpected base metrics: {base}"
    violations = archmetrics.sdp_violations(source, list(metrics.values()))
    assert ("base/backend", "top/backend") in [(a, b) for a, b, _, _ in violations], f"expected SDP violation: {violations}"


def test_lcom4_splits_methods_sharing_no_state():
    """Methods linked by a shared self attribute or a call form one group; unrelated ones form others."""
    cls = ast.parse(
        "class C:\n"
        "    def a(self): return self.x\n"
        "    def b(self): self.x = 1\n"
        "    def c(self): return self.y\n"
        "    def d(self): return self.c()\n"
        "    def e(self): return 1\n"
    ).body[0]
    assert isinstance(cls, ast.ClassDef)
    # a-b share x, c-d are linked by the call; e touches no state and is left out.
    assert archmetrics.lcom4(cls) == (2, 4), f"expected 2 groups of 4 methods, got {archmetrics.lcom4(cls)}"


def test_encapsulation_flags_private_imports_and_long_chains(tmp_path: Path):
    """Importing another module's _private name and reaching through four attributes are both reported once."""
    root = write(
        tmp_path,
        {
            "personascore/a/backend/m.py": "def _hidden(): pass\n",
            "personascore/b/backend/n.py": (
                "from personascore.a.backend.m import _hidden\nx = deal.owner.address.city.name\n"
            ),
        },
    )
    source = archmetrics.load(root)
    assert archmetrics.private_imports(source) == [("personascore/b/backend/n.py", 1, "personascore.a.backend.m._hidden")]
    chains = archmetrics.demeter(source)
    assert [c for _, _, c in chains] == ["deal.owner.address.city.name"], f"expected one outer chain, got {chains}"


def test_propagation_cost_of_a_chain(tmp_path: Path):
    """In a -> b -> c, the files reach 3, 2 and 1 files: 6 of 9 pairs, about 66.7%."""
    root = write(
        tmp_path,
        {
            "personascore/a/backend/a.py": "from personascore.a.backend.b import x\n",
            "personascore/a/backend/b.py": "from personascore.a.backend.c import x\n",
            "personascore/a/backend/c.py": "x = 1\n",
        },
    )
    cost = archmetrics.propagation_cost(archmetrics.load(root))
    assert round(cost, 1) == 66.7, f"expected 66.7%, got {cost}"


def test_change_coupling_counts_cross_unit_pairs_and_skips_huge_commits():
    """Pairs in different units that change together often are ranked; same-unit pairs and reformat commits are not."""
    a, b, c = "personascore/x/backend/a.py", "personascore/y/backend/b.py", "personascore/x/backend/c.py"
    huge = [f"personascore/z/backend/f{i}.py" for i in range(40)] + [a, b]
    commits = [[a, b, c], [a, b], [a, b], [a, b], [a, b], [a], huge]
    pairs = archmetrics.change_coupling(commits, top=5)
    # code-maat's degree: 5 shared revisions over the average of a's 6 and b's 5 revisions.
    assert pairs == [(a, b, 5, 5 / 5.5)], f"expected only a-b with degree 5/5.5, got {pairs}"
    assert archmetrics.change_coupling(commits[:3], top=5) == [], "fewer than 5 shared revisions must not count"


def test_git_log_blocks_become_commits():
    """Each @@-separated block of the log is one commit's file list."""
    assert archmetrics.parse_git_log("@@\na.py\nb.py\n@@\n\nc.py\n") == [["a.py", "b.py"], ["c.py"]]


def test_lcom4_ignores_interfaces_and_counts_whole_self_use(tmp_path: Path):
    """Protocols are not cohesion candidates, and a method that uses `self` whole links to every other method."""
    root = write(
        tmp_path,
        {
            "personascore/a/backend/m.py": (
                "from typing import Protocol\n"
                "import dataclasses\n"
                "class Port(Protocol):\n"
                "    def a(self): ...\n    def b(self): ...\n    def c(self): ...\n    def d(self): ...\n"
                "class Value:\n"
                "    def a(self): return self.x\n"
                "    def b(self): return self.y\n"
                "    def c(self): return dataclasses.replace(self, x=1)\n"
                "    def d(self): return self.z\n"
            )
        },
    )
    found = archmetrics.incohesive_classes(archmetrics.load(root))
    assert found == [], f"neither a Protocol nor a value object that copies itself is incohesive, got {found}"


def test_lcom4_leaves_out_static_class_and_stateless_methods():
    """A classmethod constructor and a helper that touches no state do not count as separate groups."""
    cls = ast.parse(
        "class C:\n"
        "    @classmethod\n"
        "    def open(cls): return cls()\n"
        "    @staticmethod\n"
        "    def helper(): return 1\n"
        "    def plain(self, x): return x + 1\n"
        "    def a(self): return self.x\n"
        "    def b(self): return self.x\n"
    ).body[0]
    assert isinstance(cls, ast.ClassDef)
    assert archmetrics.lcom4(cls) == (1, 2), f"expected one group of the two stateful methods, got {archmetrics.lcom4(cls)}"
