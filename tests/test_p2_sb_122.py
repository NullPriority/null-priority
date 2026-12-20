"""Unit tests for P2 Stage B batch ``p2-sb-122`` (``p2-b4-02``).

Covers:
- Wire spec registration and handler lookup via ``load_p2_wire_spec_handlers()``
- Real DB ``oracle_id`` verification for Falkenrath Gorger and Flood of Tears
- Falkenrath Gorger static madness grant (Vampire creatures you own not on battlefield;
  excludes non-Vampires, opponent's Vampires, battlefield Vampires, and non-creature Vampires)
- Falkenrath Gorger discard-to-exile and madness cast / graveyard choice flows
- Flood of Tears bouncing all nonland permanents while leaving lands on battlefield
- Flood of Tears < 4 nontoken permanents controlled (no put prompt; tokens don't count)
- Flood of Tears >= 4 nontoken permanents controlled (put permanent card from hand,
  including a card just returned by Flood of Tears; declining puts nothing)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b4_02_runtime import (
    FALKENRATH_GORGER_CAPABILITY,
    FALKENRATH_GORGER_DISCARD_OP,
    FALKENRATH_GORGER_MADNESS_OP,
    FALKENRATH_GORGER_NAME,
    FALKENRATH_GORGER_ORACLE_ID,
    FLOOD_OF_TEARS_CAPABILITY,
    FLOOD_OF_TEARS_NAME,
    FLOOD_OF_TEARS_OP,
    FLOOD_OF_TEARS_ORACLE_ID,
    FLOOD_OF_TEARS_PUT_OP,
    FalkenrathGorgerMadnessDiscardIntent,
    FalkenrathGorgerMadnessResolveIntent,
    FloodOfTearsBounceIntent,
    FloodOfTearsPutIntent,
    bind_p2_b4_02_effect,
    card_has_granted_madness,
    eligible_madness_discard_refs,
    falkenrath_gorger_on_battlefield,
    granted_madness_cost,
)
from tests.common import resolve_pinned_card_db


def _make_stub_state(players: tuple[str, ...] = ("p1", "p2")):
    player_map = {
        pid: SimpleNamespace(
            zones={
                "hand": [],
                "battlefield": [],
                "graveyard": [],
                "exile": [],
                "library": [],
                "stack": [],
            },
            stats={},
        )
        for pid in players
    }
    state = SimpleNamespace(
        players=player_map,
        cards={},
        annotations=[],
        events=[],
        turn_sequence=1,
        turn_order=list(players),
    )
    return state


def _add_card(
    state,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str,
    type_line: str,
    mana_cost: str = "",
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "mana_cost": mana_cost,
            "is_token": is_token,
        },
    )
    state.cards[object_id] = card
    if is_token and zone == "battlefield":
        state.players[ctrl].zones[zone].append(object_id)
    elif zone in state.players[owner].zones:
        target_player = ctrl if zone == "battlefield" else owner
        state.players[target_player].zones[zone].append(object_id)
    return card


def _make_stub_sink(state):
    def _log(actor, code, summary, details):
        state.events.append(
            SimpleNamespace(
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=state.turn_sequence,
            )
        )

    return SimpleNamespace(state=state, _log=_log, actor="p1")


class TestP2Sb122(unittest.TestCase):
    def test_wire_spec_and_oracle_ids_p2_sb_122(self):
        handlers = load_p2_wire_spec_handlers()
        by_name = {
            name: h
            for h in handlers
            for name in h.face_names
            if name in {FALKENRATH_GORGER_NAME, FLOOD_OF_TEARS_NAME}
        }
        self.assertIn(FALKENRATH_GORGER_NAME, by_name)
        self.assertIn(FLOOD_OF_TEARS_NAME, by_name)

        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_02.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        db = CardDatabase(resolve_pinned_card_db())
        gorger = db.lookup(FALKENRATH_GORGER_NAME)
        flood = db.lookup(FLOOD_OF_TEARS_NAME)
        self.assertEqual(gorger.oracle_id, FALKENRATH_GORGER_ORACLE_ID)
        self.assertEqual(flood.oracle_id, FLOOD_OF_TEARS_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in (
            FALKENRATH_GORGER_DISCARD_OP,
            FALKENRATH_GORGER_MADNESS_OP,
            FLOOD_OF_TEARS_OP,
            FLOOD_OF_TEARS_PUT_OP,
        ):
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_falkenrath_gorger_static_madness_scope_p2_sb_122(self):
        state = _make_stub_state()
        sink = _make_stub_sink(state)
        gorger = _add_card(
            state,
            object_id="g1",
            ref="gorger-1",
            oracle_id=FALKENRATH_GORGER_ORACLE_ID,
            printed_name=FALKENRATH_GORGER_NAME,
            owner="p1",
            zone="battlefield",
            type_line="Creature — Vampire Berserker",
            mana_cost="{R}",
        )
        vamp_hand = _add_card(
            state,
            object_id="v1",
            ref="vamp-hand",
            oracle_id="vamp-oid-1",
            printed_name="Vampire Nighthawk",
            owner="p1",
            zone="hand",
            type_line="Creature — Vampire Shaman",
            mana_cost="{1}{B}{B}",
        )
        vamp_gy = _add_card(
            state,
            object_id="v2",
            ref="vamp-gy",
            oracle_id="vamp-oid-2",
            printed_name="Vampire Lacerator",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Vampire Warrior",
            mana_cost="{B}",
        )
        vamp_bf = _add_card(
            state,
            object_id="v3",
            ref="vamp-bf",
            oracle_id="vamp-oid-3",
            printed_name="Battlefield Vampire",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Vampire",
            mana_cost="{2}{B}",
        )
        non_vamp = _add_card(
            state,
            object_id="n1",
            ref="bear-hand",
            oracle_id="bear-oid",
            printed_name="Grizzly Bears",
            owner="p1",
            zone="hand",
            type_line="Creature — Bear",
            mana_cost="{1}{G}",
        )
        opp_vamp = _add_card(
            state,
            object_id="o1",
            ref="opp-vamp-hand",
            oracle_id="opp-vamp-oid",
            printed_name="Opp Vampire",
            owner="p2",
            zone="hand",
            type_line="Creature — Vampire",
            mana_cost="{B}",
        )
        non_creature_vamp = _add_card(
            state,
            object_id="k1",
            ref="kindred-vamp",
            oracle_id="kindred-oid",
            printed_name="Vampire Spell",
            owner="p1",
            zone="hand",
            type_line="Kindred Instant — Vampire",
            mana_cost="{1}{B}",
        )

        self.assertTrue(falkenrath_gorger_on_battlefield(sink, "p1"))
        self.assertFalse(falkenrath_gorger_on_battlefield(sink, "p2"))
        self.assertTrue(card_has_granted_madness(sink, vamp_hand, "p1"))
        self.assertEqual(granted_madness_cost(sink, vamp_hand, "p1"), "{1}{B}{B}")
        self.assertTrue(card_has_granted_madness(sink, vamp_gy, "p1"))
        self.assertFalse(card_has_granted_madness(sink, vamp_bf, "p1"))
        self.assertFalse(card_has_granted_madness(sink, non_vamp, "p1"))
        self.assertFalse(card_has_granted_madness(sink, opp_vamp, "p1"))
        self.assertFalse(card_has_granted_madness(sink, non_creature_vamp, "p1"))
        self.assertEqual(eligible_madness_discard_refs(sink, "p1"), ("vamp-hand",))

        # Leaving the battlefield removes the static grant.
        gorger.zone = "graveyard"
        self.assertFalse(falkenrath_gorger_on_battlefield(sink, "p1"))
        self.assertFalse(card_has_granted_madness(sink, vamp_hand, "p1"))

    def test_falkenrath_gorger_discard_and_cast_flow_p2_sb_122(self):
        state = _make_stub_state()
        sink = _make_stub_sink(state)
        _add_card(
            state,
            object_id="g1",
            ref="gorger-1",
            oracle_id=FALKENRATH_GORGER_ORACLE_ID,
            printed_name=FALKENRATH_GORGER_NAME,
            owner="p1",
            zone="battlefield",
            type_line="Creature — Vampire Berserker",
            mana_cost="{R}",
        )
        vamp = _add_card(
            state,
            object_id="v1",
            ref="vamp-1",
            oracle_id="vamp-oid-1",
            printed_name="Vampire Nighthawk",
            owner="p1",
            zone="hand",
            type_line="Creature — Vampire Shaman",
            mana_cost="{1}{B}{B}",
        )

        item = StackItem(
            ref="stk-1",
            stack_id=1,
            label=FALKENRATH_GORGER_NAME,
            kind="ability",
            controller="p1",
        )
        raw_effect = {
            "op": FALKENRATH_GORGER_DISCARD_OP,
            "p2_b4_02_version": 1,
            "player": "$controller",
        }
        bound = bind_p2_b4_02_effect(sink, item, raw_effect)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "stk-1")

        registry = default_semantic_choice_registry()
        discard_handler = registry.handler_for_operation(FALKENRATH_GORGER_DISCARD_OP)
        prep = discard_handler.prepare(bound, sink)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.candidates, ("vamp-1",))

        comp = discard_handler.complete(bound, prep.request, {"refs": ["vamp-1"]}, sink)
        self.assertIsInstance(comp, SemanticChoiceCompletion)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], FalkenrathGorgerMadnessDiscardIntent)
        self.assertEqual(len(comp.prepend_effects), 1)

        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(vamp.zone, "exile")

        madness_effect = comp.prepend_effects[0]
        madness_handler = registry.handler_for_operation(FALKENRATH_GORGER_MADNESS_OP)
        m_prep = madness_handler.prepare(madness_effect, sink)
        self.assertIsInstance(m_prep.request.choice, ScalarChoice)

        m_comp = madness_handler.complete(
            madness_effect, m_prep.request, {"value": "cast"}, sink
        )
        self.assertIsInstance(m_comp.intents[0], FalkenrathGorgerMadnessResolveIntent)
        execute_creation_intent(sink, m_comp.intents[0])
        self.assertEqual(vamp.zone, "stack")

    def test_falkenrath_gorger_madness_decline_to_graveyard_p2_sb_122(self):
        state = _make_stub_state()
        sink = _make_stub_sink(state)
        _add_card(
            state,
            object_id="g1",
            ref="gorger-1",
            oracle_id=FALKENRATH_GORGER_ORACLE_ID,
            printed_name=FALKENRATH_GORGER_NAME,
            owner="p1",
            zone="battlefield",
            type_line="Creature — Vampire Berserker",
            mana_cost="{R}",
        )
        vamp = _add_card(
            state,
            object_id="v1",
            ref="vamp-1",
            oracle_id="vamp-oid-1",
            printed_name="Vampire Lacerator",
            owner="p1",
            zone="hand",
            type_line="Creature — Vampire Warrior",
            mana_cost="{B}",
        )

        execute_creation_intent(
            sink,
            FalkenrathGorgerMadnessDiscardIntent(
                actor="p1", source_ref="gorger-1", card_ref="vamp-1"
            ),
        )
        self.assertEqual(vamp.zone, "exile")

        execute_creation_intent(
            sink,
            FalkenrathGorgerMadnessResolveIntent(
                actor="p1",
                source_ref="gorger-1",
                card_ref="vamp-1",
                decision="graveyard",
                madness_cost="{B}",
            ),
        )
        self.assertEqual(vamp.zone, "graveyard")

    def test_flood_of_tears_under_four_nontoken_p2_sb_122(self):
        state = _make_stub_state()
        sink = _make_stub_sink(state)
        land = _add_card(
            state,
            object_id="l1",
            ref="island-1",
            oracle_id="island-oid",
            printed_name="Island",
            owner="p1",
            zone="battlefield",
            type_line="Basic Land — Island",
        )
        c1 = _add_card(
            state,
            object_id="c1",
            ref="c1-ref",
            oracle_id="c1-oid",
            printed_name="Perm 1",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Human",
        )
        c2 = _add_card(
            state,
            object_id="c2",
            ref="c2-ref",
            oracle_id="c2-oid",
            printed_name="Perm 2",
            owner="p1",
            zone="battlefield",
            type_line="Artifact",
        )
        c3 = _add_card(
            state,
            object_id="c3",
            ref="c3-ref",
            oracle_id="c3-oid",
            printed_name="Perm 3",
            owner="p1",
            zone="battlefield",
            type_line="Enchantment",
        )
        tok = _add_card(
            state,
            object_id="t1",
            ref="tok-1",
            oracle_id="tok-oid",
            printed_name="Treasure",
            owner="p1",
            zone="battlefield",
            type_line="Artifact — Treasure",
            is_token=True,
        )
        opp_perm = _add_card(
            state,
            object_id="o1",
            ref="opp-1",
            oracle_id="opp-oid",
            printed_name="Opp Creature",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Beast",
        )
        hand_perm = _add_card(
            state,
            object_id="h1",
            ref="hand-perm",
            oracle_id="h1-oid",
            printed_name="Omniscience",
            owner="p1",
            zone="hand",
            type_line="Enchantment",
        )

        registry = default_semantic_choice_registry()
        bounce_handler = registry.handler_for_operation(FLOOD_OF_TEARS_OP)
        effect = {
            "op": FLOOD_OF_TEARS_OP,
            "p2_b4_02_version": 1,
            "_actor": "p1",
            "_source_ref": "flood-1",
        }
        prep = bounce_handler.prepare(effect, sink)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertIsInstance(prep.auto_continue.intents[0], FloodOfTearsBounceIntent)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)

        _actor, details = execute_creation_intent(sink, prep.auto_continue.intents[0])
        self.assertEqual(details["returned_nontoken_controlled"], 3)
        self.assertEqual(details["returned_token_controlled"], 1)
        self.assertFalse(details["qualifies_for_put"])
        self.assertEqual(land.zone, "battlefield")
        self.assertEqual(c1.zone, "hand")
        self.assertEqual(c2.zone, "hand")
        self.assertEqual(c3.zone, "hand")
        self.assertEqual(opp_perm.zone, "hand")
        self.assertNotIn(tok.object_id, state.players["p1"].zones["hand"])

        put_handler = registry.handler_for_operation(FLOOD_OF_TEARS_PUT_OP)
        put_prep = put_handler.prepare(prep.auto_continue.prepend_effects[0], sink)
        self.assertIsNone(put_prep.request)
        self.assertIsInstance(put_prep.auto_continue, AutoContinue)
        self.assertEqual(hand_perm.zone, "hand")

    def test_flood_of_tears_four_nontoken_puts_bounced_permanent_p2_sb_122(self):
        state = _make_stub_state()
        sink = _make_stub_sink(state)
        bounced = []
        for idx in range(4):
            bounced.append(
                _add_card(
                    state,
                    object_id=f"p{idx}",
                    ref=f"perm-{idx}",
                    oracle_id=f"oid-{idx}",
                    printed_name=f"Permanent {idx}",
                    owner="p1",
                    zone="battlefield",
                    type_line="Artifact" if idx % 2 == 0 else "Enchantment",
                )
            )
        instant_in_hand = _add_card(
            state,
            object_id="i1",
            ref="inst-1",
            oracle_id="inst-oid",
            printed_name="Opt",
            owner="p1",
            zone="hand",
            type_line="Instant",
        )

        execute_creation_intent(
            sink, FloodOfTearsBounceIntent(actor="p1", source_ref="flood-2")
        )
        for card in bounced:
            self.assertEqual(card.zone, "hand")

        registry = default_semantic_choice_registry()
        put_handler = registry.handler_for_operation(FLOOD_OF_TEARS_PUT_OP)
        put_effect = {
            "op": FLOOD_OF_TEARS_PUT_OP,
            "p2_b4_02_version": 1,
            "_actor": "p1",
            "_source_ref": "flood-2",
        }
        put_prep = put_handler.prepare(put_effect, sink)
        self.assertIsInstance(put_prep.request.choice, ObjectChoice)
        self.assertEqual(put_prep.request.choice.min_choices, 0)
        self.assertEqual(put_prep.request.choice.max_choices, 1)
        self.assertIn("perm-0", put_prep.request.choice.candidates)
        self.assertNotIn(instant_in_hand.ref, put_prep.request.choice.candidates)

        # Put one of the just-returned permanents back onto the battlefield.
        comp = put_handler.complete(
            put_effect, put_prep.request, {"refs": ["perm-0"]}, sink
        )
        self.assertIsInstance(comp.intents[0], FloodOfTearsPutIntent)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(bounced[0].zone, "battlefield")
        self.assertEqual(bounced[1].zone, "hand")

        # Cannot put non-permanent card.
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                sink,
                FloodOfTearsPutIntent(
                    actor="p1", source_ref="flood-2", chosen_ref="inst-1"
                ),
            )


if __name__ == "__main__":
    unittest.main()
