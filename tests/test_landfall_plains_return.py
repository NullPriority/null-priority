"""Native targets, destination choices, and live or last-known land type."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.update_capability_evidence import build_index, discover_tests
from quorune.rules import entry_type_return
from quorune.rules.landfall_plains_return import CAPABILITY, LAND_CONDITION, landfall_return_schema
from scripts.build_test_database import build_fixture_database


class LandfallPlainsReturnTests(InheritedNativeFixture, unittest.TestCase):
    source = "Emeria Shepherd"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "landfall-plains-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/landfall-plains-return-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Landfall with a Plains alternative", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, *, land="Plains", active="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.source)
        entrant = self.add(game.engine, land, seat=active, zone="hand", ref="landfall-entrant")
        self.assert_closed(game, source)
        return game, source, entrant

    def start(self, game, *cards, active="A", mana=None, opponent_mana=None):
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, actor=active, active=active, mana=mana or {})
        if active != "A":
            game.state.current_turn = replace(game.state.current_turn, player=active)
            game.state.last_normal_turn_player = active
        if opponent_mana:
            game.state.players["B"].mana_pool.update(opponent_mana)
        self.checkpoint(game)

    def receive(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def play_land(self, game, land, seat="A"):
        self.priority(game, seat)
        self.receive(game, seat, {"action_id": f"play-land:{land.ref}"})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)

    def announce(self, game, *legal):
        self.assertEqual(("semantic.target", ["A"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        target_group, = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["groups"]
        self.assertEqual({card.ref for card in legal}, set(target_group["legal_refs"]))
        self.receive(game, "A", {"action_id": "choose", "targets": [legal[0].ref]})
        self.assertEqual([legal[0].ref], game.state.stack[-1].targets)

    def destination_options(self, game, *, plains):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        action, = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"]
        choices = action["choice_schema"]["legal_values"]
        expected = ["hand", "battlefield", "decline"] if plains else ["hand", "decline"]
        self.assertEqual(expected, choices, "destination choices must use this land's current or last-known subtype")
        return decision

    def check_privacy(self, game, hidden):
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            if principal != "pilot:D":
                self.assertNotIn(hidden.ref, json.dumps(packet))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))

    def test_original_nonplains_return_checks_own_nonland_and_keeps_foreign_choices_private(self):
        game, _, land = self.scene(608211501, land="Island")
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="own-public-creature")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-public-creature")
        land_creature = self.add(game.engine, "Dryad Arbor", zone="graveyard")
        instant = self.add(game.engine, "Disenchant", zone="graveyard")
        hidden = self.add(game.engine, "Murder", seat="D", zone="hand", ref="private-D-unshown-card")
        self.start(game)
        self.play_land(game, land)
        for selection in ([], [foreign.ref], [land_creature.ref], [instant.ref]):
            self.reject(game, "A", {"action_id": "choose", "targets": selection})
        self.reject(game, "B", {"action_id": "choose", "targets": [own.ref]})
        self.check_privacy(game, hidden)
        game = self.replay(game, load=True)
        self.announce(game, own)
        self.destination_options(game, plains=False)
        self.check_privacy(game, hidden)
        self.reject(game, "A", {"action_id": "choose", "choice": "battlefield"})
        self.reject(game, "D", {"action_id": "choose", "choice": "hand"})
        game = self.replay(game, load=True)
        self.receive(game, "A", {"action_id": "choose", "choice": "hand"})
        self.assertEqual("hand", game.state.cards[own.object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard"
                            for card in (foreign, land_creature, instant)))
        self.replay(game)

    def test_plains_enables_battlefield_and_normal_nontargeted_aura_attachment(self):
        for valid_recipient in (True, False):
            with self.subTest(valid_recipient=valid_recipient):
                game, source, land = self.scene(608211502 + valid_recipient)
                aura = self.add(game.engine, "Pacifism", zone="graveyard")
                if valid_recipient:
                    bogle = self.add(game.engine, "Slippery Bogle", seat="C")
                    self.start(game, aura, bogle)
                    self.assertIn("hexproof", game.engine._combat_keywords(bogle))
                else:
                    murder = self.add(game.engine, "Murder", zone="hand", seat="B")
                    self.start(game, aura, murder, opponent_mana={"B": 2, "C": 1})
                self.play_land(game, land)
                self.announce(game, aura)
                if not valid_recipient:
                    self.cast_for(game, "B", murder, [source.ref])
                    self.resolve_top(game)
                self.destination_options(game, plains=True)
                self.receive(game, "A", {"action_id": "choose", "choice": "battlefield"})
                if valid_recipient:
                    self.assertEqual("aura.entry", game.state.pending_decision.kind)
                    legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
                    self.assertIn(bogle.ref, legal)
                    self.reject(game, "C", {"action_id": "choose", "aura_target": bogle.ref})
                    game = self.replay(game, load=True)
                    self.receive(game, "A", {"action_id": "choose", "aura_target": bogle.ref})
                    self.assertEqual(("battlefield", "A", bogle.object_id),
                                     (game.state.cards[aura.object_id].zone, game.state.cards[aura.object_id].controller,
                                      game.state.cards[aura.object_id].attached_to))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.replay(game)

    def resolve_changed_land(self, *, depart):
        game, source, land = self.scene(608211504 + depart, land="Tundra")
        moon = self.add(game.engine, "Blood Moon", seat="B")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        strip_mine = self.add(game.engine, "Strip Mine", seat="B") if depart else None
        creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        controls = (moon, disenchant, strip_mine) if depart else (moon, disenchant)
        self.start(game, *controls, mana={"W": 1, "C": 1})
        self.play_land(game, land)
        self.announce(game, creature)
        self.assertFalse(entry_type_return.battlefield_land_is_plains(game.engine, game.state.cards[land.object_id]))
        self.cast_for(game, "A", disenchant, [moon.ref])
        self.resolve_top(game)
        self.assertTrue(entry_type_return.battlefield_land_is_plains(game.engine, game.state.cards[land.object_id]))
        self.assertEqual(1, self.trigger_count(game, source))
        original_land_identity = game.state.cards[land.object_id].logical_object_id
        self.assertEqual(original_land_identity, game.state.stack[-1].context["card_object_identity"])
        if depart:
            self.priority(game, "B")
            legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            destruction, = (row for row in legal if row["id"].startswith(f"activate:{strip_mine.ref}:")
                            and row.get("target_schema"))
            self.receive(game, "B", {"action_id": destruction["id"], "targets": [land.ref]})
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
            self.assertNotEqual(original_land_identity, game.state.cards[land.object_id].logical_object_id)
            self.assertEqual(original_land_identity, game.state.stack[-1].context["card_object_identity"])
        return game, creature

    def test_plains_is_checked_on_the_live_land_or_its_exact_last_known_incarnation(self):
        for depart in (False, True):
            with self.subTest(depart=depart):
                game, creature = self.resolve_changed_land(depart=depart)
                game = self.replay(game, load=True)
                self.destination_options(game, plains=True)
                self.receive(game, "A", {"action_id": "choose", "choice": "battlefield"})
                self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
                self.replay(game)

    def test_original_target_leaving_its_graveyard_prevents_any_destination_choice(self):
        game, _, land = self.scene(608211506)
        creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.start(game, cremate, opponent_mana={"B": 1})
        self.play_land(game, land)
        self.announce(game, creature)
        self.cast_for(game, "B", cremate, [creature.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[creature.object_id].zone)
        self.assertTrue(any(event.code == "target.illegal" for event in game.state.events))
        self.replay(game)

    def test_opposing_land_does_not_trigger_and_the_controllers_choice_can_decline(self):
        enemy, source, opposing_land = self.scene(608211507, active="B")
        self.add(enemy.engine, "Grizzly Bears", zone="graveyard")
        self.start(enemy, active="B")
        self.play_land(enemy, opposing_land, seat="B")
        self.assertEqual(0, self.trigger_count(enemy, source))
        self.assertIsNone(self.resolve(enemy))
        self.replay(enemy)
        game, _, land = self.scene(608211508)
        creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        self.start(game)
        self.play_land(game, land)
        self.announce(game, creature)
        self.destination_options(game, plains=True)
        self.receive(game, "A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.replay(game)

    def test_mutating_last_known_plains_fails_the_native_departure_outcome(self):
        capture = entry_type_return.pin_landfall_return_departure

        def lose_last_known_plains(*args):
            observation = capture(*args)
            return None if observation is None else {**observation, "last_known_was_plains": False}

        with patch.object(entry_type_return, "pin_landfall_return_departure", side_effect=lose_last_known_plains):
            game, _ = self.resolve_changed_land(depart=True)
        with self.assertRaisesRegex(AssertionError, "destination choices must use this land"):
            self.destination_options(game, plains=True)

    def test_withdrawing_plains_return_authority_preserves_exact_flying(self):
        card = self.db.lookup(self.source, fuzzy=False)
        profile = "commander_review"
        exact = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        flying, landfall = exact.faces[0].nodes
        self.assertEqual("Flying", flying.text)
        self.assertEqual(("land.enter", "battlefield", LAND_CONDITION),
                         (landfall.event, landfall.active_zone, landfall.event_condition))
        self.assertEqual(landfall_return_schema(), landfall.target_schema)
        self.assertIn(CAPABILITY, landfall.capability_dependencies)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        declaration = next(row for row in raw["capabilities"] if row["id"] == CAPABILITY)
        declaration.update(status="blocked", blockers=["withheld Plains return authority"])
        withheld = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        withheld.mark_evidence_verified(validate_capability_evidence_index(index, registry=withheld))
        partial = compile_oracle_card(card, capability_registry=withheld, capability_profile=profile)
        self.assertEqual([True, False], [node.exact for node in partial.faces[0].nodes])
