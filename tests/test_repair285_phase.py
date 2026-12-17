import unittest

import test_spell_history_transformations as history
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
from quorune.rules.attachment_actions import fixed_equip_ability_spec


class PhaseReturnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = history.SpellHistoryTransformationTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_bound_return_before_history(self):
        for index, (before, designation, after) in enumerate((
            ("Sunlit Adept", "night", "Moonlit Adept"),
            ("Moonlit Adept", "day", "Sunlit Adept"),
            ("Sunlit Adept", None, "Sunlit Adept"),
        )):
            with self.subTest(before=before, designation=designation):
                session = self.runtime.session(285100 + index)
                engine = session.engine
                active = engine.state.active_player
                card = self.runtime.add_card(session, name="Sunlit Adept", ref="returning",
                                             owner=active, active_face=before)
                identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
                phase_out_permanent(engine, identity, actor=active, reason="absence")
                engine.state.day_night = designation
                self.assertTrue(card.phased_out)
                self.assertEqual(before, card.active_face)
                plan = plan_untap_phasing(engine, active)
                self.assertEqual(plan, plan_untap_phasing(engine, active))
                self.assertEqual((identity,), commit_untap_phasing(engine, plan))
                self.assertEqual(after, card.active_face)
                self.assertEqual(designation or "day", engine.state.day_night)
                with self.assertRaises(ValueError):
                    commit_untap_phasing(engine, plan)
                self.assertEqual(after, card.active_face)

    def test_fortification_indirect_cross_controller(self):
        engine = self.runtime.session(285104).engine
        active = engine.state.active_player
        other = next(seat for seat in engine.seats if seat != active)

        def token(seat, name, line):
            ref, = engine.create_token(seat, name=name, characteristics={"type_line": line})
            return engine._resolve_object(seat, ref)

        fort = token(other, "Fort", "Token Artifact — Fortification")
        land = token(active, "Site", "Token Land")
        rock = token(active, "Rock", "Token Artifact")
        for target in (land, rock):
            engine.apply_effect({"op": "attach", "source": fort.ref, "target": target.ref,
                                 "attachment_kind": "fortification"}, actor=other)
            self.assertEqual(land.object_id, fort.attached_to)
        identity = ContinuousObjectIdentity(land.object_id, land.logical_object_id)
        phase_out_permanent(engine, identity, actor=active, reason="absence")
        self.assertTrue(fort.phasing_record.indirect)
        self.assertFalse(plan_untap_phasing(engine, other).transitions)
        commit_untap_phasing(engine, plan_untap_phasing(engine, active))
        self.assertFalse(fort.phased_out)
        self.assertEqual([fort.object_id], land.attachments)
        self.assertEqual(other, fort.controller)

    def test_fortify_never_inherits_equip_prices(self):
        self.assertIsNotNone(fixed_equip_ability_spec("Equip {2}"))
        for text in ("Fortify {2}", "Fortify {3}", "Fortify {2}\nFortify {3}"):
            self.assertIsNone(fixed_equip_ability_spec(text))
