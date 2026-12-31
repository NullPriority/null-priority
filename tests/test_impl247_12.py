"""November CR 702.33d-f. Exercise host dispatch without granting new trust."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from quorune.compiled_kicker import ANNOUNCED_KICKER_COUNT, KickerAnnouncement, validate_kicker_commit
from quorune.kicker import compile_fixed_mana_kicker
from quorune.multikicker_model import FixedManaMultikickerSpec, MULTIKICKER_COUNT_FIELD, MULTIKICKER_FIELD
from quorune.paired_kicker import (
    PAIRED_KICKER_PAID_FIELD, PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES,
    PairedKickerPaid, PairedManaKickerSpec, paired_kicker_descriptor, paired_kicker_spec,
)
from quorune.rules.casting.multikicker_costs import (
    expand_multikicker_options, multikicker_cast_context, validate_multikicker_commit,
)
from quorune.rules.casting.spell_context import declared_spell_context
from quorune.rules.event_subscriptions import source_event_intervening_recheck
from quorune.rules.paired_kicker_triggers import (
    CAPABILITY, paired_kicker_trigger_condition, paired_kicker_trigger_program_dependencies,
    recheck_source_paired_kicker,
)
from quorune.rules.spell_cast_events import (
    SOURCE_KICKED_CAST_CAPABILITY, SpellCastEvent, SpellCastEventError, recheck_source_kicked_cast,
)
from quorune.trigger_discovery import semantic_event_matches


class IndependentKickerTests(unittest.TestCase):
    def setUp(self):
        self.source = SimpleNamespace(
            ref="C7", object_id="card7", logical_object_id="card7@2", controller="B",
            oracle_id="printed", owner="A", zone="stack", annotations={},
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(active_player="B", cards={"card7": self.source}),
            active_seats=("A", "B", "C", "D"),
        )
        self.pair = PairedManaKickerSpec(("{G}", "{G}"), schema_version=2)
        self.repeated = FixedManaMultikickerSpec("front:multikicker:line:1", {
            "GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
        })

    def event(self, option):
        paid = PairedKickerPaid.from_option(option)
        return SpellCastEvent(
            schema_version=9, card_ref="C7", object_id="card7", logical_object_id="card7@2",
            controller="B", origin="hand", stack_ref="S1", types=("creature",), mana_value=2,
            owner="A", active_player="B", caster_spell_number=1, kicked=True, has_x_cost=False,
            has_adventure=False, keywords=(), phase="precombat_main", targets=(),
            creature_target_controllers=(), mana_spent_total=2 + len(paid.selected_ordinals),
            physical_card=True, paired_kicker_paid=paid,
        )

    def program(self, ordinal):
        condition = paired_kicker_trigger_condition("{G}", spec=self.pair, ordinal=ordinal)
        return SimpleNamespace(
            oracle_id="printed", event="spell.cast", active_zone="stack", event_condition=condition,
            capability_dependencies=(CAPABILITY,), effects=(), target_schema=None, coverage=(),
        )

    def test_ordinal_costs_preserve_native_legacy_contract_and_admission(self):
        from _quorune_rules_native import paired_kicker_extra_costs

        first, second = self.pair.mana_vectors
        self.assertIsNone(paired_kicker_extra_costs(first, second))
        options = self.pair.cast_cost_options()
        self.assertEqual(options, self.pair.cast_cost_options())
        self.assertEqual([{"G": 1}, {"G": 1}, {"G": 2}], [row["requirements"] for row in options])
        self.assertEqual(["paired-kicker:1", "paired-kicker:2", "paired-kicker:3"],
                         [row["id"] for row in options])
        self.assertEqual(3, len({row["label"] for row in options}))
        self.assertIsNone(paired_kicker_spec("Kicker {G} and/or {G}"))
        with self.assertRaises(ValueError):
            PairedManaKickerSpec.from_dict(self.pair.to_dict())
        with self.assertRaises(ValueError):
            paired_kicker_descriptor(self.pair)
        for bad in (None, True, 0, 3, "1"):
            with self.subTest(ordinal=bad), self.assertRaises(ValueError):
                self.program(bad)
        with self.assertRaises(ValueError):
            paired_kicker_trigger_condition("{R}", spec=self.pair, ordinal=2)
        with self.assertRaises(ValueError):
            paired_kicker_trigger_program_dependencies(self.program(1), None)
        old = paired_kicker_spec("Kicker {G} and/or {U}")
        self.assertEqual(paired_kicker_extra_costs(*old.mana_vectors),
                         paired_kicker_extra_costs(*old.mana_vectors, ordinal_links=True))
        legacy = self.event(old.cast_cost_options()[1])
        self.assertNotIn(PAID_PAIRED_KICKER_LINKS, legacy.to_context())
        self.assertEqual(legacy, SpellCastEvent.from_context(legacy.to_context()))
        with self.assertRaises(SpellCastEventError):
            SpellCastEvent.from_context({**legacy.to_context(), PAID_PAIRED_KICKER_LINKS: []})

    def test_equal_prices_dispatch_only_the_linked_trigger_before_and_after_replay(self):
        programs = [self.program(1), self.program(2)]
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=self.pair):
            for option, wanted in zip(self.pair.cast_cost_options(), ((1,), (2,), (1, 2)), strict=True):
                event = self.event(option)
                saved = json.dumps(event.to_context(), sort_keys=True)
                self.assertEqual(event, SpellCastEvent.from_context(json.loads(saved)))
                for context in (event.to_context(), json.loads(saved)):
                    actual = tuple(i for i, p in enumerate(programs, 1)
                                   if semantic_event_matches(self.host, p, self.source, "spell.cast", context))
                    self.assertEqual(wanted, actual)
                    for i, program in enumerate(programs, 1):
                        self.assertEqual(i in wanted, source_event_intervening_recheck(
                            self.host, program, context={**context, "event": "spell.cast"},
                            source_object_id="card7", controller="B",
                        ))
                    for mismatch in ({"card": "C8"}, {"controller": "D"}):
                        self.assertFalse(any(semantic_event_matches(
                            self.host, p, self.source, "spell.cast", {**context, **mismatch},
                        ) for p in programs))
                    self.assertEqual(saved, json.dumps(context, sort_keys=True))
        self.assertEqual({}, self.source.annotations)

    def test_changed_equal_price_mask_and_stale_source_cannot_redirect_a_trigger(self):
        first, second, both = [self.event(row).to_context() for row in self.pair.cast_cost_options()]
        self.assertEqual(first[PAID_PAIRED_KICKER_PRICES], second[PAID_PAIRED_KICKER_PRICES])
        self.assertNotEqual(first[PAID_PAIRED_KICKER_LINKS], second[PAID_PAIRED_KICKER_LINKS])
        for changes in (
            {PAIRED_KICKER_PAID_FIELD: second[PAIRED_KICKER_PAID_FIELD]},
            {PAID_PAIRED_KICKER_LINKS: second[PAID_PAIRED_KICKER_LINKS]},
            {PAID_PAIRED_KICKER_LINKS: both[PAID_PAIRED_KICKER_LINKS]},
            {PAID_PAIRED_KICKER_LINKS: None},
            {PAID_PAIRED_KICKER_LINKS: [True]},
        ):
            with self.subTest(changes=changes), self.assertRaises(SpellCastEventError):
                SpellCastEvent.from_context({**first, **changes})
        del both[PAID_PAIRED_KICKER_LINKS]
        with self.assertRaises(SpellCastEventError):
            SpellCastEvent.from_context(both)
        context = {**first, "event": "spell.cast"}

        def recheck(program):
            return recheck_source_paired_kicker(
                self.host, program, context, controller="B", source_object_id="card7",
            )

        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=self.pair):
            self.source.logical_object_id = "card7@3"
            self.assertTrue(recheck(self.program(1)))
            self.assertFalse(recheck(self.program(2)))
            foreign = self.program(1)
            foreign.oracle_id = "granted"
            with self.assertRaises(ValueError):
                recheck(foreign)
            ambiguous = self.program(2)
            ambiguous.event_condition = paired_kicker_trigger_condition("{G}")
            with self.assertRaises(ValueError):
                recheck(ambiguous)
            context["source_logical_object_id"] = "card7@3"
            with self.assertRaises(ValueError):
                recheck(self.program(1))
            del context["source_logical_object_id"]
            context[PAID_PAIRED_KICKER_LINKS] = second[PAID_PAIRED_KICKER_LINKS]
            with self.assertRaises(ValueError):
                recheck(self.program(2))

    @staticmethod
    def stack_context(option):
        proposal = SimpleNamespace(cost_option_id=option["id"], target_groups=[], target_snapshots=[])
        costs = SimpleNamespace(paid_contexts=[], paid_creature_stats=None, paid_exile_creature_stats=None,
                                paid_sacrifice_mana_value=None, paid_sacrifice_characteristics=None)
        return declared_spell_context(
            proposal, {}, option, costs, provenance={}, lifecycle_context={}, method_spec=None,
            used_uncounterable=False, intrinsic_uncounterable=False, used_improvise=False,
        )

    def quote(self, options, repetitions, program=None):
        return expand_multikicker_options(
            self.host, "B", self.source, program, options, {MULTIKICKER_FIELD: self.repeated.to_dict()},
            response={MULTIKICKER_COUNT_FIELD: repetitions},
        )

    def test_declarations_aggregate_before_payment_without_mutating_prior_choices(self):
        base = {"kind": "normal", "id": "normal"}
        options = [base, *self.pair.cast_cost_options()]
        for row in options:
            row["requirements"] = {**dict.fromkeys(self.repeated.requirements, 0), **row.get("requirements", {})}
        before = deepcopy(options)
        with (patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=self.pair),
              patch("quorune.rules.casting.multikicker_costs.compiled_multikicker_spec", return_value=self.repeated)):
            for n in (0, 3):
                quoted = self.quote(options, n)
                self.assertEqual(4, len(quoted))
                for row, count in zip(quoted, (n, n + 1, n + 1, n + 2), strict=True):
                    self.assertEqual(count, row.get(ANNOUNCED_KICKER_COUNT, 0))
                    self.assertEqual(n, row["requirements"]["GENERIC"])
                    self.assertEqual(count, KickerAnnouncement.from_option(row).count)
                    receipts = (validate_kicker_commit(self.host, self.source, row),
                                validate_multikicker_commit(self.host, self.source, row))
                    self.assertEqual(count, sum(receipt.count for receipt in receipts if receipt))
                    stack = self.stack_context(row)
                    self.assertIs(stack["kicked"], count > 0)
                    self.assertNotIn(ANNOUNCED_KICKER_COUNT, stack)
                    if n:
                        self.assertEqual(n, stack[MULTIKICKER_FIELD]["count"])
                    else:
                        self.assertNotIn(MULTIKICKER_FIELD, stack)
                self.assertEqual(before, options)
                self.assertEqual({}, self.source.annotations)
            self.assertEqual([], self.quote(options, True))
            self.assertEqual([], self.quote(options, -1))
            self.assertEqual(0, KickerAnnouncement.from_option(base).count)
            self.assertFalse(self.stack_context(base)["kicked"])

    def test_multikicker_identity_and_announced_count_survive_combined_option(self):
        row = self.pair.cast_cost_options()[0]
        row["requirements"] = {**dict.fromkeys(self.repeated.requirements, 0), **row["requirements"]}
        paid, = self.quote([row], 2)
        identifier = "multikicker:" + self.repeated.instance_id
        self.assertEqual("paired-kicker:1+" + identifier, paid["id"])
        with patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=self.pair):
            for changes in (
                {ANNOUNCED_KICKER_COUNT: True}, {ANNOUNCED_KICKER_COUNT: 2},
                {MULTIKICKER_FIELD: self.repeated.payment_fact(1)},
                {"id": "paired-kicker:1+multikicker:other"},
                {"id": paid["id"] + "+" + identifier}, {"id": "paired-kicker:1"},
                {MULTIKICKER_FIELD: None},
            ):
                forged = {**paid, **changes}
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    validate_kicker_commit(self.host, self.source, forged)
                with self.assertRaises(ValueError):
                    self.stack_context(forged)
        self.assertEqual(self.repeated.payment_fact(2), multikicker_cast_context(paid)[MULTIKICKER_FIELD])
        self.assertEqual({}, self.source.annotations)

    def test_target_locked_repetition_binds_suffix_both_before_and_after_target_binding(self):
        from quorune.rules.multikicker_target_shapes import (
            DAMAGE, TARGET_FIELD, instruction, node_dependencies, target_schema,
        )

        schema = target_schema(DAMAGE, self.repeated)
        effects = (instruction(DAMAGE),)
        program = SimpleNamespace(
            event="resolve", active_zone="stack", target_schema=schema, effects=effects,
            ability_id="spell:front", cost_schema=None, event_condition=None, handlers=(), trigger_limit=None,
            capability_dependencies=node_dependencies(effects, schema),
        )
        normal = {"id": "normal", "requirements": dict.fromkeys(self.repeated.requirements, 0)}
        paid, = self.quote([normal], 2, program)
        self.assertTrue(paid["id"].endswith(":2"))
        self.assertEqual(2, paid[ANNOUNCED_KICKER_COUNT])
        from quorune.rules.casting.target_cardinality import bind_target_count_option

        self.assertEqual(3, paid[TARGET_FIELD])
        bound = bind_target_count_option(program, paid, {"x": 1}, has_mana_x=True)
        self.assertEqual(3, bound[TARGET_FIELD])
        self.assertEqual(multikicker_cast_context(paid), multikicker_cast_context(bound))
        with self.assertRaises(ValueError):
            multikicker_cast_context({**bound, "id": paid["id"][:-1] + "1"})

    def test_fixed_trigger_requires_the_original_printed_source_on_recheck(self):
        fixed = compile_fixed_mana_kicker(material_line="Kicker {G}", oracle_line="Kicker {G}", line_index=0)
        program = SimpleNamespace(
            oracle_id="printed", event="spell.cast", capability_dependencies=(SOURCE_KICKED_CAST_CAPABILITY,),
            effects=(), coverage=(),
            event_condition={"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "kicked", "op": "truthy", "value": True},
            ]},
        )
        context = dict(event="spell.cast", object_id="card7", logical_object_id="card7@2",
                       stack="S1", controller="B", kicked=True)

        def read(**changes):
            return recheck_source_kicked_cast(
                self.host, program, {**context, **changes}, source_object_id="card7", controller="B",
            )

        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=fixed):
            self.source.logical_object_id = "card7@3"
            self.assertTrue(source_event_intervening_recheck(
                self.host, program, context=context, source_object_id="card7", controller="B",
            ))
            self.assertFalse(read(kicked=False))
            with self.assertRaises(ValueError):
                read(controller="C")
            with self.assertRaises(ValueError):
                read(logical_object_id="other@2")
            with self.assertRaises(ValueError):
                read(source_logical_object_id="card7@3")
            with self.assertRaises(ValueError):
                read(**{PAIRED_KICKER_PAID_FIELD: self.pair.cast_cost_options()[0][PAIRED_KICKER_PAID_FIELD]})
            program.oracle_id = "granted"
            with self.assertRaises(ValueError):
                read()
            program.oracle_id = "printed"
        for other in (None, self.pair):
            with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=other):
                with self.assertRaises(ValueError):
                    read()

    def test_pair_cannot_be_downgraded_to_a_fixed_declaration_on_receipt_loss(self):
        from quorune.paired_kicker import paired_kicker_stack_context

        for spec in (self.pair, paired_kicker_spec("Kicker {G} and/or {U}")):
            option = spec.cast_cost_options()[1]
            missing = dict(option)
            del missing[PAIRED_KICKER_PAID_FIELD]
            for row in (missing, {**option, PAIRED_KICKER_PAID_FIELD: None}):
                with self.assertRaises(ValueError):
                    KickerAnnouncement.from_option(row)
                with self.assertRaises(ValueError):
                    paired_kicker_stack_context(row)
                with self.assertRaises(ValueError):
                    self.stack_context(row)
        self.assertEqual({}, self.source.annotations)

    def test_real_optional_expansion_pins_aggregate_across_proposal_roundtrip(self):
        from quorune.rules.action_proposals import CastCostOption
        from quorune.rules.casting.option_expansion import expand_optional_mana_costs

        def vector(requirements):
            return {**dict.fromkeys(self.repeated.requirements, 0), **requirements}

        self.host._mana_vector = vector
        fixed = compile_fixed_mana_kicker(material_line="Kicker {G}", oracle_line="Kicker {G}", line_index=0)
        normal = {"kind": "normal", "id": "normal", "requirements": vector({"GENERIC": 1})}
        schema = {"optional_costs": [fixed.cast_cost_option()], MULTIKICKER_FIELD: self.repeated.to_dict()}
        response = {MULTIKICKER_COUNT_FIELD: 2}
        quoted = expand_optional_mana_costs(self.host, self.source, [normal], schema, seat="B", response=response)
        self.assertEqual([2, 3], [row[ANNOUNCED_KICKER_COUNT] for row in quoted])
        self.assertEqual([3, 3], [row["requirements"]["GENERIC"] for row in quoted])
        self.assertEqual([0, 1], [row["requirements"]["G"] for row in quoted])
        self.assertEqual({MULTIKICKER_COUNT_FIELD: 2}, response)
        for option in quoted:
            snapshot = CastCostOption.from_dict(option)
            wire = json.loads(json.dumps(snapshot.to_dict()))
            restored = CastCostOption.from_dict(wire)
            self.assertEqual(snapshot.fingerprint, restored.fingerprint)
            self.assertIs(self.stack_context(restored.to_dict())["kicked"], True)
            wire[MULTIKICKER_FIELD]["count"] = 3
            with self.assertRaises(ValueError):
                KickerAnnouncement.from_option(wire)
            self.assertEqual(2, restored.to_dict()[MULTIKICKER_FIELD]["count"])
        self.assertNotIn(ANNOUNCED_KICKER_COUNT, normal)
        self.assertEqual({}, self.source.annotations)

    def test_missing_native_ordinal_support_cannot_fall_back_to_prices(self):
        import _quorune_rules_native as native

        legacy = native.paired_kicker_extra_costs
        old_spec = paired_kicker_spec("Kicker {G} and/or {U}")
        expected = old_spec.cast_cost_options()

        def old_extension(first, second):
            return legacy(first, second)

        with patch.object(native, "paired_kicker_extra_costs", old_extension):
            self.assertEqual(expected, old_spec.cast_cost_options())
            with self.assertRaisesRegex(ValueError, "updated native binding"):
                self.pair.cast_cost_options()
        raw = legacy(*self.pair.mana_vectors, ordinal_links=True)
        for broken in (raw[:2], raw[::-1], [raw[0], raw[0], raw[2]]):
            with patch.object(native, "paired_kicker_extra_costs", return_value=broken):
                with self.assertRaisesRegex(ValueError, "three independent choices"):
                    self.pair.cast_cost_options()

    def test_ordinal_condition_rejected_by_legacy_gate_even_with_complete_effect_dependencies(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        program = self.program(1)
        program.coverage = ("intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE)
        program.cost_schema = None
        program.handlers = ()
        program.trigger_limit = None
        original = program.event_condition
        with patch("quorune.rules.paired_kicker_triggers.paired_kicker_trigger_dependencies",
                   return_value=(CAPABILITY,)):
            program.event_condition = paired_kicker_trigger_condition("{G}")
            self.assertEqual((CAPABILITY,), paired_kicker_trigger_program_dependencies(program, None))
            program.event_condition = original
            with self.assertRaises(ValueError):
                paired_kicker_trigger_program_dependencies(program, None)
            program.capability_dependencies = ()
            program.event_condition = original["all"][-1]
            with self.assertRaises(ValueError):
                paired_kicker_trigger_program_dependencies(program, None)

    def test_offer_exposes_only_the_choices_without_internal_announcement_or_receipt(self):
        from quorune.rules.action_proposals import CastCostOption
        from quorune.rules.casting.proposal import _cast_offer_payload

        self.source.zone = "hand"
        raw = self.quote(list(self.pair.cast_cost_options()), 0)
        private = tuple(CastCostOption.from_dict(option) for option in raw)
        record = SimpleNamespace(name="Paired", mana_cost="{2}")
        with patch("quorune.rules.classic_flash.classic_flash_offer_fields", return_value={}):
            payload, retained = _cast_offer_payload(
                self.host, "B", self.source, record, None, private, None, None,
            )
        self.assertEqual(private, retained)
        self.assertEqual(3, len(payload["cost_options"]))
        for public, sealed in zip(payload["cost_options"], retained, strict=True):
            self.assertEqual(sealed.option_id, public["id"])
            self.assertEqual(sealed.to_dict()["requirements"], public["requirements"])
            for key in (ANNOUNCED_KICKER_COUNT, PAIRED_KICKER_PAID_FIELD, "kicker_fingerprint"):
                self.assertIn(key, sealed.to_dict())
                self.assertNotIn(key, public)
        self.assertNotIn(self.pair.fingerprint, json.dumps(payload))
        self.assertEqual({}, self.source.annotations)
