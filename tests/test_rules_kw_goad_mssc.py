from __future__ import annotations

"""Full-catalog audit & targeted closure tests for CR 701.15a/b, 702.37a, 702.40a, 702.44a, and 702.122a."""

import unittest

from quorune.carddb import CardRecord
from common import minimal_card_record
from quorune.compiler.goad_templates import fixed_goad_effect_template
from quorune.crew import CrewAbilityError, OrdinaryCrewAbilitySpec
from quorune.goad_instruction import goad_block_prohibition_effect, validate_fixed_goad
from quorune.morph import (
    FixedManaFaceDownMethodSpec,
    MorphError,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VariableXFaceDownMethodSpec,
)
from quorune.nonmana_morph_model import FixedMorphObjectCost, FixedNonmanaMorphSpec, MorphObjectCostKind
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.apnap_counter_attack_truce import (
    GOAD_CHOICE,
    GOAD_MODE,
    MECHANIC as TRUCE_MECHANIC,
    counter_attack_truce_node_capabilities,
    optional_counter_attack_truce_effect,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.special_node_shapes import special_node_capabilities
from quorune.semantic_runtime.command_storm_grants import (
    COMMAND_STORM_HANDLER,
    CommandStormGrantHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.sunburst import (
    SUNBURST_CREATURE_COUNTER,
    SUNBURST_NONCREATURE_COUNTER,
    SunburstError,
    SunburstSpec,
    SunburstValue,
    spent_color_count,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.zone_trigger_events import ZoneTransitionKind


def _card(
    *,
    oracle_id: str,
    name: str,
    mana_cost: str,
    mana_value: float,
    type_line: str,
    oracle_text: str,
    power: str | None = None,
    toughness: str | None = None,
    loyalty: str | None = None,
    colors: tuple[str, ...] = (),
    color_identity: tuple[str, ...] = (),
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return minimal_card_record(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=mana_value,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=loyalty,
        colors=colors,
        color_identity=color_identity,
        keywords=keywords,
    )


def _snapshot(
    *,
    origin: str = "stack",
    destination: str = "battlefield",
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
    mana_colors_spent: tuple[str, ...] = (),
) -> ZoneChangeSubjectSnapshot:
    return ZoneChangeSubjectSnapshot(
        object_id="obj-1",
        object_ref="obj-1",
        logical_object_id="log-1",
        owner="p1",
        controller="p1",
        origin=origin,
        destination=destination,
        destination_controller="p1",
        entry_face_id="front",
        object_types=("artifact",),
        is_card_object=True,
        transition_kind=transition_kind,
        entry_condition_metrics={},
        mana_colors_spent=mana_colors_spent,
        self_entry_counter_amounts={},
    )


class KwGoadMsscTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def _compile(self, card: CardRecord):
        return compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    # --- CR 701.15a/b: Goad ---

    def test_kw_gm_agitator_ant_and_orzhov_advokist_compile_exact(self) -> None:
        """Regression for special_node_shapes.py FIELD shadowing collision."""
        agitator = _card(
            oracle_id="abe377f8-35f0-4dea-a681-91d31a36815c",
            name="Agitator Ant",
            mana_cost="{2}{R}",
            mana_value=3.0,
            type_line="Creature — Insect",
            oracle_text=(
                "At the beginning of your end step, each player may put two +1/+1 counters on a creature they control. "
                "Goad each creature that had counters put on it this way. "
                "(Until your next turn, those creatures attack each combat if able and attack a player other than you if able.)"
            ),
            power="2",
            toughness="2",
            colors=("R",),
            color_identity=("R",),
            keywords=("Goad",),
        )
        ir = self._compile(agitator)
        residuals = [r for face in ir.faces for r in face.residuals]
        self.assertEqual(residuals, [])
        self.assertEqual(
            ir.faces[0].nodes[0].capability_dependencies,
            (
                GOAD_CHOICE,
                "combat.goad.fixed_instruction",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ),
        )

        advokist = _card(
            oracle_id="d5e9942e-096f-433f-8668-4b594f3c1b02",
            name="Orzhov Advokist",
            mana_cost="{2}{W}",
            mana_value=3.0,
            type_line="Creature — Human Advisor",
            oracle_text=(
                "At the beginning of your upkeep, each player may put two +1/+1 counters on a creature they control. "
                "If a player does, creatures that player controls can't attack you or planeswalkers you control until your next turn."
            ),
            power="1",
            toughness="4",
            colors=("W",),
            color_identity=("W",),
        )
        adv_ir = self._compile(advokist)
        adv_residuals = [r for face in adv_ir.faces for r in face.residuals]
        self.assertEqual(adv_residuals, [])
        self.assertEqual(
            adv_ir.faces[0].nodes[0].capability_dependencies,
            (
                "choice.apnap.optional_counter_attack_truce",
                "combat.attack.restriction.until_protected_turn",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
            ),
        )

    def test_kw_gm_special_node_shapes_dispatches_truce_goad_without_field_collision(self) -> None:
        goad_eff = (optional_counter_attack_truce_effect(version=2),)
        caps = special_node_capabilities(
            effects=goad_eff,
            target_schema=None,
            mechanics=("cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger", GOAD_MODE),
        )
        self.assertIn(GOAD_CHOICE, caps)
        self.assertIn("combat.goad.fixed_instruction", caps)
        # Negative: mixing both mechanics or supplying target_schema or cost_schema fails closed.
        self.assertEqual(
            counter_attack_truce_node_capabilities(
                effects=goad_eff,
                target_schema={"zones": ["battlefield"], "count": 1},
                mechanic_ids=(GOAD_MODE,),
            ),
            (),
        )
        self.assertEqual(
            counter_attack_truce_node_capabilities(
                effects=goad_eff,
                target_schema=None,
                mechanic_ids=(GOAD_MODE, TRUCE_MECHANIC),
            ),
            (),
        )
        self.assertEqual(
            special_node_capabilities(
                effects=goad_eff,
                target_schema=None,
                mechanics=(GOAD_MODE,),
                cost_schema={"mana": {}},
            ),
            (),
        )

    def test_kw_gm_fixed_goad_templates_positive_and_negative(self) -> None:
        tmpl = fixed_goad_effect_template(
            "Goad all creatures your opponents control. Until your next turn, those creatures can't block."
        )
        self.assertIsNotNone(tmpl)
        self.assertEqual(tmpl[0], "fixed-goad-set-with-block-prohibition-v3")
        self.assertIsNotNone(validate_fixed_goad(goad_block_prohibition_effect()))

        # Negative: unsupported goad wording returns None; malformed schema raises.
        self.assertIsNone(fixed_goad_effect_template("Goad up to two target creatures."))
        with self.assertRaises(ValueError):
            validate_fixed_goad({"op": "goad", "schema_version": 2, "card": ""})

    # --- CR 702.37a: Morph ---

    def test_kw_gm_variable_x_morph_keyword_node_and_descriptor(self) -> None:
        """Warbreak Trumpeter & Bane of the Living rulings (2004-10-04): Morph {X}{...} compiles exact."""
        warbreak = _card(
            oracle_id="40e5c7fe-4d7a-41c0-8b90-ea0b46a01c9d",
            name="Warbreak Trumpeter",
            mana_cost="{R}",
            mana_value=1.0,
            type_line="Creature — Goblin",
            oracle_text=(
                "Morph {X}{X}{R} (You may cast this card face down as a 2/2 creature for {3}. "
                "Turn it face up any time for its morph cost.)\n"
                "When this creature is turned face up, create X 1/1 red Goblin creature tokens."
            ),
            power="1",
            toughness="1",
            colors=("R",),
            color_identity=("R",),
            keywords=("Morph",),
        )
        ir = self._compile(warbreak)
        morph_node = ir.faces[0].nodes[0]
        self.assertEqual(morph_node.kind, "keyword_ability")
        self.assertTrue(morph_node.exact)
        self.assertEqual(morph_node.handlers[0]["handler_id"], VARIABLE_X_MORPH_HANDLER_ID)
        self.assertIn(VARIABLE_X_MORPH_CAPABILITY_ID, morph_node.capability_dependencies)

        # Model check: {X}{X}{R} with X=2 resolves to 4 generic + 1 R; negative X rejected.
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}", method="morph")
        self.assertEqual(spec.resolve_requirements(2)["GENERIC"], 4)
        self.assertEqual(spec.resolve_requirements(2)["R"], 1)
        with self.assertRaises(MorphError):
            spec.resolve_requirements(-1)

        # Fixed mana negative check.
        with self.assertRaises(MorphError):
            FixedManaFaceDownMethodSpec.from_cost("{X}{R}", method="morph")

    def test_kw_gm_nonmana_morph_supported_vs_sacrifice_honest_residual(self) -> None:
        cutthroat = _card(
            oracle_id="a0b6aa7d-a8cd-4af7-8fb2-d2fa0861e123",
            name="Zombie Cutthroat",
            mana_cost="{3}{B}{B}",
            mana_value=5.0,
            type_line="Creature — Zombie",
            oracle_text="Morph—Pay 5 life. (You may cast this card face down as a 2/2 creature for {3}. Turn it face up any time for its morph cost.)",
            power="3",
            toughness="4",
            colors=("B",),
            color_identity=("B",),
            keywords=("Morph",),
        )
        self.assertEqual([r for f in self._compile(cutthroat).faces for r in f.residuals], [])
        self.assertEqual(FixedNonmanaMorphSpec(FixedMorphObjectCost(MorphObjectCostKind.LIFE, 5)).requirements, (0,) * 7)

        gift_of_doom = _card(
            oracle_id="2dd1450e-902e-480a-9c42-1c47549d2eeb",
            name="Gift of Doom",
            mana_cost="{4}{B}",
            mana_value=5.0,
            type_line="Enchantment — Aura",
            oracle_text=(
                "Enchant creature\n"
                "Enchanted creature has deathtouch and indestructible.\n"
                "Morph—Sacrifice another creature. (You may cast this card face down as a 2/2 creature for {3}. Turn it face up any time for its morph cost.)\n"
                "As this Aura is turned face up, you may attach it to a creature."
            ),
            colors=("B",),
            color_identity=("B",),
            keywords=("Morph", "Enchant"),
        )
        res = [r for f in self._compile(gift_of_doom).faces for r in f.residuals]
        self.assertTrue(any("mechanic:morph-unsupported-cost" in r.blockers for r in res))

    # --- CR 702.40a: Storm ---

    def test_kw_gm_storm_printed_and_emblem_exact_vs_non_emblem_grants_residual(self) -> None:
        grapeshot = _card(
            oracle_id="ebd2d760-5ad8-4027-b124-171822f3edfe",
            name="Grapeshot",
            mana_cost="{1}{R}",
            mana_value=2.0,
            type_line="Sorcery",
            oracle_text="Grapeshot deals 1 damage to any target.\nStorm (When you cast this spell, copy it for each spell cast before it this turn. You may choose new targets for the copies.)",
            colors=("R",),
            color_identity=("R",),
            keywords=("Storm",),
        )
        self.assertEqual([r for f in self._compile(grapeshot).faces for r in f.residuals], [])

        ral = _card(
            oracle_id="3c970f43-17da-4187-a084-efd53b579067",
            name="Ral, Crackling Wit",
            mana_cost="{2}{U}{R}",
            mana_value=4.0,
            type_line="Legendary Planeswalker — Ral",
            oracle_text=(
                "Whenever you cast a noncreature spell, put a loyalty counter on Ral.\n"
                "+1: Create a 1/1 blue and red Otter creature token with prowess.\n"
                "−3: Draw three cards, then discard two cards.\n"
                '−10: Draw three cards. You get an emblem with "Instant and sorcery spells you cast have storm." '
                "(Whenever you cast an instant or sorcery spell, copy it for each spell cast before it this turn.)"
            ),
            loyalty="4",
            colors=("R", "U"),
            color_identity=("R", "U"),
        )
        self.assertEqual([r for f in self._compile(ral).faces for r in f.residuals], [])

        prismari = _card(
            oracle_id="258f5045-3aa7-4b95-a15f-3172577294a8",
            name="Prismari, the Inspiration",
            mana_cost="{5}{U}{R}",
            mana_value=7.0,
            type_line="Legendary Creature — Elder Dragon",
            oracle_text=(
                "Flying\nWard—Pay 5 life.\n"
                "Instant and sorcery spells you cast have storm. "
                "(Whenever you cast an instant or sorcery spell, copy it for each spell cast before it this turn. You may choose new targets for the copies.)"
            ),
            power="7",
            toughness="7",
            colors=("R", "U"),
            color_identity=("R", "U"),
            keywords=("Flying", "Ward"),
        )
        prismari_res = [r for f in self._compile(prismari).faces for r in f.residuals]
        self.assertTrue(any("have storm" in r.text for r in prismari_res))

        # CommandStormGrantHandler rejects malformed descriptor.
        handler = CommandStormGrantHandler()
        with self.assertRaises(SemanticNodeError):
            handler.validate({"handler_id": COMMAND_STORM_HANDLER, "schema_version": 2, "event": "characteristics.evaluate"})

    # --- CR 702.44a: Sunburst ---

    def test_kw_gm_sunburst_printed_exact_and_spent_color_count_rulings(self) -> None:
        manta = _card(
            oracle_id="58eab745-9afa-4db7-9d8a-f5eb0b9dca6c",
            name="Skyreach Manta",
            mana_cost="{5}",
            mana_value=5.0,
            type_line="Artifact Creature — Fish",
            oracle_text="Sunburst (This creature enters with a +1/+1 counter on it for each color of mana spent to cast it.)\nFlying",
            power="0",
            toughness="0",
            keywords=("Flying", "Sunburst"),
        )
        self.assertEqual([r for f in self._compile(manta).faces for r in f.residuals], [])
        self.assertEqual(SunburstSpec.for_printed_types(("artifact", "creature")).counter_name, SUNBURST_CREATURE_COUNTER)
        self.assertEqual(SunburstSpec.for_printed_types(("artifact",)).counter_name, SUNBURST_NONCREATURE_COUNTER)
        with self.assertRaises(SunburstError):
            SunburstSpec("loyalty")
        self.assertEqual(SunburstValue().entry_handler_descriptor()["rule_id"], "702.44c")

        # Scryfall rulings (Engineered Explosives 2026-10-07 / Solar Array 2025-07-25):
        # Colorless not included in mana_colors_spent; nonstack / redirected entries give 0.
        self.assertEqual(spent_color_count(_snapshot(mana_colors_spent=("W", "U", "R"))), 3)
        self.assertEqual(spent_color_count(_snapshot(mana_colors_spent=())), 0)
        self.assertEqual(spent_color_count(_snapshot(origin="graveyard", mana_colors_spent=("W", "U"))), 0)
        self.assertEqual(
            spent_color_count(_snapshot(transition_kind=ZoneTransitionKind.COUNTERED_SPELL, mana_colors_spent=("W", "B"))),
            0,
        )

        # Grants and nonkeyword Converge remain honestly residual.
        lux = _card(
            oracle_id="cbd76b22-d04e-48e7-bcab-c7f5466d67d8",
            name="Lux Artillery",
            mana_cost="{4}",
            mana_value=4.0,
            type_line="Artifact",
            oracle_text=(
                "Whenever you cast an artifact creature spell, it gains sunburst. "
                "(It enters with a +1/+1 counter on it for each color of mana spent to cast it.)\n"
                "At the beginning of your end step, if there are thirty or more counters among artifacts and creatures you control, "
                "this artifact deals 10 damage to each opponent."
            ),
        )
        # Lux Artillery sunburst grant was closed by sa-44.
        self.assertEqual("exact", self._compile(lux).status)

    # --- CR 702.122a: Crew ---

    def test_kw_gm_crew_ordinary_exact_vs_once_per_turn_and_alt_cost_residual(self) -> None:
        from dataclasses import replace
        from quorune.activation_usage import ACTIVATION_ONCE_PER_TURN_CAPABILITY
        from quorune.crew import RESOLVED_CREW_CAPABILITY

        copter = _card(
            oracle_id="49136bdc-bc50-49a2-999a-1ef9c16ea130",
            name="Smuggler's Copter",
            mana_cost="{2}",
            mana_value=2.0,
            type_line="Artifact — Vehicle",
            oracle_text=(
                "Flying\n"
                "Whenever this Vehicle attacks or blocks, you may draw a card. If you do, discard a card.\n"
                "Crew 1 (Tap any number of creatures you control with total power 1 or more: "
                "This Vehicle becomes an artifact creature until end of turn.)"
            ),
            power="3",
            toughness="3",
            keywords=("Flying", "Crew"),
        )
        self.assertEqual([r for f in self._compile(copter).faces for r in f.residuals], [])

        loco = _card(
            oracle_id="c68c2a98-9a6d-4199-af3a-78eb92beda48",
            name="Luxurious Locomotive",
            mana_cost="{5}",
            mana_value=5.0,
            type_line="Artifact — Vehicle",
            oracle_text=(
                'Whenever this Vehicle attacks, create a Treasure token for each creature that crewed it this turn. '
                '(They\'re artifacts with "{T}, Sacrifice this token: Add one mana of any color.")\n'
                "Crew 1. Activate only once each turn. (Tap any number of creatures you control with total power 1 or more: "
                "This Vehicle becomes an artifact creature until end of turn.)"
            ),
            power="6",
            toughness="5",
            keywords=("Treasure", "Crew"),
        )
        loco_ir = self._compile(loco)
        self.assertEqual("exact", loco_ir.status, loco_ir.material_residuals)
        activation = next(node for node in loco_ir.faces[0].nodes if node.event == "activate")
        self.assertIn(ACTIVATION_ONCE_PER_TURN_CAPABILITY, activation.capability_dependencies)
        attack = next(node for node in loco_ir.faces[0].nodes if node.event == "creature.attacks")
        self.assertIn(RESOLVED_CREW_CAPABILITY, attack.capability_dependencies)
        self.assertEqual(
            "distinct_crew_payers_this_turn",
            attack.effects[0]["vehicle_attack_treasure_per_crew"]["count_source"],
        )
        unsupported = replace(
            loco, oracle_text=loco.oracle_text.replace("Activate only once each turn.", "Activate only twice each turn."),
        )
        self.assertTrue(self._compile(unsupported).material_residuals)

        spec = OrdinaryCrewAbilitySpec(ability_id="ab1", line_index=0, oracle_line="Crew 2", threshold=2)
        self.assertEqual(OrdinaryCrewAbilitySpec.from_dict(spec.to_dict()), spec)
        with self.assertRaises(CrewAbilityError):
            OrdinaryCrewAbilitySpec(ability_id="bad", line_index=0, oracle_line="Crew 2", threshold=2)
        with self.assertRaises(CrewAbilityError):
            OrdinaryCrewAbilitySpec(ability_id="ab1", line_index=0, oracle_line="Crew -1", threshold=-1)


if __name__ == "__main__":
    unittest.main()
