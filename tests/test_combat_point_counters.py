"""Native point-counter mana and both combat directions of the original Stadium."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_mana_results import FIXED_MANA_POINT_COUNTER_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_point_counters import (
    COMBAT_POINT_COUNTER_CAPABILITY, POINT_COUNTER_OBSERVATION, point_combat_condition,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


STADIUM = "Strixhaven Stadium"
PROFILE = "commander_review"


class CombatPointCounterTests(InheritedNativeFixture, unittest.TestCase):
    attack_for = AttachmentDamageFixture.attack_for

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "combat-point-counter.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "nonartifact-nonblack-mass-destruction-cards.json",
            fixtures / "event-damage-source-cards.json",
            fixtures / "all-kind-counter-cards.json",
            fixtures / "combat-point-counter-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Stadium point counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_complete_original_requires_tapped_mana_and_two_exact_individual_damage_directions(self):
        card = self.db.lookup(STADIUM, fuzzy=False)
        args = dict(capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        admitted, semantics = register_card(self.db, self.registry, STADIUM)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        all_programs = semantics.programs_for_oracle(card.oracle_id)
        mana, = (p for p in all_programs if FIXED_MANA_POINT_COUNTER_CAPABILITY in p.capability_dependencies)
        incoming, = (p for p in all_programs if p.event == "damage.dealt" and p.effects[0]["op"] == "remove_counters")
        outgoing, = (p for p in all_programs if p.event == "damage.dealt" and p.effects[0]["op"] == "place_counters")
        for program, direction in ((incoming, False), (outgoing, True)):
            self.assertEqual(point_combat_condition(outbound=direction), program.event_condition)
            self.assertNotIn("one_or_more_event_batch", program.coverage)
        self.assertIn(COMBAT_POINT_COUNTER_CAPABILITY, outgoing.capability_dependencies)
        deps = tuple(dependency for dependency in mana.capability_dependencies
                     if dependency != FIXED_MANA_POINT_COUNTER_CAPABILITY)
        for changed in (
            replace(mana, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
            replace(incoming, event_condition=outgoing.event_condition),
            replace(outgoing, coverage=(*outgoing.coverage, "one_or_more_event_batch")),
            replace(outgoing, effects=tuple(reversed(outgoing.effects))),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        for before, after in (("ten or more", "eleven or more"), ("to an opponent", "to a creature"),
                              ("damage to you", "damage to a player")):
            with self.subTest(after=after):
                modified = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertNotEqual("exact", compile_oracle_card(modified, **args).status)

    def accept(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def activation(self, game, seat, source):
        self.priority(game, seat)
        packet = game.packet("pilot:" + seat, full=True)["decision"]
        return next(action["id"] for action in packet["ctx"]["legal"]["actions"]
                    if action["id"].startswith(f"activate:{source.ref}:"))

    def attacker(self, game, ref, *, seat="A"):
        card = self.add(game.engine, "Grizzly Bears", ref=ref, seat=seat)
        card.acquired_control_turn_count = -1
        return card

    def points(self, game, stadium):
        return game.state.cards[stadium.object_id].counters.get("point", 0)

    def proof_combat_crossing(self):
        game = self.session(12298011)
        stadium = self.add(game.engine, STADIUM)
        stadium.counters.update({"point": 8, "charge": 2})
        first = self.attacker(game, "stadium-first-at-b")
        second = self.attacker(game, "stadium-second-at-b")
        third = self.attacker(game, "stadium-only-at-c")
        healer = self.add(game.engine, "Samite Healer", seat="B")
        healer.acquired_control_turn_count = -1
        for card in (stadium, healer):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)

        command = {"action_id": self.activation(game, "A", stadium), "mana_output": {"C": 1}}
        self.reject(game, "D", command)
        self.accept(game, "A", command)
        self.assertTrue(game.state.cards[stadium.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertEqual(9, self.points(game, stadium))
        self.assertFalse(game.state.stack)

        self.attack(game, [(first, "B"), (second, "B"), (third, "C")])
        self.accept(game, "B", {"action_id": self.activation(game, "B", healer), "targets": ["B"], "pay": "auto"})
        self.resolve_top(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "replacement.order")
        self.assertEqual(["B"], list(game.state.pending_decision.actors))
        game = self.replay(game, load=True)
        choice_context = game.packet("pilot:B", full=True)["decision"]["ctx"]
        choice = choice_context["options"][0]["id"]
        events = choice_context["prevention_allocations"][choice]["events"]
        self.assertEqual(2, len(events))
        command = {"action_id": "choose", "replacement": choice,
                   "prevention_allocation": {events[0]["event_id"]: 1}}
        self.reject(game, "A", command)
        self.accept(game, "B", command)
        self.until(game, lambda current: current.state.pending_decision.kind == "trigger.order")
        occurrences = [item for group in game.state.pending_trigger_batches for item in group.items]
        self.assertEqual(["B", "B", "C"], sorted(item.event_facts["target"] for item in occurrences))
        self.assertEqual(3, len({item.event_facts["source"] for item in occurrences}))
        self.assertEqual([37, 38], [game.state.players[seat].life for seat in "BC"])
        ordered = sorted(occurrences, key=lambda item: item.event_facts["target"])
        self.accept(game, "A", {"action_id": "order", "triggers": [item.ref for item in ordered]})
        self.assertEqual("C", game.state.stack[-1].context["target"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertNotIn("C", game.engine.active_seats)
        self.assertIn("B", game.engine.active_seats)
        self.assertEqual({"charge": 2}, game.state.cards[stadium.object_id].counters)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual({"point": 2, "charge": 2}, game.state.cards[stadium.object_id].counters)
        self.replay(game, load=True)

    def test_tap_and_partial_combat_keep_each_damage_occurrence_and_only_its_actual_loser(self):
        self.proof_combat_crossing()

    def test_actual_received_damage_removes_only_one_point_and_never_checks_the_loss_threshold(self):
        game = self.session(12298021)
        stadium = self.add(game.engine, STADIUM)
        stadium.counters.update({"point": 11, "charge": 2})
        inbound = self.attacker(game, "stadium-foreign-attacker", seat="B")
        self.assert_closed(game, stadium)
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda current: current.state.active_player == "B"
                   and current.state.pending_decision.kind == "combat.attackers")
        self.attack_for(game, "B", [(inbound, "A")])
        self.until(game, lambda current: self.trigger_count(current, stadium) == 1)
        self.assertEqual("A", game.state.stack[-1].context["target"])
        self.assertNotIn(POINT_COUNTER_OBSERVATION, game.state.stack[-1].context)
        self.resolve_top(game)
        self.assertEqual({"point": 10, "charge": 2}, game.state.cards[stadium.object_id].counters)
        self.assertEqual(38, game.state.players["A"].life)
        self.assertEqual({"A", "B", "C", "D"}, set(game.engine.active_seats))
        self.replay(game, load=True)

    def test_departed_source_keeps_its_final_threshold_and_never_places_on_another_object(self):
        for count in (9, 10):
            with self.subTest(count=count):
                game = self.session(12298030 + count)
                stadium = self.add(game.engine, STADIUM)
                stadium.counters["point"] = count
                body = self.attacker(game, "stadium-attack-before-source-loss")
                removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                for index in range(2):
                    self.add(game.engine, "Plains", seat="B", ref=f"stadium-source-removal-mana-{index}")
                for card in (stadium, removal):
                    self.assert_closed(game, card)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(body, "B")])
                self.until(game, lambda current: self.trigger_count(current, stadium) == 1)
                self.cast_for(game, "B", removal, [stadium.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[stadium.object_id].zone)
                observed = game.state.stack[-1].context[POINT_COUNTER_OBSERVATION]
                self.assertEqual(count, observed["departure_count"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(count < 10, "B" in game.engine.active_seats)
                self.replay(game, load=True)

    def test_mana_point_replacement_keeps_tap_and_payment_atomic_for_direct_and_automatic_uses(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                game = self.session(12298050 + automatic)
                stadium = self.add(game.engine, STADIUM)
                stadium.counters["point"] = 8
                spell = self.add(game.engine, "Sol Ring", zone="hand")
                for index in range(2):
                    season = self.add(game.engine, "Doubling Season", ref=f"stadium-mana-doubler-{index}")
                    self.assert_closed(game, season)
                self.assert_closed(game, stadium)
                self.prepare(game)
                self.checkpoint(game)
                if automatic:
                    self.cast_for(game, "A", spell)
                else:
                    self.accept(game, "A", {"action_id": self.activation(game, "A", stadium), "mana_output": {"C": 1}})
                self.assertEqual("replacement.order", game.state.pending_decision.kind)
                self.assertFalse(game.state.cards[stadium.object_id].tapped)
                self.assertEqual(8, self.points(game, stadium))
                self.assertEqual(0, game.state.players["A"].mana_pool["C"])
                self.assertEqual("hand", game.state.cards[spell.object_id].zone)
                game = self.replay(game, load=True)
                context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                choose = {"action_id": "choose", "replacement": context["options"][0]["id"]}
                self.reject(game, "B", choose)
                self.accept(game, "A", choose)
                self.assertTrue(game.state.cards[stadium.object_id].tapped)
                self.assertEqual(12, self.points(game, stadium))
                self.assertEqual(0 if automatic else 1, game.state.players["A"].mana_pool["C"])
                self.assertEqual(4, len(game.engine.active_seats))
                if automatic:
                    self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_mutation_that_omits_the_post_placement_threshold_is_detected(self):
        with patch("quorune.rules.combat_point_counters.point_game_loss_bound_results", return_value=()):
            with self.assertRaises(AssertionError):
                self.proof_combat_crossing()


class NestManaAndSacrificedCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "nest-mana-and-sacrificed-counters.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "nest-mana-sacrificed-counter-cards.json",
                                fixtures / "revel-treasure-upkeep-cards.json",
                                fixtures / "ability-source-counter-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Nest and sacrificed counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def doll(self, game, *, ref="original-doll", ready=True):
        doll = self.add(game.engine, "Twitching Doll", ref=ref)
        if ready:
            doll.acquired_control_turn_count = -1
        self.assert_closed(game, doll)
        return doll

    def start(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def doll_actions(self, game, doll):
        decision = game.packet("pilot:A", full=True)["decision"]
        return [row for row in decision["ctx"]["legal"]["actions"]
                if row["id"].startswith("activate:" + doll.ref + ":")]

    def doll_action(self, game, doll, *, mana):
        action, = (row for row in self.doll_actions(game, doll) if bool(row.get("mana_ability")) is mana)
        return action["id"]

    def submit_doll(self, game, action, **fields):
        result = game.act("pilot:A", {"action_id": action, **fields})
        self.assertTrue(result.ok, result.summary)

    def stockpile_action(self, game, stockpile, *, sacrifice):
        ability, = (ability for ability in game.engine._activated_abilities(game.state.cards[stockpile.object_id])
                    if ability.mana_ability and ability.sacrifice_source is sacrifice)
        action_id = f"activate:{stockpile.ref}:{ability.ability_id}"
        self.assertTrue(any(row["id"] == action_id for row in self.doll_actions(game, stockpile)))
        return action_id

    def test_stockpile_ordinary_and_automatic_mana_share_the_stash_replacement_and_replay(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                game = self.session(122605301 + int(automatic))
                stockpile = self.add(game.engine, "Glittering Stockpile")
                stockpile.counters["charge"] = 2
                untap = self.add(game.engine, "Twiddle", zone="hand")
                shock = self.add(game.engine, "Shock", zone="hand")
                self.assert_closed(game, stockpile)
                for index in range(2):
                    doubler = self.add(game.engine, "Doubling Season", ref=f"stash-doubler-{index}")
                    self.assert_closed(game, doubler)
                self.start(game, mana={"U": 1})
                if automatic:
                    self.cast_for(game, "A", shock, ["B"])
                else:
                    self.submit_doll(game, self.stockpile_action(game, stockpile, sacrifice=False))
                self.assertEqual("replacement.order", game.state.pending_decision.kind)
                self.assertFalse(game.state.cards[stockpile.object_id].tapped)
                self.assertEqual({"charge": 2}, game.state.cards[stockpile.object_id].counters)
                self.assertEqual(0, game.state.players["A"].mana_pool["R"])
                game = self.replay(game, load=True)
                selection = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
                before = authoritative_state_hash(game.state)
                wrong_player = game.act("pilot:B", {"action_id": "choose", "replacement": selection})
                self.assertFalse(wrong_player.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.submit_doll(game, "choose", replacement=selection)
                current = game.state.cards[stockpile.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual({"charge": 2, "stash": 4}, current.counters)
                self.assertEqual(0 if automatic else 1, game.state.players["A"].mana_pool["R"])
                if automatic:
                    self.assertEqual("stack", game.state.cards[shock.object_id].zone)
                    self.resolve_top(game)
                    self.assertEqual(38, game.state.players["B"].life)
                self.cast(game, "A", untap, [stockpile.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.submit_doll(game, "choose", choice="untap")
                action = self.stockpile_action(game, stockpile, sacrifice=True)
                before = authoritative_state_hash(game.state)
                forged = game.act("pilot:A", {"action_id": action, "mana_output": {"G": 6}})
                self.assertFalse(forged.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.submit_doll(game, action, mana_output={"G": 4})
                self.assertEqual("graveyard", game.state.cards[stockpile.object_id].zone)
                self.assertEqual(4, game.state.players["A"].mana_pool["G"])
                self.replay(game, load=True)

    def test_stockpile_mana_requires_the_exact_unmodified_tap_shape(self):
        from quorune.fixed_mana_results import FIXED_MANA_STASH_COUNTER_CAPABILITY

        card = self.db.lookup("Glittering Stockpile", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        stash, = (node for face in ir.faces for node in face.nodes
                  if FIXED_MANA_STASH_COUNTER_CAPABILITY in node.capability_dependencies)
        self.assertEqual("stash", stash.handlers[0]["ability"]["result"]["counter_name"])
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        activation, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                       if FIXED_MANA_STASH_COUNTER_CAPABILITY in program.capability_dependencies)
        dependencies = tuple(cap for cap in activation.capability_dependencies if cap != FIXED_MANA_STASH_COUNTER_CAPABILITY)
        changed = replace(activation, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)["strict"])
        for old, new in (("Add {R}.", "Add {G}."),
                         ("a stash counter on this artifact", "two stash counters on this artifact")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new, 1))
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile_oracle_card(changed, **profile).status)
        targeted = replace(card, oracle_text=card.oracle_text.replace("on this artifact", "on target artifact", 1))
        target_ir = compile_oracle_card(targeted, **profile)
        self.assertEqual("exact", target_ir.status, target_ir.material_residuals)
        ability, = (node for face in target_ir.faces for node in face.nodes if node.kind == "activated_ability")
        self.assertEqual(["artifact"], ability.target_schema["types_any"])
        self.assertNotIn(FIXED_MANA_STASH_COUNTER_CAPABILITY, ability.capability_dependencies)
        with patch("quorune.fixed_mana_abilities.native.native_mana_counter_result_parts", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **profile).status)

    def assert_spiders(self, game, count):
        spiders = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(count, len(spiders))
        for card in spiders:
            data = game.engine._effective_card_data(card)
            self.assertEqual(("A", "Creature — Spider", ["G"], "2", "2"),
                             (card.controller, data["type_line"], list(data["colors"]), str(data["power"]), str(data["toughness"])))
            self.assertEqual({"reach"}, set(game.engine._combat_keywords(card)))

    def test_doll_both_mana_paths_keep_tap_mana_and_nest_replacements_atomic_and_replay(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                game = self.session(112608601 + automatic)
                doll = self.doll(game)
                spell = self.add(game.engine, "Llanowar Elves", zone="hand")
                for index in range(2):
                    season = self.add(game.engine, "Doubling Season", ref=f"nest-mana-doubler-{index}")
                    self.assert_closed(game, season)
                self.start(game)
                if automatic:
                    self.cast_for(game, "A", spell)
                else:
                    self.submit_doll(game, self.doll_action(game, doll, mana=True), mana_output={"U": 1})
                self.assertEqual("replacement.order", game.state.pending_decision.kind)
                self.assertFalse(game.state.cards[doll.object_id].tapped)
                self.assertFalse(game.state.cards[doll.object_id].counters)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual("hand", game.state.cards[spell.object_id].zone)
                self.assertFalse(game.state.stack)
                game = self.replay(game, load=True)
                choice = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
                before = authoritative_state_hash(game.state)
                bad = game.act("pilot:B", {"action_id": "choose", "replacement": choice})
                self.assertFalse(bad.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.submit_doll(game, "choose", replacement=choice)
                self.assertTrue(game.state.cards[doll.object_id].tapped)
                self.assertEqual({"nest": 4}, game.state.cards[doll.object_id].counters)
                self.assertEqual(0 if automatic else 1, game.state.players["A"].mana_pool["U"])
                if automatic:
                    self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                    item, = game.state.stack
                    self.assertEqual(spell.object_id, item.card_object_id)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                else:
                    self.assertFalse(game.state.stack)
                    self.assertEqual("hand", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_doll_sacrifices_and_counts_all_counters_on_the_original_incarnation_after_return(self):
        game = self.session(112608603)
        doll = self.doll(game)
        doll.counters.update({"nest": 2, "charge": 3, "shield": 1})
        original = doll.logical_object_id
        provision = self.add(game.engine, "Feign Death", zone="hand")
        self.assert_closed(game, provision)
        self.start(game, mana={"B": 1})
        self.cast(game, "A", provision, [doll.ref])
        self.resolve_top(game)
        self.submit_doll(game, self.doll_action(game, doll, mana=False), pay="auto")
        self.assertEqual("graveyard", game.state.cards[doll.object_id].zone)
        self.assertFalse(game.state.cards[doll.object_id].counters)
        stack = next(item for item in game.state.stack if item.kind == "activated_ability")
        self.assertEqual(original, stack.context["source_logical_object_id"])
        self.resolve_top(game)
        returned = game.state.cards[doll.object_id]
        self.assertEqual(("battlefield", {"+1/+1": 1}), (returned.zone, returned.counters))
        self.assertNotEqual(original, returned.logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_spiders(game, 6)
        self.replay(game, load=True)

    def test_doll_counter_prevention_keeps_mana_and_zero_sacrifice_creates_no_spiders(self):
        game = self.session(112608604)
        doll = self.doll(game)
        untap = self.add(game.engine, "Twiddle", zone="hand")
        prohibition = self.add(game.engine, "Solemnity", seat="B")
        self.assert_closed(game, prohibition)
        self.start(game)
        self.submit_doll(game, self.doll_action(game, doll, mana=True), mana_output={"U": 1})
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        self.assertFalse(game.state.cards[doll.object_id].counters)
        self.cast(game, "A", untap, [doll.ref])
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.submit_doll(game, "choose", choice="untap")
        self.assertFalse(game.state.cards[doll.object_id].tapped)
        self.submit_doll(game, self.doll_action(game, doll, mana=False), pay="auto")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_spiders(game, 0)
        self.assertEqual("graveyard", game.state.cards[doll.object_id].zone)
        self.replay(game, load=True)

    def test_doll_tap_sacrifice_requires_a_ready_source_and_an_empty_main_stack(self):
        game = self.session(112608605)
        doll = self.doll(game)
        sick = self.doll(game, ref="sick-doll", ready=False)
        sick.acquired_control_turn_count = game.state.players["A"].turns_begun
        already_tapped = self.doll(game, ref="tapped-doll")
        already_tapped.tapped = True
        instant = self.add(game.engine, "Feign Death", zone="hand")
        self.start(game, mana={"B": 1})
        self.assertFalse(self.doll_actions(game, already_tapped))
        self.assertFalse(self.doll_actions(game, sick))
        available = self.doll_action(game, doll, mana=False)
        self.cast(game, "A", instant, [doll.ref])
        self.priority(game, "A")
        self.assertFalse(any(row["id"] == available for row in self.doll_actions(game, doll)))
        self.assertTrue(self.doll_action(game, doll, mana=True))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": available, "pay": "auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

        off_turn = self.session(112608607)
        off_turn_doll = self.doll(off_turn)
        off_turn.state.config.semantic_policy = "trusted_only"
        self.prepare(off_turn, active="B")
        self.priority(off_turn, "A")
        self.assertEqual([True], [bool(row.get("mana_ability")) for row in self.doll_actions(off_turn, off_turn_doll)])

    def test_doll_rejects_changed_result_producers_and_sacrifice_timing(self):
        from quorune.fixed_mana_results import FIXED_MANA_NEST_COUNTER_CAPABILITY
        from quorune.scalar_effect_amount_model import SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY

        game = self.session(112608606)
        doll = self.doll(game)
        card = self.db.lookup(doll.printed_name)
        programs = game.engine.semantics.programs_for_oracle(doll.oracle_id)
        for capability in (FIXED_MANA_NEST_COUNTER_CAPABILITY, SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY):
            program, = (row for row in programs if capability in row.capability_dependencies)
            deps = [cap for cap in program.capability_dependencies if cap != capability]
            mutated = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=PROFILE)["strict"])
        for old, new, capability in (
            ("a nest counter", "a charge counter", FIXED_MANA_NEST_COUNTER_CAPABILITY),
            ("any color", "any type", FIXED_MANA_NEST_COUNTER_CAPABILITY),
            ("each counter", "each nest counter", SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY),
            ("Activate only as a sorcery.", "", SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY),
        ):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertFalse(any(capability in node.capability_dependencies for face in ir.faces for node in face.nodes))
