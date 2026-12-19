"""CR 614 and 615 replacement proposal, continuation and commit regressions."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.damage import commit_prepared_damage_batch, prepare_damage_batch, resolve_damage_batch
from quorune.damage_modifier_state import (
    ChosenDamageSource, DamageModifierDuration, DamagePreventionShield, DamageSubject,
    GainLifePreventionAftermath, PreventionMode,
)
from quorune.damage_prevention import (
    collect_damage_modifier_effects, commit_damage_modifier_plan, damage_modifier_snapshot,
    plan_damage_modifier_commit, project_damage_modifier_snapshot, validate_pending_damage_modifiers,
)
from quorune.damage_prevention_scope import DamageModifierError, DamagePreventionScope
from quorune.errors import GameRuleError
from quorune.land_entry_coordination import preflight_batched_entry_life_payments, validate_pending_entry_origins
from quorune.record import authoritative_state_hash
from quorune.replacement import (
    AffectedObject, EntryReplacementScope, ReplaceableEvent, ReplacementEffectError,
    ReplacementEventBatch, advance_replacement_batch,
)
from quorune.replacement.applicability import condition_matches
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot,
)
from tests.test_replacement_event_tree import effect


class PreventionTests(DamageReplacementPipelineBase):
    def fixture(self):
        engine = self.session(274615, players=4).engine
        a, c = [self.add_permanent(engine, seat=seat, name="Mishra, Eminent One", ref="donor-" + seat)
                for seat in "AC"]
        engine.state.players["B"].life = 30
        shield = DamagePreventionShield(
            shield_id="one", source_id="test:shield", controller="B",
            subject=DamageSubject("B", "player", "B"), mode=PreventionMode.AMOUNT, remaining=5,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN, created_turn_sequence=engine.state.turn_sequence,
            chosen_source=ChosenDamageSource(ref=a.ref, object_id=a.object_id),
            aftermath=(GainLifePreventionAftermath(player="B", per_prevented=1),),
        )
        engine.state.damage_prevention_shields.append(shield)
        return engine, a, c, shield

    def test_chosen_source_conjoins_scope(self):
        engine, a, c, shield = self.fixture()
        engine.state.damage_prevention_shields[:] = [replace(
            shield, scope=DamagePreventionScope(source_colors_none=("R",)),
            chosen_source=ChosenDamageSource(ref=a.ref, object_id=a.object_id, required_colors=("U",)),
        )]
        rule, = collect_damage_modifier_effects(engine)
        event = self.proposal(engine, source=a, target="B").event()
        for source, colors, expected in ((a, ["U"], True), (a, ["U", "R"], False), (c, ["U"], False)):
            proposal = replace(event, payload={**event.payload, "source_object_id": source.object_id,
                                               "source_colors": colors})
            self.assertEqual(expected, condition_matches(rule.conditions, proposal))

    def test_project_and_commit_reject_duplicate_and_overlapping_spends(self):
        engine, a, _, _ = self.fixture()
        snapshot = damage_modifier_snapshot(engine)
        plan = plan_damage_modifier_commit(engine, ())
        for invalid in (replace(plan, shield_remaining=(("one", 3), ("one", 2))),
                        replace(plan, shield_remaining=(("one", 3),), remove_shields=("one",)),
                        replace(plan, shield_remaining=(("one", True),))):
            with self.assertRaises(DamageModifierError):
                project_damage_modifier_snapshot(snapshot, invalid)
            with self.assertRaises(DamageModifierError):
                commit_damage_modifier_plan(engine, invalid)
            self.assertEqual(snapshot, damage_modifier_snapshot(engine))
        valid = prepare_damage_batch(engine, (self.proposal(engine, source=a, target="B", amount=2),))
        expected = project_damage_modifier_snapshot(snapshot, valid.modifier_plan)
        commit_prepared_damage_batch(engine, valid)
        self.assertEqual(expected, damage_modifier_snapshot(engine))
        self.assertEqual(32, engine.state.players["B"].life)

    def test_offer_rejects_late_shield_and_removed_source(self):
        engine, _, _, shield = self.fixture()
        offered = collect_damage_modifier_effects(engine)
        validate_pending_damage_modifiers(engine, offered, error_type=GameRuleError)
        for rows in ([shield, replace(shield, shield_id="later")], [], [replace(shield, remaining=4)]):
            engine.state.damage_prevention_shields[:] = rows
            with self.assertRaises(GameRuleError):
                validate_pending_damage_modifiers(engine, offered, error_type=GameRuleError)

    def test_aftermath_failure_rolls_back_life_and_shield(self):
        engine, a, _, _ = self.fixture()
        prepared = prepare_damage_batch(engine, (self.proposal(engine, source=a, target="B", amount=2),))
        before = authoritative_state_hash(engine.state)
        with patch("quorune.damage.commit_prevention_aftermath", side_effect=RuntimeError("failed consequence")):
            with self.assertRaisesRegex(RuntimeError, "failed consequence"):
                commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(2, result.aftermath_events[0].applied_amount)
        self.assertEqual(32, engine.state.players["B"].life)

    def test_unpreventable_and_other_source_do_not_scale_life(self):
        engine, a, c, shield = self.fixture()
        result = resolve_damage_batch(engine, (
            self.proposal(engine, source=a, target="B", amount=2, unpreventable=True, event_id="unpreventable"),
            self.proposal(engine, source=c, target="B", amount=3, event_id="different"),
        ))
        self.assertEqual(25, engine.state.players["B"].life)
        self.assertFalse(result.aftermath_events)
        self.assertEqual([shield], engine.state.damage_prevention_shields)

    def test_prepared_prices_are_reserved_without_new_request(self):
        engine, _, _, _ = self.fixture()
        def price(key, player):
            return SimpleNamespace(object_id=key, requested_entry_pay_life=True, destination="battlefield",
                                   entry_life_payment=2, destination_controller=player)
        engine.state.players["B"].life = 3
        prepared = {"x": price("x", "B"), "y": price("y", "B")}
        with self.assertRaises(GameRuleError):
            preflight_batched_entry_life_payments(engine, prepared, None)
        prepared["y"] = price("y", "C")
        preflight_batched_entry_life_payments(engine, prepared, None)
        self.assertEqual(3, engine.state.players["B"].life)

    def test_skip_rider_reaches_counted_grant_without_opening_admission(self):
        from quorune.semantic_runtime.executor import _execute_player_intent
        from quorune.semantic_runtime.scheduled_turn_skip import ScheduledTurnSkipHandler
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec, decode_turn_skip_instruction

        engine = self.session(274614, players=4).engine
        spec = TurnSkipSpec(TurnBoundary.TURN)
        plain = engine.turn_steps.schedule_skip("B", spec)
        context = SimpleNamespace(actor="A", source=object(), query=SimpleNamespace(
            active_seats=engine.active_seats, require_active_seat=lambda seat: seat,
            require_known_seat=lambda seat: seat,
        ))
        row = {"op": "schedule_turn_skip", "player": "B", "spec": spec.to_dict(), "then_lose_life": 3}
        with self.assertRaises(ValueError):
            decode_turn_skip_instruction(row)
        handler = ScheduledTurnSkipHandler()
        for amount in (True, 0, -1, "3"):
            with self.assertRaises(SemanticNodeError):
                handler.lower({**row, "then_lose_life": amount}, context)
        intent, = handler.lower(row, context).intents
        _, (merged,) = _execute_player_intent(engine, intent)
        self.assertEqual((plain.grant_id, 2), (merged.grant_id, merged.spec.count))
        self.assertEqual([3], [r["amount"] for r in engine.state.annotations
                               if r.get("kind") == "turn.skip.then_lose_life"])
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            _execute_player_intent(engine, intent)
        self.assertEqual(before, authoritative_state_hash(engine.state))


class EntryTests(unittest.TestCase):
    def test_held_entry_rejects_returned_and_moved_incarnations(self):
        for origin in ("hand", "stack"):
            card = SimpleNamespace(ref="private", owner="A", zone=origin, logical_object_id="old")
            state = SimpleNamespace(cards={"key": card})
            event = ReplaceableEvent(event_id="entry", kind="zone.change", affected_player=None,
                                     affected_object=AffectedObject("key", "A", "A"),
                                     payload={"object_ref": card.ref, "origin": origin, "logical_object_id": "old"})
            batch = ReplacementEventBatch("batch", (event,), ("A", "B"))
            validate_pending_entry_origins(state, batch, error_type=GameRuleError)
            for card.zone, card.logical_object_id in (("battlefield", "old"), (origin, "returned")):
                with self.assertRaises(GameRuleError) as caught:
                    validate_pending_entry_origins(state, batch, error_type=GameRuleError)
                self.assertNotIn("private", str(caught.exception))

    def test_nested_library_move_respects_simultaneous_entrants(self):
        scope = EntryReplacementScope(("first", "second"), ("first", "second"))
        root = ReplaceableEvent(event_id="entry", kind="zone.change", affected_player="B",
                                payload={"origin": "library", "destination": "battlefield"}, entry_scope=scope)
        batch = ReplacementEventBatch("batch", (root,), ("B", "A"))
        def move(key):
            instruction = effect("nested", "zone.change", {"op": "nested_event", "event": {
                "kind": "zone.change", "affected_object": AffectedObject(key, "A").to_dict(),
                "payload": {"origin": "library", "destination": "exile"},
            }}, conditions={"destination": {"eq": "battlefield"}})
            return advance_replacement_batch(batch, (instruction,)).batch.events[0].children[0]
        for key in scope.entering_from_library:
            with self.assertRaises(ReplacementEffectError):
                move(key)
        self.assertEqual(scope, move("other").entry_scope)

    def test_nested_token_origin_is_derived_from_instruction(self):
        from tests.test_impl255_25 import TOKEN, token_multiplier
        root = ReplaceableEvent(event_id="root", kind="damage", affected_player="A",
                                payload={"amount": 1, "effect_generated": False})
        batch = ReplacementEventBatch("batch", (root,), ("A", "B"))
        child = effect("produce", "damage", {"op": "nested_event", "event": {
            "kind": "token.create", "affected_player": "B", "payload": {
                "tokens": [TOKEN], "effect_generated": False, "event_controller": "B",
                "created_types": ["creature"], "created_subtypes": ["saproling"],
            },
        }})
        first = advance_replacement_batch(batch, (child, token_multiplier())).batch
        second = advance_replacement_batch(batch, (token_multiplier(), child)).batch
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertIs(False, first.events[0].payload["effect_generated"])
        self.assertEqual(2, len(first.events[0].children[0].payload["tokens"]))

    def test_denied_entry_identity_is_validated_before_partition(self):
        from tests.test_darkness_crystal_linked import DarknessCrystalTests
        DarknessCrystalTests.setUpClass()
        self.addCleanup(DarknessCrystalTests.tearDownClass)
        driver = DarknessCrystalTests()
        game = driver.session(274617)
        driver.add(game.engine, "Grafdigger's Cage", seat="D")
        blocked = driver.add(game.engine, "Grizzly Bears", seat="C", zone="library", ref="hidden")
        driver.ready(game)
        snapshot = capture_zone_change_replacement_snapshot(game.engine, ((blocked.object_id, "battlefield"),))
        before = authoritative_state_hash(game.state)
        for invalid in ({}, {blocked.ref: ""}, {blocked.ref: "ok", "extra": "bad"}):
            with self.assertRaises(ValueError):
                prepare_zone_change_replacement_snapshot(snapshot, event_ids=invalid, error_type=ValueError)
        result = prepare_zone_change_replacement_snapshot(snapshot, event_ids={blocked.ref: "original"})
        self.assertTrue(result[blocked.object_id].entry_prohibited)
        self.assertEqual("original", result[blocked.object_id].event.event_id)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_copy_form_uses_projected_type_even_without_conditional_counters(self):
        import test_entry_copy_values as copies
        from tests.test_impl251_19 import PrintedCopyTests
        fixture = copies.EntryCopyValueRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        driver = PrintedCopyTests()
        driver.cards = fixture()
        for tags in (("land",), ("enchantment", "creature")):
            with patch("quorune.semantic_runtime.zone_replacement_inputs.conditional_counter_entry_types",
                       return_value=tags):
                event, effects, ref = driver._snapshot("Planeswalker", "loyalty", 2, 4, plain=True)
            chosen = driver._select(event, effects, ref)
            self.assertEqual(tags, tuple(chosen.payload["object_types"]))
            declined = driver._select(event, effects, ref, decline=True)
            self.assertEqual(event.payload["object_types"], declined.payload["object_types"])

    def test_copied_anchor_is_bound_to_donor_and_form(self):
        from quorune.entry_designations import ENTRY_DESIGNATION_HANDLER_ID
        from quorune.replacement import apply_replacement, replacement_choice

        root = ReplaceableEvent(event_id="entry", kind="zone.change", affected_player="A", payload={
            "destination": "battlefield", "origin": "hand", "object_ref": "clone",
            "entry_copy_source": "donor", "entry_copy_form": "form",
        })
        field = "entry_chosen_jeskai_temur_faction"
        def choose(donor, form, value):
            row = effect(f"copied-entry:{donor}:{ENTRY_DESIGNATION_HANDLER_ID}:clone:pair:{value}:{form}",
                         "zone.change", {"op": "set", "field": field, "value": value})
            return apply_replacement(replacement_choice(root, (row,)), (row,), row.effect_id)
        for value in ("Jeskai", "Temur"):
            self.assertEqual(value, choose("donor", "form", value).payload[field])
        for donor, form in (("other", "form"), ("donor", "stale")):
            with self.assertRaises(ReplacementEffectError):
                choose(donor, form, "Temur")

    def test_redirected_exile_loses_prior_link(self):
        from quorune.replacement import apply_replacement, replacement_choice
        from quorune.rules.linked_graveyard_play import EXILE_LINK_FIELD, PRIOR_CONTROL_FIELD, REPLACEMENT_HANDLER
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX

        original = ReplaceableEvent(event_id="death", kind="zone.change", affected_player="B",
                                    payload={"destination": "graveyard", PRIOR_CONTROL_FIELD: "B"})
        key = REPLACEMENT_HANDLER + ":source:pair"
        marker = {"effect_id": key, "source": ContinuousObjectIdentity("id", "old").to_dict(),
                  "ability_pair": LINKED_ABILITY_BINDING_PREFIX + "1" * 24}
        def move(event, identity, destination, *extra):
            row = effect(identity, "zone.change", {"op": "set", "field": "destination", "value": destination}, *extra)
            return apply_replacement(replacement_choice(event, (row,)), (row,), identity)
        direct = move(original, key, "exile", {"op": "set", "field": EXILE_LINK_FIELD, "value": marker})
        self.assertEqual(key, direct.payload[EXILE_LINK_FIELD]["effect_id"])
        redirected = move(move(direct, "redirect", "hand"), "unrelated", "exile")
        self.assertNotIn(EXILE_LINK_FIELD, redirected.payload)
