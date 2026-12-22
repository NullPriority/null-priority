"""Stage B unit tests for P2 Batch 4 ``p2-sb-178`` (``p2-b4-58``):
Lash Out & Martyr's Bond.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.damage_removal_lash_martyr_choices import (
    LashOutChoiceHandler,
    MartyrsBondChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_lash_martyr_runtime import (
    LASH_OUT_OP,
    LASH_OUT_ORACLE_ID,
    LASH_OUT_STATS_KEY,
    MARTYRS_BOND_OP,
    MARTYRS_BOND_ORACLE_ID,
    MARTYRS_BOND_STATS_KEY,
    LashOutIntent,
    MartyrsBondIntent,
    bind_p2_b4_58_effect,
    execute_p2_b4_58_intent,
    legal_clash_opponents_for_lash_out,
    legal_martyrs_bond_sacrifices,
    martyrs_bond_should_trigger,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_58.json"
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_178.json"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    *,
    owner: str = "P1",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str = "",
    type_line: str = "",
    mana_value: int = 0,
    marked_damage: int = 0,
) -> CardInstance:
    anns: dict[str, object] = {}
    if type_line:
        anns["type_line"] = type_line
    anns["mana_value"] = mana_value
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id or f"oid-{object_id}",
        printed_name=name,
        marked_damage=marked_damage,
        annotations=anns,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )


def _make_state(
    players: dict[str, PlayerState],
    cards: dict[str, CardInstance],
    *,
    turn_order: tuple[str, ...] = ("P1", "P2", "P3"),
    active_player: str = "P1",
    turn_sequence: int = 1,
) -> SimpleNamespace:
    return SimpleNamespace(
        players=players,
        cards=cards,
        turn_order=list(turn_order),
        active_player=active_player,
        turn_sequence=turn_sequence,
        events=[],
        annotations=[],
        turn_history=SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
    )


def _make_player(seat: str, *, life: int = 40, in_game: bool = True, library: list[str] | None = None) -> PlayerState:
    p = PlayerState(seat=seat, name=seat, life=life, in_game=in_game)
    p.zones["library"] = list(library or [])
    p.zones["graveyard"] = []
    p.zones["battlefield"] = []
    return p


class TestP2Sb178(unittest.TestCase):
    def test_wire_spec_and_fragment_hygiene_p2_sb_178(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertNotIn(")", node["match"]["exact_material"])

        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["batch_id"], "p2-sb-178")
        self.assertNotIn("test_modules", frag)
        oid_by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
        self.assertEqual(oid_by_name["Lash Out"], LASH_OUT_ORACLE_ID)
        self.assertEqual(oid_by_name["Martyr's Bond"], MARTYRS_BOND_ORACLE_ID)

    def test_registry_and_creation_dispatch_p2_sb_178(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertIn(LASH_OUT_OP, reg.operations)
        self.assertIn(MARTYRS_BOND_OP, reg.operations)
        self.assertIsInstance(reg.handler_for_operation(LASH_OUT_OP), LashOutChoiceHandler)
        self.assertIsInstance(reg.handler_for_operation(MARTYRS_BOND_OP), MartyrsBondChoiceHandler)
        self.assertIn(LashOutIntent, CREATION_INTENT_TYPES)
        self.assertIn(MartyrsBondIntent, CREATION_INTENT_TYPES)

    def test_lash_out_win_clash_deals_creature_and_controller_damage_p2_sb_178(self) -> None:
        p1_top = _make_card("10", "r10", "Big Spell", owner="P1", zone="library", mana_value=5)
        p1_next = _make_card("11", "r11", "Other Spell", owner="P1", zone="library", mana_value=2)
        p2_top = _make_card("20", "r20", "Small Spell", owner="P2", zone="library", mana_value=1)
        p2_next = _make_card("21", "r21", "Mid Spell", owner="P2", zone="library", mana_value=3)
        target = _make_card("30", "r30", "Grizzly Bears", owner="P2", type_line="Creature — Bear", mana_value=2)

        p1 = _make_player("P1", library=["10", "11"])
        p2 = _make_player("P2", life=40, library=["20", "21"])
        state = _make_state({"P1": p1, "P2": p2}, {"10": p1_top, "11": p1_next, "20": p2_top, "21": p2_next, "30": target}, turn_order=("P1", "P2"))

        handler = LashOutChoiceHandler()
        prep = handler.prepare(
            {
                "op": LASH_OUT_OP,
                "p2_b4_58_version": 1,
                "player": "P1",
                "_source_object_id": "99",
                "_source_ref": "r99",
                "target_ref": "r30",
                "opponent_seat": "P2",
                "controller_put_on": "bottom",
                "opponent_put_on": "top",
            },
            SimpleNamespace(state=state, actor="P1"),
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        result = execute_creation_intent(SimpleNamespace(state=state), prep.preparation_intents[0])

        self.assertEqual(result["status"], "resolved")
        self.assertTrue(result["clash_won"])
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(p2.life, 37)
        self.assertEqual(p1.zones["library"], ["11", "10"])
        self.assertEqual(p2.zones["library"], ["20", "21"])
        self.assertEqual(len(p1.stats[LASH_OUT_STATS_KEY]), 1)

    def test_lash_out_tie_or_empty_library_and_fizzle_p2_sb_178(self) -> None:
        # Tie clash -> no controller damage.
        c1 = _make_card("10", "r10", "Two Drop", owner="P1", zone="library", mana_value=2)
        c2 = _make_card("20", "r20", "Other Two Drop", owner="P2", zone="library", mana_value=2)
        target = _make_card("30", "r30", "Target Creature", owner="P2", type_line="Creature — Elf")
        p1 = _make_player("P1", library=["10"])
        p2 = _make_player("P2", life=40, library=["20"])
        state = _make_state({"P1": p1, "P2": p2}, {"10": c1, "20": c2, "30": target}, turn_order=("P1", "P2"))

        res_tie = execute_p2_b4_58_intent(
            SimpleNamespace(state=state),
            LashOutIntent(controller="P1", source_ref="r99", source_object_id="99", target_ref="r30", opponent_seat="P2"),
        )
        self.assertFalse(res_tie["clash_won"])
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(p2.life, 40)

        # Opponent library empty while caster has a card -> caster wins clash.
        p2.zones["library"] = []
        res_empty = execute_p2_b4_58_intent(
            SimpleNamespace(state=state),
            LashOutIntent(controller="P1", source_ref="r99", source_object_id="99", target_ref="r30", opponent_seat="P2"),
        )
        self.assertTrue(res_empty["clash_won"])
        self.assertEqual(p2.life, 37)

        # Missing target -> fizzles.
        res_fizz = execute_p2_b4_58_intent(
            SimpleNamespace(state=state),
            LashOutIntent(controller="P1", source_ref="r99", source_object_id="99", target_ref="missing"),
        )
        self.assertEqual(res_fizz["status"], "fizzled")
        self.assertEqual(res_fizz["creature_damage"], 0)
        self.assertEqual(res_fizz["controller_damage"], 0)

    def test_lash_out_legal_opponents_and_bind_p2_sb_178(self) -> None:
        p1 = _make_player("P1")
        p2 = _make_player("P2", in_game=False)
        p3 = _make_player("P3")
        state = _make_state({"P1": p1, "P2": p2, "P3": p3}, {}, turn_order=("P1", "P2", "P3"), active_player="P1")
        self.assertEqual(legal_clash_opponents_for_lash_out(state, "P1"), ("P3",))

        item = StackItem(
            ref="stk-1",
            stack_id="1",
            label="Lash Out",
            kind="spell",
            controller="P1",
            source_object_id="99",
            context={"target_ref": "r30", "opponent_seat": "P3", "controller_put_on": "bottom"},
        )
        bound = bind_p2_b4_58_effect(state, item, {"op": LASH_OUT_OP, "p2_b4_58_version": 1, "player": "$controller"})
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["player"], "P1")
        self.assertEqual(bound["target_ref"], "r30")
        self.assertEqual(bound["opponent_seat"], "P3")
        self.assertEqual(bound["controller_put_on"], "bottom")

    def test_martyrs_bond_trigger_and_shared_type_sacrifices_p2_sb_178(self) -> None:
        bond = _make_card("1", "r1", "Martyr's Bond", owner="P1", oracle_id=MARTYRS_BOND_ORACLE_ID, type_line="Enchantment")
        my_art_cr = _make_card("2", "r2", "Solemn Simulacrum", owner="P1", type_line="Artifact Creature — Golem")
        my_land = _make_card("3", "r3", "Plains", owner="P1", type_line="Basic Land — Plains")
        opp_cr = _make_card("4", "r4", "Opponent Creature", owner="P2", type_line="Creature — Human")
        opp_art = _make_card("5", "r5", "Sol Ring", owner="P2", type_line="Artifact")
        opp_land = _make_card("6", "r6", "Island", owner="P2", type_line="Basic Land — Island")
        opp3_land = _make_card("7", "r7", "Forest", owner="P3", type_line="Basic Land — Forest")

        p1 = _make_player("P1")
        p2 = _make_player("P2")
        p3 = _make_player("P3")
        cards = {"1": bond, "2": my_art_cr, "3": my_land, "4": opp_cr, "5": opp_art, "6": opp_land, "7": opp3_land}
        state = _make_state({"P1": p1, "P2": p2, "P3": p3}, cards, turn_order=("P1", "P2", "P3"), active_player="P1")

        # Triggers for self and another nonland permanent you control, not for lands or opponents.
        self.assertTrue(martyrs_bond_should_trigger(state, "1", "1"))
        self.assertTrue(martyrs_bond_should_trigger(state, "1", "2"))
        self.assertFalse(martyrs_bond_should_trigger(state, "1", "3"))
        self.assertFalse(martyrs_bond_should_trigger(state, "1", "4"))

        # P2 has both artifact (r5) and creature (r4); only one must be sacrificed.
        self.assertEqual(set(legal_martyrs_bond_sacrifices(state, "P2", ("artifact", "creature"))), {"r4", "r5"})
        self.assertEqual(legal_martyrs_bond_sacrifices(state, "P3", ("artifact", "creature")), ())

        handler = MartyrsBondChoiceHandler()
        prep = handler.prepare(
            {
                "op": MARTYRS_BOND_OP,
                "p2_b4_58_version": 1,
                "player": "P1",
                "_source_object_id": "1",
                "_source_ref": "r1",
                "dying_object_id": "2",
                "dying_ref": "r2",
                "shared_types": ("artifact", "creature"),
                "opponent_sacrifices": {"P2": "r5"},
            },
            SimpleNamespace(state=state, actor="P1"),
        )
        res = execute_creation_intent(SimpleNamespace(state=state), prep.preparation_intents[0])
        self.assertEqual(res["status"], "resolved")
        # P2 sacrificed chosen artifact (Sol Ring), creature remains on battlefield.
        self.assertEqual(opp_art.zone, "graveyard")
        self.assertEqual(opp_cr.zone, "battlefield")
        # P3 had no matching permanent -> sacrificed nothing.
        self.assertEqual(opp3_land.zone, "battlefield")
        self.assertEqual(len(p1.stats[MARTYRS_BOND_STATS_KEY]), 1)
        by_opp = {entry["opponent"]: entry for entry in res["sacrifices"]}
        self.assertTrue(by_opp["P2"]["sacrificed"])
        self.assertEqual(by_opp["P2"]["ref"], "r5")
        self.assertFalse(by_opp["P3"]["sacrificed"])
        self.assertEqual(by_opp["P3"]["reason"], "no_matching_permanent")


if __name__ == "__main__":
    unittest.main()
