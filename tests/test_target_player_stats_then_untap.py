"""Native evidence for one player target and one shared creature snapshot."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


GUARDIAN = "Great Oak Guardian"


class TargetPlayerStatsThenUntapTests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "target-player-stats-then-untap.sqlite3"
        synthetic = path.with_name("ordered-result-fixture.json")
        specifications = (
            ("Stat Relay Fixture", "Artifact", "Whenever you cast a noncreature spell, creatures you control get +2/+0 until end of turn. Then untap them."),
            ("Charge Relay Fixture", "Artifact", "At the beginning of your end step, put a charge counter on each creature you control. Then untap them."),
            ("Receiver Fixture", "Creature — Construct", ""),
            ("Cast Signal Fixture", "Artifact", ""),
        )
        synthetic.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [
            {"oracle_id": f"00000000-0000-4000-9000-00000072380{index}", "name": name,
             "type_line": kind, "oracle_text": text, "mana_cost": "{1}", "cmc": 1,
             "power": "1" if kind.startswith("Creature") else None,
             "toughness": "3" if kind.startswith("Creature") else None,
             "layout": "normal", "legalities": {"commander": "legal"}}
            for index, (name, kind, text) in enumerate(specifications)
        ]}), encoding="utf-8")
        build_fixture_database([
            synthetic,
            ROOT / "tests/fixtures/target-player-stats-then-untap-cards.json",
            ROOT / "tests/fixtures/changeling-characteristics-cards.json",
            ROOT / "tests/fixtures/scryfall-exact-lists.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Target player stats and untap", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def keywords(self, game, card):
        current = game.state.cards[card.object_id]
        return {keyword.casefold() for keyword in game.engine._effective_card_data(current)["keywords"]}

    def enter(self, game, card):
        self.cast_for(game, "A", card)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertIn("reach", self.keywords(game, card))

    def test_synthetic_ordered_outcomes_use_the_native_trigger_and_replay_path(self):
        for index, name in enumerate(("Stat Relay Fixture", "Charge Relay Fixture")):
            with self.subTest(source=name):
                game = self.playing(723801 + index)
                source = self.add(game.engine, name)
                own = self.add(game.engine, "Receiver Fixture", ref="own-receiver")
                foreign = self.add(game.engine, "Receiver Fixture", seat="B", ref="foreign-receiver")
                signal = self.add(game.engine, "Cast Signal Fixture", zone="hand") if index == 0 else None
                self.assert_closed(game, source)
                own.tapped = foreign.tapped = True
                self.prepare(game, actor="A", active="A", mana={"C": 1})
                self.checkpoint(game)
                if signal is not None:
                    self.cast_for(game, "A", signal)
                else:
                    self.until(game, lambda value: self.trigger_count(value, source) == 1)
                self.assertEqual(1, self.trigger_count(game, source))
                self.resolve_top(game)
                receiver = game.state.cards[own.object_id]
                self.assertFalse(receiver.tapped)
                self.assertTrue(game.state.cards[foreign.object_id].tapped)
                if index == 0:
                    self.assertEqual((3, 3), self.stats(game, own))
                else:
                    self.assertEqual(1, receiver.counters.get("charge"))
                    self.assertNotIn("charge", game.state.cards[foreign.object_id].counters)
                self.replay(game, load=True)

    def test_actual_flash_targets_the_player_and_buffs_current_shrouded_creatures_before_untap_triggers(self):
        game = self.playing(61127280)
        guardian = self.add(game.engine, GUARDIAN, zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        shrouded = self.add(game.engine, "Wall of Denial", seat="B")
        watcher = self.add(game.engine, "Wake Thrasher", seat="B")
        land = self.add(game.engine, "Plains", seat="B")
        late = self.add(game.engine, "Ornithopter", seat="B", zone="hand")
        shield = self.add(game.engine, "Aegis of the Gods", seat="C")
        for card in (guardian, own, shrouded, watcher, late, shield):
            self.assert_closed(game, card)
        own.tapped = True
        shrouded.tapped = True
        land.tapped = True
        self.prepare(game, actor="A", active="B", mana={"C": 5, "G": 1})
        self.checkpoint(game)
        self.assertEqual("B", game.state.active_player)
        self.enter(game, guardian)
        self.assertIn("shroud", self.keywords(game, shrouded))
        before = authoritative_state_hash(game.state)
        for invalid in ("C", shrouded.ref):
            denied = game.act("pilot:A", {"action_id": "choose", "targets": [invalid]})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", ["B"])
        game = self.replay(game, load=True)
        cursor = len(game.state.events)
        self.resolve_top(game)
        events = game.state.events[cursor:]
        stats = next(event for event in events if event.code == "effect.mass_modify")
        untapped = next(event for event in events if event.code == "permanent.untap"
                        and event.details.get("object") == shrouded.ref)
        self.assertLess(stats.event_id, untapped.event_id)
        self.assertEqual({shrouded.ref, watcher.ref}, set(stats.details["objects"]))

        self.assertEqual((2, 10), self.stats(game, shrouded))
        self.assertFalse(game.state.cards[shrouded.object_id].tapped)
        self.assertEqual((3, 3), self.stats(game, watcher))
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertEqual((2, 2), self.stats(game, own))
        self.assertEqual([watcher.object_id], [item.source_object_id for item in game.state.stack])
        self.assertEqual("B", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 4), self.stats(game, watcher))
        self.cast_for(game, "B", late)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 2), self.stats(game, late))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertEqual((0, 8), self.stats(game, shrouded))
        self.assertEqual((1, 1), self.stats(game, watcher))
        self.replay(game, load=True)

    def test_actual_player_target_without_creatures_is_legal_and_changes_no_other_set(self):
        game = self.playing(61127281)
        guardian = self.add(game.engine, GUARDIAN, zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        self.assert_closed(game, guardian)
        own.tapped = True
        self.prepare(game, actor="A", active="A", mana={"C": 5, "G": 1})
        self.checkpoint(game)
        self.enter(game, guardian)
        self.target(game, "A", ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertEqual((2, 2), self.stats(game, own))
        self.assertEqual((4, 5), self.stats(game, guardian))
        self.replay(game, load=True)

    def test_actual_valley_flashes_noncreature_and_buffs_one_controlled_subtype_snapshot(self):
        game = self.playing(61127300)
        source = self.add(game.engine, "Valley Floodcaller", zone="hand")
        creature = self.add(game.engine, "Birds of Paradise", ref="valley-own-bird")
        other_controller = self.add(game.engine, "Birds of Paradise", seat="B", ref="valley-other-bird")
        shapeshifter = self.add(game.engine, "Universal Automaton", ref="valley-changeling")
        wrong_subtype = self.add(game.engine, "Grizzly Bears")
        own_spell = self.add(game.engine, "Sol Ring", zone="hand", ref="valley-own-spell")
        other_spell = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="valley-other-spell")
        for card in (source, creature, other_controller, shapeshifter, wrong_subtype, own_spell, other_spell):
            self.assert_closed(game, card)
        for card in (creature, other_controller, shapeshifter, wrong_subtype):
            card.tapped = True
        self.prepare(game, actor="A", active="B", mana={"C": 3, "U": 1})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("B", game.state.active_player)
        self.cast_for(game, "B", other_spell)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)

        self.cast_for(game, "A", own_spell)
        self.assertEqual(1, self.trigger_count(game, source))
        item = game.state.stack[-1]
        self.assertEqual(("A", []), (item.controller, item.targets))
        game = self.replay(game, load=True)
        cursor = len(game.state.events)
        self.resolve_top(game)
        events = game.state.events[cursor:]
        modified = next(event for event in events if event.code == "effect.mass_modify")
        untapped = next(event for event in events
                        if event.code == "permanent.untap" and event.details.get("object") == creature.ref)
        self.assertLess(modified.event_id, untapped.event_id)
        self.assertEqual({source.ref, creature.ref, shapeshifter.ref}, set(modified.details["objects"]))
        self.assertEqual((1, 2), self.stats(game, creature))
        self.assertEqual((2, 2), self.stats(game, shapeshifter))
        self.assertFalse(game.state.cards[creature.object_id].tapped)
        self.assertFalse(game.state.cards[shapeshifter.object_id].tapped)
        self.assertTrue(game.state.cards[other_controller.object_id].tapped)
        self.assertTrue(game.state.cards[wrong_subtype.object_id].tapped)
        self.assertEqual((0, 1), self.stats(game, other_controller))
        self.assertEqual((2, 2), self.stats(game, wrong_subtype))
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_valley_uplift_requires_the_complete_noncreature_cast_and_untap(self):
        from quorune.rules.target_player_stat_untap import CONTROLLER_SUBTYPE_STAT_UNTAP_CAPABILITY

        record = self.db.lookup("Valley Floodcaller", fuzzy=False)

        def compile_card(candidate):
            return compile_oracle_card(candidate, capability_registry=self.registry,
                                       capability_profile="commander_review")

        exact = compile_card(record)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        trigger, = (node for node in exact.faces[0].nodes if node.event == "spell.cast")
        self.assertIn(CONTROLLER_SUBTYPE_STAT_UNTAP_CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        for old, new in (
            ("Whenever you cast a noncreature spell", "Whenever you cast a creature spell"),
            ("you control get", "your opponents control get"),
            ("Untap them.", "Tap them."),
        ):
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile_card(
                    replace(record, oracle_text=record.oracle_text.replace(old, new)),
                ).status)
        with patch("quorune.compiler.fixed_public_characteristic_sets.controller_subtype_stat_untap_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_card(record).status)

    def test_whole_source_requires_both_results_and_exact_target_player(self):
        original = self.db.lookup(GUARDIAN, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Great Oak Guardian")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        trigger, = (p for p in semantics.programs_for_oracle(original.oracle_id)
                    if p.ability_id.startswith("trigger:"))
        self.assertEqual(["player"], list(trigger.target_schema["categories"]))
        for old, new in (("Untap them.", "Tap them."), ("target player", "each opponent"),
                         ("until end of turn", "until your next turn")):
            with self.subTest(new=new):
                changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)



class OrderedControllerResultTests(unittest.TestCase):
    def make_host(self):
        from contextlib import contextmanager
        from copy import deepcopy
        from types import SimpleNamespace

        cards = tuple(SimpleNamespace(object_id=key, logical_object_id=f"{key}@1", ref=f"ref-{key}",
                                      controller="A", zone="battlefield", phased_out=False, tapped=True)
                      for key in ("zeta", "alpha"))
        host = SimpleNamespace(
            state=SimpleNamespace(cards={card.object_id: card for card in cards}, events=[]),
            affected_permanent_active_seats=lambda: ("A", "B"),
        )

        @contextmanager
        def transaction():
            original = deepcopy(host.state)
            try:
                yield
            except Exception:
                host.state = original
                raise

        host.transaction = transaction
        return host, cards

    def test_new_closed_result_variants_keep_their_original_event_envelopes(self):
        from raw_semantic_program import raw_semantic_program

        from quorune.compiler.fixed_public_characteristic_sets import (
            controller_creature_counter_untap_template,
            controller_subtype_stat_untap_template,
        )
        from quorune.rules.additional_end_step import controller_end_step_condition
        from quorune.rules.target_player_stat_untap import target_player_stat_untap_runtime_dependencies

        modifier = controller_subtype_stat_untap_template(
            "Creatures you control get +2/+0 until end of turn. Then untap them."
        )
        counters = controller_creature_counter_untap_template(
            "Put a charge counter on each creature you control. Then untap them."
        )
        self.assertIsNone(controller_creature_counter_untap_template(
            "Put a charge counter on each creature you control. Untap them. Draw a card."
        ))
        noncreature = {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
        ]}
        for result, event, condition in (
            (modifier, "spell.cast", noncreature),
            (counters, "step.begin", controller_end_step_condition()),
        ):
            with self.subTest(event=event):
                _, effects, schema, _ = result
                program = raw_semantic_program(
                    effects=effects, target_schema=schema, active_zone="battlefield",
                    event=event, event_condition=condition,
                )
                self.assertIn("permanent.tap_state.fixed_set", target_player_stat_untap_runtime_dependencies(program))
                program.event_condition = {"field": "player", "op": "eq", "value": "B"}
                with self.assertRaisesRegex(ValueError, "original"):
                    target_player_stat_untap_runtime_dependencies(program)

    def test_typed_outcomes_use_one_captured_set_and_ignore_late_entrants(self):
        from types import SimpleNamespace

        from quorune.rules.target_player_stat_untap import (
            ControllerCreatureCounterUntapSpec,
            ControllerCreatureStatUntapSpec,
            apply_controller_result_then_untap,
        )

        for spec in (ControllerCreatureStatUntapSpec(2, 0), ControllerCreatureCounterUntapSpec("charge")):
            with self.subTest(spec=spec):
                host, cards = self.make_host()
                late = SimpleNamespace(object_id="late", tapped=True)
                effect = {**spec.to_effect(), "player": "A"}

                def first():
                    host.state.events.append(("first", tuple(card.ref for card in cards)))
                    host.state.cards[late.object_id] = late
                    return [card.ref for card in cards]

                def tap(owner, ref, **kwargs):
                    card = next(row for row in cards if row.ref == ref)
                    card.tapped = kwargs["tapped"]
                    owner.state.events.append(("untap", ref))
                    return ref

                def counters(owner, requests, **_):
                    self.assertEqual(tuple(card.object_id for card in cards), tuple(row.subject_id for row in requests))
                    self.assertEqual(("charge", "charge"), tuple(row.counter_name for row in requests))
                    first()

                with (
                    patch("quorune.continuous_effect_state.matching_battlefield_objects", return_value=cards) as select,
                    patch("quorune.counter_placement.place_counters", side_effect=counters),
                    patch("quorune.public_tap_state_sets.set_permanent_tapped", side_effect=tap),
                    patch("quorune.public_tap_state_sets.dispatch_tap_state_occurrence"),
                ):
                    refs = apply_controller_result_then_untap(
                        host, effect, actor="A", reason="Synthetic ordered outcome", commit_stats=lambda *_a, **_k: first(),
                    )
                self.assertEqual((cards[0].ref, cards[1].ref), tuple(refs))
                select.assert_called_once_with(host, spec.receivers("A"))
                self.assertEqual([("first", tuple(refs)), ("untap", refs[0]), ("untap", refs[1])], host.state.events)
                self.assertTrue(host.state.cards["late"].tapped)

    def test_first_stage_error_or_stale_tap_set_rolls_back_the_whole_outcome(self):
        from quorune.errors import GameRuleError
        from quorune.rules.target_player_stat_untap import (
            ControllerCreatureCounterUntapSpec,
            apply_controller_result_then_untap,
        )

        for stale in (False, True):
            with self.subTest(stale=stale):
                host, cards = self.make_host()
                effect = {**ControllerCreatureCounterUntapSpec("charge").to_effect(), "player": "A"}

                def first(*_args, **_kwargs):
                    host.state.events.append("first stage")
                    if not stale:
                        raise ValueError("synthetic failed counter batch")
                    cards[0].logical_object_id = "zeta@2"

                with (
                    patch("quorune.continuous_effect_state.matching_battlefield_objects", return_value=cards),
                    patch("quorune.counter_placement.place_counters", side_effect=first),
                    patch("quorune.public_tap_state_sets.set_permanent_tapped") as tap,
                ):
                    with self.assertRaisesRegex(GameRuleError, "stale|failed counter"):
                        apply_controller_result_then_untap(
                            host, effect, actor="A", reason="Synthetic rollback", commit_stats=None,
                        )
                tap.assert_not_called()
                self.assertEqual([], host.state.events)
                self.assertEqual("zeta@1", host.state.cards["zeta"].logical_object_id)
                self.assertTrue(host.state.cards["zeta"].tapped)
