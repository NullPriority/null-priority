"""Stage B unit tests for P2 Batch 5 ``p2-sb-214`` (``p2-b5-34``).

Covers:
1. The Fantastic Four (``a2281c99-3f45-441b-8e78-7f1f29bf1dcd``)
2. Too Evil to Stay Dead (``e50fecff-8872-42f5-8882-41ad13d9d1ae``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem, TurnHistory
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_mana_casting_07_choices import (
    TheFantasticFourChoiceHandler,
    TooEvilToStayDeadChoiceHandler,
    TooEvilToStayDeadKeywordChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_mana_casting_04_runtime import (
    FF_MODE_COUNTERS,
    FF_MODE_DAMAGE_OPPONENTS,
    FF_MODE_DRAW,
    FF_MODE_WALL_TOKEN,
    P2_B5_34_OPS,
    THE_FANTASTIC_FOUR_MODES,
    THE_FANTASTIC_FOUR_NAME,
    THE_FANTASTIC_FOUR_OP,
    THE_FANTASTIC_FOUR_ORACLE_ID,
    TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP,
    TOO_EVIL_TO_STAY_DEAD_NAME,
    TOO_EVIL_TO_STAY_DEAD_OP,
    TOO_EVIL_TO_STAY_DEAD_ORACLE_ID,
    TOO_EVIL_TO_STAY_DEAD_THRESHOLD,
    TheFantasticFourIntent,
    TooEvilToStayDeadIntent,
    bind_p2_b5_34_effect,
    build_teamwork_declaration,
    legal_fantastic_four_modes,
    legal_reanimate_targets,
    spell_matches_fantastic_four,
    validate_teamwork_payment,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_34.json"


class _FakeSink:
    """Lightweight engine-shaped sink for Stage B unit tests."""

    def __init__(self, seats: tuple[str, ...] = ("p1", "p2", "p3")) -> None:
        players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
        for p in players.values():
            p.life = 40
            p.zones = {
                "library": [],
                "hand": [],
                "battlefield": [],
                "graveyard": [],
                "exile": [],
                "command": [],
            }
        self.state = GameState(
            game_id="test-p2-sb-214",
            config=GameConfig(seed=1),
            players=players,
            cards={},
            deck_names={seat: f"{seat}-deck" for seat in seats},
            commander_oracle_ids={seat: [] for seat in seats},
            turn_order=list(seats),
            active_player=seats[0],
            current_turn=None,
            last_normal_turn_player=None,
            turn_sequence=1,
            stack=[],
            events=[],
            annotations=[],
            turn_history=TurnHistory(schema_version=1),
        )
        self.actor = seats[0]
        self.card_db = None

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        rev = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=f"ev_{rev}",
                revision=rev,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase="main",
                step="main_1",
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
        name: str,
        type_line: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        oracle_id: str = "",
        power: str | None = None,
        toughness: str | None = None,
        mana_cost: str = "",
        mana_value: int | None = None,
    ) -> CardInstance:
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "power": power,
                "toughness": toughness,
                "mana_cost": mana_cost,
                "mana_value": mana_value,
            },
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        self.state.cards[object_id] = card
        self.state.players[owner if zone != "battlefield" else ctrl].zones.setdefault(zone, []).append(object_id)
        return card

    def _effective_card_data(self, card: CardInstance) -> dict[str, Any]:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "mana_cost": ann.get("mana_cost", ""),
            "mana_value": ann.get("mana_value"),
            "keywords": list(ann.get("keywords", ())),
            "colors": list(ann.get("colors", ())),
        }


class TestP2Sb214(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_214(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in P2_B5_34_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_fantastic_four_spell_match_predicates_p2_sb_214(self) -> None:
        sink = _FakeSink()
        mv4 = sink.add_card(
            object_id="1", ref="mv4", name="MV4 Spell", type_line="Sorcery",
            zone="stack", owner="p1", mana_value=4,
        )
        pow4 = sink.add_card(
            object_id="2", ref="pow4", name="Pow4 Creature", type_line="Creature — Beast",
            zone="stack", owner="p1", power="4", toughness="2", mana_value=3,
        )
        tgh4 = sink.add_card(
            object_id="3", ref="tgh4", name="Tgh4 Creature", type_line="Creature — Wall",
            zone="stack", owner="p1", power="0", toughness="4", mana_value=2,
        )
        no4 = sink.add_card(
            object_id="4", ref="no4", name="No4 Creature", type_line="Creature — Bear",
            zone="stack", owner="p1", power="2", toughness="2", mana_value=2,
        )
        self.assertTrue(spell_matches_fantastic_four(sink, mv4))
        self.assertTrue(spell_matches_fantastic_four(sink, pow4))
        self.assertTrue(spell_matches_fantastic_four(sink, tgh4))
        self.assertFalse(spell_matches_fantastic_four(sink, no4))

    def test_fantastic_four_all_four_modes_once_per_turn_p2_sb_214(self) -> None:
        sink = _FakeSink()
        ff = sink.add_card(
            object_id="ff1",
            ref="fantastic_four_ref",
            name=THE_FANTASTIC_FOUR_NAME,
            type_line="Legendary Creature — Human Hero",
            zone="battlefield",
            owner="p1",
            oracle_id=THE_FANTASTIC_FOUR_ORACLE_ID,
            power="4",
            toughness="4",
            mana_value=4,
        )
        lib_card = sink.add_card(
            object_id="lib1", ref="lib_card_1", name="Top Card", type_line="Instant",
            zone="library", owner="p1", mana_value=1,
        )
        handler = TheFantasticFourChoiceHandler()

        # Mode 1: Wall token
        effect = {"op": THE_FANTASTIC_FOUR_OP, "p2_b5_34_version": 1, "_actor": "p1", "_source_ref": ff.ref}
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, THE_FANTASTIC_FOUR_MODES)
        comp = handler.complete(effect, {"mode": FF_MODE_WALL_TOKEN}, sink)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(sink.state.players["p1"].zones["battlefield"]), 2)

        # Repeating Wall token same turn must fail
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"mode": FF_MODE_WALL_TOKEN}, sink)

        # Mode 2: 3 damage to each opponent
        comp2 = handler.complete(effect, {"mode": FF_MODE_DAMAGE_OPPONENTS}, sink)
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(sink.state.players["p1"].life, 40)
        self.assertEqual(sink.state.players["p2"].life, 37)
        self.assertEqual(sink.state.players["p3"].life, 37)

        # Mode 3: +1/+1 counters requires legal creature target
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"mode": FF_MODE_COUNTERS}, sink)
        comp3 = handler.complete(effect, {"mode": FF_MODE_COUNTERS, "target_ref": ff.ref}, sink)
        execute_creation_intent(sink, comp3.intents[0])
        self.assertEqual(ff.counters.get("+1/+1"), 2)

        # Mode 4: Draw a card
        comp4 = handler.complete(effect, {"mode": FF_MODE_DRAW}, sink)
        execute_creation_intent(sink, comp4.intents[0])
        self.assertIn(lib_card.object_id, sink.state.players["p1"].zones["hand"])

        # All 4 chosen this turn -> auto-continue
        self.assertEqual(legal_fantastic_four_modes(sink, "p1", ff.ref, 1), ())
        prep_done = handler.prepare(effect, sink)
        self.assertIsNone(prep_done.request)
        self.assertIsNotNone(prep_done.auto_continue)

        # Next turn resets choices
        sink.state.turn_sequence = 2
        self.assertEqual(legal_fantastic_four_modes(sink, "p1", ff.ref, 2), THE_FANTASTIC_FOUR_MODES)

    def test_too_evil_to_stay_dead_keyword_and_bind_p2_sb_214(self) -> None:
        sink = _FakeSink()
        spell = sink.add_card(
            object_id="s1",
            ref="too_evil_ref",
            name=TOO_EVIL_TO_STAY_DEAD_NAME,
            type_line="Sorcery",
            zone="stack",
            owner="p1",
            oracle_id=TOO_EVIL_TO_STAY_DEAD_ORACLE_ID,
            mana_value=3,
        )
        kw_handler = TooEvilToStayDeadKeywordChoiceHandler()
        prep = kw_handler.prepare({"op": TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP, "p2_b5_34_version": 1}, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=TOO_EVIL_TO_STAY_DEAD_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b5_34_effect(sink, item, {"op": TOO_EVIL_TO_STAY_DEAD_OP, "p2_b5_34_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["threshold"], TOO_EVIL_TO_STAY_DEAD_THRESHOLD)

    def test_too_evil_to_stay_dead_without_and_with_teamwork_p2_sb_214(self) -> None:
        sink = _FakeSink()
        spell = sink.add_card(
            object_id="s1", ref="too_evil_ref", name=TOO_EVIL_TO_STAY_DEAD_NAME,
            type_line="Sorcery", zone="stack", owner="p1",
            oracle_id=TOO_EVIL_TO_STAY_DEAD_ORACLE_ID, mana_value=3,
        )
        small = sink.add_card(
            object_id="g1", ref="small_cre", name="Small Zombie",
            type_line="Creature — Zombie", zone="graveyard", owner="p1",
            power="2", toughness="2", mana_value=3,
        )
        big = sink.add_card(
            object_id="g2", ref="big_cre", name="Big Demon",
            type_line="Creature — Demon", zone="graveyard", owner="p1",
            power="7", toughness="7", mana_value=7,
        )
        sink.add_card(
            object_id="g3", ref="opp_cre", name="Opp Zombie",
            type_line="Creature — Zombie", zone="graveyard", owner="p2",
            power="2", toughness="2", mana_value=2,
        )
        helper1 = sink.add_card(
            object_id="b1", ref="helper_1", name="Helper One",
            type_line="Creature — Human", zone="battlefield", owner="p1",
            power="2", toughness="2", mana_value=2,
        )
        helper2 = sink.add_card(
            object_id="b2", ref="helper_2", name="Helper Two",
            type_line="Creature — Human", zone="battlefield", owner="p1",
            power="2", toughness="3", mana_value=3,
        )

        # Without teamwork: only small (MV <= 4) is legal
        self.assertEqual(legal_reanimate_targets(sink, "p1", used_teamwork=False), (small.ref,))
        # With teamwork: both small and big are legal (not opponent's)
        self.assertEqual(legal_reanimate_targets(sink, "p1", used_teamwork=True), (big.ref, small.ref))

        handler = TooEvilToStayDeadChoiceHandler()
        effect_no_tw = {
            "op": TOO_EVIL_TO_STAY_DEAD_OP,
            "p2_b5_34_version": 1,
            "_actor": "p1",
            "_source_ref": spell.ref,
            "used_teamwork": False,
        }
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect_no_tw, {"target_ref": big.ref}, sink)

        # Teamwork validation rejects insufficient power
        bad_decl = build_teamwork_declaration(sink, "p1", 4, (helper1.ref,))
        with self.assertRaises(Exception):
            validate_teamwork_payment(sink, "p1", spell, bad_decl)

        # With teamwork 4 paid using helper1 + helper2: reanimate big
        effect_tw = {
            "op": TOO_EVIL_TO_STAY_DEAD_OP,
            "p2_b5_34_version": 1,
            "_actor": "p1",
            "_source_ref": spell.ref,
            "used_teamwork": True,
            "teamwork_refs": (helper1.ref, helper2.ref),
            "teamwork_already_paid": False,
        }
        comp = handler.complete(effect_tw, {"target_ref": big.ref}, sink)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(big.zone, "battlefield")
        self.assertEqual(big.controller, "p1")
        self.assertTrue(helper1.tapped)
        self.assertTrue(helper2.tapped)

    def test_too_evil_to_stay_dead_no_legal_targets_fizzles_p2_sb_214(self) -> None:
        sink = _FakeSink()
        spell = sink.add_card(
            object_id="s1", ref="too_evil_ref", name=TOO_EVIL_TO_STAY_DEAD_NAME,
            type_line="Sorcery", zone="stack", owner="p1",
            oracle_id=TOO_EVIL_TO_STAY_DEAD_ORACLE_ID, mana_value=3,
        )
        handler = TooEvilToStayDeadChoiceHandler()
        prep = handler.prepare(
            {
                "op": TOO_EVIL_TO_STAY_DEAD_OP,
                "p2_b5_34_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "used_teamwork": False,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["reanimated_ref"], "")


if __name__ == "__main__":
    unittest.main()
