"""Rules B4-w8 live tests for CR 702.1b variable Echo and granted Flashback.

Covers:
- ``quorune.compiler.echo_nodes``: bounded variable Echo cost parsing,
  CR 702.1a variable-only KeywordCostSpec, CR 702.1b live uncached
  reevaluation via ``GrantedKeywordVariableSpec``, capability gating, and
  fail-closed rejection of unbounded/malformed Echo costs.
- ``quorune.flashback``: granted variable Flashback and split-card face
  reevaluation (e.g. ``Past in Flames`` + ``Fire // Ice``) via
  ``GrantedKeywordVariableSpec``, live uncached evaluation against engine
  ``GameState`` / ``logical_object_id``, quote revalidation, and fail-closed
  error handling.
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import unittest

from common import DB_PATH, ROOT, load_fixture_decks, make_rules_fixture_session
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.echo_nodes import (
    VARIABLE_ECHO_CAPABILITY,
    VARIABLE_ECHO_TEMPLATE,
    VariableEchoCostSpec,
    fixed_mana_echo_node,
    parse_variable_echo_cost,
    reevaluate_variable_echo_instance,
    resolve_variable_echo_effect,
    variable_echo_keyword_spec,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.echo import DISCARD_ECHO_TEMPLATE, EchoError, echo_upkeep_condition
from quorune.flashback import (
    FlashbackError,
    GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID,
    granted_flashback_cast_option,
    granted_flashback_variable_spec,
    live_card_flashback_variable_spec,
    reevaluate_granted_flashback,
    split_card_flashback_variable_spec,
    validate_granted_flashback_quote,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.echo_capability_shapes import (
    discard_echo_node_capabilities,
    fixed_mana_echo_node_capabilities,
)
from quorune.rules.keyword_meta import GrantedKeywordVariableSpec, KeywordMetaError


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def _echo_record(text: str, suffix: int) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-9008-{suffix:012d}",
        name=f"Variable Echo Fixture {suffix}",
        mana_cost="{2}{R}",
        mana_value=3.0,
        type_line="Creature — Hellion",
        oracle_text=text,
        power="6",
        toughness="5",
        loyalty=None,
        defense=None,
        colors=("R",),
        color_identity=("R",),
        keywords=("Echo",),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _registry_with_variable_echo_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    existing = next((row for row in raw["capabilities"] if row["id"] == VARIABLE_ECHO_CAPABILITY), None)
    if existing is None:
        template = dict(
            next(
                row
                for row in raw["capabilities"]
                if row["id"] == "trigger.keyword.echo.fixed_mana"
            )
        )
        template["id"] = VARIABLE_ECHO_CAPABILITY
        template["official_rules"] = ["702.1b", "702.30a"]
        raw["capabilities"].append(template)
    else:
        existing["status"] = "trusted"
        existing["blockers"] = []
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
    return registry


class VariableEchoCostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def test_parses_bounded_mana_and_life_variable_echo_forms(self):
        mana_spec = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        self.assertIsNotNone(mana_spec)
        assert mana_spec is not None
        self.assertEqual("mana", mana_spec.cost_kind)
        self.assertEqual("{X}", mana_spec.cost_template)
        self.assertEqual("your life total", mana_spec.variable_binding)
        self.assertEqual(1, mana_spec.x_multiplier)
        self.assertEqual(mana_spec, VariableEchoCostSpec.from_dict(mana_spec.to_dict()))
        kw_cost = mana_spec.keyword_cost_spec()
        self.assertEqual("echo", kw_cost.keyword)
        self.assertEqual("{X}", kw_cost.variable_cost)

        multi_x = parse_variable_echo_cost(
            "Echo {1}{X}{X}, where X is the number of creatures you control."
        )
        self.assertIsNotNone(multi_x)
        assert multi_x is not None
        self.assertEqual("{1}{X}{X}", multi_x.cost_template)
        self.assertEqual(2, multi_x.x_multiplier)

        life_where = parse_variable_echo_cost(
            "Echo—Pay X life, where X is your life total."
        )
        self.assertIsNotNone(life_where)
        assert life_where is not None
        self.assertEqual("life", life_where.cost_kind)
        self.assertEqual("Pay X life", life_where.cost_template)
        self.assertEqual("your life total", life_where.variable_binding)

        hellion = parse_variable_echo_cost(
            "Echo—Pay an amount of life equal to the amount of damage dealt this way."
        )
        self.assertIsNotNone(hellion)
        assert hellion is not None
        self.assertEqual("life", hellion.cost_kind)
        self.assertEqual(
            "the amount of damage dealt this way",
            hellion.variable_binding,
        )
        self.assertEqual(hellion, VariableEchoCostSpec.from_dict(hellion.to_dict()))

    def test_variable_echo_reevaluates_live_without_caching(self):
        mana_spec = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        assert mana_spec is not None
        calls = 0
        state = {"life": 10}

        def read_life(s):
            nonlocal calls
            calls += 1
            return s["life"]

        kw_spec = variable_echo_keyword_spec(
            mana_spec,
            grant_id="volcano-hellion:echo",
            evaluator=read_life,
        )
        self.assertIsInstance(kw_spec, GrantedKeywordVariableSpec)
        self.assertEqual(
            "Echo {10}",
            reevaluate_variable_echo_instance(
                mana_spec, state, grant_id="volcano-hellion:echo", evaluator=read_life
            ),
        )
        state["life"] = 5
        effect = resolve_variable_echo_effect(
            mana_spec, state, grant_id="volcano-hellion:echo", evaluator=read_life
        )
        self.assertEqual(2, calls)
        self.assertEqual(5, effect["resolved_value"])
        self.assertEqual("Echo {5}", effect["rendered_keyword"])
        self.assertEqual(5, effect["cost"]["GENERIC"])
        self.assertTrue(effect["variable_cost"])

        state["life"] = 0
        zero_effect = resolve_variable_echo_effect(
            mana_spec, state, grant_id="volcano-hellion:echo", evaluator=read_life
        )
        self.assertEqual(3, calls)
        self.assertEqual(0, zero_effect["cost"]["GENERIC"])
        self.assertEqual("Echo {0}", zero_effect["rendered_keyword"])

        multi_x = parse_variable_echo_cost(
            "Echo {1}{X}{X}, where X is the number of creatures you control."
        )
        assert multi_x is not None
        multi_calls = 0

        def read_count(s):
            nonlocal multi_calls
            multi_calls += 1
            return s["creatures"]

        board = {"creatures": 3}
        multi_effect = resolve_variable_echo_effect(
            multi_x, board, grant_id="multi-x:echo", evaluator=read_count
        )
        self.assertEqual(1, multi_calls)
        self.assertEqual(7, multi_effect["cost"]["GENERIC"])
        self.assertEqual("Echo {1}{3}{3}", multi_effect["rendered_keyword"])

        life_spec = parse_variable_echo_cost(
            "Echo—Pay an amount of life equal to the amount of damage dealt this way."
        )
        assert life_spec is not None
        damage_state = {"damage": 12}
        self.assertEqual(
            "Echo—Pay 12 life",
            reevaluate_variable_echo_instance(
                life_spec,
                damage_state,
                grant_id="hellion:life-echo",
                evaluator=lambda s: s["damage"],
            ),
        )
        damage_state["damage"] = 4
        life_effect = resolve_variable_echo_effect(
            life_spec,
            damage_state,
            grant_id="hellion:life-echo",
            evaluator=lambda s: s["damage"],
        )
        self.assertEqual(4, life_effect["life_cost"])
        self.assertEqual("Echo—Pay 4 life", life_effect["rendered_keyword"])

    def test_unbounded_malformed_and_invalid_echo_forms_fail_closed(self):
        for bad_line in (
            "",
            "Echo {X}",
            "Echo {X}.",
            "Echo—Pay X life.",
            "Echo—Pay X life",
            "Echo {X}{Y}, where X is your life total.",
            "Echo {Y}, where X is your life total.",
            "Echo {X}, where X is .",
            "Echo {X}, where X is 1 or 2.",
            "Echo {X}, where X is your\nlife total.",
            "Echo {W/U}, where X is your life total.",
            "Echo {S}, where X is your life total.",
            "Echo {X/P}, where X is your life total.",
            "Echo—Pay 2 life.",
            "Echo {1}{G}",
            "Echo {0}",
            "Echo—Discard a card.",
        ):
            with self.subTest(bad_line=bad_line):
                self.assertIsNone(parse_variable_echo_cost(bad_line))

        valid = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        assert valid is not None
        valid_dict = valid.to_dict()
        for mutation in (
            {**valid_dict, "schema_version": True},
            {**valid_dict, "schema_version": 2},
            {**valid_dict, "x_multiplier": 2},
            {**valid_dict, "cost_kind": "life"},
            {**valid_dict, "extra": 1},
            {k: v for k, v in valid_dict.items() if k != "variable_binding"},
            {**valid_dict, "variable_binding": "   "},
            {**valid_dict, "variable_binding": "1 or 2"},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(EchoError):
                    VariableEchoCostSpec.from_dict(mutation)

        for bad_value in (None, -1, True, "5", 2.5):
            with self.subTest(bad_value=bad_value):
                with self.assertRaises(KeywordMetaError):
                    resolve_variable_echo_effect(
                        valid,
                        {"life": bad_value},
                        grant_id="bad:echo",
                        evaluator=lambda s: s["life"],
                    )

    def test_echo_node_gates_variable_echo_and_keeps_unbounded_residual(self):
        raw = read_capability_registry_document(REGISTRY_PATH)
        for row in raw["capabilities"]:
            if row["id"] == VARIABLE_ECHO_CAPABILITY:
                row["status"] = "blocked"
                row["blockers"] = ["withheld for variable echo fail-closed check"]
        blocked_capabilities = CapabilityRegistry(raw)
        blocked_capabilities.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        bounded_life_text = "Echo—Pay X life, where X is your life total."
        ir = compile_oracle_card(
            _echo_record(bounded_life_text, 1),
            capability_registry=blocked_capabilities,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
        node = next(n for face in ir.faces for n in face.nodes if n.mechanics == ("echo",))
        self.assertEqual(VARIABLE_ECHO_TEMPLATE, node.template_id)
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertEqual((VARIABLE_ECHO_CAPABILITY,), node.capability_dependencies)
        self.assertEqual("dependency_contract", ir.material_residuals[0].kind)
        self.assertEqual(
            (),
            fixed_mana_echo_node_capabilities(
                effects=node.effects,
                event_condition=node.event_condition,
                target_schema=node.target_schema,
                mechanic_ids=node.mechanics,
            ),
        )
        self.assertEqual(
            (),
            discard_echo_node_capabilities(
                effects=node.effects,
                event_condition=node.event_condition,
                target_schema=node.target_schema,
                mechanic_ids=node.mechanics,
            ),
        )

        # Direct fixed_mana_echo_node check for both mana and life variable Echo.
        bounded_mana_text = "Echo {X}, where X is your life total."
        default_mana_residuals = []
        default_mana = fixed_mana_echo_node(
            node_id="n0",
            line=bounded_mana_text,
            material_line=bounded_mana_text,
            span=SourceSpan(start=0, end=len(bounded_mana_text), line=1),
            mechanics=("echo",),
            capability_registry=blocked_capabilities,
            capability_profile="commander_review",
            residuals=default_mana_residuals,
        )
        assert default_mana is not None
        self.assertEqual(VARIABLE_ECHO_TEMPLATE, default_mana.template_id)
        self.assertFalse(default_mana.lowerable)
        self.assertFalse(default_mana.exact)
        self.assertEqual("dependency_contract", default_mana_residuals[0].kind)

        # With an explicit trusted capability closure, bounded variable Echo lowers cleanly.
        trusted_registry = _registry_with_variable_echo_trusted()
        for idx, bounded_text in enumerate((bounded_mana_text, bounded_life_text), start=1):
            residuals = []
            lowered = fixed_mana_echo_node(
                node_id=f"n{idx}",
                line=bounded_text,
                material_line=bounded_text,
                span=SourceSpan(start=0, end=len(bounded_text), line=1),
                mechanics=("echo",),
                capability_registry=trusted_registry,
                capability_profile="commander_review",
                residuals=residuals,
            )
            self.assertIsNotNone(lowered)
            assert lowered is not None
            self.assertEqual([], residuals)
            self.assertTrue(lowered.lowerable)
            self.assertTrue(lowered.exact)
            self.assertEqual(VARIABLE_ECHO_TEMPLATE, lowered.template_id)
            self.assertEqual(echo_upkeep_condition(), lowered.event_condition)
            self.assertEqual(("intervening_condition",), lowered.runtime_coverage)

        # Unbounded "Echo {X}" remains unsupported_echo_cost even with trusted variable capability.
        unbounded_residuals = []
        unbounded = fixed_mana_echo_node(
            node_id="n2",
            line="Echo {X}",
            material_line="Echo {X}",
            span=SourceSpan(start=0, end=8, line=1),
            mechanics=("echo",),
            capability_registry=trusted_registry,
            capability_profile="commander_review",
            residuals=unbounded_residuals,
        )
        self.assertIsNotNone(unbounded)
        assert unbounded is not None
        self.assertFalse(unbounded.lowerable)
        self.assertFalse(unbounded.exact)
        self.assertEqual("fixed-mana-echo-residual-v1", unbounded.template_id)
        self.assertEqual("unsupported_echo_cost", unbounded_residuals[0].kind)

        # Existing fixed Echo and discard Echo remain unchanged.
        discard_residuals = []
        discard_node = fixed_mana_echo_node(
            node_id="n3",
            line="Echo—Discard a card.",
            material_line="Echo—Discard a card.",
            span=SourceSpan(start=0, end=20, line=1),
            mechanics=("echo",),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            residuals=discard_residuals,
        )
        assert discard_node is not None
        self.assertEqual(DISCARD_ECHO_TEMPLATE, discard_node.template_id)
        self.assertTrue(discard_node.exact)
        self.assertIsNone(
            fixed_mana_echo_node(
                node_id="n4",
                line="Flying",
                material_line="Flying",
                span=SourceSpan(start=0, end=6, line=1),
                mechanics=("flying",),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                residuals=[],
            )
        )


class GrantedFlashbackVariableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_split_card_flashback_reevaluates_live_for_fire_and_ice(self):
        face_costs = {"Fire": "{1}{R}", "Ice": "{1}{U}"}
        spec = split_card_flashback_variable_spec(
            grant_id="past-in-flames:fire-ice",
            face_costs=face_costs,
        )
        self.assertIsInstance(spec, GrantedKeywordVariableSpec)
        # Mutating caller mapping must not affect the frozen spec.
        face_costs["Fire"] = "{9}{R}"

        state = {"chosen_face": None}
        combined_opt = granted_flashback_cast_option(spec, state)
        self.assertEqual("Flashback {2}{U}{R} (granted)", combined_opt["label"])
        self.assertEqual("{2}{U}{R}", combined_opt["cost_text"])
        self.assertEqual(
            {"GENERIC": 2, "W": 0, "U": 1, "B": 0, "R": 1, "G": 0, "C": 0},
            combined_opt["requirements"],
        )
        self.assertEqual("zero", combined_opt["x_value_policy"])
        self.assertEqual(GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID, "casting.flashback.granted_variable")

        state["chosen_face"] = "Fire"
        fire_opt = granted_flashback_cast_option(spec, state)
        self.assertEqual("Flashback {1}{R} (granted)", fire_opt["label"])
        self.assertEqual("{1}{R}", fire_opt["cost_text"])
        self.assertEqual(1, fire_opt["requirements"]["GENERIC"])
        self.assertEqual(1, fire_opt["requirements"]["R"])
        self.assertNotEqual(combined_opt["id"], fire_opt["id"])
        self.assertEqual(fire_opt, validate_granted_flashback_quote(spec, state, fire_opt))

        state["chosen_face"] = "ice"
        ice_opt = granted_flashback_cast_option(spec, state)
        self.assertEqual("Flashback {1}{U} (granted)", ice_opt["label"])
        self.assertEqual("{1}{U}", ice_opt["cost_text"])
        self.assertNotEqual(fire_opt["id"], ice_opt["id"])
        with self.assertRaisesRegex(FlashbackError, "changed before commit"):
            validate_granted_flashback_quote(spec, state, fire_opt)

    def test_granted_flashback_evaluator_runs_once_per_call_and_supports_x(self):
        calls = 0
        state = {"cost": "{1}{R}"}

        def eval_cost(s):
            nonlocal calls
            calls += 1
            return s["cost"]

        spec = granted_flashback_variable_spec(
            grant_id="past-in-flames:variable",
            evaluator=eval_cost,
        )
        first = reevaluate_granted_flashback(spec, state)
        self.assertEqual(1, calls)
        self.assertEqual("{1}{R}", first["cost_text"])
        self.assertFalse(first["has_x"])

        state["cost"] = "{X}{R}"
        option = granted_flashback_cast_option(spec, state)
        self.assertEqual(2, calls)
        self.assertEqual("{X}{R}", option["cost_text"])
        self.assertEqual("announced", option["x_value_policy"])
        self.assertEqual(["X"], option["complex_symbols"])

        # Explicit combined_cost works for split cards containing {X}.
        x_split = split_card_flashback_variable_spec(
            grant_id="split:x",
            face_costs={"Left": "{X}{R}", "Right": "{1}{U}"},
            combined_cost="{X}{1}{U}{R}",
        )
        self.assertEqual(
            "{X}{1}{U}{R}",
            reevaluate_granted_flashback(x_split, {"chosen_face": None})["cost_text"],
        )
        self.assertEqual(
            "{X}{R}",
            reevaluate_granted_flashback(x_split, {"chosen_face": "Left"})["cost_text"],
        )

    def test_granted_flashback_rejects_malformed_costs_faces_and_specs(self):
        with self.assertRaises(FlashbackError):
            split_card_flashback_variable_spec(grant_id="one", face_costs={"Only": "{R}"})
        with self.assertRaises(FlashbackError):
            split_card_flashback_variable_spec(
                grant_id="dup", face_costs={"Fire": "{R}", "fire": "{U}"}
            )
        with self.assertRaises(FlashbackError):
            split_card_flashback_variable_spec(
                grant_id="complex-no-combined",
                face_costs={"Left": "{X}{R}", "Right": "{U}"},
            )

        spec = split_card_flashback_variable_spec(
            grant_id="past-in-flames:fire-ice",
            face_costs={"Fire": "{1}{R}", "Ice": "{1}{U}"},
        )
        for bad_face in ("Lightning", "", "   ", 123):
            with self.subTest(bad_face=bad_face):
                with self.assertRaises(FlashbackError):
                    reevaluate_granted_flashback(spec, {"chosen_face": bad_face})

        for bad_cost in (None, "", "free", "{}", "{X} or {R}", "1R", 5):
            bad_spec = granted_flashback_variable_spec(
                grant_id="bad-cost",
                evaluator=lambda _s, v=bad_cost: v,
            )
            with self.subTest(bad_cost=bad_cost):
                with self.assertRaises(FlashbackError):
                    reevaluate_granted_flashback(bad_spec, {})

        echo_spec = GrantedKeywordVariableSpec(
            keyword="Echo",
            grant_id="not-flashback",
            evaluator=lambda _s: "{1}{R}",
        )
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(echo_spec, {})

        with self.assertRaises(FlashbackError):
            validate_granted_flashback_quote(spec, {"chosen_face": "Fire"}, "not-a-dict")

        valid_fire = granted_flashback_cast_option(spec, {"chosen_face": "Fire"})
        with self.assertRaises(FlashbackError):
            validate_granted_flashback_quote(
                spec,
                {"chosen_face": "Fire"},
                {**valid_fire, "source_zone": "hand"},
            )

    def test_live_engine_fire_ice_graveyard_reevaluation_and_round_trip(self):
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=70210001, players=2
        )
        engine = session.engine
        record = self.db.lookup("Fire // Ice")
        card = CardInstance(
            object_id="fixture:fire-ice",
            ref="fire-ice",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="graveyard",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["graveyard"].append(card.object_id)

        spec = live_card_flashback_variable_spec(
            engine,
            "A",
            card,
            grant_id="past-in-flames:fire-ice",
        )
        fire_opt = granted_flashback_cast_option(spec, {"chosen_face": "Fire"})
        ice_opt = granted_flashback_cast_option(spec, {"chosen_face": "Ice"})
        self.assertEqual("{1}{R}", fire_opt["cost_text"])
        self.assertEqual("{1}{U}", ice_opt["cost_text"])
        self.assertNotEqual(fire_opt["id"], ice_opt["id"])
        self.assertEqual(
            ice_opt,
            validate_granted_flashback_quote(spec, {"chosen_face": "Ice"}, ice_opt),
        )
        with self.assertRaises(FlashbackError):
            validate_granted_flashback_quote(spec, {"chosen_face": "Ice"}, fire_opt)

        # Graveyard -> exile -> graveyard changes logical_object_id, invalidating the grant.
        engine.move_card(card.object_id, "exile", log=False)
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(spec, {"chosen_face": "Fire"})
        engine.move_card(card.object_id, "graveyard", log=False)
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(spec, {"chosen_face": "Fire"})

        # A card without a mana cost (or land) fails closed.
        land_record = self.db.lookup("Island")
        land = CardInstance(
            object_id="fixture:island-gy",
            ref="island-gy",
            oracle_id=land_record.oracle_id,
            printed_name=land_record.name,
            owner="A",
            controller="A",
            zone="graveyard",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[land.object_id] = land
        engine.state.players["A"].zones["graveyard"].append(land.object_id)
        land_spec = live_card_flashback_variable_spec(
            engine, "A", land, grant_id="past-in-flames:island"
        )
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(land_spec, {})


class CrossRule7021bInteractionTests(unittest.TestCase):
    def test_variable_echo_and_split_flashback_reevaluate_independently(self):
        echo_cost = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        assert echo_cost is not None
        fb_spec = split_card_flashback_variable_spec(
            grant_id="past-in-flames:fire-ice",
            face_costs={"Fire": "{1}{R}", "Ice": "{1}{U}"},
        )
        shared_state = {"life": 14, "chosen_face": "Fire"}
        self.assertEqual(
            "Echo {14}",
            reevaluate_variable_echo_instance(
                echo_cost, shared_state, grant_id="hellion", evaluator=lambda s: s["life"]
            ),
        )
        self.assertEqual(
            "Flashback {1}{R}",
            reevaluate_granted_flashback(fb_spec, shared_state)["keyword_text"],
        )

        shared_state["life"] = 6
        shared_state["chosen_face"] = "Ice"
        self.assertEqual(
            "Echo {6}",
            reevaluate_variable_echo_instance(
                echo_cost, shared_state, grant_id="hellion", evaluator=lambda s: s["life"]
            ),
        )
        self.assertEqual(
            "Flashback {1}{U}",
            reevaluate_granted_flashback(fb_spec, shared_state)["keyword_text"],
        )


if __name__ == "__main__":
    unittest.main()
