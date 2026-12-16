"""Dated Commander review policy shared with the deck editor."""

import json
from pathlib import Path
import re

_POLICY = json.loads(Path(__file__).with_name("commander-brackets.json").read_bytes())
_CATEGORIES = _POLICY["gameChangers"]
_FAST = frozenset(_CATEGORIES["Permanent Fast Mana"])
_CHANGERS = frozenset(name for names in _CATEGORIES.values() for name in names)
_LIMITS = {1: (0, 0), 2: (0, 0), 3: (3, 0), 4: (6, 3)}
_STYLE = {
    1: "Prioritize an unusual theme and entertaining play. Allow roughly nine setup turns.",
    2: "Favor social, splashy, board-driven play. Allow roughly eight setup turns.",
    3: "Build a cohesive, resilient plan with interaction. Allow roughly seven setup turns.",
    4: "Tune for explosive play with roughly five setup turns. Combos and extra turns are allowed.",
    5: "No bracket caps. Preserve format legality. Optimize for cEDH only when requested.",
}


_FRONTS = {name.split("//")[0].strip().casefold(): name for name in _CHANGERS}


def saved_game_changers(entries: list[dict]) -> list[dict]:
    """Compact, owner-only evidence from rows already loaded for the saved library."""
    matches = []
    for entry in entries:
        if entry.get("board", "mainboard") not in ("mainboard", "commander"):
            continue
        front = entry["name"].split("//")[0].strip().replace("’", "'").casefold()
        if front in _FRONTS and entry.get("quantity", 1) > 0:
            matches.append({"name": _FRONTS[front], "quantity": entry.get("quantity", 1)})
    return matches


def review_target(explicit: int | None, brief: str, saved: int | None) -> int | None:
    """A leading directive overrides the saved label. Ignore incidental mentions."""
    requested = re.match(r"\s*bracket\s*([1-5])\b", brief, re.I)
    return explicit or (int(requested[1]) if requested else saved)


def bracket_issues(names: list[str], bracket: int | None) -> list[str]:
    if bracket not in _LIMITS:
        return []
    total, fast = _LIMITS[bracket]
    changers = [name for name in names if name in _CHANGERS]
    accelerants = [name for name in changers if name in _FAST]
    issues = []
    if len(changers) > total:
        issues.append(f"Bracket {bracket} permits {total} Game Changers. Replace: " + ", ".join(changers))
    if total and len(accelerants) > fast:
        issues.append(f"Bracket {bracket} permits {fast} Permanent Fast Mana Game Changers. Replace: "
                      + ", ".join(accelerants))
    return issues


def bracket_guidance(target: int | None) -> str | None:
    if target is None:
        return None
    guidance = [
        f"Target Bracket {target} ({_POLICY['names'][target]}). {_STYLE[target]}",
        "Use the pinned December 14, 2026 guidance. Explain the fit in the thesis or plan.",
        "Assess the final list including commanders after all cuts and adds. Count each card once.",
        "Name mismatches, recommend role-matched swaps and explain tradeoffs. Flag conflicts with protected cards.",
        "Setup pace is a table expectation, never permission to hold a prohibited combo until a later turn.",
    ]
    if target in _LIMITS:
        total, fast = _LIMITS[target]
        guidance.extend([
            f"At most {total} Game Changers total, including at most {fast} Permanent Fast Mana. Caps are not quotas.",
            "Avoid mass land denial. Check land destruction, locks and repeated denial, distinguishing spot answers.",
            "Count only the following Game Changers by category. " + json.dumps(_CATEGORIES, ensure_ascii=False),
        ])
    if target <= 3:
        guidance.append(
            "No two-card combos at any turn, including ones with a commander. Distinguish synergy from a combo. "
            "No plan to take multiple extra turns, even nonconsecutively. Check recursion and copies. "
            "State uncertain intent as a question for the author."
        )
    return " ".join(guidance)
