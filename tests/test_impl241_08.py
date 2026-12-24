"""Focused CR 605, 702.6 and 702.167 compiler and runtime boundaries."""

from types import SimpleNamespace
import unittest

from quorune.abilities import ActivatedAbility, choose_ability, parse_activated_abilities
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import FixedManaMode
from quorune.triggered_mana import (
    TapManaSource, _ManaProvider, _matching_outputs, commit_triggered_mana,
)
from quorune.triggered_mana_model import (
    FIXED_TRIGGERED_MANA_EVENT, FIXED_TRIGGERED_MANA_FIELD, FixedTriggeredManaSpec,
    fixed_triggered_mana_spec,
)


def parse(text):
    return parse_activated_abilities(card_name="Workshop", oracle_text=text)


class AbilityBoundaryTests(unittest.TestCase):
    def test_potential_production_and_library_movement(self):
        for text, expected in (
            ("{T}: Add {C} for each artifact you control.", True),
            ("{T}: Add six {G}.", True),
            ("{T}: If you control a Forest, add {G}.", True),
            ("{T}: Add {C}. If you control a Forest, instead add {G}.", True),
            ("{T}: Add {C}. If you control a Forest, instead draw a card.", False),
            ("{T}: Add {C}. Each player explores.", False),
            ("{T}: Add {C}. Exile the top card of all players' libraries.", False),
            ("Mill a card, {T}: Add {C}.", False),
            ("+1, −2: Add {G}.", False),
            ("{T}: Add {C}. Untap target land.", False),
            ("{T}: Add a lore counter to this permanent.", False),
        ):
            with self.subTest(text=text):
                ability, = parse(text)
                self.assertIs(ability.mana_ability, expected)
                self.assertIs(ActivatedAbility.from_dict(ability.to_dict()).mana_ability, expected)

    def test_trigger_program_requires_correct_event_target_and_output(self):
        spec = FixedTriggeredManaSpec("controller", "land", FixedManaMode(green=1))
        fields = dict(
            event=FIXED_TRIGGERED_MANA_EVENT, active_zone="battlefield",
            event_condition={FIXED_TRIGGERED_MANA_FIELD: spec.to_dict()},
            target_schema=None, cost_schema=None, trigger_limit=None, destination=None,
            effects=(), handlers=(), requires_arbiter=False, capability_dependencies=(spec.capability,),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        )
        self.assertEqual(spec, fixed_triggered_mana_spec(SimpleNamespace(**fields)))
        for change in (
            {"event": "combat.attack_transition"},
            {"target_schema": {"count": 1}},
            {"event_condition": {FIXED_TRIGGERED_MANA_FIELD: {**spec.to_dict(), "output": {}}}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                fixed_triggered_mana_spec(SimpleNamespace(**{**fields, **change}))

    def test_tap_bonus_requires_real_production_and_controller(self):
        spec = FixedTriggeredManaSpec("controller", "land", FixedManaMode(green=1))
        provider = _ManaProvider("C", spec, "p", "provider", False, None, None)
        source = TapManaSource("s", "s1", "land", frozenset({"land"}), frozenset(), frozenset())
        for actor in "ABCD":
            rows = _matching_outputs((provider,), source, actor, {"R": 1})
            if actor == "C":
                ((bonus,),) = rows
                self.assertEqual(("p", 1), (bonus.provider_id, bonus.bundle.green))
            else:
                self.assertEqual((), rows)
        self.assertEqual((), _matching_outputs((provider,), None, "C", {"R": 1}))
        for bundle in ({}, {"R": 0}, {"R": -1}, {"R": True}, {"R": 1, "G": -1}, {"X": 1}):
            with self.subTest(bundle=bundle):
                self.assertEqual((), _matching_outputs((provider,), source, "C", bundle))
                with self.assertRaises(GameRuleError):
                    commit_triggered_mana(SimpleNamespace(), "C", source, bundle, selection="stale")

    def test_equip_cost_target_and_id_stay_on_the_same_line(self):
        abilities = parse("Equip Human creature {1}\nEquip {4}\nEquip planeswalker {2}")
        self.assertEqual(3, len(abilities))
        cheap, regular, walker = abilities
        self.assertEqual(("human",), cheap.target_schema["subtypes_any"])
        self.assertTrue(cheap.target_schema["creature"])
        self.assertNotIn("subtypes_any", regular.target_schema)
        self.assertTrue(regular.target_schema["creature"])
        self.assertEqual(("planeswalker",), walker.target_schema["types_all"])
        self.assertNotIn("creature", walker.target_schema)
        for index, price in enumerate(("{1}", "{4}", "{2}"), 1):
            ability = choose_ability(abilities, f"ab{index}")
            self.assertEqual(price, ability.cost_text)
            self.assertEqual("you", ability.target_schema["controller"])
            self.assertTrue(ability.sorcery_speed)
            self.assertEqual(ability.to_dict(), ActivatedAbility.from_dict(ability.to_dict()).to_dict())
        self.assertEqual((), parse("Equip Nonexistenttype creature {1}"))
        self.assertFalse(parse("Equip {X}")[0].compiled_cost)

    def test_craft_requires_an_additional_material_even_without_reminder(self):
        field, grave = parse("Craft with artifact {2}{U}")
        self.assertEqual(("craft_battlefield", "craft_graveyard"), (field.ability_id, grave.ability_id))
        for ability, zone in ((field, "battlefield"), (grave, "graveyard")):
            self.assertTrue(ability.sorcery_speed)
            self.assertTrue(ability.exile_source)
            choice, = ability.choices
            self.assertEqual(("exile", 1, "artifact", zone), (choice.kind, choice.count, choice.card_type, choice.zone))
            self.assertIs(choice.another, zone == "battlefield")
            self.assertEqual(ability.to_dict(), ActivatedAbility.from_dict(ability.to_dict()).to_dict())

    def test_craft_does_not_drop_extra_costs_or_changed_effects(self):
        text = (
            "Craft with artifact {3} ({3}, Exile this artifact, Exile another artifact you control "
            "or an artifact card from your graveyard: Return this card transformed under its owner's control.)"
        )
        abilities = parse(text)
        self.assertEqual(2, len(abilities))
        self.assertTrue(all(ability.sorcery_speed for ability in abilities))
        for changed in (
            text.replace("({3}", "({1}"),
            text.replace("graveyard:", "graveyard, Discard a card:"),
            text.replace("owner's control", "your control"),
            text.replace("artifact card", "creature card"),
        ):
            with self.subTest(text=changed):
                self.assertEqual((), parse(changed))

    def test_craft_candidates_recheck_controller_and_material_identity(self):
        from quorune.rules.activation_costs import activation_choice_candidates

        field, grave = parse("Craft with artifact {1}")

        def card(key, kind="Artifact", controller="A", owner="A"):
            return SimpleNamespace(
                object_id=key, ref=key, type_line=kind, controller=controller, owner=owner, phased_out=False,
            )

        source = card("source")
        cards = {item.object_id: item for item in (
            source, card("borrowed", owner="B"), card("opposing", controller="B"),
            card("substring", "Creature — Artifactsmith"), card("own"), card("foreign", owner="D"),
        )}
        zones = {"battlefield": ["source", "borrowed", "opposing", "substring"], "graveyard": ["own", "foreign"]}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones=zones)}),
            _effective_card_data=lambda item: {"type_line": item.type_line},
            _type_parts=lambda line: ({"artifact"}, set(), set()) if line.casefold() == "artifact"
            else ({"creature"}, {"artifactsmith"}, set()),
        )

        def legal(ability):
            return activation_choice_candidates(host, "A", source, ability.choices[0], ability=ability)

        self.assertEqual(("borrowed",), legal(field))
        self.assertEqual(("own",), legal(grave))
        cards["borrowed"].phased_out = True
        self.assertEqual((), legal(field))
