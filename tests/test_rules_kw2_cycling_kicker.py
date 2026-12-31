"""Hub-and-Spoke tests for CR 702.29a (Cycling) and CR 702.33a (Kicker).

Covers:
- Edge of Autumn (``Cycling—Sacrifice a land.``) compilation, Rust price grammar,
  activation runtime, tamper rejection, and 4P replay invariants.
- Cycling grantors and ``{0}`` alt-cost cards:
  New Perspectives, Gavi, Nest Warden, Jo Grant, and Rhet-Tomb Mystic (no P2 collision).
- Variable/hybrid Kicker cards:
  Kangee, Aerie Keeper (``Kicker {X}{2}``), Verdeloth the Ancient (``Kicker {X}``),
  Emblazoned Golem (``Kicker {X}`` + colored unique X rule), and
  Zethi, Arcane Blademaster (``Multikicker {W/U}``).
- CR 702.33h (Wicker Picker sticker Kicker) remains honestly excluded/fail-closed.

Every test method is uniquely prefixed ``test_kw2_ck_``.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.activation_mana_cost import activation_mana_option_runtime_dependencies
from quorune.carddb import CardDatabase
from quorune.cycling_abilities import (
    SACRIFICE_LAND_CYCLING_CAPABILITY,
    SACRIFICE_LAND_CYCLING_COST,
    CyclingAbilityError,
    OrdinaryCyclingAbilitySpec,
    compile_ordinary_cycling_ability,
)
from quorune.errors import GameRuleError
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cycling_grants import (
    GAVI_NAME,
    JO_GRANT_CYCLING_COST,
    JO_GRANT_NAME,
    NEW_PERSPECTIVES_NAME,
    RHET_TOMB_CYCLING_COST,
    RHET_TOMB_NAME,
    ZERO_CYCLING_COST,
    can_pay_zero_cycling_cost,
    cycling_grant_cost,
    effective_cycling_activation,
    gavi_zero_cycling_allowed,
    granted_cycling_spec,
    is_historic_card,
    new_perspectives_zero_cycling_allowed,
    resolve_effective_cycling_cost,
)
from quorune.rules.kicker_variants import (
    COLORED_UNIQUE_X_TEMPLATE_ID,
    HYBRID_MULTIKICKER_TEMPLATE_ID,
    VARIABLE_KICKER_TEMPLATE_ID,
    compile_hybrid_multikicker,
    compile_variable_mana_kicker,
)

from common import (
    add_fixture_permanent,
    load_fixture_decks,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
    resolve_pinned_card_db,
)
from quorune.model import CardInstance
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

_PINNED_DB = resolve_pinned_card_db()


class RulesKw2CyclingKickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(_PINNED_DB)
        cls.cards = {}
        wanted = {
            "Edge of Autumn",
            NEW_PERSPECTIVES_NAME,
            GAVI_NAME,
            JO_GRANT_NAME,
            RHET_TOMB_NAME,
            "Kangee, Aerie Keeper",
            "Verdeloth the Ancient",
            "Emblazoned Golem",
            "Zethi, Arcane Blademaster",
            "Wicker Picker",
        }
        for rec in cls.db.iter_cards():
            if rec.name in wanted:
                cls.cards[rec.name] = rec
        missing = sorted(wanted - set(cls.cards))
        if missing:
            raise AssertionError(f"Missing pinned cards: {missing}")

    def _compile(self, name: str, profile: str = "commander_review"):
        return compile_oracle_card(
            self.cards[name],
            capability_registry=self.registry,
            capability_profile=profile,
        )

    def test_kw2_ck_rust_fixed_sacrifice_cycling_price_grammar(self) -> None:
        compiler = native.ActivationPriceCompiler
        self.assertEqual(
            SACRIFICE_LAND_CYCLING_COST,
            compiler.fixed_sacrifice_cycling_price("Cycling—Sacrifice a land."),
        )
        self.assertEqual(
            SACRIFICE_LAND_CYCLING_COST,
            compiler.fixed_sacrifice_cycling_price(
                "Cycling—Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)"
            ),
        )
        for bad in (
            "Cycling—Sacrifice a creature.",
            "Cycling—Sacrifice two lands.",
            "Cycling—Sacrifice a land",
            "Cycling—Sacrifice a land. (Discard this card: Draw a card.)",
            "Cycling {2}",
        ):
            self.assertIsNone(compiler.fixed_sacrifice_cycling_price(bad))

    def test_kw2_ck_edge_of_autumn_compiles_cycling_exact_and_preserves_spell_residual(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability("spell.edge_of_autumn.conditional_ramp_basic_land")
        blocked = compile_oracle_card(
            self.cards["Edge of Autumn"], capability_registry=withdrawn, capability_profile="commander_review"
        )
        self.assertTrue(blocked.faces[0].nodes[0].residual_ids)
        self.assertTrue(blocked.faces[0].nodes[1].exact)
        ir = self._compile("Edge of Autumn")
        face = ir.faces[0]
        self.assertEqual(2, len(face.nodes))
        self.assertTrue(face.nodes[0].exact)
        self.assertFalse(face.nodes[0].residual_ids)
        # Cycling—Sacrifice a land. is exact with trusted deps
        cyc = face.nodes[1]
        self.assertTrue(cyc.exact)
        self.assertEqual("ordinary-cycling-activation-v1", cyc.template_id)
        self.assertIn(SACRIFICE_LAND_CYCLING_CAPABILITY, cyc.capability_dependencies)
        self.assertIn("activation.cycling.hand", cyc.capability_dependencies)
        self.assertEqual(1, len(cyc.cost["choices"]))
        self.assertEqual("sacrifice_one", cyc.cost["choices"][0]["k"])
        self.assertTrue(cyc.cost["discard_source"])
        # Tampering cost_text or choices must fail closed
        with self.assertRaises(CyclingAbilityError):
            OrdinaryCyclingAbilitySpec.from_dict(
                {**cyc.handlers[0]["ability"], "cost_text": "{0}"}
            )
        with self.assertRaises(ValueError):
            activation_mana_option_runtime_dependencies(
                SimpleNamespace(
                    event="activate",
                    handlers=cyc.handlers,
                    cost_schema={**cyc.cost, "choices": ()},
                )
            )

    def test_kw2_ck_edge_of_autumn_live_4p_sacrifice_land_and_discard(self) -> None:
        mishra, zimone = load_fixture_decks(self.db)
        edge_record = self.cards["Edge of Autumn"]
        for with_land in (False, True):
            game = make_rules_fixture_session(
                self.db, mishra, zimone, seed=7022929, players=4
            )
            register_current_fixture_programs(
                self.db,
                game.engine.semantics,
                (edge_record,),
                capability_registry=self.registry,
                profile="commander_review",
            )
            source = CardInstance(
                object_id="fixture:kw2_edge",
                ref="kw2_edge",
                oracle_id=edge_record.oracle_id,
                printed_name=edge_record.name,
                owner="A",
                controller="A",
                zone="hand",
            )
            game.engine.state.cards[source.object_id] = source
            game.engine.state.players["A"].zones["hand"].append(source.object_id)
            land = None
            if with_land:
                land = add_fixture_permanent(
                    game.engine, self.db, seat="A", name="Forest", ref="kw2_forest"
                )
            prepare_fixture_main_phase(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offers = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:")]
            self.assertEqual(int(with_land), len(offers))
            if not with_land:
                continue
            command = {"action_id": offers[0]["id"], "cost_cards": [land.ref]}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            self.assertEqual("graveyard", game.state.cards[land.object_id].zone)

    def test_kw2_ck_cycling_grantors_and_alt_cost_cards_compile_exact(self) -> None:
        # New Perspectives: node 0 exact (draw 3), node 1 exact (alt {0} cycling)
        np_face = self._compile(NEW_PERSPECTIVES_NAME).faces[0]
        self.assertTrue(np_face.nodes[0].exact)
        self.assertEqual("draw-controller-v1", np_face.nodes[0].template_id)
        self.assertTrue(np_face.nodes[1].exact)
        self.assertEqual("zero-cycling-hand-threshold-v1", np_face.nodes[1].template_id)
        threshold, = np_face.nodes[1].handlers
        self.assertEqual("hand_size_at_least", threshold["condition"])
        self.assertEqual(7, threshold["threshold"])
        self.assertEqual((), np_face.residuals)

        # Gavi: node 0 exact (first-cycle {0}), node 1 exact (2nd-draw token trigger)
        gavi_face = self._compile(GAVI_NAME).faces[0]
        self.assertTrue(gavi_face.nodes[0].exact)
        self.assertEqual("zero-cycling-first-per-turn-v1", gavi_face.nodes[0].template_id)
        first, = gavi_face.nodes[0].handlers
        self.assertEqual("first_cycle_each_turn", first["condition"])
        self.assertTrue(gavi_face.nodes[1].exact)
        self.assertEqual((), gavi_face.residuals)

        # Jo Grant: node 0 exact (historic cycling {2}{W}), nodes 1 & 2 untouched exact
        jo_face = self._compile(JO_GRANT_NAME).faces[0]
        self.assertTrue(jo_face.nodes[0].exact)
        self.assertEqual("fixed-hand-historic-cycling-grant-v1", jo_face.nodes[0].template_id)
        historic, = jo_face.nodes[0].handlers
        self.assertEqual("{2}{W}", historic["cost_text"])
        self.assertTrue(jo_face.nodes[1].exact)
        self.assertTrue(jo_face.nodes[2].exact)
        self.assertEqual((), jo_face.residuals)

        # Rhet-Tomb Mystic uses the shared grant once, alongside flying.
        rt_face = self._compile(RHET_TOMB_NAME).faces[0]
        self.assertTrue(rt_face.nodes[0].exact)
        self.assertTrue(rt_face.nodes[1].exact)
        self.assertEqual(2, len(rt_face.nodes))
        self.assertEqual("fixed-hand-zone-cycling-grant-v1", rt_face.nodes[1].template_id)
        grant, = rt_face.nodes[1].handlers
        self.assertEqual("{1}{U}", grant["cost_text"])
        self.assertEqual(["creature"], list(grant["predicate"]["types_all"]))
        self.assertEqual(["hand"], list(grant["predicate"]["zones"]))
        self.assertEqual((), rt_face.residuals)

    def test_kw2_ck_cycling_grants_and_zero_alt_cost_runtime_semantics(self) -> None:
        # Historic check (CR 700.6)
        self.assertTrue(is_historic_card("Artifact"))
        self.assertTrue(is_historic_card("Legendary Creature — Human"))
        self.assertTrue(is_historic_card("Enchantment — Saga"))
        self.assertFalse(is_historic_card("Creature — Bear"))
        self.assertFalse(is_historic_card("Instant"))
        self.assertFalse(is_historic_card("Basic Land — Plains"))

        # Jo Grant vs Rhet-Tomb Mystic grant delegation
        self.assertEqual(
            JO_GRANT_CYCLING_COST,
            cycling_grant_cost(JO_GRANT_NAME, "Artifact Creature — Golem", in_hand=True, same_controller=True),
        )
        self.assertIsNone(
            cycling_grant_cost(JO_GRANT_NAME, "Creature — Bear", in_hand=True, same_controller=True),
        )
        self.assertIsNone(
            cycling_grant_cost(JO_GRANT_NAME, "Artifact", in_hand=False, same_controller=True),
        )
        self.assertIsNone(
            cycling_grant_cost(JO_GRANT_NAME, "Artifact", in_hand=True, same_controller=False),
        )
        self.assertEqual(
            RHET_TOMB_CYCLING_COST,
            cycling_grant_cost(RHET_TOMB_NAME, "Creature — Zombie", in_hand=True, same_controller=True),
        )
        spec = granted_cycling_spec(JO_GRANT_NAME, "Enchantment — Saga", in_hand=True, same_controller=True)
        self.assertIsNotNone(spec)
        ability = spec.to_activated_ability()
        self.assertTrue(ability.discard_source)
        self.assertEqual(("hand",), ability.zones)
        self.assertEqual(2, ability.mana["GENERIC"])
        self.assertEqual(1, ability.mana["W"])

        # New Perspectives & Gavi {0} alt-cost gating
        self.assertFalse(new_perspectives_zero_cycling_allowed(6, on_battlefield=True))
        self.assertTrue(new_perspectives_zero_cycling_allowed(7, on_battlefield=True))
        self.assertFalse(new_perspectives_zero_cycling_allowed(8, on_battlefield=False))
        self.assertTrue(gavi_zero_cycling_allowed(0, on_battlefield=True))
        self.assertFalse(gavi_zero_cycling_allowed(1, on_battlefield=True))
        self.assertFalse(gavi_zero_cycling_allowed(0, on_battlefield=False))
        self.assertTrue(
            can_pay_zero_cycling_cost(
                new_perspectives_on_battlefield=True, hand_size=7, gavi_on_battlefield=False
            )
        )
        self.assertEqual(
            ZERO_CYCLING_COST,
            resolve_effective_cycling_cost(
                SACRIFICE_LAND_CYCLING_COST,
                use_alt_zero=True,
                gavi_on_battlefield=True,
                cards_cycled_this_turn=0,
            ),
        )
        with self.assertRaises(GameRuleError):
            resolve_effective_cycling_cost(
                "{2}",
                use_alt_zero=True,
                gavi_on_battlefield=True,
                cards_cycled_this_turn=1,
            )

        # Effective activation replaces Edge of Autumn sacrifice choice with {0} while keeping discard
        edge_spec = compile_ordinary_cycling_ability(
            material_line="Cycling—Sacrifice a land.",
            oracle_line="Cycling—Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)",
            line_index=1,
        )
        self.assertIsNotNone(edge_spec)
        zeroed = effective_cycling_activation(
            edge_spec.to_activated_ability(), use_alt_zero=True, allow_zero=True
        )
        self.assertEqual(ZERO_CYCLING_COST, zeroed.cost_text)
        self.assertEqual((), zeroed.choices)
        self.assertTrue(zeroed.discard_source)

    def test_kw2_ck_variable_and_hybrid_kicker_cards_compile_keyword_exact(self) -> None:
        # Kangee, Aerie Keeper
        kangee = self._compile("Kangee, Aerie Keeper").faces[0]
        self.assertTrue(kangee.nodes[0].exact)
        self.assertEqual(VARIABLE_KICKER_TEMPLATE_ID, kangee.nodes[0].template_id)
        self.assertTrue(kangee.nodes[1].exact)  # Flying
        self.assertEqual("variable-kicker-etb-counters-v1", kangee.nodes[2].template_id)
        self.assertTrue(kangee.exact, kangee.residuals)
        self.assertTrue(kangee.nodes[3].exact)  # Bird anthem

        # Verdeloth the Ancient
        verdeloth = self._compile("Verdeloth the Ancient").faces[0]
        self.assertTrue(verdeloth.nodes[0].exact)
        self.assertEqual(VARIABLE_KICKER_TEMPLATE_ID, verdeloth.nodes[0].template_id)
        self.assertTrue(verdeloth.nodes[1].exact)  # Saproling/Treefolk anthem
        self.assertEqual("variable-kicker-etb-tokens-v1", verdeloth.nodes[2].template_id)
        self.assertTrue(verdeloth.exact, verdeloth.residuals)

        # Emblazoned Golem
        golem = self._compile("Emblazoned Golem").faces[0]
        self.assertTrue(golem.nodes[0].exact)
        self.assertEqual(VARIABLE_KICKER_TEMPLATE_ID, golem.nodes[0].template_id)
        self.assertTrue(golem.nodes[1].exact)
        self.assertEqual(COLORED_UNIQUE_X_TEMPLATE_ID, golem.nodes[1].template_id)
        self.assertEqual("variable-kicker-entry-counters-v1", golem.nodes[2].template_id)
        self.assertTrue(golem.exact, golem.residuals)

        # Zethi, Arcane Blademaster
        zethi = self._compile("Zethi, Arcane Blademaster").faces[0]
        self.assertTrue(zethi.nodes[0].exact)
        self.assertEqual(HYBRID_MULTIKICKER_TEMPLATE_ID, zethi.nodes[0].template_id)
        self.assertFalse(zethi.nodes[1].exact)
        self.assertFalse(zethi.nodes[2].exact)

        # Wicker Picker (CR 702.33h sticker kicker) remains honestly non-exact
        wicker = self._compile("Wicker Picker")
        self.assertNotEqual("exact", wicker.status)
        self.assertTrue(wicker.material_residuals)

    def test_kw2_ck_variable_kicker_and_hybrid_multikicker_payment_math(self) -> None:
        kangee = compile_variable_mana_kicker(
            material_line="Kicker {X}{2}",
            oracle_line="Kicker {X}{2} (You may pay an additional {X}{2} as you cast this spell.)",
            line_index=0,
        )
        self.assertIsNotNone(kangee)
        self.assertEqual(2, kangee.total_requirements(0)["GENERIC"])
        self.assertEqual(5, kangee.total_requirements(3)["GENERIC"])

        golem = compile_variable_mana_kicker(
            material_line="Kicker {X}",
            oracle_line="Kicker {X} (You may pay an additional {X} as you cast this spell.)",
            line_index=0,
            colored_unique_x_only=True,
        )
        self.assertIsNotNone(golem)
        self.assertTrue(golem.validate_colored_unique_x_payment(0, {}))
        self.assertTrue(golem.validate_colored_unique_x_payment(5, {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}))
        self.assertFalse(golem.validate_colored_unique_x_payment(2, {"W": 2}))
        self.assertFalse(golem.validate_colored_unique_x_payment(1, {"C": 1}))
        with self.assertRaises(GameRuleError):
            golem.total_requirements(6)

        zethi = compile_hybrid_multikicker(
            material_line="Multikicker {W/U}",
            oracle_line="Multikicker {W/U}",
            line_index=0,
        )
        self.assertIsNotNone(zethi)
        opts_2 = zethi.payment_options(2)
        self.assertEqual(3, len(opts_2))
        self.assertTrue(zethi.validate_payment(2, {"W": 1, "U": 1}))
        self.assertFalse(zethi.validate_payment(2, {"W": 1, "R": 1}))
        self.assertFalse(zethi.validate_payment(2, {"W": 1}))


if __name__ == "__main__":
    unittest.main()
