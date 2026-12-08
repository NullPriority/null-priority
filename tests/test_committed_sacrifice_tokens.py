"""Only actually committed simultaneous sacrifices supply the fixed token count."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.counted_sacrifice_tokens import COUNTED_SACRIFICE_TOKEN_CAPABILITY, counted_sacrifice_token_parts
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"


class CommittedSacrificeTokensTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "committed-sacrifice-tokens.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/committed-apnap-sacrifice-token-count-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed sacrifice tokens", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def start(self, game, *cards, mana):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def choose(self, game, seat, card):
        decision = self.resolve(game)
        self.assertEqual(("choice.apnap", [seat]), (decision.kind, decision.actors))
        context = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        self.assertEqual([card.ref], context["options"])
        command = {"action_id": "choose", "cards": [card.ref]}
        initial = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(initial, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def tokens(self, game):
        return tuple(card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")

    def test_actual_syphon_uses_the_final_batch_count_and_keeps_redirected_sacrifices(self):
        game = self.session(76261601)
        spell = self.add(game.engine, "Syphon Flesh", zone="hand")
        redirect = self.add(game.engine, "Rest in Peace", seat="D")
        leyline = self.add(game.engine, "Leyline of the Void")
        spared = self.add(game.engine, "Grizzly Bears", ref="own-spared-bear")
        first = self.add(game.engine, "Grizzly Bears", seat="B")
        second = self.add(game.engine, "Darksteel Myr", seat="C")
        self.add(game.engine, "Forest", seat="D")
        self.start(game, spell, redirect, leyline, mana={"C": 4, "B": 1})
        self.cast(game, "A", spell)
        self.choose(game, "B", first)
        self.assertEqual((), self.tokens(game))
        self.assertEqual(("battlefield", "battlefield"),
                         tuple(game.state.cards[card.object_id].zone for card in (first, second)))
        game = self.replay(game, load=True)
        self.choose(game, "C", second)
        for seat in "BC":
            decision = self.resolve(game)
            self.assertEqual(("replacement.order", [seat]), (decision.kind, decision.actors))
            self.assertEqual((), self.tokens(game))
            self.assertEqual(("battlefield", "battlefield"),
                             tuple(game.state.cards[card.object_id].zone for card in (first, second)))
            game = self.replay(game, load=True)
            available = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
            self.assertEqual(2, len(available))
            outcome = game.act("pilot:" + seat, {"action_id": "choose", "replacement": available[0]["id"]})
            self.assertTrue(outcome.ok, outcome.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", "exile", "battlefield"),
                         tuple(game.state.cards[card.object_id].zone for card in (first, second, spared)))
        self.assertEqual([("Zombie Token", "A"), ("Zombie Token", "A")],
                         [(card.printed_name, card.controller) for card in self.tokens(game)])
        self.replay(game, load=True)

    def test_actual_no_eligible_other_creatures_produces_no_token(self):
        game = self.session(76261602)
        spell = self.add(game.engine, "Syphon Flesh", zone="hand")
        spared = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Forest", seat="B")
        self.start(game, spell, mana={"C": 4, "B": 1})
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spared.object_id].zone)
        self.assertEqual((), self.tokens(game))
        self.replay(game, load=True)

    def test_actual_voracious_entry_creates_one_ordinary_food_for_one_sacrifice(self):
        game = self.session(76261603)
        creature = self.add(game.engine, "Voracious Fell Beast", zone="hand")
        other = self.add(game.engine, "Grizzly Bears", seat="B")
        life = game.state.players["A"].life
        self.start(game, creature, mana={"C": 7, "B": 2})
        self.cast(game, "A", creature)
        self.choose(game, "B", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        food, = self.tokens(game)
        self.assertEqual(("Food Token", "A", False), (food.printed_name, food.controller, food.tapped))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[creature.object_id]))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row.get("source") == food.ref)
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 3, game.state.players["A"].life)
        self.assertEqual((), self.tokens(game))
        self.replay(game, load=True)

    def test_complete_sources_require_the_original_participants_and_actual_count_authority(self):
        for expected_scope, (report, semantics) in (
            ("other_players", register_card(self.db, self.registry, "Syphon Flesh")),
            ("opponents", register_card(self.db, self.registry, "Voracious Fell Beast")),
        ):
            with self.subTest(oracle_id=report["oracle_id"]):
                self.assertTrue(report["strict_capability_ready"], report)
                self.assertEqual("capability_closed", report["trust_basis"])
                program, = (p for p in semantics.programs_for_oracle(report["oracle_id"])
                            if COUNTED_SACRIFICE_TOKEN_CAPABILITY in p.capability_dependencies)
                self.assertIsNone(program.target_schema)
                participants, _token = counted_sacrifice_token_parts(program.effects[0])
                self.assertEqual(expected_scope, participants)
                deps = tuple(cap for cap in program.capability_dependencies if cap != COUNTED_SACRIFICE_TOKEN_CAPABILITY)
                absent = replace(program, capability_dependencies=deps,
                                 capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{COUNTED_SACRIFICE_TOKEN_CAPABILITY}",
                              binding["blockers"])
        card = self.db.lookup("Syphon Flesh", fuzzy=False)
        current_text = card.oracle_text.replace("sacrifices a creature.", "sacrifices a creature of their choice.")
        self.assertNotEqual(card.oracle_text, current_text)
        current_ir = compile_oracle_card(replace(card, oracle_text=current_text),
                                         capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", current_ir.status)
        for old, new in (
            ("Each other player", "Each player"), ("2/2 black Zombie", "4/4 red Goblin"),
            ("creature sacrificed", "permanent sacrificed"), ("this way.", "this way. Rewrite history."),
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(
                changed, capability_registry=self.registry, capability_profile=PROFILE,
            ).status)
        with patch("quorune.compiler.resolution_effect_templates.counted_sacrifice_token_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=PROFILE,
            ).status)


class DepartingTokenAttackBranchTests(InheritedNativeFixture, unittest.TestCase):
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
            ("Murmuring Pavilion", "Enchantment", "Whenever a creature token you control leaves the battlefield, "
             "draw a card if it was attacking. Otherwise, each opponent loses 1 life."),
            ("Call the Lantern Runners", "Instant", "Create a 1/1 red Warrior creature token with haste."),
            ("Quench the Torch", "Instant", "Destroy target creature."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original departing token combat-state branch", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{125101 + i:012d}", "name": name, "mana_cost": "{0}",
             "cmc": 0, "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, oracle_text) in enumerate(specs)]}
        fixture = folder / "departing-token-attack-state.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "departing-token-attack-state.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original departing combat token", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _remove_runner(self, *, attacks):
        game = self.session(125100 + attacks)
        game.state.config.semantic_policy = "trusted_only"
        provider = self.add(game.engine, "Murmuring Pavilion")
        makers = self.add(game.engine, "Call the Lantern Runners", zone="hand")
        removal = self.add(game.engine, "Quench the Torch", seat="B", zone="hand")
        for card in (provider, makers, removal):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "A", makers)
        self.resolve_top(game)
        runner, = [row for row in game.state.cards.values() if row.is_token and row.owner == "A" and row.zone == "battlefield"]
        if attacks:
            self.attack(game, [(runner, "C")])
            self.assertIsNotNone(game.state.cards[runner.object_id].attacking)
        before_hand = set(game.state.players["A"].zones["hand"])
        life = {seat: game.state.players[seat].life for seat in "BCD"}
        self.cast_for(game, "B", removal, [runner.ref])
        self.resolve_top(game)
        observer, = [item for item in game.state.stack if item.source_object_id == provider.object_id]
        self.assertIs(attacks, observer.context["permanent_state_attacking"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        draw = set(game.state.players["A"].zones["hand"]) - before_hand
        self.assertEqual(int(attacks), len(draw))
        for seat in life:
            self.assertEqual(life[seat] - int(not attacks), game.state.players[seat].life)
            self.assertTrue(all(game.state.cards[object_id].ref not in str(game.packet("pilot:" + seat, full=True))
                                for object_id in draw))
        self.replay(game, load=True)

    def test_actual_attacking_departure_draws_and_idle_departure_loses_life_instead(self):
        for attacks in (True, False):
            with self.subTest(attacks=attacks):
                self._remove_runner(attacks=attacks)

    def test_current_combat_guess_is_killed_by_sealed_departure_state_witness(self):
        from unittest.mock import patch
        from quorune.rules.departing_attacking_token import native

        self._remove_runner(attacks=True)
        with patch.object(native, "departed_creature_token_was_attacking", return_value=False):
            with self.assertRaises(AssertionError):
                self._remove_runner(attacks=True)

    def test_departing_token_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Murmuring Pavilion', 'trigger.result.departing_creature_token_attack_branch')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained,
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])


class OpposingTokenArrivalCopyTests(InheritedNativeFixture, unittest.TestCase):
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
            ("Tally Hall Delegate", "Enchantment", "Whenever one or more tokens your opponents control enter, "
             "for each of them, create a tapped token that's a copy of it. This ability triggers only once each turn."),
            ("Two Marble Guards", "Instant", "Create two 1/1 white Soldier creature tokens."),
            ("Take Down the Guard", "Instant", "Destroy target creature."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original opposing token group and last-known copy", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{125501 + i:012d}", "name": name, "mana_cost": "{0}", "cmc": 0,
             "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, oracle_text) in enumerate(specs)]}
        fixture = folder / "opposing-token-copy.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "opposing-token-copy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original grouped token copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _copy_group(self):
        from quorune.token_copy_references import COPY_REFERENCE_CONTEXT

        game = self.session(125500)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Tally Hall Delegate")
        first = self.add(game.engine, "Two Marble Guards", seat="B", zone="hand")
        second = self.add(game.engine, "Two Marble Guards", seat="C", zone="hand", ref="marble-guards-c")
        removal = self.add(game.engine, "Take Down the Guard", seat="D", zone="hand")
        for card in (source, first, second, removal):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "B", first)
        self.resolve_top(game)
        trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        models = [row for row in game.state.cards.values() if row.is_token and row.zone == "battlefield" and row.controller == "B"]
        self.assertEqual(2, len(models))
        self.assertEqual({row.logical_object_id for row in models}, {
            row["logical_object_id"] for row in trigger.context[COPY_REFERENCE_CONTEXT].values()
        })
        self.cast_for(game, "D", removal, [models[0].ref])
        self.resolve_top(game)
        self.cast_for(game, "C", second)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        copies = [row for row in game.state.cards.values() if row.is_token and row.zone == "battlefield" and row.controller == "A"]
        self.assertEqual(2, len(copies))
        self.assertTrue(all(row.tapped for row in copies))
        self.assertTrue(all("soldier" in game.engine._type_parts(game.engine._effective_card_data(row)["type_line"])[1]
                            for row in copies))
        self.replay(game, load=True)

    def test_all_simultaneous_models_are_copied_tapped_after_one_departure_with_no_second_group(self):
        self._copy_group()

    def test_omitting_a_simultaneous_model_is_detected_before_the_actual_copy_commit(self):
        from unittest.mock import patch
        from quorune.rules import opposing_token_copy as owner

        self._copy_group()
        with patch.object(owner, "coalesce_opposing_token_copy_before_usage", return_value=False):
            with self.assertRaises(AssertionError):
                self._copy_group()

    def test_opposing_token_copy_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Tally Hall Delegate', 'token.creation.opposing_entry_copy_batch_once')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained,
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])
