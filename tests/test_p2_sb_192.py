"""Stage B unit tests for P2 Batch 5 ``p2-sb-192`` (``p2-b5-12``).

Cards covered:
1. Gnashing of Teeth (``188a3f61-3f7c-450d-8ee7-e12ad13b86c6``)
2. Thranduil's Decree (``d7cba934-02ad-4677-bb4d-50808b01b4f9``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.bounce_exile_04_choices import (
    GnashingOfTheTeethChoiceHandler,
    ThranduilsDecreeChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.bounce_exile_gnashing_thranduil_runtime import (
    GNASHING_CAPABILITY,
    GNASHING_DIE_EXILE_STATS_KEY,
    GNASHING_EVENT,
    GNASHING_MODE_MINUS_FIVE,
    GNASHING_MODE_MINUS_ONE_PLAYER,
    GNASHING_NAME,
    GNASHING_OP,
    GNASHING_ORACLE_ID,
    THRANDUIL_CAPABILITY,
    THRANDUIL_EVENT,
    THRANDUIL_NAME,
    THRANDUIL_OP,
    THRANDUIL_ORACLE_ID,
    THRANDUIL_STATS_KEY,
    GnashingOfTheTeethIntent,
    ThranduilsDecreeIntent,
    apply_gnashing_die_replacement,
    bind_p2_b5_12_effect,
    can_cast_via_thranduils_decree,
    consume_thranduils_decree_permission,
    expire_gnashing_of_teeth_at_cleanup,
    invalidate_thranduils_decree_permissions_if_left_exile,
    legal_gnashing_creature_targets,
    legal_gnashing_player_targets,
    legal_thranduils_decree_targets,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_12.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_192.json"


class _TestSink:
    """Minimal host/sink matching the engine contract for P2 Stage B tests."""

    def __init__(
        self,
        *,
        card_db: CardDatabase | None = None,
        turn_sequence: int = 1,
        seats: tuple[str, ...] = ("p1", "p2"),
    ) -> None:
        players = {
            seat: PlayerState(seat=seat, name=seat, in_game=True)
            for seat in seats
        }
        for p in players.values():
            p.zones.setdefault("battlefield", [])
            p.zones.setdefault("graveyard", [])
            p.zones.setdefault("exile", [])
            p.zones.setdefault("hand", [])
            p.zones.setdefault("library", [])
        self.state = SimpleNamespace(
            players=players,
            cards={},
            stack=[],
            events=[],
            annotations=[],
            turn_order=list(seats),
            turn_sequence=turn_sequence,
            turn_history=SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
        )
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0] if self.state.turn_order else actor,
                phase="main",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
        annotations: dict | None = None,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
            owner=owner,
            controller=controller or owner,
        )
        self.state.cards[object_id] = card
        zone_list = self.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            zone_list.append(object_id)
        return card

    def move_card(
        self,
        object_id: str,
        dest: str,
        *,
        controller: str | None = None,
    ) -> None:
        card = self.state.cards[object_id]
        old_zone = card.zone
        old_list = self.state.players[card.owner].zones.get(old_zone)
        if isinstance(old_list, list) and object_id in old_list:
            old_list.remove(object_id)
        card.zone = dest
        if controller is not None:
            card.controller = controller
        dest_list = self.state.players[card.owner].zones.setdefault(dest, [])
        if object_id not in dest_list:
            dest_list.append(object_id)


class TestP2Sb192(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_registry_and_fragment_p2_sb_192(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers.keys()), {GNASHING_NAME, THRANDUIL_NAME})

        for name, expected_oid in (
            (GNASHING_NAME, GNASHING_ORACLE_ID),
            (THRANDUIL_NAME, THRANDUIL_ORACLE_ID),
        ):
            rec = self.db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)
            h = handlers[name]
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            self.assertEqual(h["nodes"][0]["match"]["exact_material"], rec.oracle_text)

        registry = default_semantic_choice_registry()
        self.assertIn(GNASHING_OP, registry.operations)
        self.assertIn(THRANDUIL_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(GNASHING_OP),
            GnashingOfTheTeethChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(THRANDUIL_OP),
            ThranduilsDecreeChoiceHandler,
        )

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-192")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                set(frag["capabilities"]),
                {GNASHING_CAPABILITY, THRANDUIL_CAPABILITY},
            )
            frag_oids = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(
                frag_oids,
                {
                    GNASHING_NAME: GNASHING_ORACLE_ID,
                    THRANDUIL_NAME: THRANDUIL_ORACLE_ID,
                },
            )

    def test_gnashing_mode0_minus_five_and_die_exile_p2_sb_192(self) -> None:
        sink = _TestSink(card_db=self.db, turn_sequence=3)
        spell = sink.add_card(
            object_id="100",
            ref="gnash_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name=GNASHING_NAME,
            owner="p1",
            zone="stack",
        )
        target = sink.add_card(
            object_id="201",
            ref="bear_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "is_creature": True},
        )
        shroud_creature = sink.add_card(
            object_id="202",
            ref="shroud_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Shroud Creature",
            owner="p2",
            annotations={
                "type_line": "Creature — Illusion",
                "is_creature": True,
                "keywords": ["shroud"],
            },
        )
        hexproof_opp = sink.add_card(
            object_id="203",
            ref="hexproof_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Hexproof Creature",
            owner="p2",
            annotations={
                "type_line": "Creature — Troll",
                "is_creature": True,
                "keywords": ["hexproof"],
            },
        )
        prot_black = sink.add_card(
            object_id="204",
            ref="prot_black_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Knight",
            owner="p2",
            annotations={
                "type_line": "Creature — Knight",
                "is_creature": True,
                "protection": ["black"],
            },
        )

        legal = legal_gnashing_creature_targets(sink, "p1")
        self.assertEqual(legal, (target.ref,))
        self.assertNotIn(shroud_creature.ref, legal)
        self.assertNotIn(hexproof_opp.ref, legal)
        self.assertNotIn(prot_black.ref, legal)

        handler = GnashingOfTheTeethChoiceHandler()
        item = StackItem(
            ref="stack_gnash",
            stack_id="9001",
            label=GNASHING_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [{"op": GNASHING_OP, "p2_b5_12_version": 1}]},
        )
        bound = bind_p2_b5_12_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "mode")

        comp = handler.complete(
            prep.continuation_effect,
            {"mode": GNASHING_MODE_MINUS_FIVE, "target_ref": target.ref},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, GNASHING_EVENT)
        self.assertTrue(details["resolved"])
        self.assertEqual(details["power_delta"], -5)
        self.assertEqual(details["toughness_delta"], -5)
        self.assertTrue(details["die_exile_installed"])
        self.assertEqual(target.annotations["power_mod"], -5)
        self.assertEqual(target.annotations["toughness_mod"], -5)
        self.assertEqual(
            len(sink.state.players["p1"].stats[GNASHING_DIE_EXILE_STATS_KEY]),
            1,
        )

        # Die replacement exiles this object this turn
        wrong_turn = apply_gnashing_die_replacement(sink, target.ref, turn_sequence=4)
        self.assertIsNone(wrong_turn)
        other_obj = sink.add_card(
            object_id="299",
            ref="other_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Other",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "is_creature": True},
        )
        self.assertIsNone(apply_gnashing_die_replacement(sink, other_obj.ref))

        replaced = apply_gnashing_die_replacement(sink, target.ref)
        self.assertIsNotNone(replaced)
        self.assertTrue(replaced["replaced"])
        self.assertEqual(target.zone, "exile")
        self.assertNotIn(target.object_id, sink.state.players["p2"].zones["graveyard"])
        self.assertIn(target.object_id, sink.state.players["p2"].zones["exile"])

    def test_gnashing_mode0_cleanup_and_fizzle_p2_sb_192(self) -> None:
        sink = _TestSink(card_db=self.db, turn_sequence=2)
        target = sink.add_card(
            object_id="301",
            ref="ogre_ref",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Ogre",
            owner="p2",
            annotations={"type_line": "Creature — Ogre", "is_creature": True},
        )
        intent = GnashingOfTheTeethIntent(
            actor="p1",
            source_ref="gnash_ref",
            mode=GNASHING_MODE_MINUS_FIVE,
            target_ref=target.ref,
            turn_sequence=2,
        )
        _code, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["resolved"])
        self.assertEqual(target.annotations["toughness_mod"], -5)

        summary = expire_gnashing_of_teeth_at_cleanup(sink, turn_sequence=2)
        self.assertEqual(summary["pt_expired"], 1)
        self.assertEqual(summary["riders_expired"], 1)
        self.assertEqual(target.annotations["power_mod"], 0)
        self.assertEqual(target.annotations["toughness_mod"], 0)
        self.assertNotIn("die_exile_instead", target.annotations)
        self.assertIsNone(apply_gnashing_die_replacement(sink, target.ref))

        # Fizzle when target left battlefield before resolution
        sink.move_card(target.object_id, "graveyard")
        _code, fizzle = execute_creation_intent(sink, intent)
        self.assertFalse(fizzle["resolved"])
        self.assertEqual(fizzle["reason"], "not_on_battlefield")

    def test_gnashing_mode1_player_wipe_hits_hexproof_and_cleans_up_p2_sb_192(self) -> None:
        sink = _TestSink(card_db=self.db, turn_sequence=5, seats=("p1", "p2", "p3"))
        sink.state.players["p3"].stats["hexproof"] = True
        legal_players = legal_gnashing_player_targets(sink, "p1")
        self.assertIn("p1", legal_players)
        self.assertIn("p2", legal_players)
        self.assertNotIn("p3", legal_players)

        c_p2_normal = sink.add_card(
            object_id="401",
            ref="p2_norm",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Elf",
            owner="p2",
            annotations={"type_line": "Creature — Elf", "is_creature": True},
        )
        c_p2_hex = sink.add_card(
            object_id="402",
            ref="p2_hex",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Hex Elf",
            owner="p2",
            annotations={
                "type_line": "Creature — Elf",
                "is_creature": True,
                "keywords": ["hexproof", "shroud"],
            },
        )
        c_p1 = sink.add_card(
            object_id="403",
            ref="p1_bear",
            oracle_id=GNASHING_ORACLE_ID,
            printed_name="Bear",
            owner="p1",
            annotations={"type_line": "Creature — Bear", "is_creature": True},
        )

        intent = GnashingOfTheTeethIntent(
            actor="p1",
            source_ref="gnash_ref",
            mode=GNASHING_MODE_MINUS_ONE_PLAYER,
            target_player="p2",
            turn_sequence=5,
        )
        code, details = execute_creation_intent(sink, intent)
        self.assertEqual(code, GNASHING_EVENT)
        self.assertTrue(details["resolved"])
        self.assertFalse(details["die_exile_installed"])
        self.assertEqual(c_p2_normal.annotations["power_mod"], -1)
        self.assertEqual(c_p2_normal.annotations["toughness_mod"], -1)
        self.assertEqual(c_p2_hex.annotations["power_mod"], -1)
        self.assertEqual(c_p2_hex.annotations["toughness_mod"], -1)
        self.assertEqual(c_p1.annotations.get("power_mod", 0), 0)

        summary = expire_gnashing_of_teeth_at_cleanup(sink, turn_sequence=5)
        self.assertEqual(summary["pt_expired"], 2)
        self.assertEqual(c_p2_normal.annotations["power_mod"], 0)
        self.assertEqual(c_p2_hex.annotations["toughness_mod"], 0)

    def test_thranduils_decree_permanent_nonpermanent_cant_counter_p2_sb_192(self) -> None:
        sink = _TestSink(card_db=self.db, turn_sequence=6)
        decree_card = sink.add_card(
            object_id="500",
            ref="decree_ref",
            oracle_id=THRANDUIL_ORACLE_ID,
            printed_name=THRANDUIL_NAME,
            owner="p1",
            zone="stack",
        )
        decree_item = StackItem(
            ref="stack_decree",
            stack_id="9500",
            label=THRANDUIL_NAME,
            kind="spell",
            controller="p1",
            source_object_id=decree_card.object_id,
            context={"effects": [{"op": THRANDUIL_OP, "p2_b5_12_version": 1}]},
        )

        # 1. Permanent spell -> countered, exiled, free-cast permission granted
        perm_card = sink.add_card(
            object_id="501",
            ref="titan_ref",
            oracle_id=THRANDUIL_ORACLE_ID,
            printed_name="Primeval Titan",
            owner="p2",
            zone="stack",
            annotations={"type_line": "Creature — Giant", "is_permanent": True},
        )
        perm_item = StackItem(
            ref="stack_titan",
            stack_id="9501",
            label="Primeval Titan",
            kind="spell",
            controller="p2",
            source_object_id=perm_card.object_id,
            context={"type_line": "Creature — Giant"},
        )
        # 2. Triggered ability -> NOT targetable
        ability_item = StackItem(
            ref="stack_trig",
            stack_id="9502",
            label="Triggered Ability",
            kind="triggered_ability",
            controller="p2",
            source_object_id=None,
            context={},
        )
        # 3. Non-permanent spell -> countered to graveyard, no permission
        inst_card = sink.add_card(
            object_id="503",
            ref="bolt_ref",
            oracle_id=THRANDUIL_ORACLE_ID,
            printed_name="Lightning Bolt",
            owner="p2",
            zone="stack",
            annotations={"type_line": "Instant", "is_permanent": False},
        )
        inst_item = StackItem(
            ref="stack_bolt",
            stack_id="9503",
            label="Lightning Bolt",
            kind="spell",
            controller="p2",
            source_object_id=inst_card.object_id,
            context={"type_line": "Instant"},
        )
        # 4. Can't be countered spell
        uncounter_card = sink.add_card(
            object_id="504",
            ref="unc_ref",
            oracle_id=THRANDUIL_ORACLE_ID,
            printed_name="Supreme Verdict",
            owner="p2",
            zone="stack",
            annotations={
                "type_line": "Sorcery",
                "is_permanent": False,
                "cant_be_countered": True,
            },
        )
        uncounter_item = StackItem(
            ref="stack_unc",
            stack_id="9504",
            label="Supreme Verdict",
            kind="spell",
            controller="p2",
            source_object_id=uncounter_card.object_id,
            context={"type_line": "Sorcery", "cant_be_countered": True},
        )
        sink.state.stack = [decree_item, perm_item, ability_item, inst_item, uncounter_item]

        legal = legal_thranduils_decree_targets(
            sink,
            "p1",
            exclude_stack_id=decree_item.stack_id,
            exclude_ref=decree_item.ref,
        )
        self.assertIn(perm_item.ref, legal)
        self.assertIn(inst_item.ref, legal)
        self.assertIn(uncounter_item.ref, legal)
        self.assertNotIn(decree_item.ref, legal)
        self.assertNotIn(ability_item.ref, legal)

        # Resolve against permanent spell via handler
        handler = ThranduilsDecreeChoiceHandler()
        bound = bind_p2_b5_12_effect(sink, decree_item, decree_item.context["effects"][0])
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_stack_ref": perm_item.ref}, sink)
        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, THRANDUIL_EVENT)
        self.assertTrue(details["resolved"])
        self.assertTrue(details["countered"])
        self.assertTrue(details["exiled"])
        self.assertTrue(details["permission_granted"])
        self.assertEqual(perm_card.zone, "exile")
        self.assertNotIn(perm_item, sink.state.stack)
        self.assertTrue(can_cast_via_thranduils_decree(sink, "p1", perm_card.ref))
        self.assertFalse(can_cast_via_thranduils_decree(sink, "p2", perm_card.ref))

        # Consume permission
        self.assertTrue(consume_thranduils_decree_permission(sink, "p1", perm_card.ref))
        self.assertFalse(can_cast_via_thranduils_decree(sink, "p1", perm_card.ref))

        # Resolve against non-permanent spell -> graveyard, no permission
        code2, d2 = execute_creation_intent(
            sink,
            ThranduilsDecreeIntent(
                actor="p1",
                source_ref=decree_card.ref,
                source_stack_id=decree_item.stack_id,
                target_stack_ref=inst_item.ref,
                turn_sequence=6,
            ),
        )
        self.assertEqual(code2, THRANDUIL_EVENT)
        self.assertTrue(d2["countered"])
        self.assertFalse(d2["exiled"])
        self.assertFalse(d2["permission_granted"])
        self.assertEqual(inst_card.zone, "graveyard")
        self.assertFalse(can_cast_via_thranduils_decree(sink, "p1", inst_card.ref))

        # Resolve against can't-be-countered spell -> stays on stack
        code3, d3 = execute_creation_intent(
            sink,
            ThranduilsDecreeIntent(
                actor="p1",
                source_ref=decree_card.ref,
                source_stack_id=decree_item.stack_id,
                target_stack_ref=uncounter_item.ref,
                turn_sequence=6,
            ),
        )
        self.assertEqual(code3, THRANDUIL_EVENT)
        self.assertTrue(d3["resolved"])
        self.assertFalse(d3["countered"])
        self.assertEqual(d3["reason"], "cant_be_countered")
        self.assertIn(uncounter_item, sink.state.stack)

        # Fizzle when target is no longer on stack
        code4, d4 = execute_creation_intent(
            sink,
            ThranduilsDecreeIntent(
                actor="p1",
                source_ref=decree_card.ref,
                source_stack_id=decree_item.stack_id,
                target_stack_ref="missing_stack_ref",
                turn_sequence=6,
            ),
        )
        self.assertEqual(code4, THRANDUIL_EVENT)
        self.assertFalse(d4["resolved"])
        self.assertEqual(d4["reason"], "target_not_on_stack")

        # Test CR 400.7 invalidation when exiled card leaves exile
        perm2 = sink.add_card(
            object_id="509",
            ref="sol_ref",
            oracle_id=THRANDUIL_ORACLE_ID,
            printed_name="Sol Ring",
            owner="p2",
            zone="stack",
            annotations={"type_line": "Artifact", "is_permanent": True},
        )
        perm2_item = StackItem(
            ref="stack_sol",
            stack_id="9509",
            label="Sol Ring",
            kind="spell",
            controller="p2",
            source_object_id=perm2.object_id,
            context={"type_line": "Artifact"},
        )
        sink.state.stack.append(perm2_item)
        execute_creation_intent(
            sink,
            ThranduilsDecreeIntent(
                actor="p1",
                source_ref=decree_card.ref,
                source_stack_id=decree_item.stack_id,
                target_stack_ref=perm2_item.ref,
                turn_sequence=6,
            ),
        )
        self.assertTrue(can_cast_via_thranduils_decree(sink, "p1", perm2.ref))
        sink.move_card(perm2.object_id, "graveyard")
        self.assertEqual(invalidate_thranduils_decree_permissions_if_left_exile(sink), 1)
        self.assertFalse(can_cast_via_thranduils_decree(sink, "p1", perm2.ref))
        self.assertGreaterEqual(
            len(sink.state.players["p1"].stats[THRANDUIL_STATS_KEY]),
            2,
        )


if __name__ == "__main__":
    unittest.main()
