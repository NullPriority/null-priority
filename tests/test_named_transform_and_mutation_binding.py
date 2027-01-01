from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import minimal_card_record
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.mutate_exile_until_permanent import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    X_PERMANENTS_BATTLEFIELD_DEPS,
    mutate_exile_until_permanent_runtime_dependencies,
    x_permanents_battlefield_effect,
)
from quorune.rules.source_mutation_damage import (
    SOURCE_MUTATION_COUNT_CAPABILITY,
    source_mutation_damage_effect,
    source_mutation_damage_runtime_dependencies,
)


class NamedTransformEventTests(unittest.TestCase):
    def test_named_transform_event_keeps_complete_face_name_and_rule_result(self):
        name = "Ultimecia, Omnipotent"
        text = f"Time Compression — When this creature transforms into {name}, take an extra turn after this one."
        front_name = "Ultimecia, Time Sorceress"
        front_text = (
            "Whenever Ultimecia enters or attacks, surveil 2. (Look at the top two cards of your library, "
            "then put any number of them into your graveyard and the rest on top of your library in any order.)\n"
            "At the beginning of your end step, you may pay {4}{U}{U}{B}{B} and exile eight cards from "
            "your graveyard. If you do, transform Ultimecia."
        )
        back_prefix = "Menace (This creature can't be blocked except by two or more creatures.)\n"
        faces = (
            {"name": front_name, "mana_cost": "{3}{U}{B}", "type_line": "Legendary Creature — Human Warlock",
             "oracle_text": front_text, "power": "4", "toughness": "5", "colors": ["B", "U"]},
            {"name": name, "mana_cost": "", "type_line": "Legendary Creature — Nightmare Warlock",
             "oracle_text": back_prefix + text, "power": "7", "toughness": "7", "color_indicator": ["B", "U"],
             "colors": ["B", "U"]},
        )
        card = minimal_card_record(
            oracle_id="70773879-b773-4e81-99ca-8f4bba478962",
            name=f"{front_name} // {name}",
            mana_cost="{3}{U}{B}",
            mana_value=5,
            type_line="Legendary Creature — Human Warlock // Legendary Creature — Nightmare Warlock",
            oracle_text=f"{front_name}: {front_text}\n//\n{name}: {back_prefix}{text}",
            faces=faces,
            layout="transform",
            keywords=("Surveil", "Menace", "Transform"),
        )
        options = {"capability_registry": load_default_capability_registry(),
                   "capability_profile": "commander_review"}
        _, face = compile_oracle_card(card, **options).faces
        (node,) = [node for node in face.nodes if node.text == text]
        self.assertTrue(node.exact, face.residuals)
        self.assertEqual(node.event, "permanent.transforms")
        self.assertEqual(node.event_condition, {"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "transformed_name", "op": "eq", "value": name},
        ]})
        self.assertEqual(node.effects, ({"op": "extra_turn", "player": "$controller", "source": "$source"},))
        self.assertIsNone(node.target_schema)

        for bad in (
            text.replace("Omnipotent,", "Unknown,"),
            text.replace("transforms into", "enters and transforms into"),
            text + " Draw three unspecified options.",
        ):
            with self.subTest(text=bad):
                bad_face = {**faces[1], "oracle_text": back_prefix + bad}
                bad_card = replace(card, faces=(faces[0], bad_face), oracle_text=card.oracle_text.replace(text, bad))
                _, refused = compile_oracle_card(bad_card, **options).faces
                self.assertTrue(any(residual.material and residual.text == bad for residual in refused.residuals))
                self.assertFalse(any(candidate.exact and candidate.effects and candidate.text == bad
                                     for candidate in refused.nodes))

    def test_named_transform_event_accepts_land_source_and_preserves_entry_branch(self):
        name = "Grub, Storied Matriarch"
        spec = fixed_public_event_binding_spec(
            f"Whenever this creature enters or transforms into {name}, draw a card.",
            card_name=name,
        )
        self.assertIsNotNone(spec)
        self.assertEqual(spec.variant, "source_transform_pair")
        self.assertEqual(spec.body, "draw a card.")
        self.assertIn("trigger.subscription.fixed_multi_event", spec.capabilities)

        land = fixed_public_event_binding_spec(
            "When this land transforms into Havengul Mystery, return target creature card from your graveyard to the battlefield.",
            card_name="Havengul Mystery",
        )
        self.assertIsNotNone(land)
        self.assertEqual(land.variant, "source_transforms_into")
        self.assertEqual(land.event, "permanent.transforms")
        self.assertEqual(land.condition, {"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "transformed_name", "op": "eq", "value": "Havengul Mystery"},
        ]})


class SourceMutationCountBindingTests(unittest.TestCase):
    def test_source_mutation_count_binding_accepts_the_exact_exile_consumer(self):
        program = SimpleNamespace(
            effects=(x_permanents_battlefield_effect(),),
            handlers=(),
            target_schema=None,
            cost_schema=None,
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            trigger_limit=None,
            event_condition=None,
            capability_dependencies=X_PERMANENTS_BATTLEFIELD_DEPS,
            coverage=CORE_MECHANICS,
        )
        self.assertEqual(source_mutation_damage_runtime_dependencies(program), ())
        self.assertEqual(
            mutate_exile_until_permanent_runtime_dependencies(program),
            X_PERMANENTS_BATTLEFIELD_DEPS,
        )

        for change in (
            {"effects": ({**x_permanents_battlefield_effect(), "source": "$target.0"},)},
            {"effects": (x_permanents_battlefield_effect(), source_mutation_damage_effect())},
            {"handlers": ({"handler_id": "activation.catalog.pinned.v1"},)},
            {"event": "activate"},
        ):
            with self.subTest(change=change):
                denied = SimpleNamespace(**(vars(program) | change))
                with self.assertRaises(ValueError):
                    source_mutation_damage_runtime_dependencies(denied)

        damage_without_tap = SimpleNamespace(**(vars(program) | {
            "effects": (source_mutation_damage_effect(),),
            "capability_dependencies": (SOURCE_MUTATION_COUNT_CAPABILITY,),
        }))
        with self.assertRaisesRegex(ValueError, "exact battlefield tap ability"):
            source_mutation_damage_runtime_dependencies(damage_without_tap)
