"""Stage B tests for P2 Bundle ``p2-b3-31`` (``p2-sb-91``).

Cards covered:
- Sanwell, Avenger Ace (``4884ad6c-2290-44fc-ab9e-6e6b75b2d69a``)
- Terisiare's Devastation (``03c1e376-1410-4321-90fe-a6997e8db85a``)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.static_control_07_choices import (
    P2_B3_31_CHOICE_HANDLERS,
    SanwellTapExileChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_11_runtime import (
    P2_B3_31_INTENT_TYPES,
    P2_B3_31_OPS,
    SANWELL_NAME,
    SANWELL_ORACLE_ID,
    SANWELL_PREVENT_OP,
    SANWELL_TAP_EXILE_HANDLER_ID,
    SANWELL_TAP_EXILE_OP,
    TERISIARES_DEVASTATION_NAME,
    TERISIARES_DEVASTATION_OP,
    TERISIARES_DEVASTATION_ORACLE_ID,
    SanwellPreventDamageIntent,
    SanwellTapExileIntent,
    TerisiaresDevastationIntent,
    bind_p2_b3_31_effect,
    count_controlled_artifacts,
    is_vehicle_or_artifact_creature,
    resolve_sanwell_damage_prevention,
    sanwell_controls_attacking_artifact_creature,
    sanwell_should_prevent_damage,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_31.json"
DEFAULT_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


def _resolve_db_path() -> str:
    return os.environ.get("MTG_CARD_DB") or DEFAULT_DB


class _FakePlayer:
    def __init__(self, seat: str, life: int = 40) -> None:
        self.seat = seat
        self.life = life
        self.in_game = True
        self.zones: dict[str, list[str]] = {
            "hand": [],
            "battlefield": [],
            "library": [],
            "graveyard": [],
            "exile": [],
            "stack": [],
        }


class _FakeHost:
    def __init__(
        self,
        *,
        seats: tuple[str, ...] = ("p1", "p2"),
        seed: int = 42,
        turn_sequence: int = 1,
    ) -> None:
        players = {s: _FakePlayer(s) for s in seats}
        self.state = SimpleNamespace(
            players=players,
            cards={},
            stack=[],
            annotations=[],
            turn_sequence=turn_sequence,
            revision=1,
            event_sequence=0,
            object_sequence=0,
            stack_sequence=0,
            combat=SimpleNamespace(attackers={}),
            config=GameConfig(seed=seed),
            priority_player=seats[0],
        )
        self.logs: list[dict] = []

    def add_card(
        self,
        object_id: str,
        name: str,
        type_line: str,
        *,
        owner: str = "p1",
        controller: str | None = None,
        zone: str = "battlefield",
        oracle_id: str | None = None,
        tapped: bool = False,
        phased_out: bool = False,
        is_token: bool = False,
    ) -> CardInstance:
        ctrl = controller or owner
        ref = f"{ctrl}:{object_id}"
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            tapped=tapped,
            phased_out=phased_out,
            is_token=is_token,
            annotations={
                "name": name,
                "type_line": type_line,
            },
        )
        self.state.cards[object_id] = card
        self.state.players[owner if zone in ("library", "graveyard") else ctrl].zones[zone].append(object_id)
        return card

    def move_card(
        self,
        object_id: str,
        to_zone: str,
        *,
        exiling_controller: str | None = None,
    ) -> None:
        del exiling_controller
        card = self.state.cards[object_id]
        old_zone = card.zone
        owner_player = self.state.players.get(card.owner)
        ctrl_player = self.state.players.get(card.controller)
        if owner_player and object_id in owner_player.zones.get(old_zone, []):
            owner_player.zones[old_zone].remove(object_id)
        if ctrl_player and object_id in ctrl_player.zones.get(old_zone, []):
            ctrl_player.zones[old_zone].remove(object_id)
        card.zone = to_zone
        target_player = (
            self.state.players[card.owner]
            if to_zone in ("library", "graveyard", "hand", "exile")
            else self.state.players[card.controller]
        )
        if to_zone == "stack":
            self.state.players[card.controller].zones["stack"].append(object_id)
        else:
            target_player.zones[to_zone].append(object_id)

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict,
        *,
        importance: int = 1,
        changed_objects: list[str] | None = None,
        changed_players: list[str] | None = None,
    ) -> None:
        self.state.event_sequence += 1
        self.logs.append({
            "actor": actor,
            "code": code,
            "summary": summary,
            "details": details,
            "importance": importance,
            "changed_objects": changed_objects or [],
            "changed_players": changed_players or [],
        })


class _FakeQuery:
    def __init__(self, host: _FakeHost) -> None:
        self._host = host

    def objects(self, *, zones: tuple[str, ...], owner: str | None = None, controller: str | None = None):
        results = []
        for zone in zones:
            if owner is not None:
                oids = list(self._host.state.players[owner].zones[zone])
            elif controller is not None:
                oids = list(self._host.state.players[controller].zones[zone])
            else:
                oids = [
                    cid for cid, c in self._host.state.cards.items() if c.zone == zone
                ]
            for oid in oids:
                c = self._host.state.cards[oid]
                if owner is not None and c.owner != owner:
                    continue
                if controller is not None and c.controller != controller:
                    continue
                results.append(
                    SimpleNamespace(
                        ref=c.ref,
                        object_id=c.object_id,
                        owner=c.owner,
                        controller=c.controller,
                        type_line=(c.annotations or {}).get("type_line", ""),
                    )
                )
        return tuple(results)


class P2Sb91WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_loads_and_matches_oracle_ir_p2_sb_91(self) -> None:
        data = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)

        handlers = load_p2_wire_spec_handlers(SPEC_PATH.parent)
        matched_faces = set()
        for h in handlers:
            matched_faces.update(h.face_names)
        self.assertIn(SANWELL_NAME, matched_faces)
        self.assertIn(TERISIARES_DEVASTATION_NAME, matched_faces)

        db_path = _resolve_db_path()
        if Path(db_path).exists():
            db = CardDatabase(db_path)
            for name, oid in (
                (SANWELL_NAME, SANWELL_ORACLE_ID),
                (TERISIARES_DEVASTATION_NAME, TERISIARES_DEVASTATION_ORACLE_ID),
            ):
                rec = db.lookup(name)
                self.assertIsNotNone(rec)
                self.assertEqual(rec.oracle_id, oid)
                ir = compile_oracle_card(rec)
                self.assertGreaterEqual(len(ir.faces[0].nodes), 1)
                for node in ir.faces[0].nodes:
                    if name == TERISIARES_DEVASTATION_NAME:
                        self.assertFalse(node.lowerable)
                        self.assertIn("requires_effect_lowering", node.runtime_coverage)
                    else:
                        self.assertTrue(node.lowerable)
                    self.assertIsNotNone(node.template_id)

    def test_runtime_and_choice_registry_registration_p2_sb_91(self) -> None:
        for itype in P2_B3_31_INTENT_TYPES:
            self.assertIn(itype, CREATION_INTENT_TYPES)
        self.assertIn(SANWELL_PREVENT_OP, P2_B3_31_OPS)
        self.assertIn(SANWELL_TAP_EXILE_OP, P2_B3_31_OPS)
        self.assertIn(TERISIARES_DEVASTATION_OP, P2_B3_31_OPS)

        self.assertEqual(len(P2_B3_31_CHOICE_HANDLERS), 1)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SANWELL_TAP_EXILE_OP)
        self.assertIsNotNone(handler)
        self.assertEqual(handler.handler_id, SANWELL_TAP_EXILE_HANDLER_ID)


class P2Sb91SanwellTests(unittest.TestCase):
    def test_sanwell_prevents_damage_while_artifact_creature_attacking_p2_sb_91(self) -> None:
        host = _FakeHost()
        sanwell = host.add_card(
            "sanwell-1",
            SANWELL_NAME,
            "Legendary Creature — Human Pilot",
            oracle_id=SANWELL_ORACLE_ID,
        )
        # No attacking artifact creature yet -> damage is NOT prevented.
        self.assertFalse(sanwell_controls_attacking_artifact_creature(host, "p1"))
        self.assertFalse(sanwell_should_prevent_damage(host, sanwell))
        res_off = resolve_sanwell_damage_prevention(host, sanwell, 3)
        self.assertEqual(res_off, {"damage_prevented": 0, "damage_remaining": 3, "active": False})

        # Add an attacking non-artifact creature -> still NOT prevented.
        bear = host.add_card("bear-1", "Grizzly Bears", "Creature — Bear")
        host.state.combat.attackers[bear.ref] = "p2"
        self.assertFalse(sanwell_should_prevent_damage(host, sanwell))

        # Add an attacking artifact creature -> ALL preventable damage prevented.
        thopter = host.add_card("thopter-1", "Ornithopter", "Artifact Creature — Thopter")
        host.state.combat.attackers[thopter.ref] = "p2"
        self.assertTrue(sanwell_controls_attacking_artifact_creature(host, "p1"))
        self.assertTrue(sanwell_should_prevent_damage(host, sanwell))

        res_on = resolve_sanwell_damage_prevention(host, sanwell, 5, preventable=True)
        self.assertEqual(res_on, {"damage_prevented": 5, "damage_remaining": 0, "active": True})

        # Unpreventable damage passes through even while active.
        res_unprev = resolve_sanwell_damage_prevention(host, sanwell, 4, preventable=False)
        self.assertEqual(res_unprev, {"damage_prevented": 0, "damage_remaining": 4, "active": True})

        # Execute via creation_execution dispatch
        intent = bind_p2_b3_31_effect(
            host,
            StackItem(
                ref="stack:1",
                stack_id="stack-1",
                label=SANWELL_NAME,
                kind="ability",
                controller="p1",
                card_object_id=sanwell.object_id,
            ),
            {"op": SANWELL_PREVENT_OP, "object_ref": sanwell.ref, "damage_amount": 2},
        )
        self.assertIsInstance(intent, SanwellPreventDamageIntent)
        dispatched = execute_creation_intent(host, intent)
        self.assertEqual(dispatched["damage_prevented"], 2)

    def test_sanwell_tap_exile_cast_vehicle_and_bottom_random_p2_sb_91(self) -> None:
        host = _FakeHost(seed=101)
        # Add 7 cards; index -1 is top of library.
        filler_bottom = host.add_card("c0", "Plains", "Basic Land — Plains", zone="library")
        c1 = host.add_card("c1", "Plains", "Basic Land — Plains", zone="library")
        c2 = host.add_card("c2", "Lightning Bolt", "Instant", zone="library")
        c3 = host.add_card("c3", "Smuggler's Copter", "Artifact — Vehicle", zone="library")
        c4 = host.add_card("c4", "Sol Ring", "Artifact", zone="library")
        c5 = host.add_card("c5", "Grizzly Bears", "Creature — Bear", zone="library")
        c6 = host.add_card("c6", "Ornithopter", "Artifact Creature — Thopter", zone="library")

        self.assertTrue(is_vehicle_or_artifact_creature(host, c3))
        self.assertTrue(is_vehicle_or_artifact_creature(host, c6))
        self.assertFalse(is_vehicle_or_artifact_creature(host, c4))
        self.assertFalse(is_vehicle_or_artifact_creature(host, c5))

        handler = SanwellTapExileChoiceHandler()
        prep = handler.prepare(
            {"op": SANWELL_TAP_EXILE_OP, "p2_b3_31_version": 1, "player": "p1"},
            SimpleNamespace(query=_FakeQuery(host), stack_ref="stack:10"),
        )
        self.assertIsNotNone(prep.request)
        field = prep.request.choice
        self.assertEqual(field.visibility, "actor_private")
        self.assertEqual(field.minimum, 0)
        self.assertEqual(field.maximum, 1)
        self.assertEqual(set(field.legal_refs), {c3.ref, c6.ref})

        completion = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"spell": [c3.ref]},
            _FakeQuery(host),
        )
        self.assertEqual(len(completion.intents), 1)
        result = execute_creation_intent(host, completion.intents[0])

        self.assertEqual(len(result["exiled_refs"]), 6)
        self.assertEqual(result["cast_ref"], c3.ref)
        self.assertEqual(c3.zone, "stack")
        self.assertEqual(len(host.state.stack), 1)
        self.assertEqual(len(result["bottom_refs"]), 5)
        # Original 7th card (filler_bottom) stays on top of the library
        self.assertEqual(host.state.players["p1"].zones["library"][-1], filler_bottom.object_id)
        self.assertEqual(len(host.state.players["p1"].zones["library"]), 6)
        # Remaining 5 cards are all at the bottom in library
        self.assertEqual(set(host.state.players["p1"].zones["library"][:5]), {c1.object_id, c2.object_id, c4.object_id, c5.object_id, c6.object_id})

    def test_sanwell_tap_exile_decline_and_no_candidates_p2_sb_91(self) -> None:
        host = _FakeHost(seed=202)
        for i in range(4):
            host.add_card(f"land-{i}", "Plains", "Basic Land — Plains", zone="library")

        handler = SanwellTapExileChoiceHandler()
        prep = handler.prepare(
            {"op": SANWELL_TAP_EXILE_OP, "p2_b3_31_version": 1, "player": "p1"},
            SimpleNamespace(query=_FakeQuery(host), stack_ref="stack:11"),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        result = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertEqual(len(result["exiled_refs"]), 4)
        self.assertIsNone(result["cast_ref"])
        self.assertEqual(len(result["bottom_refs"]), 4)


class P2Sb91TerisiaresDevastationTests(unittest.TestCase):
    def test_terisiares_devastation_life_powerstones_and_pt_mod_p2_sb_91(self) -> None:
        host = _FakeHost()
        # 1 pre-existing artifact controlled by p1
        host.add_card("sol-1", "Sol Ring", "Artifact", owner="p1")
        # 1 artifact controlled by p2 (should NOT count for p1)
        host.add_card("sol-2", "Sol Ring", "Artifact", owner="p2")
        # Creatures on battlefield
        bear_p1 = host.add_card("bear-1", "Grizzly Bears", "Creature — Bear", owner="p1")
        bear_p2 = host.add_card("bear-2", "Runeclaw Bear", "Creature — Bear", owner="p2")

        intent = bind_p2_b3_31_effect(
            host,
            StackItem(
                ref="stack:20",
                stack_id="stack-20",
                label=TERISIARES_DEVASTATION_NAME,
                kind="spell",
                controller="p1",
                x_value=3,
            ),
            {"op": TERISIARES_DEVASTATION_OP, "p2_b3_31_version": 1},
        )
        self.assertIsInstance(intent, TerisiaresDevastationIntent)
        self.assertEqual(intent.x_value, 3)

        result = execute_creation_intent(host, intent)
        self.assertEqual(result["life_lost"], 3)
        self.assertEqual(host.state.players["p1"].life, 37)
        self.assertEqual(len(result["powerstones_created"]), 3)

        # Verify all 3 Powerstone tokens are tapped Artifact — Powerstone
        for ref in result["powerstones_created"]:
            tok = next(c for c in host.state.cards.values() if c.ref == ref)
            self.assertTrue(tok.is_token)
            self.assertTrue(tok.tapped)
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "p1")
            self.assertIn("Powerstone", (tok.annotations or {}).get("type_line", ""))

        # 1 existing Sol Ring + 3 new Powerstones = 4 artifacts controlled by p1
        self.assertEqual(count_controlled_artifacts(host, "p1"), 4)
        self.assertEqual(result["artifact_count"], 4)
        self.assertEqual(set(result["affected_creatures"]), {bear_p1.ref, bear_p2.ref})

        # Verify Layer 7c annotations are -4/-4 until end of turn
        self.assertEqual(len(host.state.annotations), 2)
        for ann in host.state.annotations:
            self.assertEqual(ann["layer"], "7c")
            self.assertEqual(ann["power_delta"], -4)
            self.assertEqual(ann["toughness_delta"], -4)
            self.assertEqual(ann["duration"], "end_of_turn")

    def test_terisiares_devastation_x_zero_still_counts_existing_artifacts_p2_sb_91(self) -> None:
        host = _FakeHost()
        host.add_card("sol-1", "Sol Ring", "Artifact", owner="p1")
        host.add_card("sol-2", "Arcane Signet", "Artifact", owner="p1")
        bear = host.add_card("bear-1", "Grizzly Bears", "Creature — Bear", owner="p2")

        intent = TerisiaresDevastationIntent(
            actor="p1",
            stack_ref="stack:21",
            x_value=0,
        )
        result = execute_creation_intent(host, intent)
        self.assertEqual(result["life_lost"], 0)
        self.assertEqual(host.state.players["p1"].life, 40)
        self.assertEqual(result["powerstones_created"], [])
        self.assertEqual(result["artifact_count"], 2)
        self.assertEqual(result["affected_creatures"], [bear.ref])
        self.assertEqual(host.state.annotations[0]["power_delta"], -2)
        self.assertEqual(host.state.annotations[0]["toughness_delta"], -2)


if __name__ == "__main__":
    unittest.main()
