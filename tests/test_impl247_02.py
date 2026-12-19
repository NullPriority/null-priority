"""Physical entry outcomes through the shared mutation and resolution owners."""

import unittest
from dataclasses import replace
from unittest.mock import patch

import test_activated_self_transform as fixtures
from quorune.entry_counter_coordination import prepare_resolving_entry_replacement
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class PhysicalEntryTests(unittest.TestCase):
    session = fixtures.ActivatedTransformRuntimeTests.session
    add = fixtures.ActivatedTransformRuntimeTests.add
    modal = "Bala Ged Recovery // Bala Ged Sanctuary"
    front = "Bala Ged Recovery"
    land = "Bala Ged Sanctuary"

    @classmethod
    def setUpClass(cls):
        fixtures.ActivatedTransformRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def stage(self, engine, ref="spell"):
        card = self.add(engine, self.modal, seat="C", zone="hand", ref=ref)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = "B"
        card.active_face = self.front
        item = StackItem(
            stack_id="test:" + ref, ref="s:" + ref, kind="spell",
            controller="B", label=self.front, card_object_id=card.object_id,
            chosen_face=self.front, default_destination="battlefield",
            mana_colors_spent=("G",),
        )
        engine.state.stack.append(item)
        return card, item

    def test_selected_sorcery_goes_to_owner_without_battlefield_incarnation(self):
        engine = self.session(71211021).engine
        card, item = self.stage(engine)
        old = card.logical_object_id
        moved = ZoneTransitionOwner(engine).move_card(
            card.object_id, "battlefield", enter_face=self.front,
            controller="B", putting_player="B", reason="forced entry",
        )
        self.assertIs(card, moved)
        self.assertEqual("graveyard", card.zone)
        self.assertNotEqual(old, card.logical_object_id)
        self.assertIn(card.object_id, engine.state.players["C"].zones["graveyard"])
        self.assertNotIn(card.object_id, engine.state.players["B"].zones["graveyard"])
        self.assertNotIn(item, engine.state.stack)
        self.assertIsNone(card.active_face)

    def test_resolving_spell_prepares_graveyard_and_preserves_resolving_source(self):
        engine = self.session(71211022).engine
        card, item = self.stage(engine)
        item.context["currently_resolving"] = True
        before = authoritative_state_hash(engine.state)
        result = prepare_resolving_entry_replacement(
            engine, item=item, destination="battlefield", note="forced entry",
            instruction_pointer=0, selections=(), error_type=GameRuleError,
        )
        self.assertFalse(result.suspended)
        self.assertEqual("graveyard", result.destination)
        self.assertEqual("graveyard", result.replacement.requested_destination)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        ZoneTransitionOwner(engine).move_card(
            card.object_id, result.destination, controller=item.controller,
            prepared_replacement=result.replacement, reason="spell resolved",
        )
        self.assertEqual("graveyard", card.zone)
        self.assertIs(item, engine.state.stack[-1])
        self.assertEqual(("G",), item.mana_colors_spent)

    def test_undefined_stack_face_cannot_authorize_front(self):
        engine = self.session(71211023).engine
        card, item = self.stage(engine)
        card.active_face = item.chosen_face = None
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            prepare_resolving_entry_replacement(
                engine, item=item, destination="battlefield", note="lost face",
                instruction_pointer=0, selections=(), error_type=GameRuleError,
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_exile_instant_stays_private_without_replacements_or_departure(self):
        engine = self.session(71211024).engine
        card = self.add(engine, self.modal, seat="D", zone="exile", ref="hidden")
        record = engine.card_record(card)
        instant = replace(record, faces=(dict(record.faces[0], type_line="Instant"), record.faces[1]))
        before = authoritative_state_hash(engine.state)
        original = engine.card_record
        with patch.object(engine, "card_record", side_effect=lambda c: instant if c is card else original(c)), \
                patch("quorune.zone_transitions.prepare_entry_replacement_for_move") as prepare:
            for face in (None, self.front):
                moved = ZoneTransitionOwner(engine).move_card(
                    card.object_id, "battlefield", enter_face=face,
                    controller="B", putting_player="B", semantic_events=True,
                    reason="attempted arrival",
                )
                self.assertIs(card, moved)
                self.assertEqual(before, authoritative_state_hash(engine.state))
            prepare.assert_not_called()
        self.assertEqual(["D"], card.known_to)

    def test_permanent_back_is_not_vetoed_by_sorcery_front(self):
        engine = self.session(71211025).engine
        card = self.add(engine, self.modal, seat="C", zone="exile", ref="back")
        ZoneTransitionOwner(engine).move_card(
            card.object_id, "battlefield", controller="C", putting_player="C",
            enter_face=self.land, reason="instructed permanent face",
        )
        self.assertEqual(("battlefield", self.land), (card.zone, card.active_face))

    def test_batch_stay_redirect_and_permanent_replay(self):
        engine = self.session(71211026).engine
        hidden = self.add(engine, self.modal, seat="D", zone="exile", ref="stay")
        staged, item = self.stage(engine)
        entrant = self.add(engine, "Generic Bound Body", seat="A", zone="hand", ref="body")

        def run():
            stay, spell, body = (engine.state.cards[c.object_id] for c in (hidden, staged, entrant))
            before = stay.to_dict()
            moved = ZoneTransitionOwner(engine).move_cards_simultaneously(
                [(c.object_id, "battlefield") for c in (stay, spell, body)],
                reason="mixed entries", log=True,
                entry_faces={spell.object_id: self.front},
                destination_controllers={stay.object_id: "B", spell.object_id: "B", body.object_id: "A"},
                putting_players={stay.object_id: "B", spell.object_id: "B", body.object_id: "A"},
            )
            self.assertEqual(before, stay.to_dict())
            self.assertEqual({"spell", "body"}, {c.ref for c in moved})
            self.assertEqual(("graveyard", "battlefield"), (spell.zone, body.zone))
            self.assertEqual(spell.zone_timestamp, body.zone_timestamp)
            self.assertNotIn(item, engine.state.stack)
            return authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(GameRuleError, "replay batch"):
            with engine.transaction():
                expected = run()
                raise GameRuleError("replay batch")
        self.assertEqual(expected, run())

    def test_all_stay_batch_preserves_timestamp_and_information(self):
        engine = self.session(71211027).engine
        card = self.add(engine, self.modal, seat="D", zone="hand", ref="stay")
        before = authoritative_state_hash(engine.state)
        result = ZoneTransitionOwner(engine).move_cards_simultaneously(
            [(card.object_id, "battlefield")], reason="invalid front",
            destination_controllers={card.object_id: "B"},
            putting_players={card.object_id: "B"}, log=True,
        )
        self.assertEqual([], result)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_rollback_after_redirect_restores_stack_and_retry(self):
        engine = self.session(71211028).engine
        card, item = self.stage(engine)
        before = authoritative_state_hash(engine.state)
        owner = ZoneTransitionOwner(engine)
        with self.assertRaisesRegex(GameRuleError, "postcommit witness"):
            with engine.transaction():
                owner.move_card(card.object_id, "battlefield", enter_face=self.front,
                                controller="B", putting_player="B", reason="forced entry")
                self.assertEqual("graveyard", engine.state.cards[card.object_id].zone)
                raise GameRuleError("postcommit witness")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(item.ref, engine.state.stack[-1].ref)
        retried = owner.move_card(card.object_id, "battlefield", enter_face=self.front,
                                  controller="B", putting_player="B", reason="forced entry")
        self.assertEqual("graveyard", retried.zone)

    def test_transformed_effect_refuses_nonpermanent_back_before_zone_call(self):
        engine = self.session(71211029).engine
        card = self.add(engine, self.modal, zone="exile", ref="invalid")
        record = engine.card_record(card)
        invalid = replace(record, faces=(record.faces[0], dict(record.faces[1], type_line="Instant")))
        before = authoritative_state_hash(engine.state)
        from quorune.effect_runtime.damage_life_and_turns import _apply_return_transformed

        with patch.object(engine, "card_record", return_value=invalid), patch.object(engine, "move_card") as move:
            result = _apply_return_transformed(
                engine, {"card": card.ref}, actor="A", operation="return_transformed", reason="return",
            )
        self.assertEqual("", result)
        move.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_same_pair_on_two_sources_keeps_blocked_front_linked(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import (
            current_linked_ability_exile, exile_for_linked_ability,
            public_linked_exile_refs, return_linked_ability_exile,
        )

        engine = self.session(4065247).engine
        a = self.add(engine, "Generic Bound Body", seat="A", ref="left")
        b = self.add(engine, "Generic Bound Body", seat="B", ref="right")
        land = self.add(engine, self.modal, seat="D", ref="land")
        land.active_face = self.land
        body = self.add(engine, "Generic Bound Body", seat="C", ref="creature")
        left = ContinuousObjectIdentity(a.object_id, a.logical_object_id)
        right = ContinuousObjectIdentity(b.object_id, b.logical_object_id)
        for source, card in ((left, land), (right, body)):
            exile_for_linked_ability(engine, card=card, source=source, ability_pair="same", reason="exile")
        before = authoritative_state_hash(engine.state)
        self.assertEqual([], return_linked_ability_exile(
            engine, source=left, ability_pair="same", actor="A", reason="blocked front"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual([body.ref], return_linked_ability_exile(
            engine, source=right, ability_pair="same", actor="B", reason="ordinary return"))
        self.assertEqual(("exile", "battlefield"), (land.zone, body.zone))
        self.assertEqual([land.ref], list(public_linked_exile_refs(a, engine.state.cards, lambda _: True)))
        self.assertEqual([], list(public_linked_exile_refs(b, engine.state.cards, lambda _: True)))
        self.assertEqual([], list(public_linked_exile_refs(a, engine.state.cards, lambda _: False)))
        engine.move_card(land.object_id, "exile", log=False)
        self.assertEqual((), current_linked_ability_exile(engine, source=left, ability_pair="same"))
