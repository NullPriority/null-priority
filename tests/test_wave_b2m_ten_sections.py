from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.card_inspection_projection import CardInspectionProjection, _inspectable_merge, _public_components
from quorune.combat_relationship_state import (
    BlockDeclarationAssignment,
    CombatRelationshipStateError,
    commit_block_declaration,
)
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.continuous_type_dependencies import live_scope_layers
from quorune.errors import GameRuleError
from quorune.library_search_control import offered_search_choice
from quorune.model import CombatState, Event, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.projection import StateProjector
from quorune.rules.activation.battlefield_grants import is_opponent_acquired_activation
from quorune.rules.activation.proposal import unique_activation_instance, ActivationProposalError
from quorune.rules.team_combat import TeamCombat
from quorune.semantic_choices.simultaneous_movement import IndividualAction, order_individual_actions
from quorune.stack_resolution import paid_craft_source
from quorune.team import GiantLimits


def _fake_dfc_record(oracle_id: str, front_name: str, back_name: str) -> SimpleNamespace:
    return SimpleNamespace(
        oracle_id=oracle_id,
        layout="transform",
        faces=(
            {"name": front_name, "type_line": "Creature — Human", "mana_cost": "{1}{G}", "oracle_text": ""},
            {"name": back_name, "type_line": "Creature — Werewolf", "mana_cost": "", "oracle_text": ""},
        ),
    )


class _DummyInspector(CardInspectionProjection):
    def __init__(self, card, record, *, visible_to: set[str]):
        self.state = SimpleNamespace(cards={card.object_id: card})
        self.card_db = SimpleNamespace(by_oracle_id=lambda oid: record if oid == card.oracle_id else (_ for _ in ()).throw(KeyError(oid)))
        self._visible_to = visible_to

    def _card_visible(self, card, principal):
        return principal in self._visible_to


