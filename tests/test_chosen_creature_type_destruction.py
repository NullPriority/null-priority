"""Complete original gameplay for resolving creature-type destruction choices."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.affected_permanents import AffectedPermanentSetSpec
from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
from quorune.carddb import CardDatabase
from quorune.compiler import destruction_templates
from quorune.creature_subtypes import CREATURE_SUBTYPES
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.destruction_regeneration_capability_shapes import mass_destruction_node_capabilities
from quorune.rules.destruction_result_model import (
    CREATURE_TYPE_DESTRUCTION_CAPABILITY, CREATURE_TYPE_DESTRUCTION_DEPENDENCIES,
    CREATURE_TYPE_DESTRUCTION_FIELD, ChosenCreatureTypeDestruction,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


EXTINCTION = "Extinction"
DOMINANCE = "Kindred Dominance"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"
ORIGINALS = {
    EXTINCTION: ChosenCreatureTypeDestruction.MATCHING,
    DOMINANCE: ChosenCreatureTypeDestruction.NONMATCHING,
}
_SPARE_CREATURE_OR_WALKER = (
    "Choose a planeswalker or creature. Destroy all other planeswalkers and creatures."
)


class ChosenCreatureTypeDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "attached-destruction-set-cards.json": {
                "Extinction", "Troll Ascetic", "Darksteel Myr", "Grizzly Bears",
                "Forest", "Gladecover Scout", "Doomed Traveler",
            },
            "characteristic-query-union-cards.json": {"Universal Automaton"},
            "creature-subtype-addition-cards.json": {"Boggart Shenanigans"},
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth", "Frost Lynx"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        parts = [FIXTURES / "chosen-creature-type-destruction-cards.json"]
        fresh = folder / "spare-before-destruction.json"
        fresh.write_text(json.dumps({"schema_version": 1, "cards": [
            {"oracle_id": "00000000-0000-4000-8000-000000001295", "name": "Last Lantern",
             "mana_cost": "{2}{W}", "cmc": 3, "type_line": "Sorcery", "layout": "normal",
             "oracle_text": _SPARE_CREATURE_OR_WALKER, "colors": ["W"], "color_identity": ["W"],
             "released_at": "2026-01-01", "legalities": {"commander": "legal"}},
            {"oracle_id": "00000000-0000-4000-8000-000000001296", "name": "Waystation Archivist",
             "mana_cost": "{2}{W}", "cmc": 3, "type_line": "Planeswalker — Archivist", "layout": "normal",
             "oracle_text": "", "loyalty": "3", "colors": ["W"], "color_identity": ["W"],
             "released_at": "2026-01-01", "legalities": {"commander": "legal"}},
        ], "rulings": []}), encoding="utf-8")
        parts.append(fresh)
        for name, names in support.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}, name
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [ruling for ruling in document.get("rulings", ()) if ruling["oracle_id"] in ids]
            part = folder / name
            part.write_text(json.dumps(document), encoding="utf-8")
            parts.append(part)
        path = folder / "chosen-creature-type-destruction.sqlite3"
        build_fixture_database(parts, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Creature-type destruction", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _choose_action(self, game):
        pending = game.state.pending_decision
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        for seat in "BCD":
            self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        action, = actions
        self.assertEqual("choose", action["id"])
        offered = action["choice_schema"]["legal_values"]
        self.assertEqual(sorted(value.title() for value in CREATURE_SUBTYPES), offered)
        self.assertIn("Time Lord", offered)
        self.assertNotIn("Artifact", offered)
        return {"action_id": action["id"]}

    def test_nontargeted_spare_choice_ignores_hexproof_and_destroys_the_remaining_union(self):
        game = self.session(9251295)
        spell = self.add(game.engine, "Last Lantern", zone="hand")
        spared = self.add(game.engine, "Gladecover Scout", seat="B")
        creature = self.add(game.engine, "Grizzly Bears", seat="D")
        walker = self.add(game.engine, "Waystation Archivist", seat="C")
        solid = self.add(game.engine, "Darksteel Myr", seat="D")
        land = self.add(game.engine, "Forest", seat="B")
        walker.counters["loyalty"] = 3
        scenario.prepare_checkpoint(self, game, mana={"W": 4})
        self.cast(game, "A", spell)
        self.resolve(game)
        action, = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        self.assertEqual({spared.ref, creature.ref, walker.ref, solid.ref}, set(action["choice_schema"]["legal_refs"]))
        before = authoritative_state_hash(game.state)
        for seat, ref in (("B", spared.ref), ("A", land.ref)):
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "objects": [ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [spared.ref]})
        for card, zone in ((spared, "battlefield"), (creature, "graveyard"), (walker, "graveyard"),
                           (solid, "battlefield"), (land, "battlefield"), (spell, "graveyard")):
            self.assertEqual(zone, game.state.cards[card.object_id].zone)
        self.assertEqual(1, sum(event.code == "effect.permanent.destroy_set" for event in game.state.events))
        self.replay(game)

    def test_nontargeted_spare_choice_completes_on_empty_battlefield(self):
        game = self.session(9251296)
        spell = self.add(game.engine, "Last Lantern", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"W": 4})
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game)

    def _commit_choice(self, game, value, *, rejected=()):
        action = self._choose_action(game)
        valid = {**action, "creature_type": value}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", valid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for fields in rejected:
            self.assertFalse(game.act("pilot:A", {**action, **fields}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        start = len(game.state.events)
        result = scenario.accepted_action(self, game.act, "pilot:A", valid)
        immutable = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", valid).ok)
        self.assertEqual(immutable, authoritative_state_hash(game.state))
        effects = [event for event in game.state.events[start:]
                   if event.code in {"semantic.option.chosen", "effect.permanent.destroy_set"}]
        self.assertEqual(["semantic.option.chosen", "effect.permanent.destroy_set"], [event.code for event in effects])
        self.assertEqual(value.casefold(), effects[0].details["creature_type"])
        return effects[1].details

    def test_wire_is_one_closed_creature_choice_and_ordinary_simultaneous_set(self):
        for mode in ChosenCreatureTypeDestruction:
            choice = mode.choice_effect()
            self.assertIs(mode, ChosenCreatureTypeDestruction.from_effect(choice))
            dependencies = mass_destruction_node_capabilities(
                effects=(choice,), target_schema=None, mechanic_ids=("destroy", "destroy-fixed-set"))
            self.assertEqual(CREATURE_TYPE_DESTRUCTION_DEPENDENCIES, dependencies)
            self.assertEqual(dependencies, typed_result_amount_runtime_dependencies(choice))
            result = mode.destruction_effect("cat")
            self.assertEqual({"op", "source", "set"}, set(result))
            self.assertEqual("destroy_all", result["op"])
            query = AffectedPermanentSetSpec.from_dict(result["set"]).query
            self.assertEqual(("battlefield",), query.zones)
            self.assertEqual(("creature",), query.types_all)
            relation = (query.subtypes_all, query.excluded_subtypes)
            self.assertEqual((("cat",), ()) if mode is mode.MATCHING else ((), ("cat",)), relation)
            self.assertFalse(mass_destruction_node_capabilities(
                effects=(choice,), target_schema={"count": 1}, mechanic_ids=("destroy", "destroy-fixed-set")))
            self.assertFalse(mass_destruction_node_capabilities(
                effects=(choice, result), target_schema=None, mechanic_ids=("destroy", "destroy-fixed-set")))
            for bad in (
                dict(choice, player="B"), dict(choice, op="destroy_all"),
                dict(choice, **{CREATURE_TYPE_DESTRUCTION_FIELD: {"schema_version": True, "scope": mode.value}}),
                dict(choice, **{CREATURE_TYPE_DESTRUCTION_FIELD: {"schema_version": 1, "scope": "any"}}),
            ):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    typed_result_amount_runtime_dependencies(bad)

    def test_complete_originals_bind_their_own_match_and_complement_with_no_targets(self):
        for name, mode in ORIGINALS.items():
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                program, = semantics.programs_for_oracle(card.oracle_id)
                self.assertIsNone(program.target_schema)
                self.assertLessEqual(set(CREATURE_TYPE_DESTRUCTION_DEPENDENCIES), set(program.capability_dependencies))
                effect, = program.effects
                self.assertIs(mode, ChosenCreatureTypeDestruction.from_effect(effect))
        # Harsh Mercy has a separate APNAP round, never the single-controller instruction.
        mercy, semantics = register_card(self.db, self.registry, "Harsh Mercy")
        self.assertTrue(mercy["strict_capability_ready"], mercy["blockers"])
        self.assertEqual("capability_closed", mercy["trust_basis"])
        spell, = semantics.programs_for_oracle(self.db.lookup("Harsh Mercy", fuzzy=False).oracle_id)
        self.assertIn("spell.harsh_mercy.each_player_creature_type_destroy_no_regen", spell.capability_dependencies)
        self.assertNotIn(CREATURE_TYPE_DESTRUCTION_CAPABILITY, spell.capability_dependencies)
        with self.assertRaises(ValueError):
            ChosenCreatureTypeDestruction.from_effect(spell.effects[0])

    def test_actual_extinction_destroys_matching_players_creatures_and_regeneration_applies(self):
        game = self.session(6494140)
        spell = self.add(game.engine, EXTINCTION, zone="hand")
        own = self.add(game.engine, "Troll Ascetic")
        shielded = self.add(game.engine, "Troll Ascetic", seat="B", ref="type-destruction-shielded")
        changeling = self.add(game.engine, "Universal Automaton", seat="C")
        bear = self.add(game.engine, "Grizzly Bears", seat="D")
        forest = self.add(game.engine, "Forest", seat="B")
        self.assert_closed(game, shielded)
        self.prepare(game, mana={"C": 4, "B": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
        self.checkpoint(game)

        self.cast(game, "A", spell)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [action for action in actions if action["id"].startswith(f"activate:{shielded.ref}:")]
        response = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[shielded.object_id].regeneration_shields)

        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        game = self.replay(game, load=True)
        destruction = self._commit_choice(game, "Troll")
        self.assertEqual((3, 2), (destruction["affected_count"], destruction["destroyed_count"]))
        for card in (own, changeling):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        for card in (shielded, bear, forest):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        survivor = game.state.cards[shielded.object_id]
        self.assertTrue(survivor.tapped)
        self.assertEqual(0, survivor.regeneration_shields)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_actual_kindred_dominance_uses_live_creature_types_and_one_choice_before_death_triggers(self):
        game = self.session(6494150)
        spell = self.add(game.engine, DOMINANCE, zone="hand")
        cat = self.add(game.engine, "Frost Lynx", seat="A")
        changeling = self.add(game.engine, "Universal Automaton", seat="B")
        kindred = self.add(game.engine, "Boggart Shenanigans", seat="B")
        bear = self.add(game.engine, "Grizzly Bears", seat="A")
        traveler = self.add(game.engine, "Doomed Traveler", seat="C")
        hexproof = self.add(game.engine, "Gladecover Scout", seat="D")
        indestructible = self.add(game.engine, "Darksteel Myr", seat="D")
        private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="type-destruction-private")
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "B": 2})

        self.cast(game, "A", spell)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        game = self.replay(game, load=True)
        destruction = self._commit_choice(game, "Cat", rejected=(
            {"creature_type": "Artifact"},
            {"creature_type": "Cat Warrior"},
            {"creature_type": "Cat", "choice": "Elf"},
            {"creature_type": "Cat", "scope": "matching"},
        ))
        self.assertEqual((4, 3), (destruction["affected_count"], destruction["destroyed_count"]))
        for card in (bear, traveler, hexproof):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        for card in (cat, changeling, kindred, indestructible):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, traveler))
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        token, = tokens
        self.assertEqual("C", token.controller)
        self.assertIn("spirit", token.printed_name.casefold())
        self.replay(game, load=True)

    def test_omitting_the_exact_chosen_result_restores_both_material_residuals(self):
        with patch.object(destruction_templates.native.DestructionCompiler, "template", return_value=None):
            for name in ORIGINALS:
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                residual, = ir.material_residuals
                self.assertEqual("spell_effect", residual.kind)
                report, _ = register_card(self.db, self.registry, name)
                self.assertFalse(report["strict_capability_ready"], report)

    def test_genuine_chosen_destruction_authority_withdrawal_denies_both_originals(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        document = deepcopy(raw)
        next(row for row in document["capabilities"] if row["id"] == CREATURE_TYPE_DESTRUCTION_CAPABILITY).update(
            status="blocked", blockers=["Scoped chosen creature-type destruction withdrawal"])
        registry = build_verified_capability_registry(document, declaration_source=declarations, discovered_test_ids=known)
        closure = registry.closure((CREATURE_TYPE_DESTRUCTION_CAPABILITY,), profile=PROFILE)
        self.assertIn("status:" + CREATURE_TYPE_DESTRUCTION_CAPABILITY + ":blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        for name in ORIGINALS:
            report, _ = register_card(self.db, registry, name)
            self.assertFalse(report["strict_capability_ready"], report)
        ordinary, _ = register_card(self.db, registry, "Grizzly Bears")
        self.assertTrue(ordinary["strict_capability_ready"], ordinary["blockers"])


class APNAPCreatureTypeReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "apnap-type-return.sqlite3"
        build_fixture_database([FIXTURES / name for name in (
            "chosen-creature-type-destruction-cards.json", "attached-destruction-set-cards.json",
            "characteristic-query-union-cards.json", "bound-effect-program-cards.json",
            "announced-destruction-controller-tokens-cards.json", "entry-copy-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Public type return", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Patriarch's Bidding", zone="hand")
        self.assert_closed(game, source)
        return game, source

    def _answer(self, game, seat, kind, expected=()):
        self.assertEqual(["pilot:" + seat], game.pending_principals())
        packet = game.packet("pilot:" + seat, full=True)["decision"]
        self.assertEqual(list(expected), packet["ctx"]["previous_choices"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, {"action_id":"choose","creature_type":"Artifact"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id":"choose","creature_type":kind})

    def test_bidding_public_apnap_duplicates_union_and_changeling(self):
        game, source = self._scene(77155121)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard")
        elf = self.add(game.engine, "Gladecover Scout", seat="B", zone="graveyard")
        changeling = self.add(game.engine, "Universal Automaton", seat="C", zone="graveyard")
        outside = self.add(game.engine, "Darksteel Myr", seat="D", zone="graveyard")
        self.add(game.engine, "Vedalken Orrery")
        scenario.prepare_checkpoint(self, game, actor="A", active="B", mana={"C":3,"B":2})
        self.cast(game, "A", source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        previous = []
        for seat, kind in (("B","Elf"),("C","Bear"),("D","Elf"),("A","Vampire")):
            self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard"
                                for card in (bear, elf, changeling, outside)))
            self._answer(game, seat, kind, previous)
            previous.append({"player":seat, "creature_type":kind.casefold()})
            if seat == "C":
                game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = [game.state.cards[card.object_id] for card in (bear, elf, changeling)]
        self.assertEqual([("battlefield",seat) for seat in "ABC"], [(row.zone,row.controller) for row in returned])
        # CR 613.7m: simultaneous entrants receive consecutive timestamps in APNAP order (B, C, A).
        self.assertEqual(
            [returned[1].zone_timestamp + offset for offset in range(3)],
            [returned[1].zone_timestamp, returned[2].zone_timestamp, returned[0].zone_timestamp],
        )
        self.assertEqual("graveyard", game.state.cards[outside.object_id].zone)
        self.replay(game, load=True)

    def test_bidding_replays_multiowner_entry_replacement_before_any_return(self):
        game, source = self._scene(77155123)
        existing = self.add(game.engine, "Generic Bound Body", seat="C", ref="bidding-existing")
        image = self.add(game.engine, "Mirror Image", seat="C", zone="graveyard")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        scenario.prepare_checkpoint(self, game, mana={"C":3, "B":2})
        self.cast(game, "A", source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        previous = []
        for seat, kind in (("A","Bear"),("B","Shapeshifter"),("C","Elf"),("D","Bear")):
            self._answer(game, seat, kind, previous)
            previous.append({"player":seat,"creature_type":kind.casefold()})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[image.object_id].zone)
        game = self.replay(game, load=True)
        options = game.packet("pilot:C",full=True)["decision"]["ctx"]["options"]
        choice = next(row["id"] for row in options if existing.ref in row["id"] and not row["id"].startswith("decline:"))
        result = scenario.accepted_action(self, game.act, "pilot:C", {"action_id":"choose", "replacement":choice})
        self.assertIsNone(self.resolve(game))
        moved = [game.state.cards[card.object_id] for card in (bear,image)]
        self.assertEqual([("battlefield","B"),("battlefield","C")], [(row.zone,row.controller) for row in moved])
        # CR 613.7m: simultaneous entrants receive consecutive timestamps in APNAP order (B, C).
        self.assertEqual(moved[0].zone_timestamp + 1, moved[1].zone_timestamp)
        self.assertEqual("Generic Bound Body",game.engine.display_name(moved[1].object_id))
        self.replay(game, load=True)

    def test_bidding_lowering_requires_the_complete_union_and_return(self):
        from dataclasses import replace
        from quorune.rules.apnap_type_return import TYPE_RETURN_CAPABILITY

        game, source = self._scene(77155122)
        card = self.db.lookup(source.printed_name, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(TYPE_RETURN_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        altered = replace(card, oracle_text=card.oracle_text.replace("a type chosen this way","the type they chose"))
        self.assertNotEqual("exact", compile_oracle_card(altered, capability_registry=self.registry).status)



if __name__ == "__main__":
    unittest.main()
