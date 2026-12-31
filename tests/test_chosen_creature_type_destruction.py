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



class CreatureManaParityExileTests(InheritedNativeFixture, unittest.TestCase):
    """Resolve the pinned parity spell through ordinary actions and the movement owner."""

    from native_database_fixture import native_database_teardown
    tearDownClass = native_database_teardown(temporary_attribute=None)
    oracle_id = "0a11a3a8-ee5f-4caf-bf84-c8248e07c825"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Mana parity",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=30)

    def _game(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, "Extinction Event", zone="hand", ref="parity-spell")
        self.assertEqual(self.oracle_id, spell.oracle_id)
        self.assert_closed(game, spell)
        return game, spell

    def _cast(self, game, spell):
        self.priority(game, "A")
        action = self.action(game, "A", spell)
        self.assertEqual("cast:" + spell.ref, action["id"])
        command = {"action_id": action["id"], "pay": "manual", "payment": {"C": 3, "B": 1}}
        self._reject(game, "B", command)
        self._reject(game, "A", {**command, "payment": {"C": 3}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual(self.oracle_id + ":spell:front", item.semantic_key)
        self.assertFalse(item.targets)
        self.assertFalse(item.modes)
        self.assertEqual("priority", game.state.pending_decision.kind)
        return item.ref

    def _prompt(self, game, seat="A"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        decision = game.packet("pilot:" + seat, full=True)["decision"]
        action, = decision["legal_actions"]
        self.assertEqual("choose", action["id"])
        self.assertEqual({"field": "choice", "legal_values": ["odd", "even"]}, action["choice_schema"])
        for principal in ["spectator", *("pilot:" + s for s in "ABCD" if s != seat)]:
            self.assertIsNone(game.packet(principal, full=True)["decision"])

    def _reject(self, game, seat, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _choose(self, game, parity, seat="A"):
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": parity})

    @staticmethod
    def _zones(game, *cards):
        return [game.state.cards[c.object_id].zone for c in cards]

    def test_ordinary_cast_and_resolution_choice(self):
        game, spell = self._game(7462101)
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "B": 1})
        self._cast(game, spell)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self._prompt(game)
        self._choose(game, "odd")
        self.assertEqual(["graveyard"], self._zones(game, spell))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        for index, answer in enumerate(("Counterspell", "Twincast")):
            with self.subTest(answer=answer):
                game, spell = self._game(7462110 + index)
                reply = self.add(game.engine, answer, seat="B", zone="hand")
                odd = self.add(game.engine, "Centaur Courser", seat="C")
                even = self.add(game.engine, "Grizzly Bears")
                game.state.players["B"].mana_pool["U"] = 2
                scenario.prepare_checkpoint(self, game, spell, reply, mana={"C": 3, "B": 1})
                original = self._cast(game, spell)
                self.cast_for(game, "B", reply, [original])
                if answer == "Counterspell":
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(["battlefield", "battlefield"], self._zones(game, odd, even))
                    self.assertFalse(any(row.code == "choice.exile" for row in game.state.events))
                else:
                    self._prompt(game, "B")
                    self.assertEqual("spell_copy", game.state.stack[-1].kind)
                    self._choose(game, "even", "B")
                    self.assertEqual(["battlefield", "exile"], self._zones(game, odd, even))
                    self._prompt(game)
                    self.assertEqual(original, game.state.stack[-1].ref)
                    self._choose(game, "odd")
                    self.assertEqual(["exile", "exile"], self._zones(game, odd, even))
                self.assertEqual(["graveyard"], self._zones(game, spell))
                self.replay(game, load=True)

    def test_odd_even_zero_and_live_battlefield(self):
        for index, parity in enumerate(("odd", "even")):
            with self.subTest(parity=parity):
                game, spell = self._game(7462120 + index)
                zero = self.add(game.engine, "Ornithopter")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                solid = self.add(game.engine, "Darksteel Myr", seat="C")
                shroud = self.add(game.engine, "Inkwell Leviathan", seat="D")
                rock = self.add(game.engine, "Sol Ring")
                hidden = self.add(game.engine, "Centaur Courser", seat="C", ref="phased-out")
                hidden.phased_out = True
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                gone = self.add(game.engine, "Hill Giant", seat="B")
                game.state.players["B"].mana_pool["U"] = 1
                scenario.prepare_checkpoint(self, game, spell, bounce, mana={"C": 3, "B": 1})
                self._cast(game, spell)
                self.cast_for(game, "B", bounce, [gone.ref])
                self._prompt(game)
                self.assertEqual(["hand"], self._zones(game, gone))
                self.assertEqual(["battlefield"] * 4, self._zones(game, zero, bear, solid, shroud))
                self._choose(game, parity)
                matching, remaining = ((solid, shroud), (zero, bear)) if index == 0 else ((zero, bear), (solid, shroud))
                self.assertEqual(["exile"] * 2, self._zones(game, *matching))
                self.assertEqual(["battlefield"] * 4, self._zones(game, *remaining, rock, hidden))
                self.assertEqual(["hand", "graveyard"], self._zones(game, gone, spell))
                self.assertFalse(any(row.code == "effect.permanent.destroy_set" for row in game.state.events))
                self.replay(game, load=True)

    def test_copy_token_x_and_creature_land(self):
        game, spell = self._game(7462130)
        land = self.add(game.engine, "Mutavault")
        model = self.add(game.engine, "Llanowar Elves", seat="B")
        copy_ref, = game.engine.create_token("C", name="Llanowar Elves", copy_of=model.ref)
        copied = next(c for c in game.state.cards.values() if c.ref == copy_ref)
        alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        serpent = self.add(game.engine, "Stonecoil Serpent", zone="hand")
        scenario.prepare_checkpoint(self, game, spell, alarm, serpent, land, mana={"C": 8, "B": 1, "W": 1})
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", alarm)["id"], "pay": "manual", "payment": {"W": 1, "C": 1},
        })
        self.assertIsNone(self.resolve(game))
        soldiers = [c for c in game.state.cards.values() if c.is_token and c.controller == "A" and c.zone == "battlefield"]
        self.assertEqual(2, len(soldiers))
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", serpent)["id"], "x": 3,
            "pay": "manual", "payment": {"C": 3},
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[serpent.object_id].counters["+1/+1"])
        animation, = [a for a in game.engine._activated_abilities(land) if a.cost_text == "{1}"]
        self.priority(game, "A")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": f"activate:{land.ref}:{animation.ability_id}", "pay": "manual", "payment": {"C": 1},
        })
        self.assertIsNone(self.resolve(game))
        self.assertIn("creature", game.engine._effective_type_parts(game.state.cards[land.object_id])[0])
        self._cast(game, spell)
        self._prompt(game)
        self._choose(game, "even")
        self.assertEqual(["exile", "exile"], self._zones(game, land, serpent))
        self.assertEqual(["battlefield", "battlefield"], self._zones(game, copied, model))
        self.assertEqual(["outside", "outside"], self._zones(game, *soldiers))
        self.replay(game, load=True)

    def test_simultaneous_opposing_exile_and_replacement(self):
        from quorune.semantic_choices.apnap_composition import APNAP_PHYSICAL_ORDER_FIELD, ApnapCompositionOrder

        game, spell = self._game(7462140)
        first = self.add(game.engine, "Aven Riftwatcher", ref="active-watcher")
        second = self.add(game.engine, "Aven Riftwatcher", seat="C", ref="other-watcher")
        borrowed = self.add(game.engine, "Llanowar Elves", seat="B", ref="borrowed")
        game.engine.change_control(borrowed.object_id, "D", reason="Owner and controller differ")
        scenario.prepare_checkpoint(self, game, spell, first, second, mana={"C": 3, "B": 1})
        self._cast(game, spell)
        self._prompt(game)
        self._choose(game, "odd")
        self.assertEqual(["exile"] * 3, self._zones(game, first, second, borrowed))
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["exile"])
        self.assertEqual(["graveyard"], self._zones(game, spell))
        self.assertEqual(["A", "C"], [item.controller for item in game.state.stack])
        self.assertEqual([40, 40], [game.state.players[s].life for s in "AC"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([42, 42], [game.state.players[s].life for s in "AC"])
        self.replay(game, load=True)

        # A merged creature and its ordinary neighbor must depart together.
        game, spell = self._game(7462141)
        root = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Walking Corpse", seat="B")
        mutant = self.add(game.engine, "Sea-Dasher Octopus", zone="hand")
        scenario.prepare_checkpoint(self, game, spell, mutant, mana={"C": 4, "B": 1, "U": 1})
        offer = self.action(game, "A", mutant)
        option, = [row["id"] for row in offer["cost_options"] if row["id"].startswith("mutate")]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "cost_option": option, "targets": [root.ref], "pay": "manual",
            "payment": {"C": 1, "U": 1},
        })
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._choose(game, "bottom")
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(game.state.cards[root.object_id].permanent_composition)
        self._cast(game, spell)
        self._prompt(game)
        self._choose(game, "even")
        pending = game.state.pending_decision
        self.assertEqual(("permanent.composition_order", ["A"]), (pending.kind, pending.actors))
        frame = ApnapCompositionOrder.from_dict(pending.continuation[APNAP_PHYSICAL_ORDER_FIELD])
        self.assertEqual("exile", frame.continuation.effect["destination"])
        self.assertCountEqual([root.ref, other.ref], frame.continuation.effect["object_refs"])
        self.assertEqual(["battlefield", "battlefield"], self._zones(game, root, other))
        refs = [row["id"] for row in pending.payload_by_actor["A"]["cards"]]
        self.assertIn(mutant.ref, refs)
        self.assertIn(root.ref, refs)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        command = {"action_id": "order", "cards": list(reversed(refs))}
        self._reject(game, "B", command)
        self._reject(game, "A", {"action_id": "order", "cards": [root.ref, root.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile"] * 3, self._zones(game, root, other, mutant))
        self.assertEqual(1, sum(e.code == "composition.departure" for e in game.state.events))
        self.replay(game, load=True)

        # Commander choice follows exile and does not replace the original move.
        game, spell = self._game(7462142)
        commander, = [c for c in game.state.cards.values() if c.is_commander and c.owner == "A"]
        rival = self.add(game.engine, "Darksteel Myr", seat="D")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "W": 1, "B": 1})
        self.cast_for(game, "A", commander, reserve={"C": 3, "B": 1})
        self.assertIsNone(self.resolve(game))
        self._cast(game, spell)
        self._prompt(game)
        self._choose(game, "odd")
        self.assertEqual("state.commander_zone", self.resolve(game).kind)
        self.assertEqual(["graveyard", "exile", "exile"], self._zones(game, spell, commander, rival))
        game = self.replay(game, load=True)
        command = {"action_id": "command", "choice": "command"}
        self._reject(game, "C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(["command", "exile"], self._zones(game, commander, rival))
        self.replay(game, load=True)

    def test_stale_or_foreign_choice_atomicity_and_replay(self):
        from dataclasses import replace
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_choices.model import SemanticChoiceError

        game, spell = self._game(7462150)
        victim = self.add(game.engine, "Grizzly Bears", seat="C")
        private = self.add(game.engine, "Hill Giant", seat="D", zone="hand", ref="private-hand-identity")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "B": 1})
        self._cast(game, spell)
        self._prompt(game)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "choice": "even"}
        self._reject(game, "B", command)
        for bad in ({}, {"choice": True}, {"choice": "both"}, {"choice": ["even", "odd"]},
                    {"choice": "even", "objects": [victim.ref]}):
            with self.subTest(invalid=bad):
                self._reject(game, "A", {"action_id": "choose", **bad})
        handler, pending = default_semantic_choice_registry().decode_continuation(game.state.pending_decision.continuation)
        query = game.engine._semantic_choice_query("A", effect=pending.effect, stack_item=game.state.stack[-1])
        before = authoritative_state_hash(game.state)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(replace(pending, effect={**pending.effect, "creatures": []}), {"choice": "even"}, query)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(replace(pending, stack_ref="stale"), {"choice": "even"}, query)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._choose(game, "even")
        self.assertEqual(["graveyard", "exile", "hand"], self._zones(game, spell, victim, private))
        self._reject(game, "A", command)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_source_dependencies_and_executor_omission(self):
        from dataclasses import replace
        from quorune.card_programs.binding import (
            bind_semantic_program_runtime, deck_component_binding_snapshot, semantic_program_execution_provenance,
        )
        from quorune.card_programs.runtime_requirements import deck_requirement_snapshot
        from quorune.rules import creature_parity_exile as owner
        from quorune.semantic_choices.apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
        from quorune.semantic_choices.defaults import default_semantic_choice_registry

        record = self.db.by_oracle_id(self.oracle_id)
        report, registry = register_card(self.db, self.registry, record.name)
        program, = registry.programs_for_oracle(self.oracle_id)

        def strict(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry, profile=PROFILE)["strict"]

        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        self.assertTrue(owner.closed(program))
        self.assertTrue(strict(program))
        self.assertEqual([owner.instruction()], list(program.effects))
        self.assertEqual(set(owner.DEPENDENCIES), set(program.capability_dependencies))
        for dep in owner.DEPENDENCIES:
            with self.subTest(withheld=dep):
                self.assert_shared_capability_required(self.oracle_id, dep)
                remaining = [x for x in program.capability_dependencies if x != dep]
                changed = replace(program, capability_dependencies=remaining,
                                  capability_closure=self.registry.closure(remaining, profile=PROFILE).to_dict())
                self.assertFalse(owner.closed(changed))
                self.assertFalse(strict(changed))
        for value in (True, "1", 1.0, 2):
            with self.assertRaises(ValueError):
                owner.payload_dependencies({**owner.instruction(), "schema_version": value})
        for invalid in ({"choice": "even"}, {"objects": []}, {"player": "B"}, {"filter": {}}, {"optional": True}):
            with self.assertRaises(ValueError):
                owner.payload_dependencies({**owner.instruction(), **invalid})
        # A matching key and provenance cannot authorize an empty, padded or extra face segment.
        for face in ("", "  ", " extra ", "other:segment"):
            with self.subTest(face=face):
                ability_id = f"spell:{face}"
                altered = replace(program, ability_id=ability_id, key=f"{program.oracle_id}:{ability_id}",
                                  provenance={**program.provenance, "face_id": face})
                self.assertFalse(owner.closed(altered))
                self.assertFalse(strict(altered))
        for altered in (replace(program, effects=[]), replace(program, effects=[{**owner.instruction(), "choice": "odd"}]),
                        replace(program, target_schema={"count": 1}), replace(program, event="permanent.enter"),
                        replace(program, key="foreign"), replace(program, destination="exile"),
                        replace(program, provenance={**program.provenance, "template_id": "foreign"})):
            self.assertFalse(owner.closed(altered))
            self.assertFalse(strict(altered))
        for old, new in (("odd or even", "even"), ("each creature", "each permanent"),
                         ("Exile", "Destroy"), ("each creature", "target creature")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotIn(owner.TEMPLATE, [n.template_id for f in ir.faces for n in f.nodes])
        def fingerprint():
            return semantic_program_execution_provenance(
                program, None, capability_registry=self.registry, profile=PROFILE,
            )["runtime_binding_fingerprint"]

        choices = default_semantic_choice_registry()
        with deck_component_binding_snapshot(), deck_requirement_snapshot():
            warm = fingerprint()
            self.assertEqual(warm, bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile=PROFILE,
            )["fingerprint"])
            for key in (owner.OPERATION, APNAP_OBJECT_COMMIT_OPERATION):
                with self.subTest(withdrawn_operation=key):
                    smaller = {k: v for k, v in choices._by_operation.items() if k != key}
                    self.assertEqual(len(choices._by_operation) - 1, len(smaller))
                    with patch.object(choices, "_by_operation", smaller):
                        self.assertFalse(owner.closed(program))
                        self.assertFalse(strict(program))
                        denied = bind_semantic_program_runtime(
                            program, capability_registry=self.registry, profile=PROFILE,
                        )
                        self.assertTrue(any(b.startswith("runtime_creature_parity_exile:invalid:")
                                            for b in denied["blockers"]), denied["blockers"])
                        self.assertNotEqual(warm, fingerprint())
                        self.assertEqual(denied["fingerprint"], fingerprint())
                    self.assertTrue(owner.closed(program))
                    self.assertTrue(strict(program))
                    self.assertEqual(warm, fingerprint())

        def observe(omit):
            game, spell = self._game(7462160)
            bear = self.add(game.engine, "Grizzly Bears", seat="B")
            elf = self.add(game.engine, "Llanowar Elves", seat="D")
            scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "B": 1})
            self._cast(game, spell)
            self._prompt(game)
            if omit:
                with patch.object(owner, "matching_refs", return_value=()) as missing:
                    self._choose(game, "even")
                    missing.assert_called_once()
            else:
                self._choose(game, "even")
            self.assertFalse(game.state.stack)
            self.assertEqual(["graveyard", "battlefield"], self._zones(game, spell, elf))
            return game.state.cards[bear.object_id].zone

        self.assertEqual(["exile", "battlefield", "exile"], [observe(omit) for omit in (False, True, False)])


if __name__ == "__main__":
    unittest.main()
