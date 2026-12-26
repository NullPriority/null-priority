"""Adversarial boundaries for the November 2026 keyword inventory."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.compiled_kicker import validate_kicker_commit
from quorune.kicked_target_model import bound_kicked_target_schema
from quorune.kicker import (
    FixedManaKickerSpec, KickerError, compile_fixed_mana_kicker, kicker_cost_handler_descriptor,
)
from quorune.morph import (
    MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION, MorphError,
    compile_fixed_mana_face_down_method, compile_fixed_mana_morph,
    face_down_characteristics, morph_face_down_annotation, validate_morph_face_down_state,
)
from quorune.multikicker_model import (
    FixedManaMultikickerSpec, MultikickerEntrySpec, MULTIKICKER_COUNT_FIELD, MULTIKICKER_FIELD,
)
from quorune.paired_kicker import (
    PAIRED_KICKER_PAID_FIELD, PairedKickerPaid, paired_kicker_spec, paired_kicker_stack_context,
)
from quorune.rules.casting.multikicker_costs import (
    expand_multikicker_costs, multikicker_cast_context, validate_multikicker_commit,
)
from quorune.rules.casting.option_expansion import expand_optional_mana_costs
from quorune.rules.paired_kicker_triggers import (
    paired_kicker_trigger_condition, recheck_source_paired_kicker,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.kicker import FixedManaKickerHandler
from quorune.util import mana_cost_to_vector
from engine_advance_support import reset_session_checkpoint_and_logs


def mana(text):
    return mana_cost_to_vector(text)[0]


def full_vector(vector):
    return {**mana("{0}"), **vector}


def kicker_card():
    return SimpleNamespace(
        object_id="spell", logical_object_id="spell@2", oracle_id="source", annotations={}, zone="hand",
    )


class KeywordPaymentBoundaryTests(unittest.TestCase):
    def test_pair_selection_is_bound_to_the_announced_option_at_commit(self):
        """CR 702.33b — One printed pair permits distinct single and double declarations."""
        spec = paired_kicker_spec("Kicker {1}{G} and/or {U}")
        self.assertIsNotNone(spec)
        host = SimpleNamespace(_mana_vector=full_vector)
        card = kicker_card()
        schema = {"optional_costs": spec.cast_cost_options()}
        expected = {
            1: ("{3}{G}", ("{1}{G}",)),
            2: ("{2}{U}", ("{U}",)),
            3: ("{3}{G}{U}", ("{1}{G}", "{U}")),
        }
        for explicit in (False, True):
            base = {"id": "other" if explicit else "normal", "requirements": mana("{2}")}
            if explicit:
                base["battlefield_alternative_cost"] = True
            before = deepcopy((base, schema))
            variants = expand_optional_mana_costs(host, card, [base], schema)
            self.assertEqual(variants[0], base)
            self.assertNotIn(PAIRED_KICKER_PAID_FIELD, variants[0])
            self.assertEqual(len(variants), 4)
            self.assertEqual(variants, expand_optional_mana_costs(host, card, [base], schema))
            self.assertEqual((base, schema), before)
            prefix = "other+" if explicit else ""
            by_id = {row["id"]: row for row in variants[1:]}
            with patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=spec):
                for mask, (cost, pieces) in expected.items():
                    row = by_id[f"{prefix}paired-kicker:{mask}"]
                    self.assertEqual(row["requirements"], mana(cost))
                    receipt = PairedKickerPaid.from_dict(row[PAIRED_KICKER_PAID_FIELD])
                    self.assertEqual(receipt.selected_prices, pieces)
                    committed = validate_kicker_commit(host, card, row)
                    self.assertEqual(committed.source.logical_object_id, "spell@2")
                    self.assertEqual(committed.ordinals, {1: (1,), 2: (2,), 3: (1, 2)}[mask])
                    self.assertEqual(paired_kicker_stack_context(row), {
                        PAIRED_KICKER_PAID_FIELD: receipt.to_dict(),
                    })
                    original = deepcopy(row)
                    for wrong in set(expected) - {mask}:
                        forged = {**row, PAIRED_KICKER_PAID_FIELD: {**receipt.to_dict(), "mask": wrong}}
                        with self.assertRaisesRegex(ValueError, "pieces"):
                            validate_kicker_commit(host, card, forged)
                    for invalid in (None, True, "normal", row["id"] + "+" + receipt.option_id):
                        with self.assertRaisesRegex(ValueError, "pieces"):
                            validate_kicker_commit(host, card, {**row, "id": invalid})
                    self.assertEqual(row, original)

    def test_price_trigger_requires_its_own_source_and_retained_paid_parts(self):
        """CR 702.33e — A different source or retained price cannot satisfy the trigger."""
        spec = paired_kicker_spec("Kicker {1}{G} and/or {U}")
        self.assertEqual(len(spec.cast_cost_options()), 3)
        source = SimpleNamespace(object_id="A:2", logical_object_id="A:2@4", oracle_id="source")
        host = SimpleNamespace(state=SimpleNamespace(cards={"A:2": source}))
        for option in spec.cast_cost_options():
            receipt = PairedKickerPaid.from_dict(option[PAIRED_KICKER_PAID_FIELD])
            event = {
                "event": "spell.cast", "object_id": "A:2", "logical_object_id": "A:2@3", "controller": "B", "stack": "spell:5",
                "paid_paired_kicker_prices": list(receipt.selected_prices), "kicked": True,
                **paired_kicker_stack_context(option),
            }
            for price in spec.prices:
                program = SimpleNamespace(oracle_id="source", event_condition=paired_kicker_trigger_condition(price))

                def applies(context):
                    with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec):
                        return recheck_source_paired_kicker(
                            host, program, context, controller="B", source_object_id="A:2",
                        )

                self.assertEqual(applies(event), price in receipt.selected_prices)
                with self.assertRaises(ValueError):
                    with patch.object(program, "event_condition", paired_kicker_trigger_condition("{R}")):
                        applies(event)
                # KickerSource.from_cast rejects a null receipt when v9/projections are present.
                with self.assertRaises(ValueError):
                    applies({**event, PAIRED_KICKER_PAID_FIELD: None})
                for mutation in (
                    {"object_id": "A:3"}, {"source_logical_object_id": "A:2@4"}, {"controller": "C"}, {"stack": ""},
                    {"paid_paired_kicker_prices": ["{R}"]}, {"kicked": False},
                ):
                    with self.assertRaises(ValueError):
                        applies({**event, **mutation})

    def test_single_kicker_cannot_absorb_a_sticker_or_other_printed_ability(self):
        """CR 702.33e, 702.33h — Sticker costs must stay outside the ordinary price path."""
        line = "Kicker {2}{G} (You may pay an additional {2}{G} as you cast this spell.)"
        spec = compile_fixed_mana_kicker(material_line="Kicker {2}{G}", oracle_line=line, line_index=2)
        descriptor = kicker_cost_handler_descriptor(spec)
        handler = FixedManaKickerHandler()
        self.assertEqual(handler.lower(descriptor, None), (spec,))
        self.assertEqual(spec.ability_id, "ab3")
        for material in ("Sticker kicker {2}{G}", "Multikicker {2}{G}", "Kicker {2}{G} and/or {U}"):
            self.assertIsNone(compile_fixed_mana_kicker(
                material_line=material, oracle_line=material, line_index=2,
            ))
        for mutation in (
            {"ability_id": "ab2"}, {"ability_id": 3}, {"line_index": 0}, {"oracle_line": "Kicker {G}"},
            {"oracle_line": "Sticker kicker {2}{G}"}, {"oracle_line": "Multikicker {2}{G}"},
            {"oracle_line": "Kicker {2}{G} and/or {U}"},
            {"cost_text": "{G}", "mana_cost": mana("{G}")},
        ):
            with self.subTest(mutation=mutation):
                payload = {**spec.to_dict(), **mutation}
                with self.assertRaises(KickerError):
                    FixedManaKickerSpec.from_dict(payload)
                with self.assertRaises(SemanticNodeError):
                    handler.lower({**descriptor, "kicker": payload}, None)
        self.assertEqual(descriptor, kicker_cost_handler_descriptor(spec))

    def test_partial_kicker_source_has_neither_quoted_choices_nor_a_committable_receipt(self):
        """CR 702.33b, 702.33e — Incomplete linked results prevent the cost from being offered."""
        from quorune.card_programs.admission import CARD_PROGRAM_ADMISSION_FIELD, CompleteCardProgramAdmission
        from quorune.compiled_kicker import compiled_kicker_spec, compiled_fixed_mana_kicker_spec
        from quorune.paired_kicker import paired_kicker_descriptor
        from quorune.rules.casting.costs import _with_kicker_cost

        spec = paired_kicker_spec("Kicker {R} and/or {1}{U}")
        record = SimpleNamespace(layout="normal", faces=(), keywords=("Kicker",), oracle_id="source")
        card = kicker_card()
        program = SimpleNamespace(handlers=(paired_kicker_descriptor(spec),), provenance={}, trusted=True)
        available = [program]

        def programs(oracle_id, *, active_zone, event):
            self.assertEqual((oracle_id, active_zone, event), ("source", "all", "cast.cost"))
            return tuple(available)

        host = SimpleNamespace(
            card_record=lambda current: record if current is card else None,
            semantics=SimpleNamespace(runtime_handler_programs_for_oracle=programs),
            semantic_program_is_current_trusted=lambda candidate: candidate.trusted,
        )
        schema = {"optional_costs": []}

        def quote():
            return _with_kicker_cost(host, card, schema, suppress_source_costs=False)

        exact = CompleteCardProgramAdmission("exact", 0).to_dict()
        program.provenance[CARD_PROGRAM_ADMISSION_FIELD] = exact
        quotes = quote()["optional_costs"]
        self.assertEqual(quotes, list(spec.cast_cost_options()))
        self.assertEqual(compiled_kicker_spec(host, card), spec)
        self.assertIsNone(compiled_fixed_mana_kicker_spec(host, card))
        paid = quotes[-1]
        validate_kicker_commit(host, card, paid)

        def assert_denied():
            before = deepcopy((schema, card.annotations, paid))
            self.assertEqual(quote(), schema)
            with self.assertRaisesRegex(ValueError, "contract changed"):
                validate_kicker_commit(host, card, paid)
            self.assertEqual((schema, card.annotations, paid), before)

        for certificate in (None, {**exact, "oracle_ir_status": "partial"},
                            {**exact, "material_residual_count": 1}, {**exact, "unexpected": True}):
            program.provenance[CARD_PROGRAM_ADMISSION_FIELD] = certificate
            assert_denied()
        program.provenance[CARD_PROGRAM_ADMISSION_FIELD] = exact
        program.trusted = False
        assert_denied()
        program.trusted = True
        available.append(program)
        assert_denied()
        available.pop()
        card.annotations["copy_overrides"] = {"name": "Different object"}
        assert_denied()
        card.annotations.clear()
        self.assertEqual(quote()["optional_costs"], quotes)
        self.assertEqual(_with_kicker_cost(host, card, schema, suppress_source_costs=True), schema)
        self.assertIsNone(_with_kicker_cost(host, card, {"optional_costs": [paid]}, suppress_source_costs=False))
        self.assertEqual(schema, {"optional_costs": []})

    def test_repeat_price_binds_count_and_instance_to_entry(self):
        """CR 702.33c, 702.33e — Repeated payments bind the count to the original instance."""
        spec = FixedManaMultikickerSpec("front:ab1", mana("{2}{U}"))
        entry = MultikickerEntrySpec(spec, "charge")
        base = [{"id": "normal", "requirements": mana("{1}{G}")}]
        schema = {MULTIKICKER_FIELD: spec.to_dict()}
        original = deepcopy((base, schema))

        def declarations(n):
            return expand_multikicker_costs(base, schema, response={MULTIKICKER_COUNT_FIELD: n})

        self.assertEqual(declarations(0), base)
        self.assertEqual(multikicker_cast_context(base[0]), {})
        self.assertEqual(entry.paid_count(None), 0)
        for n in (False, True, -1, 2.0, "2"):
            self.assertEqual(declarations(n), [])
        for n, cost in ((1, "{3}{U}{G}"), (3, "{7}{U}{U}{U}{G}")):
            paid, = declarations(n)
            self.assertEqual(paid["requirements"], mana(cost))
            fact = multikicker_cast_context(paid)[MULTIKICKER_FIELD]
            self.assertEqual(entry.paid_count(fact), n)
            with patch("quorune.rules.casting.multikicker_costs.compiled_multikicker_spec", return_value=spec):
                committed = validate_multikicker_commit(None, kicker_card(), paid)
                self.assertEqual(committed.repetitions, n)
                self.assertEqual(committed.source.logical_object_id, "spell@2")
                for altered in (
                    {**fact, "instance_id": "front:ab2"}, {**fact, "cost_fingerprint": "0" * 64},
                    {**fact, "count": True}, {**fact, "count": 0},
                ):
                    with self.assertRaises(ValueError):
                        entry.paid_count(altered)
                    with self.assertRaises(ValueError):
                        validate_multikicker_commit(None, kicker_card(), {**paid, MULTIKICKER_FIELD: altered})
            self.assertEqual((base, schema), original)

    def test_unpaid_omits_only_the_conditional_target(self):
        """CR 702.33g — Only the additional target depends on payment."""
        prefix = {"id": "target_0", "schema": {"count": 1, "zones": ["battlefield"]},
                  "different_from_groups": []}
        rider = {"id": "target_1", "schema": {"count": 1, "zones": ["graveyard"]},
                 "different_from_groups": []}
        for groups in ([rider], [prefix, rider]):
            binding = {"schema_version": 1, "conditional_group": "target_1", "groups": groups}
            original = deepcopy(binding)
            for kicked in (False, True):
                quoted = bound_kicked_target_schema(binding, kicked)["groups"]
                self.assertEqual([g["id"] for g in quoted], [g["id"] for g in groups])
                if len(groups) == 2:
                    self.assertEqual((quoted[0]["min"], quoted[0]["max"]), (1, 1))
                self.assertEqual((quoted[-1]["min"], quoted[-1]["max"]), (int(kicked), int(kicked)))
                quoted[-1]["zones"].clear()
                self.assertEqual(binding, original)
            with self.assertRaises(ValueError):
                bound_kicked_target_schema(binding, 1)
            with self.assertRaises(ValueError):
                bound_kicked_target_schema({**binding, "conditional_group": "target_0"}, True)


class FaceDownPaymentBoundaryTests(unittest.TestCase):
    def test_hidden_characteristics_do_not_authorize_a_different_turn_up_method(self):
        """CR 702.37b — Face-down characteristics conceal the underlying method identity."""
        morph = compile_fixed_mana_morph("Morph {1}{G}")
        mega = compile_fixed_mana_face_down_method("Megamorph {1}{G}")
        self.assertEqual(morph.requirements_dict, mega.requirements_dict)
        self.assertNotEqual(morph.fingerprint, mega.fingerprint)
        self.assertEqual(face_down_characteristics(mega.method), face_down_characteristics(morph.method))
        for spec, other in ((morph, mega), (mega, morph)):
            values = face_down_characteristics(spec.method)
            self.assertEqual((values["power"], values["toughness"]), (2, 2))
            self.assertEqual((values["name"], values["mana_cost"], values["text"]), ("", "", ""))
            self.assertEqual((values["subtypes"], values["abilities"]), ([], []))
            marker = morph_face_down_annotation(spec)
            card = SimpleNamespace(face_down=True, annotations={
                MORPH_METHOD_ANNOTATION: marker, MORPH_FACE_DOWN_ANNOTATION: values,
            })
            validate_morph_face_down_state(card, spec)
            with self.assertRaises(MorphError):
                validate_morph_face_down_state(card, other)
            for change in (
                {"schema_version": True}, {"schema_version": 1.0}, {"kind": other.method},
                {"spec_fingerprint": other.fingerprint}, {"x": 4},
            ):
                card.annotations[MORPH_METHOD_ANNOTATION] = {**marker, **change}
                before = deepcopy(card.annotations)
                with self.assertRaises(MorphError):
                    validate_morph_face_down_state(card, spec)
                self.assertEqual(card.annotations, before)
            card.annotations[MORPH_METHOD_ANNOTATION] = marker
            validate_morph_face_down_state(card, spec)

    def test_variable_morph_cannot_silently_bind_zero_or_a_cast_x(self):
        """CR 702.37f — Unsupported variable turn-up prices must remain closed."""
        self.assertIsNotNone(compile_fixed_mana_morph("Morph {0}"))
        for text in ("Morph {X}", "Morph {X}{U}", "Morph {X}{X}{G}"):
            self.assertIsNone(compile_fixed_mana_morph(text))
            self.assertIsNone(compile_fixed_mana_face_down_method(text))
        spec = compile_fixed_mana_morph("Morph {2}{G}")
        with self.assertRaises(MorphError):
            type(spec).from_dict({**spec.to_dict(), "announced_x": 2})


class KeywordInstanceBoundaryTests(unittest.TestCase):
    def test_provoke_repeat_retains_independent_target_and_optional_untap_contracts(self):
        """CR 702.39a, 702.39b — Each attacking instance selects the defender’s creature."""
        from quorune.compiler.ir_model import SourceSpan
        from quorune.compiler.keyword_event_effect_nodes import fixed_keyword_event_effect_node
        from quorune.rules.provoke_shapes import provoke_program_runtime_dependencies

        nodes = [
            fixed_keyword_event_effect_node(
                node_id=f"front:n{n}", line="Provoke", material_line="Provoke", mechanics=("provoke",),
                span=SourceSpan(start=offset, end=offset + 7, line=n),
                capability_registry=None, capability_profile="commander_review", residuals=[],
            )
            for n, offset in ((1, 0), (2, 8))
        ]
        self.assertEqual([n.node_id for n in nodes], ["front:n1", "front:n2"])
        self.assertEqual([n.span.start for n in nodes], [0, 8])
        for node in nodes:
            self.assertFalse(node.exact)
            self.assertTrue(node.residual_ids)
            self.assertEqual(set(node.capability_dependencies), {
                "trigger.keyword.provoke.fixed", "combat.block.requirement_this_combat",
                "effect.choice.optional_fixed", "permanent.untap.effect", "target.revalidate_resolution",
            })
        programs = [
            SimpleNamespace(
                coverage=node.mechanics, event=node.event, active_zone=node.active_zone,
                event_condition=node.event_condition, target_schema=node.target_schema,
                effects=list(node.effects),
            )
            for node in nodes
        ]
        for program in programs:
            self.assertEqual(program.event, "creature.attacks")
            self.assertEqual(program.active_zone, "battlefield")
            self.assertEqual(program.event_condition, {"field": "card", "op": "eq", "value": "$source.ref"})
            self.assertEqual(program.target_schema, {
                "zones": ["battlefield"], "types_any": ["creature"], "categories": ["permanent"],
                "count": 1, "controller_seat": "$context.defending_player",
            })
            self.assertEqual(program.effects, [{
                "op": "offer_optional_effect", "player": "$controller", "effects": [{
                    "op": "require_blocking_this_combat", "attacker": "$source.zone_object",
                    "blocker": "$target.0", "untap_blocker": True,
                }],
            }])
            self.assertEqual(provoke_program_runtime_dependencies(program), (
                "trigger.keyword.provoke.fixed", "combat.block.requirement_this_combat",
                "effect.choice.optional_fixed", "permanent.untap.effect", "target.revalidate_resolution",
            ))
        for mutation in (
            {"controller_seat": "$controller"}, {"types_any": ["artifact"]}, {"count": True},
        ):
            changed = deepcopy(programs[0])
            changed.target_schema.update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                provoke_program_runtime_dependencies(changed)
        for mutation in (
            {"untap_blocker": False}, {"untap_blocker": 1},
            {"attacker": "$event.permanent_object"}, {"blocker": "$target.1"},
        ):
            changed = deepcopy(programs[0])
            changed.effects[0]["effects"][0].update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                provoke_program_runtime_dependencies(changed)
        programs[0].effects[0]["effects"][0]["untap_blocker"] = False
        programs[0].target_schema["types_any"].clear()
        self.assertTrue(provoke_program_runtime_dependencies(programs[1]))
        programs[1].coverage = ()
        self.assertEqual(provoke_program_runtime_dependencies(programs[1]), ())

    def test_soulshift_instances_preserve_distinct_inclusive_spirit_limits(self):
        """CR 702.46a, 702.46b — Different Soulshift values on one source stay independent."""
        from quorune.compiler.ir_model import SourceSpan
        from quorune.compiler.repeated_keyword_event_nodes import repeated_numeric_keyword_nodes
        from quorune.rules.graveyard_card_targets import OwnGraveyardCardTargetSpec

        for first, second in ((1, 4), (4, 1), (4, 4)):
            text = f"Soulshift {first}, soulshift {second}"
            nodes = repeated_numeric_keyword_nodes(
                node_id="front:n1", line=text, material_line=text,
                span=SourceSpan(start=0, end=len(text), line=1), mechanics=("soulshift", "soulshift"),
                capability_registry=None, capability_profile="commander_review", residuals=[],
            )
            self.assertEqual(len({n.node_id for n in nodes}), 2)
            for node, limit in zip(nodes, (first, second), strict=True):
                self.assertEqual(node.event, "permanent.graveyard.self")
                self.assertEqual(node.target_schema, {
                    "count": 1, "zones": ["graveyard"], "categories": ["card"],
                    "owner_relation": "you", "subtypes_any": ["spirit"], "mana_value_max": limit,
                })
                self.assertEqual(node.effects[0]["op"], "offer_optional_effect")
                self.assertEqual(node.effects[0]["effects"], [
                    {"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"},
                ])
                own = OwnGraveyardCardTargetSpec.from_target_schema(node.target_schema)
                self.assertEqual(own.mana_value_max, limit)
                for altered in ({"owner_relation": "any"}, {"zones": ["battlefield"]}, {"count": 2}):
                    with self.assertRaises(ValueError):
                        OwnGraveyardCardTargetSpec.from_target_schema({**node.target_schema, **altered})

    def test_fading_uses_the_remaining_fade_count_not_total_counters_or_previous_control(self):
        """CR 702.32a — Upkeep removes one fade counter even if it is the last."""
        from quorune.object_query import ObjectQueryResult
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.context import SemanticChoiceContext
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.self_counter_keyword_actions import FixedSelfCounterKeywordActionHandler
        from quorune.semantic_runtime import RemoveCountersIntent, ZoneMoveIntent
        from quorune.zone_trigger_events import ZoneTransitionKind

        from quorune.compiler.fading_nodes import fading_upkeep_node
        from quorune.compiler.ir_model import SourceSpan
        from quorune.rules.capabilities import load_default_capability_registry

        def upkeep(registry):
            return fading_upkeep_node(
                node_id="front:n1", line="Fading 2", span=SourceSpan(start=0, end=8, line=1),
                capability_registry=registry, capability_profile="commander_review", residuals=[],
            )

        self.assertTrue(upkeep(None).residual_ids)
        node = upkeep(load_default_capability_registry())
        self.assertTrue(node.exact)
        self.assertEqual((node.active_zone, node.event), ("battlefield", "step.begin"))
        self.assertEqual(node.event_condition, {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "upkeep"},
        ]})
        instruction, = node.effects
        self.assertEqual(instruction, {
            "op": "fixed_self_counter_keyword_action", "action": "fading", "amount": 1, "source": "$source",
        })
        effect = {**instruction, "source": "P"}
        handler = FixedSelfCounterKeywordActionHandler()

        def prepare(count, controller="A", identity="entry-1"):
            source = ObjectQueryResult(
                object_id="permanent", ref="P", printed_name="Fading", owner="B", controller=controller,
                zone="battlefield", logical_object_id=identity, counters=FrozenMap({"fade": count, "time": 4}),
            )
            context = SemanticChoiceContext(
                actor="A", stack_ref="S", stack_controller="A", stack_label="Fading", source_ref="P",
                card_ref=None, semantic_program_id="upkeep", semantic_program_version=1,
                query=SimpleNamespace(object=lambda ref: source if ref == "P" else None),
                source_logical_object_id="entry-1",
            )
            return handler.prepare(effect, context).preparation_intents

        for count, controller in ((2, "A"), (1, "A"), (1, "C")):
            removal, = prepare(count, controller)
            self.assertIsInstance(removal, RemoveCountersIntent)
            self.assertEqual((removal.counter_name, removal.amount, removal.object_ref), ("fade", 1, "P"))
        sacrifice, = prepare(0)
        self.assertIsInstance(sacrifice, ZoneMoveIntent)
        self.assertEqual(sacrifice.transition_kind, ZoneTransitionKind.SACRIFICE)
        self.assertEqual(sacrifice.destination, "graveyard")
        self.assertTrue(sacrifice.controlled_only)
        self.assertFalse(prepare(0, "C"))
        self.assertFalse(prepare(0, identity="entry-2"))
        self.assertFalse(prepare(1, identity="entry-2"))
        with self.assertRaises(SemanticChoiceError):
            prepare(True)

    def test_amplify_can_decline_either_instance_without_revealing_the_other_candidates(self):
        """CR 702.38a, 702.38b — Every instance may independently choose no cards."""
        import test_amplify as amplify

        from dataclasses import replace
        from quorune.replacement.ordering import resolve_replacement_batch

        fixture = amplify.AmplifyReplacementTests()
        for accepted, declined, amount in (("amp-1", "amp-2", 1), ("amp-2", "amp-1", 2)):
            for decline_first in (False, True):
                batch, effects = fixture.fixture()
                actions = [
                    {"effect_id": accepted, "objects": ["bird-soldier-ref"]},
                    f"decline:{declined}",
                ]
                if decline_first:
                    actions.reverse()
                for action in actions:
                    pending = amplify.next_batch_replacement_choice(batch, effects)
                    self.assertIsNotNone(pending)
                    before = batch.to_dict()
                    if isinstance(action, str):
                        # Declining takes no object selection, even an empty one.
                        for refs in ([], ["bird-soldier-ref"]):
                            with self.assertRaises(amplify.ReplacementEffectError):
                                amplify.apply_batch_replacement(
                                    batch, effects, pending, {"effect_id": action, "objects": refs},
                                )
                    else:
                        for wrong in (["simultaneous-ref"], ["beast-ref"], ["bird-soldier-ref"] * 2):
                            with self.assertRaises(amplify.ReplacementEffectError):
                                amplify.apply_batch_replacement(batch, effects, pending, {**action, "objects": wrong})
                    self.assertEqual(before, batch.to_dict())
                    batch = amplify.apply_batch_replacement(batch, effects, pending, action)
                self.assertIsNone(amplify.next_batch_replacement_choice(batch, effects))
                self.assertEqual(
                    [action if isinstance(action, str) else action["effect_id"] for action in actions],
                    [entry.effect_id for entry in batch.journal],
                )
                for entry in batch.journal:
                    self.assertEqual(("bird-soldier-ref",) if entry.effect_id == accepted else None, entry.objects)
                event, = batch.events
                counter, = event.children
                self.assertEqual((counter.kind, counter.payload["amount"]), ("counter.place", amount))
                reveals = amplify.amplify_hand_reveals(event.payload)
                self.assertEqual([card["ref"] for card in reveals], ["bird-soldier-ref"])
                initial, replay_effects = fixture.fixture()
                replayed = resolve_replacement_batch(initial, replay_effects, selections=batch.journal)
                self.assertEqual(batch.to_dict(), replayed.to_dict())
                altered = tuple(
                    replace(entry, chooser="B") if entry.effect_id == accepted else entry
                    for entry in batch.journal
                )
                with self.assertRaises(amplify.ReplacementEffectError):
                    resolve_replacement_batch(initial, replay_effects, selections=altered)

    def test_typecycling_shares_hand_discard_and_mana_but_keeps_its_search(self):
        """CR 702.29e, 702.29f — Typecycling shares cycling activation costs and changes the result."""
        from quorune.cycling_abilities import (
            compile_ordinary_cycling_ability, compile_typecycling_ability,
            ordinary_cycling_handler_descriptor, typecycling_handler_descriptor,
        )
        from quorune.semantic_runtime.cycling_abilities import (
            cycling_specs_from_descriptors, ordinary_cycling_specs_from_descriptors, TypecyclingAbilityHandler,
        )

        self.assertTrue({"702.29e", "702.29f"}.issubset(TypecyclingAbilityHandler().rule_references))

        ordinary = compile_ordinary_cycling_ability(
            material_line="Cycling {2}", oracle_line="Cycling {2}", line_index=0,
        )
        for label, selector in (
            ("Island", {"types": ["land"], "subtypes_any": ["island"]}),
            ("Basic land", {"types": ["land"], "supertypes": ["basic"]}),
            ("Wizard", {"subtypes_any": ["wizard"]}),
        ):
            text = f"{label}cycling {{2}}"
            typed = compile_typecycling_ability(material_line=text, oracle_line=text, line_index=1)
            descriptors = [ordinary_cycling_handler_descriptor(ordinary), typecycling_handler_descriptor(typed)]
            self.assertEqual(cycling_specs_from_descriptors(descriptors), (ordinary, typed))
            self.assertEqual(ordinary_cycling_specs_from_descriptors(descriptors), (ordinary,))
            for spec in (typed, ordinary):
                ability = spec.to_activated_ability()
                self.assertEqual(ability.zones, ("hand",))
                self.assertIs(ability.discard_source, True)
                self.assertEqual(ability.mana, mana("{2}"))
            self.assertEqual(typed.search_effect(), {
                "op": "search", "zone": "library", "selector": selector, "count": {"minimum": 1, "maximum": 1},
                "destination": "hand", "reveal": True, "shuffle_after": True,
            })
            self.assertIsNone(compile_ordinary_cycling_ability(material_line=text, oracle_line=text, line_index=1))
            self.assertIsNone(compile_typecycling_ability(
                material_line="Cycling {2}", oracle_line="Cycling {2}", line_index=1,
            ))


class AdditionalCostBoundaryTests(unittest.TestCase):
    def test_buyback_quotes_only_optional_price_and_changes_only_the_resolution_destination(self):
        """CR 702.27a — An unpaid second cast cannot inherit the first buyback choice."""
        from quorune.cast_lifecycles import (
            compile_fixed_cast_lifecycle, fixed_cast_lifecycle_resolution_destination,
            fixed_cast_lifecycle_stack_fields,
        )
        from quorune.model import StackItem

        spec = compile_fixed_cast_lifecycle(material_line="Buyback {2}", oracle_line="Buyback {2}", line_index=0)
        base = {"id": "normal", "requirements": mana("{U}")}
        normal, paid = expand_optional_mana_costs(
            SimpleNamespace(_mana_vector=full_vector), SimpleNamespace(zone="hand"), [base],
            {"optional_costs": [spec.fixed_cost_option()]},
        )
        self.assertEqual(normal["requirements"], mana("{U}"))
        self.assertEqual(paid["requirements"], mana("{2}{U}"))
        for option, expected in ((normal, "graveyard"), (paid, "hand"), (normal, "graveyard")):
            for original in ("graveyard", "exile", "library"):
                destination, context = fixed_cast_lifecycle_stack_fields(option, original)
                item = StackItem("s1", "spell", "spell", "B", "Buyback", context=context)
                result = expected if original == "graveyard" else original
                self.assertEqual(destination, result)
                self.assertEqual(fixed_cast_lifecycle_resolution_destination(item, original), result)
                self.assertEqual(fixed_cast_lifecycle_resolution_destination(item, destination), result)
        self.assertEqual(base, {"id": "normal", "requirements": mana("{U}")})

    def test_flashback_price_and_mandatory_exile_are_scoped_to_the_paid_stack_object(self):
        """CR 702.34a — Only the paid stack incarnation replaces every nonexile departure."""
        from quorune.flashback import (
            FLASHBACK_CAST_ANNOTATION, compile_fixed_mana_flashback, flashed_back_leave_replacement,
            flashed_back_subject_replacements,
        )
        from quorune.model import CardInstance
        from quorune.replacement.immutable import thaw_value

        spec = compile_fixed_mana_flashback(
            material_line="Flashback {1}{B}", oracle_line="Flashback {1}{B}", line_index=1,
        )
        option = spec.cast_cost_option()
        self.assertEqual((option["kind"], option["source_zone"]), ("alternate", "graveyard"))
        self.assertEqual(option["requirements"], mana("{1}{B}"))
        card = CardInstance("physical", "S1", "original", "First", "A", "B", "stack")
        sibling = CardInstance("twin", "S2", "original", "First", "A", "B", "stack")
        for marker in (None, False, 1, "true"):
            card.annotations[FLASHBACK_CAST_ANNOTATION] = marker
            self.assertIsNone(flashed_back_leave_replacement(card))
        card.annotations[FLASHBACK_CAST_ANNOTATION] = True
        cards = {item.object_id: item for item in (card, sibling)}
        replacement, = flashed_back_subject_replacements(cards, tuple(cards))
        self.assertEqual(thaw_value(replacement.conditions), {
            "origin": {"eq": "stack"}, "destination": {"not_in": ["exile"]},
            "object_ref": {"eq": card.ref}, "logical_object_id": {"eq": card.logical_object_id},
        })
        operation, = replacement.operations
        self.assertEqual((operation.field, operation.value), ("destination", "exile"))
        original = card.logical_object_id
        card.zone_change_counter += 1
        card.zone = "graveyard"
        self.assertIsNone(flashed_back_leave_replacement(card))
        self.assertNotEqual(card.logical_object_id, original)
        self.assertEqual(replacement.conditions["logical_object_id"]["eq"], original)
        self.assertEqual(flashed_back_subject_replacements(cards, tuple(cards)), ())

    def test_affinity_fast_path_matches_effective_queries_and_never_reduces_colored_mana(self):
        """CR 702.41a — Count controlled matching permanents once, excluding phased-out objects."""
        from quorune.casting_payment_keywords import compile_affinity
        from quorune.characteristic_evaluation import type_parts
        from quorune.model import CardInstance
        from quorune.rules.casting import costs

        cards = {
            ref: CardInstance(ref, ref, ref, ref, owner, controller, "battlefield", is_token=token, phased_out=out)
            for ref, owner, controller, token, out in (
                ("own", "A", "A", True, False), ("borrowed", "B", "A", True, False),
                ("donated", "A", "B", True, False), ("gone", "A", "A", True, True),
                ("ordinary", "A", "A", False, False),
            )
        }
        player = SimpleNamespace(zones={"battlefield": list(cards)})
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": player}),
            _effective_card_data=lambda card: {"type_line": "Artifact Creature"},
            _type_parts=type_parts,
        )
        spec = compile_affinity("Affinity for tokens")
        self.assertIsNotNone(spec)
        mechanic = spec.to_payment_mechanic()
        for generic, remaining in ((0, 0), (1, 0), (2, 0), (5, 3)):
            observed = []
            for fast in (False, True):
                option = {"requirements": mana(f"{{{generic}}}{{W}}{{C}}")}
                with patch.object(costs, "standard_object_matchers_active", return_value=fast):
                    costs._apply_affinity(host, "A", option, mechanic)
                self.assertEqual(option["requirements"], mana(f"{{{remaining}}}{{W}}{{C}}"))
                self.assertEqual(option["cost_reductions"], [{"kind": "affinity", "count": 2, "quality": "tokens"}])
                observed.append(option)
            self.assertEqual(observed[0], observed[1])
        damaged = {**mechanic, "quality": "artifacts"}
        base = {"requirements": mana("{2}{W}")}
        with self.assertRaises(ValueError):
            costs._apply_affinity(host, "A", base, damaged)
        self.assertEqual(base, {"requirements": mana("{2}{W}")})

    def test_entwine_all_modes_cost_once_and_remain_in_printed_order_for_every_permutation(self):
        """CR 702.42a, 702.42b — Permute the client selection while keeping printed order."""
        from itertools import permutations
        from quorune.entwine_model import EntwineModeCost, ENTWINE_FIXED_MECHANIC
        from quorune.rules.casting.entwine_costs import with_entwine_mode_cost_options

        ids = ("mode_1", "mode_2", "mode_3")
        cost = EntwineModeCost(ids, mana("{1}{R}"))
        schema = {"entwine": cost.to_dict()}
        modes = {
            key: {"effects": [{"op": op}]}
            for key, op in zip(ids, ("draw", "discard", "gain_life"), strict=True)
        }
        program = SimpleNamespace(
            target_schema={"mode_count": 1, "min_modes": 1, "max_modes": 3, "modes": modes},
            cost_schema=schema, coverage=(ENTWINE_FIXED_MECHANIC,),
        )
        base = {"id": "base", "requirements": mana("{U}")}

        def options(selection):
            return with_entwine_mode_cost_options(program, schema, [base], {"modes": list(selection)}, hint=False)

        for selected in permutations(ids):
            all_modes, = options(selected)
            self.assertEqual(all_modes["requirements"], mana("{1}{U}{R}"))
            self.assertEqual(all_modes["entwine_modes"], list(ids))
            bodies = list(all_modes["target_schema"]["modes"].values())
            self.assertEqual([body["effects"][0]["op"] for body in bodies], ["draw", "discard", "gain_life"])
            self.assertEqual(options(selected[:2]), [])
            self.assertEqual(options([selected[0]] * 3), [])
            single, = options(selected[:1])
            self.assertEqual(single["requirements"], mana("{U}"))
            self.assertEqual(single["entwine_modes"], [selected[0]])
        program.coverage = ()
        self.assertEqual(options(ids), [])
        self.assertEqual(base, {"id": "base", "requirements": mana("{U}")})


class SpliceCompositionBoundaryTests(unittest.TestCase):
    def test_quote_and_commit_bind_the_same_ordered_hand_incarnations(self):
        """CR 702.47a, 702.47b — A pinned hand declaration binds quality, order and price."""
        from quorune.characteristic_evaluation import type_parts
        from quorune.model import CardInstance
        from quorune.rules.casting import splice_costs as splice
        from quorune.rules.casting.spell_text import SpellTextBody
        from quorune.rules.splice import SpliceSpec, SPLICE_INTERNAL_SELECTION, SPLICE_SELECTION

        source, red, blue, foreign, absent = [
            CardInstance(ref, ref, "oracle-" + ref, ref.title(), owner, owner, zone)
            for ref, owner, zone in (
                ("host", "A", "hand"), ("ray", "A", "hand"), ("dream", "A", "hand"),
                ("foreign", "C", "hand"), ("absent", "A", "exile"),
            )
        ]
        cards = {card.object_id: card for card in (source, red, blue, foreign, absent)}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones={"hand": list(cards)})}),
            _mana_vector=full_vector, _type_parts=type_parts, semantic_program_is_current_trusted=lambda program: True,
        )
        body = SimpleNamespace(
            requires_arbiter=False, cost_schema=None, effects=({"op": "draw", "amount": 1},),
            target_schema=None,
        )
        sources = {
            red.ref: splice.SpliceSource(
                red, SpliceSpec("arcane", mana("{1}{R}")),
                SpellTextBody(({"op": "damage", "target": "$target.0"},), {"count": 1, "categories": ["player"]}),
            ),
            blue.ref: splice.SpliceSource(
                blue, SpliceSpec("instant_or_sorcery", mana("{2}{U}")), SpellTextBody(({"op": "draw", "amount": 2},)),
            ),
        }
        base = {"id": "normal", "kind": "normal", "requirements": mana("{U}")}
        original = deepcopy((base, body))

        def quote(selection, *, commit=False, quality="Instant — Arcane"):
            return splice.apply_splice_declaration(
                host, "A", source, body, base, (), {
                    SPLICE_INTERNAL_SELECTION if commit else SPLICE_SELECTION: selection,
                }, type_line=quality, hint=not commit,
            )

        def printed(_, card):
            # A non-owned or absent card must be filtered before inspecting its private program.
            return sources[card.ref]

        with patch.object(splice, "_printed_splice_source", side_effect=printed):
            for bad in ([], ["ray", "ray"], ["foreign"], ["absent"], ["host"], [None], ["ray", "missing"]):
                self.assertIsNone(quote(bad))
            self.assertIsNone(quote(["ray"], quality="Instant"))
            self.assertIsNone(quote(["dream"], quality="Creature"))
            self.assertEqual(quote(["dream"], quality="Sorcery")["requirements"], mana("{2}{U}{U}"))
            for order in (["ray", "dream"], ["dream", "ray"]):
                preview = quote(order)
                self.assertEqual(preview["requirements"], mana("{3}{U}{U}{R}"))
                self.assertEqual([item["ref"] for item in preview[SPLICE_SELECTION]], order)
                self.assertEqual([effect["op"] for effect in preview["effects"]],
                                 ["draw", *("damage" if ref == "ray" else "draw" for ref in order)])
                self.assertEqual(len(preview["target_schema"]["groups"]), 1)
                self.assertEqual(quote(preview[SPLICE_SELECTION], commit=True), preview)
                self.assertIsNone(quote(order, commit=True))
                for key, altered in (("player", "C"), ("oracle_id", "unrelated"), ("logical_object_id", "old")):
                    stale = deepcopy(preview[SPLICE_SELECTION])
                    stale[0][key] = altered
                    self.assertIsNone(quote(stale, commit=True))
                self.assertEqual((base, body), original)
            red.zone_change_counter += 1
            self.assertIsNone(quote(preview[SPLICE_SELECTION], commit=True))
            self.assertIsNotNone(quote(["ray"]))

    def test_spliced_instructions_keep_host_identity_and_revalidate_only_their_own_roles(self):
        """CR 702.47c, 702.47d — Added text shares the host and retains independent target roles."""
        from quorune.model import StackItem
        from quorune.rules.casting.spell_text import (
            CAST_TEXT_FRAMES, SpellTextBody, compose_cast_text, scoped_cast_text_instruction,
        )

        def part(op):
            return SpellTextBody(
                ({"op": op, "target": "$target.0", "source": "$source"},),
                {"count": 1, "categories": ["player"]},
            )

        composition = compose_cast_text([part("draw"), part("damage"), part("discard")])
        groups = {"target_0": ["B"], "target_1": ["C"], "target_2": ["D"]}
        for invalid in ({}, {"target_0": ["B"]}, {**groups, "target_3": ["A"]}):
            with self.assertRaises(ValueError):
                composition.bind(invalid)
        sealed = composition.bind(groups)
        self.assertEqual([effect["op"] for effect in sealed["effects"]], ["draw", "damage", "discard"])
        item = StackItem(
            "main", "spell", "spell", "A", "Host name", card_object_id="host-id",
            targets=["B", "C", "D"], context={
                CAST_TEXT_FRAMES: sealed[CAST_TEXT_FRAMES],
                "target_groups": groups, "target_groups_current": {**groups, "target_1": [None]},
            },
        )
        before = deepcopy(item)
        for instruction, expected in zip(sealed["effects"], ("B", None, "D"), strict=True):
            scoped, effect = scoped_cast_text_instruction(item, instruction)
            self.assertEqual((scoped.card_object_id, scoped.controller, scoped.label), ("host-id", "A", "Host name"))
            self.assertEqual(scoped.targets, [expected])
            self.assertEqual(effect["source"], "$source")
            self.assertNotIn("_cast_text_frame", effect)
        self.assertEqual(item, before)
        item.context["target_groups_current"]["target_1"] = ["D"]
        with self.assertRaises(ValueError):
            scoped_cast_text_instruction(item, sealed["effects"][1])

class OfferingBoundaryTests(unittest.TestCase):
    def test_offering_distinguishes_matching_colorless_from_generic_credit_at_every_limit(self):
        """CR 702.48c — A sacrificed symbol reduces its own type before spilling into generic."""
        from quorune.offering_model import offering_reduction_vectors, reduce_offering_total

        # A matching symbol is always spent before overflow can pay generic.
        for printed, reduced in (
            ("{1}", "{2}{W}{U}{C}"),
            ("{C}", "{3}{W}{U}"),
            ("{C}{C}", "{2}{W}{U}"),
            ("{W}{W}{U}", "{2}{C}"),
            ("{R}{G}", "{1}{W}{U}{C}"),
            ("{9}", "{W}{U}{C}"),
            ("{3}{B}{B}{U}{C}", "{W}"),
            ("{5}{W}{W}{C}{U}", "{0}"),
        ):
            total = mana("{3}{W}{U}{C}")
            with self.subTest(printed=printed):
                credit, = offering_reduction_vectors(printed)
                self.assertEqual(reduce_offering_total(total, credit), mana(reduced))
                self.assertEqual(total, mana("{3}{W}{U}{C}"))
                self.assertEqual(dict(credit), mana(printed))
        # Different choices for the same hybrid must not depend on symbol order.
        first = offering_reduction_vectors("{W/U}{2/R}{C}")
        second = offering_reduction_vectors("{C}{2/R}{W/U}")
        self.assertEqual(first, second)
        self.assertCountEqual([dict(row) for row in first], [
            mana("{W}{R}{C}"), mana("{U}{R}{C}"), mana("{2}{W}{C}"), mana("{2}{U}{C}"),
        ])
        for changed in ({"W": False}, {"C": -1}, {"GENERIC": 1.0}, {"other": 0}):
            with self.assertRaises(ValueError):
                reduce_offering_total(mana("{1}"), {**mana("{0}"), **changed})

    def test_offering_seals_the_selected_permanent_before_payment_and_rechecks_incarnation(self):
        """CR 702.48a, 702.48b — Timing requires an eligible sacrifice and payment needs the same object."""
        from quorune.model import CardInstance
        from quorune.offering_model import OFFERING_FIELD, OfferingSpec
        from quorune.rules.casting import offering_costs as offering

        source = CardInstance("host", "H", "p", "Patron", "A", "A", "hand")
        fox = CardInstance("fox", "F", "fox-card", "Fox", "B", "A", "battlefield")
        twin = CardInstance("twin", "T", "fox-card", "Fox", "A", "A", "battlefield")
        cards = {item.object_id: item for item in (fox, twin, source)}
        printed = {fox.ref: "{W}{W}", twin.ref: "{2}{W}"}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards),
            card_record=lambda card: SimpleNamespace(type_line="Legendary Creature — Spirit"),
            _select_cast_face=lambda record, face: None,
            _resolve_object=lambda seat, ref, **kwargs: next(item for item in cards.values() if item.ref == ref),
            _effective_card_data=lambda card: {"mana_cost": printed[card.ref]},
        )
        base = {"id": "normal", "requirements": mana("{4}{W}{W}")}
        spec = OfferingSpec("fox")

        def variants():
            return offering.offering_cost_variants(
                host, "A", source, [base], suppress_source_costs=False, ignore_timing=False,
            )

        with (
            patch.object(offering, "compiled_offering_spec", return_value=spec) as declaration,
            patch.object(offering, "_sacrifice_candidates", return_value=()) as candidates,
            patch("quorune.rules.casting.proposal._combined_cast_timing_permissions", return_value=()),
            patch.object(offering, "cast_timing_is_legal", return_value=False),
        ):
            self.assertEqual(offering.offering_timing_permissions(host, "A", source), ())
            self.assertEqual(variants(), [])
            candidates.return_value = ("F", "T")
            self.assertEqual(len(offering.offering_timing_permissions(host, "A", source)), 1)
            first, second = variants()
            self.assertEqual(first[OFFERING_FIELD]["ref"], "F")
            self.assertEqual(second[OFFERING_FIELD]["ref"], "T")
            self.assertEqual(first[OFFERING_FIELD]["object_id"], fox.object_id)
            self.assertEqual(first[OFFERING_FIELD]["zone_change_counter"], fox.zone_change_counter)
            self.assertEqual(fox.zone, "battlefield")
            for option, expected in ((first, "{4}"), (second, "{2}{W}")):
                offering.reduce_offering_cast_total(host, "A", source, option)
                self.assertEqual(option["requirements"], mana(expected))
            self.assertEqual(base, {"id": "normal", "requirements": mana("{4}{W}{W}")})
            for selected in ([], ["T"], ["F", "T"], ["F", "F"]):
                choices = {"sacrifice_cards": {"legal_refs": ["F", "T"]}}
                before = deepcopy(choices)
                self.assertFalse(offering.finalize_offering_selection(
                    host, "A", source, first, {"sacrifice_cards": selected}, choices, hint=False,
                ))
                self.assertEqual(before, choices)
            self.assertTrue(offering.finalize_offering_selection(
                host, "A", source, first, {"sacrifice_cards": ["F"]}, choices, hint=False,
            ))
            self.assertEqual(choices["sacrifice_cards"]["legal_refs"], ["F"])
            self.assertEqual(fox.zone, "battlefield")
            locked = deepcopy(first)
            printed[fox.ref] = "{1}"
            with self.assertRaisesRegex(ValueError, "reduction changed"):
                offering.reduce_offering_cast_total(host, "A", source, first)
            self.assertEqual(first, locked)
            # Total locked at 601.2f, an intervening mana action cannot reprice it.
            offering.validate_offering_after_mana_payment(host, "A", source, first)
            candidates.return_value = ("T",)
            with self.assertRaisesRegex(ValueError, "no longer available"):
                offering.validate_offering_after_mana_payment(host, "A", source, first)
            candidates.return_value = ("F", "T")
            fox.zone_change_counter += 2
            with self.assertRaisesRegex(ValueError, "no longer available"):
                offering.validate_offering_after_mana_payment(host, "A", source, first)
            declaration.return_value = None
            self.assertEqual(offering.offering_timing_permissions(host, "A", source), ())
            with self.assertRaisesRegex(ValueError, "declaration is unavailable"):
                offering.validate_offering_after_mana_payment(host, "A", source, second)
            self.assertEqual(first, locked)
            self.assertEqual((source.zone, fox.zone, twin.zone), ("hand", "battlefield", "battlefield"))

    def test_patron_chooses_a_distinct_discount_before_any_sacrifice_and_replays_the_paid_cost(self):
        """CR 702.48a through 702.48c — Two same-price choices must stay distinct through actual payment."""
        import test_fixed_emerge as fixture
        from quorune.record import authoritative_state_hash

        class Witness(fixture.OfferingNativeTests):
            pass

        witness = Witness()
        self.addCleanup(Witness.doClassCleanups)
        Witness.setUpClass()
        self.addCleanup(Witness.tearDownClass)
        game = witness.session(70248081)
        source = witness.add(game.engine, fixture.PATRON, zone="hand")
        first = witness.add(game.engine, "Golden-Tail Disciple", ref="first-fox")
        second = witness.add(game.engine, "Golden-Tail Disciple", ref="second-fox")
        foreign = witness.add(game.engine, "Golden-Tail Disciple", ref="third-fox", seat="B")
        witness.prepare(game, mana={"W": 2, "C": 4})
        witness.checkpoint(game)
        options = witness.cast_options(game, "A", source)
        self.assertTrue(any(row["id"] == "normal" for row in options))
        prices = [row for row in options if "+offering:" in row["id"]]
        self.assertEqual(len(prices), 2)
        for row in prices:
            self.assertEqual(row["requirements"], mana("{2}{W}"))
            self.assertNotIn(foreign.ref, row["id"])
        choice, = [row for row in prices if f":{second.ref}:" in row["id"]]
        command = {"action_id": f"cast:{source.ref}", "cost_option": choice["id"],
                   "sacrifice_cards": [second.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for wrong in (first.ref, foreign.ref):
            witness.reject_offer(game, "A", {**command, "sacrifice_cards": [wrong]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([game.state.cards[c.object_id].zone for c in (first, second, foreign)], ["battlefield"] * 3)
        game = witness.replay(game, load=True)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(game.state.cards[source.object_id].zone, "stack")
        self.assertEqual(game.state.cards[second.object_id].zone, "graveyard")
        self.assertEqual(sum(game.state.players["A"].mana_pool.values()), 3)
        for card in (first, foreign):
            self.assertEqual(game.state.cards[card.object_id].zone, "battlefield")
        self.assertIsNone(witness.resolve(game))
        self.assertEqual(game.state.cards[source.object_id].zone, "battlefield")
        witness.replay(game, load=True)


class KeywordTransactionBoundaryTests(unittest.TestCase):
    def test_changed_pair_receipt_rolls_back_before_any_payment_or_target_publication(self):
        """CR 702.33b, 702.33e — Even coordinated changes to the inner option and mask must fail."""
        from dataclasses import replace
        import test_discarding_player_experience as fixture
        from quorune.record import authoritative_state_hash
        from quorune.rules.action_proposals import thaw_json
        from quorune.rules.casting.commit import commit_cast
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import build_cast_proposal

        class Witness(fixture.PairedKickerSourceCastNativeTests):
            pass

        witness = Witness()
        self.addCleanup(Witness.doClassCleanups)
        Witness.setUpClass()
        self.addCleanup(Witness.tearDownClass)
        game = witness.session(70233081)
        source = witness.add(game.engine, "Harbor Crosswind", zone="hand", ref="paired-cast")
        victim = witness.add(game.engine, "Brass Receipt", seat="B", ref="receipt")
        other = witness.add(game.engine, "Canal Otter", seat="C", ref="otter")
        witness.prepare(game, mana={"C": 3, "R": 1, "U": 1})
        witness.checkpoint(game)
        response = {"card": source.ref, "cost_option": "paired-kicker:1", "pay": "auto"}
        proposal = build_cast_proposal(game.engine, CastProposalRequest.from_submission("A", response))
        self.assertEqual(proposal.cost_option_id, "paired-kicker:1")
        initial = authoritative_state_hash(game.state)
        # The second single price preserves the total kicker count.
        for mask, change_option in ((3, False), (3, True), (2, True)):
            details = thaw_json(proposal.details)
            selected = details["selected_cost_option"]
            selected[PAIRED_KICKER_PAID_FIELD]["mask"] = mask
            if change_option:
                selected["id"] = f"paired-kicker:{mask}"
            altered = replace(proposal, details=details)
            with self.assertRaises(CastProposalError) as failure:
                commit_cast(game.engine, altered, response)
            expected_reason = "stale_cast_declaration" if change_option else "stale_kicker_contract"
            self.assertEqual(failure.exception.reason, expected_reason)
            self.assertEqual(initial, authoritative_state_hash(game.state))
            self.assertEqual(game.state.cards[source.object_id].zone, "hand")
            self.assertFalse(game.state.stack)
        action = witness.action(game, "A", game.state.cards[source.object_id])
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": "paired-kicker:1", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(witness.resolve(game).kind, "semantic.target")
        choice, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"] if row["id"] == "choose"]
        self.assertIn(victim.ref, choice["target_schema"]["legal_refs"])
        self.assertNotIn(other.ref, choice["target_schema"]["legal_refs"])
        witness.target(game, "A", [victim.ref])
        self.assertIsNone(witness.resolve(game))
        self.assertEqual(game.state.cards[victim.object_id].zone, "exile")
        self.assertEqual(game.state.cards[other.object_id].zone, "battlefield")
        witness.replay(game, load=True)

    def test_megamorph_denies_malformed_turn_up_without_spending_or_disclosing_the_card(self):
        """CR 702.37b — Malformed marker denial precedes payment, then the valid retry places one counter."""
        import json
        import tempfile
        from pathlib import Path
        import test_morph_rules as fixture
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
        from quorune.rules.morph_actions import commit_turn_face_up

        class Witness(fixture.FixedManaMorphRuntimeTests):
            pass

        witness = Witness()
        self.addCleanup(Witness.doClassCleanups)
        Witness.setUpClass()
        self.addCleanup(Witness.tearDownClass)
        session = witness.session(70237081, players=4)
        card = witness.add_card(session, name="Shieldhide Dragon", ref="hidden-dragon")
        engine = session.engine
        engine.state.players["B"].mana_pool.update({"W": 2, "C": 8})
        witness.prepare_priority(session)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        witness.cast_face_down(session, card, method="megamorph")
        self.assertEqual(sum(engine.state.players["B"].mana_pool.values()), 7)
        self.assertEqual(card.counters.get("+1/+1", 0), 0)
        offer = next(row for row in engine._priority_action_hints("B")["actions"]
                     if row["id"] == f"turn-face-up:{card.ref}")
        marker = card.annotations[MORPH_METHOD_ANNOTATION]
        for actor in "ACD":
            self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:" + actor, full=True)))
        for invalid in (True, 1.0):
            card.annotations[MORPH_METHOD_ANNOTATION] = {**marker, "schema_version": invalid}
            before = authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(GameRuleError, "cannot currently"):
                commit_turn_face_up(engine, seat="B", response=offer)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertTrue(card.face_down)
            self.assertFalse(card.counters.get("+1/+1", 0))
        card.annotations[MORPH_METHOD_ANNOTATION] = marker
        accepted = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": offer["id"]})
        self.assertFalse(card.face_down)
        self.assertEqual(card.counters.get("+1/+1"), 1)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "megamorph-retry"
            session.save(path)
            replay = replay_record(path, witness.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(replay["final_state_hash"], authoritative_state_hash(engine.state))

    def test_typecycling_and_cycling_share_one_discard_event_including_pre_discard_facts(self):
        """CR 702.29f — Both activation kinds dispatch from the source snapshot despite a replaced discard."""
        from dataclasses import replace
        from unittest.mock import Mock
        from quorune.errors import GameRuleError
        from quorune.cycling_abilities import (
            compile_ordinary_cycling_ability, compile_typecycling_ability,
            ordinary_cycling_handler_descriptor, typecycling_handler_descriptor,
        )
        from quorune.model import CardInstance, StackItem
        from quorune.rules.activation.commit import _cycling_event_snapshot, _dispatch_cycling_event

        for line, compiler, descriptor, kind in (
            ("Cycling {2}", compile_ordinary_cycling_ability, ordinary_cycling_handler_descriptor, "cycling"),
            ("Islandcycling {2}", compile_typecycling_ability, typecycling_handler_descriptor, "typecycling"),
        ):
            spec = compiler(material_line=line, oracle_line=line, line_index=0)
            source = CardInstance("physical", "card", "oracle", "Hand card", "A", "A", "hand")
            listener = CardInstance("other", "listener", "another", "Listener", "B", "B", "battlefield")
            characteristics = {"type_line": "Creature — Wizard", "colors": ["U"]}
            host = SimpleNamespace(
                _effective_card_data=lambda value: characteristics,
                _semantic_event_sources=lambda **kwargs: (listener,),
                _dispatch_semantic_event=Mock(),
            )
            proposal = SimpleNamespace(ability_id=spec.ability_id, seat="A", source_zone="hand")
            item = StackItem("event", "ability", "activated_ability", "A", line, source_object_id="physical")
            program = SimpleNamespace(key="bound", handlers=[descriptor(spec)], coverage=())
            host.state = SimpleNamespace(cards={"physical": source})
            host.semantics = {program.key: program}
            host._semantic_key_for_ability = lambda card, ability: ability.builtin_semantic_key
            host.semantic_program_is_current_trusted = lambda current: current is program
            ability = replace(spec.to_activated_ability(), builtin_semantic_key=program.key)
            unrelated = SimpleNamespace(ability_id="ab2", seat="A")
            missing = _cycling_event_snapshot(host, unrelated, source, program, ability)
            self.assertIsNone(missing)
            _dispatch_cycling_event(host, unrelated, item, missing)
            host._dispatch_semantic_event.assert_not_called()
            with self.assertRaises(GameRuleError):
                _cycling_event_snapshot(host, proposal, source, program, replace(ability, mana=mana("{1}")))
            snapshot = _cycling_event_snapshot(host, proposal, source, program, ability)
            with self.assertRaises(GameRuleError):
                _dispatch_cycling_event(host, proposal, item, snapshot)
            host._dispatch_semantic_event.assert_not_called()
            source.zone = "exile"
            source.zone_change_counter += 1
            characteristics["colors"].clear()
            _dispatch_cycling_event(host, proposal, item, snapshot)
            host._dispatch_semantic_event.assert_called_once()
            args, kwargs = host._dispatch_semantic_event.call_args
            self.assertEqual(args, ("card.cycled", {
                "event_id": "event", "card": "card", "player": "A", "controller": "A", "owner": "A",
                "cycling_kind": kind,
            }))
            observer, original = kwargs["sources"]
            self.assertIs(observer, listener)
            self.assertEqual((original.zone, original.zone_change_counter), ("hand", 0))
            self.assertEqual(kwargs["source_zones"], {"physical": "hand"})
            self.assertEqual(kwargs["source_characteristics"]["physical"]["colors"], ["U"])
