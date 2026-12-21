"""Pinned library-to-battlefield partition and entry transaction contracts."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.rules.library_selection import LibrarySelectionArrangement,LibrarySelectionObjectIdentity


class LandCountLibraryNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database, read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        database = folder / "land-count-library.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        selections = {
            "pinned-ci-backfill-part-02-cards.json": {"The Sword of Kahless"},
            "spacecraft-flight-cards.json": {"Oreskos Swiftclaw"},
            "klingon-equipment.json": {"Battle-Scarred Survivalist"},
            "precons-finish-cards.json": {"Aethermage's Touch"},
            "battlefield-library-selection-cards.json": {"Loot, Exuberant Explorer", "Kinnan, Bonder Prodigy"},
            "graveyard-exile-replacement-cards.json": {"Murder", "Forest", "Island", "Grizzly Bears", "Isamaru, Hound of Konda", "Plains"},
            "bounded-hand-cast-cards.json": {"Hill Giant", "Sol Ring", "Stonecoil Serpent"},
            "entry-copy-cards.json": {"Mirror Image"},
            "land-play-trigger-cards.json": {"Exploration"},
            "additional-conditional-modifier-cards.json": {"Dryad Arbor"},
            "any-number-sacrifice-resolution-cards.json": {"Ornithopter"},
            "tap-for-mana-production-multipliers-cards.json": {"Blood Pet"},
        }
        paths = []
        for filename, names in selections.items():
            payload = read_card_fixture(fixtures / filename)
            payload["cards"] = [card for card in payload["cards"] if card["name"] in names]
            assert {card["name"] for card in payload["cards"]} == names
            ids = {card["oracle_id"] for card in payload["cards"]}
            payload["rulings"] = [ruling for ruling in payload.get("rulings", ()) if ruling["oracle_id"] in ids]
            path = folder / filename
            path.write_text(json.dumps(payload), encoding="utf-8")
            paths.append(path)
        build_fixture_database(paths, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Land-count library choice", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_sword_reequip_charges_each_activation_and_moves_grant(self):
        game = self.session(70302168)
        equipment = self.add(game.engine, "The Sword of Kahless", zone="hand", ref="sword")
        first, second = [
            self.add(game.engine, "Grizzly Bears", ref=ref) for ref in ("first", "second")
        ]
        self.prepare(game, mana={"C": 8})
        self.checkpoint(game)
        self.cast(game, "A", equipment)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.state.players["A"].mana_pool["C"])
        for target, other, remaining in ((first, second, 2), (second, first, 0)):
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            equip, = (action for action in actions if action["id"].startswith("activate:" + equipment.ref + ":"))
            result = game.act("pilot:A", {"action_id": equip["id"], "targets": [target.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(remaining, game.state.players["A"].mana_pool.get("C", 0))
            self.assertIsNone(self.resolve(game))
            for card, expected in ((target, 4), (other, 2)):
                self.assertEqual((expected, expected), tuple(
                    game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness")
                ))
        self.replay(game, load=True)

    def test_sword_private_selection_after_cast_equip_and_attack(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        name = "The Sword of Kahless"
        row, = semantic_preflight(self.db, DeckDefinition("Sword", [DeckEntry(name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        for index, pick in enumerate((0, 1, None)):
            with self.subTest(pick=pick):
                game = self.session(70302161 + index)
                equipment = self.add(game.engine, name, zone="hand", ref="sword")
                creature = self.add(game.engine, "Grizzly Bears", ref="attacker")
                creature.acquired_control_turn_count = -1
                names = ("Battle-Scarred Survivalist", "Oreskos Swiftclaw", "Grizzly Bears", "Island", "Sol Ring",
                         "Oreskos Swiftclaw")
                cards = [self.add(game.engine, card, zone="library", ref=f"private-{i}") for i, card in enumerate(names)]
                for card in cards:
                    card.known_to = []
                    card.revealed_to = []
                game.state.players["A"].zones["library"][-6:] = [card.object_id for card in reversed(cards)]
                self.assert_closed(game, equipment)
                self.prepare(game, mana={"C": 6})
                self.checkpoint(game)
                self.cast(game, "A", equipment)
                self.assertIsNone(self.resolve(game))
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                equip, = (action for action in actions if action["id"].startswith("activate:" + equipment.ref + ":"))
                result = game.act("pilot:A", {"action_id": equip["id"], "targets": [creature.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((4, 4), tuple(game.engine._numeric_stat(creature.object_id, key)
                                               for key in ("power", "toughness")))
                self.attack(game, [(creature, "B")])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                action, = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                self.assertEqual({cards[0].ref, cards[1].ref}, set(action["choice_schema"]["legal_refs"]))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(viewer, full=True))
                    for card in cards:
                        self.assertNotIn(card.ref, packet)
                before = authoritative_state_hash(game.state)
                for seat, selection in (("B", [0]), ("A", [2]), ("A", [5]), ("A", [0, 1])):
                    self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose",
                                                                "cards": [cards[i].ref for i in selection]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": [] if pick is None else [cards[pick].ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                library = game.state.players["A"].zones["library"]
                self.assertEqual(cards[5].object_id, library[-1])
                bottom = [card.object_id for i, card in enumerate(cards[:5]) if i != pick]
                self.assertCountEqual(bottom, library[:len(bottom)])
                if pick is not None:
                    self.assertEqual("battlefield", game.state.cards[cards[pick].object_id].zone)
                self.replay(game, load=True)

    def test_revealed_return_binding_and_withdrawal(self):
        from common import ROOT
        from quorune.oracle_ir import compile_oracle_card
        from quorune.library_battlefield_model import RETURN_ENTRY, validate_entry_trigger
        from quorune.rules.capabilities import CapabilityRegistry

        record = self.db.lookup("Aethermage's Touch", fuzzy=False)
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        outer, child = ir.faces[0].nodes
        self.assertIn(RETURN_ENTRY, outer.capability_dependencies)
        self.assertEqual("granted_triggered_ability", child.kind)
        self.assertEqual(({"op": "bounce", "card": "$source.zone_object"},),
                         tuple(child.effects))
        self.assertEqual("step.begin", validate_entry_trigger(outer.effects[0]).event)
        for old, new in (("your end step", "the next end step"), ("owner's", "controller's"),
                         ("any order", "a random order"), ("a creature", "an artifact")):
            altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(altered, **opts).material_residuals)
        with self.assertRaises(ValueError):
            validate_entry_trigger({**outer.effects[0], "maximum": 2})
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == RETURN_ENTRY).update(
            status="blocked", blockers=["Entry grant withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        opts["capability_registry"] = withdrawn
        self.assertTrue(compile_oracle_card(record, **opts).material_residuals)

    def test_revealed_return_choice_rollback_end_step_replay(self):
        from quorune.engine import TURN_STEPS

        for accept in (True, False):
            game = self.session(577017093 + int(accept))
            cards = self.library(game, ("Hill Giant", "Island", "Forest", "Plains"), prefix="RETURN")
            spell = self.add(game.engine, "Aethermage's Touch", zone="hand")
            self.prepare(game, mana={"C": 2, "W": 1, "U": 1})
            self.checkpoint(game)
            self.cast(game, "A", spell)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                view = json.dumps(game.packet(viewer, full=True))
                self.assertIn("Seat A revealed Hill Giant, Island, Forest, Plains.", view)
                for card in cards:
                    if viewer == "spectator":
                        self.assertNotIn(card.ref, view)
                    else:
                        self.assertIn(card.ref, view)
            game = self.replay(game, load=True)
            refs = [card.ref for card in cards]
            self.reject_pick(game, "A", {"battlefield": [refs[1]], "bottom": refs[:1] + refs[2:]})
            take = int(accept)
            choice = {"battlefield": refs[:take], "bottom": refs[take:]}
            self.reject_pick(game, "B", choice)
            result = game.act("pilot:A", {"action_id": "choose", "cards": choice})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            game = self.replay(game, load=True)
            self.assertEqual([c.object_id for c in cards[take:]], game.state.players["A"].zones["library"])
            if accept:
                self.assertEqual("battlefield", game.state.cards[cards[0].object_id].zone)
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
                game.engine._enter_step()
                game.engine.pump()
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[cards[0].object_id].zone)

    def test_loot_strictly_binds_both_abilities_and_the_closed_resolution_shape(self):
        from unittest.mock import patch
        from common import ROOT
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.library_battlefield_model import LAND_COUNT_CREATURE_ENTRY_CAPABILITY, land_count_creature_entry_effect
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("Loot, Exuberant Explorer", fuzzy=False)
        profile = "commander_review"
        binding_options = {"capability_registry": self.registry, "capability_profile": profile}
        ir = compile_oracle_card(record, **binding_options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        permission, activation = face.nodes
        self.assertEqual(record.oracle_text.splitlines(), [permission.text, activation.text])
        self.assertEqual("activate", activation.event)
        self.assertEqual((land_count_creature_entry_effect(),), activation.effects)
        self.assertIn(LAND_COUNT_CREATURE_ENTRY_CAPABILITY, activation.capability_dependencies)
        for builtin_packs in (False, True):
            program = compile_best_available_card_program(
                self.db, record, semantic_registry=SemanticRegistry(include_builtin_packs=builtin_packs), **binding_options,
            )
            bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        for text in (
            record.oracle_text.replace("Look at the top six", "Reveal the top six"),
            record.oracle_text.replace("lands you control", "lands your opponents control"),
            record.oracle_text.replace("a creature card", "an artifact card"),
            record.oracle_text.replace("a random order", "any order"),
        ):
            with self.subTest(text=text):
                self.assertTrue(compile_oracle_card(replace(record, oracle_text=text), **binding_options).material_residuals)
        with patch("quorune.compiler.library_battlefield_templates._LAND_COUNT_CREATURE") as generic:
            generic.fullmatch.return_value = None
            self.assertTrue(compile_oracle_card(record, **binding_options).material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == LAND_COUNT_CREATURE_ENTRY_CAPABILITY)
        capability.update(status="blocked", blockers=["Scoped land-count reveal withdrawal witness"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertTrue(compile_oracle_card(record, capability_registry=withdrawn, capability_profile=profile).material_residuals)

    def library(self, game, names, *, prefix):
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "outside", log=False)
        cards = [self.add(game.engine, names[index], zone="library", ref=f"{prefix}-{index}")
                 for index in reversed(range(len(names)))]
        for card in cards:
            card.known_to = []
            card.revealed_to = []
        return tuple(reversed(cards))

    def activate_battlefield_selection(self, game, source):
        self.priority(game, "A")
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in legal if row["id"].startswith("activate:" + source.ref + ":")]
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return game.state.stack[-1].ref

    def assert_hidden(self, game, cards):
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = json.dumps(game.packet(viewer, full=True))
            for card in cards:
                self.assertNotIn(card.ref, view)

    def reject_pick(self, game, seat, cards):
        before = authoritative_state_hash(game.state)
        size = len(game.commands)
        result = game.act("pilot:" + seat, {"action_id": "choose", "cards": cards})
        self.assertFalse(result.ok)
        self.assertEqual((before, size), (authoritative_state_hash(game.state), len(game.commands)))

    def bottom(self, game, stack_ref, cards):
        ids = sorted(card.object_id for card in cards)
        entropy = Random(f"{game.state.config.seed}|{stack_ref}|private-battlefield-selection-remainder|A")
        return entropy.sample(ids, len(ids))

    def test_kinnan_whole_card_binds_explicit_version_and_bounded_excluded_subtype(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.triggered_mana_model import FIXED_TRIGGERED_MANA_FIELD, FixedTriggeredManaSpec

        card = self.db.lookup("Kinnan, Bonder Prodigy", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        mana, selection = ir.faces[0].nodes
        descriptor = mana.event_condition[FIXED_TRIGGERED_MANA_FIELD]
        self.assertEqual({"schema_version": 4, "scope": "controller", "subject": "nonland",
                          "produced_color": None, "output": {"kind": "produced_type", "amount": 1}}, descriptor)
        self.assertEqual(descriptor, FixedTriggeredManaSpec.from_dict(descriptor).to_dict())
        effect, = selection.effects
        query, = effect["predicate_groups"][0]
        self.assertEqual((["creature"], ["human"]), (query["types_any"], query["excluded_subtypes"]))
        for invalid in ({"schema_version": 2}, {"scope": "any"}, {"subject": "land"}, {"produced_color": "G"},
                        {"output": {"kind": "any_color", "amount": 1}}, {"basic_only": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                FixedTriggeredManaSpec.from_dict({**descriptor, **invalid})
        for original, replacement in (("you tap", "an opponent taps"), ("non-Human", "non-NonexistentSubtype")):
            with self.subTest(replacement=replacement):
                altered = replace(card, oracle_text=card.oracle_text.replace(original, replacement))
                self.assertTrue(compile_oracle_card(altered, **options).material_residuals)

    def test_kinnan_real_mana_action_excludes_lands_and_opponents_and_funds_private_selection(self):
        game = self.session(577_019_001)
        kinnan = self.add(game.engine, "Kinnan, Bonder Prodigy")
        own_ring = self.add(game.engine, "Sol Ring", ref="kinnan-own-ring")
        foreign_ring = self.add(game.engine, "Sol Ring", seat="B", ref="kinnan-foreign-ring")
        pet = self.add(game.engine, "Blood Pet")
        arbor = self.add(game.engine, "Dryad Arbor")
        arbor.acquired_control_turn_count = -1
        human, giant, land, spell, artifact_creature, unseen = self.library(
            game, ("Kinnan, Bonder Prodigy", "Hill Giant", "Island", "Murder", "Ornithopter", "Forest"),
            prefix="KINNAN-PRIVATE",
        )
        self.assert_closed(game, kinnan)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 2, "U": 1})
        self.checkpoint(game)

        for seat, mana_source in (("A", own_ring), ("A", arbor), ("A", pet), ("B", foreign_ring)):
            self.priority(game, seat)
            actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (row for row in actions if row["id"].startswith(f"activate:{mana_source.ref}:"))
            result = game.act("pilot:" + seat, {"action_id": action["id"]})
            self.assertTrue(result.ok, result.summary)
            self.assertFalse(game.state.stack)
        self.assertEqual((5, 1), tuple(game.state.players["A"].mana_pool[symbol] for symbol in "CG"))
        self.assertEqual(1, game.state.players["A"].mana_pool["B"])
        self.assertEqual(2, game.state.players["B"].mana_pool["C"])
        bonus, = (row for row in game.state.events if row.code == "mana.triggered")
        self.assertEqual((kinnan.ref, own_ring.ref, {"C": 1}),
                         (bonus.details["source"], bonus.details["producer"], bonus.details["bundle"]))

        game = self.replay(game, load=True)
        self.activate_battlefield_selection(game, kinnan)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        actor = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({giant.ref, artifact_creature.ref}, set(actor["legal_actions"][0]["choice_schema"]["legal_refs"]))
        self.assert_hidden(game, (human, giant, land, spell, artifact_creature, unseen))
        self.reject_pick(game, "B", [giant.ref])
        self.reject_pick(game, "A", [human.ref])
        accepted = game.act("pilot:A", {"action_id": "choose", "cards": [giant.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[giant.object_id].zone)
        library = game.state.players["A"].zones["library"]
        self.assertEqual(unseen.object_id, library[-1])
        self.assertCountEqual((human.object_id, land.object_id, spell.object_id, artifact_creature.object_id), library[:-1])
        self.assert_hidden(game, (human, land, spell, artifact_creature, unseen))
        self.replay(game, load=True)

    def test_loot_uses_resolution_lands_and_reveals_only_the_selected_creature_before_entry(self):
        game = self.session(577_017_001)
        prefix = self.library(game, ("Hill Giant", "Mirror Image", "Stonecoil Serpent", "Island", "Murder",
                                     "Ornithopter", "Forest"), prefix="LOOT-PRIVATE")
        over_limit, image, variable, _, _, _, unseen = prefix
        loot = self.add(game.engine, "Loot, Exuberant Explorer")
        loot.acquired_control_turn_count = -1
        self.add(game.engine, "Exploration")
        bears = self.add(game.engine, "Grizzly Bears", ref="visible-copy-source")
        for index in range(3):
            self.add(game.engine, "Forest", ref=f"loot-forest-{index}")
        arbor = self.add(game.engine, "Dryad Arbor")
        kill = self.add(game.engine, "Murder", seat="B", zone="hand", ref="arbor-response")
        lands = [self.add(game.engine, "Plains", zone="hand", ref=f"extra-land-{index}") for index in range(4)]
        self.assert_closed(game, loot)
        self.assert_closed(game, kill)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.prepare(game, mana={"C": 4, "G": 2})
        self.checkpoint(game)

        stack_ref = self.activate_battlefield_selection(game, loot)
        self.cast(game, "B", kill, [arbor.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[arbor.object_id].zone)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        actor_decision = game.packet("pilot:A", full=True)["decision"]
        ctx = actor_decision["ctx"]
        self.assertEqual([card.ref for card in prefix[:-1]], [row["id"] for row in ctx["objects"]])
        legal_refs = ctx["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual({image.ref, variable.ref, prefix[5].ref}, set(legal_refs))
        self.assert_hidden(game, prefix)
        before_library = tuple(game.state.players["A"].zones["library"])
        self.reject_pick(game, "B", [image.ref])
        self.reject_pick(game, "A", [over_limit.ref])
        self.reject_pick(game, "A", {"battlefield": [image.ref], "bottom": [card.ref for card in prefix[:-1] if card is not image]})
        self.assertEqual(before_library, tuple(game.state.players["A"].zones["library"]))
        self.assertFalse(GetawayBarrelNativeTests.events(game, "library.reveal"))

        game = self.replay(game, load=True)
        selected = game.act("pilot:A", {"action_id": "choose", "cards": [image.ref]})
        self.assertTrue(selected.ok, selected.summary)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual(before_library, tuple(game.state.players["A"].zones["library"]))
        reveal, = GetawayBarrelNativeTests.events(game, "library.reveal")
        self.assertEqual([image.ref], [card["ref"] for card in reveal.details["cards"]])
        self.assertIn(image.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.assert_hidden(game, tuple(card for card in prefix if card is not image))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice = next(row["id"] for row in options if bears.ref in row["id"] and not row["id"].startswith("decline:"))
        result = game.act("pilot:A", {"action_id": "choose", "replacement": choice})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(GetawayBarrelNativeTests.events(game, "library.reveal")))
        self.assertEqual("battlefield", game.state.cards[image.object_id].zone)
        self.assertEqual("Grizzly Bears", game.engine.display_name(image.object_id))
        expected = self.bottom(game, stack_ref, tuple(card for card in prefix[:-1] if card is not image))
        self.assertEqual([*expected, unseen.object_id], game.state.players["A"].zones["library"])
        self.assert_hidden(game, tuple(card for card in prefix if card is not image))

        for land in lands[:3]:
            self.priority(game, "A")
            result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
            self.assertTrue(result.ok, result.summary)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "play-land:" + lands[-1].ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_loot_decline_randomizes_the_entire_short_window_without_a_public_reveal(self):
        game = self.session(577_017_002)
        prefix = self.library(game, ("Hill Giant", "Ornithopter", "Island"), prefix="DECLINED-LOOT")
        loot = self.add(game.engine, "Loot, Exuberant Explorer")
        loot.acquired_control_turn_count = -1
        self.prepare(game, mana={"C": 4, "G": 2})
        self.checkpoint(game)
        stack_ref = self.activate_battlefield_selection(game, loot)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assert_hidden(game, prefix)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(self.bottom(game, stack_ref, prefix), game.state.players["A"].zones["library"])
        self.assertFalse(GetawayBarrelNativeTests.events(game, "library.reveal"))
        self.assert_hidden(game, prefix)
        self.replay(game, load=True)


class BattlefieldLibraryArrangementTests(unittest.TestCase):
    def arrangement(self,**changes):
        values=dict(looked=(LibrarySelectionObjectIdentity('one','one@0','P1'),
            LibrarySelectionObjectIdentity('two','two@0','P2')),
            selected_refs=('P1',),remainder_refs=('P2',),remainder_destination='library_bottom',
            remainder_order='chosen',selected_destination='battlefield',entry_tapped=True)
        return LibrarySelectionArrangement(**{**values,**changes})

    def test_battlefield_arrangement_pins_entry_status_and_complete_partition(self):
        arrangement=self.arrangement()
        self.assertEqual(('battlefield',True,('P1',),('P2',)),
            (arrangement.selected_destination,arrangement.entry_tapped,arrangement.selected_refs,arrangement.remainder_refs))
        with self.assertRaises(ValueError):self.arrangement(remainder_refs=())
        with self.assertRaises(ValueError):self.arrangement(remainder_refs=('P1','P2'))
        with self.assertRaises(ValueError):self.arrangement(entry_tapped=1)

    def test_old_hand_and_top_forms_do_not_acquire_entry_status(self):
        hand=self.arrangement(selected_destination='hand',entry_tapped=False)
        top=self.arrangement(selected_destination='library_top',entry_tapped=False,remainder_destination='exile')
        self.assertFalse(hand.entry_tapped);self.assertFalse(top.entry_tapped)
        for old in (hand,top):
            with self.assertRaises(ValueError):replace(old,entry_tapped=True)

    def test_replacement_identity_adds_entry_fields_only_to_the_new_destination(self):
        from quorune.semantic_runtime.intents import LibrarySelectionIntent
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity,validate_semantic_intent_identity
        for destination in ('hand','battlefield','library_top'):
            arrangement=self.arrangement(selected_destination=destination,entry_tapped=destination=='battlefield',
                remainder_destination='exile' if destination=='library_top' else 'library_bottom')
            intent=LibrarySelectionIntent('A','A',arrangement,'Library selection','STACK',False,False)
            kind,identity=semantic_intent_identity(intent)
            self.assertEqual(identity,validate_semantic_intent_identity(kind,identity))
            raw=identity['arrangement']
            if destination=='battlefield':self.assertIs(raw['entry_tapped'],True)
            else:self.assertNotIn('entry_tapped',raw)
            if destination=='hand':self.assertNotIn('selected_destination',raw)

    def test_entry_is_one_controller_bound_batch_before_bottom_order_changes(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from quorune.rules.library_battlefield_entry import commit_library_battlefield_selection
        looked=tuple(LibrarySelectionObjectIdentity(word,word+'@0','P'+str(index))
            for index,word in enumerate(('one','two','three'),1))
        arrangement=LibrarySelectionArrangement(looked,('P1','P2'),('P3',),'library_bottom','chosen','battlefield',True)
        library=['unseen','three','two','one'];original=list(library)
        cards={identity.ref:SimpleNamespace(object_id=identity.object_id,ref=identity.ref,zone='library') for identity in looked}
        host=SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(seed=1),event_sequence=3,
            players={'A':SimpleNamespace(zones={'library':library})}),_log=Mock())
        def move(changes,**options):
            self.assertEqual(original,library)
            self.assertEqual((('one','battlefield'),('two','battlefield')),changes)
            self.assertEqual({'one':'A','two':'A'},options['destination_controllers'])
            self.assertIs(options['tapped'],True)
            result=[]
            for object_id,_ in changes:
                library.remove(object_id)
                card=next(card for card in cards.values() if card.object_id==object_id)
                card.zone='battlefield';result.append(card)
            return result
        with patch('quorune.zone_transitions.ZoneTransitionOwner') as owner:
            owner.return_value.move_cards_simultaneously.side_effect=move
            result=commit_library_battlefield_selection(host,actor='A',player='A',arrangement=arrangement,
                cards=cards,reason='Library entry',source_stack_ref='STACK',looked_are_public=False,
                selected_are_public=False,replacement_selections=())
            owner.return_value.move_cards_simultaneously.assert_called_once()
        self.assertEqual(('P1','P2','P3'),result);self.assertEqual(['three','unseen'],library)
        self.assertEqual(['P1','P2'],host._log.call_args.args[3]['objects'])

    def test_pending_entry_preparation_does_not_order_the_hidden_remainder(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from quorune.rules.library_battlefield_entry import commit_library_battlefield_selection
        arrangement=self.arrangement();library=['unseen','two','one'];before=list(library)
        cards={identity.ref:SimpleNamespace(object_id=identity.object_id,ref=identity.ref,zone='library')
            for identity in arrangement.looked}
        host=SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(seed=1),event_sequence=3,
            players={'A':SimpleNamespace(zones={'library':library})}),_log=Mock())
        with patch('quorune.zone_transitions.ZoneTransitionOwner') as owner:
            owner.return_value.move_cards_simultaneously.side_effect=RuntimeError('pending-entry-witness')
            with self.assertRaisesRegex(RuntimeError,'pending-entry-witness'):
                commit_library_battlefield_selection(host,actor='A',player='A',arrangement=arrangement,
                    cards=cards,reason='Library entry',source_stack_ref='STACK',looked_are_public=False,
                    selected_are_public=False,replacement_selections=())
        self.assertEqual(before,library);host._log.assert_not_called()

    def test_diverted_random_entrant_is_excluded_from_the_remainder(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from quorune.rules.library_battlefield_entry import commit_library_battlefield_selection

        looked = tuple(LibrarySelectionObjectIdentity(f"card-{index}", f"card-{index}@0", f"P{index}")
                       for index in range(1, 4))
        arrangement = LibrarySelectionArrangement(looked, ("P2",), ("P1", "P3"),
                                                   "library_bottom", "random", "battlefield")
        library = ["unseen", "card-3", "card-2", "card-1"]
        cards = {identity.ref: SimpleNamespace(ref=identity.ref, object_id=identity.object_id, zone="library")
                 for identity in looked}
        host = SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(seed=4), event_sequence=10,
                               players={"A": SimpleNamespace(zones={"library": library})}), _log=Mock())

        def exile_instead(changes, **options):
            self.assertEqual((("card-2", "battlefield"),), changes)
            library.remove("card-2")
            cards["P2"].zone = "exile"
            return (cards["P2"],)

        with patch("quorune.zone_transitions.ZoneTransitionOwner") as owner:
            move = owner.return_value.move_cards_simultaneously
            move.side_effect = exile_instead
            commit_library_battlefield_selection(host, actor="A", player="A", arrangement=arrangement,
                cards=cards, reason="Public random creature entry", source_stack_ref="STACK", looked_are_public=True,
                selected_are_public=False, replacement_selections=())
            move.assert_called_once()
        self.assertEqual("exile", cards["P2"].zone)
        self.assertEqual({"card-1", "card-3"}, set(library[:-1]))
        self.assertEqual("unseen", library[-1])


class BattlefieldLibraryChoiceTests(unittest.TestCase):
    def effect(self):
        from quorune.object_predicate import ObjectQuerySpec
        return {'op':'fixed_library_selection','schema_version':3,'player':'A','look_count':3,
            'public_reveal':False,'selected_reveal':False,'selection_policy':'up_to_matching',
            'minimum':0,'maximum':2,'predicate_groups':[[ObjectQuerySpec(zones=('library',),types_any=('creature',)).to_dict()]],
            'remainder_destination':'library_bottom','remainder_order':'chosen',
            'selected_destination':'battlefield','entry_tapped':True,
            'mana_value_limit':{'schema_version':1,'maximum':3}}

    def context(self):
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult
        rows={ref:ObjectQueryResult(object_id=ref,logical_object_id=ref+'@0',ref=ref,printed_name=ref,
            owner='A',controller='A',zone='library',types=(kind,),mana_value=mana)
            for ref,kind,mana in (('P1','creature',3),('P2','creature',4),('P3','land',0))}
        return SimpleNamespace(actor='A',stack_controller='A',stack_label='Battlefield selection',stack_ref='STACK',
            query=SimpleNamespace(library_refs=lambda *args,**kwargs:tuple(rows),object=lambda ref,**kwargs:rows[ref]))

    def test_choice_keeps_complete_looked_set_but_only_three_mana_creature_is_eligible(self):
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler
        handler=FixedLibrarySelectionChoiceHandler();preparation=handler.prepare(self.effect(),self.context())
        effect=preparation.continuation_effect
        self.assertEqual([['P1']],[list(group) for group in effect['_eligible_groups']])
        self.assertEqual(3,len(effect['_looked_objects']))
        self.assertIn('battlefield',preparation.request.prompt)
        self.assertIn('battlefield',preparation.request.choice.partitions)
        self.assertNotIn('hand',preparation.request.choice.partitions)

    def test_completion_keeps_entry_metadata_and_rejects_over_limit_card(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler
        handler=FixedLibrarySelectionChoiceHandler();preparation=handler.prepare(self.effect(),self.context())
        continuation=SimpleNamespace(effect=preparation.continuation_effect,stack_ref='STACK')
        with self.assertRaises(ValueError):handler.complete(continuation,
            {'cards':{'battlefield':['P2'],'bottom':['P1','P3']}},self.context().query)
        completed=handler.complete(continuation,{'cards':{'battlefield':['P1'],'bottom':['P2','P3']}},self.context().query)
        arrangement=completed.intents[0].arrangement
        self.assertEqual('battlefield',arrangement.selected_destination);self.assertIs(arrangement.entry_tapped,True)

    def test_old_shapes_cannot_smuggle_entry_fields_and_aura_capable_predicates_remain_unowned(self):
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler
        from quorune.object_predicate import ObjectQuerySpec
        handler=FixedLibrarySelectionChoiceHandler()
        with self.assertRaises(ValueError):handler.prepare({**self.effect(),'schema_version':1},self.context())
        aura={**self.effect(),'predicate_groups':[[ObjectQuerySpec(zones=('library',),types_any=('enchantment',)).to_dict()]]}
        with self.assertRaises(ValueError):handler.prepare(aura,self.context())
        with self.assertRaises(ValueError):handler.prepare({**self.effect(),'entry_tapped':1},self.context())

    def test_compiler_and_dependency_withdrawal_preserve_new_shape_boundaries(self):
        import json
        from common import ROOT
        from dataclasses import replace
        from unittest.mock import patch
        from test_qualified_zone_event_queries import query_record
        from quorune.compiler.library_battlefield_templates import library_battlefield_selection_effect_template as compile
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry,load_default_capability_registry
        text=('Look at the top six cards of your library. Put up to two creature cards with mana value 3 or less '
            'from among them onto the battlefield. Put the rest on the bottom of your library in any order.')
        result=compile(text);self.assertIsNotNone(result)
        self.assertEqual((3,'battlefield',False),(result[1][0]['schema_version'],
            result[1][0]['selected_destination'],result[1][0]['entry_tapped']))
        self.assertEqual({'schema_version':1,'maximum':3},result[1][0]['mana_value_limit'])
        for changed in (text.replace('onto the battlefield','onto the battlefield tapped and attacking'),
                        text.replace('creature cards with mana value 3 or less','enchantment cards'),
                        text.replace('on the bottom of your library in any order','into your graveyard')):
            self.assertIsNone(compile(changed))
        source=replace(query_record(text),type_line='Instant',power=None,toughness=None)
        registry=load_default_capability_registry()
        ir=compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,[(row.kind,row.reason,row.blockers) for row in ir.material_residuals])
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for dependency in ('library.select.battlefield_controller','library.select.fixed_controller'):
            changed=deepcopy(raw);cap=next(row for row in changed['capabilities'] if row['id']==dependency)
            cap['status']='blocked';cap['blockers']=['Withdrawn for focused mutation']
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=CapabilityRegistry(changed),
                capability_profile='commander_review').status)
        with patch('quorune.compiler.library_battlefield_templates.library_battlefield_selection_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review').status)


    def test_random_revealed_entry_is_closed_and_refuses_player_selection(self):
        from types import SimpleNamespace
        from quorune.compiler.library_battlefield_templates import library_battlefield_selection_effect_template
        from quorune.library_battlefield_model import random_revealed_creature_entry_effect
        from quorune.rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities
        from quorune.semantic_choices.fixed_library_selection import FixedLibrarySelectionChoiceHandler

        text = ("Reveal the top thirteen cards of your library. Put a random creature card from among them "
                "onto the battlefield. Put the rest on the bottom of your library in a random order.")
        _, (effect,), schema, mechanics = library_battlefield_selection_effect_template(text)
        self.assertEqual(random_revealed_creature_entry_effect(13), effect)
        self.assertEqual({"library.select.fixed_controller", "library.select.battlefield_controller"},
            set(fixed_library_selection_node_capabilities(effects=(effect,), target_schema=schema, mechanic_ids=mechanics)))
        for changed in ({"public_reveal": False}, {"remainder_order": "chosen"}, {"look_count": True},
                        {"entry_tapped": True}, {"schema_version": 3}, {"minimum": False}, {"player": "B"}):
            with self.subTest(changed=changed):
                self.assertEqual((), fixed_library_selection_node_capabilities(
                    effects=({**effect, **changed},), target_schema=schema, mechanic_ids=mechanics))
        for variant in ("random land card", "up to one random creature card", "random enchantment card"):
            self.assertIsNone(library_battlefield_selection_effect_template(text.replace("a random creature card", variant)))
        handler = FixedLibrarySelectionChoiceHandler()
        with self.assertRaisesRegex(ValueError, "accepts no player selection"):
            handler.complete(SimpleNamespace(effect=effect), {"cards": ["P1"]}, self.context().query)
        context = self.context()
        context.query.choice_candidate_refs = lambda: ()
        with self.assertRaisesRegex(ValueError, "lost its selected eligible card"):
            handler.prepare(random_revealed_creature_entry_effect(3, player="A"), context)


class BattlefieldLibraryNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'library-entry.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/battlefield-library-selection-cards.json',ROOT/'tests/fixtures/entry-copy-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Library entry',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def closed(self,card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program=compile_best_available_card_program(self.db,self.db.by_oracle_id(card.oracle_id),semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def test_original_rejuvenator_puts_only_the_selected_land_in_tapped_and_keeps_remainder_private(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session=H.session(self,939001);engine=session.engine
        cards=tuple(H.add(self,engine,name,zone='library',ref='LOOK'+str(index)) for index,name in enumerate(
            ('Generic Bound Body','Generic Bound Growth','Generic Bound Plains','Mirror Image','Collected Company')))
        source=H.add(self,engine,'Elvish Rejuvenator',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'G':1,'C':2});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        self.assertNotIn('Mirror Image',str(session.packet('pilot:B',full=True)))
        session=H.replay(self,session,load=True);engine=session.engine
        before=authoritative_state_hash(engine.state)
        response={'action_id':'choose','cards':[cards[2].ref]}
        rejected=session.act('pilot:B',response)
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        accepted=session.act('pilot:A',response)
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        land=engine.state.cards[cards[2].object_id]
        self.assertEqual(('battlefield','A',True),(land.zone,land.controller,land.tapped))
        self.assertTrue(all(engine.state.cards[card.object_id].zone=='library' for card in cards if card.object_id!=land.object_id))
        self.assertNotIn('Mirror Image',str(session.packet('pilot:B',full=True)))
        H.replay(self,session,load=True)

    def test_original_company_short_library_and_stale_top_are_identity_bound(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        for index,stale in enumerate((False,True)):
            with self.subTest(stale=stale):
                session=H.session(self,939010+index);engine=session.engine
                for oid in tuple(engine.state.players['A'].zones['library']):
                    engine.move_card(oid,'outside',log=False)
                top=H.add(self,engine,'Generic Bound Body',zone='library',ref='SHORT_TOP')
                source=H.add(self,engine,'Collected Company',zone='hand');self.closed(source)
                action=H.ready(self,session,source,{'G':1,'C':3});H.checkpoint(self,session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
                session=H.replay(self,session,load=True);engine=session.engine
                if stale:
                    # Deliberate checkpoint corruption tests the pinned top;
                    # this is not part of the legal command replay.
                    engine.move_card(top.object_id,'graveyard',log=False)
                    before=authoritative_state_hash(engine.state)
                accepted=session.act('pilot:A',{'action_id':'choose',
                    'cards':{'battlefield':[top.ref],'bottom':[]}})
                if stale:
                    self.assertFalse(accepted.ok)
                    self.assertEqual(before,authoritative_state_hash(engine.state))
                    self.assertEqual('graveyard',engine.state.cards[top.object_id].zone)
                else:
                    self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
                    self.assertEqual('battlefield',engine.state.cards[top.object_id].zone)
                    H.replay(self,session,load=True)

    def test_original_company_retains_simultaneous_entry_and_pending_copy_replacement_before_bottom_order(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.record import authoritative_state_hash
        session=H.session(self,939002);engine=session.engine
        existing=H.add(self,engine,'Generic Bound Body',ref='EXISTING')
        names=('Mirror Image','Generic Bound Body','Silverback Elder','Generic Bound Plains','Generic Bound Growth','Elvish Rejuvenator')
        cards=tuple(H.add(self,engine,name,zone='library',ref='LOOK'+str(index)) for index,name in enumerate(names))
        self.assertGreater(self.db.by_oracle_id(cards[2].oracle_id).mana_value,3)
        source=H.add(self,engine,'Collected Company',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'G':1,'C':3});H.checkpoint(self,session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNotNone(H.resolve(self,session))
        before_library=list(engine.state.players['A'].zones['library'])
        before=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:A',{'action_id':'choose','cards':{'battlefield':[cards[2].ref],
            'bottom':[card.ref for card in cards if card.object_id!=cards[2].object_id]}})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        selected=(cards[0],cards[1]);remainder=cards[2:]
        accepted=session.act('pilot:A',{'action_id':'choose','cards':{'battlefield':[card.ref for card in selected],
            'bottom':[card.ref for card in remainder]}})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertEqual(before_library,engine.state.players['A'].zones['library'])
        self.assertTrue(all(engine.state.cards[card.object_id].zone=='library' for card in selected))
        session=H.replay(self,session,load=True);engine=session.engine
        options=session.packet('pilot:A',full=True)['decision']['ctx']['options']
        choice=next(row['id'] for row in options if existing.ref in row['id'] and not row['id'].startswith('decline:'))
        accepted=session.act('pilot:A',{'action_id':'choose','replacement':choice})
        self.assertTrue(accepted.ok,accepted.summary);H.resolve(self,session)
        entered=[engine.state.cards[card.object_id] for card in selected]
        self.assertTrue(all(card.zone=='battlefield' and card.controller=='A' for card in entered))
        self.assertEqual(entered[0].zone_timestamp,entered[1].zone_timestamp)
        self.assertEqual('Generic Bound Body',engine.display_name(entered[0].object_id))
        self.assertTrue(all(engine.state.cards[card.object_id].zone=='library' for card in remainder))
        H.replay(self,session,load=True)


class GetawayBarrelNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        database = os.environ.get("MTG_CARD_DB")
        if database is None:
            folder = Path(cls.temporary.name)
            fixtures = ROOT / "tests" / "fixtures"
            selections = {
                "battlefield-library-selection-cards.json": {"Getaway Barrel", "Silverback Elder"},
                "entry-copy-cards.json": {"Grizzly Bears", "Mirror Image", "Sol Ring"},
                "source-attack-alone-cards.json": {"Disenchant", "Isamaru, Hound of Konda", "Plains"},
                "attached-destruction-set-cards.json": {"Rest in Peace"},
                "creature-subtype-set-results-cards.json": {"Ornithopter"},
            }
            fixture_paths = []
            for filename, names in selections.items():
                payload = json.loads((fixtures / filename).read_bytes())
                payload["cards"] = [row for row in payload["cards"] if row["name"] in names]
                assert {row["name"] for row in payload["cards"]} == names
                ids = {row["oracle_id"] for row in payload["cards"]}
                payload["rulings"] = [row for row in payload.get("rulings", ()) if row["oracle_id"] in ids]
                path = folder / filename
                path.write_text(json.dumps(payload), encoding="utf-8")
                fixture_paths.append(path)
            database = folder / "getaway-barrel.sqlite3"
            build_fixture_database(fixture_paths, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Getaway Barrel", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, names, *, below=(), exile_instead=False, mirror=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "outside", log=False)
        unseen = tuple(self.add(game.engine, name, zone="library", ref=f"BARREL-UNREVEALED-{i}")
                       for i, name in enumerate(below))
        for index, card in enumerate(unseen):
            card.known_to = ["A"] if index == len(unseen) - 1 else []
            card.revealed_to = []
        prefix = [self.add(game.engine, names[index], zone="library", ref=f"BARREL-PREFIX-{index}")
                  for index in reversed(range(len(names)))]
        source = self.add(game.engine, "Getaway Barrel")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        extra = []
        if mirror:
            extra.append(self.add(game.engine, "Grizzly Bears", ref="BARREL-EXISTING-BEARS"))
        if exile_instead:
            extra.append(self.add(game.engine, "Rest in Peace", seat="B"))
        for card in (source, removal, *extra):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "B", removal, [source.ref])
        self.resolve_top(game)
        if exile_instead:
            self.assertFalse(game.state.stack)
        else:
            trigger, = game.state.stack
            self.assertEqual(("A", "triggered_ability", source.object_id, []),
                             (trigger.controller, trigger.kind, trigger.source_object_id, trigger.targets))
        return game, source, tuple(reversed(prefix)), unseen, extra

    @staticmethod
    def events(game, code):
        return [event for event in game.state.events if event.code == code]

    def test_actual_top_thirteen_are_public_and_random_selection_and_bottom_order_replay(self):
        names = ["Plains"] * 13
        for index, name in ((1, "Grizzly Bears"), (4, "Ornithopter"), (9, "Grizzly Bears")):
            names[index] = name
        seed = 939271
        game, source, prefix, below, _ = self.scene(seed, names, below=("Silverback Elder", "Sol Ring"))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([([], []), (["A"], [])],
            [(game.state.cards[card.object_id].known_to, game.state.cards[card.object_id].revealed_to)
             for card in below])
        trigger, = game.state.stack
        stack_ref = trigger.ref
        eligible = sorted([prefix[i] for i in (1, 4, 9)], key=lambda card: card.object_id)
        chosen, = Random(f"{seed}|{stack_ref}|random-revealed-library-creature|A").sample(eligible, 1)
        self.assertEqual("Ornithopter", chosen.printed_name)
        original_identity = chosen.logical_object_id
        self.assertIsNone(self.resolve(game))
        reveal, = self.events(game, "library.reveal")
        partition, = self.events(game, "library.selection")
        self.assertLess(reveal.event_id, partition.event_id)
        self.assertEqual([{"ref": card.ref, "name": card.printed_name} for card in prefix], reveal.details["cards"])
        self.assertEqual((13, 1, 12), tuple(partition.details[key]
            for key in ("looked_count", "selected_count", "remainder_count")))
        entered = game.state.cards[chosen.object_id]
        self.assertEqual(("battlefield", "A", False), (entered.zone, entered.controller, entered.tapped))
        self.assertNotEqual(original_identity, entered.logical_object_id)
        bottom = [card.object_id for card in prefix if card.object_id != chosen.object_id]
        rng = Random(f"{seed}|A|library-battlefield-selection|{partition.event_id - 1}|{stack_ref}")
        rng.shuffle(bottom)
        self.assertEqual(bottom + [card.object_id for card in below], game.state.players["A"].zones["library"])
        for oid in bottom:
            card = game.state.cards[oid]
            self.assertFalse(card.known_to)
            self.assertFalse(card.revealed_to)
        for seat in "ABCD":
            packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
            for card in below if seat != "A" else below[:1]:
                self.assertNotIn(card.ref, packet)
                self.assertNotIn(card.printed_name, packet)
            self.assertIn("Ornithopter", packet)
        self.assertEqual([below[1].ref],
            [row["id"] for row in game.packet("pilot:A", full=True)["state"]["players"]["A"]["known_top"]])
        self.assertFalse(self.events(game, "library.shuffle"))
        self.replay(game, load=True)

    def test_actual_replacement_pending_keeps_selected_identity_and_reveals_once_after_resume(self):
        game, _, prefix, _, extra = self.scene(939272, ("Plains", "Mirror Image", "Plains"), mirror=True)
        image = prefix[1]
        bears, = extra
        before = list(game.state.players["A"].zones["library"])
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(before, game.state.players["A"].zones["library"])
        self.assertEqual(1, len(self.events(game, "library.reveal")))
        self.assertFalse(self.events(game, "library.selection"))
        game = self.replay(game, load=True)
        rejected_hash = authoritative_state_hash(game.state)
        rejected = game.act("pilot:B", {"action_id": "choose", "replacement": "forged"})
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected_hash, authoritative_state_hash(game.state))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice = next(row["id"] for row in options if bears.ref in row["id"] and not row["id"].startswith("decline:"))
        accepted = game.act("pilot:A", {"action_id": "choose", "replacement": choice})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.events(game, "library.reveal")))
        self.assertEqual("battlefield", game.state.cards[image.object_id].zone)
        self.assertEqual("Grizzly Bears", game.engine.display_name(image.object_id))
        self.assertEqual({prefix[0].object_id, prefix[2].object_id}, set(game.state.players["A"].zones["library"]))
        self.replay(game, load=True)

    def test_actual_short_or_empty_prefix_and_exile_replacement(self):
        for seed, (names, exile_instead) in enumerate((
            (("Plains", "Sol Ring", "Plains"), False),
            ((), False),
            (("Ornithopter",), True),
            (("Ornithopter", "Plains"), False),
        ), 939273):
            with self.subTest(names=names, exile_instead=exile_instead):
                game, source, prefix, _, _ = self.scene(seed, names, exile_instead=exile_instead)
                before = tuple(game.state.players["A"].zones["library"])
                self.assertIsNone(self.resolve(game))
                if exile_instead or not names:
                    self.assertFalse(self.events(game, "library.reveal"))
                    self.assertFalse(self.events(game, "library.selection"))
                    self.assertEqual(before, tuple(game.state.players["A"].zones["library"]))
                else:
                    reveal, = self.events(game, "library.reveal")
                    partition, = self.events(game, "library.selection")
                    self.assertEqual([card.ref for card in prefix], [card["ref"] for card in reveal.details["cards"]])
                    entrant = next((card for card in prefix if card.printed_name == "Ornithopter"), None)
                    self.assertEqual(int(entrant is not None), partition.details["selected_count"])
                    if entrant:
                        self.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
                    self.assertEqual(set(before) - ({entrant.object_id} if entrant else set()),
                                     set(game.state.players["A"].zones["library"]))
                self.assertEqual("exile" if exile_instead else "graveyard", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)


class PrivateLookLandHandNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "private-look-land-hand.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "battlefield-library-selection-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Land or hand private look", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def _genesis(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Planar Genesis", zone="hand")
        self.assert_closed(game, source)
        return game, source

    def _cast_genesis(self, game, source):
        self.prepare(game, mana={"G": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        return self.resolve(game)

    def _check_look(self, game, cards, *, unseen):
        self.assertEqual(["pilot:A"], game.pending_principals())
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual([card.ref for card in reversed(cards)], [row["id"] for row in packet["ctx"]["objects"]])
        self.assertNotIn(unseen.ref, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            foreign = game.packet(principal, full=True)
            self.assertIsNone(foreign["decision"])
            self.assertTrue(all(card.ref not in json.dumps(foreign) for card in cards))

    def _select(self, game, cards, *, actor="A", ok=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, {"action_id": "choose", "cards": cards})
        self.assertEqual(ok, result.ok, result.summary)
        if not ok:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def _normal_library(self, game):
        unseen = self.add(game.engine, "Generic Bound Body", zone="library", ref="genesis-unseen-middle")
        cards = [self.add(game.engine, name, zone="library", ref=f"genesis-looked-{index}")
                 for index, name in enumerate(("Generic Bound Body", "Forest", "Generic Bound Body", "Generic Bound Plains"))]
        for card in (unseen, *cards):
            card.known_to.clear()
            card.revealed_to.clear()
        return unseen, cards

    def test_planar_genesis_puts_one_selected_land_onto_the_battlefield_tapped(self):
        from unittest.mock import patch

        from quorune.rules import library_battlefield_entry

        game, source = self._genesis(77634100)
        unseen, cards = self._normal_library(game)
        library = list(game.state.players["A"].zones["library"])
        self.assertEqual("semantic.choice", self._cast_genesis(game, source).kind)
        self._check_look(game, cards, unseen=unseen)
        for refs, actor in (([cards[2].ref], "A"), ([unseen.ref], "A"), ([cards[1].ref], "B")):
            self._select(game, refs, actor=actor, ok=False)
        game = self.replay(game, load=True)
        land = cards[1]
        with patch.object(library_battlefield_entry, "_finish_library_remainder",
                          wraps=library_battlefield_entry._finish_library_remainder) as finish:
            self._select(game, [land.ref])
            finish.assert_called_once()
            self.assertEqual("random", finish.call_args.kwargs["arrangement"].remainder_order)
        self.assertIsNone(self.resolve(game))
        actual = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", True, "A"), (actual.zone, actual.tapped, actual.controller))
        final_library = game.state.players["A"].zones["library"]
        self.assertEqual({card.object_id for card in cards if card != land}, set(final_library[:3]))
        self.assertEqual(library[:-4], final_library[3:])
        opponent = json.dumps(game.packet("pilot:B", full=True))
        self.assertIn(land.ref, opponent)
        self.assertTrue(all(card.ref not in opponent for card in cards if card != land))
        self.replay(game, load=True)

    def test_planar_genesis_decline_reuses_the_same_look_and_can_put_a_land_in_hand(self):
        from unittest.mock import patch

        from quorune.rules import library_selection

        game, source = self._genesis(77634101)
        unseen, cards = self._normal_library(game)
        library = list(game.state.players["A"].zones["library"])
        self.assertEqual("semantic.choice", self._cast_genesis(game, source).kind)
        self._check_look(game, cards, unseen=unseen)
        self._select(game, [])
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(library, game.state.players["A"].zones["library"])
        self._check_look(game, cards, unseen=unseen)
        self._select(game, [], ok=False)
        game = self.replay(game, load=True)
        choice = cards[-1]
        with patch.object(library_selection, "_shuffle_bottom_selection",
                          wraps=library_selection._shuffle_bottom_selection) as shuffle:
            self._select(game, [choice.ref])
            shuffle.assert_called_once()
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[choice.object_id].zone)
        self.assertNotIn(choice.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual(1, sum(event.code == "library.look" for event in game.state.events))
        final_library = game.state.players["A"].zones["library"]
        self.assertEqual({card.object_id for card in cards[:-1]}, set(final_library[:3]))
        self.assertEqual(library[:-4], final_library[3:])
        self.replay(game, load=True)

    def test_planar_genesis_handles_short_nonland_and_empty_libraries(self):
        for count in (0, 1, 2):
            with self.subTest(count=count):
                game, source = self._genesis(77634104 + count)
                for oid in tuple(game.state.players["A"].zones["library"]):
                    game.engine.move_card(oid, "exile", log=False, semantic_events=False)
                cards = [self.add(game.engine, "Generic Bound Body", zone="library",
                                  ref=f"genesis-short-{i}") for i in range(count)]
                pending = self._cast_genesis(game, source)
                if not count:
                    self.assertIsNone(pending)
                    self.assertEqual([], game.state.players["A"].zones["library"])
                else:
                    self.assertEqual("semantic.choice", pending.kind)
                    self._select(game, [], ok=False)
                    game = self.replay(game, load=True)
                    self._select(game, [cards[0].ref])
                    self.assertEqual("hand", game.state.cards[cards[0].object_id].zone)
                    self.assertEqual([card.object_id for card in cards[1:]], game.state.players["A"].zones["library"])
                    self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_planar_genesis_requires_the_complete_private_fallback_recipe(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.private_look_land_or_hand import PRIVATE_LOOK_LAND_OR_HAND_VERSION

        game, source = self._genesis(77634109)
        card = self.db.lookup(source.printed_name, fuzzy=False)
        def witness():
            ir = compile_oracle_card(card, capability_registry=self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertEqual({"op":"fixed_library_selection","schema_version":PRIVATE_LOOK_LAND_OR_HAND_VERSION,
                              "player":"$controller","look_count":4}, ir.faces[0].nodes[0].effects[0])
        witness()
        with patch("quorune.compiler.private_look_land_or_hand_templates.private_look_land_or_hand_template",
                   return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        changed = replace(card, oracle_text=card.oracle_text.replace("random order", "any order"))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
