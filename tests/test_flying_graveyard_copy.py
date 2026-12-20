"""Native sorcery-only graveyard copies and retained executable abilities."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import canonical_ability_fragments
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.granted_activation_model import GrantedActivatedAbilitySpec, SORCERY_ANNOUNCED_X_GRANT_VERSION
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_graveyard_copy import FLYING_GRAVEYARD_COPY_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class FlyingGraveyardCopyTests(InheritedNativeFixture, unittest.TestCase):
    card_name = "Likeness Looter"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "flying-graveyard-copy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/flying-graveyard-copy-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Sorcery-speed flying creature copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.card_name, ref="original-looter")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return game, source

    def start(self, game, *cards, mana, opponent_mana=None):
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana=mana)
        if opponent_mana:
            game.state.players["B"].mana_pool.update(opponent_mana)
        self.checkpoint(game)

    def receive(self, game, seat, command):
        accepted = game.act("pilot:" + seat, command)
        self.assertTrue(accepted.ok, accepted.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        denied = game.act("pilot:" + seat, command)
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def offers(self, game, source, *, announced):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                and bool(row.get("choice_schema", {}).get("x")) is announced]

    def activate_copy(self, game, source, target, amount):
        offer, = self.offers(game, source, announced=True)
        self.receive(game, "A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto", "x": amount})
        item = game.state.stack[-1]
        self.assertEqual((amount, amount), (item.x_value, item.context["target_schema_override"]["mana_value"]))
        self.assertEqual(source.object_id, item.source_object_id)
        return item

    def activate_other(self, game, source):
        offer, = self.offers(game, source, announced=False)
        self.receive(game, "A", {"action_id": offer["id"], "pay": "auto"})
        return offer

    def test_printed_loot_and_native_exact_x_copies_keep_flying_and_the_sorcery_activation(self):
        game, source = self.scene(70790001)
        vision = self.add(game.engine, "Elvish Visionary", zone="graveyard", ref="own-visionary")
        zero = self.add(game.engine, "Endless One", zone="graveyard", ref="own-printed-x")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-two")
        land = self.add(game.engine, "Plains", zone="graveyard", ref="own-noncreature-zero")
        discarded = self.add(game.engine, "Shock", zone="hand", ref="A-private-discard")
        hidden = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="C-private-zero")
        source.counters["+1/+1"] = 1
        self.start(game, vision, zero, mana={"C": 3})
        self.assertIn("flying", game.engine._combat_keywords(source))
        hand = len(game.state.players["A"].zones["hand"])
        self.activate_other(game, source)
        choice = self.resolve(game)
        self.assertEqual(("choice.apnap", ["A"]), (choice.kind, choice.actors))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(discarded.ref, json.dumps(packet))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:C", full=True)))
        command = {"action_id": "choose", "cards": [discarded.ref]}
        self.reject(game, "C", command)
        game = self.replay(game, load=True)
        self.receive(game, "A", command)
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[discarded.object_id].zone)

        offer, = self.offers(game, source, announced=True)
        self.assertEqual({vision.ref: {"minimum": 2, "maximum": 2},
                          zero.ref: {"minimum": 0, "maximum": 0}},
                         offer["target_schema"]["x_bounds_by_ref"])
        self.assertNotIn(hidden.ref, json.dumps(offer))
        for actor, card, value in (("A", vision, 1), ("A", vision, 3), ("A", zero, False),
                                   ("A", foreign, 2), ("A", land, 0), ("A", hidden, 2), ("B", vision, 2)):
            self.reject(game, actor, {"action_id": offer["id"], "targets": [card.ref], "pay": "auto", "x": value})
        self.activate_copy(game, source, vision, 2)
        self.assertEqual([], self.offers(game, source, announced=True))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        public = game.engine._effective_card_data(current)
        self.assertEqual(("Elvish Visionary", source.logical_object_id, True, 1),
                         (public["name"], current.logical_object_id, current.tapped, current.counters["+1/+1"]))
        self.assertIn("flying", game.engine._combat_keywords(current), "the copied form must have Flying")
        copy_values = game.engine._copyable_characteristics(current)
        self.assertIn("Flying", copy_values["keywords"])
        retained, = (ability for ability in canonical_ability_fragments(copy_values["ability_fragments"])
                     if isinstance(ability, GrantedActivatedAbilitySpec))
        self.assertEqual((SORCERY_ANNOUNCED_X_GRANT_VERSION, True, 1),
                         (retained.schema_version, retained.sorcery_speed, retained.announced_x_symbols))
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]), "copying must not fire the model's enters trigger")
        self.assertEqual([], self.offers(game, current, announced=False))
        copied_offer, = self.offers(game, current, announced=True)
        self.assertTrue(copied_offer["id"].endswith(":announced-graveyard-copy"))
        self.activate_copy(game, current, zero, 0)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        public = game.engine._effective_card_data(current)
        self.assertEqual(("Endless One", 0, 1), (public["name"], public["mana_value"], game.engine._numeric_stat(current.object_id, "power")))
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertIn("flying", game.engine._combat_keywords(current))
        self.assertEqual(("graveyard", "graveyard"),
                         tuple(game.state.cards[card.object_id].zone for card in (vision, zero)))
        self.replay(game, load=True)

    def test_recopy_resets_a_native_once_per_turn_activation_without_removing_its_old_effect(self):
        game, source = self.scene(70790002)
        other = self.add(game.engine, "Rootwalla", zone="graveyard", ref="same-printed-rootwalla")
        free = self.add(game.engine, "Endless One", zone="graveyard", ref="always-payable-x-zero")
        self.start(game, other, free, mana={"C": 8, "G": 2})
        self.activate_copy(game, source, other, 3)
        self.assertIsNone(self.resolve(game))
        self.activate_other(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual([], self.offers(game, source, announced=False))
        self.activate_copy(game, source, other, 3)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.activate_other(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(source.logical_object_id, game.state.cards[source.object_id].logical_object_id)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        ready, = self.offers(game, source, announced=True)
        self.assertEqual([free.ref], ready["target_schema"]["legal_refs"])
        self.until(game, lambda current: current.state.active_player == "B" and current.state.phase == "precombat_main")
        self.assertEqual("Rootwalla", game.engine._effective_card_data(game.state.cards[source.object_id])["name"])
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual([], self.offers(game, source, announced=True))
        self.replay(game, load=True)

    def test_native_responses_can_remove_the_target_or_original_copy_source(self):
        for response_name in ("Cremate", "Unsummon"):
            with self.subTest(response=response_name):
                game, source = self.scene(70790010 + len(response_name))
                target = self.add(game.engine, "Elvish Visionary", zone="graveyard")
                response = self.add(game.engine, response_name, seat="B", zone="hand")
                self.start(game, target, response, mana={"C": 2},
                           opponent_mana={"B": 1} if response_name == "Cremate" else {"U": 1})
                item = self.activate_copy(game, source, target, 2)
                victim = target if response_name == "Cremate" else source
                self.cast_for(game, "B", response, [victim.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if response_name == "Cremate":
                    self.assertEqual("exile", game.state.cards[target.object_id].zone)
                    self.assertTrue(any(event.code == "target.illegal" and event.details["stack"] == item.ref
                                        for event in game.state.events))
                else:
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
                self.replay(game, load=True)

    def test_killing_the_native_mutant_that_drops_the_copiable_flying_exception(self):
        from quorune import token_copy_recipes

        apply = token_copy_recipes.apply_copy_exception

        def drop_flying(values, exception):
            return apply(values, replace(exception, add_keywords=()))

        with patch.object(token_copy_recipes, "apply_copy_exception", side_effect=drop_flying):
            with self.assertRaisesRegex(AssertionError, "the copied form must have Flying"):
                self.test_printed_loot_and_native_exact_x_copies_keep_flying_and_the_sorcery_activation()

    def test_withdrawing_copy_authority_preserves_flying_and_the_tap_loot(self):
        card = self.db.lookup(self.card_name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual([True, True, True], [node.exact for node in ir.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declaration = next(row for row in raw["capabilities"] if row["id"] == FLYING_GRAVEYARD_COPY_CAPABILITY)
        declaration.update(status="blocked", blockers=["withheld flying graveyard copy authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
        self.assertEqual([True, True, False], [node.exact for node in partial.faces[0].nodes])
        for printed, variant in (("with mana value X,", "with mana value X or less,"),
                                 ("it has flying", "it has vigilance")):
            modified = replace(card, oracle_text=card.oracle_text.replace(printed, variant))
            original = compile_oracle_card(modified, capability_registry=self.registry, capability_profile=profile)
            self.assertFalse(original.faces[0].nodes[-1].exact)
        no_timing = replace(card, oracle_text=card.oracle_text.replace(" Activate only as a sorcery.", ""))
        self.assertFalse(compile_oracle_card(no_timing, capability_registry=self.registry, capability_profile=profile).faces[0].nodes[-1].exact)
        grant = GrantedActivatedAbilitySpec(
            "retained-x-copy", "program:copy", "{X}", "Become a copy.", announced_x_symbols=1,
            sorcery_speed=True, schema_version=SORCERY_ANNOUNCED_X_GRANT_VERSION,
        )
        self.assertEqual(grant, GrantedActivatedAbilitySpec.from_dict(grant.to_dict()))
        for changes in ({"sorcery_speed": False}, {"schema_version": 7}, {"announced_x_symbols": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                GrantedActivatedAbilitySpec.from_dict({**grant.to_dict(), **changes})
