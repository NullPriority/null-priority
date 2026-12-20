"""Native event-local prevention, command emblems and paired loyalty placements."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
)
from quorune.counter_placement_sets import PAIRED_PLANESWALKER_LOYALTY_CAPABILITY, PAIRED_PLANESWALKER_LOYALTY_FIELD
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import EMBLEM_PROGRAM_ANNOTATION
from quorune.oracle_ir import compile_oracle_card
from quorune.received_damage_model import FIXED_DAMAGE_REMAINDER_CAPABILITY, FixedDamageRemainderScope
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FixedDamageRemainderPreventionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        database = Path(cls.temporary.name) / "fixed-damage-remainder.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "fixed-damage-remainder-prevention-cards.json",
            fixtures / "half-damage-prevention-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        name = "Generic Bound Commander"
        cls.deck = DeckDefinition("Fixed damage remainder", [
            DeckEntry(name, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [name])

    def _ready(self, game, *cards):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"R": 8, "C": 4, "W": 1})
        game.state.players["C"].mana_pool.update({"R": 4, "U": 2})
        self.prepare(game, mana={"W": 3, "C": 5})
        self.checkpoint(game)

    def _activate(self, game, source, ability):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [row for row in actions if row["id"] == f"activate:{source.ref}:{ability}"]
        command = {"action_id": offered["id"], "pay": "auto"}
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def _bolt(self, game, source, target, *, seat="B"):
        self.cast(game, seat, source, [target])
        return self.resolve(game)

    def _choose_replacement(self, game, mode, *, reject_foreign=False):
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        chosen, = [row["id"] for row in decision["ctx"]["options"] if mode in row["id"]]
        command = {"action_id": "choose", "replacement": chosen}
        if reject_foreign:
            self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_altisaur_caps_only_other_current_controlled_dinosaurs_and_respects_unpreventable_damage(self):
        game = self.session(615_010_01)
        source = self.add(game.engine, "Temple Altisaur", zone="hand", ref="DINO-PREVENTION-SOURCE")
        own = self.add(game.engine, "Colossal Dreadmaw", ref="OWN-DINOSAUR")
        opposing = self.add(game.engine, "Colossal Dreadmaw", seat="C", ref="OPPOSING-DINOSAUR")
        first = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="DINO-FIRST-DAMAGE")
        second = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="DINO-OTHER-DAMAGE")
        pain = self.add(game.engine, "Flaring Pain", seat="B", zone="hand", ref="DINO-UNPREVENTABLE")
        third = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="DINO-PROHIBITED-PREVENTION")
        fourth = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="DINO-SOURCE-DAMAGE")
        self._ready(game, source, first, pain)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self._bolt(game, first, own.ref))
        self.assertIsNone(self._bolt(game, second, opposing.ref))
        self.assertEqual(1, game.state.cards[own.object_id].marked_damage)
        self.assertEqual(3, game.state.cards[opposing.object_id].marked_damage)

        # Separate replay branch preserves a preventable event for the source-exclusion check.
        branch = self.replay(game, load=True)
        self.assertIsNone(self._bolt(branch, fourth, source.ref))
        self.assertEqual(3, branch.state.cards[source.object_id].marked_damage)
        self.replay(branch, load=True)

        self.cast(game, "B", pain)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self._bolt(game, third, own.ref))
        self.assertEqual(4, game.state.cards[own.object_id].marked_damage)
        self.replay(game, load=True)

    def test_hyperion_prevention_orders_with_damage_doubling_and_replays_both_orders(self):
        game = self.session(615_010_02)
        source = self.add(game.engine, "Hyperion, Supreme Hero", ref="HYPERION-PREVENTION")
        self.add(game.engine, "Furnace of Rath", seat="B", ref="HYPERION-DOUBLER")
        spell = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="HYPERION-PLAYER-DAMAGE")
        hero_damage = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref="HYPERION-HERO-DAMAGE")
        nonhero = self.add(game.engine, "Colossal Dreadmaw", ref="HYPERION-NONHERO")
        other_damage = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="HYPERION-OTHER-DAMAGE")
        self._ready(game, source, spell)
        decision = self._bolt(game, spell, "A")
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(40, game.state.players["A"].life)
        reverse = self.replay(game, load=True)

        self._choose_replacement(game, "fixed_remainder", reject_foreign=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["A"].life)

        self._choose_replacement(reverse, "replacement.damage.quantity")
        self.assertIsNone(self.resolve(reverse))
        self.assertEqual(39, reverse.state.players["A"].life)
        self.assertEqual("replacement.order", self._bolt(reverse, hero_damage, source.ref, seat="C").kind)
        self._choose_replacement(reverse, "replacement.damage.quantity")
        self.assertIsNone(self.resolve(reverse))
        self.assertEqual(1, reverse.state.cards[source.object_id].marked_damage)
        self.assertIsNone(self._bolt(reverse, other_damage, nonhero.ref))
        self.assertEqual("graveyard", reverse.state.cards[nonhero.object_id].zone)
        self.replay(game, load=True)
        self.replay(reverse, load=True)

    def test_ajani_emblem_caps_damage_from_command_after_its_creator_dies(self):
        game = self.session(615_010_03)
        creator = self.add(game.engine, "Ajani Steadfast", ref="DAMAGE-EMBLEM-CREATOR")
        creator.counters["loyalty"] = 7
        walker = self.add(game.engine, "Koth, Fire of Resistance", ref="COMMAND-PROTECTED-WALKER")
        walker.counters["loyalty"] = 5
        creature = self.add(game.engine, "Colossal Dreadmaw", ref="COMMAND-EXCLUDED-CREATURE")
        first = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="COMMAND-PLAYER-DAMAGE")
        second = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="COMMAND-WALKER-DAMAGE")
        third = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref="COMMAND-CREATURE-DAMAGE")
        self._ready(game, creator, walker, first)
        self._activate(game, creator, "ab3")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[creator.object_id].zone)
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        self.assertEqual(("command", "A"), (emblem.zone, emblem.controller))
        self.assertEqual("damage", emblem.annotations[EMBLEM_PROGRAM_ANNOTATION]["abilities"][0]["event"])
        game = self.replay(game, load=True)
        self.assertIsNone(self._bolt(game, first, "A"))
        self.assertIsNone(self._bolt(game, second, walker.ref))
        self.assertIsNone(self._bolt(game, third, creature.ref, seat="C"))
        self.assertEqual(39, game.state.players["A"].life)
        self.assertEqual(4, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(3, game.state.cards[creature.object_id].marked_damage)
        self.replay(game, load=True)

    def test_ajani_paired_placement_includes_both_kinds_and_excludes_only_current_source(self):
        game = self.session(615_010_04)
        creator = self.add(game.engine, "Ajani Steadfast", ref="PAIRED-COUNTERS-CREATOR")
        creator.counters["loyalty"] = 6
        walker = self.add(game.engine, "Koth, Fire of Resistance", ref="PAIRED-COUNTERS-OVERLAP")
        walker.counters["loyalty"] = 5
        creature = self.add(game.engine, "Colossal Dreadmaw", ref="PAIRED-COUNTERS-CREATURE")
        other = self.add(game.engine, "Koth, Fire of Resistance", seat="C", ref="PAIRED-COUNTERS-OPPONENT")
        other.counters["loyalty"] = 5
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand", ref="PAIRED-COUNTERS-BLINK")
        create_resolution_continuous_effect_components(
            game.engine, source=ResolutionEffectSource("previous-animation"), targets=(creator, walker),
            components=(
                ResolutionContinuousComponent(Layer.TYPE, "4", (ContinuousOperation("add_types", ["Creature"], field="card_types"),)),
                ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7b", (ContinuousOperation("set_power_toughness", [4, 4]),)),
            ),
        )
        self._ready(game, creator, walker, blink)
        self._activate(game, creator, "ab2")
        returned_source = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"loyalty": 4, "+1/+1": 1}, game.state.cards[creator.object_id].counters)
        self.assertEqual({"loyalty": 6, "+1/+1": 1}, game.state.cards[walker.object_id].counters)
        self.assertEqual({"+1/+1": 1}, game.state.cards[creature.object_id].counters)
        self.assertEqual({"loyalty": 5}, game.state.cards[other.object_id].counters)

        old_identity = returned_source.state.cards[creator.object_id].logical_object_id
        self.cast(returned_source, "B", blink, [creator.ref])
        self.assertIsNone(self.resolve(returned_source))
        current = returned_source.state.cards[creator.object_id]
        self.assertNotEqual(old_identity, current.logical_object_id)
        self.assertEqual({"loyalty": 5}, current.counters)
        self.assertEqual({"loyalty": 6, "+1/+1": 1}, returned_source.state.cards[walker.object_id].counters)
        self.replay(game, load=True)
        self.replay(returned_source, load=True)

    def test_gisela_rounds_each_current_event_and_preserves_outgoing_and_unpreventable_damage(self):
        game = self.session(615_812_01)
        source = self.add(game.engine, "Gisela, Blade of Goldnight")
        quake = self.add(game.engine, "Earthquake", zone="hand")
        pinger = self.add(game.engine, "Prodigal Sorcerer", seat="B")
        pinger.acquired_control_turn_count = -1
        even = self.add(game.engine, "Shock", seat="B", zone="hand")
        odd = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="half-odd")
        opposing = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="half-opponent-source")
        pain = self.add(game.engine, "Flaring Pain", seat="B", zone="hand")
        unavoidable = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="half-unpreventable")
        game.state.players["A"].mana_pool["R"] = 1
        self._ready(game, source, quake, pinger, even, odd, pain)
        self.assertTrue({"flying", "first strike"}.issubset(game.engine._combat_keywords(source)))
        action = self.action(game, "A", quake)
        cast = game.act("pilot:A", {"action_id": action["id"], "x": 0, "targets": [], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        self.assertFalse(game.engine._current_turn_history("damage"))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = (row["id"] for row in actions if row["id"].startswith(f"activate:{pinger.ref}:"))
        result = game.act("pilot:B", {"action_id": activate, "targets": ["A"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(game.engine._current_turn_history("damage"))
        game = self.replay(game, load=True)
        self.assertIsNone(self._bolt(game, even, "A"))
        self.assertEqual(39, game.state.players["A"].life)
        self.assertIsNone(self._bolt(game, odd, "A"))
        self.assertEqual(38, game.state.players["A"].life)
        self.assertIsNone(self._bolt(game, opposing, "B"))
        self.assertEqual(34, game.state.players["B"].life)
        self.cast(game, "B", pain)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self._bolt(game, unavoidable, "A"))
        self.assertEqual(35, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_gisela_uses_the_recipients_current_controller_when_damage_occurs(self):
        game = self.session(615_812_02)
        source = self.add(game.engine, "Gisela, Blade of Goldnight")
        recipient = self.add(game.engine, "Colossal Dreadmaw", seat="B")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        flash = self.add(game.engine, "Vedalken Orrery")
        game.state.players["A"].mana_pool["R"] = 1
        self._ready(game, source, bolt, steal, flash)
        self.cast_for(game, "B", bolt, [recipient.ref])
        self.assertEqual("B", game.state.cards[recipient.object_id].controller)
        self.cast_for(game, "A", steal, [recipient.ref])
        self.resolve_top(game)
        self.assertEqual("A", game.state.cards[recipient.object_id].controller)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[recipient.object_id]
        self.assertEqual(("battlefield", "A", 1), (current.zone, current.controller, current.marked_damage))
        self.replay(game, load=True)

    def test_gisela_affected_permanent_controller_orders_half_and_doubling(self):
        game = self.session(615_812_03)
        source = self.add(game.engine, "Gisela, Blade of Goldnight")
        recipient = self.add(game.engine, "Colossal Dreadmaw")
        furnace = self.add(game.engine, "Furnace of Rath", seat="C")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, furnace, bolt):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B", mana={"R": 1})
        self.checkpoint(game)
        decision = self._bolt(game, bolt, recipient.ref)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(0, game.state.cards[recipient.object_id].marked_damage)
        reverse = self.replay(game, load=True)
        self._choose_replacement(game, "half_rounded_up", reject_foreign=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[recipient.object_id].marked_damage)
        self._choose_replacement(reverse, "replacement.damage.quantity")
        self.assertIsNone(self.resolve(reverse))
        self.assertEqual(3, reverse.state.cards[recipient.object_id].marked_damage)
        self.replay(game, load=True)
        self.replay(reverse, load=True)

    def test_gisela_affected_player_orders_half_and_a_finite_shield(self):
        game = self.session(615_812_04)
        source = self.add(game.engine, "Gisela, Blade of Goldnight")
        healer = self.add(game.engine, "Samite Healer")
        healer.acquired_control_turn_count = -1
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        self._ready(game, source, healer, bolt)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = (row["id"] for row in actions if row["id"].startswith(f"activate:{healer.ref}:"))
        result = game.act("pilot:A", {"action_id": activate, "targets": ["A"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        shield, = game.state.damage_prevention_shields
        decision = self._bolt(game, bolt, "A")
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        reverse = self.replay(game, load=True)
        self._choose_replacement(game, "half_rounded_up", reject_foreign=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self._choose_replacement(reverse, shield.effect_id)
        self.assertIsNone(self.resolve(reverse))
        self.assertEqual(39, reverse.state.players["A"].life)
        self.assertFalse(game.state.damage_prevention_shields)
        self.assertFalse(reverse.state.damage_prevention_shields)
        self.replay(game, load=True)
        self.replay(reverse, load=True)

    def test_half_prevention_requires_the_closed_wire_operation_and_live_component(self):
        from quorune.replacement.operations import HALF_ROUNDED_UP_PREVENTION_VERSION, operation_from_dict
        from quorune.rules.damage_capability_shapes import HALF_DAMAGE_PREVENTION_CAPABILITY
        from quorune.semantic_runtime.damage_replacements import HalfDamagePreventionHandler

        payload = {"op": "prevent", "schema_version": HALF_ROUNDED_UP_PREVENTION_VERSION}
        operation = operation_from_dict(payload)
        self.assertEqual(payload, operation.to_dict())
        self.assertEqual([0, 1, 1, 2, 2], [operation.requested_prevention(n) for n in range(5)])
        for invalid in ({**payload, "amount": 1}, {**payload, "schema_version": 6.0}):
            with self.assertRaises(ValueError):
                operation_from_dict(invalid)
        game = self.session(615_812_05)
        source = self.add(game.engine, "Gisela, Blade of Goldnight")
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if HALF_DAMAGE_PREVENTION_CAPABILITY in program.capability_dependencies)
        descriptor, = program.handlers
        changed = {**descriptor, "modification": {"amount": "half", "rounding": "down"}}
        with self.assertRaises(ValueError):
            HalfDamagePreventionHandler().validate(changed)
        with self.assertRaises(ValueError):
            replace(program, handlers=(changed,))
        deps = tuple(cap for cap in program.capability_dependencies if cap != HALF_DAMAGE_PREVENTION_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict() if deps else None
        for altered in (
            replace(program, capability_dependencies=deps, capability_closure=closure),
            replace(program, active_zone="graveyard"),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                altered, capability_registry=self.registry, profile="commander_review",
            )["strict"])

    def test_remainder_and_paired_counter_shapes_fail_closed_on_widening(self):
        for name in ("Temple Altisaur", "Hyperion, Supreme Hero", "Ajani Steadfast"):
            card = self.db.lookup(name, fuzzy=False)
            exact = compile_oracle_card(card, capability_registry=self.registry)
            self.assertEqual("exact", exact.status, exact.material_residuals)
            for old, new in (
                ("prevent all but 1", "prevent all but 2"),
                ("If a source would deal", "If a creature would deal"),
                ("you control,", "an opponent controls,"),
            ):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new, 1))
                self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

        from quorune.semantic_runtime.damage_replacements import FixedDamageRemainderHandler
        handler = FixedDamageRemainderHandler()
        desc = FixedDamageRemainderScope("controller_or_planeswalker").descriptor()
        for mod in ({"damage_remaining": True}, {"damage_remaining": 2}, {"damage_remaining": 1, "amount": "all"}):
            with self.assertRaises(ValueError):
                handler.validate({**desc, "modification": mod})

        game = self.session(615_010_05)
        creator = self.add(game.engine, "Ajani Steadfast")
        program, = [p for p in game.engine.semantics.programs_for_oracle(creator.oracle_id)
                    if any(PAIRED_PLANESWALKER_LOYALTY_FIELD in effect for effect in p.effects)]
        effect, = program.effects
        for changed in (
            replace(program, effects=({**effect, PAIRED_PLANESWALKER_LOYALTY_FIELD: True},)),
            replace(program, effects=({**effect, "counter": "loyalty"},)),
            replace(program, effects=({**effect, "source": "$target.0"},)),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        family = next(row for row in data["capabilities"] if row["id"] == FIXED_DAMAGE_REMAINDER_CAPABILITY)
        paired = next(row for row in data["capabilities"] if row["id"] == PAIRED_PLANESWALKER_LOYALTY_CAPABILITY)
        paired.update(status="blocked", blockers=["paired placements withdrawn"])
        self.assertNotEqual("exact", compile_oracle_card(
            self.db.lookup("Ajani Steadfast"), capability_registry=CapabilityRegistry(data),
        ).status)
        family.update(status="blocked", blockers=["fixed remainder withdrawn"])
        self.assertNotEqual("exact", compile_oracle_card(
            self.db.lookup("Temple Altisaur"), capability_registry=CapabilityRegistry(data),
        ).status)

class OtherCreaturePreventionCountersTests(InheritedNativeFixture, unittest.TestCase):
    _choose_replacement = FixedDamageRemainderPreventionTests._choose_replacement

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "recipient-prevention-counters.sqlite3"
        fixture = ROOT / "tests/fixtures/other-creature-prevention-counters-cards.json"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Prevention counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Vigor")
        self.assert_closed(game, source)
        self.assertIn("trample", game.engine._combat_keywords(source))
        return game, source

    def aftermath(self, game, source):
        return {
            event.details["subject"]: (event.details["prevented_amount"], event.details["applied_amount"])
            for event in game.state.events
            if event.code == "damage.prevention.aftermath" and event.details["source"] == source.ref
            and event.details["kind"] == "place_counters"
        }

    def test_vigor_different_creatures_each_get_only_their_protected_damage_then_counter_replacement(self):
        game, source = self.position(94805801)
        first = self.add(game.engine, "Grizzly Bears")
        second = self.add(game.engine, "Wall of Omens", ref="vigor-second-protected-creature")
        foreign = self.add(game.engine, "Wall of Omens", seat="C", ref="vigor-foreign-creature")
        hidden = self.add(game.engine, "Wall of Omens", seat="D", zone="hand", ref="vigor-private-creature")
        scales = self.add(game.engine, "Hardened Scales")
        spell = self.add(game.engine, "Pyroclasm", seat="B", zone="hand")
        for card in (scales, spell):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B", mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", spell)
        self.assertIsNone(self.resolve(game))
        for card in (first, second):
            live = game.state.cards[card.object_id]
            self.assertEqual(0, live.marked_damage)
            self.assertEqual({"+1/+1": 3}, live.counters)
        for card in (source, foreign):
            live = game.state.cards[card.object_id]
            self.assertEqual(2, live.marked_damage)
            self.assertEqual({}, live.counters)
        self.assertEqual({first.ref: (2, 3), second.ref: (2, 3)}, self.aftermath(game, source))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_vigor_uses_current_controller_across_a_real_control_change_in_response(self):
        game, source = self.position(94805802)
        previous = self.add(game.engine, "Grizzly Bears")
        next_subject = self.add(game.engine, "Wall of Omens", seat="B")
        spell = self.add(game.engine, "Pyroclasm", seat="C", zone="hand")
        theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        self.assert_closed(game, spell)
        self.assert_closed(game, theft)
        game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
        self.prepare(game, actor="C", active="C", mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "C", spell)
        self.cast_for(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[previous.object_id].zone)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        self.assertEqual({"+1/+1": 2}, game.state.cards[next_subject.object_id].counters)
        self.assertEqual({next_subject.ref: (2, 2)}, self.aftermath(game, source))
        self.replay(game, load=True)

    def test_vigor_affected_player_order_can_double_prevented_damage_or_leave_no_prevention(self):
        for index, preferred in enumerate(("replacement.damage.quantity", "MENDING-CHOICE")):
            with self.subTest(preferred=preferred):
                game, source = self.position(94805810 + index)
                creature = self.add(game.engine, "Wall of Omens")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                if index == 0:
                    furnace = self.add(game.engine, "Furnace of Rath", seat="C")
                    self.assert_closed(game, furnace)
                else:
                    salve = self.add(game.engine, "Mending Hands", zone="hand", ref=preferred)
                    self.assert_closed(game, salve)
                    game.state.players["A"].mana_pool["W"] = 1
                self.assert_closed(game, bolt)
                self.prepare(game, actor="B", active="B", mana={"R": 1})
                self.checkpoint(game)
                self.cast_for(game, "B", bolt, [creature.ref])
                if index == 1:
                    self.cast_for(game, "A", salve, [creature.ref])
                    self.resolve_top(game)
                    shield, = game.state.damage_prevention_shields
                    preferred = shield.effect_id
                decision = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                game = self.replay(game, load=True)
                self._choose_replacement(game, preferred, reject_foreign=True)
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[creature.object_id]
                self.assertEqual(0, live.marked_damage)
                self.assertEqual({"+1/+1": 6} if index == 0 else {}, live.counters)
                expected = {creature.ref: (6, 6)} if index == 0 else {}
                self.assertEqual(expected, self.aftermath(game, source))
                self.replay(game, load=True)

    def test_vigor_unpreventable_damage_yields_no_counters_and_preserves_native_graveyard_shuffle(self):
        game, source = self.position(94805820)
        creature = self.add(game.engine, "Wall of Omens")
        pain = self.add(game.engine, "Flaring Pain", seat="B", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        for card in (pain, bolt, removal):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B", mana={"C": 2, "R": 2, "B": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", pain)
        self.resolve_top(game)
        self.cast_for(game, "B", bolt, [creature.ref])
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[creature.object_id]
        self.assertEqual((3, {}), (live.marked_damage, live.counters))
        self.assertEqual({}, self.aftermath(game, source))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_vigor_rejects_changed_compiler_scope_and_versioned_operation_payloads(self):
        from quorune.replacement import ReplacementEffect, ReplacementEffectError
        from quorune.replacement.operations import ReplacementOperationError, operation_from_dict
        from quorune.rules.prevention_component_shapes import (
            OTHER_CREATURE_COUNTER_PREVENTION_CAPABILITY, other_creature_counter_prevention_descriptor,
        )
        from quorune.semantic_runtime.damage_replacements import (
            DamageReplacementSourceContext, OtherCreatureCounterPreventionHandler,
        )

        game, source = self.position(94805830)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if OTHER_CREATURE_COUNTER_PREVENTION_CAPABILITY in row.capability_dependencies)
        deps = [cap for cap in program.capability_dependencies if cap != OTHER_CREATURE_COUNTER_PREVENTION_CAPABILITY]
        mutation = replace(program, capability_dependencies=deps,
                           capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            mutation, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        card = self.db.lookup("Vigor")
        changed = replace(card, oracle_text=card.oracle_text.replace("another creature", "a creature"))
        self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry).material_residuals)
        effect, = OtherCreatureCounterPreventionHandler().lower(
            other_creature_counter_prevention_descriptor(), DamageReplacementSourceContext(source.ref, "A"),
        )
        self.assertEqual(effect.to_dict(), ReplacementEffect.from_dict(effect.to_dict()).to_dict())
        operation, = effect.to_dict()["operations"]
        with self.assertRaises(ReplacementOperationError):
            operation_from_dict({**operation, "amount": 3})
        with self.assertRaises(ReplacementOperationError):
            operation_from_dict({**operation, "schema_version": 6})
        with self.assertRaises(ReplacementEffectError):
            replace(effect, conditions={**effect.to_dict()["conditions"], "target_controller": {"eq": "B"}})
