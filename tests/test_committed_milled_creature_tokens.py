"""Actual simultaneous Mill and its committed public creature card results."""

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
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_mill_cards import (
    MILL_COMBAT_CREATURE_CAPABILITY, MillOneCreatureToHand, optional_combat_creature_mill_effect,
    MILL_TOWN_LAND_CAPABILITY, MillOneLandToHandWithTownLife,
)
from quorune.rules.milled_creature_tokens import MILLED_CREATURE_TOKEN_CAPABILITY, MilledCreatureTokens
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
BARROWGOYF = "Barrowgoyf"
TOWN_GREETER = "Town Greeter"
TOWN = "Gohn, Town of Ruin"


class CommittedMilledCreatureTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "committed-milled-creature-tokens.sqlite3"
        fixture = ROOT / "tests/fixtures/committed-milled-creature-tokens-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Announced Mill and committed Zombies", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def ready(self, game, *cards, x):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana={"B": 2, **({"C": x} if x else {})})
        self.checkpoint(game)

    def empty_libraries(self, game):
        for seat in "ABCD":
            for object_id in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(object_id, "hand", reason="Prepare a short library", log=False)

    def top(self, game, seat, name, suffix="top"):
        card = self.add(game.engine, name, seat=seat, zone="library", ref=f"dread-library-{seat}-{suffix}")
        card.known_to = []
        card.revealed_to = []
        return card

    def assert_hidden(self, game, cards):
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for card in cards:
                self.assertNotIn(card.ref, packet)
                self.assertNotIn(card.object_id, packet)

    def cast_x(self, game, spell, amount):
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        result = game.act("pilot:A", {"action_id": offer["id"], "x": amount, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(amount, game.state.stack[-1].x_value)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def assert_zombies(self, game, count):
        tokens = [card for card in game.state.cards.values()
                  if card.zone == "battlefield" and card.is_token and card.printed_name == "Zombie Token"]
        self.assertEqual(count, len(tokens))
        for token in tokens:
            self.assertEqual(("A", "A", True), (token.owner, token.controller, token.tapped))
            self.assertEqual((2, 2), tuple(game.engine._numeric_stat(token.object_id, kind) for kind in ("power", "toughness")))

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def goyf_combat(self, seed, *, shield=0, library="mixed", replacement=False, response=False):
        from test_damage_prevention_shields import DamagePreventionShieldTests

        game = self.session(seed)
        self.empty_libraries(game)
        source = self.add(game.engine, BARROWGOYF)
        source.acquired_control_turn_count = -1
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="goyf-preexisting-creature")
        self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="goyf-grave-land")
        self.add(game.engine, "Dread Summons", seat="C", zone="graveyard", ref="goyf-grave-sorcery")
        self.add(game.engine, "Tormod's Crypt", seat="D", zone="graveyard", ref="goyf-grave-artifact")
        if replacement:
            exile = self.add(game.engine, "Rest in Peace", seat="C")
            self.assert_closed(game, exile)
        murder = None
        if response:
            murder = self.add(game.engine, "Murder", seat="B", zone="hand")
            self.assert_closed(game, murder)
            for index in range(3):
                self.add(game.engine, "Swamp", seat="B", ref=f"goyf-response-swamp-{index}")
        if shield:
            DamagePreventionShieldTests.shield(self, game.engine, remaining=shield)
        top_cards = {
            "empty": (),
            "short": (("Plains", "short-library"),),
            "land": tuple(("Plains", f"land-only-{index}") for index in range(4)),
            "mixed": (("Grizzly Bears", "first-creature"), ("Plains", "land"),
                      ("Grizzly Bears", "second-creature"), ("Grizzly Bears", "outside-cohort")),
        }
        own = tuple(self.top(game, "A", name, label) for name, label in top_cards[library])
        game.state.players["A"].zones["library"][:] = [card.object_id for card in reversed(own)]
        foreign = self.top(game, "D", "Grizzly Bears", "foreign-hidden-creature")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        self.assertEqual((4, 5), tuple(game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")))
        self.assertTrue({"deathtouch", "lifelink"} <= game.engine._combat_keywords(source))
        self.attack(game, [(source, "B")])
        return game, source, old, own, foreign, murder

    def goyf_mill_offer(self, game, source, damage, murder=None, *, can_mill=True):
        self.until(game, lambda current: any(item.source_object_id == source.object_id for item in current.state.stack))
        trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual((damage, "B", True), tuple(trigger.context[key] for key in ("amount", "target", "combat")))
        self.assertEqual((40 + damage, 40 - damage), tuple(game.state.players[seat].life for seat in "AB"))
        if murder is not None:
            self.cast_for(game, "B", murder, [source.ref])
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        pending = self.resolve(game)
        if not can_mill:
            self.assertIsNone(pending)
            return
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual({"apply", "decline"}, self.committed_mill_choices(game))

    def committed_mill_choices(self, game):
        legal = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        return set(legal[0]["choice_schema"]["legal_values"])

    def choose_committed_mill(self, game, value):
        applied = game.act("pilot:A", {"action_id": "choose", "choice": value})
        self.assertTrue(applied.ok, applied.summary)

    def test_barrowgoyf_uses_prevented_combat_amount_after_source_departure_and_replays_exact_cohort(self):
        game, source, old, own, foreign, murder = self.goyf_combat(76353100, shield=1, response=True)
        self.goyf_mill_offer(game, source, 3, murder)
        self.assert_hidden(game, (*own, foreign))
        self.reject(game, "B", {"action_id": "choose", "choice": "apply"})
        self.choose_committed_mill(game, "apply")
        first, land, second, outside = own
        self.assertEqual({"decline", f"card:{first.ref}", f"card:{second.ref}"}, self.committed_mill_choices(game))
        self.assertEqual(("graveyard", "graveyard", "graveyard", "library"),
                         tuple(game.state.cards[card.object_id].zone for card in own))
        self.assert_hidden(game, (outside, foreign))
        game = self.replay(game, load=True)
        for excluded in (old, land, outside, foreign):
            self.reject(game, "A", {"action_id": "choose", "choice": f"card:{excluded.ref}"})
        self.reject(game, "B", {"action_id": "choose", "choice": f"card:{first.ref}"})
        self.choose_committed_mill(game, f"card:{first.ref}")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("hand", "graveyard", "graveyard", "library"),
                         tuple(game.state.cards[card.object_id].zone for card in own))
        results = [(event.details["player"], event.details["count"])
                   for event in game.state.events if event.code == "card.mill"]
        self.assertEqual([("A", 3)], results)
        self.replay(game, load=True)

    def test_barrowgoyf_offers_neither_second_choice_after_decline_nor_empty_mill(self):
        for index, library in enumerate(("mixed", "empty", "short", "land")):
            with self.subTest(library=library):
                game, source, old, own, foreign, _murder = self.goyf_combat(76353110 + index, library=library)
                can_mill = len(own) >= 4
                self.goyf_mill_offer(game, source, 4, can_mill=can_mill)
                if can_mill:
                    self.choose_committed_mill(game, "apply" if library == "land" else "decline")
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
                if library == "land":
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in own))
                    self.assert_hidden(game, (foreign,))
                else:
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in own))
                    self.assert_hidden(game, (*own, foreign))
                self.replay(game, load=True)

    def test_barrowgoyf_chooses_current_creature_from_face_up_replacement_and_can_decline(self):
        for take in (True, False):
            with self.subTest(take=take):
                game, source, old, own, foreign, _murder = self.goyf_combat(
                    76353120 + take, shield=3, replacement=True,
                )
                self.goyf_mill_offer(game, source, 1)
                self.choose_committed_mill(game, "apply")
                found = own[0]
                self.assertEqual({"decline", f"card:{found.ref}"}, self.committed_mill_choices(game))
                self.assertEqual("exile", game.state.cards[found.object_id].zone)
                self.assertFalse(game.state.cards[found.object_id].face_down)
                game = self.replay(game, load=True)
                self.choose_committed_mill(game, f"card:{found.ref}" if take else "decline")
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if take else "exile", game.state.cards[found.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
                self.assert_hidden(game, (*own[1:], foreign))
                self.replay(game, load=True)

    def test_barrowgoyf_fully_prevented_combat_has_no_trigger_and_preserves_life(self):
        game, source, _old, own, foreign, _murder = self.goyf_combat(76353130, shield=4)
        self.until(game, lambda current: current.state.phase_index >= 9)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual((40, 40), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in own))
        self.assert_hidden(game, (*own, foreign))
        self.replay(game, load=True)

    def test_barrowgoyf_complete_trigger_is_source_spanned_and_rejects_missing_or_widened_authority(self):
        card = self.db.lookup(BARROWGOYF, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt.self")
        self.assertEqual(card.oracle_text.splitlines()[-1], trigger.text)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(optional_combat_creature_mill_effect(), trigger.effects[0])
        self.assertIn(MILL_COMBAT_CREATURE_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual(MillOneCreatureToHand(), MillOneCreatureToHand.from_dict(MillOneCreatureToHand().to_dict()))
        report, semantics = register_card(self.db, self.registry, BARROWGOYF)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (row for row in semantics.programs_for_oracle(card.oracle_id) if row.event == "damage.dealt.self")
        deps = tuple(dep for dep in program.capability_dependencies if dep != MILL_COMBAT_CREATURE_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + MILL_COMBAT_CREATURE_CAPABILITY, bound["blockers"])
        for previous, altered in (
            ("combat damage to a player", "damage to a player"),
            ("combat damage to a player", "combat damage to a planeswalker"),
            ("mill that many cards", "mill four cards"),
            ("put a creature card from among them", "put a land card from among them"),
            ("into your hand", "onto the battlefield"),
        ):
            with self.subTest(altered=altered):
                malformed = replace(card, oracle_text=card.oracle_text.replace(previous, altered))
                self.assertNotEqual("exact", compile_oracle_card(malformed, capability_registry=self.registry,
                                                               capability_profile=PROFILE).status)
        with patch("quorune.rules.committed_mill_cards.uses_combat_creature_mill", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                           capability_profile=PROFILE).status)

    def town_setup(self, seed, *, replacement=False, short=False):
        game = self.session(seed)
        self.empty_libraries(game)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, TOWN_GREETER, zone="hand")
        town = self.top(game, "A", TOWN, "town-receipt")
        land = self.top(game, "A", "Plains", "ordinary-land-receipt")
        old = self.add(game.engine, TOWN, zone="graveyard", ref="town-preexisting-graveyard")
        creature = self.top(game, "A", "Grizzly Bears", "milled-creature") if not short else None
        outside = self.top(game, "A", TOWN, "unmilled-town") if not short else None
        foreign = self.top(game, "D", TOWN, "opponent-town")
        if replacement:
            exile = self.add(game.engine, "Rest in Peace", seat="C")
            self.assert_closed(game, exile)
        order = (town, land) if short else (town, land, creature,
                 self.top(game, "A", "Tormod's Crypt", "milled-artifact"), outside)
        game.state.players["A"].zones["library"][:] = [card.object_id for card in reversed(order)]
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1, "G": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual({"decline", f"card:{town.ref}", f"card:{land.ref}"}, self.committed_mill_choices(game))
        self.assertEqual(40, game.state.players["A"].life)
        return game, town, land, old, creature, outside, foreign

    def test_town_greeter_only_actual_milled_town_to_hand_grants_life(self):
        for index, selection in enumerate(("town", "land", "decline")):
            with self.subTest(selection=selection):
                game, town, land, old, creature, outside, foreign = self.town_setup(76353200 + index)
                for excluded in (old, creature, outside, foreign):
                    self.reject(game, "A", {"action_id": "choose", "choice": f"card:{excluded.ref}"})
                self.reject(game, "B", {"action_id": "choose", "choice": f"card:{town.ref}"})
                self.assert_hidden(game, (outside, foreign))
                if selection == "town":
                    game = self.replay(game, load=True)
                picked = {"town": f"card:{town.ref}", "land": f"card:{land.ref}", "decline": "decline"}[selection]
                self.choose_committed_mill(game, picked)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(42 if selection == "town" else 40, game.state.players["A"].life)
                self.assertEqual("hand" if selection == "town" else "graveyard", game.state.cards[town.object_id].zone)
                self.assertEqual("hand" if selection == "land" else "graveyard", game.state.cards[land.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
                self.assert_hidden(game, (outside, foreign))
                self.replay(game, load=True)

    def test_town_greeter_short_mill_retains_face_up_exiled_town_for_hand(self):
        game, town, land, _old, _creature, _outside, foreign = self.town_setup(76353210, replacement=True, short=True)
        self.assertEqual("exile", game.state.cards[town.object_id].zone)
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.assert_hidden(game, (foreign,))
        self.choose_committed_mill(game, f"card:{town.ref}")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[town.object_id].zone)
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_town_greeter_redirected_hand_move_replays_without_life(self):
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, town, _land, _old, _creature, outside, foreign = self.town_setup(76353220)
        collect = zone_replacements.collect_zone_change_replacement_effects
        alternatives = tuple(
            ReplacementEffect(
                effect_id=f"fixture:town-hand-{zone}", source_id="fixture:town-hand",
                event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                conditions={"origin": {"eq": "graveyard"}, "destination": {"eq": "hand"}},
                operations=(SetField("destination", zone),),
            )
            for zone in ("exile", "library")
        )

        def redirected(host, **kwargs):
            return (*collect(host, **kwargs), *alternatives)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=redirected):
            self.choose_committed_mill(game, f"card:{town.ref}")
            pending = game.state.pending_decision
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual("graveyard", game.state.cards[town.object_id].zone)
            self.assertEqual(40, game.state.players["A"].life)
            game = self.replay(game, load=True)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            exile, = (row["id"] for row in options if "town-hand-exile" in row["id"])
            command = {"action_id": "choose", "replacement": exile}
            self.reject(game, "D", command)
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("exile", game.state.cards[town.object_id].zone)
            self.assertEqual(40, game.state.players["A"].life)
            self.assert_hidden(game, (outside, foreign))
            self.replay(game, load=True)

    def test_town_greeter_stale_original_town_does_not_move_or_grant_life(self):
        game, town, _land, _old, _creature, _outside, _foreign = self.town_setup(76353230)
        original = game.state.cards[town.object_id].logical_object_id
        game.engine.move_card(town.object_id, "exile", reason="Stale choice witness", log=False)
        game.engine.move_card(town.object_id, "graveyard", reason="Stale choice witness", log=False)
        current = game.state.cards[town.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.checkpoint(game)
        self.choose_committed_mill(game, f"card:{town.ref}")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[town.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_town_greeter_full_entry_trigger_requires_committed_land_and_town_authority(self):
        card = self.db.lookup(TOWN_GREETER, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual("permanent.enter.self", trigger.event)
        self.assertEqual(MillOneLandToHandWithTownLife().effect(), trigger.effects[0])
        self.assertIn(MILL_TOWN_LAND_CAPABILITY, trigger.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, TOWN_GREETER)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        deps = tuple(dep for dep in program.capability_dependencies if dep != MILL_TOWN_LAND_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + MILL_TOWN_LAND_CAPABILITY, bound["blockers"])
        for previous, altered in (
            ("a land card", "a creature card"), ("a Town card", "a Gate card"),
            ("gain 2 life", "gain 3 life"), ("from among them", "from your graveyard"),
        ):
            with self.subTest(altered=altered):
                malformed = replace(card, oracle_text=card.oracle_text.replace(previous, altered))
                self.assertNotEqual("exact", compile_oracle_card(malformed, capability_registry=self.registry,
                                                               capability_profile=PROFILE).status)
        with patch("quorune.rules.committed_mill_cards.uses_town_land_mill", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                           capability_profile=PROFILE).status)

    def test_paid_x_counts_public_creatures_with_short_libraries_and_a_real_library_replacement(self):
        game = self.session(76353001)
        self.empty_libraries(game)
        spell = self.add(game.engine, "Dread Summons", zone="hand")
        crypt = self.add(game.engine, "Tormod's Crypt")
        a = self.top(game, "A", "Plains")
        noncreature = self.top(game, "B", "Plains", "bottom")
        creature = self.top(game, "B", "Grizzly Bears")
        redirected = self.top(game, "C", "Blightsteel Colossus")
        self.ready(game, spell, crypt, redirected, x=2)
        self.cast_x(game, spell, 2)
        self.assert_hidden(game, (a, noncreature, creature, redirected))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[a.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual("library", game.state.cards[redirected.object_id].zone)
        amounts = {event.details["player"]: event.details["count"] for event in game.state.events if event.code == "card.mill"}
        self.assertEqual({"A": 1, "B": 2, "C": 1, "D": 0}, amounts)
        self.assert_zombies(game, 1)
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in rows if row["id"].startswith(f"activate:{crypt.ref}:"))
        result = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[creature.object_id].zone)
        self.assert_zombies(game, 1)
        self.replay(game, load=True)

    def test_paid_replacement_choice_preserves_hidden_tops_and_replay_with_no_creature_in_graveyard(self):
        game = self.session(76353002)
        self.empty_libraries(game)
        spell = self.add(game.engine, "Dread Summons", zone="hand")
        top = self.top(game, "C", "Grizzly Bears")
        leyline = self.add(game.engine, "Leyline of the Void", seat="B")
        rest = self.add(game.engine, "Rest in Peace", seat="D")
        self.ready(game, spell, leyline, rest, x=1)
        libraries = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"}
        self.cast_x(game, spell, 1)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        self.assertEqual(libraries, {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"})
        self.assert_hidden(game, (top,))
        self.assert_zombies(game, 0)
        game = self.replay(game, load=True)
        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        self.reject(game, "B", command)
        self.reject(game, "C", {**command, "replacement": "unoffered"})
        result = game.act("pilot:C", command)
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(game)
        if pending is not None:
            self.assertEqual("replacement.order", pending.kind)
            principal = game.pending_principals()[0]
            options = game.packet(principal, full=True)["decision"]["ctx"]["options"]
            result = game.act(principal, {"action_id": "choose", "replacement": options[0]["id"]})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assert_zombies(game, 0)
        self.replay(game, load=True)

    def test_paid_zero_does_not_move_or_expose_a_top_card_or_create_tokens(self):
        game = self.session(76353003)
        spell = self.add(game.engine, "Dread Summons", zone="hand")
        top = self.top(game, "B", "Grizzly Bears")
        self.ready(game, spell, x=0)
        libraries = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"}
        self.cast_x(game, spell, 0)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(libraries, {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"})
        self.assert_hidden(game, (top,))
        self.assert_zombies(game, 0)
        self.replay(game, load=True)

    def test_complete_original_uses_only_declared_x_and_independent_public_receipt_authority(self):
        cap = MILLED_CREATURE_TOKEN_CAPABILITY
        report, programs = register_card(self.db, self.registry, "Dread Summons")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = (row for row in programs.programs_for_oracle(report["oracle_id"])
                    if cap in row.capability_dependencies)
        effect, = program.effects
        self.assertEqual("all_active_players", effect["scope"])
        self.assertEqual(CastXAmountSpec().to_dict(), dict(effect["count"]))
        self.assertIs(MilledCreatureTokens.from_dict(effect["followup"]).token["tapped"], True)
        deps = tuple(key for key in program.capability_dependencies if key != cap)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", result["blockers"])
        card = self.db.lookup("Dread Summons", fuzzy=False)
        candidates = [replace(card, mana_cost="{2}{B}{B}")]
        for before, after in (("Each player", "Each opponent"), ("a graveyard this way", "exile this way"),
                              ("a tapped", "an untapped"), ("creature token.", "creature token. Rewrite history.")):
            candidates.append(replace(card, oracle_text=card.oracle_text.replace(before, after)))
        for candidate in candidates:
            lowered = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", lowered.status)
