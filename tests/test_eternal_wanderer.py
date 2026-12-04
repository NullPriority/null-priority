"""Native owner-timed loyalty and simultaneous controller-selected sacrifice."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_exile_return_model import OWNER_NEXT_END_STEP_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.keep_permanents_by_type import CONTROLLER_CREATURE_KEEP_CAPABILITY
from scripts.build_test_database import build_fixture_database


WANDERER = "The Eternal Wanderer"


class EternalWandererTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "eternal-wanderer.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/owner-timed-loyalty-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Wanderer loyalty", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 35),
        ], [commander])

    def card(self, game, original):
        return game.state.cards[original.object_id]

    def start(self, game, walker, *, mana=None):
        self.assert_closed(game, walker)
        self.prepare(game, mana=mana or {})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)

    def walker(self, game, *, seat="A", zone="battlefield"):
        walker = self.add(game.engine, WANDERER, seat=seat, zone=zone)
        if zone == "battlefield":
            walker.counters["loyalty"] = 5
        return walker

    def activate(self, game, walker, delta, targets=()):
        self.priority(game, "A")
        source = self.card(game, walker)
        ability, = [ability for ability in game.engine._activated_abilities(source) if ability.loyalty_delta == delta]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": list(targets)}
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(command["action_id"], [option["id"] for option in legal])
        before = source.counters["loyalty"]
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before + delta, self.card(game, walker).counters["loyalty"])
        return command

    def test_owner_next_end_step_keeps_the_exile_identity_after_controller_and_source_change(self):
        game = self.session(606_511_011)
        walker = self.walker(game, zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.counters["+1/+1"] = 2
        aura = self.add(game.engine, "Pacifism", seat="C")
        equipment = self.add(game.engine, "Bonesplitter", seat="B")
        for attachment in (aura, equipment):
            attach_objects(game.state.cards, attachment, target,
                           source_timestamp=attachment.zone_timestamp, players=game.state.players)
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        removal = self.add(game.engine, "Hero's Downfall", seat="D", zone="hand")
        for count in range(3):
            self.add(game.engine, "Swamp", seat="D", ref=f"source-removal-mana-{count}")
        self.start(game, walker, mana={"C": 6, "R": 1, "W": 2})
        self.cast(game, "A", walker)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, self.card(game, walker).counters["loyalty"])
        self.assertEqual("Legendary Planeswalker", game.engine._effective_card_data(self.card(game, walker))["type_line"])
        self.cast(game, "A", theft, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), (self.card(game, target).owner, self.card(game, target).controller))
        before = self.card(game, target).logical_object_id
        self.activate(game, walker, 1, [target.ref])
        self.assertIsNone(self.resolve(game))
        exiled = self.card(game, target)
        self.assertEqual("exile", exiled.zone)
        self.assertNotEqual(before, exiled.logical_object_id)
        exile_identity = exiled.logical_object_id
        self.assertEqual("graveyard", self.card(game, aura).zone)
        self.assertEqual(("battlefield", None), (self.card(game, equipment).zone, self.card(game, equipment).attached_to))
        timer, = game.state.delayed_triggers
        self.assertEqual({"step": "end_step", "player": "B"}, dict(timer.condition))
        self.cast_for(game, "D", removal, [walker.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.card(game, walker).zone)
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "A" and current.state.step == "end_step")
        self.assertEqual("exile", self.card(game, target).zone)
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "end_step")
        self.assertEqual("exile", self.card(game, target).zone)
        self.assertIsNone(self.resolve(game))
        returned = self.card(game, target)
        self.assertEqual(("B", "battlefield"), (returned.controller, returned.zone))
        self.assertNotIn(returned.logical_object_id, (before, exile_identity))
        self.assertFalse(returned.counters)
        self.replay(game, load=True)

    def test_zero_targets_are_legal_and_exiled_samurai_tokens_do_not_return(self):
        game = self.session(606_511_021)
        walker = self.walker(game)
        self.start(game, walker)
        zero = self.activate(game, walker, 0)
        self.assertIsNone(self.resolve(game))
        token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(("2", "2"), tuple(str(game.engine._numeric_stat(token.object_id, stat))
                                         for stat in ("power", "toughness")))
        self.assertIn("samurai", game.engine._type_parts(game.engine._effective_card_data(token)["type_line"])[1])
        self.assertIn("double strike", game.engine._combat_keywords(token))
        state = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", zero).ok)
        self.assertEqual(state, authoritative_state_hash(game.state))
        self.replay(game, load=True)

        token_game = self.session(606_511_022)
        token_walker = self.walker(token_game)
        bear = self.add(token_game.engine, "Grizzly Bears")
        token_ref, = token_game.engine.create_token("A", name="", copy_of=bear.ref)
        self.start(token_game, token_walker)
        self.activate(token_game, token_walker, 1, [token_ref])
        self.assertIsNone(self.resolve(token_game))
        self.assertFalse(any(card.ref == token_ref and card.zone == "battlefield"
                             for card in token_game.state.cards.values()))
        self.assertFalse(any(timer.active for timer in token_game.state.delayed_triggers))
        self.replay(token_game, load=True)

        empty_game = self.session(606_511_023)
        empty_walker = self.walker(empty_game)
        self.start(empty_game, empty_walker)
        self.activate(empty_game, empty_walker, 1)
        self.assertIsNone(self.resolve(empty_game))
        self.assertFalse(any(timer.active for timer in empty_game.state.delayed_triggers))
        self.replay(empty_game, load=True)

    def test_artifact_target_that_left_exile_is_never_returned_as_a_new_incarnation(self):
        game = self.session(606_511_024)
        walker = self.walker(game)
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        pull = self.add(game.engine, "Pull from Eternity", seat="C", zone="hand")
        self.add(game.engine, "Plains", seat="C")
        self.start(game, walker)
        self.activate(game, walker, 1, [artifact.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self.card(game, artifact).zone)
        self.cast_for(game, "C", pull, [self.card(game, artifact).ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.card(game, artifact).zone)
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.card(game, artifact).zone)
        self.replay(game, load=True)

    def keep_choice(self, game, affected, allowed, chosen):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertFalse(game.state.stack[-1].targets)
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual((affected, "creature"), (packet["ctx"]["affected"], packet["ctx"]["category"]))
        choice, = [row for row in packet["legal_actions"] if row["id"] == "choose"]
        self.assertEqual({card.ref for card in allowed}, set(choice["choice_schema"]["legal_refs"]))
        before = authoritative_state_hash(game.state)
        for actor, refs in (("D", [chosen.ref]), ("A", []), ("A", [chosen.ref, chosen.ref])):
            self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "cards": [chosen.ref]})
        self.assertTrue(result.ok, result.summary)

    def sacrifice_witness(self):
        game = self.session(606_511_031)
        walker = self.walker(game)
        own, sacrificed = [self.add(game.engine, "Grizzly Bears", ref=f"own-creature-{n}") for n in range(2)]
        bogle = self.add(game.engine, "Slippery Bogle", seat="B")
        myr = self.add(game.engine, "Darksteel Myr", seat="B")
        lone = self.add(game.engine, "Grizzly Bears", seat="C", ref="sole-creature")
        artifact = self.add(game.engine, "Sol Ring", seat="D")
        private = self.add(game.engine, "Plains", seat="D", zone="hand", ref="keep-control-private")
        self.start(game, walker)
        self.activate(game, walker, -4)
        self.keep_choice(game, "A", (own, sacrificed), own)
        game = self.replay(game, load=True)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.keep_choice(game, "B", (bogle, myr), bogle)
        self.assertEqual(("battlefield", "battlefield"), (self.card(game, sacrificed).zone, self.card(game, myr).zone))
        sacrificed_by = {self.card(game, sacrificed).logical_object_id: "A", self.card(game, myr).logical_object_id: "B"}
        self.keep_choice(game, "C", (lone,), lone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "graveyard"), (self.card(game, sacrificed).zone, self.card(game, myr).zone))
        self.assertEqual(("battlefield",) * 4, tuple(self.card(game, card).zone for card in (own, bogle, lone, artifact)))
        sacrifice_events = [event for event in game.state.events if event.code == "choice.sacrifice"]
        self.assertEqual(1, len(sacrifice_events))
        self.assertEqual({sacrificed.ref, myr.ref}, set(sacrifice_events[0].details["objects"]))
        from quorune.turn_history import current_turn_history_events

        departures = current_turn_history_events(game.state.turn_history, turn_sequence=game.state.turn_sequence,
                                                 kind="permanent_sacrificed")
        self.assertEqual(sacrificed_by, {event.object_incarnation: event.actor for event in departures})
        self.replay(game, load=True)

    def test_resolving_controller_keeps_one_for_each_player_and_sacrifices_simultaneously(self):
        self.sacrifice_witness()

    def test_one_creature_can_attack_the_wanderer_and_others_can_attack_elsewhere(self):
        game = self.session(606_511_041)
        walker = self.walker(game, seat="B")
        creatures = [self.add(game.engine, "Grizzly Bears", ref=f"attacker-{n}") for n in range(2)]
        for creature in creatures:
            creature.acquired_control_turn_count = -1
        self.start(game, walker)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        invalid = {"action_id": "attack", "attackers": {creature.ref: walker.ref for creature in creatures}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.attack(game, [(creatures[0], walker.ref), (creatures[1], "C")])
        self.assertEqual((walker.ref, "C"), tuple(self.card(game, creature).attacking for creature in creatures))
        self.replay(game, load=True)

    def test_exact_target_and_choice_shape_fail_closed(self):
        game = self.session(606_511_051)
        walker = self.walker(game)
        self.assert_closed(game, walker)
        capabilities = (OWNER_NEXT_END_STEP_CAPABILITY, CONTROLLER_CREATURE_KEEP_CAPABILITY)
        programs = game.engine.semantics.programs_for_oracle(walker.oracle_id)
        for capability in capabilities:
            program, = [program for program in programs if capability in program.capability_dependencies]
            deps = tuple(key for key in program.capability_dependencies if key != capability)
            forged = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            self.assertFalse(bind_semantic_program_runtime(forged, capability_registry=self.registry,
                                                            profile="commander_review")["strict"])
        original = self.db.lookup(WANDERER)
        for oracle in (
            original.oracle_text.replace("up to one target artifact or creature", "up to two target artifacts or creatures"),
            original.oracle_text.replace("choose a creature that player controls", "that player chooses a creature they control"),
        ):
            self.assertTrue(compile_oracle_card(replace(original, oracle_text=oracle),
                capability_registry=self.registry).material_residuals)

    def test_wrong_chooser_mutation_is_killed(self):
        from quorune.rules.keep_permanents_by_type import KeepPermanentsByType

        with patch.object(KeepPermanentsByType, "chooser", side_effect=lambda controller, affected: affected):
            with self.assertRaises(AssertionError):
                self.sacrifice_witness()

    def test_wrong_end_step_mutation_is_killed(self):
        from quorune import linked_exile_return

        original = linked_exile_return.schedule_delayed_trigger

        def next_any_end_step(host, **fields):
            if fields.get("label") == "Return linked exiled objects":
                fields = {**fields, "condition": {"step": "end_step"}}
            return original(host, **fields)

        with patch.object(linked_exile_return, "schedule_delayed_trigger", side_effect=next_any_end_step):
            with self.assertRaises(AssertionError):
                self.test_owner_next_end_step_keeps_the_exile_identity_after_controller_and_source_change()
