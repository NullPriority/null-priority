"""Native opponent life-gain replacement, including combat and loaded replay."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.life_templates import static_opponent_life_gain_to_loss_handler
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplaceableEvent, ReplacementEffectError, resolve_replacements
from quorune.replacement.operations import MultiplyAmount, SetField
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.life_replacements import (
    OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY,
    OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID,
    LifeReplacementSourceContext,
    OpponentLifeGainToLossHandler,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


ORIGINALS = ("Tainted Remedy", "Plague Drone")
PRINTED_CLAUSE = "If an opponent would gain life, that player loses that much life instead."
PROFILE = "commander_review"


class OpponentLifeGainToLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "opponent-life-gain-to-loss.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "opponent-life-gain-to-loss-cards.json",
            fixtures / "sulfuric-vortex-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Life conversion", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def programs(self, name):
        bound, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        return semantics.programs_for_oracle(self.db.lookup(name, fuzzy=False).oracle_id)

    def test_exact_originals_require_the_current_typed_owner(self):
        capability = OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY
        for name in ORIGINALS:
            with self.subTest(name=name):
                programs = self.programs(name)
                program, = (program for program in programs if program.event == "life.change")
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
                self.assertEqual(OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID, program.handlers[0]["handler_id"])
                self.assertIn(capability, program.capability_dependencies)
                self.assertTrue(self.db.rulings(self.db.lookup(name, fuzzy=False)))
                dependencies = tuple(dep for dep in program.capability_dependencies if dep != capability)
                without = replace(program, capability_dependencies=dependencies,
                                  capability_closure=(self.registry.closure(dependencies, profile=PROFILE).to_dict()
                                                      if dependencies else None))
                result = bind_semantic_program_runtime(without, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", result["blockers"])
        rain = self.db.lookup("Rain of Gore", fuzzy=False)
        rain_ir = compile_oracle_card(rain, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual([rain.oracle_text], [residual.text for residual in rain_ir.material_residuals])
        self.assertIsNone(static_opponent_life_gain_to_loss_handler(PRINTED_CLAUSE + " Draw a card."))

    def test_typed_conversion_requires_positive_opponent_gain_and_keeps_source_and_amount(self):
        _, descriptor, _ = static_opponent_life_gain_to_loss_handler(PRINTED_CLAUSE)
        handler = OpponentLifeGainToLossHandler()
        effect = handler.replacement_effect(descriptor, LifeReplacementSourceContext("source", "A"))
        for seat, direction, amount, expected in (
            ("B", "gain", 3, "loss"), ("A", "gain", 3, "gain"),
            ("B", "gain", 0, "gain"), ("B", "loss", 3, "loss"),
        ):
            with self.subTest(seat=seat, direction=direction, amount=amount):
                event = ReplaceableEvent(f"life:{seat}:{direction}:{amount}", "life.change", seat, {
                    "direction": direction, "amount": amount, "source": "generator",
                    "source_controller": "C", "cause": "effect",
                })
                selections = (effect.effect_id,) if expected != direction else ()
                actual = resolve_replacements(event, (effect,), selections=selections)
                expected_payload = {**event.payload, "direction": expected}
                if selections:
                    expected_payload["replacement_choosers"] = {effect.effect_id: seat}
                self.assertEqual(expected_payload, dict(actual.payload))
                self.assertEqual((event.event_id, seat), (actual.event_id, actual.affected_player))
        gain = ReplaceableEvent("invalid-gain", "life.change", "B", {"direction": "gain", "amount": 3})
        for invalid_direction in ("gain", "draw"):
            forged = replace(effect, operations=(SetField(field="direction", value=invalid_direction),))
            with self.assertRaises(ReplacementEffectError):
                resolve_replacements(gain, (forged,), selections=(forged.effect_id,))
        for invalid in ({"schema_version": True}, {"schema_version": 2}, {"scope": "any"}, {"event": "damage"}):
            with self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, **invalid})

    def test_conversion_direction_mutation_is_killed(self):
        lower = OpponentLifeGainToLossHandler.replacement_effect

        def keep_the_gain(handler, descriptor, context):
            result = lower(handler, descriptor, context)
            return replace(result, operations=(MultiplyAmount(field="amount", factor=1),))

        with patch.object(OpponentLifeGainToLossHandler, "replacement_effect", keep_the_gain):
            case = type(self)("test_typed_conversion_requires_positive_opponent_gain_and_keeps_source_and_amount")
            result = unittest.TestResult()
            case.run(result)
            self.assertEqual(1, len(result.failures))
            self.assertEqual([], result.errors)

    def test_614_6_unreplaced_gain_dispatches_only_gain(self):
        game = self.session(119614610)
        gain = self.add(game.engine, "Heroes' Reunion", zone="hand")
        loss_observer = self.add(game.engine, "Exquisite Blood")
        gain_observer = self.add(game.engine, "Sanguine Bond", seat="B")
        for card in (gain, loss_observer, gain_observer):
            self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", gain, ["B"])
        self.resolve_top(game)
        self.assertEqual((40, 47), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertEqual(1, self.trigger_count(game, gain_observer))
        self.assertEqual(0, self.trigger_count(game, loss_observer))
        self.replay(game, load=True)

    def test_actual_gain_becomes_loss_and_only_the_matching_loss_observer_triggers(self):
        game = self.session(119614610)
        source = self.add(game.engine, "Tainted Remedy", zone="hand")
        gain = self.add(game.engine, "Heroes' Reunion", zone="hand")
        loss_observer = self.add(game.engine, "Exquisite Blood")
        gain_observer = self.add(game.engine, "Sanguine Bond", seat="B")
        for card in (source, gain, loss_observer, gain_observer):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "B": 1, "G": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"G": 1, "W": 1})
        self.resolve_top(game)
        self.cast_for(game, "A", gain, ["B"])
        self.resolve_top(game)
        self.assertEqual((40, 33), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertEqual(0, self.trigger_count(game, gain_observer))
        self.assertEqual(1, self.trigger_count(game, loss_observer))
        self.resolve_top(game)
        self.assertEqual((47, 33), tuple(game.state.players[seat].life for seat in "AB"))
        self.replay(game, load=True)

    def test_actual_affected_player_orders_conversion_against_doubling_and_replays_privately(self):
        cases = (("Tainted Remedy", 2, "lose that much", 7),
                 ("Plague Drone", 3, "multiply life gained", 14))
        for name, generic, first, loss in cases:
            with self.subTest(name=name, first=first):
                game = self.session(119616100 + generic)
                source = self.add(game.engine, name, zone="hand")
                double = self.add(game.engine, "Boon Reflection", seat="B")
                gain = self.add(game.engine, "Heroes' Reunion", zone="hand")
                private = self.add(game.engine, "Humble", seat="B", zone="hand", ref="life-conversion-private")
                for card in (source, double, gain):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": generic, "B": 1, "W": 1, "G": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", source, reserve={"G": 1, "W": 1})
                self.resolve_top(game)
                self.cast_for(game, "A", gain, ["B"])
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
                self.assertEqual(40, game.state.players["B"].life)
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                choice = next(option for option in options if first in option["label"])
                command = {"action_id": "choose", "replacement": choice["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertFalse(game.act("pilot:B", {**command, "replacement": "unoffered-replacement"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                for seat in "ACD":
                    packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
                    self.assertNotIn(choice["id"], packet)
                    self.assertNotIn(private.ref, packet)
                game = self.replay(game, load=True)
                applied = game.act("pilot:B", command)
                self.assertTrue(applied.ok, applied.summary)
                self.assertEqual([40, 40 - loss, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
                self.replay(game, load=True)

    def test_sulfuric_vortex_lets_the_affected_player_order_zero_gain_against_conversion(self):
        for index, (label, life) in enumerate((("gain no life", 40), ("lose that much", 33))):
            with self.subTest(first=label):
                game = self.session(119616120 + index)
                vortex = self.add(game.engine, "Sulfuric Vortex", zone="hand")
                remedy = self.add(game.engine, "Tainted Remedy")
                gain = self.add(game.engine, "Heroes' Reunion", zone="hand")
                observer = self.add(game.engine, "Sanguine Bond", seat="B")
                for card in (vortex, remedy, gain, observer):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 1, "R": 2, "G": 1, "W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", vortex, reserve={"G": 1, "W": 1})
                self.resolve_top(game)
                self.cast_for(game, "A", gain, ["B"])
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                choice = next(option for option in options if label in option["label"])
                command = {"action_id": "choose", "replacement": choice["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([40, life, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
                self.assertEqual(0, self.trigger_count(game, observer))
                self.replay(game, load=True)

    def test_actual_humble_ends_the_original_drones_flying_and_gain_conversion(self):
        game = self.session(119614405)
        source = self.add(game.engine, "Plague Drone", zone="hand")
        humble = self.add(game.engine, "Humble", zone="hand")
        first = self.add(game.engine, "Heroes' Reunion", zone="hand", ref="life-conversion-first-gain")
        second = self.add(game.engine, "Heroes' Reunion", zone="hand", ref="life-conversion-second-gain")
        for card in (source, humble, first):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "B": 1, "G": 2, "W": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"G": 2, "W": 3})
        self.resolve_top(game)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.cast_for(game, "A", first, ["B"])
        self.resolve_top(game)
        self.assertEqual(33, game.state.players["B"].life)
        self.cast_for(game, "A", humble, [source.ref], reserve={"G": 1, "W": 1})
        self.resolve_top(game)
        self.assertNotIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.cast_for(game, "A", second, ["B"])
        self.resolve_top(game)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_lifelink_converts_but_a_prohibited_gain_never_occurs(self):
        for prohibit in (False, True):
            with self.subTest(prohibit=prohibit):
                game = self.session(119710030 + prohibit)
                source = self.add(game.engine, "Plague Drone", seat="B")
                attacker = self.add(game.engine, "Child of Night")
                attacker.acquired_control_turn_count = -1
                for card in (source, attacker):
                    self.assert_closed(game, card)
                if prohibit:
                    denial = self.add(game.engine, "Skullcrack", zone="hand")
                    self.assert_closed(game, denial)
                self.prepare(game, mana={"C": 1, "R": 1})
                self.checkpoint(game)
                if prohibit:
                    self.cast_for(game, "A", denial, ["D"])
                    self.resolve_top(game)
                self.attack(game, [(attacker, "C")])
                self.until(game, lambda session: session.state.phase == "postcombat_main")
                self.assertEqual((40 if prohibit else 38, 40, 38, 37 if prohibit else 40),
                                 tuple(game.state.players[seat].life for seat in "ABCD"))
                self.replay(game, load=True)


class OwnTurnOpposingLifeLossMultiplierNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        stock = read_card_fixture(source)
        base = next(card for card in stock["cards"] if card["name"] == "Generic Bound Body")
        cards = [
            {**base, "oracle_id": "00000000-0000-4000-8000-000000012245", "name": "Midnight Ledger",
             "type_line": "Enchantment", "power": None, "toughness": None,
             "oracle_text": "If an opponent would lose life during your turn, that player loses twice that much life instead."},
            {**base, "oracle_id": "00000000-0000-4000-8000-000000012250", "name": "Tithe Kettle",
             "type_line": "Artifact", "power": None, "toughness": None, "oracle_text": "{T}, Pay 2 life: Add {C}.",
             "produced_mana": ["C"]},
            {**base, "oracle_id": "00000000-0000-4000-8000-000000012251", "name": "Lantern Aid",
             "power": "2", "toughness": "2", "oracle_text": "Lifelink", "keywords": ["Lifelink"]},
        ]
        original = folder / "opposing-loss-original.json"
        original.write_text(json.dumps({**stock, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "opposing-loss.sqlite3"
        build_fixture_database([source, original], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original own-turn loss", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _payment_result(self, *, active):
        game = self.session(122451 + (active == "B"))
        game.state.config.semantic_policy = "trusted_only"
        ledger = self.add(game.engine, "Midnight Ledger", seat="A")
        first = self.add(game.engine, "Tithe Kettle", seat="B", ref="first-kettle")
        spare = self.add(game.engine, "Tithe Kettle", seat="B", ref="spare-kettle")
        game.state.players["B"].life = 5
        for card in (ledger, first, spare):
            self.assert_closed(game, card)
        self.prepare(game, actor=active, active=active)
        self.checkpoint(game)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{first.ref}:")]
        result = game.act("pilot:B", {"action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)
        expected_loss = 4 if active == "A" else 2
        self.assertEqual(5 - expected_loss, game.state.players["B"].life, "Affordable payment loses its modified actual amount")
        pay, = [row for row in game.state.events if row.code == "life.pay" and row.actor == "B"]
        self.assertEqual((2, 5, 5 - expected_loss), (pay.details["amount"], pay.details["before"], pay.details["after"]))
        if active == "A":
            self.assertEqual(4, pay.details["life_lost"])
            self.assertTrue(any(row["source"] == ledger.ref for row in pay.details["replacements"]))
            self.priority(game, "B")
            offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertFalse(any(row["id"].startswith(f"activate:{spare.ref}:") for row in offers))
            before = authoritative_state_hash(game.state)
            result = game.act("pilot:B", {"action_id": f"activate:{spare.ref}:ab1"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_loss_replacement_distinguishes_asked_price_and_actual_payment_loss(self):
        self._payment_result(active="A")
        self._payment_result(active="B")

    def test_damage_and_lifelink_keep_the_original_amount_with_doubled_life_loss(self):
        game = self.session(122453)
        game.state.config.semantic_policy = "trusted_only"
        ledger = self.add(game.engine, "Midnight Ledger")
        lifelink = self.add(game.engine, "Lantern Aid")
        lifelink.acquired_control_turn_count = -1
        self.assert_closed(game, ledger)
        self.assert_closed(game, lifelink)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(lifelink, "C")])
        self.until(game, lambda current: current.state.step == "end_combat")
        self.assertEqual(36, game.state.players["C"].life)
        self.assertEqual(42, game.state.players["A"].life)
        damage, = [event for row in game.state.events if row.code == "combat.damage"
                   for event in row.details["damage_events"] if event["target"] == "C" and event["amount"] > 0]
        self.assertEqual(2, damage["amount"])
        self.replay(game, load=True)

    def test_using_printed_payment_as_committed_loss_mutation_is_killed(self):
        from quorune.native_rules import native

        self._payment_result(active="A")
        with patch.object(native, "compose_own_turn_payment_loss", side_effect=lambda effects, actor, amount, handler: (amount, [])):
            with self.assertRaisesRegex(AssertionError, "Affordable payment loses its modified actual amount"):
                self._payment_result(active="A")
