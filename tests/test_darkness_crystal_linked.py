"""Native linked death replacement, atomic life choices and exact game replay."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_ability_exile_state import card_has_current_exile_link
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_death_exile_life import DEATH_EXILE_RETURN_CAPABILITY, linked_death_exile_pair
from scripts.build_test_database import build_fixture_database


CRYSTAL = "The Darkness Crystal"


class DarknessCrystalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "darkness-crystal.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/darkness-crystal-linked-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Linked death replacement", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def ready(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana or {})
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def linked(self, game, card, origin):
        return card_has_current_exile_link(
            self.current(game, card), source_incarnation=origin, ability_pair=linked_death_exile_pair(CRYSTAL),
        )

    def activate(self, game, seat, source, **response):
        self.priority(game, seat)
        source = self.current(game, source)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        operation, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        result = game.act("pilot:" + seat, {"action_id": operation["id"], "pay": "auto", **response})
        self.assertTrue(result.ok, result.summary)

    def choose(self, game, seat, source, *, rejected_seat=None):
        decision = game.state.pending_decision
        self.assertEqual(("replacement.order", [seat]), (decision.kind, decision.actors))
        options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
        option, = (row for row in options if source.ref in row["id"])
        command = {"action_id": "choose", "replacement": option["id"]}
        if rejected_seat is not None:
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + rejected_seat, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def test_ordinary_death_orders_both_domains_and_returns_linked_creature_with_counters(self):
        game = self.session(77411801)
        source = self.add(game.engine, CRYSTAL)
        doubler = self.add(game.engine, "Boon Reflection")
        self.add(game.engine, "Tainted Remedy", seat="B")
        other = self.add(game.engine, "Rest in Peace", seat="B")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="crystal-selected")
        second = self.add(game.engine, "Grizzly Bears", seat="B", ref="selected-other-redirect")
        deaths = [self.add(game.engine, "Murder", zone="hand", ref=f"death-spell-{i}") for i in range(2)]
        answer = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self.assert_closed(game, source)
        origin = source.logical_object_id
        game.state.players["B"].mana_pool["W"] = 2
        self.ready(game, mana={"B": 12})

        self.cast(game, "A", deaths[0], [victim.ref])
        self.assertEqual(10, game.state.players["A"].mana_pool["B"])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual(("battlefield", 40), (self.current(game, victim).zone, game.state.players["A"].life))
        self.choose(game, "B", source, rejected_seat="A")
        self.assertEqual(("battlefield", 40), (self.current(game, victim).zone, game.state.players["A"].life))
        self.assertFalse(self.linked(game, victim, origin))
        game = self.replay(game, load=True)
        self.choose(game, "A", doubler, rejected_seat="B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", 36), (self.current(game, victim).zone, game.state.players["A"].life))
        self.assertTrue(self.linked(game, victim, origin))

        self.cast(game, "A", deaths[1], [second.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.choose(game, "B", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", 36), (self.current(game, second).zone, game.state.players["A"].life))
        self.assertFalse(self.linked(game, second, origin))

        self.activate(game, "A", source, targets=[victim.ref])
        self.cast_for(game, "B", answer, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual("battlefield", self.current(game, source).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = self.current(game, victim)
        self.assertEqual(("battlefield", "A", "B", True, 2),
                         (returned.zone, returned.controller, returned.owner, returned.tapped, returned.counters["+1/+1"]))
        self.assertFalse(self.linked(game, victim, origin))
        self.replay(game, load=True)

    def test_denied_entry_keeps_the_other_moves_selected_life_replacement(self):
        from quorune.replacement import ReplacementChoiceRequired
        from quorune.semantic_runtime.zone_replacements import (
            capture_zone_change_replacement_snapshot,
            prepare_zone_change_replacement_snapshot,
        )

        game = self.session(77411833)
        crystal = self.add(game.engine, CRYSTAL)
        doubler = self.add(game.engine, "Boon Reflection")
        self.add(game.engine, "Tainted Remedy", seat="B")
        cage = self.add(game.engine, "Grafdigger's Cage", seat="D")
        blocked = self.add(game.engine, "Grizzly Bears", seat="C", zone="library", ref="entry-denied-by-cage")
        dying = self.add(game.engine, "Grizzly Bears", seat="B", ref="life-replacement-death")
        self.assert_closed(game, crystal)
        self.assert_closed(game, cage)
        self.ready(game)
        before = authoritative_state_hash(game.state)
        snapshot = capture_zone_change_replacement_snapshot(
            game.engine, ((blocked.object_id, "battlefield"), (dying.object_id, "graveyard")),
        )

        with self.assertRaises(ReplacementChoiceRequired) as caught:
            prepare_zone_change_replacement_snapshot(snapshot, host=game.engine)
        choice = caught.exception.pending.choice
        self.assertEqual(("life.change", "A"), (choice.event.kind, choice.chooser))
        selected, = (option for option in choice.options if doubler.ref in option)
        prepared = prepare_zone_change_replacement_snapshot(
            snapshot, host=game.engine,
            selections=({"event_id": choice.event.event_id, "effect_id": selected},),
        )

        denied = prepared[blocked.object_id]
        self.assertTrue(denied.entry_prohibited)
        self.assertEqual("library", denied.destination)
        departure = prepared[dying.object_id]
        self.assertEqual("exile", departure.destination)
        record, = departure.replacement_life.records
        self.assertEqual(("A", -4), (record.player, record.delta))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_simultaneous_departure_retains_the_original_replacement_source_per_creature(self):
        game = self.session(77411802)
        source = self.add(game.engine, CRYSTAL)
        disk = self.add(game.engine, "Nevinyrral's Disk", seat="B")
        victims = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"simultaneous-{seat}") for seat in "BC"]
        token_ref, = game.engine.create_token("B", name="", copy_of=victims[0].ref)
        self.assertTrue(any(card.ref == token_ref and card.is_token for card in game.state.cards.values()))
        self.assert_closed(game, source)
        self.assert_closed(game, disk)
        origin = source.logical_object_id
        game.state.players["B"].mana_pool["C"] = 1
        self.ready(game)

        self.activate(game, "B", disk)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual(44, game.state.players["A"].life)
        self.assertTrue(all(self.current(game, target).zone == "exile" and self.linked(game, target, origin)
                            for target in victims))
        self.replay(game, load=True)

    def test_state_based_damage_waits_for_both_life_choices_without_partial_movement(self):
        game = self.session(77411803)
        source = self.add(game.engine, CRYSTAL)
        doubler = self.add(game.engine, "Boon Reflection")
        converter = self.add(game.engine, "Tainted Remedy", seat="B")
        victims = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"lethal-{seat}") for seat in "BC"]
        damage = self.add(game.engine, "Blasphemous Act", zone="hand")
        self.assert_closed(game, source)
        origin = source.logical_object_id
        self.ready(game, mana={"R": 9})

        self.cast(game, "A", damage)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        for effect in (doubler, converter):
            self.assertTrue(all(self.current(game, target).zone == "battlefield" for target in victims))
            self.assertEqual(40, game.state.players["A"].life)
            self.choose(game, "A", effect)
        self.assertEqual(34, game.state.players["A"].life)
        self.assertTrue(all(self.current(game, target).zone == "exile" and self.linked(game, target, origin)
                            for target in victims))
        self.replay(game, load=True)

    def test_paid_cast_and_activation_offer_the_recipient_choice_with_payment_uncommitted(self):
        for casting in (True, False):
            with self.subTest(casting=casting):
                game = self.session(77411810 + int(casting))
                source = self.add(game.engine, CRYSTAL)
                self.add(game.engine, "Boon Reflection")
                converter = self.add(game.engine, "Tainted Remedy", seat="C")
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                paid = self.add(game.engine, "Village Rites" if casting else "Carrion Feeder", seat="B",
                                zone="hand" if casting else "battlefield")
                self.assert_closed(game, source)
                self.assert_closed(game, paid)
                origin = source.logical_object_id
                game.state.players["B"].mana_pool["B"] = 1
                self.ready(game)

                if casting:
                    self.priority(game, "B")
                    result = game.act("pilot:B", {"action_id": "cast:" + paid.ref, "sacrifice_cards": [victim.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.activate(game, "B", paid, cost_cards=[victim.ref])
                self.assertEqual(("replacement.order", ["A"]),
                                 (game.state.pending_decision.kind, game.state.pending_decision.actors))
                self.assertEqual(("battlefield", 40, 1),
                                 (self.current(game, victim).zone, game.state.players["A"].life,
                                  game.state.players["B"].mana_pool["B"]))
                self.assertEqual([], game.state.stack)
                game = self.replay(game, load=True)
                self.choose(game, "A", converter, rejected_seat="B")
                self.assertEqual(("exile", 38), (self.current(game, victim).zone, game.state.players["A"].life))
                self.assertTrue(self.linked(game, victim, origin))
                self.assertEqual(1, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_gain_prohibition_does_not_cancel_the_committed_exile_or_its_link(self):
        game = self.session(77411813)
        source = self.add(game.engine, CRYSTAL)
        self.add(game.engine, "Erebos, God of the Dead", seat="C")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        damage = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        origin = source.logical_object_id
        self.ready(game, mana={"B": 2})

        self.cast(game, "A", damage, [victim.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", 40), (self.current(game, victim).zone, game.state.players["A"].life))
        self.assertTrue(self.linked(game, victim, origin))
        self.replay(game, load=True)

    def test_actual_copied_activation_preserves_original_link_and_can_retarget_after_source_departure(self):
        game = self.session(77411815)
        source = self.add(game.engine, CRYSTAL)
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        answer = self.add(game.engine, "Disenchant", seat="D", zone="hand")
        victims = [self.add(game.engine, "Grizzly Bears", seat="C", ref=f"copy-victim-{i}") for i in range(2)]
        deaths = [self.add(game.engine, "Murder", zone="hand", ref=f"copy-death-{i}") for i in range(2)]
        self.assert_closed(game, source)
        self.assert_closed(game, favor)
        origin = source.logical_object_id
        game.state.players["B"].mana_pool["R"] = 3
        game.state.players["D"].mana_pool["W"] = 2
        self.ready(game, mana={"B": 11})

        for spell, victim in zip(deaths, victims, strict=True):
            self.cast(game, "A", spell, [victim.ref])
            self.assertIsNone(self.resolve(game))
            self.assertTrue(self.linked(game, victim, origin))
        self.activate(game, "A", source, targets=[self.current(game, victims[0]).ref])
        original, = game.state.stack
        self.priority(game, "B")
        result = game.act("pilot:B", {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [original.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (choice.kind, choice.actors))
        selected = self.current(game, victims[1]).ref
        result = game.act("pilot:B", {"action_id": "choose", "targets": [selected]})
        self.assertTrue(result.ok, result.summary)
        copy = game.state.stack[-1]
        self.assertEqual(("activated_ability", "B", source.object_id, origin, [selected], original.ref),
                         (copy.kind, copy.controller, copy.source_object_id,
                          copy.context["source_logical_object_id"], copy.targets, copy.context["copied_from_stack"]))
        self.cast_for(game, "D", answer, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for victim, controller in zip(victims, "AB", strict=True):
            current = self.current(game, victim)
            self.assertEqual(("battlefield", controller, True, 2),
                             (current.zone, current.controller, current.tapped, current.counters["+1/+1"]))
        self.replay(game, load=True)

    def test_return_authority_requires_its_original_price_and_linked_creature_target(self):
        game = self.session(77411814)
        source = self.add(game.engine, CRYSTAL)
        self.assert_closed(game, source)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if DEATH_EXILE_RETURN_CAPABILITY in row.capability_dependencies)
        for mutant in (
            replace(program, target_schema={**program.target_schema, "types_any": ["artifact"]}),
            replace(program, cost_schema={**program.cost_schema, "tap_source": False}),
        ):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)

        record = self.db.by_oracle_id(source.oracle_id)
        changed = replace(record, oracle_text=record.oracle_text.replace("two additional", "three additional"))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
