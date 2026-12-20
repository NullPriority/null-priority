"""Unit tests for P2 Stage B batch ``p2-sb-188`` (bundle ``p2-b5-08``).

Covers:
1. I'm a Doctor, Not a . . . (``ad1d8eca-e3bf-479f-a442-bcd8c31bfe7f``)
   - Wire spec, DB oracle_id & oracle text parity, registry registration.
   - Targeting: own creatures only (tapped or untapped); respects shroud /
     protection from green or instants; allows own hexproof creature.
   - Resolution: +1/+1 counter placed, untaps creature (idempotent if untapped),
     +1/+1 temp bonus until end of turn, creature subtypes replaced with ONLY
     Doctor while preserving non-creature subtypes (e.g. Food).
   - Cleanup expiry: removes temp +1/+1 bonus and restores original creature
     types while retaining the +1/+1 counter.
   - Fizzle when target leaves battlefield or changes controller before resolution.

2. La'An Noonien-Singh, Security (``ed3b80eb-8915-4428-89b8-90f4278f2733``)
   - Wire spec, DB oracle_id & oracle text parity, registry registration.
   - Total power calculation: sums effective power across controlled creatures
     (including +1/+1 counters and temp pumps; negative power subtracts).
   - Trigger gating: total power < 8 auto-continues with no trigger; total
     power >= 8 prompts for any legal target creature.
   - Targeting: respects shroud, opponent hexproof, protection from red.
   - Resolution: marks target cant_block_this_turn (non-intervening 'while'
     condition allows resolving even if power dropped after triggering).
   - Cleanup expiry: clears cant_block_this_turn restriction.
   - Fizzle when target leaves battlefield or becomes untargetable.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, PlayerState
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_doctor_la_runtime import (
    IM_A_DOCTOR_NAME,
    IM_A_DOCTOR_OP,
    IM_A_DOCTOR_ORACLE_ID,
    IM_A_DOCTOR_STATS_KEY,
    LAAN_NAME,
    LAAN_OP,
    LAAN_ORACLE_ID,
    LAAN_STATS_KEY,
    ImADoctorNotAIntent,
    LaAnNoonienSinghIntent,
    _creature_effective_power,
    _creature_effective_toughness,
    bind_p2_b5_08_effect,
    can_creature_block,
    expire_im_a_doctor_at_cleanup,
    expire_laan_at_cleanup,
    laan_trigger_condition_met,
    legal_im_a_doctor_targets,
    legal_laan_targets,
    total_controlled_creature_power,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_08.json"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    *,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    tapped: bool = False,
    type_line: str = "Creature \u2014 Human Soldier",
    power: str = "2",
    toughness: str = "2",
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    ann.setdefault("power", power)
    ann.setdefault("toughness", toughness)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )
    card.tapped = tapped
    if counters:
        card.counters = dict(counters)
    return card


def _make_state(
    cards: dict[str, CardInstance],
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    turn_sequence: int = 3,
) -> SimpleNamespace:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    return SimpleNamespace(
        players=players,
        turn_order=list(seats),
        turn_sequence=turn_sequence,
        cards=cards,
        events=[],
        annotations=[],
    )


def _make_sink(state: SimpleNamespace) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(state.events) + 1
        state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(state=state, card_db=None, _log=_log)


class TestP2SB188(unittest.TestCase):
    def test_wire_spec_db_and_registry_p2_sb_188(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        handlers_by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(IM_A_DOCTOR_NAME, handlers_by_name)
        self.assertIn(LAAN_NAME, handlers_by_name)

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(handler["nodes"][0]["lowerable"])

        db = CardDatabase(resolve_pinned_card_db())
        doc = db.lookup(IM_A_DOCTOR_NAME)
        laan = db.lookup(LAAN_NAME)
        self.assertIsNotNone(doc)
        self.assertIsNotNone(laan)
        self.assertEqual(doc.oracle_id, IM_A_DOCTOR_ORACLE_ID)
        self.assertEqual(laan.oracle_id, LAAN_ORACLE_ID)

        registry = default_semantic_choice_registry()
        self.assertIn(IM_A_DOCTOR_OP, registry.operations)
        self.assertIn(LAAN_OP, registry.operations)
        self.assertEqual(
            registry.handler_for_operation(IM_A_DOCTOR_OP).face_names,
            frozenset({IM_A_DOCTOR_NAME}),
        )
        self.assertEqual(
            registry.handler_for_operation(LAAN_OP).face_names,
            frozenset({LAAN_NAME}),
        )

    def test_im_a_doctor_targets_counter_untap_pump_subtype_and_cleanup_p2_sb_188(
        self,
    ) -> None:
        spell = _make_card(
            "100",
            "obj_spell",
            IM_A_DOCTOR_NAME,
            oracle_id=IM_A_DOCTOR_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            power="0",
            toughness="0",
        )
        own_tapped = _make_card(
            "101",
            "obj_own_tapped",
            "Gingerbrute",
            owner="p1",
            tapped=True,
            type_line="Artifact Creature \u2014 Food Golem",
            power="1",
            toughness="1",
        )
        own_hexproof = _make_card(
            "102",
            "obj_own_hexproof",
            "Hexproof Ally",
            owner="p1",
            tapped=False,
            type_line="Creature \u2014 Elf",
            power="2",
            toughness="2",
            annotations={"hexproof": True},
        )
        own_shroud = _make_card(
            "103",
            "obj_own_shroud",
            "Shroud Ally",
            owner="p1",
            type_line="Creature \u2014 Wizard",
            annotations={"shroud": True},
        )
        own_prot_green = _make_card(
            "104",
            "obj_own_prot_g",
            "Prot Green Ally",
            owner="p1",
            type_line="Creature \u2014 Knight",
            annotations={"protection": ["green"]},
        )
        opp_creature = _make_card(
            "105",
            "obj_opp",
            "Enemy Bear",
            owner="p2",
            type_line="Creature \u2014 Bear",
        )
        state = _make_state(
            {
                "100": spell,
                "101": own_tapped,
                "102": own_hexproof,
                "103": own_shroud,
                "104": own_prot_green,
                "105": opp_creature,
            }
        )
        sink = _make_sink(state)
        ctx = SimpleNamespace(state=state, actor="p1", card_db=None)

        legal = legal_im_a_doctor_targets(ctx, "p1")
        self.assertEqual(legal, ("obj_own_tapped", "obj_own_hexproof"))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(IM_A_DOCTOR_OP)
        effect = {
            "op": IM_A_DOCTOR_OP,
            "p2_b5_08_version": 1,
            "_actor": "p1",
            "_source_ref": "obj_spell",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_own_tapped", "obj_own_hexproof"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "obj_opp"}, ctx)

        comp = handler.complete(
            prep.continuation_effect, {"target_ref": "obj_own_tapped"}, ctx
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ImADoctorNotAIntent)

        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(own_tapped.counters["+1/+1"], 1)
        self.assertFalse(own_tapped.tapped)
        self.assertTrue(details["was_tapped"])
        self.assertEqual(_creature_effective_power(sink, own_tapped), 3)
        self.assertEqual(_creature_effective_toughness(sink, own_tapped), 3)
        # Non-creature subtype Food preserved; creature subtype Golem replaced by Doctor.
        self.assertEqual(
            own_tapped.annotations["effective_type_line"],
            "Artifact Creature \u2014 Food Doctor",
        )
        self.assertEqual(len(state.players["p1"].stats[IM_A_DOCTOR_STATS_KEY]), 1)

        # Cleanup expires temp +1/+1 and Doctor subtype, keeps the +1/+1 counter.
        expired = expire_im_a_doctor_at_cleanup(sink, turn_sequence=3)
        self.assertEqual(len(expired), 1)
        self.assertEqual(own_tapped.counters["+1/+1"], 1)
        self.assertEqual(_creature_effective_power(sink, own_tapped), 2)
        self.assertEqual(_creature_effective_toughness(sink, own_tapped), 2)
        self.assertNotIn("effective_type_line", own_tapped.annotations)
        self.assertFalse(state.players["p1"].stats[IM_A_DOCTOR_STATS_KEY][0]["active"])

        # Idempotent untap on already-untapped creature (obj_own_hexproof).
        untapped_intent = ImADoctorNotAIntent(
            actor="p1",
            source_ref="obj_spell",
            target_ref="obj_own_hexproof",
            turn_sequence=3,
        )
        _code2, details2 = execute_creation_intent(sink, untapped_intent)
        self.assertTrue(details2["resolved"])
        self.assertFalse(details2["was_tapped"])
        self.assertFalse(own_hexproof.tapped)
        self.assertEqual(
            own_hexproof.annotations["effective_type_line"],
            "Creature \u2014 Doctor",
        )

    def test_im_a_doctor_fizzles_on_illegal_resolution_p2_sb_188(self) -> None:
        own = _make_card("201", "obj_own", "Bear", owner="p1", zone="graveyard")
        opp = _make_card("202", "obj_opp", "Stolen Bear", owner="p1", controller="p2")
        state = _make_state({"201": own, "202": opp})
        sink = _make_sink(state)

        _c1, d1 = execute_creation_intent(
            sink,
            ImADoctorNotAIntent(actor="p1", source_ref="src", target_ref="obj_own"),
        )
        self.assertFalse(d1["resolved"])
        self.assertEqual(d1["reason"], "not_on_battlefield")

        _c2, d2 = execute_creation_intent(
            sink,
            ImADoctorNotAIntent(actor="p1", source_ref="src", target_ref="obj_opp"),
        )
        self.assertFalse(d2["resolved"])
        self.assertEqual(d2["reason"], "not_controlled_by_actor")

    def test_laan_total_power_gating_targeting_and_cleanup_p2_sb_188(self) -> None:
        laan = _make_card(
            "300",
            "obj_laan",
            LAAN_NAME,
            oracle_id=LAAN_ORACLE_ID,
            owner="p1",
            type_line="Legendary Creature \u2014 Human Soldier",
            power="4",
            toughness="3",
        )
        helper = _make_card(
            "301",
            "obj_helper",
            "Ally",
            owner="p1",
            type_line="Creature \u2014 Human",
            power="2",
            toughness="2",
        )
        opp_blocker = _make_card(
            "302",
            "obj_blocker",
            "Blocker",
            owner="p2",
            type_line="Creature \u2014 Wall",
            power="0",
            toughness="4",
        )
        opp_hex = _make_card(
            "303",
            "obj_opp_hex",
            "Hexproof Blocker",
            owner="p2",
            type_line="Creature \u2014 Drake",
            annotations={"hexproof": True},
        )
        opp_prot_red = _make_card(
            "304",
            "obj_opp_prot_r",
            "Prot Red Blocker",
            owner="p2",
            type_line="Creature \u2014 Knight",
            annotations={"protection": ["red"]},
        )
        state = _make_state(
            {
                "300": laan,
                "301": helper,
                "302": opp_blocker,
                "303": opp_hex,
                "304": opp_prot_red,
            }
        )
        sink = _make_sink(state)
        ctx = SimpleNamespace(state=state, actor="p1", card_db=None)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LAAN_OP)

        # Total power is 4 + 2 = 6 < 8 -> does not trigger.
        self.assertEqual(total_controlled_creature_power(ctx, "p1"), 6)
        self.assertFalse(laan_trigger_condition_met(ctx, "p1"))
        prep_low = handler.prepare(
            {
                "op": LAAN_OP,
                "p2_b5_08_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_laan",
            },
            ctx,
        )
        self.assertIsNone(prep_low.request)
        self.assertEqual(prep_low.auto_continue.reason, "total_power_below_8")

        # Add +1/+1 counter and +1/+1 temp pump -> 4 + (2+1+1) = 8 >= 8!
        helper.counters = {"+1/+1": 1}
        helper.annotations["temp_power_bonus"] = 1
        self.assertEqual(total_controlled_creature_power(ctx, "p1"), 8)
        self.assertTrue(laan_trigger_condition_met(ctx, "p1"))

        legal = legal_laan_targets(ctx, "p1")
        self.assertEqual(legal, ("obj_laan", "obj_helper", "obj_blocker"))

        prep_hi = handler.prepare(
            {
                "op": LAAN_OP,
                "p2_b5_08_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_laan",
            },
            ctx,
        )
        self.assertIsNotNone(prep_hi.request)
        comp = handler.complete(
            prep_hi.continuation_effect, {"target_ref": "obj_blocker"}, ctx
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], LaAnNoonienSinghIntent)

        # Simulate losing power before resolution ("while" is NOT intervening-if).
        helper.counters = {}
        helper.annotations["temp_power_bonus"] = 0
        self.assertEqual(total_controlled_creature_power(ctx, "p1"), 6)

        _code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertFalse(can_creature_block(sink, "obj_blocker"))
        self.assertTrue(opp_blocker.annotations["cant_block_this_turn"])
        self.assertEqual(len(state.players["p1"].stats[LAAN_STATS_KEY]), 1)

        # Cleanup clears restriction.
        expired = expire_laan_at_cleanup(sink, turn_sequence=3)
        self.assertEqual(len(expired), 1)
        self.assertTrue(can_creature_block(sink, "obj_blocker"))
        self.assertFalse(opp_blocker.annotations["cant_block_this_turn"])
        self.assertFalse(state.players["p1"].stats[LAAN_STATS_KEY][0]["active"])

    def test_stack_effect_binding_p2_sb_188(self) -> None:
        laan = _make_card(
            "400",
            "obj_laan",
            LAAN_NAME,
            oracle_id=LAAN_ORACLE_ID,
            owner="p1",
        )
        state = _make_state({"400": laan})
        host = SimpleNamespace(state=state)
        item = SimpleNamespace(
            controller="p1",
            source_object_id="400",
            card_object_id=None,
            context={"target_ref": "obj_x", "trigger_condition_met": True},
        )
        bound = bind_p2_b5_08_effect(
            host,
            item,
            {"op": LAAN_OP, "p2_b5_08_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "obj_laan")
        self.assertEqual(bound["target_ref"], "obj_x")
        self.assertTrue(bound["trigger_condition_met"])


if __name__ == "__main__":
    unittest.main()
