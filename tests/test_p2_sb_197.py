"""Unit tests for P2 Stage B batch ``p2-sb-197`` (``p2-b5-17``).

Covers:
- Scout the City (ecb8e283-5cdb-4e6a-bdff-546c1617363c)
- Trickster's Stratagem (170ee399-d3cd-40ef-a340-193c0f0f6002)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.combat_triggers_scout_trickster_choices import (
    ScoutTheCityBringDownChoiceHandler,
    ScoutTheCityChooseOneChoiceHandler,
    ScoutTheCityLookAroundChoiceHandler,
    ScoutTheCityLookAroundPickChoiceHandler,
    TrickstersStratagemChoiceHandler,
    TrickstersStratagemConniveChoiceHandler,
    TrickstersStratagemConniveDiscardChoiceHandler,
    TrickstersStratagemTuckChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_03_runtime import (
    SCOUT_THE_CITY_BRING_DOWN_OP,
    SCOUT_THE_CITY_CHOOSE_ONE_OP,
    SCOUT_THE_CITY_LAST_MILLED_STAT_KEY,
    SCOUT_THE_CITY_LOOK_AROUND_OP,
    SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
    SCOUT_THE_CITY_ORACLE_ID,
    TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
    TRICKSTERS_STRATAGEM_CONNIVE_OP,
    TRICKSTERS_STRATAGEM_OP,
    TRICKSTERS_STRATAGEM_ORACLE_ID,
    TRICKSTERS_STRATAGEM_TUCK_OP,
    bind_p2_b5_17_effect,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_17.json"


def _make_card(
    object_id: str,
    printed_name: str,
    *,
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    type_line: str = "Creature — Human",
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=str(object_id),
        ref=f"ref_{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "keywords": list(keywords),
        },
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    return card


def _make_host(
    cards: list[CardInstance],
    *,
    p1_life: int = 40,
    p2_life: int = 40,
    active_player: str = "p1",
) -> SimpleNamespace:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = p1_life
    p2.life = p2_life
    players = {"p1": p1, "p2": p2}
    cards_map: dict[str, CardInstance] = {}
    for card in cards:
        cards_map[card.object_id] = card
        seat = card.controller if card.zone == "battlefield" else card.owner
        zlist = players[seat].zones.setdefault(card.zone, [])
        if card.object_id not in zlist:
            zlist.append(card.object_id)
    state = SimpleNamespace(
        players=players,
        cards=cards_map,
        events=[],
        annotations=[],
        stack=[],
        turn_order=["p1", "p2"],
        turn_sequence=1,
        active_player=active_player,
        phase="main1",
        step="main1",
        revision=1,
    )
    return SimpleNamespace(state=state, actor=active_player)


class TestP2SB197(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_197(self) -> None:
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

        registry = default_semantic_choice_registry()
        for op in (
            SCOUT_THE_CITY_CHOOSE_ONE_OP,
            SCOUT_THE_CITY_LOOK_AROUND_OP,
            SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
            SCOUT_THE_CITY_BRING_DOWN_OP,
            TRICKSTERS_STRATAGEM_OP,
            TRICKSTERS_STRATAGEM_TUCK_OP,
            TRICKSTERS_STRATAGEM_CONNIVE_OP,
            TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_scout_the_city_look_around_mill_pick_permanent_and_gain_life_p2_sb_197(
        self,
    ) -> None:
        scout = _make_card(
            "100",
            "Scout the City",
            owner="p1",
            zone="stack",
            oracle_id=SCOUT_THE_CITY_ORACLE_ID,
            type_line="Sorcery",
        )
        # Library bottom -> top: [deep, inst_top1, creature_top2, land_top3]
        deep = _make_card("10", "Deep Card", owner="p1", zone="library", type_line="Creature — Elf")
        inst = _make_card("11", "Opt", owner="p1", zone="library", type_line="Instant")
        cre = _make_card("12", "Bear", owner="p1", zone="library", type_line="Creature — Bear")
        land = _make_card("13", "Forest", owner="p1", zone="library", type_line="Basic Land — Forest")
        host = _make_host([scout, deep, inst, cre, land], p1_life=20)

        choose = ScoutTheCityChooseOneChoiceHandler()
        prep = choose.prepare(
            {"op": SCOUT_THE_CITY_CHOOSE_ONE_OP, "p2_b5_17_version": 1, "_actor": "p1", "_source_ref": scout.ref},
            host,
        )
        self.assertIsNotNone(prep.request)
        comp = choose.complete(prep.continuation_effect, {"mode": "look_around"}, host)
        for intent in comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(comp.prepend_effects[0]["op"], SCOUT_THE_CITY_LOOK_AROUND_OP)

        mill_h = ScoutTheCityLookAroundChoiceHandler()
        mill_prep = mill_h.prepare(comp.prepend_effects[0], host)
        self.assertIsNone(mill_prep.request)
        for intent in mill_prep.preparation_intents:
            execute_creation_intent(host, intent)

        # Gained 3 life, milled top 3 (13, 12, 11); 10 remains in library.
        self.assertEqual(host.state.players["p1"].life, 23)
        self.assertEqual(host.state.players["p1"].zones["library"], ["10"])
        self.assertEqual(land.zone, "graveyard")
        self.assertEqual(cre.zone, "graveyard")
        self.assertEqual(inst.zone, "graveyard")

        pick_h = ScoutTheCityLookAroundPickChoiceHandler()
        pick_prep = pick_h.prepare(mill_prep.auto_continue.prepend_effects[0], host)
        self.assertIsNotNone(pick_prep.request)
        # Only permanent cards (cre & land) are legal picks; instant is excluded.
        legal_refs = set(pick_prep.request.choice.legal_refs)
        self.assertEqual(legal_refs, {cre.ref, land.ref})
        with self.assertRaises(SemanticChoiceError):
            pick_h.complete(pick_prep.continuation_effect, {"card_ref": inst.ref}, host)

        pick_comp = pick_h.complete(pick_prep.continuation_effect, {"card_ref": cre.ref}, host)
        for intent in pick_comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(cre.zone, "hand")
        self.assertEqual(land.zone, "graveyard")
        self.assertEqual(inst.zone, "graveyard")
        self.assertNotIn(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY, host.state.players["p1"].stats)

    def test_scout_the_city_bring_down_destroys_flying_only_p2_sb_197(self) -> None:
        scout = _make_card(
            "200",
            "Scout the City",
            owner="p1",
            zone="stack",
            oracle_id=SCOUT_THE_CITY_ORACLE_ID,
            type_line="Sorcery",
        )
        flyer = _make_card(
            "201",
            "Storm Crow",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bird",
            keywords=("Flying",),
        )
        ground = _make_card(
            "202",
            "Grizzly Bears",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        indestr_flyer = _make_card(
            "203",
            "Avacyn",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Angel",
            keywords=("Flying", "Indestructible"),
        )
        host = _make_host([scout, flyer, ground, indestr_flyer])

        bd = ScoutTheCityBringDownChoiceHandler()
        prep = bd.prepare(
            {"op": SCOUT_THE_CITY_BRING_DOWN_OP, "p2_b5_17_version": 1, "_actor": "p1", "_source_ref": scout.ref},
            host,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {flyer.ref, indestr_flyer.ref})

        # Destroy normal flyer
        comp = bd.complete(prep.continuation_effect, {"target_ref": flyer.ref}, host)
        for intent in comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(flyer.zone, "graveyard")

        # Indestructible flyer survives
        comp2 = bd.complete(prep.continuation_effect, {"target_ref": indestr_flyer.ref}, host)
        for intent in comp2.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(indestr_flyer.zone, "battlefield")

    def test_tricksters_stratagem_tuck_second_from_top_and_connive_nonland_p2_sb_197(
        self,
    ) -> None:
        spell = _make_card(
            "300",
            "Trickster's Stratagem",
            owner="p1",
            zone="stack",
            oracle_id=TRICKSTERS_STRATAGEM_ORACLE_ID,
            type_line="Sorcery",
        )
        opp_cre = _make_card("301", "Opp Creature", owner="p2", zone="battlefield")
        own_cre = _make_card("302", "Own Creature", owner="p1", zone="battlefield")
        p2_bot = _make_card("310", "P2 Bottom", owner="p2", zone="library", type_line="Land")
        p2_top = _make_card("311", "P2 Top", owner="p2", zone="library", type_line="Land")
        p1_draw = _make_card("320", "P1 Draw Spell", owner="p1", zone="library", type_line="Instant")
        host = _make_host([spell, opp_cre, own_cre, p2_bot, p2_top, p1_draw])

        h1 = TrickstersStratagemChoiceHandler()
        p1_prep = h1.prepare(
            {"op": TRICKSTERS_STRATAGEM_OP, "p2_b5_17_version": 1, "_actor": "p1", "_source_ref": spell.ref},
            host,
        )
        self.assertEqual(p1_prep.request.choice.legal_refs, (opp_cre.ref,))
        c1 = h1.complete(p1_prep.continuation_effect, {"target_creature_ref": opp_cre.ref}, host)
        for intent in c1.intents:
            execute_creation_intent(host, intent)

        # Tuck decision goes to creature's owner (p2)
        h2 = TrickstersStratagemTuckChoiceHandler()
        tuck_eff = c1.prepend_effects[0]
        self.assertEqual(tuck_eff["_actor"], "p2")
        p2_prep = h2.prepare(tuck_eff, host)
        c2 = h2.complete(p2_prep.continuation_effect, {"position": "second_from_top"}, host)
        for intent in c2.intents:
            execute_creation_intent(host, intent)

        # Library bottom -> top: [310, 301, 311]
        self.assertEqual(opp_cre.zone, "library")
        self.assertEqual(host.state.players["p2"].zones["library"], ["310", "301", "311"])

        # Connive draw step goes back to controller (p1)
        h3 = TrickstersStratagemConniveChoiceHandler()
        conn_eff = c2.prepend_effects[0]
        self.assertEqual(conn_eff["_actor"], "p1")
        p3_prep = h3.prepare(conn_eff, host)
        self.assertEqual(p3_prep.request.choice.legal_refs, (own_cre.ref,))
        c3 = h3.complete(p3_prep.continuation_effect, {"connive_target_ref": own_cre.ref}, host)
        for intent in c3.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(p1_draw.zone, "hand")

        # Connive discard nonland -> +1/+1 counter on own_cre
        h4 = TrickstersStratagemConniveDiscardChoiceHandler()
        p4_prep = h4.prepare(c3.prepend_effects[0], host)
        c4 = h4.complete(p4_prep.continuation_effect, {"discard_card_ref": p1_draw.ref}, host)
        for intent in c4.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(p1_draw.zone, "graveyard")
        self.assertEqual(own_cre.counters.get("+1/+1"), 1)

    def test_tricksters_stratagem_tuck_bottom_and_connive_land_no_counter_p2_sb_197(
        self,
    ) -> None:
        spell = _make_card(
            "400",
            "Trickster's Stratagem",
            owner="p1",
            zone="stack",
            oracle_id=TRICKSTERS_STRATAGEM_ORACLE_ID,
            type_line="Sorcery",
        )
        opp_cre = _make_card("401", "Opp Creature", owner="p2", zone="battlefield")
        own_cre = _make_card("402", "Own Creature", owner="p1", zone="battlefield")
        p2_top = _make_card("411", "P2 Top", owner="p2", zone="library", type_line="Land")
        p1_land = _make_card("420", "Island", owner="p1", zone="library", type_line="Basic Land — Island")
        host = _make_host([spell, opp_cre, own_cre, p2_top, p1_land])

        # Presupplied full flow
        h1 = TrickstersStratagemChoiceHandler()
        prep1 = h1.prepare(
            {
                "op": TRICKSTERS_STRATAGEM_OP,
                "p2_b5_17_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "target_creature_ref": opp_cre.ref,
                "position": "bottom",
                "connive_target_ref": own_cre.ref,
                "discard_card_ref": p1_land.ref,
            },
            host,
        )
        for intent in prep1.preparation_intents:
            execute_creation_intent(host, intent)

        h2 = TrickstersStratagemTuckChoiceHandler()
        prep2 = h2.prepare(prep1.auto_continue.prepend_effects[0], host)
        for intent in prep2.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(host.state.players["p2"].zones["library"], ["401", "411"])

        h3 = TrickstersStratagemConniveChoiceHandler()
        prep3 = h3.prepare(prep2.auto_continue.prepend_effects[0], host)
        for intent in prep3.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(p1_land.zone, "hand")

        h4 = TrickstersStratagemConniveDiscardChoiceHandler()
        prep4 = h4.prepare(prep3.auto_continue.prepend_effects[0], host)
        for intent in prep4.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(p1_land.zone, "graveyard")
        self.assertEqual(own_cre.counters.get("+1/+1", 0), 0)

    def test_stack_effect_binding_p2_sb_197(self) -> None:
        spell = _make_card(
            "500",
            "Scout the City",
            owner="p1",
            zone="stack",
            oracle_id=SCOUT_THE_CITY_ORACLE_ID,
            type_line="Sorcery",
        )
        host = _make_host([spell])
        item = StackItem(
            ref="stk_500",
            stack_id="500",
            label="Scout the City",
            kind="spell",
            controller="p1",
            source_object_id="500",
            context={
                "mode": "bring_down",
                "effects": [
                    {
                        "op": SCOUT_THE_CITY_CHOOSE_ONE_OP,
                        "p2_b5_17_version": 1,
                    }
                ],
            },
        )
        bound = bind_p2_b5_17_effect(host, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], spell.ref)
        self.assertEqual(bound["mode"], "bring_down")


if __name__ == "__main__":
    unittest.main()
