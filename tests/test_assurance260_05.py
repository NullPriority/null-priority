"""CR 702.74a and 603.2d at the spell-control and occurrence boundaries."""
import unittest

import test_casting_payment_keywords as payment
from common import find_fixture_card, load_assets, register_current_fixture_programs
from _quorune_rules_native import native_same_turn_draw_schedule
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import gain_control_of_stack_spell
from quorune.evoke import EVOKE_PAYMENT_FIELD, validate_evoke_payment_marker
from quorune.model import CardInstance, GameState, StackItem
from quorune.reflexive_trigger_model import ReflexiveTriggerProgram
from quorune.rules.reflexive_triggers import enqueue_resolving_reflexive
from quorune.turn_creature_cast_draw_model import TURN_PERMANENT_ENTRY_DRAW_VERSION
from native_database_fixture import native_database_teardown


class EntryOccurrenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_stolen_spell_uses_entry_controller_and_original_payment(self):
        fixture = payment.CastingPaymentKeywordRuntimeTests
        for paid in (False, True):
            with self.subTest(evoke=paid):
                game = fixture.session(self, 2600501)
                engine = game.engine
                card, _ = fixture.add_real_card(self, game, "Walker of the Grove")
                engine.state.players["B"].mana_pool.update({"C": 6, "G": 2})
                request = {"card": card.ref}
                if paid:
                    request["cost_option"] = "evoke"
                engine._cast("B", request)
                spell, = engine.state.stack
                gain_control_of_stack_spell(
                    engine, stack_ref=spell.ref, actor="C",
                    source=ResolutionEffectSource(stack_ref="S903"), reason="theft",
                )
                self.assertEqual(paid, validate_evoke_payment_marker(spell.context.get(EVOKE_PAYMENT_FIELD)))
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
                self.assertEqual(("B", "C", "battlefield"), (card.owner, card.controller, card.zone))
                self.assertNotIn("evoked", card.annotations)
                triggers = [item for item in fixture.pending_or_stacked_trigger_items(engine)
                            if fixture.trigger_context(item).get("evoke")]
                if not paid:
                    self.assertFalse(triggers)
                    continue
                trigger, = triggers
                self.assertEqual("C", trigger.controller)
                self.assertEqual("builtin:sacrifice-source", fixture.trigger_semantic_key(trigger))
                self.assertEqual(card.logical_object_id, fixture.trigger_context(trigger)["source_logical_object_id"])
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
                self.assertIn(card.object_id, engine.state.players["B"].zones["graveyard"])

    def test_entry_modifiers_exclude_delayed_and_reflexive_occurrences(self):
        fixture = payment.CastingPaymentKeywordRuntimeTests
        for count in (0, 2):
            with self.subTest(modifiers=count):
                game = fixture.session(self, 2600502)
                engine = game.engine
                state = engine.state
                state.priority_player = None
                state.pending_trigger_batches.clear()
                for seat in ("A", "C")[:count]:
                    modifier = find_fixture_card(engine, seat, "Panharmonicon")
                    engine.move_card(modifier.object_id, "battlefield", controller="B", log=False)
                record = self.db.lookup("Mulldrifter", fuzzy=False)
                register_current_fixture_programs(
                    self.db, engine.semantics, (record,), profile=state.config.review_profile,
                )
                creature = CardInstance(
                    object_id="fixture:mulldrifter", ref="B-mulldrifter", oracle_id=record.oracle_id,
                    printed_name=record.name, owner="B", controller="B", zone="hand",
                    zone_timestamp=state.event_sequence + 1, known_to=["B"],
                )
                state.cards[creature.object_id] = creature
                state.players["B"].zones["hand"].append(creature.object_id)
                event, label, condition = native_same_turn_draw_schedule(TURN_PERMANENT_ENTRY_DRAW_VERSION)
                engine.schedule_delayed_trigger(
                    controller="B", label=label, event_kind=event, condition=condition,
                    stack_template={}, once=False, expires_turn_sequence=state.turn_sequence,
                )
                engine.move_card(creature.object_id, "battlefield", controller="B", semantic_events=True)

                # Isolate one follow-up at the resolving-frame boundary. The
                # creature's printed draw itself has no reflexive consequence.
                parent = StackItem(
                    "fixture-parent", "S905", "triggered_ability", "B", "Follow-up",
                    source_object_id=creature.object_id, context={
                        "source_logical_object_id": creature.logical_object_id,
                        "currently_resolving": True, "private_choice": "unpublished",
                    },
                )
                child = ReflexiveTriggerProgram(
                    ({"op": "draw", "player": "B", "count": 1, "private": True},), None, ("draw",),
                )
                state.stack.append(parent)
                ref = enqueue_resolving_reflexive(engine, parent, child)
                state.stack.pop()
                saved = state.to_dict()
                restored = GameState.from_dict(saved)
                self.assertEqual(saved, restored.to_dict())
                for snapshot in (state, restored):
                    items = [item for batch in snapshot.pending_trigger_batches for item in batch.items]
                    delayed, = [item for item in items if item.label == label]
                    reflexive, = [item for item in items if item.get("context").get("reflexive_parent") == parent.ref]
                    self.assertEqual(ref, reflexive.ref)
                    self.assertNotIn("private_choice", reflexive.get("context"))
                    printed = [item for item in items if item.get("source_object_id") == creature.object_id
                               and item.get("semantic_key")]
                    self.assertEqual(1 + count, len(printed))
                    self.assertEqual(3 + count, len(items))
                    self.assertEqual(len(items), len({item.ref for item in items}))
                    self.assertEqual({"B"}, {item.controller for item in items})
                    for item in (delayed, reflexive):
                        self.assertFalse(item.get("context").get("additional_trigger_copy"))
