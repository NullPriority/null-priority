import unittest

import test_conversion_eligibility as conversion
import test_spell_history_transformations as history
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.permanent_transform import PermanentTransformError, set_transform_prohibition
from quorune.phasing import (
    commit_untap_phasing, phase_in_permanents, phase_out_permanent, plan_untap_phasing,
)
from quorune.record import authoritative_state_hash
from quorune.rules.transform_opponent_designation import current_transform_opponent


class Shift(history.SpellHistoryTransformationTests):
    def test_return_sync_and_empty_plan(self):
        for designation, start, end in (
            ("night", "Sunlit Adept", "Moonlit Adept"),
            ("day", "Moonlit Adept", "Sunlit Adept"),
        ):
            game = self.session(282145)
            engine = game.engine
            seat = game.state.active_player
            card = self.add_card(game, name="Sunlit Adept", ref="bound", owner=seat, active_face=start)
            game.state.day_night = "day" if designation == "night" else "night"
            plan = plan_untap_phasing(engine, seat)
            self.assertEqual((), commit_untap_phasing(engine, plan))
            identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
            set_transform_prohibition(card, effect_id="old", active=True)
            self.assertEqual(card.ref, phase_out_permanent(engine, identity, actor=seat, reason="test"))
            with self.assertRaisesRegex(ValueError, "untap eligibility"):
                commit_untap_phasing(engine, plan)
            with self.assertRaises(PermanentTransformError):
                set_transform_prohibition(card, effect_id="new", active=True)
            set_transform_prohibition(card, effect_id="old", active=False)
            game.state.day_night = designation
            self.assertEqual(start, card.active_face)
            self.assertEqual((card.ref,), phase_in_permanents(engine, (identity,)))
            self.assertEqual((end, 1, identity.logical_object_id),
                             (card.active_face, card.transform_count, card.logical_object_id))


class Pending(conversion.ConversionEligibilityTests):
    def test_both_delayed_choices_reload(self):
        for convert in (True, False):
            game = self.session(282027 + int(convert))
            card = self.add(game.engine, "Trial Envoy // Trial Rival")
            reference = self.schedule_face_change(game.engine, card, conversion=convert)
            self.place_delayed(game.engine, reference)
            self.checkpoint(game)
            self.assertEqual("permanent.transform_opponent", self.resolve(game).kind)
            restored = self.replay(game, load=True)
            for branch in (game, restored):
                before = authoritative_state_hash(branch.state)
                self.assertFalse(branch.act("pilot:C", {"action_id": "choose", "choice": "B"}).ok)
                self.assertEqual(before, authoritative_state_hash(branch.state))
                self.assertTrue(branch.act("pilot:A", {"action_id": "choose", "choice": "B"}).ok)
                live = branch.state.cards[card.object_id]
                self.assertEqual(("Trial Rival", 1, "B"),
                                 (live.active_face, live.transform_count, current_transform_opponent(live)))
            self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

    def test_nonpermanent_face_owner_zone(self):
        for index, name in enumerate(("Bala Ged Recovery // Bala Ged Sanctuary",
                                      "Jwari Disruption // Jwari Ruins")):
            card = self.add(self.engine, name, zone="hand", ref=f"spell{index}")
            owner = self.game.state.players["A"]
            owner.zones["hand"].remove(card.object_id)
            card.zone = "stack"
            card.controller = "B"
            front, back = self.engine.card_record(card).faces
            card.active_face = back["name"]
            self.engine.move_card(card.object_id, "battlefield", enter_face=front["name"])
            self.assertEqual("graveyard", card.zone)
            self.assertIn(card.object_id, owner.zones["graveyard"])
            self.assertNotIn(card.object_id, self.game.state.players["B"].zones["graveyard"])
