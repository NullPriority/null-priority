"""Stage B unit tests for P2 Batch 5 ``p2-sb-225`` (``p2-b5-45``).

Covers:
1. Combustion Man (``533b107c-fd66-45ef-b74e-e6bd9b75ea8f``)
2. Joo Dee, One of Many (``4601ed7b-716e-4c89-b733-1eeabe8bf5a2``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_10_choices import (
    CombustionManChoiceHandler,
    CombustionManDecideChoiceHandler,
    JooDeeOneOfManyChoiceHandler,
    JooDeeSacrificeChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_combustion_joo_runtime import (
    CM_DECISION_DESTROY,
    CM_DECISION_TAKE_DAMAGE,
    COMBUSTION_MAN_BASE_POWER,
    COMBUSTION_MAN_DECIDE_OP,
    COMBUSTION_MAN_NAME,
    COMBUSTION_MAN_OP,
    COMBUSTION_MAN_ORACLE_ID,
    JD_SURVEIL_GRAVEYARD,
    JD_SURVEIL_NONE,
    JD_SURVEIL_TOP,
    JOO_DEE_NAME,
    JOO_DEE_OP,
    JOO_DEE_ORACLE_ID,
    JOO_DEE_SACRIFICE_OP,
    P2_B5_45_OPS,
    CombustionManIntent,
    JooDeeSacrificeIntent,
    JooDeeSurveilCopyIntent,
    bind_p2_b5_45_effect,
    can_activate_sorcery_speed,
    combustion_man_damage_amount,
    legal_battlefield_permanent_refs,
    legal_sacrifice_refs,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_45.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_225.json"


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
            game_id="test-p2-sb-225",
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
            phase="precombat_main",
            step="main",
            stack=[],
            events=[],
        )
        self.card_db = None
        self._event_seq = 0
        self._records: dict[str, dict[str, Any]] = {}

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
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
        oracle_id: str = "",
        zone: str = "battlefield",
        owner: str = "p1",
        controller: str = "p1",
        type_line: str = "Creature — Human",
        power: str | None = "2",
        toughness: str | None = "2",
        mana_cost: str = "{1}{B}",
        mana_value: int = 2,
        colors: list[str] | None = None,
        keywords: list[str] | None = None,
        counters: dict[str, int] | None = None,
        tapped: bool = False,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations={},
            zone=zone,
            owner=owner,
            controller=controller,
        )
        if counters:
            card.counters = dict(counters)
        card.tapped = tapped
        self.state.cards[object_id] = card
        self.state.players[owner if zone in ("library", "hand", "graveyard", "exile") else controller].zones.setdefault(
            zone, []
        ).append(object_id)
        self._records[name] = {
            "name": name,
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
            "mana_cost": mana_cost,
            "mana_value": mana_value,
            "colors": list(colors or ()),
            "keywords": list(keywords or ()),
        }
        return card

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict) and ann.get("is_token"):
            return {
                "name": card.printed_name,
                "type_line": ann.get("type_line", ""),
                "power": ann.get("power"),
                "toughness": ann.get("toughness"),
                "mana_cost": ann.get("mana_cost", ""),
                "mana_value": ann.get("mana_value", 0),
                "colors": list(ann.get("colors", ())),
                "keywords": list(ann.get("keywords", ())),
            }
        return dict(self._records.get(card.printed_name, {"name": card.printed_name, "type_line": ""}))


class TestP2SB225(unittest.TestCase):
    def test_wire_spec_and_fragment_hygiene_p2_sb_225(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)
                self.assertTrue(node["lowerable"])

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-225")
            self.assertNotIn("test_modules", frag)
            by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(by_name[COMBUSTION_MAN_NAME], COMBUSTION_MAN_ORACLE_ID)
            self.assertEqual(by_name[JOO_DEE_NAME], JOO_DEE_ORACLE_ID)

    def test_registry_registers_all_ops_p2_sb_225(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_45_OPS:
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

    def test_combustion_man_take_damage_path_p2_sb_225(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            object_id="cm-1",
            ref="cm_ref",
            name=COMBUSTION_MAN_NAME,
            oracle_id=COMBUSTION_MAN_ORACLE_ID,
            owner="p1",
            controller="p1",
            type_line="Legendary Creature — Human Assassin",
            power="4",
            toughness="6",
            mana_cost="{3}{R}{R}",
            mana_value=5,
            colors=["R"],
            counters={"+1/+1": 2},
        )
        target = sink.add_card(
            object_id="tgt-1",
            ref="tgt_ref",
            name="Sol Ring",
            owner="p2",
            controller="p2",
            type_line="Artifact",
            power=None,
            toughness=None,
            mana_cost="{1}",
            mana_value=1,
        )

        # Effective power includes +1/+1 counters (4 + 2 = 6).
        self.assertEqual(combustion_man_damage_amount(sink, "cm_ref"), 6)

        item = StackItem(
            ref="stk-cm-1",
            stack_id="1",
            label=COMBUSTION_MAN_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id="cm-1",
            card_object_id=None,
            context={"effects": [{"op": COMBUSTION_MAN_OP, "p2_b5_45_version": 1}]},
        )
        bound = bind_p2_b5_45_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["damage_amount"], 6)
        self.assertIn("tgt_ref", bound["legal_target_refs"])

        # Step 1: p1 chooses target permanent.
        h1 = CombustionManChoiceHandler()
        prep1 = h1.prepare(bound, sink)
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(bound, {"target_ref": "tgt_ref"}, sink)
        self.assertEqual(len(comp1.prepend_effects), 1)
        decide_eff = comp1.prepend_effects[0]
        self.assertEqual(decide_eff["op"], COMBUSTION_MAN_DECIDE_OP)
        self.assertEqual(decide_eff["_actor"], "p2")
        self.assertEqual(decide_eff["damage_amount"], 6)

        # Step 2: p2 chooses to take damage to save Sol Ring.
        h2 = CombustionManDecideChoiceHandler()
        prep2 = h2.prepare(decide_eff, sink)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(decide_eff, {"decision": CM_DECISION_TAKE_DAMAGE}, sink)
        self.assertEqual(len(comp2.intents), 1)

        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(sink.state.players["p2"].life, 34)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(details["damage_dealt"], 6)
        self.assertFalse(details["destroyed"])

    def test_combustion_man_destroy_and_indestructible_p2_sb_225(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            object_id="cm-1",
            ref="cm_ref",
            name=COMBUSTION_MAN_NAME,
            oracle_id=COMBUSTION_MAN_ORACLE_ID,
            owner="p1",
            controller="p1",
            type_line="Legendary Creature — Human Assassin",
            power="4",
            toughness="6",
            mana_cost="{3}{R}{R}",
            mana_value=5,
            colors=["R"],
        )
        mortal = sink.add_card(
            object_id="mortal-1",
            ref="mortal_ref",
            name="Bear",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            power="2",
            toughness="2",
        )
        indestr = sink.add_card(
            object_id="ind-1",
            ref="ind_ref",
            name="Darksteel Relic",
            owner="p2",
            controller="p2",
            type_line="Artifact",
            power=None,
            toughness=None,
            keywords=["Indestructible"],
        )

        # Destroy mortal permanent.
        intent1 = CombustionManIntent(
            source_ref="cm_ref",
            controller="p1",
            target_ref="mortal_ref",
            target_controller="p2",
            decision=CM_DECISION_DESTROY,
            damage_amount=COMBUSTION_MAN_BASE_POWER,
        )
        _, d1 = execute_creation_intent(sink, intent1)
        self.assertTrue(d1["destroyed"])
        self.assertEqual(mortal.zone, "graveyard")
        self.assertEqual(sink.state.players["p2"].life, 40)

        # Indestructible permanent survives.
        intent2 = CombustionManIntent(
            source_ref="cm_ref",
            controller="p1",
            target_ref="ind_ref",
            target_controller="p2",
            decision=CM_DECISION_DESTROY,
            damage_amount=COMBUSTION_MAN_BASE_POWER,
        )
        _, d2 = execute_creation_intent(sink, intent2)
        self.assertFalse(d2["destroyed"])
        self.assertEqual(indestr.zone, "battlefield")

    def test_combustion_man_fizzle_and_errors_p2_sb_225(self) -> None:
        sink = _FakeSink()
        h1 = CombustionManChoiceHandler()
        # No permanents -> auto-continue.
        prep_empty = h1.prepare({"op": COMBUSTION_MAN_OP, "p2_b5_45_version": 1, "_actor": "p1", "_source_ref": "cm_ref"}, sink)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        sink.add_card(object_id="cm-1", ref="cm_ref", name=COMBUSTION_MAN_NAME, owner="p1", controller="p1")
        with self.assertRaises(SemanticChoiceError):
            h1.complete({"op": COMBUSTION_MAN_OP, "p2_b5_45_version": 1, "_actor": "p1"}, {"target_ref": "missing"}, sink)

        h2 = CombustionManDecideChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            h2.complete(
                {"op": COMBUSTION_MAN_DECIDE_OP, "p2_b5_45_version": 1, "controller": "p1", "target_ref": "cm_ref", "target_controller": "p1"},
                {"decision": "invalid"},
                sink,
            )

        # Target left battlefield -> fizzles.
        fizzle_intent = CombustionManIntent(
            source_ref="cm_ref",
            controller="p1",
            target_ref="gone_ref",
            target_controller="p2",
            decision=CM_DECISION_DESTROY,
            damage_amount=4,
        )
        _, df = execute_creation_intent(sink, fizzle_intent)
        self.assertTrue(df["fizzled"])
        self.assertEqual(df["damage_dealt"], 0)
        self.assertFalse(df["destroyed"])

        # Off-battlefield LKI fallback uses snapshot.
        self.assertEqual(combustion_man_damage_amount(sink, "nonexistent", power_snapshot=7), 7)

    def test_joo_dee_surveil_graveyard_copy_and_sacrifice_token_p2_sb_225(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            object_id="jd-1",
            ref="jd_ref",
            name=JOO_DEE_NAME,
            oracle_id=JOO_DEE_ORACLE_ID,
            owner="p1",
            controller="p1",
            type_line="Creature — Human Advisor",
            power="2",
            toughness="2",
            mana_cost="{1}{B}",
            mana_value=2,
            colors=["B"],
        )
        top_lib = sink.add_card(
            object_id="lib-1",
            ref="lib_ref",
            name="Swamp",
            zone="library",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Swamp",
            power=None,
            toughness=None,
            mana_cost="",
            mana_value=0,
        )
        # Land is not a legal sacrifice target.
        sink.add_card(
            object_id="land-1",
            ref="land_ref",
            name="Swamp",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Swamp",
            power=None,
            toughness=None,
            mana_cost="",
            mana_value=0,
        )
        self.assertEqual(legal_sacrifice_refs(sink, "p1"), ("jd_ref",))
        self.assertTrue(can_activate_sorcery_speed(sink, "p1"))
        self.assertFalse(can_activate_sorcery_speed(sink, "p2"))

        item = StackItem(
            ref="stk-jd-1",
            stack_id="2",
            label=JOO_DEE_NAME,
            kind="activated_ability",
            controller="p1",
            source_object_id="jd-1",
            card_object_id=None,
            context={"effects": [{"op": JOO_DEE_OP, "p2_b5_45_version": 1}]},
        )
        bound = bind_p2_b5_45_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertTrue(bound["has_library_card"])

        # Step 1: surveil top card to graveyard, create token copy.
        h1 = JooDeeOneOfManyChoiceHandler()
        prep1 = h1.prepare(bound, sink)
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(bound, {"surveil_destination": JD_SURVEIL_GRAVEYARD}, sink)
        self.assertEqual(len(comp1.intents), 1)
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(comp1.prepend_effects[0]["op"], JOO_DEE_SACRIFICE_OP)

        _, d1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(d1["surveil_destination"], JD_SURVEIL_GRAVEYARD)
        self.assertEqual(top_lib.zone, "graveyard")
        token_ref = d1["token_ref"]
        self.assertTrue(token_ref)
        token_card = next(c for c in sink.state.cards.values() if c.ref == token_ref)
        self.assertEqual(token_card.zone, "battlefield")
        self.assertEqual(token_card.printed_name, JOO_DEE_NAME)
        self.assertEqual(token_card.oracle_id, JOO_DEE_ORACLE_ID)
        self.assertTrue(token_card.annotations["is_token"])
        self.assertTrue(token_card.annotations["is_copy"])

        # Step 2: newly created token copy IS a legal sacrifice target!
        sac_refs = legal_sacrifice_refs(sink, "p1")
        self.assertIn("jd_ref", sac_refs)
        self.assertIn(token_ref, sac_refs)
        self.assertNotIn("land_ref", sac_refs)

        h2 = JooDeeSacrificeChoiceHandler()
        prep2 = h2.prepare(comp1.prepend_effects[0], sink)
        self.assertIsNotNone(prep2.request)
        with self.assertRaises(SemanticChoiceError):
            h2.complete(comp1.prepend_effects[0], {"sacrifice_ref": "land_ref"}, sink)
        comp2 = h2.complete(comp1.prepend_effects[0], {"sacrifice_ref": token_ref}, sink)
        _, d2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(d2["sacrificed_ref"], token_ref)
        self.assertEqual(token_card.zone, "graveyard")

    def test_joo_dee_empty_library_and_keep_top_p2_sb_225(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            object_id="jd-1",
            ref="jd_ref",
            name=JOO_DEE_NAME,
            oracle_id=JOO_DEE_ORACLE_ID,
            owner="p1",
            controller="p1",
            type_line="Creature — Human Advisor",
            power="2",
            toughness="2",
            mana_cost="{1}{B}",
            mana_value=2,
            colors=["B"],
        )
        # Empty library -> auto-continues surveil, emits intent & prepends sacrifice.
        h1 = JooDeeOneOfManyChoiceHandler()
        prep = h1.prepare(
            {"op": JOO_DEE_OP, "p2_b5_45_version": 1, "_actor": "p1", "_source_ref": "jd_ref"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        _, d = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(d["surveil_destination"], JD_SURVEIL_NONE)
        self.assertTrue(d["token_ref"])

        # Keeping top card leaves it at index 0 of library.
        top_card = sink.add_card(
            object_id="lib-2",
            ref="lib_2_ref",
            name="Forest",
            zone="library",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Forest",
            power=None,
            toughness=None,
            mana_cost="",
            mana_value=0,
        )
        _, d_top = execute_creation_intent(
            sink,
            JooDeeSurveilCopyIntent(source_ref="jd_ref", controller="p1", surveil_destination=JD_SURVEIL_TOP),
        )
        self.assertEqual(d_top["surveil_destination"], JD_SURVEIL_TOP)
        self.assertEqual(sink.state.players["p1"].zones["library"][0], top_card.object_id)

        # Sacrifice illegal destination error check.
        with self.assertRaises(SemanticChoiceError):
            h1.complete({"op": JOO_DEE_OP, "p2_b5_45_version": 1, "_actor": "p1"}, {"surveil_destination": "hand"}, sink)

    def test_stack_effect_binding_entrypoint_p2_sb_225(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            object_id="cm-1",
            ref="cm_ref",
            name=COMBUSTION_MAN_NAME,
            oracle_id=COMBUSTION_MAN_ORACLE_ID,
            owner="p1",
            controller="p1",
            type_line="Legendary Creature — Human Assassin",
            power="4",
            toughness="6",
            mana_cost="{3}{R}{R}",
            mana_value=5,
        )
        item = StackItem(
            ref="stk-cm-2",
            stack_id="3",
            label=COMBUSTION_MAN_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id="cm-1",
            card_object_id=None,
            context={"effects": [{"op": COMBUSTION_MAN_OP, "p2_b5_45_version": 1}]},
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": COMBUSTION_MAN_OP, "p2_b5_45_version": 1}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound_effect["op"], COMBUSTION_MAN_OP)
        self.assertEqual(bound_effect["source_ref"], "cm_ref")
        self.assertIn("cm_ref", legal_battlefield_permanent_refs(sink))


if __name__ == "__main__":
    unittest.main()
