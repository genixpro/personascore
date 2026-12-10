"""The test taxonomy: the tag registry in test-tags.toml, and selection expressions over its tags.

Every test carries tags from four dimensions (CONTRIBUTING.md): exactly one *level* (unit,
component, integration, e2e), any *needs* (mongo, dom, subprocess, ...), at most one *kind* (snapshot,
sync, policy) and at most one *cost* (slow). The registry, `test-tags.toml` at the repository root, is the
single source of truth; pytest and Vitest register their markers and tags from the same file.

A selection expression picks tests by tag, such as `unit and not mongo` or `(component || integration) && !slow`.
Both spellings are accepted (pytest's words and Vitest's symbols) so people can write whichever they know;
`to_pytest` and `to_vitest` render one parsed expression for each runner, so the two suites always select
by the same rule.
"""

from __future__ import annotations

import itertools
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from pscore.core.errors import UsageError

REGISTRY_FILE = "test-tags.toml"
RULES = frozenset({"exactly-one", "at-most-one", "any"})
SELECTS = frozenset({"changed", "affected", "all"})
# pytest markers must be Python identifiers, and Vitest's `@module-tag` reads `[\w\-/]+`; the intersection that
# also reads well in an expression is lower-case identifiers.
TAG_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Tag:
    """One tag: its name, the dimension it belongs to and what it means."""

    name: str
    dimension: str
    description: str
    # Tags such as `external` that a selection leaves out unless it names them (registry comment).
    excluded_by_default: bool = False
    vitest_timeout_ms: int | None = None


@dataclass(frozen=True)
class Profile:
    """A named selection for one development step: which files, then which tags."""

    name: str
    description: str
    select: str
    tags: str


@dataclass(frozen=True)
class Registry:
    """Everything test-tags.toml defines."""

    dimensions: dict[str, str]  # dimension -> rule
    tags: dict[str, Tag]
    profiles: dict[str, Profile] = field(default_factory=dict[str, Profile])

    def in_dimension(self, dimension: str) -> set[str]:
        """The names of the tags in one dimension."""
        return {t.name for t in self.tags.values() if t.dimension == dimension}

    def excluded_by_default(self) -> set[str]:
        """Tags a selection leaves out unless it names them."""
        return {t.name for t in self.tags.values() if t.excluded_by_default}


def load(root: Path) -> Registry:
    """Read and validate `test-tags.toml` under `root`; raise ValueError naming the first problem."""
    path = root / REGISTRY_FILE
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return parse(data)


def parse(data: dict[str, object]) -> Registry:
    """Validate a parsed registry. Separate from `load` so tests can build registries in memory."""
    raw_dims = _table(data, "dimensions")
    dimensions: dict[str, str] = {}
    for name in raw_dims:
        rule = str(_table(raw_dims, name).get("rule", ""))
        if rule not in RULES:
            msg = f"dimension {name!r} has rule {rule!r}; use one of {sorted(RULES)}"
            raise ValueError(msg)
        dimensions[name] = rule
    tags: dict[str, Tag] = {}
    raw_tags = _table(data, "tags")
    for name in raw_tags:
        spec = _table(raw_tags, name)
        if not TAG_NAME.match(name):
            msg = f"tag {name!r} must be a lower-case identifier (pytest markers and Vitest tags both need it)"
            raise ValueError(msg)
        dimension = str(spec.get("dimension", ""))
        if dimension not in dimensions:
            msg = f"tag {name!r} names dimension {dimension!r}, which test-tags.toml does not define"
            raise ValueError(msg)
        timeout = spec.get("vitest_timeout_ms")
        tags[name] = Tag(
            name=name,
            dimension=dimension,
            description=str(spec.get("description", "")),
            excluded_by_default=bool(spec.get("excluded_by_default", False)),
            vitest_timeout_ms=int(timeout) if isinstance(timeout, int) else None,
        )
    registry = Registry(dimensions, tags)
    profiles: dict[str, Profile] = {}
    raw_profiles = _table(data, "profiles") if "profiles" in data else {}
    for name in raw_profiles:
        spec = _table(raw_profiles, name)
        select = str(spec.get("select", "all"))
        if select not in SELECTS:
            msg = f"profile {name!r} selects {select!r}; use one of {sorted(SELECTS)}"
            raise ValueError(msg)
        tags_expr = str(spec.get("tags", ""))
        # Parsed now so a typo in the registry fails when it is read, not when someone first uses the profile.
        if tags_expr:
            try:
                check_names(parse_expr(tags_expr), registry)
            except UsageError as exc:
                msg = f"profile {name!r}: {exc}"
                raise ValueError(msg) from exc
        profiles[name] = Profile(name, str(spec.get("description", "")), select, tags_expr)
    return Registry(dimensions, tags, profiles)


