"""Rules B4-w9 wiring tests for variable Echo and granted variable Flashback.

Covers:
- ``quorune.compiler.keyword_nodes.keyword_node_plans`` preserving comma-clause
  variable Echo lines intact with full source spans and routing them through
  ``fixed_mana_echo_node``.
- ``quorune.rules.echo_capability_shapes.variable_echo_node_capabilities`` and
  ``variable_echo_runtime_dependencies`` closing the
  ``trigger.keyword.echo.variable_cost`` shape and rejecting mutations.
- ``quorune.rules.casting.flashback_grants`` wiring
  ``live_card_flashback_variable_spec`` and ``validate_granted_flashback_quote``
  from ``quorune.flashback`` across live offers, split-card faces,
  ``{X}`` spells, incarnation changes, and tampered quotes.
"""

from __future__ import annotations

import copy
import json
import unittest
from types import SimpleNamespace

from common import DB_PATH, ROOT, load_fixture_decks, make_rules_fixture_session
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.echo_nodes import (
    VARIABLE_ECHO_CAPABILITY,
    VARIABLE_ECHO_TEMPLATE,
    fixed_mana_echo_node,
    parse_variable_echo_cost,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_nodes import keyword_node_plans
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.echo import (
    compile_discard_echo,
    compile_fixed_mana_echo,
    echo_upkeep_condition,
)
from quorune.flashback import (
    FlashbackError,
    GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID,
    validate_granted_flashback_quote,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.face_queries import prospective_cast_card
from quorune.rules.casting.flashback_grants import (
    GRANTED_FLASHBACK_OPTION_FIELD,
    GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD,
    granted_flashback_base_options,
    granted_flashback_variable_spec_for_card,
    validate_flashback_commit,
    validate_granted_flashback_live_quote,
)
from quorune.rules.echo_capability_shapes import (
    variable_echo_node_capabilities,
    variable_echo_runtime_dependencies,
)
from quorune.rules.target_graveyard_flashback import GRAVEYARD_FLASHBACK_STATS_FIELD
from quorune.temporary_graveyard_escape import ResolvedGraveyardEscape


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def _b4w9_echo_record(text: str, suffix: int) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-9009-{suffix:012d}",
        name=f"B4w9 Echo Fixture {suffix}",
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


def _b4w9_registry_with_variable_echo_trusted() -> CapabilityRegistry:
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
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
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
    return registry


def _b4w9_program(
    *,
    effects,
    template_id=VARIABLE_ECHO_TEMPLATE,
    event="step.begin",
    active_zone="battlefield",
    event_condition=None,
    target_schema=None,
    cost_schema=None,
    handlers=(),
    coverage=("echo", "intervening_condition"),
):
    return SimpleNamespace(
        provenance={"template_id": template_id},
        effects=tuple(effects),
        event=event,
        active_zone=active_zone,
        event_condition=echo_upkeep_condition() if event_condition is None else event_condition,
        target_schema=target_schema,
        cost_schema=cost_schema,
        handlers=tuple(handlers),
        coverage=tuple(coverage),
    )


def _b4w9_attach_grant(engine, seat: str, card: CardInstance, *, stack_ref: str = "stack:b4w9-grant") -> None:
    grant = ResolvedGraveyardEscape(
        source=ResolutionEffectSource(
            stack_ref=stack_ref,
            object_id="fixture:b4w9-source",
            logical_object_id="logical:b4w9-source",
        ),
        target=ContinuousObjectIdentity(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
        ),
        program_key="test:b4w9-snapcaster",
        turn_sequence=engine.state.turn_sequence,
    )
    engine.state.players[seat].stats.setdefault(GRAVEYARD_FLASHBACK_STATS_FIELD, []).append(
        grant.to_dict()
    )


def _b4w9_add_graveyard_card(engine, db: CardDatabase, name: str, *, ref: str, seat: str = "A") -> CardInstance:
    record = db.lookup(name)
    card = CardInstance(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="graveyard",
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["graveyard"].append(card.object_id)
    return card


class B4w9EchoKeywordPlanAndShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.trusted_registry = _b4w9_registry_with_variable_echo_trusted()

    def test_b4w9_keyword_node_plans_preserves_comma_clause_variable_echo(self):
        cases = (
            "Echo {X}, where X is your life total.",
            "Echo {1}{X}{X}, where X is the number of creatures you control.",
            "Echo—Pay X life, where X is the number of cards in your hand.",
        )
        for idx, line in enumerate(cases, start=1):
            with self.subTest(line=line):
                span = SourceSpan(start=0, end=len(line), line=1)
                plans = keyword_node_plans(
                    node_id=f"b4w9-n{idx}",
                    line=line,
                    material_line=line,
                    span=span,
                    mechanics=("echo",),
                )
                self.assertEqual(1, len(plans))
                plan = plans[0]
                self.assertEqual(f"b4w9-n{idx}:echo", plan.node_id)
                self.assertEqual(line, plan.line)
                self.assertEqual(line, plan.material_line)
                self.assertEqual(span, plan.span)
                self.assertEqual(("echo",), plan.mechanics)

                residuals = []
                node = fixed_mana_echo_node(
                    node_id=plan.node_id,
                    line=plan.line,
                    material_line=plan.material_line,
                    span=plan.span,
                    mechanics=plan.mechanics,
                    capability_registry=self.trusted_registry,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                assert node is not None
                self.assertEqual([], residuals)
                self.assertTrue(node.lowerable)
                self.assertTrue(node.exact)
                self.assertEqual(VARIABLE_ECHO_TEMPLATE, node.template_id)
                self.assertEqual(
                    (VARIABLE_ECHO_CAPABILITY,),
                    variable_echo_node_capabilities(
                        effects=node.effects,
                        event_condition=node.event_condition,
                        target_schema=node.target_schema,
                        mechanic_ids=node.mechanics,
                    ),
                )

    def test_b4w9_keyword_node_plans_keeps_non_variable_echo_residual_split_semantics(self):
        unbounded = "Echo {X}"
        span = SourceSpan(start=0, end=len(unbounded), line=1)
        plans = keyword_node_plans(
            node_id="b4w9-unbounded",
            line=unbounded,
            material_line=unbounded,
            span=span,
            mechanics=("echo",),
        )
        self.assertEqual(1, len(plans))
        self.assertEqual(unbounded, plans[0].material_line)
        residuals = []
        node = fixed_mana_echo_node(
            node_id=plans[0].node_id,
            line=plans[0].line,
            material_line=plans[0].material_line,
            span=plans[0].span,
            mechanics=plans[0].mechanics,
            capability_registry=self.trusted_registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertEqual("unsupported_echo_cost", residuals[0].kind)

        # Em-dash variable Echo also compiles cleanly through compile_oracle_card.
        ir = compile_oracle_card(
            _b4w9_echo_record("Echo—Pay X life, where X is your life total.", 10),
            capability_registry=self.trusted_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status)
        self.assertFalse(ir.material_residuals)
        compiled_node = next(n for f in ir.faces for n in f.nodes if n.mechanics == ("echo",))
        self.assertEqual(VARIABLE_ECHO_TEMPLATE, compiled_node.template_id)
        self.assertEqual(
            (VARIABLE_ECHO_CAPABILITY,),
            variable_echo_node_capabilities(
                effects=compiled_node.effects,
                event_condition=compiled_node.event_condition,
                target_schema=compiled_node.target_schema,
                mechanic_ids=compiled_node.mechanics,
            ),
        )

    def test_b4w9_variable_echo_shape_rejects_fixed_discard_and_mutated_effects(self):
        mana_spec = parse_variable_echo_cost("Echo {1}{X}, where X is your life total.")
        assert mana_spec is not None
        valid_mana_effect = mana_spec.effect_descriptor()

        life_spec = parse_variable_echo_cost("Echo—Pay X life, where X is your life total.")
        assert life_spec is not None
        valid_life_effect = life_spec.effect_descriptor()

        self.assertEqual(
            (VARIABLE_ECHO_CAPABILITY,),
            variable_echo_node_capabilities(
                effects=(valid_mana_effect,),
                event_condition=echo_upkeep_condition(),
                target_schema=None,
                mechanic_ids=("echo",),
            ),
        )
        self.assertEqual(
            (VARIABLE_ECHO_CAPABILITY,),
            variable_echo_node_capabilities(
                effects=(valid_life_effect,),
                event_condition=echo_upkeep_condition(),
                target_schema=None,
                mechanic_ids=("Echo",),
            ),
        )

        # Fixed mana and discard Echo must not match variable Echo shape.
        fixed_spec = compile_fixed_mana_echo("Echo {2}{R}")
        assert fixed_spec is not None
        discard_effect = compile_discard_echo("Echo—Discard a card.")
        assert discard_effect is not None
        for other_effect in (fixed_spec.effect_descriptor(), discard_effect):
            self.assertEqual(
                (),
                variable_echo_node_capabilities(
                    effects=(other_effect,),
                    event_condition=echo_upkeep_condition(),
                    target_schema=None,
                    mechanic_ids=("echo",),
                ),
            )

        mutated_effects = (
            {**valid_mana_effect, "extra": 1},
            {k: v for k, v in valid_mana_effect.items() if k != "variable_binding"},
            {**valid_mana_effect, "schema_version": True},
            {**valid_mana_effect, "schema_version": 2},
            {**valid_mana_effect, "op": "other"},
            {**valid_mana_effect, "player": "$opponent"},
            {**valid_mana_effect, "source": "$target.0"},
            {**valid_mana_effect, "variable_cost": False},
            {**valid_mana_effect, "x_multiplier": 2},
            {**valid_mana_effect, "x_multiplier": True},
            {**valid_mana_effect, "cost_template": "{W/U}"},
            {**valid_mana_effect, "cost_template": "{1}{R}"},
            {**valid_mana_effect, "cost_kind": "life"},
            {**valid_mana_effect, "variable_binding": "1 or 2"},
            {**valid_mana_effect, "cost_kind": "mana", "cost_template": "Pay X life"},
        )
        for bad in mutated_effects:
            with self.subTest(bad=bad):
                self.assertEqual(
                    (),
                    variable_echo_node_capabilities(
                        effects=(bad,),
                        event_condition=echo_upkeep_condition(),
                        target_schema=None,
                        mechanic_ids=("echo",),
                    ),
                )

        # Wrong condition, target schema, or mechanic ids.
        self.assertEqual(
            (),
            variable_echo_node_capabilities(
                effects=(valid_mana_effect,),
                event_condition={"field": "step", "op": "eq", "value": "upkeep"},
                target_schema=None,
                mechanic_ids=("echo",),
            ),
        )
        self.assertEqual(
            (),
            variable_echo_node_capabilities(
                effects=(valid_mana_effect,),
                event_condition=echo_upkeep_condition(),
                target_schema={"count": 1},
                mechanic_ids=("echo",),
            ),
        )
        self.assertEqual(
            (),
            variable_echo_node_capabilities(
                effects=(valid_mana_effect,),
                event_condition=echo_upkeep_condition(),
                target_schema=None,
                mechanic_ids=("flying",),
            ),
        )

    def test_b4w9_variable_echo_runtime_dependencies_fail_closed(self):
        mana_spec = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        assert mana_spec is not None
        valid_effect = mana_spec.effect_descriptor()

        good_program = _b4w9_program(effects=(valid_effect,))
        self.assertEqual(
            (VARIABLE_ECHO_CAPABILITY,),
            variable_echo_runtime_dependencies(good_program),
        )

        # Non-variable fixed Echo program returns empty tuple.
        fixed_spec = compile_fixed_mana_echo("Echo {1}{R}")
        assert fixed_spec is not None
        fixed_program = _b4w9_program(
            effects=(fixed_spec.effect_descriptor(),),
            template_id="fixed-mana-echo-v1",
        )
        self.assertEqual((), variable_echo_runtime_dependencies(fixed_program))

        # Incomplete/mutated variable Echo programs raise ValueError.
        bad_programs = (
            _b4w9_program(effects=(valid_effect,), template_id="fixed-mana-echo-v1"),
            _b4w9_program(effects=(valid_effect,), event="step.end"),
            _b4w9_program(effects=(valid_effect,), active_zone="graveyard"),
            _b4w9_program(effects=(valid_effect,), cost_schema={"mana": 1}),
            _b4w9_program(effects=(valid_effect,), handlers=({"id": "extra"},)),
            _b4w9_program(effects=(valid_effect,), coverage=("echo",)),
            _b4w9_program(effects=({**valid_effect, "variable_cost": False},)),
        )
        for bad in bad_programs:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    variable_echo_runtime_dependencies(bad)


class B4w9GrantedFlashbackWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_b4w9_granted_flashback_live_quote_and_commit_on_think_twice_and_x_spell(self):
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=70210901, players=2
        )
        engine = session.engine

        # Ordinary instant: Think Twice ({1}{U}).
        think = _b4w9_add_graveyard_card(engine, self.db, "Think Twice", ref="b4w9-think")
        _b4w9_attach_grant(engine, "A", think, stack_ref="stack:b4w9-think")
        printed, _ = engine._compiled_printed_cost_options("A", think, x_value=None, hint=False)
        options = granted_flashback_base_options(engine, "A", think, printed)
        self.assertEqual(1, len(options))
        opt = options[0]
        self.assertIn(GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD, opt)
        quote = opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
        self.assertEqual("{1}{U}", quote["cost_text"])
        self.assertEqual("zero", quote["x_value_policy"])
        self.assertEqual("graveyard", quote["source_zone"])
        self.assertEqual(
            quote,
            validate_granted_flashback_live_quote(engine, "A", think, opt),
        )
        validate_flashback_commit(
            engine, "A", think, opt, origin="graveyard", face=None, x_value=None
        )

        # Variable X spell: Vault Passage ({X}{W}).
        vault = _b4w9_add_graveyard_card(engine, self.db, "Vault Passage", ref="b4w9-vault")
        _b4w9_attach_grant(engine, "A", vault, stack_ref="stack:b4w9-vault")
        v_printed, _ = engine._compiled_printed_cost_options("A", vault, x_value=2, hint=False)
        v_options = granted_flashback_base_options(engine, "A", vault, v_printed)
        self.assertEqual(1, len(v_options))
        v_opt = v_options[0]
        v_quote = v_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
        self.assertEqual("{X}{W}", v_quote["cost_text"])
        self.assertEqual("announced", v_quote["x_value_policy"])
        self.assertEqual(["X"], v_quote["complex_symbols"])
        validate_flashback_commit(
            engine, "A", vault, v_opt, origin="graveyard", face=None, x_value=2
        )

    def test_b4w9_granted_flashback_split_card_and_tamper_rejection(self):
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=70210902, players=2
        )
        engine = session.engine

        split_card = _b4w9_add_graveyard_card(engine, self.db, "Fire // Ice", ref="b4w9-fire-ice")
        _b4w9_attach_grant(engine, "A", split_card, stack_ref="stack:b4w9-fire-ice")

        fire_view = prospective_cast_card(engine, split_card, "Fire")
        ice_view = prospective_cast_card(engine, split_card, "Ice")
        fire_printed, _ = engine._compiled_printed_cost_options("A", fire_view, x_value=None, hint=False)
        ice_printed, _ = engine._compiled_printed_cost_options("A", ice_view, x_value=None, hint=False)
        fire_opt = granted_flashback_base_options(engine, "A", fire_view, fire_printed)[0]
        ice_opt = granted_flashback_base_options(engine, "A", ice_view, ice_printed)[0]

        self.assertEqual("{1}{R}", fire_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]["cost_text"])
        self.assertEqual("{1}{U}", ice_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]["cost_text"])
        self.assertNotEqual(
            fire_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]["id"],
            ice_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]["id"],
        )

        # Valid commit for each chosen face.
        validate_flashback_commit(
            engine, "A", split_card, fire_opt, origin="graveyard", face="Fire", x_value=None
        )
        validate_flashback_commit(
            engine, "A", split_card, ice_opt, origin="graveyard", face="Ice", x_value=None
        )

        # Cross-face tampered variable quote must fail closed.
        tampered = copy.deepcopy(ice_opt)
        tampered[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD] = copy.deepcopy(
            fire_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
        )
        with self.assertRaisesRegex(FlashbackError, "changed before commit"):
            validate_flashback_commit(
                engine, "A", split_card, tampered, origin="graveyard", face="Ice", x_value=None
            )

        # Missing or malformed variable quote fails closed.
        with self.assertRaises(FlashbackError):
            validate_granted_flashback_live_quote(
                engine,
                "A",
                fire_view,
                {k: v for k, v in fire_opt.items() if k != GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD},
            )
        bad_zone = copy.deepcopy(fire_opt)
        bad_zone[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]["source_zone"] = "hand"
        with self.assertRaises(FlashbackError):
            validate_flashback_commit(
                engine, "A", split_card, bad_zone, origin="graveyard", face="Fire", x_value=None
            )
        bad_type = copy.deepcopy(fire_opt)
        bad_type[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD] = "not-a-mapping"
        with self.assertRaises(FlashbackError):
            validate_flashback_commit(
                engine, "A", split_card, bad_type, origin="graveyard", face="Fire", x_value=None
            )

        # Backwards compatibility: option carrying only granted_flashback_use still revalidates live.
        legacy_opt = {k: v for k, v in fire_opt.items() if k != GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD}
        self.assertIn(GRANTED_FLASHBACK_OPTION_FIELD, legacy_opt)
        validate_flashback_commit(
            engine, "A", split_card, legacy_opt, origin="graveyard", face="Fire", x_value=None
        )

        # Graveyard -> exile -> graveyard changes logical_object_id and invalidates both helpers.
        spec = granted_flashback_variable_spec_for_card(engine, "A", fire_view, face="Fire")
        engine.move_card(split_card.object_id, "exile", log=False)
        with self.assertRaises(FlashbackError):
            validate_granted_flashback_quote(
                spec, engine.state, fire_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
            )
        engine.move_card(split_card.object_id, "graveyard", log=False)
        with self.assertRaises(FlashbackError):
            validate_granted_flashback_quote(
                spec, engine.state, fire_opt[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
            )
        with self.assertRaises(ValueError):
            validate_flashback_commit(
                engine, "A", split_card, fire_opt, origin="graveyard", face="Fire", x_value=None
            )

    def test_b4w9_echo_and_granted_flashback_capabilities_compose_independently(self):
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=70210903, players=2
        )
        engine = session.engine

        cap_fragment = json.loads((ROOT / "scratch" / "B4w9_capabilities.json").read_text(encoding="utf-8"))
        cap_ids = {entry["id"] for entry in cap_fragment["capabilities"]}
        self.assertEqual(
            {VARIABLE_ECHO_CAPABILITY, GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID},
            cap_ids,
        )

        # Validate both capability fragments load cleanly into CapabilityRegistry.
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        raw["capabilities"].extend(cap_fragment["capabilities"])
        merged_registry = CapabilityRegistry(raw)
        merged_registry.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
        self.assertIsNotNone(merged_registry.capability(VARIABLE_ECHO_CAPABILITY))
        self.assertIsNotNone(merged_registry.capability(GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID))

        # Both subsystems operate independently against the same live engine session.
        line = "Echo {X}, where X is your life total."
        plans = keyword_node_plans(
            node_id="b4w9-compose",
            line=line,
            material_line=line,
            span=SourceSpan(start=0, end=len(line), line=1),
            mechanics=("echo",),
        )
        node = fixed_mana_echo_node(
            node_id=plans[0].node_id,
            line=plans[0].line,
            material_line=plans[0].material_line,
            span=plans[0].span,
            mechanics=plans[0].mechanics,
            capability_registry=merged_registry,
            capability_profile="commander_review",
            residuals=[],
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertTrue(node.exact)
        self.assertEqual(
            (VARIABLE_ECHO_CAPABILITY,),
            variable_echo_node_capabilities(
                effects=node.effects,
                event_condition=node.event_condition,
                target_schema=node.target_schema,
                mechanic_ids=node.mechanics,
            ),
        )

        think = _b4w9_add_graveyard_card(engine, self.db, "Think Twice", ref="b4w9-compose-think")
        _b4w9_attach_grant(engine, "A", think, stack_ref="stack:b4w9-compose-think")
        printed, _ = engine._compiled_printed_cost_options("A", think, x_value=None, hint=False)
        opt = granted_flashback_base_options(engine, "A", think, printed)[0]
        validate_flashback_commit(
            engine, "A", think, opt, origin="graveyard", face=None, x_value=None
        )


if __name__ == "__main__":
    unittest.main()
