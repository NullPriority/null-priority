import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

import test_battlefield_departure_phase_hold as hold
import test_incubate_rules as incubate
from quorune import permanent_transform as transform
from quorune import phasing
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.continuous_effect_state import _snapshot_recipients
from quorune.defined_token_faces import (
    DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_FACES_FIELD, DefinedTransformingToken,
)
from quorune.delayed_object_model import OBJECT_TIMINGS, resolved_source_convert_effect
from quorune.errors import GameRuleError
from quorune.transform_timestamp_order import _validate_delayed_face_parent


class Repair(unittest.TestCase):
    def test_copy_orientation(self):
        make = incubate.DefinedTokenFaceTests().copied_face
        for kind, destination in (("Instant", "graveyard"), ("Sorcery", "graveyard"),
                                  ("Artifact", "battlefield")):
            definition = DefinedTransformingToken(make(), make("reverse", type_line=kind), 2)
            values = {DEFINED_TOKEN_FACES_FIELD: definition.to_dict(),
                      DEFINED_TOKEN_ACTIVE_FACE_FIELD: "reverse"}
            card = NS(zone="stack", is_token=True, face_down=False,
                      annotations={"copy_overrides": values}, controller="B", owner="A")
            self.assertEqual(transform.physical_entry_plan(None, card, None).destination, destination)
            self.assertIsNone(transform.physical_entry_plan(None, card, definition.front.name).destination)
            # Explicit selection is authoritative only without a sealed copy face.
            del values[DEFINED_TOKEN_ACTIVE_FACE_FIELD]
            self.assertEqual(transform.physical_entry_plan(None, card, definition.front.name).destination,
                             "battlefield")
            values[DEFINED_TOKEN_ACTIVE_FACE_FIELD] = "stale"
            self.assertIsNone(transform.physical_entry_plan(None, card, None).destination)
            self.assertEqual(card.zone, "stack")

    def test_prohibition_before_composition(self):
        card = NS(object_id="c", logical_object_id="c@1", zone="battlefield", phased_out=False,
                  annotations={}, face_down=False, permanent_composition=object(), transform_count=0,
                  attached_to=None)
        host = NS(state=NS(cards={"c": card}))
        with patch("quorune.composition_face_changes.prepare_composition_transform_instruction") as prepare:
            for enabled in (True, False):
                transform.set_transform_prohibition(card, effect_id="effect", active=enabled)
                result = transform._prepared_transform_faces(
                    host, card, expected_transform_count=0, day_night_instruction=False)
                if enabled:
                    self.assertIsNone(result)
                    prepare.assert_not_called()
                else:
                    self.assertIs(result, prepare.return_value)
                    prepare.assert_called_once()
        self.assertEqual(card.transform_count, 0)

    def test_delayed_choice(self):
        source = NS(ref="C1", zone="battlefield", phased_out=False, logical_object_id="c@1",
                    transform_count=2)
        effect = resolved_source_convert_effect(reference="C1", logical_object_id="c@1", transform_count=2)
        context = dict(event="step.begin", dynamic_effects=[effect], delayed_trigger_ref="delay",
                       source_logical_object_id="c@1")
        item = NS(source_object_id="c", kind="triggered_ability", semantic_key=None, controller="A",
                  context=context, default_destination=None, notes="")
        trigger = NS(ref="delay", source_object_id="c", source_logical_object_id="c@1",
                     controller="A", active=False, once=True, event_kind="step.begin",
                     condition=OBJECT_TIMINGS["end_of_combat"], stack_template={"context": context})
        host = NS(state=NS(cards={"c": source}, stack=[item], delayed_triggers=[trigger]))
        retained = dict(effect=effect, remaining=[], destination=None, note="",
                        semantic_frame={"instruction_pointer": 0})
        _validate_delayed_face_parent(host, item, retained)
        for field, value in (("transform_count", 3), ("logical_object_id", "c@2"),
                             ("ref", "C2"), ("phased_out", True)):
            with patch.object(source, field, value), self.assertRaises(GameRuleError):
                _validate_delayed_face_parent(host, item, retained)


class Hold(hold.BattlefieldDeparturePhaseHoldTests):
    def test_hold_and_visibility(self):
        fixture = self
        game, source, king, equipment, _, _ = fixture.world(6104280)
        self.assertIsNone(fixture.resolve(game))
        engine = game.engine
        live = game.state.cards[king.object_id]
        identity = Identity(live.object_id, live.logical_object_id)
        self.assertEqual(_snapshot_recipients(engine, (live,), None).cards, ())
        plan = phasing.plan_untap_phasing(engine, game.state.active_player)
        forged = replace(plan, transitions=(phasing.PhaseTransition(identity, live.phasing_record, False),))
        with self.assertRaisesRegex(ValueError, "untap eligibility"):
            phasing.commit_untap_phasing(engine, forged)
        self.assertTrue(live.phased_out)
        self.assertEqual(phasing.phase_in_permanents(engine, (identity,)), (live.ref,))
        self.assertEqual(_snapshot_recipients(engine, (live,), None).identities, (identity,))
        self.assertFalse(game.state.cards[equipment.object_id].phased_out)
        stale = Identity(source.object_id, source.logical_object_id + "-old")
        self.assertEqual(phasing.phase_out_permanents(
            engine, (identity,), actor="A", reason="expired", departure_hold=stale), ())
        self.assertFalse(live.phased_out)
        self.assertEqual(phasing.phase_out_permanent(engine, identity, actor="A", reason="new"), live.ref)
        engine.move_card(source.object_id, "graveyard")
        self.assertTrue(live.phased_out)
        self.assertIsNone(live.phasing_record.battlefield_departure_hold)

    def test_expired_grant(self):
        from quorune.continuous_effect_model import (
            ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation, Layer,
        )
        game, source, king, _, _, _ = self.world(70226280)
        engine = game.engine
        live = game.state.cards[king.object_id]
        grant = ContinuousEffect(
            effect_id="fixture:grant", source_id=source.object_id, timestamp=1,
            layer=Layer.ABILITY, sublayer="6", origin=ContinuousEffectOrigin.STATIC_ABILITY,
            operations=(ContinuousOperation("add_ability", "Phasing"),),
        )
        read = engine._effective_card_data

        def effective(card, **options):
            data = read(card, **options)
            if card is live:
                return dict(data, keywords=["Phasing"], _display_effects=(grant,))
            return data

        with patch.object(engine, "_effective_card_data", side_effect=effective), patch.object(
            engine, "_battlefield_program_characteristic_effects", return_value=(grant,),
        ):
            plan = phasing.plan_untap_phasing(engine, "A")
            self.assertIn(live.object_id, {row.object.object_id for row in plan.transitions})
        with self.assertRaisesRegex(ValueError, "untap eligibility"):
            phasing.commit_untap_phasing(engine, plan)
        self.assertFalse(live.phased_out)
