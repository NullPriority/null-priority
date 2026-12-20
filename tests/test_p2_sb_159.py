"""Unit tests for P2 Stage B batch ``p2-sb-159`` (``p2-b4-39``).

Cards:
1. Leonin Arbiter (``a33f6070-590c-4be8-9180-b1ac2608cbc4``)
2. Magus of the Abyss (``66958c48-3ac7-4f41-aa3e-adacaa24ea4f``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, PlayerState, StackItem
from tests.common import resolve_pinned_card_db
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_choices.damage_removal_18_choices import (
    LeoninArbiterIgnoreChoiceHandler,
    MagusOfTheAbyssUpkeepChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_leonin_magus_runtime import (
    LEONIN_ARBITER_CAPABILITY,
    LEONIN_ARBITER_EVENT,
    LEONIN_ARBITER_IGNORE_STATS_KEY,
    LEONIN_ARBITER_NAME,
    LEONIN_ARBITER_OP,
    MAGUS_OF_THE_ABYSS_CAPABILITY,
    MAGUS_OF_THE_ABYSS_EVENT,
    MAGUS_OF_THE_ABYSS_NAME,
    MAGUS_OF_THE_ABYSS_OP,
    LeoninArbiterIgnoreIntent,
    MagusOfTheAbyssUpkeepIntent,
    active_leonin_arbiters,
    bind_p2_b4_39_effect,
    clear_leonin_arbiter_ignores_for_turn,
    has_paid_to_ignore_arbiter,
    legal_magus_upkeep_targets,
    leonin_arbiter_blocks_search,
    unpaid_leonin_arbiters_for_player,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_39.json"

LEONIN_OID = "a33f6070-590c-4be8-9180-b1ac2608cbc4"
MAGUS_OID = "66958c48-3ac7-4f41-aa3e-adacaa24ea4f"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    *,
    owner: str = "P1",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature",
    keywords: list[str] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    anns = dict(annotations or {})
    if type_line:
        anns.setdefault("type_line", type_line)
    if keywords:
        anns.setdefault("keywords", list(keywords))
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=anns,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )


def _make_state(
    cards: list[CardInstance],
    *,
    active_player: str = "P1",
    turn_number: int = 3,
    mana_p1: dict[str, int] | None = None,
    mana_p2: dict[str, int] | None = None,
) -> SimpleNamespace:
    p1_zones: dict[str, list[str]] = {"battlefield": [], "graveyard": [], "hand": [], "library": []}
    p2_zones: dict[str, list[str]] = {"battlefield": [], "graveyard": [], "hand": [], "library": []}
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        target_zones = p1_zones if card.controller == "P1" else p2_zones
        target_zones.setdefault(card.zone, []).append(card.object_id)

    p1 = PlayerState(
        seat="P1",
        name="P1",
        life=40,
        in_game=True,
        zones=p1_zones,
        mana_pool=dict(mana_p1 or {}),
        stats={},
    )
    p2 = PlayerState(
        seat="P2",
        name="P2",
        life=40,
        in_game=True,
        zones=p2_zones,
        mana_pool=dict(mana_p2 or {}),
        stats={},
    )
    return SimpleNamespace(
        players={"P1": p1, "P2": p2},
        cards=card_map,
        events=[],
        active_player=active_player,
        turn_number=turn_number,
        turn_order=["P1", "P2"],
    )


class TestP2Sb159(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_159(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)

        db = CardDatabase(resolve_pinned_card_db())
        expected_ids = {
            LEONIN_ARBITER_NAME: LEONIN_OID,
            MAGUS_OF_THE_ABYSS_NAME: MAGUS_OID,
        }
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            card_name = handler["card_name"]
            row = db.by_oracle_id(expected_ids[card_name])
            self.assertIsNotNone(row)
            self.assertEqual(row.name, card_name)
            material = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(material, row.oracle_text.strip())

        self.assertIn(LeoninArbiterIgnoreIntent, CREATION_INTENT_TYPES)
        self.assertIn(MagusOfTheAbyssUpkeepIntent, CREATION_INTENT_TYPES)

        reg = default_semantic_choice_registry()
        ops = set(reg.operations)
        self.assertIn(LEONIN_ARBITER_OP, ops)
        self.assertIn(MAGUS_OF_THE_ABYSS_OP, ops)
        self.assertIsNotNone(reg.handler_for_operation(LEONIN_ARBITER_OP))
        self.assertIsNotNone(reg.handler_for_operation(MAGUS_OF_THE_ABYSS_OP))

    def test_engine_smoke_p2_sb_159(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        deck_a = DeckDefinition(
            name="A",
            entries=[
                DeckEntry("Plains", 98, "mainboard"),
                DeckEntry(LEONIN_ARBITER_NAME, 1, "mainboard"),
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            ],
            commanders=["Isamaru, Hound of Konda"],
        )
        deck_b = DeckDefinition(
            name="B",
            entries=[
                DeckEntry("Swamp", 98, "mainboard"),
                DeckEntry(MAGUS_OF_THE_ABYSS_NAME, 1, "mainboard"),
                DeckEntry("Marrow-Gnawer", 1, "commander"),
            ],
            commanders=["Marrow-Gnawer"],
        )
        engine = CommanderEngine.create(
            db,
            {"P1": deck_a, "P2": deck_b},
            first_player="P1",
            config=GameConfig(seed=159),
        )
        self.assertIn("P1", engine.state.players)
        self.assertIn("P2", engine.state.players)

    def test_leonin_arbiter_single_pay_ignore_and_scope_p2_sb_159(self) -> None:
        arbiter = _make_card(
            "arb-1",
            "ref-arb-1",
            LEONIN_ARBITER_NAME,
            LEONIN_OID,
            owner="P1",
            type_line="Creature — Cat Cleric",
        )
        state = _make_state([arbiter], mana_p1={"W": 1, "C": 2}, mana_p2={"U": 1})
        ctx = SimpleNamespace(state=state, actor="P1")
        handler = LeoninArbiterIgnoreChoiceHandler()

        self.assertTrue(leonin_arbiter_blocks_search(state, "P1", turn_sequence=3))
        self.assertTrue(leonin_arbiter_blocks_search(state, "P2", turn_sequence=3))
        self.assertEqual(len(active_leonin_arbiters(state)), 1)

        prep = handler.prepare({"op": LEONIN_ARBITER_OP, "p2_b4_39_version": 1, "player": "P1"}, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, details = execute_creation_intent(state, prep.preparation_intents[0])
        self.assertEqual(actor, "P1")
        self.assertTrue(details["special_action"])
        self.assertFalse(details["uses_stack"])
        self.assertTrue(details["can_search_now"])
        self.assertEqual(sum(state.players["P1"].mana_pool.values()), 1)

        self.assertFalse(leonin_arbiter_blocks_search(state, "P1", turn_sequence=3))
        self.assertTrue(leonin_arbiter_blocks_search(state, "P2", turn_sequence=3))
        self.assertTrue(has_paid_to_ignore_arbiter(state, "P1", arbiter, turn_sequence=3))
        self.assertEqual(state.events[-1].code, LEONIN_ARBITER_EVENT)

        # CR 400.7: blinked arbiter gets a new object_id, prior payment no longer covers it.
        blinked = _make_card(
            "arb-2",
            "ref-arb-1",
            LEONIN_ARBITER_NAME,
            LEONIN_OID,
            owner="P1",
            type_line="Creature — Cat Cleric",
        )
        state.cards.pop("arb-1")
        state.cards["arb-2"] = blinked
        self.assertTrue(leonin_arbiter_blocks_search(state, "P1", turn_sequence=3))

        # Insufficient mana fails cleanly.
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                state,
                LeoninArbiterIgnoreIntent(
                    payer="P2",
                    arbiter_ref="ref-arb-1",
                    arbiter_object_id="arb-2",
                    turn_sequence=3,
                ),
            )

        removed = clear_leonin_arbiter_ignores_for_turn(state, turn_sequence=3)
        self.assertEqual(removed, 1)
        self.assertEqual(state.players["P1"].stats[LEONIN_ARBITER_IGNORE_STATS_KEY], [])

    def test_leonin_arbiter_multiple_requires_separate_payments_p2_sb_159(self) -> None:
        arb1 = _make_card("arb-1", "ref-arb-1", LEONIN_ARBITER_NAME, LEONIN_OID, owner="P1")
        arb2 = _make_card("arb-2", "ref-arb-2", LEONIN_ARBITER_NAME, LEONIN_OID, owner="P2")
        state = _make_state([arb1, arb2], mana_p1={"C": 4})
        ctx = SimpleNamespace(state=state, actor="P1")
        handler = LeoninArbiterIgnoreChoiceHandler()

        prep = handler.prepare({"op": LEONIN_ARBITER_OP, "p2_b4_39_version": 1, "payer": "P1"}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(set(prep.request.choice.legal_refs), {"ref-arb-1", "ref-arb-2"})

        comp1 = handler.complete(prep.continuation_effect, {"arbiter_ref": "ref-arb-1"}, ctx)
        _, d1 = execute_creation_intent(state, comp1.intents[0])
        self.assertEqual(d1["remaining_unpaid_arbiters"], 1)
        self.assertFalse(d1["can_search_now"])
        self.assertTrue(leonin_arbiter_blocks_search(state, "P1", turn_sequence=3))
        self.assertEqual(len(unpaid_leonin_arbiters_for_player(state, "P1", turn_sequence=3)), 1)

        prep2 = handler.prepare({"op": LEONIN_ARBITER_OP, "p2_b4_39_version": 1, "payer": "P1"}, ctx)
        self.assertIsNone(prep2.request)
        _, d2 = execute_creation_intent(state, prep2.preparation_intents[0])
        self.assertEqual(d2["remaining_unpaid_arbiters"], 0)
        self.assertTrue(d2["can_search_now"])
        self.assertFalse(leonin_arbiter_blocks_search(state, "P1", turn_sequence=3))

    def test_magus_upkeep_filters_hexproof_shroud_artifact_and_regen_p2_sb_159(self) -> None:
        magus = _make_card(
            "mag-1",
            "ref-mag-1",
            MAGUS_OF_THE_ABYSS_NAME,
            MAGUS_OID,
            owner="P1",
            type_line="Creature — Human Wizard",
        )
        opp_vanilla = _make_card(
            "c-1",
            "ref-c-1",
            "Grizzly Bears",
            "00000000-0000-0000-0000-000000000001",
            owner="P2",
            type_line="Creature — Bear",
            annotations={"regeneration_shield": True},
        )
        opp_artifact_creature = _make_card(
            "c-2",
            "ref-c-2",
            "Solemn Simulacrum",
            "00000000-0000-0000-0000-000000000002",
            owner="P2",
            type_line="Artifact Creature — Golem",
        )
        opp_hexproof = _make_card(
            "c-3",
            "ref-c-3",
            "Invisible Stalker",
            "00000000-0000-0000-0000-000000000003",
            owner="P2",
            type_line="Creature — Human Rogue",
            keywords=["Hexproof"],
        )
        opp_shroud = _make_card(
            "c-4",
            "ref-c-4",
            "Sylvan Safekeeper",
            "00000000-0000-0000-0000-000000000004",
            owner="P2",
            type_line="Creature — Human Wizard",
            keywords=["Shroud"],
        )
        opp_indestructible = _make_card(
            "c-5",
            "ref-c-5",
            "Darksteel Myr",
            "00000000-0000-0000-0000-000000000005",
            owner="P2",
            type_line="Creature — Myr",
            keywords=["Indestructible"],
        )
        state = _make_state(
            [magus, opp_vanilla, opp_artifact_creature, opp_hexproof, opp_shroud, opp_indestructible],
            active_player="P2",
            turn_number=4,
        )
        ctx = SimpleNamespace(state=state, actor="P1")
        legal = legal_magus_upkeep_targets(state, upkeep_player="P2", ability_controller="P1")
        self.assertEqual(legal, ("ref-c-1", "ref-c-5"))

        # Stack-effect binding resolves source ref, controller, and upkeep player.
        stack_item = StackItem(
            stack_id="stack-1",
            kind="trigger",
            ref="stk-1",
            label=MAGUS_OF_THE_ABYSS_NAME,
            source_object_id="mag-1",
            card_object_id=None,
            controller="P1",
            context={"effects": [{"op": MAGUS_OF_THE_ABYSS_OP, "p2_b4_39_version": 1}]},
        )
        bound = bind_p2_b4_39_effect(state, stack_item, {"op": MAGUS_OF_THE_ABYSS_OP, "p2_b4_39_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_controller"], "P1")
        self.assertEqual(bound["upkeep_player"], "P2")
        self.assertEqual(bound["_source_ref"], "ref-mag-1")

        handler = MagusOfTheAbyssUpkeepChoiceHandler()
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["upkeep_player"], "P2")
        self.assertEqual(prep.request.choice.legal_refs, ("ref-c-1", "ref-c-5"))

        # Illegal target (hexproof) is rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "ref-c-3"}, ctx)

        # Indestructible target stays on battlefield.
        comp_ind = handler.complete(prep.continuation_effect, {"target_ref": "ref-c-5"}, ctx)
        _, d_ind = execute_creation_intent(state, comp_ind.intents[0])
        self.assertFalse(d_ind["destroyed"])
        self.assertTrue(d_ind["indestructible"])
        self.assertEqual(opp_indestructible.zone, "battlefield")

        # Nonartifact creature with regeneration shield IS destroyed (can't be regenerated).
        comp_van = handler.complete(prep.continuation_effect, {"target_ref": "ref-c-1"}, ctx)
        _, d_van = execute_creation_intent(state, comp_van.intents[0])
        self.assertTrue(d_van["destroyed"])
        self.assertTrue(d_van["cannot_regenerate"])
        self.assertTrue(d_van["regeneration_shield_ignored"])
        self.assertEqual(opp_vanilla.zone, "graveyard")
        self.assertIn("c-1", state.players["P2"].zones["graveyard"])
        self.assertEqual(state.events[-1].code, MAGUS_OF_THE_ABYSS_EVENT)

    def test_magus_upkeep_no_legal_target_autocontinues_p2_sb_159(self) -> None:
        magus = _make_card("mag-1", "ref-mag-1", MAGUS_OF_THE_ABYSS_NAME, MAGUS_OID, owner="P1")
        art = _make_card(
            "c-2",
            "ref-c-2",
            "Solemn Simulacrum",
            "00000000-0000-0000-0000-000000000002",
            owner="P2",
            type_line="Artifact Creature — Golem",
        )
        state = _make_state([magus, art], active_player="P2", turn_number=5)
        ctx = SimpleNamespace(state=state, actor="P1")
        handler = MagusOfTheAbyssUpkeepChoiceHandler()
        prep = handler.prepare(
            {"op": MAGUS_OF_THE_ABYSS_OP, "p2_b4_39_version": 1, "_controller": "P1", "upkeep_player": "P2", "_source_ref": "ref-mag-1"},
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, details = execute_creation_intent(state, prep.preparation_intents[0])
        self.assertFalse(details["destroyed"])
        self.assertEqual(details["reason"], "no_legal_target")
        self.assertEqual(art.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
