from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules import aura_attachment_targets as aura_target
from quorune.targets import target_plan
from scripts.build_test_database import build_fixture_database


class AttachedAuraDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached-aura-destruction.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/attached-aura-destruction-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Attached Aura targets", [DeckEntry(commander, 1, "commander"),
                                                          DeckEntry("Plains", 30)], [commander])

    def attach(self, game, name, bearer, *, seat, ref):
        aura = self.add(game.engine, name, seat=seat, ref=ref)
        self.assert_closed(game, aura)
        attach_objects(game.state.cards, aura, bearer, source_timestamp=aura.zone_timestamp, players=game.state.players)
        return aura

    def activate(self, game, source, target):
        ability, = (ability for ability in game.engine._activated_abilities(source) if not ability.mana_ability)
        action = {"action_id": "activate:" + source.ref + ":" + ability.ability_id,
                  "targets": [target.ref], "pay": "auto"}
        return game.act("pilot:A", action)

    def test_actual_elf_and_harpist_distinguish_land_and_creature_attachments(self):
        for seed, name, land_required in ((115030401, "Savaen Elves", True), (115030402, "Devout Harpist", False)):
            with self.subTest(source=name):
                game = self.session(seed)
                source = self.add(game.engine, name)
                target_land = self.add(game.engine, "Forest", seat="B")
                target_creature = self.add(game.engine, "Grizzly Bears", seat="C")
                land_aura = self.attach(game, "Wild Growth", target_land, seat="C", ref="land-aura")
                creature_aura = self.attach(game, "Holy Strength", target_creature, seat="B", ref="creature-aura")
                self.assert_closed(game, source)
                self.prepare(game, mana={"G": 2})
                self.checkpoint(game)
                ready, wrong = (land_aura, creature_aura) if land_required else (creature_aura, land_aura)
                before = authoritative_state_hash(game.state)
                self.assertFalse(self.activate(game, source, wrong).ok, "attachment type is required")
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(self.activate(game, source, target_creature).ok)
                result = self.activate(game, source, ready)
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[ready.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[wrong.object_id].zone)
                for bearer in (target_land, target_creature):
                    self.assertEqual("battlefield", game.state.cards[bearer.object_id].zone)
                self.replay(game, load=True)

    def test_actual_miracle_worker_uses_the_enchanted_creatures_controller(self):
        game = self.session(115030403)
        source = self.add(game.engine, "Miracle Worker")
        own = self.add(game.engine, "Grizzly Bears", ref="my-bear")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
        own_target = self.attach(game, "Holy Strength", own, seat="B", ref="foreign-aura-on-my-bear")
        other_target = self.attach(game, "Holy Strength", foreign, seat="A", ref="my-aura-on-opposing-bear")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        self.assertFalse(self.activate(game, source, other_target).ok, "the attached creature must be controlled")
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = self.activate(game, source, own_target)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[own_target.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[other_target.object_id].zone)
        self.replay(game, load=True)

    def test_actual_miracle_worker_revalidates_control_of_the_attached_creature(self):
        game = self.session(115030404)
        source = self.add(game.engine, "Miracle Worker")
        bear = self.add(game.engine, "Grizzly Bears")
        aura = self.attach(game, "Holy Strength", bear, seat="C", ref="live-aura")
        response = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        for card in (source, response):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
        self.checkpoint(game)
        result = self.activate(game, source, aura)
        self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "B", response, [bear.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[bear.object_id].controller)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[aura.object_id]
        self.assertEqual(("battlefield", bear.object_id), (current.zone, current.attached_to))
        self.replay(game, load=True)

    def test_attachment_capability_requires_the_aura_target_and_direct_destruction(self):
        spec = aura_target.AuraAttachmentTargetSpec("creature", "you")
        schema = spec.to_target_schema()
        effects = ({"op": "destroy", "card": "$target.0"},)
        self.assertIn(aura_target.AURA_ATTACHMENT_TARGET_CAPABILITY,
                      aura_target.aura_attachment_destruction_dependencies(effects, schema))
        for invalid in (
            {**schema, "subtypes_any": ["equipment"]},
            {**schema, "count": 2},
            {**schema, aura_target.AURA_ATTACHMENT_TARGET_FIELD: {**spec.to_dict(), "attached_type": "player"}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                target_plan(invalid)
        with self.assertRaises(ValueError):
            aura_target.aura_attachment_destruction_dependencies(({"op": "destroy", "card": "$source"},), schema)

    def test_actual_aura_destruction_kills_removal_of_the_attachment_filter(self):
        with patch.object(aura_target, "aura_attachment_target_matches", return_value=True):
            with self.assertRaisesRegex(AssertionError, "the attached creature must be controlled"):
                self.test_actual_miracle_worker_uses_the_enchanted_creatures_controller()


class SyntheticModalAuraBindingTests(InheritedNativeFixture, unittest.TestCase):
    spell_name = "Fixture Lantern Survey"
    spell_text = "Choose one —\n• Destroy target Aura attached to a land.\n• You gain 3 life."

    @classmethod
    def setUpClass(cls):
        import json

        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixture = root / "modal-aura.json"
        records = [
            (cls.spell_name, "Instant", "{W}", cls.spell_text, None, None),
            ("Fixture Landing Signal", "Enchantment — Aura", "{W}", "Enchant land", None, None),
            ("Fixture Kite Signal", "Enchantment — Aura", "{W}", "Enchant creature", None, None),
            ("Fixture Quiet Shoal", "Land", "", "", None, None),
            ("Fixture Lantern Kite", "Creature — Bird", "{W}", "", "1", "2"),
            ("Fixture Retrieve Signal", "Instant", "{W}", "Return target enchantment to its owner's hand.", None, None),
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            {
                "oracle_id": f"00000000-0000-4000-8000-{9000 + index:012d}",
                "name": name, "type_line": kind, "mana_cost": mana, "cmc": int(bool(mana)),
                "oracle_text": text, "power": power, "toughness": toughness, "layout": "normal",
                "colors": ["W"] if mana else [], "color_identity": ["W"] if mana else [],
                "legalities": {"commander": "legal"},
            }
            for index, (name, kind, mana, text, power, toughness) in enumerate(records)
        ]}), encoding="utf-8")
        db_path = root / "aura-proof.sqlite3"
        build_fixture_database([fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()

    def compile_synthetic_modal(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry

        return compile_best_available_card_program(
            self.db, self.db.lookup(self.spell_name),
            capability_registry=self.registry, capability_profile="commander_review",
            semantic_registry=SemanticRegistry(),
        )

    def test_synthetic_modal_aura_binding_keeps_direct_and_outer_shapes_closed(self):
        from copy import deepcopy
        from dataclasses import replace

        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.rules.aura_attachment_targets import aura_attachment_destruction_dependencies

        card = self.compile_synthetic_modal()
        profile = "commander_review"
        result = bind_card_program_runtime(card, capability_registry=self.registry, profile=profile)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = card.abilities

        with self.assertRaisesRegex(ValueError, "one direct target"):
            aura_attachment_destruction_dependencies(program.effects, program.target_schema)

        for patch_branch in (
            {"count": 2},
            {"effects": [{"op": "destroy", "card": "$source"}]},
        ):
            with self.subTest(patch_branch=patch_branch):
                schema = deepcopy(program.target_schema)
                schema["modes"]["mode_1"].update(patch_branch)
                denied = bind_semantic_program_runtime(
                    replace(program, target_schema=schema), capability_registry=self.registry, profile=profile,
                )
                self.assertFalse(denied["strict"])
                self.assertTrue(any("runtime_aura_attachment_target:invalid:" in blocker
                                    for blocker in denied["blockers"]), denied["blockers"])

        denied = bind_semantic_program_runtime(
            replace(program, effects=[{"op": "life", "player": "$controller", "delta": 1}]),
            capability_registry=self.registry, profile=profile,
        )
        self.assertFalse(denied["strict"])
        self.assertTrue(any("runtime_aura_attachment_target:invalid:" in blocker
                            for blocker in denied["blockers"]), denied["blockers"])

    def test_synthetic_modal_aura_cast_revalidates_its_chosen_branch_and_replays(self):
        from quorune.engine import CommanderEngine
        from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
        from quorune.record import checkpoint_envelope
        from quorune.session import CommanderSession, _state_projector

        for invalidate in (False, True):
            with self.subTest(invalidate=invalidate):
                state = GameState(
                    game_id="fixture-modal-aura", config=GameConfig(seed=91310, auto_pass_empty_priority=False),
                    players={seat: PlayerState(seat, "Fixture " + seat) for seat in "AB"}, cards={},
                    deck_names={seat: "Synthetic" for seat in "AB"}, commander_oracle_ids={seat: [] for seat in "AB"},
                    turn_order=list("AB"), current_turn=TurnEntry("fixture-turn", "A"), last_normal_turn_player="A",
                    active_player="A", turn_sequence=1, started=True, phase="precombat_main", step="main",
                )
                engine = CommanderEngine(self.db, state)
                relay = self.add(engine, self.spell_name, zone="hand", ref="survey")
                response = self.add(engine, "Fixture Retrieve Signal", seat="B", zone="hand", ref="recall")
                land = self.add(engine, "Fixture Quiet Shoal", seat="B", ref="shoal")
                creature = self.add(engine, "Fixture Lantern Kite", seat="B", ref="kite")
                legal = self.add(engine, "Fixture Landing Signal", seat="B", ref="landing-signal")
                wrong = self.add(engine, "Fixture Kite Signal", seat="B", ref="kite-signal")
                for aura, bearer in ((legal, land), (wrong, creature)):
                    attach_objects(state.cards, aura, bearer, source_timestamp=aura.zone_timestamp, players=state.players)
                for seat in "AB":
                    state.players[seat].mana_pool["W"] = 1
                engine._grant_priority("A")
                engine.pump()
                game = CommanderSession(self.db, engine, _state_projector(self.db, engine),
                                        initial_checkpoint=checkpoint_envelope(state))
                self.assert_closed(game, relay)
                action = self.action(game, "A", relay)
                mode_schema = action["target_schema"]["mode_schemas"]["mode_1"]
                self.assertEqual([legal.ref], mode_schema["groups"][0]["legal_refs"])
                before = authoritative_state_hash(game.state)
                attempt = {"action_id": action["id"], "modes": ["mode_1"], "pay": "auto"}
                self.assertFalse(game.act("pilot:A", {**attempt, "targets": [wrong.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**attempt, "targets": [legal.ref]})
                self.assertTrue(result.ok, result.summary)

                if invalidate:
                    self.priority(game, "B")
                    self.cast_for(game, "B", response, [legal.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if invalidate else "graveyard", game.state.cards[legal.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[wrong.object_id].zone)
                self.assertEqual(40, game.state.players["A"].life)
                self.replay(game, load=True)