def _table(data: object, key: str) -> dict[str, object]:
    """`data[key]` as a table, or ValueError saying what is missing."""
    value = data.get(key) if isinstance(data, dict) else None  # pyright: ignore[reportUnknownMemberType]
    if not isinstance(value, dict):
        msg = f"test-tags.toml needs a [{key}] table"
        raise ValueError(msg)
    return {str(k): v for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]


# ---- selection expressions ----

# Words and symbols for the same three operators, so `not slow` and `!slow` mean the same.
_TOKEN = re.compile(r"\s*(?:(\()|(\))|(&&|\band\b)|(\|\||\bor\b)|(!|\bnot\b)|([A-Za-z_][A-Za-z0-9_]*))")


@dataclass(frozen=True)
class Name:
    """A tag in an expression."""

    tag: str


@dataclass(frozen=True)
class Not:
    """`not x`."""

    operand: Expr


@dataclass(frozen=True)
class BinOp:
    """`a and b` or `a or b`."""

    op: str  # "and" or "or"
    left: Expr
    right: Expr


Expr = Name | Not | BinOp


def parse_expr(text: str) -> Expr:
    """Parse a selection expression; raise UsageError (exit 2) pointing at what is wrong.

    Grammar, loosest first: or := and ("or" and)*; and := not ("and" not)*; not := "not" not | atom;
    atom := name | "(" or ")". This is the precedence of both pytest's `-m` and Vitest's `--tags-filter`.
    """
    tokens: list[tuple[str, str]] = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if not match or match.end() == pos:
            msg = f"cannot read the tag expression {text!r} at {text[pos:]!r}"
            raise UsageError(msg)
        kinds = ("(", ")", "and", "or", "not", "name")
        kind = kinds[(match.lastindex or 1) - 1]
        tokens.append((kind, match.group(match.lastindex or 1)))
        pos = match.end()
        # Trailing spaces would otherwise leave pos short of the end with nothing left to match.
        while pos < len(text) and text[pos].isspace():
            pos += 1
    if not tokens:
        msg = "the tag expression is empty"
        raise UsageError(msg)
    parser = _Parser(tokens, text)
    expr = parser.or_()
    if parser.i != len(tokens):
        msg = f"unexpected {tokens[parser.i][1]!r} in the tag expression {text!r}"
        raise UsageError(msg)
    return expr


class _Parser:
    """A recursive-descent parser over the token list (see parse_expr's grammar)."""

    def __init__(self, tokens: list[tuple[str, str]], text: str) -> None:
        self.tokens = tokens
        self.text = text
        self.i = 0

    def _peek(self) -> str | None:
        return self.tokens[self.i][0] if self.i < len(self.tokens) else None

    def or_(self) -> Expr:
        left = self.and_()
        while self._peek() == "or":
            self.i += 1
            left = BinOp("or", left, self.and_())
        return left

    def and_(self) -> Expr:
        left = self.not_()
        while self._peek() == "and":
            self.i += 1
            left = BinOp("and", left, self.not_())
        return left

    def not_(self) -> Expr:
        if self._peek() == "not":
            self.i += 1
            return Not(self.not_())
        return self.atom()

    def atom(self) -> Expr:
        kind = self._peek()
        if kind == "name":
            self.i += 1
            return Name(self.tokens[self.i - 1][1])
        if kind == "(":
            self.i += 1
            inner = self.or_()
            if self._peek() != ")":
                msg = f"missing ')' in the tag expression {self.text!r}"
                raise UsageError(msg)
            self.i += 1
            return inner
        found = "the end" if kind is None else repr(self.tokens[self.i][1])
        msg = f"expected a tag or '(' but found {found} in the tag expression {self.text!r}"
        raise UsageError(msg)


