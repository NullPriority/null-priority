from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from common import ROOT
from quorune.abilities import ActivatedAbility
from quorune.activated_ability_descriptor import (
    SOURCE_COUNTER_PLACEMENT_CAPABILITY,
    SOURCE_COUNTER_PLACEMENT_COST,
    SOURCE_COUNTER_PLACEMENT_FIELD,
    SOURCE_COUNTER_PLACEMENT_OFFER_FIELD,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.activated_ability_catalog import compile_activated_ability_catalog
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.model import ReplacementEffectError
from quorune.replacement.replay import ReplacementContinuation
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
import test_fixed_counter_additional_costs as counter_witnesses
import test_reflexive_payments as fixture_witnesses


ORIGINALS = ("Devoted Druid", "Barrenton Medic", "Cinderhaze Wretch")
TEXT = "Put a -1/-1 counter on this creature: Untap this creature."
PRICE = SOURCE_COUNTER_PLACEMENT_COST.to_dict()
PROFILE = "commander_review"


class SourceCounterPlacementCompilerTests(unittest.TestCase):
    def test_fixed_price_round_trips_and_the_older_descriptor_shape_is_unchanged(self):
        card = replace(
            record("{T}: Add {G}.\n" + TEXT),
            type_line="Creature - Elf Druid", power="0", toughness="2",
        )
        ordinary, paid = compile_activated_ability_catalog(card)["front"]
        self.assertEqual(SOURCE_COUNTER_PLACEMENT_COST, paid.source_counter_placement_cost)
        self.assertTrue(paid.compiled_cost)
        self.assertIsNone(paid.target_schema)
        saved = paid.to_dict()
        self.assertEqual(PRICE, saved[SOURCE_COUNTER_PLACEMENT_FIELD])
        self.assertEqual(saved, ActivatedAbility.from_dict(saved).to_dict())
        old = ordinary.to_dict()
        self.assertNotIn(SOURCE_COUNTER_PLACEMENT_FIELD, old)
        self.assertEqual(old, ActivatedAbility.from_dict(old).to_dict())
        for changed in (
            {**PRICE, "counter_name": "+1/+1"},
            {**PRICE, "recipient_scope": "opponent_creature"},
            {**PRICE, "schema_version": True},
            {**PRICE, "amount": 2},
            None,
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                ActivatedAbility.from_dict({**saved, SOURCE_COUNTER_PLACEMENT_FIELD: changed})
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict({**saved, "tap_source": True})

    def test_compiles_only_the_complete_self_price_and_same_source_result(self):
        registry = load_default_capability_registry()
        card = replace(record(TEXT), type_line="Creature - Elf Druid", power="0", toughness="2")
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(SOURCE_COUNTER_PLACEMENT_CAPABILITY, node.capability_dependencies)
        self.assertEqual(PRICE, node.cost[SOURCE_COUNTER_PLACEMENT_FIELD])
        self.assertEqual(({"op":"untap","card":"$source.zone_object"},), node.effects)
        for altered in (
            TEXT.replace("-1/-1", "+1/+1"),
            TEXT.replace("on this creature", "on a creature you control"),
            TEXT.replace(": Untap this creature.", ": Draw a card."),
            "{1}, " + TEXT,
            TEXT + " Activate only as a sorcery.",
        ):
            with self.subTest(text=altered):
                changed = compile_oracle_card(replace(card, oracle_text=altered), capability_registry=registry,
                                              capability_profile=PROFILE)
                self.assertFalse(any(SOURCE_COUNTER_PLACEMENT_CAPABILITY in item.capability_dependencies
                                     for face in changed.faces for item in face.nodes))


class SourceCounterPlacementGameplayTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    witnesses = fixture_witnesses.ReflexivePaymentRuntimeTests
    session = witnesses.session
    add = witnesses.add
    prepare = witnesses.prepare
    choose = witnesses.choose
    checkpoint = witnesses.checkpoint
    resolve = witnesses.resolve
    replay = witnesses.replay
    assert_normal_admission = counter_witnesses.CounterCostReplacementChainTests.assert_normal_admission

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "source-counter-placement.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "counter-prohibition-cards.json",
            fixtures / "counter-replacement-cards.json",
            fixtures / "source-counter-placement-activation-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Source counter payment", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 16),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def offer(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row.get("source") == source.ref
                     and SOURCE_COUNTER_PLACEMENT_OFFER_FIELD in row.get("cost_summary", {})), None)

    def activate(self, game, offer):
        self.assertIsNotNone(offer)
        self.assertEqual(PRICE, offer["cost_summary"][SOURCE_COUNTER_PLACEMENT_OFFER_FIELD])
        self.assertNotIn("cost_cards", offer.get("choice_schema") or {})
        result = game.act("pilot:A", {"action_id": offer["id"], "pay":"auto"})
        self.assertTrue(result.ok, result.summary)

    def scene(self, seed, name="Devoted Druid", replacements=(), initial_counter=0):
        game = self.session(seed)
        source = self.add(game.engine, name)
        source.tapped = True
        if initial_counter:
            source.counters["-1/-1"] = initial_counter
        for permanent, seat in replacements:
            self.add(game.engine, permanent, seat=seat)
        self.prepare(game)
        self.checkpoint(game)
        return game, source

    def test_originals_pay_on_their_own_source_before_untap_and_replay(self):
        for index, name in enumerate(ORIGINALS):
            with self.subTest(name=name):
                game, source = self.scene(618110 + index, name)
                self.assert_normal_admission(game, source)
                before = self.offer(game, source)
                self.activate(game, before)
                item, = game.state.stack
                self.assertEqual((source.logical_object_id, []), (item.context["source_logical_object_id"], item.targets))
                paid = game.state.cards[source.object_id]
                self.assertEqual(1, paid.counters["-1/-1"])
                self.assertTrue(paid.tapped)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.cards[source.object_id].tapped)
                self.replay(game)

    def test_lethal_payment_moves_the_source_before_anyone_can_resolve_untap(self):
        game, source = self.scene(618114, initial_counter=1)
        self.activate(game, self.offer(game, source))
        item, = game.state.stack
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertNotEqual(game.state.cards[source.object_id].logical_object_id, item.context["source_logical_object_id"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game)

    def test_prohibited_payment_is_unavailable_but_replacement_to_zero_still_pays(self):
        game, source = self.scene(618115, replacements=(("Solemnity", "B"),))
        self.assertIsNone(self.offer(game, source))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id":f"activate:{source.ref}:ab2", "pay":"auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

        game, source = self.scene(618116, replacements=(("Vorinclex, Monstrous Raider", "B"),))
        self.activate(game, self.offer(game, source))
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("-1/-1", 0))
        self.assertEqual(1, len(game.state.stack))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game)

    def test_counter_reduction_applies_only_to_the_controllers_creatures(self):
        game, source = self.scene(618117, replacements=(("Vizier of Remedies", "B"),))
        self.activate(game, self.offer(game, source))
        self.assertEqual(1, game.state.cards[source.object_id].counters["-1/-1"])
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_observed_mana_cycle_replays_native_offers_with_explicit_consent(self):
        from quorune.loop_shortcut import LoopShortcut, _actions, _observed_priority_cycle, _replay_observed_priority_cycle

        game, source = self.scene(618116, replacements=(("Vizier of Remedies", "A"),))
        vizier = next(card for card in game.state.cards.values() if card.printed_name == "Vizier of Remedies")
        self.assert_normal_admission(game, vizier)
        for _ in range(2):
            self.activate(game, self.offer(game, source))
            self.assertIsNone(self.resolve(game))
            mana = next(row for row in _actions(game, "A") if row.get("source") == source.ref and row.get("mana_ability"))
            self.assertTrue(game.act("pilot:A", {"action_id": mana["id"], "pay": "auto"}).ok)

        steps = _observed_priority_cycle(game)
        self.assertEqual(("A", "A", "B", "C", "D", "A"), tuple(step.seat for step in steps))
        before = authoritative_state_hash(game.state)
        commands = len(game.commands)
        seats = frozenset(game.state.active_seats())
        self.assertFalse(_replay_observed_priority_cycle(game, steps, {}, consented=seats - {"C"},
                                                        verify=lambda _previous, _latest: self.fail("Missing a vote")))
        self.assertFalse(_replay_observed_priority_cycle(game, steps, {}, consented=seats,
                                                        verify=lambda previous, latest: False))
        self.assertEqual((before, commands), (authoritative_state_hash(game.state), len(game.commands)))

        def one_green_mana(previous, latest):
            return (
                latest.players["A"].mana_pool["G"] == previous.players["A"].mana_pool["G"] + 1
                and latest.cards[source.object_id].tapped
                and latest.cards[source.object_id].counters == previous.cards[source.object_id].counters
                and latest.stack == previous.stack
            )

        self.assertTrue(_replay_observed_priority_cycle(game, steps, {}, consented=seats, verify=one_green_mana))
        self.assertEqual(3, game.state.players["A"].mana_pool["G"])

        owner = LoopShortcut()
        before = authoritative_state_hash(game.state)
        offer = owner.view(game, "pilot:A")
        self.assertIsNotNone(offer)
        self.assertEqual(("mana", {"G": 1}, None), (offer["kind"], offer["mana_gain"], offer["target"]))
        self.assertEqual(before, authoritative_state_hash(game.state))
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, "repeat_count": 3})
        owner.respond(game, "pilot:B", {**key, "pass_repeats": 3})
        owner.respond(game, "pilot:C", {**key, "pass_repeats": 1, "hold_after": True})
        owner.respond(game, "pilot:D", {**key, "pass_repeats": 3})
        start = len(game.commands)
        owner.execute(game, proposal, {})
        self.assertEqual((1, ("C",), None), (proposal.completed_repeats, proposal.held, proposal.reason))
        self.assertEqual(4, game.state.players["A"].mana_pool["G"])
        self.assertEqual(2, len(game.commands) - start)
        self.assertEqual(2, game.commands[start]["shortcut_priority"]["v"])
        self.assertEqual(["A", "B", "C", "D"], game.commands[start]["shortcut_priority"]["pass_order"])
        self.replay(game)

    def test_compact_observed_mana_preserves_the_named_untap_hold(self):
        from quorune.loop_shortcut import LoopShortcut, _actions

        game, source = self.scene(618116, replacements=(("Vizier of Remedies", "A"),))
        for _ in range(2):
            self.activate(game, self.offer(game, source))
            self.assertIsNone(self.resolve(game))
            mana, = (row for row in _actions(game, "A") if row.get("source") == source.ref and row.get("mana_ability"))
            self.assertTrue(game.act("pilot:A", {"action_id": mana["id"], "pay": "auto"}).ok)

        shortcut = LoopShortcut()
        offer = shortcut.view(game, "pilot:A")
        window, = (step["window"] for step in offer["steps"] if step.get("window"))
        key = {"id": offer["id"]}
        proposal = shortcut.respond(game, "pilot:A", {**key, "repeat_count": 12})
        self.assertIsNotNone(proposal)
        shortcut.respond(game, "pilot:B", {**key, "pass_repeats": 10, "hold_step": window})
        for seat in "CD":
            shortcut.respond(game, f"pilot:{seat}", {**key, "pass_repeats": 12})
        shortcut.execute_approved(game, proposal, {})

        self.assertEqual((10, ("B",), window), (proposal.completed_repeats, proposal.held, proposal.reached_step))
        compact, = [row for row in game.commands if row["action"] == "loop_shortcut"]
        self.assertEqual(26, compact["payload"]["version"])
        self.assertEqual(12, game.state.players["A"].mana_pool["G"])
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_wrong_actor_and_payment_object_cannot_change_state_and_failed_commit_rolls_back(self):
        game, source = self.scene(618117)
        offer = self.offer(game, source)
        before = authoritative_state_hash(game.state)
        response = {"action_id":offer["id"],"pay":"auto"}
        for principal, extra in (("pilot:B", {}), ("pilot:A", {"cost_cards":[source.ref]})):
            denied = game.act(principal, {**response, **extra})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))

        from quorune import counter_placement
        original_commit = counter_placement.commit_prepared_counter_placements

        def fail_after_counter(*args, **kwargs):
            result = original_commit(*args, **kwargs)
            self.assertEqual(1, result[0].placed)
            raise GameRuleError("Injected post-payment fault")

        with patch.object(counter_placement, "commit_prepared_counter_placements", side_effect=fail_after_counter):
            denied = game.act("pilot:A", response)
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.stack)
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.activate(game, offer)
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_pending_replacement_is_pinned_to_the_same_activation_and_source(self):
        from quorune.loop_shortcut import _actions, _ObservedStep, _replay_observed_priority_cycle, _stable_offer

        game, source = self.scene(618118, replacements=(
            ("Doc Samson, Super Psychiatrist", "A"), ("Vorinclex, Monstrous Raider", "B"),
        ))
        activation = self.offer(game, source)["id"]
        native_offer, = (row for row in _actions(game, "A") if row["id"] == activation)
        step = _ObservedStep("A", activation, _stable_offer(native_offer), {"pay": "auto"})
        before = authoritative_state_hash(game.state), len(game.commands), len(game.decisions), len(game.state.events)
        self.assertIsNone(_replay_observed_priority_cycle(
            game, (step,), {}, consented=frozenset(game.state.active_seats()),
            verify=lambda *_: self.fail("The repeat should stop at the new payment choice"),
            accelerate_passes=True,
        ))
        self.assertEqual(before, (
            authoritative_state_hash(game.state), len(game.commands), len(game.decisions), len(game.state.events),
        ))
        self.activate(game, self.offer(game, source))
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertFalse(game.state.stack)
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        continuation = game.state.pending_decision.continuation
        restored = ReplacementContinuation.from_dict(continuation)
        self.assertEqual("priority_action_cost", restored.resume_kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        increase, = (card.ref for card in game.state.cards.values()
                     if card.printed_name == "Doc Samson, Super Psychiatrist")
        plus_one, = (row["id"] for row in options if increase in row["id"])
        other_packet = game.packet("pilot:B", full=True)
        self.assertIsNone(other_packet["decision"])
        for field, value in (("requested_amount",2), ("source","wrong-source"), ("target_logical_object_id","wrong@0")):
            forged = deepcopy(continuation)
            forged["replacement_batch"]["events"][0]["payload"][field] = value
            with self.subTest(field=field), self.assertRaises(ReplacementEffectError):
                ReplacementContinuation.from_dict(forged)
        game = self.replay(game, load=True)
        self.choose(game, replacement=plus_one)
        self.assertEqual(1, game.state.cards[source.object_id].counters["-1/-1"])
        self.assertEqual(1, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game)

    def test_price_identity_is_required_by_the_registered_activation(self):
        game, source = self.scene(618119)
        program, = (value for value in game.engine.semantics.programs_for_oracle(source.oracle_id)
                   if SOURCE_COUNTER_PLACEMENT_CAPABILITY in value.capability_dependencies)
        body = replace(program, effects=({"op":"tap", "card":"$source.zone_object"},))
        binding = bind_semantic_program_runtime(body, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"])
        for changed in ({"mana": []}, {"text": "No price"}, {"mana": {"G": 1}}):
            with self.subTest(changed=changed):
                invalid = replace(program, cost_schema={**program.cost_schema, **changed})
                binding = bind_semantic_program_runtime(invalid, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
        deps = tuple(cap for cap in program.capability_dependencies if cap != SOURCE_COUNTER_PLACEMENT_CAPABILITY)
        undeclared = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(undeclared, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + SOURCE_COUNTER_PLACEMENT_CAPABILITY, binding["blockers"])

    def test_runtime_mutation_that_skips_placement_fails_a_real_payment_assertion(self):
        def witness(seed):
            game, source = self.scene(seed)
            self.activate(game, self.offer(game, source))
            self.assertEqual(1, game.state.cards[source.object_id].counters.get("-1/-1", 0))

        witness(618120)
        with patch("quorune.rules.activation.counter_costs.pay_source_counter_placement", return_value=None):
            with self.assertRaisesRegex(AssertionError, "1 != 0"):
                witness(618121)

class PageCounterActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Pages", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99)
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _start(self, ability, *, removal=False, pages=3):
        game = self.session(121200 + pages + removal)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Mazemind Tome", ref="tome")
        self.assert_closed(game, source)
        if pages:
            source.counters["page"] = pages
        if removal:
            self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="removal")
            game.state.players["B"].mana_pool["W"] = 2
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(r for r in actions if r["id"] == "activate:tome:" + ability)
        self.assertEqual("page", action["cost_summary"]["place_source_counter"]["counter_name"])
        command = {"action_id": action["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        live = game.state.cards[source.object_id]
        self.assertTrue(live.tapped)
        self.assertEqual(pages + 1, live.counters["page"])
        self.assertEqual(2 if ability == "ab1" else 0, game.state.players["A"].mana_pool["C"])
        self.assertEqual(2 if pages == 3 else 1, len(game.state.stack))
        return game, source.object_id

    def test_page_bindings_reject_swapped_results_forged_prices_and_thresholds(self):
        from dataclasses import replace
        from quorune.activated_ability_descriptor import decode_source_counter_placement_cost
        from quorune.rules.page_counter_cost import PAGE_PRICE
        from quorune.state_trigger_model import PublicStateTriggerSpec

        game = self.session(121246)
        card = self.add(game.engine, "Mazemind Tome", ref="pages")
        programs = {p.ability_id: p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)}
        self.assertEqual({"ability:ab1", "ability:ab2", "trigger:front:n3"}, set(programs))
        scry, draw, trigger = (programs[k] for k in ("ability:ab1", "ability:ab2", "trigger:front:n3"))
        for invalid in (replace(scry, effects=draw.effects), replace(draw, effects=scry.effects),
                        replace(draw, cost_schema={**draw.cost_schema, "tap_source": False}),
                        replace(trigger, effects=[{**trigger.effects[0], "page_exile_version": True}])):
            result = bind_semantic_program_runtime(
                invalid, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for change in ({"counter_name": "charge"}, {"recipient_scope": "opponent_creature"},
                       {"schema_version": True}, {"extra": 1}):
            with self.assertRaises(ValueError):
                decode_source_counter_placement_cost({**PAGE_PRICE.to_dict(), **change})
        spec = PublicStateTriggerSpec.from_condition(trigger.event_condition)
        with self.assertRaises(ValueError):
            replace(spec, condition=replace(spec.condition, amount=3))

    def test_page_cost_scry_private_partition_after_exile(self):
        game, oid = self._start("ab1")
        before = game.state.players["A"].life
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[oid].zone)
        self.assertEqual(before + 4, game.state.players["A"].life)
        top = game.state.players["A"].zones["library"][-1]
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": {"top": [], "bottom": [game.state.cards[top].ref]}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "cards": {"top": [], "bottom": []}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(top, game.state.players["A"].zones["library"][0])
        self.replay(game)

    def test_page_cost_draw_and_threshold_leave_or_resolve(self):
        for pages, removal in ((0, False), (3, True), (3, False)):
            with self.subTest(pages=pages, removal=removal):
                game, oid = self._start("ab2", removal=removal, pages=pages)
                top = game.state.players["A"].zones["library"][-1]
                life = game.state.players["A"].life
                if removal:
                    # The ruling requires the exact original permanent to be exiled.
                    self.priority(game, "B")
                    result = game.act("pilot:B", {"action_id": "cast:removal", "targets": ["tome"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIn(top, game.state.players["A"].zones["hand"])
                self.assertEqual("graveyard" if removal else "exile" if pages else "battlefield",
                                 game.state.cards[oid].zone)
                self.assertEqual(life + (4 if pages and not removal else 0), game.state.players["A"].life)
                self.replay(game)
