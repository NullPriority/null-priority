"""Export spectator-only animation examples from deterministic engine fixtures.

Run from the worktree with the pinned catalog and --output <path>.json[.gz].
This tool accepts no match ID, session credential, deck input or saved game.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from inherited_composition_fixture import SelectedCatalogFixture
from quorune.client import ProjectedClientView
from quorune.protocol import view_hash
from quorune.rules.capabilities import load_default_capability_registry


CASES = (
    ("beast-within", "Beast Within", "removal"),
    ("raid-bombardment", "Raid Bombardment", "attack"),
    ("prodigal-sorcerer", "Prodigal Sorcerer", "activate"),
    ("end-the-festivities", "End the Festivities", "area"),
    ("blasphemous-act", "Blasphemous Act", "area"),
    ("lightning-bolt", "Lightning Bolt", "seat"),
    ("swords-to-plowshares", "Swords to Plowshares", "removal"),
)
ZONES = ("bf", "gy", "ex", "cmd")
PRINT = ("cid", "n", "m", "mv", "t", "colors", "o", "p", "q", "k", "l", "face")
CARD = PRINT + ("id", "owner", "ctl", "tap", "tok", "dmg", "ctr", "cmd", "cmd_tax", "sick")
EVENT = ("id", "c", "pub", "a", "s", "source", "motion", "entry_cues", "departure_cues")


def only(row, fields):
    return {key: row[key] for key in fields if key in row}


def visible(row, fields):
    if row.get("fd") or row.get("phased_out") or not row.get("n") or row["n"] == "?":
        raise ValueError("The examples require continuously public faces")
    return only(row, fields)


def public_view(case_id, client, packet, previous=None):
    if packet["principal"] != "spectator" or packet.get("decision") is not None:
        raise ValueError("Only spectator packets without a decision are allowed")
    state = client.ingest(packet)
    players = {}
    for seat, player in state["players"].items():
        players[seat] = only(player, ("life", "poison", "energy", "in", "turns_begun", "hand_n", "lib_n", "mana", "lands"))
        for zone in ZONES:
            players[seat][zone] = [visible(row, CARD) for row in player[zone]]
    stack = []
    for item in state["stack"]:
        card = visible(item, PRINT + ("id", "kind", "ctl", "label", "targets", "x"))
        trace = item.get("trace", {})
        if "source" in trace:
            card["trace"] = {"source": only(trace["source"], ("ref", "label"))}
        elif "origin" in trace:
            card["trace"] = {"origin": trace["origin"]}
        stack.append(card)
    model = {
        "game": {"id": "lab-" + case_id, **only(state["game"], ("over", "winner"))},
        "rev": state["rev"], "event": state["event"],
        "turn": only(state["turn"], ("seq", "number", "active", "phase", "step", "priority", "passes")),
        "players": players, "stack": stack,
    }
    if "combat" in state:
        model["combat"] = only(state["combat"], ("atk", "blk", "damage_step", "first_strike_step"))
    faces = {card.get("cid") for player in players.values() for zone in ZONES for card in player[zone]}
    faces.update(card.get("cid") for card in stack)
    definitions = {cid: only(value, PRINT) for cid, value in client.definitions.items() if cid in faces}
    # No setup log, authority-bearing packet, raw event details or transport
    # hashes are retained. Both hashes describe the public models above.
    events = [] if previous is None else [only(row, EVENT) for row in packet.get("events", ()) if row.get("pub") is True]
    return {
        "principal": "spectator", "decision": None, "state": model, "definitions": definitions,
        "packetNumber": packet["pkt"], "viewRevision": packet["view_revision"], "viewHash": view_hash(model),
        "fullSnapshot": previous is None, "events": events,
        **({"baseViewHash": previous["viewHash"]} if previous else {}),
    }


class Examples(SelectedCatalogFixture, unittest.TestCase):
    db = None

    def create(self, case_id, name, operation, seed):
        game = self.session(seed)
        source = self.add(game.engine, name, ref="A899",
                          zone="battlefield" if operation in ("attack", "activate") else "hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="B818")
        self.add(game.engine, "Llanowar Elves", seat="C", ref="C818")
        source.acquired_control_turn_count = -1
        attackers = []
        if operation == "attack":
            for ref in ("A880", "A881"):
                attacker = self.add(game.engine, "Grizzly Bears", ref=ref)
                attacker.acquired_control_turn_count = -1
                attackers.append((attacker, "B"))
        self.prepare(game, mana={"C": 9, "R": 1, "G": 1, "W": 1})
        self.checkpoint(game)
        clients = {mode: ProjectedClientView("spectator") for mode in ("observed", "coalesced", "step")}

        def observe(mode, before=None):
            packet = game.packet("spectator", full=before is None, cursor_key="lab-" + mode)
            return public_view(case_id, clients[mode], packet, before)

        opening = observe("coalesced")
        if operation == "attack":
            self.attack(game, attackers)
        elif operation == "activate":
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
            result = game.act("pilot:A", {"action_id": action["id"], "targets": [target.ref]})
            self.assertTrue(result.ok, result.summary)
        else:
            targets = ["B"] if operation == "seat" else [target.ref] if operation == "removal" else []
            self.cast_for(game, "A", source, targets)
        stacked = observe("observed")
        frame = observe("step")
        steps = {}
        for _ in range(24):
            if not game.state.stack:
                break
            self.assertEqual("priority", game.state.pending_decision.kind)
            passed = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
            following = observe("step", frame)
            if any(event["c"] == "stack.resolve" for event in following["events"]):
                steps["step" + str(len(steps) + 1)] = {"before": frame, "after": following}
            frame = following
        self.assertFalse(game.state.stack)
        self.assertEqual(2 if operation == "attack" else 1, len(steps))
        variants = {"observed": {"before": stacked, "after": observe("observed", stacked)},
                    "coalesced": {"before": opening, "after": observe("coalesced", opening)}, **steps}
        for pair in variants.values():
            resolutions = [event["motion"] for event in pair["after"]["events"] if event["c"] == "stack.resolve"]
            self.assertTrue(resolutions)
            for motion in resolutions:
                self.assertEqual(source.ref, motion["source"]["ref"])
                self.assertTrue(motion.get("damage_events") or motion.get("departure_events"))
        return {"id": case_id, "name": name, "variants": variants}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    if args.db:
        selected = args.db.resolve(strict=True)
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if pinned and not selected.samefile(pinned):
            parser.error("--db must match the existing pinned catalog")
        os.environ["MTG_CARD_DB"] = str(selected)
    fixture = Examples()
    try:
        fixture.use_selected_catalog()
        fixture.registry = load_default_capability_registry()
        cases = [fixture.create(*case, seed=648930 + index) for index, case in enumerate(CASES)]
    finally:
        fixture.doCleanups()
    data = json.dumps({"version": 1, "cases": cases}, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()
    if any(key in data for key in (b'"hand":', b'"known_hand":', b'"cap":', b'"object_id":', b'fixture:', b'"seed":')):
        raise ValueError("Unapproved private field in animation examples")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(gzip.compress(data, mtime=0) if args.output.suffix == ".gz" else data)


if __name__ == "__main__":
    main()
