"""Optional linked exile remains owned by the original entering permanent."""

import json
import scenario_protocol_fixture as scenario
import unittest

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import native_database_setup
from quorune.attachments import attach_objects
from quorune.compiler.optional_effect_templates import _optional_source_departure_pair_is_closed
from quorune.conditional_exile_model import source_conditional_bindings
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


ORIGINAL = "Constricting Sliver"


class OptionalSourceDepartureExileGrantTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="optional-source-departure-exile-grant.sqlite3",
        sources=(
            "optional-source-departure-exile-grant-cards.json",
            "combat-prevention-source-power-ceiling-cards.json",
            "opponent-life-gain-to-loss-cards.json",
        ),
        deck_name="Optional exile owned by the Sliver",
    )

    def test_complete_original_grants_one_optional_coupled_source_departure_pair(self):
        bound, semantics = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        programs = {program.event: program for program in
                    semantics.programs_for_oracle(self.db.lookup(ORIGINAL, fuzzy=False).oracle_id)}
        grant = programs["characteristics.evaluate"]
        trigger = programs["permanent.enter.self"]
        self.assertIn("continuous.ability.fixed_query_grant", grant.capability_dependencies)
        self.assertIn("zone.exile_until_source_departure.fixed", trigger.capability_dependencies)
        self.assertEqual("opponent", trigger.target_schema["controller_relation"])
        wrapper, = trigger.effects
        self.assertEqual(("offer_optional_effect", "$controller"), (wrapper["op"], wrapper["player"]))
        exile, returning = wrapper["effects"]
        self.assertEqual(("exile", "return"), (exile["phase"], returning["phase"]))
        self.assertEqual(exile["binding_id"], returning["binding_id"])
        self.assertEqual("source_departure", exile["spec"]["timing"])
        self.assertTrue(_optional_source_departure_pair_is_closed(wrapper["effects"], trigger.target_schema, trigger.coverage))
        self.assertFalse(_optional_source_departure_pair_is_closed(
            (exile, {**returning, "binding_id": "blink:other"}), trigger.target_schema, trigger.coverage,
        ))
        self.assertFalse(_optional_source_departure_pair_is_closed(
            (exile, returning), {**trigger.target_schema, "count": 2}, trigger.coverage,
        ))
        nonland_target = {
            "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_none": ["land"], "controller_relation": "opponent",
        }
        self.assertTrue(_optional_source_departure_pair_is_closed(
            wrapper["effects"], nonland_target, trigger.coverage,
        ))
        self.assertFalse(_optional_source_departure_pair_is_closed(
            wrapper["effects"], {**nonland_target, "controller_relation": "any"}, trigger.coverage,
        ))
        self.assertFalse(_optional_source_departure_pair_is_closed(
            wrapper["effects"], {**nonland_target, "types_none": ["artifact"]}, trigger.coverage,
        ))

    def choose_target(self, game, target, *, forbidden=None):
        self.until(game, lambda current: getattr(current.state.pending_decision, "kind", None) == "semantic.target")
        decision = game.packet("pilot:A", full=True)["decision"]
        legal = decision["ctx"]["target_schema"]["legal_refs"]
        self.assertIn(target.ref, legal)
        if forbidden is not None:
            self.assertNotIn(forbidden.ref, legal)
            before = authoritative_state_hash(game.state)
            refused = game.act("pilot:A", {"action_id": "choose", "targets": [forbidden.ref]})
            self.assertFalse(refused.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(accepted.ok, accepted.summary)

    def decide_exile(self, game, *, choice, reload=False):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "choice": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        if reload:
            game = self.replay(game, load=True)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        return game

    def test_actual_grantee_controls_target_protection_and_each_sliver_owns_its_own_return(self):
        game = self.session(61030011)
        provider = self.add(game.engine, ORIGINAL, zone="hand")
        grantee = self.add(game.engine, "Sliver Construct", zone="hand")
        first = self.add(game.engine, "Centaur Courser", seat="C")
        protected = self.add(game.engine, "Black Knight", seat="B")
        self.add(game.engine, "Elvish Mystic", seat="D")
        bounces = [self.add(game.engine, "Unsummon", zone="hand", ref=f"sliver-exile-bounce-{i}") for i in range(2)]
        for card in (provider, grantee, first, protected, *bounces):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 8, "W": 1, "U": 2})
        self.cast_for(game, "A", provider, reserve={"C": 3, "U": 2})
        self.resolve_top(game)
        self.choose_target(game, first, forbidden=protected)
        game = self.decide_exile(game, choice="apply", reload=True)
        self.assertEqual("exile", game.state.cards[first.object_id].zone)

        self.cast_for(game, "A", grantee, reserve={"U": 2})
        self.resolve_top(game)
        self.choose_target(game, protected)
        game = self.decide_exile(game, choice="apply", reload=True)
        self.assertEqual("exile", game.state.cards[protected.object_id].zone)

        self.cast_for(game, "A", bounces[0], [provider.ref])
        self.resolve_top(game)
        self.assertEqual(("battlefield", "C"), (game.state.cards[first.object_id].zone,
                                                 game.state.cards[first.object_id].controller))
        self.assertEqual("exile", game.state.cards[protected.object_id].zone)
        self.cast_for(game, "A", bounces[1], [grantee.ref])
        self.resolve_top(game)
        self.assertEqual(("battlefield", "B"), (game.state.cards[protected.object_id].zone,
                                                 game.state.cards[protected.object_id].controller))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_actual_decline_and_grantee_leaving_before_resolution_each_leave_the_target_in_play(self):
        game = self.session(61030012)
        provider = self.add(game.engine, ORIGINAL, zone="hand")
        grantee = self.add(game.engine, "Sliver Construct", zone="hand")
        target = self.add(game.engine, "Centaur Courser", seat="B")
        self.add(game.engine, "Elvish Mystic", seat="C")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        for card in (provider, grantee, target, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 8, "W": 1, "U": 1})
        self.cast_for(game, "A", provider, reserve={"C": 3, "U": 1})
        self.resolve_top(game)
        self.choose_target(game, target)
        game = self.decide_exile(game, choice="decline")
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)

        self.cast_for(game, "A", grantee, reserve={"U": 1})
        self.resolve_top(game)
        self.choose_target(game, target)
        self.cast_for(game, "A", bounce, [grantee.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[grantee.object_id].zone)
        pending = self.resolve(game)
        if pending is not None:
            game = self.decide_exile(game, choice="apply", reload=True)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)


class OptionalToughnessExileTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Suspension Field"
    choose_target = OptionalSourceDepartureExileGrantTests.choose_target
    decide_exile = OptionalSourceDepartureExileGrantTests.decide_exile

    def setUp(self):
        self.use_selected_catalog()

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, zone="hand")
        self.assert_closed(game, source)
        secret = self.add(game.engine, "Forest", seat="D", zone="hand", ref="private-land")
        return game, source, secret

    def finish(self, game, secret):
        self.assertFalse(game.state.stack)
        for seat in "ABCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "D", json.dumps(secret.ref) in packet)
        self.replay(game, load=True)

    def enter(self, game, source):
        self.cast_for(game, "A", source)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)

    def test_exact_threshold_reuses_only_the_optional_linked_pair(self):
        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("baf8310f-5baf-459e-95ae-6b43a1d47e24", card.oracle_id)
        self.assertEqual(7, len(self.db.rulings(card)))
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, registry = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [p for p in registry.programs_for_oracle(card.oracle_id) if p.event == "permanent.enter.self"]
        self.assertIn("zone.exile_until_source_departure.fixed", program.capability_dependencies)
        self.assertIn("effect.choice.optional_fixed", program.capability_dependencies)
        schema = program.target_schema
        self.assertEqual(1, schema["count"])
        numeric = {"characteristic": "toughness", "comparison": "at_least", "value": 3}
        self.assertEqual(numeric, dict(schema["numeric_characteristic"]))
        wrapper, = program.effects
        self.assertEqual(("offer_optional_effect", "$controller"), (wrapper["op"], wrapper["player"]))
        exile, returning = wrapper["effects"]
        self.assertEqual(("exile", "return"), (exile["phase"], returning["phase"]))
        self.assertEqual("source_departure", exile["spec"]["timing"])
        self.assertEqual(exile["binding_id"], returning["binding_id"])
        self.assertTrue(_optional_source_departure_pair_is_closed(wrapper["effects"], schema, program.coverage))
        for change in ({"value": 2}, {"characteristic": "power"}, {"comparison": "at_most"}):
            changed = {**schema, "numeric_characteristic": {**numeric, **change}}
            self.assertFalse(_optional_source_departure_pair_is_closed(wrapper["effects"], changed, program.coverage))
        self.assertFalse(_optional_source_departure_pair_is_closed(
            (exile, {**returning, "binding_id": "blink:wrong"}), schema, program.coverage))

    def test_borrowed_creature_returns_immediately_to_owner_without_attachments_or_counters(self):
        game, field, secret = self.world(61030901)
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.counters["+1/+1"] = 1
        game.engine.change_control(target.object_id, "A")
        old = target.logical_object_id
        aura = self.add(game.engine, "Pacifism", seat="C")
        equipment = self.add(game.engine, "Bonesplitter")
        for attachment in (aura, equipment):
            attach_objects(game.state.cards, attachment, target, source_timestamp=attachment.zone_timestamp,
                           players=game.state.players)
        other = self.add(game.engine, self.name, ref="unrelated-field")
        small = self.add(game.engine, "Grizzly Bears", seat="C", ref="small-bear")
        removal = [self.add(game.engine, "Disenchant", seat="B", zone="hand", ref=f"remove-{i}") for i in range(2)]
        game.state.players["B"].mana_pool.update(C=2, W=2)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.enter(game, field)
        self.until(game, lambda s: getattr(s.state.pending_decision, "kind", None) == "semantic.target")
        for seat, targets in (("A", []), ("A", [equipment.ref]), ("B", [target.ref])):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + seat, {"action_id": "choose", "targets": targets})
        self.choose_target(game, target, forbidden=small)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        game = self.decide_exile(game, choice="apply", reload=True)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[equipment.object_id].zone)
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to)
        self.assertFalse(game.state.cards[target.object_id].counters)
        self.assertEqual(1, len(source_conditional_bindings(game.state.cards[field.object_id])))
        self.cast_for(game, "B", removal[0], [other.ref], reserve={"W": 1, "C": 1})
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.cast_for(game, "B", removal[1], [field.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[field.object_id].zone)
        returned = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))
        self.assertNotEqual(old, returned.logical_object_id)
        self.assertFalse(returned.counters)
        self.finish(game, secret)

    def test_resolution_decline_current_toughness_and_early_departures(self):
        for index, response in enumerate((None, "Humble", "Unsummon", "Disenchant")):
            with self.subTest(response=response):
                game, field, secret = self.world(61030902 + index)
                target = self.add(game.engine, "Centaur Courser", seat="B")
                if response is None:
                    target.counters["+1/+1"] = 1
                initial_zone_changes = target.zone_change_counter
                if response:
                    answer = self.add(game.engine, response, seat="C", zone="hand")
                    game.state.players["C"].mana_pool.update(C=1, W=1, U=1)
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
                self.enter(game, field)
                self.choose_target(game, target)
                if response:
                    subject = field if response == "Disenchant" else target
                    self.cast_for(game, "C", answer, [subject.ref])
                    self.resolve_top(game)
                    if response == "Humble":
                        self.assertLess(game.engine._numeric_stat(target.object_id, "toughness"), 3)
                    pending = self.resolve(game)
                    if response == "Disenchant" and pending is not None:
                        game = self.decide_exile(game, choice="apply", reload=True)
                    else:
                        self.assertIsNone(pending)
                else:
                    game = self.decide_exile(game, choice="decline", reload=True)
                self.assertEqual("graveyard" if response == "Disenchant" else "battlefield",
                                 game.state.cards[field.object_id].zone)
                self.assertEqual("hand" if response == "Unsummon" else "battlefield",
                                 game.state.cards[target.object_id].zone)
                self.assertEqual(initial_zone_changes + int(response == "Unsummon"),
                                 game.state.cards[target.object_id].zone_change_counter)
                self.assertFalse(source_conditional_bindings(game.state.cards[field.object_id]))
                self.finish(game, secret)

    def test_no_legal_target_leaves_enchantment_in_play_without_a_choice(self):
        game, field, secret = self.world(61030906)
        self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.enter(game, field)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.finish(game, secret)

    def test_departing_source_owner_returns_the_card_without_a_return_trigger(self):
        game, field, secret = self.world(61030907)
        target = self.add(game.engine, "Centaur Courser", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.enter(game, field)
        self.choose_target(game, target)
        game = self.decide_exile(game, choice="apply")
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        exiled = game.state.cards[target.object_id].zone_change_counter
        game = self.replay(game, load=True)
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players["A"].in_game)
        self.assertEqual("outside", game.state.cards[field.object_id].zone)
        returned = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))
        self.assertEqual(exiled + 1, returned.zone_change_counter)
        self.assertNotIn(json.dumps(secret.ref), json.dumps(game.packet("pilot:B", full=True)))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_simultaneous_departures_return_surviving_cards_once_and_skip_the_departing_owner(self):
        from unittest.mock import patch
        from quorune import conditional_exile_return

        game, first, _ = self.world(61030909)
        fields = [first, *(self.add(game.engine, self.name, zone="hand", ref=f"extra-field-{i}") for i in range(2))]
        targets = [self.add(game.engine, "Centaur Courser", seat=seat, ref=f"held-{seat}") for seat in "BCD"]
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "W": 3})
        for index, (field, target) in enumerate(zip(fields, targets)):
            remaining = 2 - index
            self.cast_for(game, "A", field, reserve={"C": remaining, "W": remaining} if remaining else None)
            self.resolve_top(game)
            self.choose_target(game, target)
            game = self.decide_exile(game, choice="apply")
        game = self.replay(game, load=True)
        self.assertEqual(["exile"] * 3, [game.state.cards[t.object_id].zone for t in targets])
        changes = [game.state.cards[t.object_id].zone_change_counter for t in targets]
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(RuntimeError, "rollback departures"), game.engine.transaction():
            game.engine._eliminate_players(["A", "D"], reason="state-based loss")
            raise RuntimeError("rollback departures")
        self.assertEqual(before, authoritative_state_hash(game.state))
        with patch.object(conditional_exile_return, "return_after_source_departures",
                          wraps=conditional_exile_return.return_after_source_departures) as returning:
            with game.engine.transaction():
                game.engine._eliminate_players(["D", "A"], reason="state-based loss")
            returning.assert_called_once()
        self.assertEqual({"B", "C"}, set(game.engine.active_seats))
        for target, count in zip(targets, changes):
            current = game.state.cards[target.object_id]
            self.assertEqual("outside" if current.owner == "D" else "battlefield", current.zone)
            if current.owner != "D":
                self.assertEqual((current.owner, count + 1), (current.controller, current.zone_change_counter))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)

    def test_owner_departure_does_not_return_a_retired_exile_incarnation(self):
        game, field, _ = self.world(61030910)
        target = self.add(game.engine, "Centaur Courser", seat="B")
        pull = self.add(game.engine, "Pull from Eternity", seat="C", zone="hand")
        game.state.players["C"].mana_pool.update(W=1)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.enter(game, field)
        self.choose_target(game, target)
        game = self.decide_exile(game, choice="apply")
        self.cast_for(game, "C", pull, [game.state.cards[target.object_id].ref])
        self.assertIsNone(self.resolve(game))
        graveyard = game.state.cards[target.object_id].logical_object_id
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        current = game.state.cards[target.object_id]
        self.assertEqual(("graveyard", graveyard), (current.zone, current.logical_object_id))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_phase_out_preserves_the_hold_until_the_source_owner_actually_leaves(self):
        game, field, _ = self.world(61030911)
        target = self.add(game.engine, "Centaur Courser", seat="B")
        conceal = self.add(game.engine, "Clever Concealment", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "W": 3})
        self.cast_for(game, "A", field, reserve={"C": 2, "W": 2})
        self.resolve_top(game)
        self.choose_target(game, target)
        game = self.decide_exile(game, choice="apply")
        self.cast_for(game, "A", conceal, [field.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[field.object_id].phased_out)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        game = self.replay(game, load=True)
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual("outside", game.state.cards[field.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_exiled_token_ceases_and_never_returns(self):
        game, field, secret = self.world(61030908)
        land = self.add(game.engine, "Forest", seat="B")
        beast = self.add(game.engine, "Beast Within", seat="B", zone="hand")
        removal = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        game.state.players["B"].mana_pool.update(C=2, G=1)
        game.state.players["C"].mana_pool.update(C=1, W=1)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.cast_for(game, "B", beast, [land.ref])
        self.assertIsNone(self.resolve(game))
        token, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.enter(game, field)
        self.choose_target(game, token)
        game = self.decide_exile(game, choice="apply")
        self.assertEqual("outside", game.state.cards[token.object_id].zone)
        self.cast_for(game, "C", removal, [field.ref])
        self.resolve_top(game)
        self.assertEqual("outside", game.state.cards[token.object_id].zone)
        self.finish(game, secret)
