"""Whole-card populate consumers and combat-copy validation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.fixed_attacking_tokens import _validate_effect
from quorune.semantic_choices.model import SemanticChoiceError
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class PopulateConsumers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name) / "populate.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def ready(self, name):
        report, _ = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])

    def test_exile(self):
        self.ready("Ghired, Conclave Exile")

    def test_belligerence(self):
        self.ready("Ghired's Belligerence")

    def test_promise(self):
        self.ready("Promise of Aclazotz // Foul Rebirth")

    def test_token_incarnation(self):
        token = SimpleNamespace(ref="r", controller="A", token=True, types=("creature",),
                                phased_out=False, logical_object_id="original")
        query = SimpleNamespace(object=lambda ref, zones: token, attacking_token_entry_allowed=True)
        effect = dict(op="choose_fixed_attacking_token_destinations", player="A", quantity=1,
                      tapped=True, copy_of="r", populate_identity="original", token_entry_version=7)
        _validate_effect(effect, "A", query)
        for change in (dict(tapped=False), dict(quantity=True), dict(populate_identity="new"),
                       dict(copy_snapshot={}), dict(token_entry_version=7.0)):
            with self.assertRaises(SemanticChoiceError):
                _validate_effect({**effect, **change}, "A", query)

    def test_closed_non_demon_payment(self):
        from dataclasses import replace
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
        from quorune.fixed_effect_payment import FixedEffectPaymentSpec

        price = fixed_effect_payment_spec("sacrifice a non-Demon creature")
        self.assertFalse(price.mandatory)
        mandatory = replace(price, schema_version=22)
        self.assertTrue(mandatory.mandatory)
        self.assertEqual(mandatory, FixedEffectPaymentSpec.from_dict(mandatory.to_dict(), allow_mandatory=True))
        with self.assertRaises(ValueError):
            replace(mandatory, predicate=replace(price.predicate, excluded_subtypes=()))

    def test_death_rider_rejects_unrestricted_targets(self):
        from quorune.compiler.announced_damage_templates import variable_announced_damage_template
        from quorune.announced_damage import validate_announced_damage_effect, ALLOCATED_DAMAGE_RIDERS_FIELD

        name = "Ghired's Belligerence"
        text = self.db.lookup(name, fuzzy=False).oracle_text.split(" (")[0]
        _, effects, _, _ = variable_announced_damage_template(text, card_name=name, has_cast_x=True)
        validate_announced_damage_effect(effects[0])
        with self.assertRaises(ValueError):
            validate_announced_damage_effect({**effects[0], ALLOCATED_DAMAGE_RIDERS_FIELD: 3})
        self.assertIsNone(variable_announced_damage_template(
            text.replace("target creatures", "targets"), card_name=name, has_cast_x=True))


from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash


class PopulateGames(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "games.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Populate", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def reject(self, s, command):
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))

    def choose(self, s, **fields):
        result = s.act("pilot:A", {"action_id": "choose", **fields})
        self.assertTrue(result.ok, result.summary)

    def tokens(self, s):
        return [c for c in s.state.cards.values() if c.zone == "battlefield" and c.controller == "A" and c.is_token]

    def rhino(self, s, ghired):
        self.cast(s, "A", ghired)
        self.assertIsNone(self.resolve(s))
        token, = self.tokens(s)
        return token

    def test_ghired_combat_copy_rollback_and_replay(self):
        s = self.session(631156)
        ghired = self.add(s.engine, "Ghired, Conclave Exile", zone="hand")
        self.prepare(s, mana={"C": 2, "G": 1, "R": 1, "W": 1})
        self.checkpoint(s)
        rhino = self.rhino(s, ghired)
        self.until(s, lambda game: game.state.active_player == "B")

        def next_main(game):
            return game.state.active_player == "A" and game.state.step == "main"

        while not next_main(s):
            self.until(s, lambda game: next_main(game) or (
                game.state.pending_decision is not None and game.state.pending_decision.kind == "cleanup.discard"))
            if next_main(s):
                break
            principal, = s.pending_principals()
            ctx = s.packet(principal, full=True)["decision"]["ctx"]
            cards = [row["id"] for row in ctx["hand"][:ctx["count"]]]
            result = s.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
        self.attack(s, [(s.state.cards[ghired.object_id], "B")])
        self.assertIsNotNone(self.resolve(s))
        self.reject(s, {"action_id": "choose", "card": ghired.ref})
        self.choose(s, card=rhino.ref)
        s = self.replay(s, load=True)
        self.reject(s, {"action_id": "choose", "attacking": {"attacking:0": "A"}})
        self.choose(s, attacking={"attacking:0": "C"})
        copy, = [c for c in self.tokens(s) if c.ref != rhino.ref]
        self.assertTrue(copy.tapped)
        self.assertEqual("C", copy.attacking)
        self.assertEqual(rhino.printed_name, copy.printed_name)
        self.replay(s, load=True)

    def test_belligerence_death_rollback_and_replay(self):
        s = self.session(631157)
        ghired = self.add(s.engine, "Ghired, Conclave Exile", zone="hand")
        spell = self.add(s.engine, "Ghired's Belligerence", zone="hand")
        victim = self.add(s.engine, "Generic Bound Body", seat="C")
        self.prepare(s, mana={"C": 10, "G": 1, "R": 3, "W": 1})
        self.checkpoint(s)
        token = self.rhino(s, ghired)
        actions = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(a for a in actions if a["id"] == "cast:" + spell.ref)
        command = {"action_id": action["id"], "x": 6, "targets": [victim.ref], "pay": "auto"}
        self.reject(s, {**command, "damage_allocation": {victim.ref: 5}})
        result = s.act("pilot:A", {**command, "damage_allocation": {victim.ref: 6}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNotNone(self.resolve(s))
        self.assertEqual("graveyard", s.state.cards[victim.object_id].zone)
        self.assertIsNone(s.packet("pilot:B", full=True)["decision"])
        s = self.replay(s, load=True)
        self.reject(s, {"action_id": "choose", "card": victim.ref})
        self.choose(s, card=token.ref)
        self.assertEqual(2, len(self.tokens(s)))
        self.replay(s, load=True)

    def test_promise_payment_rollback_and_replay(self):
        s = self.session(631158)
        ghired = self.add(s.engine, "Ghired, Conclave Exile", zone="hand")
        self.add(s.engine, "Promise of Aclazotz // Foul Rebirth")
        other = self.add(s.engine, "Generic Bound Body", seat="B")
        self.prepare(s, mana={"C": 2, "G": 1, "R": 1, "W": 1})
        self.checkpoint(s)
        token = self.rhino(s, ghired)
        self.until(s, lambda game: game.state.step == "end_step")
        self.assertIsNotNone(self.resolve(s))
        self.reject(s, {"action_id": "choose", "cards": [other.ref]})
        self.choose(s, cards=[s.state.cards[ghired.object_id].ref])
        self.assertEqual("graveyard", s.state.cards[ghired.object_id].zone)
        s = self.replay(s, load=True)
        self.choose(s, card=token.ref)
        self.assertEqual(2, len(self.tokens(s)))
        self.replay(s, load=True)

    def test_rebirth_mandatory_rollback_and_replay(self):
        s = self.session(631159)
        spell = self.add(s.engine, "Promise of Aclazotz // Foul Rebirth", zone="hand")
        victim = self.add(s.engine, "Generic Bound Body")
        self.prepare(s, mana={"C": 2, "B": 1})
        self.checkpoint(s)
        result = s.act("pilot:A", {"action_id": "cast:" + spell.ref + ":face:Foul Rebirth",
                                   "face": "Foul Rebirth", "targets": [], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNotNone(self.resolve(s))
        self.assertIsNone(s.packet("pilot:C", full=True)["decision"])
        self.reject(s, {"action_id": "choose", "cards": []})
        s = self.replay(s, load=True)
        self.choose(s, cards=[victim.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual("graveyard", s.state.cards[victim.object_id].zone)
        self.assertEqual("exile", s.state.cards[spell.object_id].zone)
        demon, = self.tokens(s)
        self.assertEqual(4, s.engine._numeric_stat(demon.object_id, "power"))
        self.assertEqual(3, s.engine._numeric_stat(demon.object_id, "toughness"))
        self.replay(s, load=True)

    def test_populate_withdrawals(self):
        for oid, key in (
            ("4ef4b4f9-47cd-4862-8cbb-b6e624d6e6fc", "cost.sacrifice.mandatory_non_demon_resolution"),
            ("ce08fbfb-5d51-4dfc-80ae-87d5d9c7726f", "token.creation.fixed_attacking_definition"),
            ("d543cc69-4b8a-4c45-99e1-84143d663f25", "damage.allocation.death_populate"),
        ):
            with self.subTest(oracle_id=oid):
                self.assert_shared_capability_required(oid, key)

    def test_populate_mutations(self):
        from unittest.mock import patch

        for component, witness in (
            ("quorune.rules.allocated_damage_riders.apply_allocated_damage_riders", "test_belligerence_death_rollback_and_replay"),

        ):
            case = PopulateGames(witness)
            with self.subTest(component=component), patch(component, return_value=None):
                self.assert_mutation_detected(case)
