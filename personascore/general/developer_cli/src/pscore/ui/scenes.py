"""The screens and states the browser audit renders, read from scenes.json.

Each scene is `[name, address, ready text]`, optionally followed by options that put the screen in a state an
address alone cannot reach:

- `fail`: API paths answered with an error status, for a screen's error state. For example,
  `{"/api/workspaces/workspace_demo/team": 503}`.
- `steps`: what to do once the screen is ready, in order, before waiting for the scene's own ready text:
  `["fill", label, text]` types into the field with that label, `["press", name]` presses the button with that name,
  and `["choose", label, option]` opens the select with that label and picks the option.

The options are checked strictly: a misspelt option or step would leave the screen in its ordinary state, and the
audit would then pass a state it never saw.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

SCENES_FILE = Path(__file__).with_name("scenes.json")

Verb = Literal["fill", "press", "choose"]
_ARITY: dict[str, int] = {"fill": 2, "press": 1, "choose": 2}


@dataclass(frozen=True)
class Step:
    """One thing done to the screen before it is checked: fill a field, press a button or choose an option.

    `name` is the field's label or the button's name; `text` is what to type or the option to choose.
    """

    verb: Verb
    name: str
    text: str | None = None


@dataclass(frozen=True)
class Scene:
    """A screen at an address, in a state, ready once `ready` is visible."""

    name: str
    path: str
    ready: str
    fail: dict[str, int] = field(default_factory=dict[str, int])
    steps: tuple[Step, ...] = ()


def parse_scenes(text: str) -> list[Scene]:
    """The scenes in `text` (scenes.json's format). ValueError for an unknown option, step or status, or a repeat."""
    scenes: list[Scene] = []
    for item in cast(list[list[object]], json.loads(text)):
        name, path, ready = (str(part) for part in item[:3])
        options = cast(dict[str, object], item[3]) if len(item) > 3 else {}
        unknown = set(options) - {"fail", "steps"}
        if unknown:
            raise ValueError(f"{name}: unknown scene option {sorted(unknown)}")
        fail = {str(k): int(v) for k, v in cast(dict[str, int], options.get("fail", {})).items()}
        # Only an error status puts a screen in its error state; anything else is a mistake.
        if any(status < 400 for status in fail.values()):
            raise ValueError(f"{name}: a failed read needs an error status (400 or above)")
        scenes.append(
            Scene(name, path, ready, fail, tuple(_step(name, s) for s in cast(list[list[str]], options.get("steps", []))))
        )
    names = [scene.name for scene in scenes]
    repeated = {n for n in names if names.count(n) > 1}
    if repeated:
        raise ValueError(f"scene names used twice: {sorted(repeated)}")
    return scenes


def _step(scene: str, parts: list[str]) -> Step:
    """One step from `[verb, name]` or `[verb, label, text]`, checked against the verb's arity."""
    verb, *args = parts
    if verb not in _ARITY or len(args) != _ARITY[verb]:
        raise ValueError(f"{scene}: step {parts} is not one of fill [label, text], press [name] or choose [label, option]")
    return Step(cast(Verb, verb), args[0], args[1] if len(args) > 1 else None)


def load_scenes() -> list[Scene]:
    """The audit's scenes, from scenes.json beside this module."""
    return parse_scenes(SCENES_FILE.read_text())
