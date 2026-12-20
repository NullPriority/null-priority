"""Copy the real dying creature from its sealed battlefield snapshot."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.destroyed_creature_copy import DESTROYED_CREATURE_COPY_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class DestroyedCreatureHalfCopiesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "destroyed-creature-half-copies.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "actual-card-play-and-fixed-cleanup-limit-cards.json",
            fixtures / "destroyed-creature-half-copies-cards.json",
            fixtures / "enchanted-player-static-cards.json",
            *[fixtures / name for name in ('activation-paid-creature-subtype-cards.json', 'activation-paid-result-slot-cards.json', 'activation-public-state-cards.json', 'attack-declaration-power-cards.json')],
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed death snapshots", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_exact_original_rejects_an_undeclared_death_copy_owner(self):
        bind, registry = register_card(self.db, self.registry, "Saw in Half")
        self.assertTrue(bind["strict_capability_ready"], bind["blockers"])
        program, = registry.programs_for_oracle(bind["oracle_id"])
        self.assertIn(DESTROYED_CREATURE_COPY_CAPABILITY, program.capability_dependencies)
        reduced = tuple(cap for cap in program.capability_dependencies if cap != DESTROYED_CREATURE_COPY_CAPABILITY)
        without = replace(program, capability_dependencies=reduced,
                          capability_closure=self.registry.closure(reduced, profile="commander_review").to_dict())
        runtime = bind_semantic_program_runtime(without, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(runtime["strict"], runtime)

    def _resolve_negative_copy(self, seed):
        game = self.session(seed)
        effect = self.add(game.engine, "Saw in Half", zone="hand")
        weaken = self.add(game.engine, "Disfigure", zone="hand")
        original = self.add(game.engine, "Char-Rumbler", seat="C")
        game.engine.change_control(original.object_id, "B", reason="Prepare borrowed creature")
        for card in (effect, weaken, original):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "B": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", weaken, [original.ref], reserve={"C": 2, "B": 1})
        self.resolve_top(game)
        self.assertEqual((-3, 1), tuple(game.engine._numeric_stat(original.object_id, s) for s in ("power", "toughness")))
        self.cast_for(game, "A", effect, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
        copies = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(copies), "Both committed death copies must enter")
        for card in copies:
            self.assertEqual(("B", "B"), (card.owner, card.controller))
            self.assertEqual(("-1", "1"), tuple(card.annotations["copy_overrides"][k] for k in ("power", "toughness")))
            self.assertEqual((-1, 1), tuple(game.engine._numeric_stat(card.object_id, s) for s in ("power", "toughness")))
            self.assertIn("double strike", {i.casefold() for i in game.engine._effective_card_data(card)["keywords"]})
        return game

    def test_actual_negative_last_known_stats_use_the_borrowing_controller_and_replay(self):
        game = self._resolve_negative_copy(70790001)
        self.replay(game, load=True)

    def test_destruction_death_omission_mutant_loses_both_actual_copies(self):
        from quorune import destruction

        owner = destruction.destroy_permanent_refs
        def without_death(*args, **kwargs):
            result = owner(*args, **kwargs)
            return replace(result, died_object_ids=())
        with patch.object(destruction, "destroy_permanent_refs", side_effect=without_death):
            with self.assertRaisesRegex(AssertionError, "Both committed death copies must enter"):
                self._resolve_negative_copy(70790002)

    def test_actual_indestructible_and_redirected_destruction_never_copy(self):
        for redirect in (False, True):
            with self.subTest(redirect=redirect):
                game = self.session(70790005 + redirect)
                spell = self.add(game.engine, "Saw in Half", zone="hand")
                self.assert_closed(game, spell)
                if redirect:
                    replacement = self.add(game.engine, "Rest in Peace", seat="D")
                    self.assert_closed(game, replacement)
                target = self.add(game.engine, "Grizzly Bears" if redirect else "Darksteel Myr", seat="B")
                self.prepare(game, mana={"C": 2, "B": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [target.ref])
                self.resolve_top(game)
                self.assertEqual("exile" if redirect else "battlefield", game.state.cards[target.object_id].zone)
                self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_actual_copiable_aura_uses_the_death_controller_for_two_replayable_entries(self):
        from quorune.continuous_effect_model import (ContinuousEffect, ContinuousEffectDuration,
            ContinuousEffectOrigin, ContinuousObjectIdentity, ContinuousOperation, Layer)
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.record import authoritative_state_hash

        game = self.session(70790007)
        source = self.add(game.engine, "Saw in Half", zone="hand")
        original = self.add(game.engine, "Pacifism", seat="B", ref="copiable-aura-destruction-model")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-attachment")
        second = self.add(game.engine, "Grizzly Bears", seat="B", ref="second-attachment")
        identity = ContinuousObjectIdentity(original.object_id, original.logical_object_id)
        for layer, sublayer, operations in (
            (Layer.TYPE, "4", (ContinuousOperation("set_types", ["Creature"], field="card_types"),
                               ContinuousOperation("set_types", [], field="subtypes"))),
            (Layer.POWER_TOUGHNESS, "7b", (ContinuousOperation("set_power_toughness", [3, 5]),)),
        ):
            commit_continuous_effect(game.state, ContinuousEffect(
                effect_id=f"fixture:noncopiable-animation:{sublayer}", source_id=original.object_id,
                layer=layer, sublayer=sublayer, timestamp=game.engine._next_zone_timestamp(),
                operations=operations, origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN, locked_objects=(identity,),
            ))
        self.assert_closed(game, source)
        self.assert_closed(game, original)
        self.prepare(game, mana={"C": 2, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source, [original.ref])
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "aura.entry")
        self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
        game = self.replay(game, load=True)
        for attachment in (first, second):
            decision = game.state.pending_decision
            self.assertEqual(("aura.entry", ["B"]), (decision.kind, decision.actors))
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            before = authoritative_state_hash(game.state)
            command = {"action_id": "choose", "aura_target": attachment.ref}
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:B", command)
            self.assertTrue(result.ok, result.summary)
        copies = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(copies))
        self.assertEqual({"B"}, {card.controller for card in copies})
        self.assertEqual({first.object_id, second.object_id}, {card.attached_to for card in copies})
        self.assertEqual({"Pacifism"}, {game.engine.display_name(card.object_id) for card in copies})
        self.replay(game, load=True)

class HofriGhostforgeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        support = {"Generic Bound Commander", "Generic Bound Plains"}
        base["cards"] = [row for row in base["cards"] if row["name"] in support]
        assert {row["name"] for row in base["cards"]} == support
        base["cards"].append({
            "name": "Nightmare Shepherd", "oracle_id": "b8ee0dfc-f588-43b6-ab96-f3a3c58a8a3d",
            "mana_cost": "{2}{B}{B}", "cmc": 4.0, "type_line": "Enchantment Creature — Demon",
            "colors": ["B"], "color_identity": ["B"], "keywords": ["Flying"], "layout": "normal",
            "legalities": {"commander": "legal"}, "power": "4", "toughness": "4",
            "oracle_text": (
                "Flying\nWhenever another nontoken creature you control dies, you may exile it. "
                "If you do, create a token that's a copy of that creature, except it's 1/1 and it's "
                "a Nightmare in addition to its other types."
            ),
        })
        base["rulings"] = []
        base_path = folder / "support.json"
        base_path.write_text(json.dumps(base), encoding="utf-8")
        database = folder / "hofri-ghostforge.sqlite3"
        build_fixture_database([base_path, fixtures / "hofri-ghostforge-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Tokens linked to a committed exile", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def spirits(self, game):
        return tuple(card for card in game.state.cards.values()
                     if card.zone == "battlefield" and card.is_token
                     and "spirit" in game.engine._effective_type_parts(card)[1])

    def reject(self, game, seat, action):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, action)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def leave(self, game, spell, token):
        from quorune.rules.linked_death_token_copy import LEAVE_EVENT

        self.cast(game, "B", spell, [token.ref])
        self.resolve_top(game)
        departure, = tuple(item for item in game.state.stack if item.source_object_id == token.object_id)
        self.assertEqual(LEAVE_EVENT, game.engine.semantics.get(departure.semantic_key).event)
        self.assertIsNone(self.resolve(game))

    def test_optional_death_copy_requires_original_choice_and_scope(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.linked_death_token_copy import DEATH_EVENT

        card = self.db.lookup("Nightmare Shepherd", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        producer, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                     if program.event == DEATH_EVENT)
        offer, = producer.effects
        self.assertEqual("offer_optional_effect", offer["op"])
        child, = offer["effects"]
        for malformed in (child, {**offer, "player": "$opponent"},
                          {**offer, "effects": [{**child, "power": True}]}):
            with self.assertRaises(ValueError):
                from quorune.rules.linked_death_token_copy import linked_death_token_copy_program_dependencies
                linked_death_token_copy_program_dependencies(replace(producer, effects=(malformed,)))
        for old, new in (("you may exile", "exile"), ("1/1", "2/2"), ("another nontoken", "a")):
            edited = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(
                edited, capability_registry=self.registry, capability_profile="commander_review",
            ).status)

    def test_optional_death_copy_uses_prior_values_only_after_exile(self):
        from quorune.rules.linked_death_token_copy import TOKEN_LINK

        for index, mode in enumerate(("apply", "decline", "removed")):
            with self.subTest(mode=mode):
                game = self.session(707_021_190 + index)
                source = self.add(game.engine, "Nightmare Shepherd")
                victim = self.add(game.engine, "Grizzly Bears")
                victim.counters["+1/+1"] = 3
                victim.tapped = True
                kill = self.add(game.engine, "Murder", zone="hand")
                cremation = self.add(game.engine, "Cremate", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "B": 2})
                game.state.players["B"].mana_pool.update({"B": 1, "U": 1})
                game.state.config.semantic_policy = "trusted_only"
                self.checkpoint(game)
                self.cast(game, "A", kill, [victim.ref])
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                if mode == "removed":
                    self.cast(game, "B", cremation, [victim.ref])
                else:
                    self.assertIsNotNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                    self.reject(game, "B", {"action_id": "choose", "choice": "apply"})
                    self.reject(game, "A", {"action_id": "choose", "choice": "bad"})
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "choice": mode})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if mode == "decline" else "exile",
                                 game.state.cards[victim.object_id].zone)
                tokens = [obj for obj in game.state.cards.values() if obj.zone == "battlefield" and obj.is_token]
                self.assertEqual(int(mode == "apply"), len(tokens))
                if tokens:
                    token, = tokens
                    self.assertFalse(token.tapped)
                    self.assertFalse(token.counters)
                    self.assertNotIn(TOKEN_LINK, token.annotations)
                    self.assertTrue({"bear", "nightmare"} <= set(game.engine._effective_type_parts(token)[1]))
                    self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, key)
                                                   for key in ("power", "toughness")))
                    self.cast(game, "B", bounce, [token.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                self.replay(game, load=True)

    def test_actual_hofri_uses_simultaneous_death_lki_with_source_gone_and_returns_to_owner(self):
        from quorune.rules.linked_death_token_copy import TOKEN_LINK

        game = self.session(707_021_158)
        source = self.add(game.engine, "Hofri Ghostforge")
        victim = self.add(game.engine, "Elvish Visionary", seat="B")
        opponent = self.add(game.engine, "Grizzly Bears", seat="C")
        other_exile = self.add(game.engine, "Grizzly Bears", seat="D", zone="exile", ref="UNRELATED-EXILE")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.engine.change_control(victim.object_id, "A", reason="Prepare a borrowed nontoken creature")
        victim.counters["+1/+1"] = 2
        victim.tapped = True
        for card in (source, victim, wrath, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 2})
        game.state.players["B"].mana_pool["U"] = 1
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        hand_size = len(game.state.players["A"].zones["hand"])
        self.cast(game, "A", wrath)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "exile", "graveyard"),
                         tuple(game.state.cards[card.object_id].zone for card in (source, victim, opponent)))
        token, = self.spirits(game)
        self.assertEqual(("A", "A"), (token.owner, token.controller))
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, key) for key in ("power", "toughness")))
        self.assertFalse(token.tapped)
        self.assertFalse(token.counters)
        self.assertEqual(hand_size, len(game.state.players["A"].zones["hand"]), "The copied ETB draws")
        self.assertEqual(victim.object_id, token.annotations[TOKEN_LINK]["cards"][0]["identity"]["object_id"])
        game = self.replay(game, load=True)
        self.leave(game, bounce, token)
        self.assertIn(victim.object_id, game.state.players["B"].zones["graveyard"])
        self.assertNotIn(victim.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual("exile", game.state.cards[other_exile.object_id].zone)
        self.replay(game, load=True)

    def test_actual_hofri_doubled_tokens_share_link_but_later_copies_and_reexile_do_not(self):
        from quorune.rules.linked_death_token_copy import TOKEN_LINK

        game = self.session(707_021_159)
        source = self.add(game.engine, "Hofri Ghostforge")
        victim = self.add(game.engine, "Grizzly Bears")
        season = self.add(game.engine, "Doubling Season")
        kill = self.add(game.engine, "Murder", zone="hand")
        clone = self.add(game.engine, "Cackling Counterpart", zone="hand")
        cremation = self.add(game.engine, "Cremate", seat="B", zone="hand")
        bounces = tuple(self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"RETURN-{i}")
                        for i in range(3))
        for card in (source, season, kill, clone, cremation):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "B": 2, "U": 2})
        game.state.players["B"].mana_pool.update({"U": 3, "B": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", kill, [victim.ref], reserve={"C": 1, "U": 2})
        self.assertIsNone(self.resolve(game))
        first, second = self.spirits(game)
        self.assertEqual(first.annotations[TOKEN_LINK]["cards"], second.annotations[TOKEN_LINK]["cards"])
        self.assertEqual(3, game.engine._numeric_stat(first.object_id, "power"))
        self.assertIn("haste", game.engine._combat_keywords(first))
        initial_exile = game.state.cards[victim.object_id].logical_object_id

        self.cast(game, "A", clone, [first.ref])
        self.assertIsNone(self.resolve(game))
        copies = [card for card in self.spirits(game) if card.object_id not in {first.object_id, second.object_id}]
        self.assertEqual(2, len(copies))
        game = self.replay(game, load=True)
        self.leave(game, bounces[0], copies[0])
        self.assertEqual(initial_exile, game.state.cards[victim.object_id].logical_object_id)
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        self.leave(game, bounces[1], first)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.cast(game, "B", cremation, [victim.ref])
        self.assertIsNone(self.resolve(game))
        reexiled = game.state.cards[victim.object_id].logical_object_id
        self.assertNotEqual(initial_exile, reexiled)
        self.leave(game, bounces[2], second)
        self.assertEqual(("exile", reexiled),
                         (game.state.cards[victim.object_id].zone, game.state.cards[victim.object_id].logical_object_id))
        self.replay(game, load=True)

    def test_actual_hofri_never_copies_unavailable_deaths_or_graveyard_replacements(self):
        for replacement in (False, True):
            with self.subTest(replacement=replacement):
                game = self.session(707_021_160 + replacement)
                source = self.add(game.engine, "Hofri Ghostforge")
                victim = self.add(game.engine, "Grizzly Bears")
                kill = self.add(game.engine, "Murder", zone="hand")
                cremation = self.add(game.engine, "Cremate", seat="B", zone="hand")
                if replacement:
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace", seat="C"))
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "B": 2})
                game.state.players["B"].mana_pool["B"] = 1
                game.state.config.semantic_policy = "trusted_only"
                self.checkpoint(game)
                self.cast(game, "A", kill, [victim.ref])
                self.resolve_top(game)
                if replacement:
                    self.assertFalse(game.state.stack)
                else:
                    self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                    self.assertEqual(1, len(game.state.stack))
                    self.reject(game, "D", {"action_id": "cast:" + cremation.ref, "targets": [victim.ref], "pay": "auto"})
                    self.cast(game, "B", cremation, [victim.ref])
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                self.assertFalse(self.spirits(game))
                self.replay(game, load=True)

    def test_actual_hofri_copies_battlefield_clone_values_and_links_its_physical_card(self):
        from quorune.rules.linked_death_token_copy import TOKEN_LINK

        game = self.session(707_021_162)
        source = self.add(game.engine, "Hofri Ghostforge")
        original = self.add(game.engine, "Clone", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        kill = self.add(game.engine, "Murder", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for card in (source, original, kill, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "U": 1, "B": 2})
        game.state.players["B"].mana_pool["U"] = 1
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", original, reserve={"C": 1, "B": 2})
        self.assertEqual("replacement.order", self.resolve(game).kind)
        option = next(option["id"] for option in game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                      if model.ref in option["id"] and not option["id"].startswith("decline:"))
        chosen = game.act("pilot:A", {"action_id": "choose", "replacement": option})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Grizzly Bears", game.engine.display_name(original.object_id))
        self.cast(game, "A", kill, [original.ref])
        self.assertIsNone(self.resolve(game))
        token, = self.spirits(game)
        self.assertEqual("Grizzly Bears", game.engine.display_name(token.object_id))
        identity, = token.annotations[TOKEN_LINK]["cards"]
        self.assertEqual(original.object_id, identity["identity"]["object_id"])
        self.assertEqual("Clone", game.state.cards[original.object_id].printed_name)
        self.leave(game, bounce, token)
        self.assertEqual("graveyard", game.state.cards[original.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
        self.replay(game, load=True)

    def test_hofri_requires_its_complete_original_producer_and_copiable_child(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.linked_death_token_copy import CAPABILITY, DEATH_EVENT, LEAVE_EVENT

        card = self.db.lookup("Hofri Ghostforge", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = {program.event: program for program in semantics.programs_for_oracle(card.oracle_id)}
        producer = programs[DEATH_EVENT]
        child = programs[LEAVE_EVENT]
        self.assertEqual(child.key, producer.effects[0]["return_ability"]["value"]["semantic_key"])
        self.assertTrue(child.provenance["granted_only"])
        for program in (producer, child):
            deps = tuple(value for value in program.capability_dependencies if value != CAPABILITY)
            closure = self.registry.closure(deps, profile="commander_review").to_dict() if deps else None
            stripped = replace(program, capability_dependencies=deps, capability_closure=closure)
            self.assertFalse(bind_semantic_program_runtime(
                stripped, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for change in ("a token creature", "a nontoken creature"):
            text = card.oracle_text.replace("another nontoken creature", change)
            self.assertNotEqual("exact", compile_oracle_card(
                replace(card, oracle_text=text), capability_registry=self.registry, capability_profile="commander_review",
            ).status)
        with patch("quorune.compiler.linked_death_token_copy.linked_death_token_copy_nodes", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                            capability_profile="commander_review").status)


class VaultbornTyrantNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ

        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / 'tests/fixtures'
        database = Path(cls.temporary.name) / 'vaultborn-tyrant.sqlite3'
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json', fixtures / 'dealt-damage-recipient-cards.json',
            Path(environ.get('QUORUNE_VAULTBORN_TEST_FIXTURE', fixtures / 'vaultborn-tyrant-cards.json')),
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = 'Isamaru, Hound of Konda'
        cls.deck = DeckDefinition('Source death copy', [
            DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], [commander])

    def session(self, seed):
        game = super().session(seed)
        game.state.config.semantic_policy = 'trusted_only'
        return game

    def assert_entry_gain_and_draw(self, game, *, seat='A'):
        item, = game.state.stack
        self.assertEqual((seat, 'triggered_ability'), (item.controller, item.kind))
        initial_life = game.state.players[seat].life
        hand_before = set(game.state.players[seat].zones['hand'])
        self.resolve_top(game)
        self.assertEqual(initial_life + 3, game.state.players[seat].life)
        drawn, = set(game.state.players[seat].zones['hand']) - hand_before
        return game.state.cards[drawn].ref

    def test_actual_vaultborn_entry_reads_effective_power_and_draw_stays_private(self):
        game = self.session(70792101)
        tyrant = self.add(game.engine, 'Vaultborn Tyrant', zone='hand')
        anthem = self.add(game.engine, "Gaea's Anthem")
        small = self.add(game.engine, 'Grizzly Bears', zone='hand')
        courser = self.add(game.engine, 'Centaur Courser', zone='hand')
        endless = self.add(game.engine, 'Endless One', zone='hand')
        actor_only = self.add(game.engine, 'Unsummon', seat='B', zone='hand')
        for card in (tyrant, anthem, endless, actor_only):
            self.assert_closed(game, card)
        self.prepare(game, mana={'G': 8, 'C': 18})
        game.state.players['B'].mana_pool['U'] = 1
        self.checkpoint(game)

        before = sum(game.state.players['A'].mana_pool.values())
        self.cast(game, 'A', tyrant)
        self.assertEqual(before - 7, sum(game.state.players['A'].mana_pool.values()))
        self.assertEqual(6, game.state.players['A'].mana_pool['G'])
        self.resolve_top(game)
        self.assertIn('trample', game.engine._combat_keywords(game.state.cards[tyrant.object_id]))
        own_draw = self.assert_entry_gain_and_draw(game)
        self.cast(game, 'A', small)
        self.resolve_top(game)
        self.assertEqual(3, game.engine._numeric_stat(small.object_id, 'power'))
        self.assertFalse(game.state.stack)

        self.cast(game, 'A', courser)
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(courser.object_id, 'power'))
        self.cast(game, 'B', actor_only, [courser.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[courser.object_id].zone)
        removed_draw = self.assert_entry_gain_and_draw(game)

        self.priority(game, 'A')
        result = game.act('pilot:A', {'action_id': 'cast:' + endless.ref, 'x': 3, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(3, game.state.cards[endless.object_id].counters['+1/+1'])
        self.assertEqual(4, game.engine._numeric_stat(endless.object_id, 'power'))
        counter_draw = self.assert_entry_gain_and_draw(game)
        for seat in 'BCD':
            seen = json.dumps(game.packet('pilot:' + seat, full=True))
            for ref in (own_draw, removed_draw, counter_draw):
                self.assertNotIn(ref, seen)
        self.replay(game, load=True)

    def test_actual_borrowed_vaultborn_death_copies_copiable_values_then_cannot_recurse(self):
        from quorune.record import authoritative_state_hash

        game = self.session(70792103)
        tyrant = self.add(game.engine, 'Vaultborn Tyrant', seat='B')
        steal = self.add(game.engine, 'Act of Treason', zone='hand')
        blocker = self.add(game.engine, 'Darksteel Sentinel', seat='C')
        murder = self.add(game.engine, 'Murder', seat='C', zone='hand', ref='first-tyrant-murder')
        second_murder = self.add(game.engine, 'Murder', seat='C', zone='hand', ref='second-tyrant-murder')
        hidden = self.add(game.engine, 'Unsummon', seat='D', zone='hand', ref='vaultborn-fourth-seat-private')
        for index in range(6):
            self.add(game.engine, 'Swamp', seat='C', ref=f'vaultborn-swamp-{index}')
        tyrant.counters['+1/+1'] = 2
        for card in (tyrant, steal, blocker, murder):
            self.assert_closed(game, card)
        self.prepare(game, mana={'C': 2, 'R': 1})
        self.checkpoint(game)

        self.cast(game, 'A', steal, [tyrant.ref])
        self.resolve_top(game)
        self.assertEqual(('B', 'A'), (game.state.cards[tyrant.object_id].owner,
                                     game.state.cards[tyrant.object_id].controller))
        self.attack(game, [(tyrant, 'C')])
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.blockers')
        block = {'action_id': 'block', 'blocks': {blocker.ref: tyrant.ref}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D', block).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act('pilot:C', block)
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.damage')
        result = game.act('pilot:A', {'a': 'dmg', 'assignments': [
            {'source': tyrant.ref, 'target': blocker.ref, 'amount': 3},
            {'source': tyrant.ref, 'target': 'C', 'amount': 5},
        ]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(35, game.state.players['C'].life)
        old = game.state.cards[tyrant.object_id]
        self.assertEqual((True, 3), (old.tapped, old.marked_damage))
        original = old.logical_object_id

        self.cast(game, 'C', murder, [tyrant.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[tyrant.object_id].zone)
        trigger, = game.state.stack
        self.assertEqual(('A', []), (trigger.controller, trigger.targets))
        self.assertEqual(original, trigger.context['card_object_identity'])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == 'battlefield')
        self.assertEqual(('A', 'A', 'Vaultborn Tyrant'), (token.owner, token.controller, token.printed_name))
        data = game.engine._effective_card_data(token)
        types, subtypes, _ = game.engine._type_parts(data['type_line'])
        self.assertEqual(({'artifact', 'creature'}, {'dinosaur'}), (set(types), set(subtypes)))
        self.assertEqual((6, 6), tuple(game.engine._numeric_stat(token.object_id, stat) for stat in ('power', 'toughness')))
        self.assertEqual((False, 0, {}), (token.tapped, token.marked_damage, token.counters))
        self.assertNotIn('haste', game.engine._combat_keywords(token))
        self.assertEqual('{5}{G}{G}', data['mana_cost'])
        draw = self.assert_entry_gain_and_draw(game)

        self.cast(game, 'C', second_murder, [token.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertFalse(any(card.is_token and card.zone == 'battlefield' for card in game.state.cards.values()))
        self.assertEqual(43, game.state.players['A'].life)
        for seat in 'ABC':
            self.assertNotIn(hidden.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        for seat in 'BCD':
            self.assertNotIn(draw, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.replay(game, load=True)

    def test_source_death_copy_scope_and_malformed_receipts_fail_closed(self):
        from types import SimpleNamespace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.linked_death_token_copy import (
            SOURCE_DEATH_COPY_CAPABILITY, source_death_copy_program_dependencies, source_death_copy_reference,
        )
        from quorune.token_copy_recipes import TokenCopyRecipeError

        row = self.db.lookup('Vaultborn Tyrant')
        line = row.oracle_text.splitlines()[-1]
        ir = compile_oracle_card(row, capability_registry=self.registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if SOURCE_DEATH_COPY_CAPABILITY in node.capability_dependencies)
        self.assertEqual('creature.dies.self', node.event)
        valid = {'event': node.event, 'active_zone': node.active_zone, 'effects': node.effects,
                 'target_schema': None, 'cost_schema': None, 'handlers': (), 'event_condition': node.event_condition,
                 'capability_dependencies': node.capability_dependencies, 'provenance': {'template_id': node.template_id}}
        self.assertIn(SOURCE_DEATH_COPY_CAPABILITY, source_death_copy_program_dependencies(SimpleNamespace(**valid)))
        for mutation in (
            {'event_condition': {'all': [node.event_condition['all'][0]]}},
            {'event': 'creature.dies'},
            {'effects': ()},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                source_death_copy_program_dependencies(SimpleNamespace(**{**valid, **mutation}))
        for altered in (line.replace("if it's not a token, ", ""), line.replace('an artifact', 'an enchantment'),
                        line.replace('this creature', 'another creature'), line + ' Draw a card.'):
            compiled = compile_oracle_card(replace(row, oracle_text=altered), capability_registry=self.registry)
            self.assertFalse(any(SOURCE_DEATH_COPY_CAPABILITY in ability.capability_dependencies
                                 for face in compiled.faces for ability in face.nodes))
        values = {'name': 'A different copied creature', 'power': '9', 'toughness': '6',
                  'type_line': 'Creature — Giant'}
        snapshot = {'oracle_id': 'different-model', 'printed_name': values['name'],
                    'characteristics': values, 'annotations': {'copied_from': 'source', 'copy_overrides': values}}
        facts = {'token': False, 'card': 'public source', 'card_object_identity': 'source@1',
                 'from': 'battlefield', 'to': 'graveyard', 'copiable_snapshot': snapshot}
        context = {'event': 'creature.dies', 'source_logical_object_id': 'source@1', 'event_context': facts}
        original = source_death_copy_reference(SimpleNamespace(source_object_id='source', context=context))
        self.assertEqual(values, original['snapshot']['characteristics'])
        for mutation in ({'token': True}, {'token': 0}, {'card_object_identity': 'source@2'},
                         {'to': 'exile'}, {'copiable_snapshot': None}):
            with self.subTest(mutation=mutation), self.assertRaises(TokenCopyRecipeError):
                source_death_copy_reference(SimpleNamespace(source_object_id='source',
                    context={**context, 'event_context': {**facts, **mutation}}))

    def test_actual_vaultborn_copied_entry_and_source_death_use_original_models(self):
        game = self.session(70792104)
        model = self.add(game.engine, 'Vaultborn Tyrant', seat='B')
        clone = self.add(game.engine, 'Clone', zone='hand')
        return_spell = self.add(game.engine, 'Unsummon', zone='hand')
        kill = self.add(game.engine, 'Murder', seat='C', zone='hand')
        self.assert_closed(game, model)
        self.assert_closed(game, clone)
        self.prepare(game, mana={'C': 3, 'U': 2})
        game.state.players['C'].mana_pool.update({'C': 1, 'B': 2})
        self.checkpoint(game)

        self.cast_for(game, 'A', clone, reserve={'U': 1})
        decision = self.resolve(game)
        self.assertEqual('replacement.order', decision.kind)
        option = next(row for row in game.packet('pilot:A', full=True)['decision']['ctx']['options']
                      if model.ref in row['id'] and not row['id'].startswith('decline:'))
        result = game.act('pilot:A', {'action_id': 'choose', 'replacement': option['id']})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda current: current.state.pending_decision.kind == 'priority' and bool(current.state.stack))
        self.assertEqual('Vaultborn Tyrant', game.engine.display_name(clone.object_id))
        self.assertFalse(game.state.cards[clone.object_id].is_token)
        self.assert_entry_gain_and_draw(game)
        self.assertEqual(40, game.state.players['B'].life)

        self.cast(game, 'C', kill, [clone.ref])
        self.resolve_top(game)
        self.assertEqual('Clone', game.engine.display_name(clone.object_id))
        self.assertEqual('graveyard', game.state.cards[clone.object_id].zone)
        self.resolve_top(game)
        copy, = (card for card in game.state.cards.values() if card.is_token and card.zone == 'battlefield')
        self.assertEqual('Vaultborn Tyrant', game.engine.display_name(copy.object_id))
        self.assertEqual('A', copy.controller)
        self.assertIn('artifact', game.engine._type_parts(game.engine._effective_card_data(copy)['type_line'])[0])
        self.assert_entry_gain_and_draw(game)
        self.assertEqual(46, game.state.players['A'].life)

        self.cast(game, 'A', return_spell, [model.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[model.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_source_death_copy_dependency_and_compiler_omission_fail_closed(self):
        from quorune.compiler import token_copy_templates
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.linked_death_token_copy import SOURCE_DEATH_COPY_CAPABILITY
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        record = self.db.lookup('Vaultborn Tyrant')
        self.assertEqual('exact', compile_oracle_card(record, capability_registry=self.registry).status)
        source = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        row = next(cap for cap in source['capabilities'] if cap['id'] == SOURCE_DEATH_COPY_CAPABILITY)
        row.update(status='blocked', blockers=['death-copy authority withdrawn'])
        registry = CapabilityRegistry(source)
        declarations = read_evidence_document(ROOT / 'platform/capability-evidence-declarations.json')
        index = build_index(registry_value=source, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        withdrawn = compile_oracle_card(record, capability_registry=registry)
        self.assertNotEqual('exact', withdrawn.status)
        self.assertTrue(any(SOURCE_DEATH_COPY_CAPABILITY in blocker
                            for residual in withdrawn.material_residuals for blocker in residual.blockers))
        with (
            patch('quorune.compiler.early_typed_event_nodes._LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE', None),
            patch.object(token_copy_templates, 'source_death_copy_node', return_value=None),
        ):
            mutant = compile_oracle_card(record, capability_registry=self.registry)
        self.assertNotEqual('exact', mutant.status)
