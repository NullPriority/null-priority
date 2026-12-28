"""Capture issued UI examples from deterministic test scenes, never a live game."""
from __future__ import annotations

import json
import sys
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "web/tests/support"), str(ROOT / "tests"), str(ROOT)]
from interaction_server import SCENES, _scene


def example(game, principal):
    packet = game.packet(principal, full=True)
    decision = packet.get("decision")
    if decision:
        decision = dict(decision, id="fixture-" + decision["kind"], cap="local-preview")
    state = packet["state"]
    return {
        "principal": principal,
        "state": {k: state[k] for k in ("players", "turn", "game", "stack", "combat") if k in state},
        "decision": decision,
        "definitions": packet.get("defs", []),
    }


# Only synthetic, named cases are eligible. A newly introduced server fixture must
# be explicitly reviewed before it becomes part of this offline view.
CASES = {
    "artifact-return": ("Return an artifact from the graveyard", ["F02"]),
    "artifact-tap": ("Tap artifacts to pay a cost", ["F13"]),
    "assist": ("Another player helps pay", ["F12", "F27"]),
    "attachment": ("Choose an object for an entering Aura", ["F40"]),
    "balor": ("Declare attackers and choose defending players", ["F28"]),
    "battle": ("Choose a battle's protector", ["F34"]),
    "boolean": ("Optional mana payment", ["F07", "F12"]),
    "cleanup": ("Discard to hand size", ["F32"]),
    "coin": ("Priority before a coin flip", ["F46"]),
    "combat": ("Assign attacking creatures", ["F28"]),
    "commander": ("Move a commander to the command zone", ["F36"]),
    "companion": ("Companion special action", ["F36"]),
    "contract": ("Accept an optional draw", ["F07"]),
    "copy": ("Choose targets for spell copies", ["F20"]),
    "cost": ("Pay an additional cost", ["F13"]),
    "delayed-secret": ("Private numbers with delayed observers", ["F24"]),
    "delegated-secret": ("Make a private choice for another player", ["F27", "F24"]),
    "dice": ("Choose a die result", ["F45"]),
    "distribution": ("Remove counters by type", ["F35"]),
    "dungeon": ("Undercity · Choose the next room", ["F37"]),
    "entry-name": ("Name a card as a permanent enters", ["F06"]),
    "faces": ("Choose which face to cast", ["F39"]),
    "fights": ("Resolve simultaneous fight selections", ["F11"]),
    "foreign-roles": ("Assign roles to other players' permanents", ["F40"]),
    "grave-order": ("Order cards entering the graveyard", ["F08"]),
    "grave-pair": ("Order replacement effects for a pair of cards", ["F21"]),
    "ignored": ("Choose between available options", ["F03"]),
    "initiative": ("Priority before gaining the initiative", ["F34"]),
    "integer": ("Choose a mana contribution", ["F04", "F12"]),
    "library-order": ("Choose the kind of draw", ["F08"]),
    "manifest-creature": ("Manifest a creature", ["F41"]),
    "manifest-noncreature": ("Manifest a noncreature", ["F41"]),
    "manifest-two": ("Choose a card to manifest", ["F41"]),
    "manifest-zero": ("Manifest from an empty library", ["F41"]),
    "map": ("Assign destinations for attacking tokens", ["F11", "F28"]),
    "method": ("Select a casting method", ["F16"]),
    "modes": ("Cast a modal spell", ["F03"]),
    "monarch": ("Priority before becoming the monarch", ["F34"]),
    "mulligan": ("Keep or replace an opening hand", ["F44"]),
    "myriad": ("Choose myriad token destinations", ["F11", "F28"]),
    "nomination": ("Nominate a trigger", ["F22"]),
    "overflow": ("Search a large library", ["F17"]),
    "payment": ("Choose a payment", ["F12"]),
    "permission": ("Use a play permission", ["F42"]),
    "pile": ("Choose an exile pile", ["F09"]),
    "prevention": ("Apply prevention shields", ["F21"]),
    "public-piles": ("Choose a public pile", ["F09"]),
    "repeat": ("Repeat an optional effect", ["F26"]),
    "replacement": ("Replace a counter move", ["F21"]),
    "resolution": ("Cast from exile during resolution", ["F19"]),
    "roles": ("Choose role recipients", ["F40"]),
    "search-decline": ("Decline a library search", ["F07", "F17"]),
    "search-election": ("Select cards from a library", ["F17"]),
    "search-empty": ("Search an empty library", ["F17"]),
    "search-one": ("Search with one eligible card", ["F17"]),
    "secret": ("Choose a secret number", ["F24"]),
    "siege": ("Order siege replacements", ["F21"]),
    "special": ("Take a special action", ["F31"]),
    "state": ("Choose which legendary permanent to keep", ["F32"]),
    "stonehewer": ("Find and attach Equipment", ["F40"]),
    "surveil": ("Surveil and order cards", ["F18"]),
    "transform": ("Choose whether to transform", ["F39"]),
    "trigger": ("Order simultaneous triggers", ["F22"]),
    "vault": ("Choose objects from a vault", ["F02"]),
    "vocabulary": ("Choose a rules term", ["F05"]),
    "vote": ("Vote on a planar outcome", ["F47"]),
}


def named_scene(name, views):
    title, families = CASES[name]
    viewer, spectator = views["viewer"], views["spectator"]
    if (viewer["decision"]["cap"] != "local-preview" or not viewer["decision"]["legal_actions"]
            or spectator["decision"] or spectator["principal"] != "spectator"):
        raise ValueError(f"Unexpected projection for {name}")
    return {"title": title, "families": families, "viewer": viewer, "spectator": spectator}


def main():
    output = ROOT / "local/interaction-audit/auditNative.json"
    result = {}
    for name in CASES:
        if name not in SCENES:
            raise ValueError(f"Missing synthetic scene {name}")
        with ExitStack() as stack:
            game = _scene(name, set(), stack)
            player = game.pending_principals()[0]
            result[name] = named_scene(name, {
                "viewer": example(game, player),
                "spectator": example(game, "spectator"),
            })
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(result)} synthetic game projections to {output}")


if __name__ == "__main__":
    main()