class WaveB2mTenSectionsTests(unittest.TestCase):
    def test_712_4_face_down_merged_carrier_controller_vs_spectator(self) -> None:
        record = _fake_dfc_record("oid-dfc", "Front Side", "Back Side")
        part_card = SimpleNamespace(
            object_id="p1",
            object_kind="card",
            oracle_id="oid-dfc",
            is_token=False,
            printing=None,
            annotations={},
        )
        part = SimpleNamespace(
            card_state={"face_down": False},
            copiable_values={"name": "Front Side", "oracle_text": "", "mana_cost": "{1}{G}", "type_line": "Creature", "keywords": ()},
            detached_card=lambda: part_card,
        )
        composition = SimpleNamespace(
            merges=True,
            melded_face=False,
            parts=(part,),
            topology=SimpleNamespace(components=(SimpleNamespace(is_token=False),)),
        )
        carrier = SimpleNamespace(
            object_id="c1",
            object_kind="card",
            oracle_id="oid-dfc",
            is_token=False,
            zone="battlefield",
            face_down=True,
            phased_out=False,
            annotations={},
            permanent_composition=composition,
        )
        self.assertTrue(_inspectable_merge(carrier))
        # Spectator never gets public components for a face-down merged carrier.
        self.assertEqual(_public_components(carrier), [])

        controller_inspector = _DummyInspector(carrier, record, visible_to={"pilot:A"})
        controller_obj: dict = {}
        controller_inspector._add_printed_sides(controller_obj, carrier, "pilot:A")
        self.assertIn("component_printed_sides", controller_obj)
        self.assertEqual(
            [s["name"] for s in controller_obj["component_printed_sides"][0]["printed_sides"]],
            ["Front Side", "Back Side"],
        )

        spectator_obj: dict = {}
        controller_inspector._add_printed_sides(spectator_obj, carrier, "spectator")
        self.assertNotIn("component_printed_sides", spectator_obj)

        # Detached / non-battlefield face-down merged carrier must stay redacted even for controller.
        carrier.zone = "stack"
        stack_obj: dict = {}
        controller_inspector._add_printed_sides(stack_obj, carrier, "pilot:A")
        self.assertNotIn("component_printed_sides", stack_obj)

    def test_724_4_outside_event_nested_detection(self) -> None:
        nested = Event(
            event_id=1,
            revision=1,
            turn_sequence=1,
            active_player="A",
            phase="main1",
            step="main1",
            actor="B",
            code="test.nested",
            summary="nested",
            details={"meta": [{"history": {"from_zone": "outside_game"}}]},
            visibility=["B"],
        )
        in_game = Event(
            event_id=2,
            revision=1,
            turn_sequence=1,
            active_player="A",
            phase="main1",
            step="main1",
            actor="B",
            code="test.ingame",
            summary="ingame",
            details={"meta": [{"history": {"from_zone": "hand"}}]},
            visibility=["B"],
        )
        stack_item = StackItem(
            stack_id="s1",
            ref="S1",
            kind="spell",
            controller="B",
            label="Wish",
            context={"nested": [{"cast_origin": "outside"}]},
        )
        self.assertTrue(StateProjector._outside_event(nested))
        self.assertFalse(StateProjector._outside_event(in_game))
        self.assertTrue(StateProjector._outside_event(stack_item))

    def test_724_7_offered_search_choice_strict_match(self) -> None:
        decision = SimpleNamespace(
            payload_by_actor={
                "A": {"options": [{"id": "O1", "label": "Exile with O1"}, {"id": "O2", "label": "Exile with O2"}]}
            }
        )
        self.assertTrue(offered_search_choice(decision, "A", {"choice": "O1"}))
        self.assertFalse(offered_search_choice(decision, "A", {"choice": "O3"}))
        self.assertFalse(offered_search_choice(decision, "A", {"choice": 1}))
        self.assertFalse(offered_search_choice(decision, "A", {}))

    def test_810_11_giant_limits_scaling_and_rejections(self) -> None:
        self.assertEqual(GiantLimits.for_sides((("A", "B"), ("C", "D"))), GiantLimits(30, 15))
        self.assertEqual(GiantLimits.for_sides((("A", "B", "C"), ("D", "E", "F"))), GiantLimits(45, 20))
        self.assertEqual(GiantLimits.for_sides((("A", "B", "C", "D"), ("E", "F", "G", "H"))), GiantLimits(60, 25))
        with self.assertRaises(ValueError):
            GiantLimits.for_sides((("A", "B"), ("C",)))
        with self.assertRaises(ValueError):
            GiantLimits.for_sides((("A", "B"), ("B", "C")))
        with self.assertRaises(ValueError):
            GiantLimits.for_sides((("A",), ("B",)))

    def test_810_7_shared_block_rejects_aliased_and_stale_attacker(self) -> None:
        combat = CombatState(
            attackers={"atk1": "C"},
            attack_target_context={"atk1": {"target": "C", "kind": "player", "defending_player": "C"}},
            last_attacks={"atk1": {"attacker": "atk1@1", "target": "C", "kind": "player", "defending_player": "C"}},
        )
        team = TeamCombat(attacking=("A", "B"), defending=("C", "D"), shared=True)
        atk = SimpleNamespace(
            object_id="atk1", logical_object_id="atk1@1", zone="battlefield",
            controller="A", phased_out=False, attacking="C", blocking=None,
        )
        blk = SimpleNamespace(
            object_id="blk1", logical_object_id="blk1@1", zone="battlefield",
            controller="D", phased_out=False, attacking=None, blocking=None,
        )
        cards = {"atk1": atk, "blk1": blk}
        committed = commit_block_declaration(
            combat, cards, controller=team,
            assignments=(BlockDeclarationAssignment("blk1", "atk1"),),
        )
        self.assertEqual(len(committed), 1)
        self.assertEqual(combat.blockers["atk1"], ["blk1"])
        self.assertEqual(blk.blocking, "atk1")

        # Stale attacker logical_object_id must be rejected.
        stale_atk = SimpleNamespace(**{**atk.__dict__, "logical_object_id": "atk1@2"})
        fresh_combat = CombatState(
            attackers={"atk1": "C"},
            attack_target_context={"atk1": {"target": "C", "kind": "player", "defending_player": "C"}},
            last_attacks={"atk1": {"attacker": "atk1@1", "target": "C", "kind": "player", "defending_player": "C"}},
        )
        with self.assertRaises(CombatRelationshipStateError):
            commit_block_declaration(
                fresh_combat, {"atk1": stale_atk, "blk1": blk}, controller=team,
                assignments=(BlockDeclarationAssignment("blk1", "atk1"),),
            )

        # Duplicate pair must be rejected atomically.
        with self.assertRaises(CombatRelationshipStateError):
            commit_block_declaration(
                fresh_combat, {"atk1": atk, "blk1": blk}, controller=team,
                assignments=(
                    BlockDeclarationAssignment("blk1", "atk1"),
                    BlockDeclarationAssignment("blk1", "atk1"),
                ),
            )

    def test_608_2f_order_individual_actions_apnap_and_ties(self) -> None:
        host = SimpleNamespace(apnap_order=lambda: ("A", "B", "C"))
        actions = (
            IndividualAction("C"),
            IndividualAction("A"),
            IndividualAction("B"),
        )
        self.assertEqual(
            order_individual_actions(host, actions),
            (IndividualAction("A"), IndividualAction("B"), IndividualAction("C")),
        )
        # Reject unexpected tie override when actions are untied.
        with self.assertRaises(GameRuleError):
            order_individual_actions(host, actions, chooser="A")
        # Reject duplicate object refs.
        with self.assertRaises(GameRuleError):
            order_individual_actions(
                host,
                (IndividualAction("A", "O1"), IndividualAction("B", "O1")),
            )

    def test_608_2k_paid_craft_source_tracks_identity_not_characteristics(self) -> None:
        card = SimpleNamespace(
            object_id="craft1",
            zone="exile",
            logical_object_id="craft1@3",
            is_token=False,
        )
        host = SimpleNamespace(state=SimpleNamespace(cards={"craft1": card}))
        item = SimpleNamespace(
            source_object_id="craft1",
            context={"craft_exile_identity": "craft1@3"},
        )
        self.assertIs(paid_craft_source(host, item), card)

        # Re-exiled with new logical_object_id loses subject.
        card_new = SimpleNamespace(
            object_id="craft1",
            zone="exile",
            logical_object_id="craft1@5",
            is_token=False,
        )
        host_reexiled = SimpleNamespace(state=SimpleNamespace(cards={"craft1": card_new}))
        self.assertIsNone(paid_craft_source(host_reexiled, item))

        # Malformed identity fails closed.
        bad_item = SimpleNamespace(source_object_id="craft1", context={"craft_exile_identity": ""})
        with self.assertRaises(GameRuleError):
            paid_craft_source(host, bad_item)

    def test_613_5_live_scope_layers_detects_transfer_text(self) -> None:
        e1 = ContinuousEffect(
            effect_id="e1",
            source_id="s1",
            layer=Layer.TEXT,
            sublayer="3",
            timestamp=1,
            operations=(ContinuousOperation(
                "transfer_text",
                {
                    "mode": "exchange_boxes",
                    "recipient": {"object_id": "s1", "logical_object_id": "s1@1"},
                    "donor": {"object_id": "s2", "logical_object_id": "s2@1"},
                },
            ),),
        )
        e2 = ContinuousEffect(
            effect_id="e2",
            source_id="s2",
            layer=Layer.TEXT,
            sublayer="3",
            timestamp=2,
            operations=(ContinuousOperation("replace_text", {"from": "a", "to": "b"}),),
            applies=ObjectQuerySpec(),
        )
        self.assertIn(Layer.TEXT, live_scope_layers((e1, e2), {}, None))
        # Single text effect never triggers live layer probe.
        self.assertNotIn(Layer.TEXT, live_scope_layers((e1,), {}, None))

    def test_602_5c_opponent_acquired_activation_and_uniqueness(self) -> None:
        self.assertTrue(is_opponent_acquired_activation("opponent-creature:" + "0123456789abcdef01234567" + ":ab1"))
        self.assertFalse(is_opponent_acquired_activation("opponent-creature:short:ab1"))
        self.assertFalse(is_opponent_acquired_activation("battlefield-creature:" + "0123456789abcdef01234567" + ":ab1"))
        a1 = SimpleNamespace(ability_id="dup")
        a2 = SimpleNamespace(ability_id="dup")
        with self.assertRaises(ActivationProposalError):
            unique_activation_instance((a1, a2), "dup")
        self.assertIs(unique_activation_instance((a1,), "dup"), a1)


if __name__ == "__main__":
    unittest.main()
