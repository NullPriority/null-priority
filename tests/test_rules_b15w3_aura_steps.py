"""Focused unit tests for Rules B15-w3 (CR 301.5f, 301.6, 303.4d, 303.4m, 406.6, 500.9, 500.10, 500.10a)."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from quorune.attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceKind,
    AttachmentReferenceSpec,
    capture_source_attachment_snapshot,
    resolve_source_attachment,
)
from quorune.attachments import (
    AttachmentRelationError,
    artifact_recipient_types,
    attach_objects,
    attachment_source_allowed,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    card_has_current_exile_link,
    current_linked_ability_exile,
    record_linked_ability_exile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.turn_step_owner import TURN_STEPS, TurnStepOwner


def _make_card(object_id: str, ref: str, *, owner: str = "A", zone: str = "battlefield") -> CardInstance:
    return CardInstance(object_id, ref, f"oracle-{object_id}", object_id, owner, owner, zone)


def _make_turn_host(*, format_name: str = "commander", giant_teams: dict[str, str] | None = None):
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in "ABCD"}
    config = GameConfig(format_name=format_name, giant_teams=giant_teams)
    state = GameState(
        game_id="b15w3-test",
        config=config,
        turn_order=["A", "B", "C", "D"],
        players=players,
        cards={},
        deck_names={seat: seat for seat in "ABCD"},
        commander_oracle_ids={seat: [] for seat in "ABCD"},
        active_player="A",
        last_normal_turn_player="A",
        phase="precombat_main",
        step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
        turn_sequence=1,
        current_turn=TurnEntry(turn_id="N1", player="A", extra=False, created_sequence=0),
    )
    host = MagicMock()
    host.state = state
    host._require_seat.side_effect = lambda seat, in_game=False: None
    return host, TurnStepOwner(host)


class RulesB15w3AuraStepsTests(unittest.TestCase):
    def test_b15w3_301_5f_non_equipment_equipped_creature_reference(self):
        source = _make_card("non_equip", "S1")
        host_creature = _make_card("bear", "C1")
        cards = {source.object_id: source, host_creature.object_id: host_creature}
        attach_objects(cards, source, host_creature, source_timestamp=1)

        spec = AttachmentReferenceSpec(
            relation=AttachmentReferenceKind.EQUIPPED,
            required_card_type="creature",
        )
        snap = capture_source_attachment_snapshot(cards, source, AttachmentReferenceKind.EQUIPPED)
        resolved = resolve_source_attachment(
            cards,
            snap.to_dict(),
            spec,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
        )
        self.assertIs(resolved, host_creature)

        # Source leaving battlefield still resolves pinned LKI target
        orig_logical = source.logical_object_id
        source.zone = "graveyard"
        source.zone_change_counter += 1
        lki = resolve_source_attachment(
            cards,
            snap.to_dict(),
            spec,
            source_object_id=source.object_id,
            source_logical_object_id=orig_logical,
        )
        self.assertIs(lki, host_creature)

    def test_b15w3_303_4m_non_aura_enchanted_object_reference(self):
        source = _make_card("non_aura", "S2")
        enchanted = _make_card("perm", "P1")
        cards = {source.object_id: source, enchanted.object_id: enchanted}
        attach_objects(cards, source, enchanted, source_timestamp=2)

        spec = AttachmentReferenceSpec(
            relation=AttachmentReferenceKind.ENCHANTED,
            required_card_type="permanent",
        )
        snap = capture_source_attachment_snapshot(cards, source, AttachmentReferenceKind.ENCHANTED)
        resolved = resolve_source_attachment(
            cards,
            snap.to_dict(),
            spec,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
        )
        self.assertIs(resolved, enchanted)

        wrong_spec = AttachmentReferenceSpec(
            relation=AttachmentReferenceKind.EQUIPPED,
            required_card_type="creature",
        )
        with self.assertRaises(AttachmentReferenceError):
            resolve_source_attachment(
                cards,
                snap.to_dict(),
                wrong_spec,
                source_object_id=source.object_id,
                source_logical_object_id=source.logical_object_id,
            )

    def test_b15w3_301_6_fortification_source_and_land_recipient(self):
        self.assertTrue(attachment_source_allowed({"artifact"}, {"fortification"}))
        self.assertFalse(attachment_source_allowed({"artifact", "creature"}, {"fortification"}))
        self.assertFalse(attachment_source_allowed({"battle"}, {"fortification"}))
        self.assertEqual(frozenset({"land"}), artifact_recipient_types({"fortification"}))
        self.assertEqual(
            frozenset({"creature", "land"}),
            artifact_recipient_types({"equipment", "fortification"}),
        )

    def test_b15w3_303_4d_aura_source_and_self_attachment_rejected(self):
        self.assertTrue(attachment_source_allowed({"enchantment"}, {"aura"}, enchanting=True))
        self.assertFalse(attachment_source_allowed({"enchantment", "creature"}, {"aura"}, enchanting=True))
        self.assertFalse(attachment_source_allowed({"enchantment", "creature"}, set(), enchanting=True))
        self.assertFalse(attachment_source_allowed({"battle"}, {"aura"}, enchanting=True))

        aura = _make_card("aura", "A1")
        cards = {aura.object_id: aura}
        with self.assertRaises(AttachmentRelationError):
            attach_objects(cards, aura, aura, source_timestamp=1)
        self.assertIsNone(aura.attached_to)

    def test_b15w3_406_6_linked_exile_identity_set_and_isolation(self):
        c1 = _make_card("ex1", "E1", owner="B", zone="exile")
        c2 = _make_card("ex2", "E2", owner="C", zone="exile")
        host = SimpleNamespace(state=SimpleNamespace(cards={c1.object_id: c1, c2.object_id: c2}))
        src_a = ContinuousObjectIdentity("src_a", "src_a@0")
        src_b = ContinuousObjectIdentity("src_b", "src_b@0")
        id1 = ExiledObjectIdentity(c1.object_id, c1.ref, c1.logical_object_id)
        id2 = ExiledObjectIdentity(c2.object_id, c2.ref, c2.logical_object_id)

        record_linked_ability_exile(host, source=src_a, ability_pair="pair:1", objects=(id1,))
        record_linked_ability_exile(host, source=src_b, ability_pair="pair:1", objects=(id2,))
        self.assertEqual((id1,), current_linked_ability_exile(host, source=src_a, ability_pair="pair:1"))
        self.assertEqual((id2,), current_linked_ability_exile(host, source=src_b, ability_pair="pair:1"))
        self.assertTrue(card_has_current_exile_link(c1, source_incarnation=src_a.logical_object_id, ability_pair="pair:1"))
        self.assertFalse(card_has_current_exile_link(c1, source_incarnation=src_b.logical_object_id, ability_pair="pair:1"))
        self.assertFalse(card_has_current_exile_link(c1, source_incarnation=src_a.logical_object_id, ability_pair="pair:2"))

        c1.zone_change_counter += 2
        self.assertEqual((), current_linked_ability_exile(host, source=src_a, ability_pair="pair:1"))

    def test_b15w3_500_9_step_insertion_lifo_before_anchor_and_replay(self):
        host, owner = _make_turn_host()
        state = host.state
        state.phase, state.step = "beginning", "upkeep"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))

        owner.schedule_beginning_step("A", "draw", controller_only=True)
        owner.schedule_beginning_step("A", "upkeep", controller_only=True)
        owner.schedule_beginning_step("A", "draw", controller_only=True, before="upkeep")

        # Round-trip serialization preserves insertion plan
        state = GameState.from_dict(json.loads(json.dumps(state.to_dict())))
        host.state = state

        visited = []
        for _ in range(3):
            state.phase_index = owner._advance_insertions(state.phase, state.step)
            state.phase, state.step = TURN_STEPS[state.phase_index]
            visited.append((state.phase, state.step))
        self.assertEqual(
            [("beginning", "draw"), ("beginning", "upkeep"), ("beginning", "draw")],
            visited,
        )
        # Ordinary successor after original upkeep anchor is beginning/draw
        state.phase_index = owner._advance_insertions(state.phase, state.step)
        state.phase, state.step = TURN_STEPS[state.phase_index]
        self.assertEqual(("beginning", "draw"), (state.phase, state.step))
        self.assertIsNone(owner._step_plan())

    def test_b15w3_500_10_step_after_phase_skips_other_beginning_steps(self):
        host, owner = _make_turn_host()
        state = host.state
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))

        owner.schedule_beginning_step("A", "upkeep", controller_only=True)
        state.phase_index = owner._advance_insertions(state.phase, state.step)
        state.phase, state.step = TURN_STEPS[state.phase_index]
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))

        state.phase_index = owner._advance_insertions(state.phase, state.step)
        state.phase, state.step = TURN_STEPS[state.phase_index]
        self.assertEqual(("ending", "end_step"), (state.phase, state.step))

    def test_b15w3_500_10a_controller_only_suppresses_non_turn_player_steps(self):
        host, owner = _make_turn_host()
        state = host.state
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))

        owner.schedule_beginning_step("B", "upkeep", controller_only=True)
        self.assertIsNone(owner._step_plan())

        state.phase, state.step = "ending", "end_step"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        owner.schedule_additional_end_step("B", source_ref="S-OPP", controller_only=True)
        self.assertIsNone(state.additional_end_steps)

        # In 2HG, teammate shares the active turn and DOES receive the step
        host_2hg, owner_2hg = _make_turn_host(
            format_name="two_headed_giant",
            giant_teams={"A": "x", "D": "x", "B": "y", "C": "y"},
        )
        owner_2hg.schedule_beginning_step("B", "upkeep", controller_only=True)
        self.assertIsNone(owner_2hg._step_plan())
        owner_2hg.schedule_beginning_step("D", "upkeep", controller_only=True)
        self.assertIsNotNone(owner_2hg._step_plan())


if __name__ == "__main__":
    unittest.main()