def names(expr: Expr) -> set[str]:
    """Every tag an expression mentions."""
    if isinstance(expr, Name):
        return {expr.tag}
    if isinstance(expr, Not):
        return names(expr.operand)
    return names(expr.left) | names(expr.right)


def check_names(expr: Expr, registry: Registry) -> None:
    """Raise UsageError if the expression names a tag the registry does not define, listing the valid ones."""
    unknown = sorted(names(expr) - set(registry.tags))
    if unknown:
        msg = f"unknown tag(s) {', '.join(unknown)}; the tags are: {', '.join(sorted(registry.tags))}"
        raise UsageError(msg)


def evaluate(expr: Expr, tags: set[str] | frozenset[str]) -> bool:
    """Whether a test carrying `tags` is selected by `expr`."""
    if isinstance(expr, Name):
        return expr.tag in tags
    if isinstance(expr, Not):
        return not evaluate(expr.operand, tags)
    if expr.op == "and":
        return evaluate(expr.left, tags) and evaluate(expr.right, tags)
    return evaluate(expr.left, tags) or evaluate(expr.right, tags)


def can_select(expr: Expr | None, tag: str) -> bool:
    """Whether some test carrying `tag` could be selected: false only when the expression rules `tag` out.

    Used to skip starting MongoDB when the selection excludes every `mongo` test. Expressions mention a handful of
    tags, so trying every combination of the others (2^n, n small) is exact and cheap.
    """
    if expr is None:
        return True
    others = sorted(names(expr) - {tag})
    for values in itertools.product((False, True), repeat=len(others)):
        present = {name for name, on in zip(others, values, strict=True) if on} | {tag}
        if evaluate(expr, present):
            return True
    return False


def _render(expr: Expr, and_: str, or_: str, not_: str) -> str:
    """Render with the given operator spellings, parenthesising every binary operation so precedence is explicit."""
    if isinstance(expr, Name):
        return expr.tag
    if isinstance(expr, Not):
        return f"{not_}{_render(expr.operand, and_, or_, not_)}"
    op = and_ if expr.op == "and" else or_
    return f"({_render(expr.left, and_, or_, not_)} {op} {_render(expr.right, and_, or_, not_)})"


def to_pytest(expr: Expr) -> str:
    """The expression for pytest's `-m`."""
    return _render(expr, "and", "or", "not ")


def to_vitest(expr: Expr) -> str:
    """The expression for Vitest's `--tags-filter`."""
    return _render(expr, "&&", "||", "!")


def combine(parts: list[str], registry: Registry) -> Expr | None:
    """AND together the expressions given (profile, --tags), adding `not <tag>` for tags excluded by default.

    A tag excluded by default (such as `external`) stays out unless one of the expressions names it, so asking for
    `--tags external` is the only way to run such tests.
    """
    exprs = [parse_expr(p) for p in parts if p.strip()]
    for expr in exprs:
        check_names(expr, registry)
    mentioned = set[str]().union(*(names(e) for e in exprs)) if exprs else set[str]()
    exprs += [Not(Name(tag)) for tag in sorted(registry.excluded_by_default() - mentioned)]
    if not exprs:
        return None
    result = exprs[0]
    for expr in exprs[1:]:
        result = BinOp("and", result, expr)
    return result
