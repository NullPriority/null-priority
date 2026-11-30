"""Committed combat damage, public optional roles, and both transforming faces."""

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.variable_library_selection_shapes import combat_damage_creature_land_runtime_dependencies
from quorune.semantic_runtime.entry_admission import ENTRY_ADMISSION_CAPABILITY
from quorune.session import CommanderSession
from quorune.variable_library_selection_model import COMBAT_DAMAGE_CREATURE_LAND_VERSION
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


SOURCE = "Ojer Kaslem, Deepest Growth // Temple of Cultivation"
PROFILE = "commander_review"


class CombatDamageCreatureLandRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "combat-damage-creature-land.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/combat-damage-creature-land-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat damage reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def send(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        commands = len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(commands, len(game.commands))

    def save_exact(self, game, name, *, resume=False):
        parent = os.environ.get("QUORUNE_COMBAT_REVEAL_RECORD_PARENT")
        if parent is None:
            return self.replay(game, load=resume)
        path = Path(parent) / name
        game.save(path)
        report = replay_record(path, self.db, verify=True)
        self.assertTrue(report["ok"], report)
        state_hash = authoritative_state_hash(game.state)
        self.assertEqual(state_hash, report["final_state_hash"])
        manifest = path / "manifest.json"
        self.assertEqual(3, json.loads(manifest.read_text(encoding="utf-8"))["record_schema_version"])
        path.with_suffix(".receipt.json").write_text(json.dumps({
            "manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
            "final_state_sha256": state_hash, "commands": len(game.commands),
        }, indent=2) + "\n", encoding="utf-8")
        if resume:
            restored = CommanderSession.load(self.db, path)
            self.assertEqual(state_hash, authoritative_state_hash(restored.state))
            return restored

    def reveal_scene(self, seed, names, *, cage=False, short=False, trample=False):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, SOURCE, ref="combat-reveal-ojer")
        source.active_face = self.db.by_oracle_id(source.oracle_id).faces[0]["name"]
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        if cage:
            blocker_rule = self.add(engine, "Grafdigger's Cage", seat="B", ref="combat-reveal-cage")
            self.assert_closed(game, blocker_rule)
        if short:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(object_id, "graveyard", reason="Prepare short library", log=False)
        cards = [self.add(engine, name, zone="library", ref=f"combat-reveal-row-{index}")
                 for index, name in reversed(tuple(enumerate(names)))]
        for card in cards:
            card.known_to.clear()
            card.revealed_to.clear()
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand", ref="combat-reveal-bounce")
        self.add(engine, "Island", seat="B", ref="combat-reveal-blue")
        if trample:
            blocker = self.add(engine, "Grizzly Bears", seat="B", ref="combat-reveal-blocker")
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        if trample:
            self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
            self.send(game, "B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
            self.until(game, lambda current: current.state.pending_decision.kind == "combat.damage")
            self.send(game, "A", {"a": "dmg", "assignments": [
                {"source": source.ref, "target": blocker.ref, "amount": 2},
                {"source": source.ref, "target": "B", "amount": 4},
            ]})
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        self.assertEqual(40 - (4 if trample else 6), game.state.players["B"].life)
        self.assertEqual(4 if trample else 6, game.state.stack[-1].context["amount"])
        return game, source, tuple(reversed(cards)), bounce

    def revealed_refs(self, game):
        decision = game.packet("pilot:A", full=True)["decision"]
        return tuple(row["id"] for row in decision["ctx"]["objects"])

    def test_native_trample_reveals_committed_prefix_after_departure_and_replays_two_entries(self):
        game, source, cards, bounce = self.reveal_scene(2010577, (
            "Soul Warden", "Dryad Arbor", "Grizzly Bears", "Lightning Bolt", "Forest",
        ), trample=True)
        warden, arbor, bear, bolt, outside = cards
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(tuple(card.ref for card in cards[:4]), self.revealed_refs(game))
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            projection = json.dumps(game.packet(principal, full=True))
            self.assertTrue(all(card.ref in projection for card in cards[:4]))
            self.assertNotIn(outside.ref, projection)

        game = self.save_exact(game, "ojer-public-pending", resume=True)
        for bad in ([warden.ref, bear.ref], [arbor.ref, arbor.ref], [outside.ref], [bolt.ref]):
            self.send(game, "A", {"action_id": "choose", "cards": bad}, accepted=False)
        self.send(game, "B", {"action_id": "choose", "cards": [arbor.ref]}, accepted=False)
        self.send(game, "A", {"action_id": "choose", "cards": {
            "battlefield": [warden.ref, arbor.ref], "bottom": [bear.ref, bolt.ref],
        }}, accepted=False)
        self.send(game, "A", {"action_id": "choose", "cards": [warden.ref, arbor.ref]})
        self.settle(game)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertEqual(("battlefield", "battlefield"), tuple(
            game.state.cards[card.object_id].zone for card in (warden, arbor)
        ))
        library = game.state.players["A"].zones["library"]
        self.assertEqual({bear.object_id, bolt.object_id}, set(library[:2]))
        self.assertEqual(outside.object_id, library[-1])
        self.save_exact(game, "ojer-public-complete")

    def test_native_short_library_and_cage_offer_only_possible_entries_with_replay(self):
        for seed, names, cage, take in (
            (2010578, ("Dryad Arbor",), False, 0),
            (2010579, ("Dryad Arbor",), False, None),
            (2010580, ("Dryad Arbor", "Forest", "Grizzly Bears"), True, 1),
            (2010581, ("Dryad Arbor", "Grizzly Bears"), True, None),
        ):
            with self.subTest(seed=seed):
                game, _, cards, _ = self.reveal_scene(seed, names, cage=cage, short=True)
                decision = self.resolve(game)
                no_legal_cards = cage and "Forest" not in names
                if no_legal_cards:
                    self.assertIsNone(decision)
                else:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.assertEqual(tuple(card.ref for card in cards), self.revealed_refs(game))
                    if cage:
                        self.send(game, "A", {"action_id": "choose", "cards": [cards[0].ref]}, accepted=False)
                        self.send(game, "A", {"action_id": "choose", "cards": [cards[2].ref]}, accepted=False)
                    self.send(game, "A", {
                        "action_id": "choose", "cards": [] if take is None else [cards[take].ref],
                    })
                self.settle(game)
                self.assertEqual(tuple("battlefield" if take == i else "library" for i in range(len(cards))),
                                 tuple(game.state.cards[card.object_id].zone for card in cards))
                self.save_exact(game, f"ojer-short-{seed}")

    def test_native_death_returns_tapped_then_back_uses_mana_and_ten_permanent_condition(self):
        for forests in (8, 9):
            with self.subTest(forests=forests):
                game = self.session(2010590 + forests)
                engine = game.engine
                for player in game.state.players.values():
                    for object_id in tuple(player.zones["hand"])[4:]:
                        engine.move_card(object_id, "library", reason="Prepare next-turn hand capacity", log=False)
                source = self.add(engine, SOURCE, ref="temple-front")
                source.active_face = self.db.by_oracle_id(source.oracle_id).faces[0]["name"]
                original_identity = source.logical_object_id
                for index in range(forests):
                    self.add(engine, "Forest", ref=f"temple-forest-{index}")
                murder = self.add(engine, "Murder", seat="B", zone="hand", ref="temple-murder")
                for index in range(3):
                    self.add(engine, "Swamp", seat="B", ref=f"temple-swamp-{index}")
                self.prepare(game)
                self.checkpoint(game)
                self.cast(game, "B", murder, [source.ref])
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                back = game.state.cards[source.object_id]
                self.assertEqual(("battlefield", "Temple of Cultivation", "A", True),
                                 (back.zone, back.active_face, back.controller, back.tapped))
                self.assertNotEqual(original_identity, back.logical_object_id)
                for _ in game.state.turn_order:
                    turn = game.state.turn_sequence
                    self.until(game, lambda current: current.state.turn_sequence > turn)
                self.until(game, lambda current: (
                    current.state.active_player, current.state.phase, current.state.priority_player
                ) == ("A", "precombat_main", "A") and not current.state.cards[source.object_id].tapped)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                own = [action for action in actions if action["id"].startswith(f"activate:{back.ref}:")]
                mana, = [action for action in own if "Add {G}" in action["label"]]
                transform = [action for action in own if "Transform" in action["label"]]
                if forests == 8:
                    self.assertEqual([], transform)
                    self.send(game, "A", {"action_id": mana["id"], "pay": "auto"})
                    self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                else:
                    action, = transform
                    self.send(game, "A", {"action_id": action["id"], "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                    front = game.state.cards[source.object_id]
                    self.assertEqual(("Ojer Kaslem, Deepest Growth", back.logical_object_id, True),
                                     (front.active_face, front.logical_object_id, front.tapped))
                self.save_exact(game, f"temple-activations-{forests}")

    def test_exact_source_binding_and_admission_capability_are_required(self):
        result, registry = register_card(self.db, self.registry, SOURCE)
        self.assertTrue(result["strict_capability_ready"], result)
        card = self.db.lookup(SOURCE)
        program, = (program for program in registry.programs_for_oracle(card.oracle_id)
                    if any(effect.get("schema_version") == COMBAT_DAMAGE_CREATURE_LAND_VERSION
                           and effect.get("op") == "variable_library_selection" for effect in program.effects))
        self.assertIn(ENTRY_ADMISSION_CAPABILITY, combat_damage_creature_land_runtime_dependencies(program))
        for bad in (
            replace(program, event_condition=None),
            replace(program, effects=({**dict(program.effects[0]), "look_count": 2},)),
        ):
            bound = bind_semantic_program_runtime(bad, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bound["strict"], bound)
        deps = tuple(dep for dep in program.capability_dependencies if dep != ENTRY_ADMISSION_CAPABILITY)
        denied = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(denied, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + ENTRY_ADMISSION_CAPABILITY, bound["blockers"])

    def test_removing_closed_lowering_restores_front_material_residual(self):
        card = self.db.lookup(SOURCE)
        with patch("quorune.compiler.variable_library_selection_templates.combat_damage_creature_land_selection_template",
                   return_value=None):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        material, = ir.material_residuals
        self.assertIn("reveal that many cards", material.text)
        self.assertEqual(("Ojer Kaslem, Deepest Growth", "Temple of Cultivation"), tuple(face.face_id for face in ir.faces))
