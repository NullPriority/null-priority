"""Native witnesses for optional private imprint consumed by linked mana."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class LinkedHandManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-hand-mana.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-hand-mana-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Linked mana witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act_checked(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def assert_rejected(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def colors(self, game, source):
        return {
            color for row in game.engine.available_mana_sources("A") if row.ref == source.ref
            for mode in row.modes for color, amount in mode.bundle.items() if amount
        }

    def offer(self, game, source):
        self.cast(game, "A", source)
        self.resolve_top(game)
        return self.resolve(game)

    def pit_scene(self, seed, *, extra_land=False):
        game = self.session(seed)
        source = self.add(game.engine, "Pit of Offerings", zone="hand", ref="pit-of-offerings")
        satyr = self.add(game.engine, "Voyaging Satyr", ref="pit-untapper")
        satyr.acquired_control_turn_count = -1
        if extra_land:
            self.add(game.engine, "Exploration")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        return game, source, satyr

    def pit_enter(self, game, source, refs):
        self.priority(game, "A")
        self.act_checked(game, "A", {"action_id": "play-land:" + source.ref})
        source = game.state.cards[source.object_id]
        self.assertTrue(source.tapped)
        self.target(game, "A", list(refs))
        return source

    def pit_untap(self, game, source, satyr):
        self.priority(game, "A")
        source = game.state.cards[source.object_id]
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in choices if row["id"].startswith("activate:" + satyr.ref + ":"))
        self.act_checked(game, "A", {"action_id": action["id"], "targets": [source.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)

    def pit_mana_action(self, game, source, *, linked=True):
        self.priority(game, "A")
        source = game.state.cards[source.object_id]
        abilities = game.engine._activated_abilities(source)
        ability, = (candidate for candidate in abilities
                    if (candidate.color_set_mana_output is not None) == linked)
        action = "activate:" + source.ref + ":" + ability.ability_id
        return next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    if row["id"] == action)

    def test_pit_of_offerings_uses_the_public_union_and_removes_departed_colors(self):
        game, source, satyr = self.pit_scene(60725510)
        charm = self.add(game.engine, "Boros Charm", seat="B", zone="graveyard")
        bears = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard")
        ring = self.add(game.engine, "Sol Ring", zone="graveyard")
        self.add(game.engine, "Counterspell", seat="D", zone="exile", ref="unrelated-exile")
        removal = self.add(game.engine, "Pull from Eternity", zone="hand", ref="pull-linked-charm")
        private = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="private-pit-hand")
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        source = self.pit_enter(game, source, [charm.ref, bears.ref, ring.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in (charm, bears, ring)))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.pit_untap(game, source, satyr)
        self.assertEqual({"C", "W", "R", "G"}, self.colors(game, source))
        choices = self.pit_mana_action(game, source)["choice_schema"]["mana_output"]["options"]
        self.assertEqual([{"W": 1}, {"R": 1}, {"G": 1}], [row["value"] for row in choices])
        self.cast(game, "A", removal, [game.state.cards[charm.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[charm.object_id].zone)
        self.assertEqual({"C", "G"}, self.colors(game, source))
        offer = self.pit_mana_action(game, source)
        self.assert_rejected(game, "A", {"action_id": offer["id"], "mana_output": {"R": 1}})
        self.assert_rejected(game, "A", {"action_id": offer["id"], "mana_output": {"C": 1}})
        self.act_checked(game, "A", {"action_id": offer["id"], "mana_output": {"G": 1}})
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_pit_of_offerings_reentry_isolates_old_links_and_can_tap_for_zero(self):
        game, source, satyr = self.pit_scene(60725511, extra_land=True)
        charm = self.add(game.engine, "Boros Charm", seat="B", zone="graveyard")
        ring = self.add(game.engine, "Sol Ring", zone="graveyard")
        bounce = self.add(game.engine, "Boomerang", zone="hand", ref="bounce-old-pit")
        self.prepare(game, mana={"U": 2})
        self.checkpoint(game)
        source = self.pit_enter(game, source, [charm.ref])
        old = source.logical_object_id
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        source = game.state.cards[source.object_id]
        self.assertEqual("hand", source.zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[charm.object_id].zone)
        source = self.pit_enter(game, source, [ring.ref])
        self.assertNotEqual(old, source.logical_object_id)
        self.assertIsNone(self.resolve(game))
        self.pit_untap(game, source, satyr)
        self.assertEqual({"C"}, self.colors(game, source))
        modes = [mode for row in game.engine.available_mana_sources("A") if row.ref == source.ref for mode in row.modes]
        self.assertEqual(1, len(modes))
        self.assertEqual(1, modes[0].bundle["C"])
        before = dict(game.state.players["A"].mana_pool)
        action = self.pit_mana_action(game, source)
        self.assert_rejected(game, "A", {"action_id": action["id"], "mana_output": {"W": 1}})
        self.act_checked(game, "A", {"action_id": action["id"]})
        self.assertEqual(before, dict(game.state.players["A"].mana_pool))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(["exile", "exile"], [game.state.cards[c.object_id].zone for c in (charm, ring)])
        self.replay(game)

    def test_pit_of_offerings_partial_target_survival_and_normal_colorless_mana(self):
        game, source, satyr = self.pit_scene(60725512)
        taken_early = self.add(game.engine, "Boros Charm", seat="B", zone="graveyard")
        survives = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard")
        cremate = self.add(game.engine, "Cremate", zone="hand")
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        source = self.pit_enter(game, source, [taken_early.ref, survives.ref])
        self.cast(game, "A", cremate, [taken_early.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile", "exile"], [game.state.cards[c.object_id].zone for c in (taken_early, survives)])
        self.pit_untap(game, source, satyr)
        self.assertEqual({"C", "G"}, self.colors(game, source))
        offer = self.pit_mana_action(game, source, linked=False)
        self.act_checked(game, "A", {"action_id": offer["id"]})
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.replay(game)

    def test_pit_of_offerings_exact_pair_and_closed_scope_are_required(self):
        from quorune.rules.linked_graveyard_mana import validate_linked_graveyard_mana_group

        record = self.db.lookup("Pit of Offerings", fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
        with patch("quorune.compiler.linked_graveyard_mana.paired_linked_graveyard_mana",
                   side_effect=lambda nodes, *_args, **_kwargs: nodes):
            self.assertEqual("partial", compile_oracle_card(record, capability_registry=self.registry).status)
        program = compile_card_program(self.db, record, capability_registry=self.registry,
                                       capability_profile="commander_review", trust_level="trusted")
        reader, = (handler for ability in program.abilities for handler in ability.handlers
                   if handler["handler_id"] == "ability.activated.mana.linked-graveyard-colors.v1")
        self.assertEqual(("ab4", 3), (reader["ability"]["ability_id"], reader["ability"]["line_index"]))
        with self.assertRaises(ValueError):
            validate_linked_graveyard_mana_group(tuple(a for a in program.abilities if a.event != "permanent.enter.self"))
        for text in ("up to two target cards", "up to three target creature cards"):
            changed = replace(record, oracle_text=record.oracle_text.replace("up to three target cards", text))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def test_exact_pair_is_required_and_unsupported_grammar_remains_residual(self):
        card = self.db.lookup("Chrome Mox", fuzzy=False)
        registry = self.registry
        def ir(record):
            return compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review")
        self.assertEqual("exact", ir(card).status)
        for text in (card.oracle_text.splitlines()[0], card.oracle_text.splitlines()[1],
                     card.oracle_text.replace("nonartifact, nonland", "nonland")):
            with self.subTest(text=text):
                self.assertNotEqual("exact", ir(replace(card, oracle_text=text)).status)
        program = compile_card_program(self.db, card, capability_registry=registry,
                                       capability_profile="commander_review", trust_level="trusted")
        complete = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
        self.assertTrue(complete["strict_capability_ready"], complete)
        truncated = type(program).create(
            compiler_version=program.compiler_version, oracle_id=program.oracle_id, card_name=program.card_name,
            faces=program.faces, oracle_source_hash=program.oracle_source_hash,
            rulings_source_hash=program.rulings_source_hash, provenance=program.provenance,
            abilities=tuple(a for a in program.abilities if a.event != "permanent.enter.self"),
        )
        partial = bind_card_program_runtime(truncated, capability_registry=registry, profile="commander_review")
        self.assertFalse(partial["strict_capability_ready"], partial)
        self.assertTrue(any("requires its original same-face" in b for b in partial["blockers"]), partial)

    def test_actual_imprint_privacy_legal_colors_manual_and_automatic_replay(self):
        for mode in ("manual", "automatic"):
            with self.subTest(mode=mode):
                game = self.session(77202370 + (mode == "manual"))
                source = self.add(game.engine, "Chrome Mox", zone="hand", ref="linked-mox")
                selected = self.add(game.engine, "Boros Charm", zone="hand", ref="eligible-private")
                wrong_land = self.add(game.engine, "Dryad Arbor", zone="hand", ref="wrong-land")
                wrong_artifact = self.add(game.engine, "Sol Ring", zone="hand", ref="wrong-artifact")
                unrelated = self.add(game.engine, "Grizzly Bears", zone="exile", ref="unrelated-exile")
                payment = self.add(game.engine, "Isamaru, Hound of Konda", zone="hand", ref="needs-white")
                self.prepare(game, mana={"C": 0})
                game.state.config.semantic_policy = "trusted_only"
                self.assert_closed(game, source)
                self.checkpoint(game)
                self.assertEqual("semantic.choice", self.offer(game, source).kind)
                view = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual({selected.ref, payment.ref}, {row["id"] for row in view["objects"]})
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(principal, full=True))
                    self.assertNotIn(selected.ref, packet)
                    self.assertNotIn(wrong_land.ref, packet)
                    self.assertNotIn(wrong_artifact.ref, packet)
                command = {"action_id": "choose", "cards": [selected.ref]}
                self.assert_rejected(game, "B", command)
                self.assert_rejected(game, "A", {"action_id": "choose", "cards": [wrong_land.ref]})
                self.assert_rejected(game, "A", {"action_id": "choose", "cards": [wrong_artifact.ref]})
                game = self.replay(game, load=True)
                self.act_checked(game, "A", command)
                actual = game.state.cards[selected.object_id]
                source = game.state.cards[source.object_id]
                self.assertEqual(("exile", False), (actual.zone, actual.face_down))
                self.assertIn(actual.printed_name, json.dumps(game.packet("spectator", full=True)))
                self.assertEqual("exile", game.state.cards[unrelated.object_id].zone)
                self.assertEqual({"W", "R"}, self.colors(game, source))
                with patch("quorune.linked_ability_exile_state.current_linked_ability_exile", return_value=()):
                    self.assertEqual(set(), self.colors(game, source))
                if mode == "automatic":
                    payment = game.state.cards[payment.object_id]
                    self.cast(game, "A", payment)
                    self.assertEqual("stack", game.state.cards[payment.object_id].zone)
                else:
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer = next(row for row in actions if row.get("source") == source.ref and row.get("ability"))
                    activate = {"action_id": offer["id"]}
                    self.assert_rejected(game, "A", {**activate, "mana_output": {"U": 1}})
                    self.act_checked(game, "A", {**activate, "mana_output": {"R": 1}})
                    self.assertEqual(1, game.state.players["A"].mana_pool["R"])
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.replay(game, load=True)

    def test_actual_decline_and_colorless_imprint_leave_no_productive_mode(self):
        for take in (False, True):
            with self.subTest(take=take):
                game = self.session(77202380 + take)
                source = self.add(game.engine, "Chrome Mox", zone="hand")
                card = self.add(game.engine, "All Is Dust", zone="hand", ref="colorless-private")
                self.prepare(game, mana={"C": 0})
                self.checkpoint(game)
                self.assertEqual("semantic.choice", self.offer(game, source).kind)
                self.act_checked(game, "A", {"action_id": "choose", "cards": [card.ref] if take else []})
                self.assertEqual("exile" if take else "hand", game.state.cards[card.object_id].zone)
                if not take:
                    self.assertNotIn(card.ref, json.dumps(game.packet("spectator", full=True)))
                self.assertFalse(self.colors(game, source))
                self.replay(game, load=True)


    def test_actual_duplicate_imprint_and_reentry_scope_use_current_linked_colors(self):
        game = self.session(77202440)
        source = self.add(game.engine, "Chrome Mox", zone="hand", ref="original-mox")
        other = self.add(game.engine, "Chrome Mox", ref="other-mox")
        self.add(game.engine, "Panharmonicon")
        first = self.add(game.engine, "Boros Charm", zone="hand", ref="first-imprint")
        second = self.add(game.engine, "Grizzly Bears", zone="hand", ref="second-imprint")
        bounce = self.add(game.engine, "Boomerang", zone="hand", ref="bounce")
        self.add(game.engine, "All Is Dust", zone="hand", ref="decline-card")
        self.prepare(game, mana={"U": 2})
        self.checkpoint(game)

        def enter(card):
            self.cast(game, "A", card)
            self.resolve_top(game)
            if game.state.pending_decision.kind == "trigger.order":
                refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                self.act_checked(game, "A", {"action_id": "order", "triggers": refs})
            self.assertEqual(2, sum(item.source_object_id == card.object_id for item in game.state.stack))

        enter(source)
        for card in (first, second):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.act_checked(game, "A", {"action_id": "choose", "cards": [card.ref]})
        self.assertEqual({"W", "R", "G"}, self.colors(game, source))
        self.assertFalse(self.colors(game, other))
        original = game.state.cards[source.object_id].logical_object_id
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        source = game.state.cards[source.object_id]
        self.assertEqual("hand", source.zone)
        enter(source)
        for _ in range(2):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.act_checked(game, "A", {"action_id": "choose", "cards": []})
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertFalse(self.colors(game, current))
        self.assertEqual(["exile", "exile"], [game.state.cards[x.object_id].zone for x in (first, second)])
        self.replay(game, load=True)


class SemblanceAnvilNativeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Semblance Anvil"

    @classmethod
    def setUpClass(cls):
        import os
        from tempfile import TemporaryDirectory

        cls.temporary = TemporaryDirectory()
        baseline = ROOT / "tests/fixtures/semblance-anvil-cards.json"
        fixture = Path(os.environ.get("QUORUNE_ANVIL_FIXTURE", str(baseline)))
        database = Path(cls.temporary.name) / "semblance-anvil.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Linked nonland types", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def world(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.NAME, zone="hand")
        self.assertEqual("bbd0c406-c995-46e0-898d-375fdbede203", source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    def start(self, game, mana):
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def accept(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        from quorune.projection import StateProjector

        before = authoritative_state_hash(game.state)
        def projections():
            return {actor: StateProjector(self.db, game.state)._snapshot(f"pilot:{actor}") for actor in "ABCD"}
        views = projections()
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(views, projections())

    def privacy(self, game, card, owner):
        import json

        exact = json.dumps(card.ref)
        for seat in "ABCD":
            state = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertEqual(seat == owner, exact in state, (seat, card.ref))

    def cast_source(self, game, source):
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        self.accept(game, "A", {"action_id": offer["id"], "pay": "manual", "payment": {"C": 3}})
        self.resolve_top(game)
        return next(item for item in game.state.stack if item.source_object_id == source.object_id)

    def choose(self, game, card=None, *, expected=None):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        schema = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        if expected is not None:
            self.assertEqual(set(expected), set(schema["legal_refs"]))
        if card is not None:
            self.privacy(game, card, "A")
        self.accept(game, "A", {"action_id": "choose", "cards": [] if card is None else [card.ref]})

    def quote(self, game, card, *, seat="A", option=lambda raw: raw["id"] == "normal"):
        self.priority(game, seat)
        offer = self.action(game, seat, game.state.cards[card.object_id])
        choices = [row for row in offer["cost_options"] if option(row)]
        selected, = choices
        return offer, selected, {symbol: count for symbol, count in selected["requirements"].items() if count}

    def links(self, game, source):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import current_linked_ability_exile
        from quorune.rules.nonland_imprint_cost import COST_HANDLER, nonland_imprint_cost_pair

        current = game.state.cards[source.object_id]
        consumer, = [handler for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     for handler in program.handlers if handler["handler_id"] == COST_HANDLER]
        return current_linked_ability_exile(game.engine,
            source=ContinuousObjectIdentity(current.object_id, current.logical_object_id),
            ability_pair=nonland_imprint_cost_pair(consumer))

    def test_exact_pair_and_forged_ownership_reject(self):
        from quorune.rules.nonland_imprint_cost import CAPABILITY, validate_nonland_imprint_cost_group

        card = self.db.lookup(self.NAME, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertTrue(all(CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        for old, new in (("nonland", "nonartifact, nonland"), ("card type", "color"),
                         ("cost {2} less", "cost {1} less")):
            with self.subTest(new=new):
                record = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual(card.oracle_text, record.oracle_text)
                self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry,
                    capability_profile="commander_review").status)
        game, source = self.world(11360720)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        validate_nonland_imprint_cost_group(programs)
        trigger, = [program for program in programs if program.event == "permanent.enter.self"]
        with self.assertRaises(ValueError):
            validate_nonland_imprint_cost_group((trigger,))

    def test_nonland_artifact_is_private_and_dual_type_reduction_is_mandatory_once(self):
        game, source = self.world(11360721)
        imprint = self.add(game.engine, "Foundry Inspector", zone="hand")
        land = self.add(game.engine, "Darksteel Citadel", zone="hand")
        follow = self.add(game.engine, "Solemn Simulacrum", zone="hand")
        opponent = self.add(game.engine, "Solemn Simulacrum", seat="B", zone="hand", ref="anvil-opponent-solemn")
        blocked = self.add(game.engine, "Shock", seat="D", zone="hand", ref="anvil-fourth-private")
        self.start(game, {"C": 7})
        self.cast_source(game, source)
        decision = self.resolve(game)
        schema = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertIn(imprint.ref, schema["legal_refs"])
        self.assertNotIn(land.ref, schema["legal_refs"])
        self.assertNotIn(opponent.ref, schema["legal_refs"])
        self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
        self.privacy(game, imprint, "A")
        self.privacy(game, blocked, "D")
        for seat, refs in (("A", [land.ref]), ("A", [opponent.ref]), ("A", [follow.ref, imprint.ref]),
                           ("B", [imprint.ref])):
            self.reject(game, seat, {"action_id": "choose", "cards": refs})
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": "choose", "cards": [imprint.ref]})
        self.assertIsNone(self.resolve(game))
        live, = self.links(game, source)
        self.assertEqual(imprint.object_id, live.object_id)
        for seat in "ABCD":
            self.assertIn(json.dumps(live.ref), json.dumps(game.packet(f"pilot:{seat}", full=True)))
        offer, option, price = self.quote(game, follow)
        self.assertEqual({"GENERIC": 2}, price)
        command = {"action_id": offer["id"], "cost_option": option["id"], "pay": "manual"}
        self.reject(game, "A", {**command, "payment": {"C": 4}})
        self.accept(game, "A", {**command, "payment": {"C": 2}})
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

    def test_copied_imprint_grants_a_type_union_and_keeps_kicker_tax_and_colored_payment(self):
        game, source = self.world(11360722)
        copier = self.add(game.engine, "Strionic Resonator")
        self.assert_closed(game, copier)
        self.assert_closed(game, self.add(game.engine, "Lodestone Golem", seat="C"))
        instant = self.add(game.engine, "Shock", zone="hand")
        artifact = self.add(game.engine, "Foundry Inspector", zone="hand")
        dual = self.add(game.engine, "Solemn Simulacrum", zone="hand")
        hit = self.add(game.engine, "Burst Lightning", zone="hand")
        opponent = self.add(game.engine, "Burst Lightning", seat="B", zone="hand", ref="anvil-opponent-instant")
        game.state.players["B"].mana_pool.update({"R": 1, "C": 5})
        self.start(game, {"C": 10, "R": 1})
        original = self.cast_source(game, source)
        self.priority(game, "A")
        action, = [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row["id"].startswith(f"activate:{copier.ref}:")]
        self.accept(game, "A", {"action_id": action["id"], "targets": [original.ref], "pay": "auto",
                               "reserve": {"R": 1}})
        self.resolve_top(game)
        copy = game.state.stack[-1]
        self.assertNotEqual(original.ref, copy.ref)
        self.assertEqual(original.ref, copy.context["copied_from_stack"])
        self.choose(game, instant)
        self.choose(game, artifact)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({instant.object_id, artifact.object_id}, {link.object_id for link in self.links(game, source)})
        self.assertEqual({"GENERIC": 2}, self.quote(game, dual)[2])
        # Kicker 4 and the opponent's tax 1 enter before the linked reduction 2.
        offer, cost, price = self.quote(game, hit, option=lambda item: "kicked" in item["id"])
        self.assertEqual({"GENERIC": 3, "R": 1}, price)
        command = {"action_id": offer["id"], "cost_option": cost["id"], "targets": ["C"],
                   "pay": "manual", "payment": {"C": 3, "R": 1}}
        self.accept(game, "A", command)
        self.priority(game, "B")
        price = self.quote(game, opponent, seat="B", option=lambda item: "kicked" in item["id"])[2]
        self.assertEqual({"GENERIC": 5, "R": 1}, price)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(36, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_declining_a_copied_source_and_reexiling_the_original_member_do_not_create_links(self):
        game, source = self.world(11360723)
        imprint = self.add(game.engine, "Foundry Inspector", zone="hand")
        steel = self.add(game.engine, "Sculpting Steel", zone="hand")
        dual = self.add(game.engine, "Solemn Simulacrum", zone="hand")
        pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
        cremate = self.add(game.engine, "Cremate", seat="C", zone="hand")
        game.state.players["B"].mana_pool["W"] = 1
        game.state.players["C"].mana_pool["B"] = 1
        for control in (steel, pull, cremate):
            self.assert_closed(game, control)
        self.start(game, {"C": 9})
        self.cast_source(game, source)
        self.choose(game, imprint)
        self.assertIsNone(self.resolve(game))
        original_incarnation = game.state.cards[imprint.object_id].logical_object_id
        offer, cost, price = self.quote(game, steel)
        self.assertEqual({"GENERIC": 1}, price)
        self.accept(game, "A", {"action_id": offer["id"], "cost_option": cost["id"],
                    "pay": "manual", "payment": {"C": 1}})
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in choices if source.ref in row["id"] and not row["decline"]]
        self.accept(game, "A", {"action_id": "choose", "replacement": selected})
        self.choose(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"GENERIC": 2}, self.quote(game, dual)[2])
        self.cast_for(game, "B", pull, [imprint.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[imprint.object_id].zone)
        self.assertEqual((), self.links(game, source))
        self.cast_for(game, "C", cremate, [game.state.cards[imprint.object_id].ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[imprint.object_id].zone)
        self.assertNotEqual(original_incarnation, game.state.cards[imprint.object_id].logical_object_id)
        self.assertEqual({"GENERIC": 4}, self.quote(game, dual)[2])
        self.replay(game, load=True)

    def test_total_cost_applies_to_evoke_and_free_cast_after_tax(self):
        for index, method in enumerate(("evoke", "free")):
            with self.subTest(method=method):
                game, source = self.world(11360724 + index)
                imprint = self.add(game.engine, "Foundry Inspector", zone="hand")
                spell = self.add(game.engine, "Mulldrifter", zone="hand")
                free = self.add(game.engine, "Omniscience")
                tax = self.add(game.engine, "Lodestone Golem", seat="B")
                for control in (free, tax, spell):
                    self.assert_closed(game, control)
                self.start(game, {"C": 7, "U": 1})
                self.cast_source(game, source)
                self.choose(game, imprint)
                self.assertIsNone(self.resolve(game))
                evoke = self.quote(game, spell, option=lambda option: option["id"] == "evoke")
                no_mana = self.quote(game, spell,
                                     option=lambda option: option["id"].startswith("battlefield-alternative:"))
                self.assertEqual({"GENERIC": 1, "U": 1}, evoke[2])
                self.assertEqual({}, no_mana[2])
                offer, cost, _ = evoke if method == "evoke" else no_mana
                before = dict(game.state.players["A"].mana_pool)
                command = {"action_id": offer["id"], "cost_option": cost["id"]}
                if method == "evoke":
                    self.accept(game, "A", {**command, "pay": "manual", "payment": {"C": 1, "U": 1}})
                    self.assertEqual(before["C"] - 1, game.state.players["A"].mana_pool["C"])
                    self.assertEqual(before["U"] - 1, game.state.players["A"].mana_pool["U"])
                else:
                    self.accept(game, "A", {**command, "pay": "auto"})
                    self.assertEqual(before, game.state.players["A"].mana_pool)
                self.replay(game, load=True)

    def test_announced_x_stays_five_and_kindred_alone_can_qualify(self):
        for index, (imprinted, cast) in enumerate((("Divination", "Blaze"), ("Nameless Inversion", "All Is Dust"))):
            with self.subTest(cast=cast):
                game, source = self.world(11360726 + index)
                anchor = self.add(game.engine, imprinted, zone="hand")
                spell = self.add(game.engine, cast, zone="hand")
                amount = {"C": 6, "R": 1} if cast == "Blaze" else {"C": 8}
                self.start(game, amount)
                self.cast_source(game, source)
                self.choose(game, anchor)
                self.assertIsNone(self.resolve(game))
                offer, cost, price = self.quote(game, spell)
                command = {"action_id": offer["id"], "cost_option": cost["id"], "pay": "manual"}
                if cast == "Blaze":
                    self.assertEqual({"R": 1}, price)
                    self.assertEqual(5, cost["choice_schema"]["x"]["maximum"])
                    self.accept(game, "A", {**command, "x": 5, "targets": ["B"], "payment": {"C": 3, "R": 1}})
                    self.assertEqual(5, game.state.stack[-1].x_value)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(35, game.state.players["B"].life)
                else:
                    self.assertEqual({"GENERIC": 5}, price)
                    self.accept(game, "A", {**command, "payment": {"C": 5}})
                    self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)
