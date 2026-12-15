"""Native channel legality and temporary haste on the committed token set."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import CREATED_TOKEN_HASTE_CAPABILITY, CREATED_TOKEN_HASTE_FIELD
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.token_creation_capability_shapes import created_token_haste_closure
from quorune.temporary_attack_requirement_model import (
    CREATED_TOKEN_COMBAT_ATTACK_FIELD, CREATED_TOKEN_COMBAT_ATTACK_ONLY_VERSION,
)
from quorune.token_creation_events import publish_token_creations
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


SOKENZAN = "Sokenzan, Crucible of Defiance"
PROFILE = "commander_review"


class FixedCreatedTokenHasteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-created-token-haste.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "fixed-created-token-haste-cards.json", fixtures / "howlsquad-heavy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Created-token haste", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def start(self, game, *cards, **kwargs):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, **kwargs)
        self.checkpoint(game)

    def actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def activation_actions(self, game, card):
        return [action for action in self.actions(game) if action["id"].startswith("activate:" + card.ref + ":")]

    def act_ok(self, game, seat, request):
        result = game.act("pilot:" + seat, request)
        self.assertTrue(result.ok, result.summary)

    def tokens(self, game):
        return {card.object_id: card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token}

    def test_original_song_uses_announced_x_and_then_hastes_the_resolution_cohort(self):
        # 107.3a and 608.2c fix X on casting and keep the printed instruction order.
        # Under Song's ruling, the new tokens and the earlier creatures gain Haste.
        # 611.2c limits that grant to the creatures present at resolution.
        for amount in (0, 2):
            with self.subTest(x=amount):
                game = self.session(61258210 + amount)
                song = self.add(game.engine, "Song of Totentanz", zone="hand")
                earlier = self.add(game.engine, "Grizzly Bears", ref="song-friendly-creature")
                opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="song-enemy-creature")
                self.start(game, song, mana={"R": 1, "C": amount})
                before = authoritative_state_hash(game.state)
                command = {"action_id": f"cast:{song.ref}", "pay": "auto"}
                self.assertFalse(game.act("pilot:A", {**command, "x": -1}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.act_ok(game, "A", {**command, "x": amount})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(has_effective_haste(game.engine, game.state.cards[earlier.object_id]))
                enemy = game.state.cards[opponent.object_id]
                self.assertFalse(has_effective_haste(game.engine, enemy))
                tokens = tuple(self.tokens(game).values())
                self.assertEqual(amount, len(tokens))
                for token in tokens:
                    self.assertEqual(("Rat Token", "A"), (token.printed_name, token.controller))
                    self.assertTrue(has_effective_haste(game.engine, token))
                    self.assertFalse(game.engine._can_block(enemy, token)[0])
                self.assertTrue(game.engine._can_block(enemy, game.state.cards[earlier.object_id])[0])
                self.replay(game, load=True)

    def test_quoted_token_period_keeps_full_source_and_rejects_unclosed_siblings(self):
        record = self.db.lookup("Song of Totentanz", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        oracle = compile_oracle_card(record, **options)
        self.assertEqual("exact", oracle.status, oracle.material_residuals)
        spell, = oracle.faces[0].nodes
        self.assertEqual(record.oracle_text, spell.text)
        self.assertEqual("create_token", spell.effects[0]["op"])
        unknown_sibling = replace(record, oracle_text=record.oracle_text + " Choose a commander opponent.")
        self.assertNotEqual("exact", compile_oracle_card(unknown_sibling, **options).status)

    def test_howlsquad_creates_a_goblin_with_only_a_current_combat_requirement(self):
        for source_stolen in (False, True):
            with self.subTest(source_stolen=source_stolen):
                game = self.session(61258210 + source_stolen)
                source = self.add(game.engine, "Howlsquad Heavy")
                other = self.add(game.engine, "Grizzly Bears")
                other.acquired_control_turn_count = -1
                if source_stolen:
                    theft = self.add(game.engine, "Turn Against", seat="B", zone="hand")
                    for index in range(5):
                        self.add(game.engine, "Mountain", seat="B", ref=f"howlsquad-response-mana-{index}")
                    self.start(game, source, theft)
                else:
                    self.start(game, source)

                self.until(game, lambda session: session.state.step == "beginning_combat")
                self.assertEqual(1, self.trigger_count(game, source))
                if source_stolen:
                    self.cast(game, "B", theft, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("B", game.state.cards[source.object_id].controller)
                    self.assertEqual(1, self.trigger_count(game, source))

                self.assertIsNone(self.resolve(game))
                token, = self.tokens(game).values()
                self.assertEqual(("Goblin Token", "A"), (token.printed_name, token.controller))
                data = game.engine._effective_card_data(token.object_id)
                self.assertIn("Goblin", data["type_line"])
                self.assertEqual(["R"], data["colors"])
                self.assertEqual((1, 1), (game.engine._numeric_stat(token.object_id, "power"),
                                          game.engine._numeric_stat(token.object_id, "toughness")))
                self.assertEqual(not source_stolen, has_effective_haste(game.engine, token))
                self.until(game, lambda session: session.state.pending_decision is not None
                           and session.state.pending_decision.kind == "combat.attackers")
                before = authoritative_state_hash(game.state)
                prohibited = {token.ref: "B"} if source_stolen else {}
                self.assertFalse(game.act("pilot:A", {"action_id": "attack", "attackers": prohibited}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                self.attack(game, [(other, "B")] if source_stolen else [(token, "B")])
                self.assertEqual(not source_stolen, token.object_id in game.state.combat.attackers)
                self.replay(game, load=True)

    def test_howlsquad_compiles_attack_requirement_without_implied_haste(self):
        card = self.db.lookup("Howlsquad Heavy", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertEqual(CREATED_TOKEN_COMBAT_ATTACK_ONLY_VERSION,
                         trigger.effects[0][CREATED_TOKEN_COMBAT_ATTACK_FIELD])
        self.assertNotIn(CREATED_TOKEN_HASTE_FIELD, trigger.effects[0])
        malformed = replace(card, oracle_text=card.oracle_text.replace("attacks this combat", "attacks each combat"))
        mismatch = compile_oracle_card(malformed, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(mismatch.material_residuals)

    def test_loyal_apprentice_checks_commander_on_both_boundaries_and_hastes_only_its_thopter(self):
        for seed, mode in enumerate(("absent", "commander_taken", "source_taken"), 61258201):
            with self.subTest(mode=mode):
                game = self.session(seed)
                source = self.add(game.engine, "Loyal Apprentice")
                other = self.add(game.engine, "Grizzly Bears")
                commander, = (card for card in game.state.cards.values()
                              if card.is_commander and card.owner == "A")
                theft = None
                if mode != "absent":
                    theft = self.add(game.engine, "Turn Against", seat="B", zone="hand")
                    for index in range(5):
                        self.add(game.engine, "Mountain", seat="B", ref=f"loyal-response-mana-{index}")
                    self.start(game, source, theft, mana={"W": 1})
                    self.cast(game, "A", commander)
                    self.assertIsNone(self.resolve(game))
                    commander = game.state.cards[commander.object_id]
                    self.assertEqual("battlefield", commander.zone)
                else:
                    self.start(game, source)

                self.assertTrue(has_effective_haste(game.engine, source))
                self.until(game, lambda session: session.state.step == "beginning_combat")
                self.assertEqual(int(mode != "absent"), self.trigger_count(game, source))
                if mode == "absent":
                    self.assertFalse(self.tokens(game))
                    continue

                target = commander if mode == "commander_taken" else source
                self.cast(game, "B", theft, [target.ref])
                self.resolve_top(game)
                self.assertEqual("B", game.state.cards[target.object_id].controller)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                if mode == "commander_taken":
                    self.assertFalse(self.tokens(game))
                    continue

                token, = self.tokens(game).values()
                self.assertEqual(("Thopter Token", "A", "A"),
                                 (token.printed_name, token.owner, token.controller))
                data = game.engine._effective_card_data(token.object_id)
                self.assertIn("Artifact Creature", data["type_line"])
                self.assertIn("Thopter", data["type_line"])
                self.assertIn("Flying", data["keywords"])
                self.assertEqual((1, 1), (game.engine._numeric_stat(token.object_id, "power"),
                                          game.engine._numeric_stat(token.object_id, "toughness")))
                self.assertTrue(has_effective_haste(game.engine, token))
                self.assertFalse(has_effective_haste(game.engine, other))
                self.attack(game, [(token, "B")])
                turn = game.state.turn_sequence
                self.until(game, lambda session: session.state.turn_sequence > turn)
                self.assertFalse(has_effective_haste(game.engine, game.state.cards[token.object_id]))
                self.assertTrue(has_effective_haste(game.engine, game.state.cards[source.object_id]))
                self.replay(game, load=True)

    def test_loyal_apprentice_requires_commander_and_singular_created_token_authority(self):
        card = self.db.lookup("Loyal Apprentice", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn("state_query.commander.designation", trigger.capability_dependencies)
        self.assertEqual(1, trigger.effects[0][CREATED_TOKEN_HASTE_FIELD])
        self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[trigger.span.start:trigger.span.end])
        _, registry = register_card(self.db, self.registry, card.name)
        program, = (program for program in registry.programs_for_oracle(card.oracle_id)
                    if program.event == "step.begin")
        dependencies = tuple(item for item in program.capability_dependencies
                             if item != "state_query.commander.designation")
        altered = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:state_query.commander.designation",
                      binding["blockers"])
        malformed = replace(card, oracle_text=card.oracle_text.replace(
            "create a 1/1", "create two 1/1").replace("creature token with", "creature tokens with"))
        mismatch = compile_oracle_card(malformed, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(mismatch.material_residuals)

    def test_actual_channel_grants_haste_after_entry_including_replacement_created_food(self):
        game = self.session(61258101)
        source = self.add(game.engine, SOKENZAN, zone="hand")
        took = self.add(game.engine, "Peregrin Took")
        legend = self.add(game.engine, "Isamaru, Hound of Konda")
        other = self.add(game.engine, "Grizzly Bears")
        later_copy = self.add(game.engine, "Cackling Counterpart", zone="hand")
        self.start(game, source, took, legend, later_copy, mana={"R": 1, "C": 1, "U": 3, "W": 1})
        offer, = self.activation_actions(game, source)
        self.assertEqual({"GENERIC": 1, "R": 1}, offer["cost_summary"]["m"])
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:B", command)
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.act_ok(game, "A", command)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(self.tokens(game))

        seen_at_entry = {}

        def record_entry(host, creations, **kwargs):
            for creation in creations:
                for object_id in creation.objects:
                    seen_at_entry[object_id] = has_effective_haste(host, host.state.cards[object_id])
            return publish_token_creations(host, creations, **kwargs)

        with patch("quorune.token_creation.publish_token_creations", side_effect=record_entry):
            self.assertIsNone(self.resolve(game))
        created = self.tokens(game)
        self.assertEqual({"Spirit Token", "Food Token"}, {card.printed_name for card in created.values()})
        self.assertEqual(3, len(created))
        self.assertEqual(dict.fromkeys(created, False), seen_at_entry)
        self.assertTrue(all(has_effective_haste(game.engine, card) for card in created.values()))
        self.assertFalse(has_effective_haste(game.engine, game.state.cards[other.object_id]))
        game = self.replay(game, load=True)

        spirit = next(card for card in created.values() if card.printed_name == "Spirit Token")
        self.cast(game, "A", later_copy, [spirit.ref])
        self.assertIsNone(self.resolve(game))
        copies = [card for identity, card in self.tokens(game).items() if identity not in created]
        self.assertEqual({"Spirit Token", "Food Token"}, {card.printed_name for card in copies})
        self.assertTrue(all(not has_effective_haste(game.engine, card) for card in copies))

        self.attack(game, [(spirit, "B")])
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn)
        self.assertTrue(all(not has_effective_haste(game.engine, game.state.cards[oid]) for oid in created))
        self.replay(game, load=True)

    def test_actual_countered_channel_keeps_its_paid_discard_and_creates_no_haste(self):
        game = self.session(61258102)
        source = self.add(game.engine, SOKENZAN, zone="hand")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.start(game, source, stifle, mana={"R": 1, "C": 3})
        offer, = self.activation_actions(game, source)
        self.assertEqual({"GENERIC": 3, "R": 1}, offer["cost_summary"]["m"])
        self.act_ok(game, "A", {"action_id": offer["id"], "pay": "auto"})
        ability, = game.state.stack
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.cast(game, "B", stifle, [ability.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.tokens(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_post_entry_grant_failure_rolls_back_creation_and_can_retry(self):
        game = self.session(61258104)
        source = self.add(game.engine, SOKENZAN, zone="hand")
        self.start(game, source, mana={"R": 1, "C": 3})
        offer, = self.activation_actions(game, source)
        self.act_ok(game, "A", {"action_id": offer["id"], "pay": "auto"})
        command = {"action_id": "pass"}
        with patch("quorune.continuous_effect_state.create_resolution_continuous_effect",
                   side_effect=ValueError("Forced post-entry haste failure")):
            for _ in range(8):
                before = authoritative_state_hash(game.state)
                principal = game.pending_principals()[0]
                outcome = game.act(principal, command)
                if not outcome.ok:
                    self.assertIn("Forced post-entry haste failure", outcome.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertFalse(self.tokens(game))
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    break
            else:
                self.fail("The actual pending channel action did not reach the injected grant failure")
        outcome = game.act(principal, command)
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertEqual(2, len(self.tokens(game)))
        self.assertTrue(all(has_effective_haste(game.engine, card) for card in self.tokens(game).values()))
        self.replay(game, load=True)

    def test_actual_land_entry_and_red_mana_remain_independent_from_channel(self):
        game = self.session(61258103)
        source = self.add(game.engine, SOKENZAN, zone="hand")
        self.start(game, source)
        self.assertEqual([], self.activation_actions(game, source))
        land, = (action for action in self.actions(game) if action["id"] == "play-land:" + source.ref)
        self.act_ok(game, "A", {"action_id": land["id"]})
        current = game.state.cards[source.object_id]
        mana, = self.activation_actions(game, current)
        self.act_ok(game, "A", {"action_id": mana["id"], "pay": "auto"})
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertFalse(self.tokens(game))
        self.replay(game, load=True)

    def test_whole_original_requires_the_ordered_version_and_preserves_its_mana_sibling(self):
        record = self.db.lookup(SOKENZAN, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Sokenzan, Crucible of Defiance")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        source = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual({"mana_ability", "activated_ability"}, {node.kind for node in source.faces[0].nodes})
        program, = (p for p in semantics.programs_for_oracle(record.oracle_id)
                    if CREATED_TOKEN_HASTE_CAPABILITY in p.capability_dependencies)
        effect, = program.effects
        self.assertEqual(1, effect[CREATED_TOKEN_HASTE_FIELD])
        self.assertNotIn("Haste", effect["characteristics"].get("keywords", ()))
        self.assertEqual("hand", program.active_zone)
        for invalid in (True, 2, "1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                created_token_haste_closure({**effect, CREATED_TOKEN_HASTE_FIELD: invalid})
        deps = tuple(cap for cap in program.capability_dependencies if cap != CREATED_TOKEN_HASTE_CAPABILITY)
        without_haste = replace(program, capability_dependencies=deps,
            capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(without_haste, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{CREATED_TOKEN_HASTE_CAPABILITY}", bound["blockers"])
        for tail in (
            "It gains haste until end of turn.",
            "They gain trample until end of turn.",
            "They gain haste until your next turn.",
            "They gain haste until end of turn. Change the name of each card in your hand.",
        ):
            with self.subTest(tail=tail):
                changed = replace(record, oracle_text=record.oracle_text.replace("They gain haste until end of turn.", tail))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)
        with patch("quorune.compiler.token_templates._created_token_haste_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                record, capability_registry=self.registry, capability_profile=PROFILE,
            ).status)


class CastManaValueCreatedHasteTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Trial Ring Announcer"
    positive_spell = "Trial Cairn"
    zero_spell = "Trial Pebble"
    creature_spell = "Trial Runner"
    counter_spell = "Pause the Signal"
    source_rules = (
        "Whenever you cast a noncreature spell, create X 2/3 blue Drake Illusion creature tokens, "
        "where X is that spell's mana value. They gain haste until end of turn."
    )

    @classmethod
    def setUpClass(cls):
        import json

        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        path = Path(cls.temporary.name)
        rows = []
        for position, (name, types, cost, value, text) in enumerate((
            ("Trial Envoy", "Legendary Creature — Scout", "", 0, ""),
            ("Trial Valley", "Basic Land — Plains", "", 0, ""),
            (cls.source_name, "Enchantment", "{0}", 0, cls.source_rules),
            (cls.positive_spell, "Artifact", "{2}", 2, ""),
            (cls.zero_spell, "Artifact", "{0}", 0, ""),
            (cls.creature_spell, "Creature — Scout", "{2}", 2, ""),
            (cls.counter_spell, "Instant", "{0}", 0, "Counter target spell."),
        ), 1):
            card = {
                "oracle_id": f"c2215b4c-c885-409d-8f0e-f11d466a{position:04d}", "name": name,
                "type_line": types, "oracle_text": text or None, "mana_cost": cost,
                "cmc": value, "colors": [], "color_identity": [], "keywords": [], "layout": "normal",
                "legalities": {"commander": "legal"},
            }
            if "Creature" in types:
                card.update(power="1", toughness="3")
            if "Land" in types:
                card["produced_mana"] = ["W"]
            rows.append(card)
        definition = path / "original-cast-value-haste.json"
        definition.write_text(json.dumps({"schema_version": 1, "cards": rows, "rulings": []}), encoding="utf-8")
        database = path / "original-cast-value-haste.sqlite3"
        build_fixture_database(definition, database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Trial Envoy"
        cls.deck = DeckDefinition("Original cast value token results", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Trial Valley", 30),
        ], [commander])

    def _cast_scene(self, spell_name, *, actor="A", matching_cast=True):
        game = self.session(91921107)
        engine = game.engine
        observer = self.add(engine, self.source_name, ref="announcer")
        spell = self.add(engine, spell_name, seat=actor, zone="hand", ref="trial-spell")
        counter = self.add(engine, self.counter_spell, seat="B", zone="hand", ref="trial-counter")
        engine.create_token("A", name="Existing Drake Illusion", characteristics={
            "type_line": "Token Creature — Drake Illusion", "power": "2", "toughness": "3", "colors": ["U"],
        })
        prior, = (card.object_id for card in game.state.cards.values() if card.is_token)
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, observer)
        self.assert_closed(game, counter)
        self.prepare(game, actor=actor, active=actor, mana={"C": 2})
        self.checkpoint(game)
        self.cast_for(game, actor, spell)
        from quorune.cast_event_amounts import committed_cast_mana_value_facts

        triggers = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        self.assertEqual(int(matching_cast), len(triggers))
        spell_item, = (item for item in game.state.stack if item.card_object_id == spell.object_id)
        if matching_cast:
            trigger, = triggers
            self.assertEqual("spell.cast", trigger.context["event"])
            committed = committed_cast_mana_value_facts(trigger)
            self.assertEqual(spell_item.ref, committed["stack"])
            self.assertEqual(0 if spell_name == self.zero_spell else 2, committed["mana_value"])
        return game, spell, spell_item.ref, counter, prior

    def test_cast_value_haste_uses_original_countered_spell_and_replays_until_end_of_turn(self):
        game, spell, stack_ref, counter, prior = self._cast_scene(self.positive_spell)
        self.cast_for(game, "B", counter, [stack_ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.is_token and card.object_id != prior]
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(has_effective_haste(game.engine, card) for card in tokens))
        self.assertFalse(has_effective_haste(game.engine, game.state.cards[prior]))
        self.until(game, lambda session: session.state.active_player == "B" and session.state.step == "upkeep")
        for token in tokens:
            current = game.state.cards[token.object_id]
            self.assertEqual("battlefield", current.zone)
            self.assertFalse(has_effective_haste(game.engine, current))
        self.replay(game, load=True)

    def test_authenticated_zero_cast_has_no_publication_and_replays(self):
        game, _, _, _, prior = self._cast_scene(self.zero_spell)
        game = self.replay(game, load=True)
        with patch.object(game.engine, "create_token", wraps=game.engine.create_token) as publish:
            self.assertIsNone(self.resolve(game))
            publish.assert_not_called()
        self.assertEqual([prior], [card.object_id for card in game.state.cards.values() if card.is_token])
        self.assertFalse(has_effective_haste(game.engine, game.state.cards[prior]))
        self.replay(game, load=True)

    def test_creature_and_foreign_noncreature_cast_are_excluded(self):
        for spell, actor in ((self.creature_spell, "A"), (self.positive_spell, "B")):
            with self.subTest(spell=spell, actor=actor):
                game, _, _, _, prior = self._cast_scene(spell, actor=actor, matching_cast=False)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([prior], [card.object_id for card in game.state.cards.values() if card.is_token])
                self.replay(game, load=True)

    def test_cast_mana_value_prepositional_alias_uses_the_same_closed_effect(self):
        record = self.db.lookup(self.source_name)
        text = record.oracle_text.replace("that spell's mana value", "the mana value of that spell")
        reference = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        alias = compile_oracle_card(replace(record, oracle_text=text),
                                   capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", reference.status, reference.material_residuals)
        self.assertEqual("exact", alias.status, alias.material_residuals)
        original, = reference.faces[0].nodes
        alternate, = alias.faces[0].nodes
        self.assertEqual(original.effects, alternate.effects)
        self.assertEqual(original.event_condition, alternate.event_condition)
        self.assertEqual(original.capability_dependencies, alternate.capability_dependencies)

        for invalid_text in (
            text.replace("you cast a noncreature spell", "an opponent casts a noncreature spell"),
            text.replace("the mana value of that spell", "the mana spent to cast that spell"),
        ):
            with self.subTest(invalid_text=invalid_text):
                rejected = compile_oracle_card(replace(record, oracle_text=invalid_text),
                                               capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", rejected.status)

    def test_zero_skip_requires_exact_result_and_authenticated_event(self):
        from quorune.replacement.immutable import thaw_value
        from quorune.semantic_runtime.stack_effect_binding import _is_zero_cast_mana_value_haste

        game, _, _, _, _ = self._cast_scene(self.zero_spell)
        item = game.state.stack[-1]
        program = game.engine.semantics.get(item.semantic_key)
        raw, = program.effects
        bound = {**thaw_value(raw), "controller": "A", "quantity": 0}
        self.assertFalse(_is_zero_cast_mana_value_haste(game.engine, bound, raw, item))
        with patch.dict(item.context, {"currently_resolving": True}):
            self.assertTrue(_is_zero_cast_mana_value_haste(game.engine, bound, raw, item))
            missing = {key: value for key, value in raw.items() if key != CREATED_TOKEN_HASTE_FIELD}
            self.assertFalse(_is_zero_cast_mana_value_haste(game.engine, bound, missing, item))
            self.assertFalse(_is_zero_cast_mana_value_haste(game.engine, {**bound, "quantity": False}, raw, item))
            self.assertFalse(_is_zero_cast_mana_value_haste(game.engine, {**bound, "controller": "B"}, raw, item))
