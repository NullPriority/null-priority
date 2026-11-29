"""Command Bridge's optional entry tap through native play and exact replay."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase
from quorune.compiler.activated_tap_costs import fixed_tap_activation_cost_choice
from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
from quorune.compiler.source_maintenance_nodes import source_maintenance_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_effect_payment import ENTRY_PERMANENT_TAP_PAYMENT_VERSION, FixedEffectPaymentSpec
from quorune.haste import is_summoning_sick
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.source_maintenance import SOURCE_MAINTENANCE_MECHANIC, entry_permanent_tap_runtime_dependencies
from scripts.build_test_database import build_fixture_database


class CommandBridgeEntryPaymentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        basics = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        names = {"Generic Bound Commander", "Generic Bound Plains"}
        basics["cards"] = [row for row in basics["cards"] if row["name"] in names]
        basics["rulings"] = []
        basic = local / "basic.json"
        basic.write_text(json.dumps(basics), encoding="utf-8")
        database = local / "command-bridge.sqlite3"
        build_fixture_database([basic, fixtures / "command-bridge-entry-payment-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Entry payment", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    @staticmethod
    def card(game, previous):
        return game.state.cards[previous.object_id]

    @staticmethod
    def bridge_triggers(game, bridge):
        return [item for item in game.state.stack if item.source_object_id == bridge.object_id]

    def start(self, seed):
        game = self.session(seed)
        bridge = self.add(game.engine, "Command Bridge", zone="hand")
        self.assert_closed(game, bridge)
        return game, bridge

    def play(self, game, bridge, mana=None):
        self.prepare(game, mana=mana or {})
        self.checkpoint(game)
        self.accept(game, "A", {"action_id": "play-land:" + bridge.ref})
        self.assertTrue(self.card(game, bridge).tapped)
        trigger, = self.bridge_triggers(game, bridge)
        self.assertEqual(("A", []), (trigger.controller, trigger.targets))
        return trigger

    def offer(self, game, *, eligible):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]
        schemas = [action["choice_schema"] for action in decision["ctx"]["legal_actions"]
                   if action.get("choice_schema", {}).get("field") == "cards"]
        schema, = schemas
        self.assertEqual(sorted(card.ref for card in eligible), schema["legal_refs"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])

    def pay(self, game, card=None):
        self.accept(game, "A", {"action_id": "choose", "cards": [card.ref] if card is not None else []})

    def twiddle_untap(self, game, spell, subject):
        self.cast_for(game, "A", spell, [subject.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.accept(game, "A", {"action_id": "choose", "choice": "untap"})
        self.assertFalse(self.card(game, subject).tapped)

    def test_native_offer_and_payment_include_summoning_sick_and_noncreatures(self):
        game, bridge = self.start(151001)
        mana_land = self.add(game.engine, "Island", ref="entry-land")
        creature = self.add(game.engine, "Grizzly Bears", ref="entry-new-creature")
        creature.acquired_control_turn_count = game.state.players["A"].turns_begun
        artifact = self.add(game.engine, "Vedalken Orrery", ref="entry-artifact")
        already = self.add(game.engine, "Plains", ref="already-tapped")
        already.tapped = True
        foreign = self.add(game.engine, "Ornithopter", seat="B", ref="entry-foreign")
        self.play(game, bridge)
        self.assertTrue(is_summoning_sick(game.engine, self.card(game, creature)))
        legal = (mana_land, artifact, creature)
        self.offer(game, eligible=legal)
        for invalid in (foreign, already, bridge):
            self.reject(game, "A", {"action_id": "choose", "cards": [invalid.ref]})
        self.reject(game, "A", {"action_id": "choose", "cards": [mana_land.ref, artifact.ref]})
        self.reject(game, "B", {"action_id": "choose", "cards": [creature.ref]})
        game = self.replay(game, load=True)
        self.pay(game, creature)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.card(game, creature).tapped)
        self.assertFalse(self.card(game, artifact).tapped)
        self.assertFalse(self.card(game, mana_land).tapped)
        self.assertEqual("battlefield", self.card(game, bridge).zone)
        self.replay(game, load=True)

    def test_native_source_can_pay_after_untap_and_its_mana_ability_still_works(self):
        game, bridge = self.start(151002)
        first = self.add(game.engine, "Twiddle", zone="hand", ref="first-untap")
        second = self.add(game.engine, "Twiddle", zone="hand", ref="second-untap")
        self.play(game, bridge, {"U": 2})
        self.twiddle_untap(game, first, bridge)
        self.offer(game, eligible=(bridge,))
        self.pay(game, bridge)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.card(game, bridge).tapped)
        self.twiddle_untap(game, second, bridge)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana, = [row for row in actions if row["id"].startswith("activate:" + bridge.ref + ":")]
        self.accept(game, "A", {"action_id": mana["id"], "mana_choice": "G"})
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertTrue(self.card(game, bridge).tapped)
        self.replay(game, load=True)

    def test_decline_and_unavailable_payment_sacrifice_the_original_land(self):
        for have_option in (False, True):
            with self.subTest(have_option=have_option):
                game, bridge = self.start(151003 + have_option)
                if have_option:
                    available = self.add(game.engine, "Plains", ref="unused-payment")
                self.play(game, bridge)
                if have_option:
                    self.offer(game, eligible=(available,))
                    self.pay(game)
                    self.assertFalse(self.card(game, available).tapped)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", self.card(game, bridge).zone)
                self.assertIn(bridge.object_id, game.state.players["A"].zones["graveyard"])
                self.replay(game, load=True)

    def test_transfer_keeps_original_payer_and_decline_cannot_sacrifice(self):
        game, bridge = self.start(151005)
        gift = self.add(game.engine, "Harmless Offering", zone="hand")
        timing = self.add(game.engine, "Vedalken Orrery")
        self.play(game, bridge, {"C": 2, "R": 1})
        self.cast_for(game, "A", gift, ["B", bridge.ref])
        self.resolve_top(game)
        self.assertEqual(("A", "B"), (self.card(game, bridge).owner, self.card(game, bridge).controller))
        self.offer(game, eligible=(timing,))
        self.pay(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.card(game, bridge).zone)
        self.replay(game, load=True)

    def test_native_flicker_enters_again_and_old_refusal_cannot_sacrifice_it(self):
        game, bridge = self.start(151006)
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        artifact = self.add(game.engine, "Vedalken Orrery")
        land = self.add(game.engine, "Plains")
        original = self.play(game, bridge, {"C": 2, "U": 1})
        previous = self.card(game, bridge).logical_object_id
        self.cast_for(game, "A", flicker, [bridge.ref, artifact.ref])
        self.resolve_top(game)
        self.assertNotEqual(previous, self.card(game, bridge).logical_object_id)
        self.assertTrue(self.card(game, bridge).tapped)
        self.assertEqual(original.ref, self.bridge_triggers(game, bridge)[0].ref)
        self.assertEqual(2, len(self.bridge_triggers(game, bridge)))
        self.offer(game, eligible=(artifact, land))
        self.pay(game, artifact)
        self.offer(game, eligible=(land,))
        game = self.replay(game, load=True)
        self.pay(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.card(game, bridge).zone)
        self.assertTrue(self.card(game, artifact).tapped)
        self.replay(game, load=True)

    def test_phased_source_and_donor_do_not_cancel_the_other_land_payment(self):
        game, bridge = self.start(151007)
        first = self.add(game.engine, "Reality Ripple", zone="hand", ref="phase-bridge")
        second = self.add(game.engine, "Reality Ripple", zone="hand", ref="phase-artifact")
        artifact = self.add(game.engine, "Vedalken Orrery")
        land = self.add(game.engine, "Plains")
        self.play(game, bridge, {"C": 2, "U": 2})
        for spell, subject in ((first, bridge), (second, artifact)):
            self.cast_for(game, "A", spell, [subject.ref])
            self.resolve_top(game)
            self.assertTrue(self.card(game, subject).phased_out)
        self.offer(game, eligible=(land,))
        self.pay(game, land)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.card(game, bridge).zone)
        self.assertTrue(self.card(game, land).tapped)
        self.replay(game, load=True)

    def test_dedicated_descriptor_does_not_authorize_other_payment_scopes(self):
        text = "tap an untapped permanent you control"
        self.assertIsNone(fixed_tap_activation_cost_choice(text))
        self.assertIsNone(fixed_effect_payment_spec(text))
        for prefix in ("At the beginning of your upkeep, sacrifice this land unless you ",
                       "When another land enters, sacrifice this land unless you "):
            self.assertIsNone(source_maintenance_template(prefix + text + ".", card_name="Witness"))
        spec = source_maintenance_template(
            "When this land enters, sacrifice it unless you " + text + ".", card_name="Witness",
        ).spec
        with self.assertRaises(ValueError):
            FixedEffectPaymentSpec.from_dict(spec.payment.to_dict())
        for changes in ({"schema_version": 3}, {"amount": 2}, {"predicate": ObjectQuerySpec(
                zones=("battlefield",), controller="$controller", tapped=False, include_phased_out=True)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(spec.payment, **changes)
        effect = spec.effect()
        fields = dict(target_schema=None, coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, SOURCE_MAINTENANCE_MECHANIC),
                      effects=(effect,), event="permanent.enter.self", active_zone="battlefield",
                      event_condition=None, cost_schema=None, handlers=(), trigger_limit=None)
        self.assertEqual(ENTRY_PERMANENT_TAP_PAYMENT_VERSION, spec.payment.schema_version)
        self.assertTrue(entry_permanent_tap_runtime_dependencies(SimpleNamespace(**fields), effect))
        for variant in ({"event": "step.begin"}, {"target_schema": {"kind": "object"}},
                        {"effects": (effect, effect)}, {"coverage": (SOURCE_MAINTENANCE_MECHANIC,)}):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                entry_permanent_tap_runtime_dependencies(SimpleNamespace(**(fields | variant)), effect)
