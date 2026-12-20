from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Exact controller-scoped creature token definition replacement."""

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.token_templates import static_creature_token_definition_replacement_handler
from quorune.creature_token_definition_replacement import (
    CREATION_TYPE_LINE, CREATURE_TOKEN_DEFINITION_CAPABILITY,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement_effects import ReplacementEffect
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.token_replacements import (
    CreatureTokenDefinitionReplacementHandler, TokenCreationReplacementContext,
    resolve_token_creation_replacements,
)
from scripts.build_test_database import build_fixture_database


ORIGINAL = "Divine Visitation"


class CreatureTokenDefinitionReplacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def use_database(cls, path):
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Creature token definition", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "creature-token-definition.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "per-opponent-attacking-token-cards.json",
            fixtures / "additional-token-definition-cards.json",
            fixtures / "equipped-copy-recipe-cards.json",
            fixtures / "fixed-distributed-token-cards.json",
            fixtures / "controlled-aura-receiver-base-characteristics-cards.json",
            fixtures / "bound-effect-program-cards.json",
        ], path)
        cls.use_database(path)

    def tokens(self, game, seat="A"):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.controller == seat]

    def describe(self, game, seat="A"):
        return Counter(card.printed_name for card in self.tokens(game, seat))

    def scene_with_replacement(self, seed, *names):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL)
        cards = [self.add(game.engine, name, zone="hand") for name in names]
        self.assert_closed(game, source)
        for card in cards:
            self.assert_closed(game, card)
        return game, source, cards

    def submit(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_mixed_creation_replaces_only_current_creatures_and_rebuilds_event_types(self):
        compiled = static_creature_token_definition_replacement_handler(self.db.lookup(ORIGINAL).oracle_text)
        handler = CreatureTokenDefinitionReplacementHandler()
        effect = handler.replacement_effect(compiled[1], TokenCreationReplacementContext(
            source_ref="source", source_controller="A", event_controller="A",
            created_types=("artifact", "creature"), created_subtypes=("construct", "treasure"),
        ))
        self.assertEqual(effect, ReplacementEffect.from_dict(effect.to_dict()))
        copied = {
            "name": "Original", "quantity": 2, "tapped": True, "attacking": "B",
            "attacking_group": "branch", "copy_of": "sample", "copy_snapshot": {"cards": "captured"},
            "temporary_keywords": ["Haste"], CREATION_TYPE_LINE: "Artifact Creature — Construct",
            "effect_entry_counters": [{"counter": "+1/+1", "amount": 1}],
        }
        treasure = {"name": "Treasure Token", "quantity": 1, "characteristics": {
            "type_line": "Token Artifact — Treasure",
        }}
        for controller in "AB":
            result = resolve_token_creation_replacements(
                event_id=f"event-{controller}", controller=controller, tokens=(copied, treasure),
                created_types=("artifact", "creature"), created_subtypes=("construct", "treasure"),
                effects=(effect,), apnap_order=tuple("ABCD"),
            )
            rewritten, unchanged = result.tokens
            self.assertEqual("Treasure Token", unchanged["name"])
            self.assertEqual(1, unchanged["quantity"])
            self.assertEqual((2, True, "B", "branch"), (rewritten["quantity"], rewritten["tapped"],
                                                        rewritten["attacking"], rewritten["attacking_group"]))
            self.assertEqual(("Haste",), tuple(rewritten["temporary_keywords"]))
            self.assertEqual(1, rewritten["effect_entry_counters"][0]["amount"])
            self.assertEqual(controller == "A", "copy_of" not in rewritten)
            self.assertEqual(("angel", "treasure") if controller == "A" else ("construct", "treasure"),
                             tuple(result.event.payload["created_subtypes"]))
            self.assertEqual(("artifact", "creature"), tuple(result.event.payload["created_types"]))
        for changes in ({"schema_version": True}, {"condition": {"event_controller": "opponent"}},
                        {"definition": {"name": "Treasure", "type_line": "Token Artifact — Treasure"}}):
            with self.assertRaises(SemanticNodeError):
                handler.validate({**compiled[1], **changes})

    def test_real_creating_effect_and_later_clue_keep_only_their_independent_instructions(self):
        game, _, cards = self.scene_with_replacement(61416001, "Hard Evidence", "Raise the Alarm")
        self.prepare(game, mana={"C": 1, "U": 1, "W": 1})
        self.checkpoint(game)
        for card in cards:
            self.cast(game, "A", card)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(Counter({"Angel Token": 3, "Clue Token": 1}), self.describe(game))
        for card in self.tokens(game):
            if card.printed_name == "Angel Token":
                values = game.engine._copyable_characteristics(card)
                self.assertEqual((4, 4), (int(values["power"]), int(values["toughness"])))
                self.assertEqual({"Flying", "Vigilance"}, set(values["keywords"]))
                self.assertEqual(["W"], list(values["colors"]))
            else:
                self.assertTrue(any(ability.sacrifice_source for ability in game.engine._activated_abilities(card)))
        self.replay(game, load=True)

    def test_native_mixed_replacement_keeps_food_when_creatures_become_angels(self):
        game, _, cards = self.scene_with_replacement(61416006, "Raise the Alarm")
        source = self.add(game.engine, "Peregrin Took")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", cards[0])
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        food = next(row for row in options if source.ref in row["id"])
        self.submit(game, "A", {"action_id": "choose", "replacement": food["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(Counter({"Angel Token": 2, "Food Token": 1}), self.describe(game))
        self.assertEqual(1, len({card.zone_timestamp for card in self.tokens(game)}))
        self.replay(game, load=True)

    def test_native_distributed_creation_changes_only_one_creators_members(self):
        game = self.session(61416007)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL, seat="B")
        spell = self.add(game.engine, "Slaughter Specialist", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1, "B": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.tokens(game))
        self.assertEqual(Counter({"Angel Token": 1}), self.describe(game, "B"))
        for seat in "CD":
            self.assertEqual(Counter({"Human Token": 1}), self.describe(game, seat))
        timestamps = {card.zone_timestamp for seat in "BCD" for card in self.tokens(game, seat)}
        self.assertEqual(1, len(timestamps))
        self.replay(game, load=True)

    def test_actual_copy_has_replacement_copiable_values_instead_of_inherited_abilities(self):
        game, _, cards = self.scene_with_replacement(61416002, "Cackling Counterpart")
        enforcer = self.add(game.engine, "Orzhov Enforcer")
        self.assert_closed(game, enforcer)
        self.prepare(game, mana={"C": 1, "U": 2})
        self.checkpoint(game)
        self.cast(game, "A", cards[0], [enforcer.ref])
        self.assertIsNone(self.resolve(game))
        angel, = self.tokens(game)
        self.assertEqual("Angel Token", angel.printed_name)
        self.assertEqual({"Flying", "Vigilance"}, set(game.engine._copyable_characteristics(angel)["keywords"]))
        self.assertEqual("Token Creature — Angel", game.engine._copyable_characteristics(angel)["type_line"])
        self.assertNotEqual(enforcer.oracle_id, angel.oracle_id)
        self.replay(game, load=True)

    def test_native_replacement_order_is_private_and_sees_the_current_members(self):
        for first in ("definition", "additional"):
            with self.subTest(first=first):
                game, _, cards = self.scene_with_replacement(61416003 + (first == "additional"), "Raise the Alarm")
                queen = self.add(game.engine, "Queen Allenal of Ruadach")
                self.assert_closed(game, queen)
                self.prepare(game, mana={"C": 1, "W": 1})
                self.checkpoint(game)
                self.cast(game, "A", cards[0])
                decision = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                for viewer in "BCD":
                    self.assertIsNone(game.packet("pilot:" + viewer, full=True)["decision"])
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                order = next(row for row in options if first in row["id"])
                command = {"action_id": "choose", "replacement": order["id"]}
                self.submit(game, "C", command, valid=False)
                self.submit(game, "A", {"action_id": "choose", "replacement": "invalid-choice"}, valid=False)
                game = self.replay(game, load=True)
                self.assertFalse(self.tokens(game))
                self.submit(game, "A", command)
                self.assertIsNone(self.resolve(game))
                expected = Counter({"Angel Token": 2, "Soldier Token": 1} if first == "definition" else {"Angel Token": 3})
                self.assertEqual(expected, self.describe(game))
                self.assertEqual(1, len({card.zone_timestamp for card in self.tokens(game)}))
                self.replay(game, load=True)

    def test_stealing_the_replacement_changes_which_creators_receive_angels(self):
        game, source, cards = self.scene_with_replacement(61416005, "Raise the Alarm")
        theft = self.add(game.engine, "Steal Enchantment", seat="B", zone="hand")
        other_alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand", ref="definition-opponent-raise")
        self.assert_closed(game, theft)
        self.prepare(game, actor="B", active="B", mana={"U": 2, "C": 1, "W": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "B", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.cast(game, "A", cards[0])
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", other_alarm)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(Counter({"Soldier Token": 2}), self.describe(game, "A"))
        self.assertEqual(Counter({"Angel Token": 2}), self.describe(game, "B"))
        self.replay(game, load=True)

    def test_verified_capability_withdrawal_and_adjacent_open_grammar_fail_closed(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        record = self.db.lookup(ORIGINAL)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == CREATURE_TOKEN_DEFINITION_CAPABILITY).update(
            status="blocked", blockers=["Controller token definition owner withdrawn"],
        )
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw,
                            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=registry,
                                                       capability_profile="commander_review").status)
        for text in (record.oracle_text.replace("under your control", "under an opponent's control"),
                     record.oracle_text.replace("that many", "twice that many")):
            self.assertNotEqual("exact", compile_oracle_card(replace(record, oracle_text=text),
                                                            capability_registry=self.registry,
                                                            capability_profile="commander_review").status)

    def test_omitting_the_live_definition_operation_fails_the_native_witness(self):
        with patch("quorune.replacement.application._apply_creature_token_definition"):
            with self.assertRaisesRegex(AssertionError, "Angel Token"):
                self.test_real_creating_effect_and_later_clue_keep_only_their_independent_instructions()




class OjerTaqNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "ojer-taq.sqlite3"
        inputs = ROOT / "tests/fixtures"
        build_fixture_database([
            inputs / "bound-effect-program-cards.json",
            inputs / "death-keyword-absence-cards.json",
            inputs / "additional-token-definition-cards.json",
            inputs / "ojer-taq-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Creature tripling and transforming entry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def actual_source(self, game, seat="A"):
        card = self.add(game.engine, "Ojer Taq, Deepest Foundation // Temple of Civilization", seat=seat)
        card.active_face = "Ojer Taq, Deepest Foundation"
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, card)
        return card

    def test_ojer_copies_only_creature_creation_members_and_native_tokens_replay(self):
        from types import SimpleNamespace
        from quorune.replacement.application import _apply_token_multiplier
        from quorune.replacement.operations import MultiplyTokenCreation
        from quorune.creature_token_definition_replacement import CREATURE_TOKEN_TRIPLING_HANDLER

        mixed = {"tokens": [
            {"name": "Soldier", "characteristics": {"type_line": "Token Creature — Soldier"}, "quantity": 1},
            {"name": "Food", "characteristics": {"type_line": "Token Artifact — Food"}, "quantity": 1},
        ]}
        operation = MultiplyTokenCreation(3, CREATURE_TOKEN_TRIPLING_HANDLER, "source", creature_only=True)
        _apply_token_multiplier(SimpleNamespace(kind="token.create"), mixed, operation)
        self.assertEqual(["Soldier", "Food", "Soldier", "Soldier"], [row["name"] for row in mixed["tokens"]])
        from unittest.mock import patch
        with patch("quorune.creature_token_definition_replacement.creation_member_is_creature", return_value=True):
            changed = {"tokens": mixed["tokens"][:2]}
            _apply_token_multiplier(SimpleNamespace(kind="token.create"), changed, operation)
        self.assertNotEqual(["Soldier", "Food", "Soldier", "Soldier"], [row["name"] for row in changed["tokens"]])
        with self.assertRaises(ValueError):
            MultiplyTokenCreation(3, CREATURE_TOKEN_TRIPLING_HANDLER, "source", creature_only=1)

        game = self.session(61416060)
        self.actual_source(game)
        own = self.add(game.engine, "Raise the Alarm", zone="hand")
        foreign = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand", ref="opponent-token-spell")
        self.prepare(game, mana={"C": 1, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", own)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.cast(game, "B", foreign)
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(6, sum(card.controller == "A" for card in tokens))
        self.assertEqual(2, sum(card.controller == "B" for card in tokens))
        self.replay(game, load=True)

    def test_ojer_tapped_transformed_return_uses_exact_physical_owner_and_replays(self):
        game = self.session(712140601)
        source = self.actual_source(game, seat="B")
        game.engine.change_control(source.object_id, "A", reason="A controlled the source at its death")
        creature = self.add(game.engine, "Grizzly Bears")
        removal = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, removal)
        self.prepare(game, mana={"C": 1, "B": 2})
        self.checkpoint(game)
        self.cast(game, "A", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        original, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual("A", original.controller)
        from unittest.mock import patch
        mutant = self.replay(game, load=True)
        with patch("quorune.linked_exile_return.transformed_return_face", return_value=None):
            self.resolve_top(mutant)
        self.assertEqual("graveyard", mutant.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "B", "Temple of Civilization", True),
                         (returned.zone, returned.controller, returned.active_face, returned.tapped))
        self.assertIn("land", game.engine._type_parts(game.engine._effective_card_data(returned)["type_line"])[0])
        self.replay(game, load=True)

    def set_ojer_front(self, card):
        card.active_face = self.db.by_oracle_id(card.oracle_id).faces[0]["name"]

    def test_ojer_transformed_entry_replacement_uses_owner_and_replays_both_orders(self):
        import json

        for offset, first_is_maze in enumerate((True, False)):
            with self.subTest(first_is_maze=first_is_maze):
                game = self.session(712140620 + offset)
                source = self.actual_source(game, seat="B")
                self.set_ojer_front(source)
                game.engine.change_control(source.object_id, "A", reason="Replacement owner witness")
                maze = self.add(game.engine, "Root Maze", seat="C")
                spelunking = self.add(game.engine, "Spelunking", seat="B")
                kill = self.add(game.engine, "Murder", zone="hand", ref="ojer-first-death")
                for card in (maze, spelunking, kill):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 2, "B": 2})
                self.checkpoint(game)
                self.cast(game, "A", kill, [source.ref])
                self.resolve_top(game)
                grave = game.state.cards[source.object_id]
                self.assertEqual("graveyard", grave.zone)
                incarnation = grave.logical_object_id
                zone_changes = grave.zone_change_counter
                decision = self.resolve(game)
                self.assertIsNotNone(decision)
                self.assertEqual("replacement.order", decision.kind)
                self.assertEqual(["pilot:B"], list(game.pending_principals()))
                self.assertEqual(("graveyard", incarnation),
                                 (game.state.cards[source.object_id].zone,
                                  game.state.cards[source.object_id].logical_object_id))
                self.assertIn('"transformed_entry": true', json.dumps(decision.continuation))
                game = self.replay(game, load=True)
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertEqual({maze.ref, spelunking.ref}, {row["source"] for row in options})
                selected = maze if first_is_maze else spelunking
                choice = next(row["id"] for row in options if row["source"] == selected.ref)
                command = {"action_id": "choose", "replacement": choice}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                entered = game.state.cards[source.object_id]
                self.assertEqual(("battlefield", "B", "Temple of Civilization", not first_is_maze),
                                 (entered.zone, entered.controller, entered.active_face, entered.tapped))
                self.assertEqual(zone_changes + 1, entered.zone_change_counter)
                self.replay(game, load=True)

    def test_ojer_original_death_cannot_return_a_later_graveyard_incarnation(self):
        game = self.session(712140631)
        source = self.actual_source(game, seat="B")
        self.set_ojer_front(source)
        game.engine.change_control(source.object_id, "A", reason="Original death controller")
        kill = self.add(game.engine, "Murder", zone="hand", ref="ojer-first-death")
        murder = self.add(game.engine, "Murder", zone="hand")
        orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
        return_spell = self.add(game.engine, "Reanimate", seat="B", zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        for card in (kill, murder, orrery, return_spell, counter):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 4})
        game.state.players["B"].mana_pool.update({"B": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", kill, [source.ref])
        self.resolve_top(game)
        old, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        departed = game.state.cards[source.object_id]
        old_incarnation = departed.logical_object_id
        self.assertEqual(("graveyard", departed.zone_change_counter),
                         (departed.zone, old.context["card_zone_change_counter"]))
        self.cast(game, "B", return_spell, [source.ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "Ojer Taq, Deepest Foundation"),
                         (returned.zone, returned.active_face))
        self.cast(game, "A", murder, [returned.ref])
        self.resolve_top(game)
        new, = (item for item in game.state.stack if item.source_object_id == source.object_id and item.ref != old.ref)
        self.cast(game, "B", counter, [new.ref])
        self.resolve_top(game)
        later = game.state.cards[source.object_id]
        self.assertEqual("graveyard", later.zone)
        self.assertNotEqual(old_incarnation, later.logical_object_id)
        self.assertEqual([old.ref], [item.ref for item in game.state.stack])
        incarnation = later.logical_object_id
        game = self.replay(game, load=True)
        self.resolve_top(game)
        remaining = game.state.cards[source.object_id]
        self.assertEqual(("graveyard", incarnation, None),
                         (remaining.zone, remaining.logical_object_id, remaining.active_face))
        self.replay(game, load=True)

    def test_temple_transform_is_sorcery_speed_after_three_actual_declarations(self):
        from quorune.semantic_runtime.activated_abilities import activated_abilities_from_descriptors

        for count in (2, 3):
            with self.subTest(count=count):
                game = self.session(5081060 + count)
                land = self.actual_source(game)
                land.active_face = "Temple of Civilization"
                land.transform_count = 1
                attackers = [self.add(game.engine, "Grizzly Bears", ref=f"ojer-attacker-{index}")
                             for index in range(count)]
                for creature in attackers:
                    creature.acquired_control_turn_count = -1
                for index in range(3):
                    self.add(game.engine, "Generic Bound Plains", ref=f"ojer-payment-land-{index}")
                self.prepare(game)
                self.checkpoint(game)
                programs = game.engine.semantics.runtime_handler_programs_for_oracle(
                    land.oracle_id, active_zone="battlefield", event="activate",
                )
                ability, = [ability for program in programs if any(effect.get("op") == "transform" for effect in program.effects)
                            for ability in activated_abilities_from_descriptors(program.handlers)]
                self.assertTrue(ability.sorcery_speed)
                action = f"activate:{land.ref}:{ability.ability_id}"

                def offers():
                    self.priority(game, "A")
                    return {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

                self.assertNotIn(action, offers())
                self.attack(game, [(creature, "B") for creature in attackers])
                self.until(game, lambda current: current.state.phase == "postcombat_main")
                if count == 2:
                    self.assertNotIn(action, offers())
                else:
                    self.assertIn(action, offers())
                    original = game.state.cards[land.object_id].logical_object_id
                    result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    transformed = game.state.cards[land.object_id]
                    self.assertEqual((original, "Ojer Taq, Deepest Foundation"),
                                     (transformed.logical_object_id, transformed.active_face))
                    self.assertTrue(transformed.tapped)
                self.replay(game, load=True)

PRIMAL_VIGOR = "Primal Vigor"
GLOBAL_QUANTITY_TEXT = "If one or more tokens would be created, twice that many of those tokens are created instead."


class PrimalVigorNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "global-token-multiplier.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "ojer-taq-cards.json",
            fixtures / "activation-paid-result-slot-cards.json",
            fixtures / "announced-artifact-copy-cards.json",
            fixtures / "additional-token-definition-cards.json",
            fixtures / "counter-placement-event-cards.json",
            fixtures / "backup-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Global token quantities", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def add_ojer(self, game):
        source = self.add(game.engine, "Ojer Taq, Deepest Foundation // Temple of Civilization", seat="B")
        source.active_face = "Ojer Taq, Deepest Foundation"
        return source

    @staticmethod
    def created_tokens(game):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]

    def test_primal_vigor_compiler_and_typed_scope_are_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.token_templates import static_token_quantity_replacement_handler
        from quorune.semantic_runtime.token_replacements import (
            GLOBAL_TOKEN_QUANTITY_CAPABILITY, GLOBAL_TOKEN_QUANTITY_HANDLER_ID,
            GlobalTokenQuantityReplacementHandler, TokenQuantityReplacementHandler,
        )
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(PRIMAL_VIGOR, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        self.assertEqual(("token.create", "counter.place"), tuple(node.event for node in face.nodes))
        template, descriptor, dependencies = static_token_quantity_replacement_handler(GLOBAL_QUANTITY_TEXT)
        self.assertEqual("fixed-global-token-quantity-replacement-v1", template)
        self.assertEqual((GLOBAL_TOKEN_QUANTITY_CAPABILITY,), dependencies)
        self.assertEqual(GLOBAL_TOKEN_QUANTITY_HANDLER_ID, descriptor["handler_id"])
        handler = GlobalTokenQuantityReplacementHandler()
        self.assertEqual(2, handler.validate(descriptor))
        for changed in (
            {"condition": {"event_controller": "source_controller"}},
            {"condition": {"created_types": ["creature"]}},
            {"multiplier": 3},
            {"schema_version": True},
        ):
            with self.subTest(changed=changed), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, **changed})
        with self.assertRaises(SemanticNodeError):
            TokenQuantityReplacementHandler().validate({
                **descriptor, "handler_id": "replacement.token.quantity.v1",
            })
        self.assertIsNone(static_token_quantity_replacement_handler(
            GLOBAL_QUANTITY_TEXT.replace("twice", "three times"),
        ))
        report, semantics = register_card(self.db, self.registry, PRIMAL_VIGOR)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "token.create")
        deps = tuple(cap for cap in program.capability_dependencies if cap != GLOBAL_TOKEN_QUANTITY_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict() if deps else None
        withdrawn = replace(program, capability_dependencies=deps, capability_closure=closure)
        binding = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        with patch("quorune.compiler.token_templates.static_token_quantity_replacement_handler", return_value=None):
            omitted = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", omitted.status)

        effects = tuple(handler.replacement_effect(descriptor, TokenCreationReplacementContext(
            source, seat, "C", ("creature",), ("soldier",),
        )) for source, seat in (("first-vigor", "A"), ("second-vigor", "B")))
        event = dict(controller="C", created_types=("creature",), created_subtypes=("soldier",),
                     effects=effects, apnap_order=("A", "B", "C"))
        empty = resolve_token_creation_replacements(event_id="no-members", tokens=(), **event)
        self.assertEqual((), empty.journal)
        original = {"name": "Soldier", "tapped": True, "attacking": "A",
                    "characteristics": {"type_line": "Token Creature — Soldier"}}
        result = resolve_token_creation_replacements(
            event_id="two-vigors", tokens=(original,), selections=(effects[0].effect_id,), **event,
        )
        self.assertEqual(4, len(result.tokens))
        self.assertEqual(2, len(result.journal))
        self.assertTrue(all(token["tapped"] and token["attacking"] == "A" for token in result.tokens))

    def test_primal_vigor_doubles_opponent_treasure_controller_copy_and_preserves_counters(self):
        game = self.session(61416090)
        vigor = self.add(game.engine, PRIMAL_VIGOR)
        ojer = self.add_ojer(game)
        treasure = self.add(game.engine, "Strike It Rich", seat="B", zone="hand")
        copy = self.add(game.engine, "Cackling Counterpart", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears")
        growth = self.add(game.engine, "Battlegrowth", seat="B", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        for record in (vigor, ojer, treasure, copy, growth):
            self.assert_closed(game, record)
        self.prepare(game, actor="B", active="B", mana={"R": 1, "G": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "U": 2})
        self.checkpoint(game)

        self.cast(game, "B", treasure)
        self.assertIsNone(self.resolve(game))
        artifacts = self.created_tokens(game)
        self.assertEqual(2, len(artifacts))
        for token in artifacts:
            self.assertEqual(("B", "B"), (token.owner, token.controller))
            self.assertIn("treasure", game.engine._effective_type_parts(token)[1])
        self.cast(game, "A", copy, [bear.ref])
        self.assertIsNone(self.resolve(game))
        copies = [token for token in self.created_tokens(game) if token.controller == "A"]
        self.assertEqual(["Grizzly Bears"] * 2, [token.printed_name for token in copies])
        self.assertTrue(all(token.owner == "A" for token in copies))
        for token in copies:
            self.assertEqual((2, 2), tuple(game.engine._numeric_stat(token.object_id, stat)
                                          for stat in ("power", "toughness")))
        self.cast(game, "B", growth, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[bear.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_primal_vigor_and_filtered_multiplier_use_the_affected_creators_replayable_order(self):
        game = self.session(61416091)
        vigor = self.add(game.engine, PRIMAL_VIGOR)
        ojer = self.add_ojer(game)
        spell = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        hidden = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="primal-unrelated-hand")
        game.state.config.semantic_policy = "trusted_only"
        for record in (vigor, ojer, spell):
            self.assert_closed(game, record)
        self.prepare(game, actor="B", active="B", mana={"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "B", spell)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual([], self.created_tokens(game))
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(principal, full=True)["decision"])
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.assertTrue(any(row["label"].startswith(ojer.ref + ":") for row in options))
        choose, = (row for row in options if row["label"].startswith(vigor.ref + ":"))
        command = {"action_id": "choose", "replacement": choose["id"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        selected = game.act("pilot:B", command)
        self.assertTrue(selected.ok, selected.summary)
        self.assertIsNone(self.resolve(game))
        tokens = self.created_tokens(game)
        self.assertEqual(12, len(tokens))
        self.assertTrue(all((token.controller, token.owner) == ("B", "B") for token in tokens))
        self.assertEqual(1, len({token.zone_timestamp for token in tokens}))
        self.replay(game, load=True)


class OriginalOptionalTokenDefinitionsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Workshop Animal Booth", "Enchantment",
             "If you would create one or more tokens, you may instead create that many "
             "2/2 green Cat creature tokens with haste or that many 3/1 green Dog creature tokens with vigilance."),
            ("Gather Spare Coins", "Instant", "Create two tapped Treasure tokens."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original optional creation replacement outcomes and quantity", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{125401 + i:012d}", "name": name, "mana_cost": "{0}", "cmc": 0,
             "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, oracle_text) in enumerate(specs)]}
        fixture = folder / "token-definition-alternatives.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "token-definition-alternatives.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original replacement choice", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _resolve_outcome(self, *, outcome):
        from quorune.record import authoritative_state_hash

        game = self.session(125400)
        game.state.config.semantic_policy = "trusted_only"
        provider = self.add(game.engine, "Workshop Animal Booth")
        own = self.add(game.engine, "Gather Spare Coins", zone="hand")
        foreign = self.add(game.engine, "Gather Spare Coins", seat="B", zone="hand", ref="spare-coins-b")
        for spell in (provider, own, foreign):
            self.assert_closed(game, spell)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "B", foreign)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", own)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        available = {row["id"].rsplit(":", 1)[1]: row["id"] for row in choices}
        self.assertEqual({"cat", "dog", "unchanged"}, set(available))
        command = {"action_id": "choose", "replacement": available[outcome]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        a = [row for row in game.state.cards.values() if row.is_token and row.zone == "battlefield" and row.controller == "A"]
        b = [row for row in game.state.cards.values() if row.is_token and row.zone == "battlefield" and row.controller == "B"]
        self.assertEqual((2, 2), (len(a), len(b)))
        expected = {"cat": ("cat", 2, 2, "haste"), "dog": ("dog", 3, 1, "vigilance"),
                    "unchanged": ("treasure", None, None, None)}[outcome]
        for row in a:
            effective = game.engine._effective_card_data(row)
            self.assertIn(expected[0], game.engine._type_parts(effective["type_line"])[1])
            self.assertTrue(row.tapped)
            if expected[3]:
                self.assertEqual(expected[1:3], (int(effective["power"]), int(effective["toughness"])))
                self.assertIn(expected[3], game.engine._combat_keywords(row))
        self.assertTrue(all("treasure" in game.engine._type_parts(game.engine._effective_card_data(row)["type_line"])[1] for row in b))
        self.replay(game, load=True)

    def test_all_three_options_share_one_replacement_and_preserve_tapped_quantity(self):
        for outcome in ("cat", "dog", "unchanged"):
            with self.subTest(outcome=outcome):
                self._resolve_outcome(outcome=outcome)

    def test_skipping_substitution_is_detected_by_actual_creature_creation(self):
        from unittest.mock import patch

        self._resolve_outcome(outcome="dog")
        with patch("quorune.rules.token_definition_alternatives.apply_selected_token_definition"):
            with self.assertRaises(AssertionError):
                self._resolve_outcome(outcome="dog")

    def test_optional_token_definition_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Workshop Animal Booth', 'token.creation.choose_creature_definition_replacement')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained, trust_level="provisional",
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict()
                    if retained else None)
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])
