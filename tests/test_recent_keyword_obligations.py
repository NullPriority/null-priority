"""Independent CR 702 controls for current keyword evidence candidates."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import ROOT
from test_bound_effect_programs import record
from quorune.activation_mana_cost import ActivationManaCostOption
from quorune.activation_usage import ActivationLimit, activation_usage_verdict, commit_activation_usage
from quorune.cast_lifecycles import (
    FixedCastLifecycleError, FixedCastLifecycleSpec, compile_fixed_cast_lifecycle,
)
from quorune.compiler.keyword_event_effect_nodes import fixed_keyword_event_effect_spec
from quorune.harmonize import TAP_PAYMENT, HarmonizeTapPayment, harmonize_generic_reduction
from quorune.increment_model import increment_condition_holds
from quorune.oracle_ir import compile_oracle_card
from quorune.permanent_designations import current_harnessed
from quorune.power_up import current_power_up_mana_options
from quorune.power_up_model import PowerUpSpec
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.increment_condition import current_increment_condition
from quorune.spell_resolution_name_model import SpellResolutionNameLedger


class PriceAndHistoryTests(unittest.TestCase):
    @staticmethod
    def lifecycle(text):
        return compile_fixed_cast_lifecycle(material_line=text, oracle_line=text, line_index=0)

    def test_harmonize_payment_keeps_signed_power_and_requires_the_announced_incarnation(self):
        worker = SimpleNamespace(object_id="A-card", ref="worker", logical_object_id="A-card@2")
        for power, expected in ((-3, 0), (0, 0), (4, 4)):
            with self.subTest(power=power):
                payment = HarmonizeTapPayment(worker.object_id, worker.ref, worker.logical_object_id, power)
                option = {TAP_PAYMENT: payment.to_dict()}
                restored = HarmonizeTapPayment.from_dict(deepcopy(option[TAP_PAYMENT]))
                self.assertTrue(restored.matches(worker))
                self.assertEqual(power, restored.power)
                self.assertEqual(expected, harmonize_generic_reduction(option))
                for field in ("object_id", "ref", "logical_object_id"):
                    wrong = SimpleNamespace(**{**vars(worker), field: "changed"})
                    self.assertFalse(restored.matches(wrong))
                self.assertEqual(payment.to_dict(), option[TAP_PAYMENT])
        self.assertEqual(0, harmonize_generic_reduction({}))
        with self.assertRaises(ValueError):
            harmonize_generic_reduction({TAP_PAYMENT: {**payment.to_dict(), "power": True}})

    def test_warp_and_mayhem_alternative_prices_never_share_a_source_zone(self):
        for text, zone, option_id in (
            ("Warp {1}{B}", "hand", "warp"),
            ("Mayhem {1}{B}", "graveyard", "mayhem"),
        ):
            with self.subTest(text=text):
                spec = self.lifecycle(text)
                self.assertIsNotNone(spec)
                option = spec.fixed_cost_option()
                self.assertEqual((zone, option_id, "alternate"), (
                    option["source_zone"], option["id"], option["kind"],
                ))
                self.assertEqual({"GENERIC": 1, "B": 1}, {
                    key: amount for key, amount in option["requirements"].items() if amount
                })
                self.assertEqual(spec, FixedCastLifecycleSpec.from_dict(option["fixed_cast_lifecycle"]))
                with self.assertRaises(FixedCastLifecycleError):
                    spec.printed_zone_cost_option({"id": "normal", "requirements": {"G": 1}})
        bare = self.lifecycle("Mayhem")
        printed = {"id": "normal", "requirements": {"GENERIC": 5, "U": 2}}
        option = bare.printed_zone_cost_option(printed)
        self.assertEqual("graveyard", option["source_zone"])
        self.assertEqual("zone_cast", option["kind"])
        self.assertEqual(printed["requirements"], option["requirements"])
        self.assertEqual([], option["_additional_option_costs"])
        option["requirements"]["U"] = 0
        self.assertEqual(2, printed["requirements"]["U"])

    def test_paradigm_first_resolution_is_per_controller_and_resume_is_idempotent(self):
        ledger = SpellResolutionNameLedger()
        names = ("A Shared Lesson",)
        for ref, player, spell_names, expected in (
            ("one", "A", names, True),
            ("two", "B", names, True),
            ("three", "A", names, False),
            ("four", "A", ("A Different Lesson",), True),
            ("five", "C", (), False),
        ):
            with self.subTest(ref=ref):
                ledger, fact = ledger.begin(stack_ref=ref, controller=player, names=spell_names)
                self.assertIs(expected, fact.require_known_first())
                restored = SpellResolutionNameLedger.from_dict(ledger.to_dict())
                resumed, retained = restored.begin(stack_ref=ref, controller=player, names=spell_names)
                self.assertEqual(fact, retained)
                self.assertEqual(ledger.to_dict(), resumed.to_dict())
                with self.assertRaises(ValueError):
                    resumed.begin(stack_ref=ref, controller="D", names=spell_names)
                ledger = resumed.finish(ref)
                self.assertNotIn(ref, ledger.pending)

    def test_power_up_matching_and_excess_preserve_unmatched_colored_and_colorless_costs(self):
        ability = SimpleNamespace(power_up=PowerUpSpec())
        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=8, annotations={})
        effective = {"mana_cost": "{2}{W}{C}"}
        host = SimpleNamespace(state=SimpleNamespace(turn_sequence=8), _effective_card_data=lambda card: effective)
        original = FrozenMap({"GENERIC": 5, "W": 1, "G": 1, "C": 1})
        base = (ActivationManaCostOption("base", original),)
        for printed, remaining in (
            ("{2}{W}{C}", {"GENERIC": 3, "G": 1}),
            ("{2}{W}{W}", {"GENERIC": 2, "G": 1, "C": 1}),
            ("{C}{C}{C}", {"GENERIC": 3, "G": 1, "W": 1}),
            ("{6}{U}", {"G": 1, "W": 1, "C": 1}),
        ):
            with self.subTest(cost=printed):
                effective["mana_cost"] = printed
                option, = current_power_up_mana_options(host, source, ability, base)
                self.assertEqual(remaining, {k: v for k, v in option.requirements.items() if v})
                self.assertEqual((option,), current_power_up_mana_options(host, source, ability, base))
        self.assertEqual(5, original["GENERIC"])
        limit = ActivationLimit.POWER_UP_ONCE
        commit_activation_usage(source, ability_id="first", limit=limit, turn_sequence=8)
        host.state.turn_sequence = 9
        self.assertEqual(base, current_power_up_mana_options(host, source, ability, base))
        for key, available in (("first", False), ("second", True)):
            self.assertIs(available, activation_usage_verdict(
                source, ability_id=key, limit=limit, turn_sequence=9,
            ).available)


class KeywordEventTests(unittest.TestCase):
    def test_attack_triggers_share_source_filter_but_keep_distinct_results(self):
        warrior = fixed_keyword_event_effect_spec("Mobilize 3")
        mana = fixed_keyword_event_effect_spec("Firebending 3")
        for spec in (warrior, mana):
            self.assertEqual("creature.attacks", spec.event)
            self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, spec.event_condition)
        tokens, = warrior.effects
        self.assertEqual(("choose_attacking_token_destinations", "$controller", 3), (
            tokens["op"], tokens["player"], tokens["quantity"],
        ))
        self.assertEqual({
            "type_line": "Creature — Warrior", "power": "1", "toughness": "1", "colors": ["R"],
        }, tokens["characteristics"])
        red, = mana.effects
        self.assertEqual(("mana", "$controller", "R", 3, "end_of_combat"), (
            red["op"], red["player"], red["color"], red["amount"], red["retain_until"],
        ))
        for text in ("Firebending 3. Draw a card.", "Mobilize 3 and gain 3 life."):
            self.assertIsNone(fixed_keyword_event_effect_spec(text))

    def test_infinity_requires_a_present_harnessed_permanent(self):
        stone = SimpleNamespace(zone="battlefield", phased_out=False, face_down=False, harnessed=False)
        self.assertFalse(current_harnessed(stone))
        stone.harnessed = True
        self.assertTrue(current_harnessed(stone))
        stone.phased_out = True
        self.assertFalse(current_harnessed(stone))
        stone.phased_out = False
        stone.zone = "exile"
        self.assertFalse(current_harnessed(stone))

    def test_increment_checks_each_instance_against_updated_size_and_original_paid_fact(self):
        source = SimpleNamespace(
            object_id="body", logical_object_id="body@1", zone="battlefield",
            phased_out=False, controller="A",
        )
        stats = {"power": 2, "toughness": 3}
        host = SimpleNamespace(
            _effective_card_data=lambda card: {"type_line": "Creature"},
            _type_parts=lambda line: ({"creature"}, set(), set()),
            _numeric_stat=lambda oid, stat: stats[stat],
        )
        context = {"controller": "A", "mana_spent_total": 3}
        self.assertFalse(current_increment_condition(host, source, {**context, "controller": "B"}))
        self.assertTrue(current_increment_condition(host, source, context))
        pending = {**context, "source_logical_object_id": source.logical_object_id}
        source.controller = "B"
        for power, toughness, expected in ((2, 3, True), (3, 4, False), (4, 2, True), (3, 3, False)):
            with self.subTest(power=power, toughness=toughness):
                stats.update(power=power, toughness=toughness)
                self.assertIs(expected, increment_condition_holds(
                    is_creature=True, power=power, toughness=toughness, mana_spent=3,
                ))
                self.assertIs(expected, current_increment_condition(host, source, pending))
        stats.update(power=1, toughness=1)
        source.logical_object_id = "body@3"
        self.assertFalse(current_increment_condition(host, source, pending))
        self.assertEqual(3, pending["mana_spent_total"])


class KeywordAdmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, type_line, keyword):
        card = replace(record(text, type_line), keywords=(keyword,))
        return compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review",
        )

    def test_job_select_keeps_hero_distinct_from_other_equipment_tokens(self):
        for keyword, name, power, colors in (
            ("Job select", "Hero Token", "1", []),
            ("For Mirrodin!", "Rebel Token", "2", ["R"]),
        ):
            with self.subTest(keyword=keyword):
                ir = self.compile(keyword, "Artifact — Equipment", keyword)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                self.assertEqual("create_token_then_attach_source", effect["op"])
                self.assertEqual("$source.zone_object", effect["source"])
                token = effect["token"]
                self.assertEqual(name, token["name"])
                fields = token["characteristics"]
                self.assertEqual((power, power, colors), (fields["power"], fields["toughness"], fields["colors"]))

    def test_unowned_teamwork_and_beam_me_up_never_authorize_a_plain_spell(self):
        # An independently supported body cannot account for the cost or its
        # dependent target. This is negative admission evidence only.
        for keyword, text in (
            ("Teamwork", "Teamwork 3\nDraw a card."),
            ("Teamwork", "Teamwork 3\nDraw a card. If teamwork was used to cast this spell, destroy target artifact."),
            ("Beam me up", "Beam me up {1}{U}\nDraw a card."),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, "Sorcery", keyword)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        ir = self.compile("This creature can't be beamed up.", "Creature — Wizard", "Beam me up")
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_firebend_listener_cannot_be_treated_as_mana_on_attack(self):
        ir = self.compile("Whenever you firebend, draw a card.", "Creature — Wizard", "Firebending")
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
