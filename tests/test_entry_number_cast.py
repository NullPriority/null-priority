"""Native linked public entry number and committed opponent casts."""
import native_database_fixture as native_fixture
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.entry_designations import ENTRY_NUMBER_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.spell_cast_events import ENTRY_NUMBER_CAST_CAPABILITY
from scripts.update_capability_evidence import build_index, discover_tests
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


NAME = "Talion, the Kindly Lord"
FIXTURE = ROOT / "tests/fixtures/entry-number-cast-cards.json"


class EntryNumberCastTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='entry-number-cast.sqlite3',
        sources=('bound-effect-program-cards.json', 'entry-number-cast-cards.json'),
        deck_name='Linked entry number',
        land='Generic Bound Plains',
    )

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, NAME, zone="hand", ref="public-number-source")
        orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
        self.assert_closed(game, source)
        self.assert_closed(game, orrery)
        return game, source

    def start(self, game):
        self.prepare(game, mana={"C": 10, "U": 6, "B": 2, "G": 2})
        game.state.players["B"].mana_pool.update({"C": 18, "U": 7, "G": 5, "B": 1, "R": 1})
        self.checkpoint(game)

    def act(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def choose_number(self, game, source, number, *, save_pending=False):
        self.cast_for(game, "A", source)
        return self.finish_number_choice(game, source, number, "A", save_pending=save_pending)

    def finish_number_choice(self, game, source, number, seat, *, save_pending=False):
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", [seat]), (pending.kind, pending.actors))
        options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
        choices = {row["label"].rsplit(" ", 1)[-1]: row["id"] for row in options}
        self.assertEqual(set(map(str, range(1, 11))), set(choices))
        card = game.state.cards[source.object_id]
        self.assertEqual("stack", card.zone)
        self.assertNotIn("chosen_number", card.annotations)
        command = {"action_id": "choose", "replacement": choices[str(number)]}
        self.reject(game, "D", command)
        self.reject(game, seat, {**command, "replacement": "invalid-entry-number-0"})
        for principal in ("pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(f'"chosen_number": {number}', json.dumps(packet))
        if save_pending:
            game = self.replay(game, load=True)
        self.act(game, seat, command)
        self.assertIsNone(self.resolve(game))
        card = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", str(number)), (card.zone, card.annotations["chosen_number"]))
        self.assertIn("flying", game.engine._combat_keywords(card))
        self.assertIn(f'"chosen_number": {number}', json.dumps(game.packet("pilot:D", full=True)))
        return game

    def trigger(self, game, source):
        item, = [item for item in game.state.stack
                 if item.kind == "triggered_ability" and item.source_object_id == source.object_id]
        self.assertEqual("B", item.context["player"])
        self.assertEqual("A", item.controller)
        self.assertFalse(item.targets)
        return item

    def assert_no_trigger(self, game, source):
        self.assertFalse(any(item.kind == "triggered_ability" and item.source_object_id == source.object_id
                             for item in game.state.stack))

    def cast_variation(self, game, card, *, face=None, targets=(), x=None):
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["legal_actions"]
        offer, = [row for row in actions if row.get("card") == card.ref
                  and (face is None or row.get("face") == face)]
        command = {"action_id": offer["id"], "pay": "auto", "targets": list(targets)}
        if face is not None:
            command["face"] = face
        if x is not None:
            command["x"] = x
        self.act(game, "B", command)

    def test_linked_life_choices_include_zero_and_do_not_reuse_number_designation(self):
        from types import SimpleNamespace
        from quorune.rules.entry_pay_life_counters import linked_entry_handler
        from quorune.semantic_runtime.entry_designations import LinkedLifeEntryHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        game = self.session(701710581)
        subject = SimpleNamespace(destination="battlefield", destination_controller="B",
                                  origin="stack", object_ref="entrant")
        handler = LinkedLifeEntryHandler()
        descriptor = linked_entry_handler()
        options = handler.subject_replacement_effects(
            descriptor, subject=subject, component_id="test:entry", host=game.engine, simultaneous_departures=(),
        )
        self.assertEqual(list(range(game.state.players["B"].life + 1)),
                         [effect.operations[0].value for effect in options])
        for effect in options:
            operation, = effect.operations
            self.assertEqual("entry_linked_life", operation.field)
            self.assertEqual({"eq": "B"}, dict(effect.conditions["destination_controller"]))
            self.assertEqual({"eq": None}, dict(effect.conditions["entry_linked_life"]))
        with self.assertRaises(SemanticNodeError):
            handler.validate({**descriptor, "schema_version": True})
        with self.assertRaises(SemanticNodeError):
            handler.validate({**descriptor, "amount": 40})

    def test_linked_life_token_shape_rejects_forged_payment_and_creator(self):
        from quorune.rules.entry_pay_life_counters import LINKED_DEPENDENCIES, linked_token_effect
        from quorune.rules.token_creation_capability_shapes import token_definition_payload_dependencies

        effect = linked_token_effect()
        self.assertEqual(LINKED_DEPENDENCIES, token_definition_payload_dependencies(effect))
        for delta in ({"quantity": True}, {"quantity": 2}, {"linked_entry_life": True},
                      {"controller": "B"}, {"amount": 8}, {"characteristics": {"power": "9"}}):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                token_definition_payload_dependencies({**effect, **delta})

    def test_three_matches_trigger_once_and_survive_source_and_spell_departure(self):
        game, source = self.world(2080301)
        own = self.add(game.engine, "Grizzly Bears", zone="hand", ref="own-equal-bear")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="opponent-equal-bear")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", zone="hand")
        secret = self.add(game.engine, "Island", seat="D", zone="hand", ref="talion-hidden-other-hand")
        for card in (own, opponent, bounce, counter):
            self.assert_closed(game, card)
        self.start(game)
        game = self.choose_number(game, source, 2, save_pending=True)
        original_object = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "A", own)
        self.assert_no_trigger(game, source)
        self.assertIsNone(self.resolve(game))

        self.cast_for(game, "B", opponent)
        cast = game.state.stack[0]
        trigger = self.trigger(game, source)
        self.assertEqual(2, trigger.context["mana_value"])
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertNotIn("chosen_number", game.state.cards[source.object_id].annotations)
        self.cast_for(game, "A", counter, [cast.ref])
        self.resolve_top(game)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        a_hand = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 38, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual(a_hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[opponent.object_id].zone)
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.choose_number(game, source, 10)
        self.assertNotEqual(original_object, game.state.cards[source.object_id].logical_object_id)
        self.replay(game, load=True)

    def test_vehicle_printed_stats_and_selected_adventure_face_and_uncast_copy(self):
        game, source = self.world(2080302)
        artifact = self.add(game.engine, "Sol Ring", seat="C")
        adventure = self.add(game.engine, "Stormkeld Vanguard // Bear Down", seat="B", zone="hand")
        vehicle = self.add(game.engine, "Consulate Dreadnought", seat="B", zone="hand")
        duplicate = self.add(game.engine, "Double Major", seat="B", zone="hand")
        spacecraft = self.add(game.engine, "Hearthhull, the Worldseed", seat="B", zone="hand")
        for card in (adventure, vehicle, duplicate, spacecraft):
            self.assert_closed(game, card)
        self.start(game)
        game = self.choose_number(game, source, 7)
        self.cast_for(game, "B", spacecraft)
        self.assert_no_trigger(game, source)
        self.assertIsNone(self.resolve(game))
        self.cast_variation(game, adventure, face="Bear Down", targets=[artifact.ref])
        self.assert_no_trigger(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[adventure.object_id].zone)

        self.cast_for(game, "B", vehicle)
        trigger = self.trigger(game, source)
        self.assertEqual(1, trigger.context["mana_value"])
        self.assertNotIn("creature", trigger.context["types"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 38, 40, 40], [game.state.players[seat].life for seat in "ABCD"])

        self.cast_variation(game, adventure, face="Stormkeld Vanguard")
        original = game.state.stack[0]
        self.assertEqual(6, self.trigger(game, source).context["mana_value"])
        self.resolve_top(game)
        self.cast_for(game, "B", duplicate, [original.ref])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assert_no_trigger(game, source)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 36, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_announced_x_compares_mana_value_independently_of_actual_payment(self):
        game, source = self.world(2080303)
        sphere = self.add(game.engine, "Sphere of Resistance")
        paid_four = self.add(game.engine, "Divination", seat="B", zone="hand")
        value_four = self.add(game.engine, "Mind Spring", seat="B", zone="hand")
        for card in (sphere, paid_four, value_four):
            self.assert_closed(game, card)
        self.start(game)
        game = self.choose_number(game, source, 4)
        self.cast_for(game, "B", paid_four)
        self.assertEqual(4, game.state.stack[-1].context["mana_spent_total"])
        self.assert_no_trigger(game, source)
        self.assertIsNone(self.resolve(game))
        self.cast_variation(game, value_four, x=2)
        cast = game.state.stack[0]
        self.assertEqual((2, 5), (cast.x_value, cast.context["mana_spent_total"]))
        self.assertEqual(4, self.trigger(game, source).context["mana_value"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 38, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_clone_chooses_its_own_number_and_uses_creature_cda_on_stack(self):
        game, source = self.world(2080305)
        clone = self.add(game.engine, "Clone", seat="B", zone="hand")
        scion = self.add(game.engine, "Scion of the Wild", zone="hand")
        for card in (clone, scion):
            self.assert_closed(game, card)
        self.start(game)
        game = self.choose_number(game, source, 2)
        self.cast_for(game, "B", clone)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        choices = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        option, = (entry for entry in choices if source.ref in entry["id"]
                   and not entry["id"].startswith("decline:"))
        self.act(game, "B", {"action_id": "choose", "replacement": option["id"]})
        game = self.finish_number_choice(game, clone, 1, "B", save_pending=True)
        self.assertEqual("2", game.state.cards[source.object_id].annotations["chosen_number"])

        self.cast_for(game, "A", scion)
        spell, triggered = game.state.stack
        self.assertEqual((scion.object_id, clone.object_id), (spell.card_object_id, triggered.source_object_id))
        self.assertEqual(("A", "B", 3), (triggered.context["player"], triggered.controller, triggered.context["mana_value"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([38, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_public_choice_and_consumer_require_one_exact_source_and_authority(self):
        card = self.db.lookup(NAME)
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, True, True], [node.exact for node in original.faces[0].nodes])
        no_entry = replace(card, oracle_text="\n".join(card.oracle_text.splitlines()[::2]))
        residual = compile_oracle_card(no_entry, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, False], [node.exact for node in residual.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] in {ENTRY_NUMBER_CAPABILITY, ENTRY_NUMBER_CAST_CAPABILITY}:
                row.update(status="blocked", blockers=["withheld linked number authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual([True, False, False], [node.exact for node in partial.faces[0].nodes])

    def test_losing_the_committed_number_fails_native_entry_witness(self):
        from quorune import entry_results
        game, source = self.world(2080304)
        self.start(game)
        commit = entry_results.commit_entry_designations

        def dropped(host, card, **choices):
            return commit(host, card, **{**choices, "number": None})

        with patch.object(entry_results, "commit_entry_designations", side_effect=dropped):
            with self.assertRaisesRegex(KeyError, "chosen_number"):
                self.choose_number(game, source, 1)

    def test_ignoring_off_battlefield_vehicle_power_fails_native_witness(self):
        from quorune import object_query
        original = object_query.exact_numeric_characteristic

        def suppressed(card, effective, stat):
            if card.zone == "stack" and "Vehicle" in effective.get("type_line", ""):
                return None
            return original(card, effective, stat)

        with patch.object(object_query, "exact_numeric_characteristic", side_effect=suppressed):
            with self.assertRaises(ValueError):
                self.test_vehicle_printed_stats_and_selected_adventure_face_and_uncast_copy()
