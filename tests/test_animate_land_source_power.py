"""Focused tests for neutral combat land animation using source power."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.animate_land_source_power_templates import (
    animate_land_source_power_body,
    animate_land_source_power_template,
    animate_land_source_power_trigger_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules import animate_land_source_power as owner
from quorune.rules.capabilities import load_default_capability_registry


TARGET_ORACLE_ID = "28fcf855-6372-4d6b-b3fd-76f85247f309"
SAMPLE_CARD_NAME = "Obuun, Mul Daya Ancestor"
EXACT_LINE = (
    "At the beginning of combat on your turn, up to one target land you control "
    "becomes an X/X Elemental creature with trample and haste until end of turn, "
    "where X is Obuun's power. It's still a land."
)
EXACT_BODY = (
    "up to one target land you control becomes an X/X Elemental creature with "
    "trample and haste until end of turn, where X is Obuun's power. It's still a land."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "test:animate-land-source-power",
        "oracle_id": "00000000-0000-0000-0000-000000000001",
        "ability_id": "trigger:front:n1",
        "event": owner.EVENT,
        "active_zone": owner.ACTIVE_ZONE,
        "event_condition": owner.combat_begin_condition(),
        "effects": (
            owner.animate_land_source_power_effect(
                creature_subtypes=("Elemental",),
                keywords=("Trample", "Haste"),
            ),
        ),
        "handlers": (),
        "target_schema": owner.animate_land_source_power_target_schema(up_to=1),
        "cost_schema": None,
        "trigger_limit": None,
        "coverage": owner.CORE_MECHANICS,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _runtime_source(card, *, stack_ref: str = "S-ANIM-1") -> dict[str, object]:
    return ResolutionEffectSource(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        stack_ref=stack_ref,
    ).to_dict()


class AnimateLandSourcePowerUnitTests(unittest.TestCase):
    def test_template_compilation_generalization_and_negative_wordings_animate_land_source_power(self) -> None:
        # Exact canonical phrasing with CR 201.5c shortened source name
        compiled = animate_land_source_power_template(
            EXACT_LINE,
            card_name=SAMPLE_CARD_NAME,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(target_schema, owner.animate_land_source_power_target_schema(up_to=1))
        self.assertEqual(mechanics, owner.CORE_MECHANICS)
        self.assertEqual(
            effects,
            (
                owner.animate_land_source_power_effect(
                    creature_subtypes=("Elemental",),
                    keywords=("Trample", "Haste"),
                    up_to=1,
                    retain_creature_subtypes=False,
                ),
            ),
        )
        caps = owner.animate_land_source_power_node_capabilities(effects, target_schema, mechanics)
        self.assertIn("continuous.resolution.fixed_characteristics_until_end_of_turn", caps)
        self.assertIn("quantity_expression.scalar_effect_amount", caps)
        self.assertIn("target.revalidate_resolution", caps)
        self.assertIn("trigger.placement.apnap", caps)
        self.assertIn("combat.damage.assignment.trample", caps)
        self.assertIn("combat.attack.haste", caps)
        self.assertIn("activation.tap_untap_cost.haste", caps)

        # Full card name and curly apostrophes
        curly = EXACT_LINE.replace("Obuun's", "Obuun, Mul Daya Ancestor\u2019s").replace("It's", "It\u2019s")
        self.assertEqual(
            animate_land_source_power_template(curly, card_name=SAMPLE_CARD_NAME, source_is_permanent=True),
            compiled,
        )

        # Self-reference without card_name
        self_ref_line = (
            "At the beginning of combat on your turn, up to one target land you control "
            "becomes an X/X Elemental creature with trample and haste until end of turn, "
            "where X is this creature's power. It's still a land."
        )
        self.assertEqual(
            animate_land_source_power_template(self_ref_line, source_is_permanent=True),
            compiled,
        )

        # Generalized: 0 keywords, 1 keyword, 3 keywords (Oxford comma), multi-word subtype
        variants = (
            (
                "At the beginning of combat on your turn, up to one target land you control "
                "becomes a X/X Plant Elemental creature until end of turn, "
                "where X is this creature's power. It's still a land.",
                ("Plant", "Elemental"),
                (),
            ),
            (
                "At the beginning of combat on your turn, up to one target land you control "
                "becomes an X/X Treefolk Shaman creature with haste until end of turn, "
                "where X is this permanent's power. It's still a land.",
                ("Treefolk", "Shaman"),
                ("Haste",),
            ),
            (
                "At the beginning of combat on your turn, up to one target land you control "
                "becomes an X/X Bird creature with flying, vigilance, and haste until end of turn, "
                "where X is this land's power. It's still a land.",
                ("Bird",),
                ("Flying", "Vigilance", "Haste"),
            ),
        )
        for text, expected_subtypes, expected_keywords in variants:
            with self.subTest(subtypes=expected_subtypes, keywords=expected_keywords):
                result = animate_land_source_power_template(text, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(
                    result[1],
                    (
                        owner.animate_land_source_power_effect(
                            creature_subtypes=expected_subtypes,
                            keywords=expected_keywords,
                        ),
                    ),
                )

        # Trigger binding adapter accepts exact beginning-of-combat binding and rejects mismatches
        binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            event_condition=owner.combat_begin_condition(),
            body=EXACT_BODY,
        )
        adapted = animate_land_source_power_trigger_template(
            binding, EXACT_BODY, card_name=SAMPLE_CARD_NAME,
        )
        self.assertEqual(adapted, (compiled, True))

        bad_bindings = (
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone=owner.ACTIVE_ZONE,
                event_condition=owner.combat_begin_condition(),
                body=EXACT_BODY,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=owner.EVENT),
                active_zone="graveyard",
                event_condition=owner.combat_begin_condition(),
                body=EXACT_BODY,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=owner.EVENT),
                active_zone=owner.ACTIVE_ZONE,
                event_condition={"all": [{"field": "step", "op": "eq", "value": "upkeep"}]},
                body=EXACT_BODY,
            ),
        )
        for bad in bad_bindings:
            with self.subTest(bad_binding=bad):
                self.assertIsNone(
                    animate_land_source_power_trigger_template(bad, EXACT_BODY, card_name=SAMPLE_CARD_NAME)
                )

        # Non-permanent source fails closed
        self.assertIsNone(
            animate_land_source_power_template(EXACT_LINE, card_name=SAMPLE_CARD_NAME, source_is_permanent=False)
        )
        # Wrong card name fails closed
        self.assertIsNone(
            animate_land_source_power_template(EXACT_LINE, card_name="Grizzly Bears", source_is_permanent=True)
        )
        # Body without card_name fails closed for named self reference
        self.assertIsNone(animate_land_source_power_body(EXACT_BODY, card_name=None))

        # Negative nearby wording must all fail closed
        bad_lines = (
            "",
            # Missing "It's still a land."
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power.",
            # Wrong P/T
            "At the beginning of combat on your turn, up to one target land you control becomes an X/2 Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes a 2/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            # Wrong stat (toughness / mana value)
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's toughness. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's mana value. It's still a land.",
            # Altered target domain
            "At the beginning of combat on your turn, target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to two target lands you control become X/X Elemental creatures with trample and haste until end of turn, where X is this creature's power. They're still lands.",
            "At the beginning of combat on your turn, up to one target land an opponent controls becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target noncreature land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target creature you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            # Altered duration / timing / turn controller
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until your next turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste, where X is this creature's power. It's still a land.",
            "At the beginning of your upkeep, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on an opponent's turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land.",
            # Invalid / duplicate keywords or missing Oxford comma on 3-list
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with superhaste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with haste and haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with flying, trample and haste until end of turn, where X is this creature's power. It's still a land.",
            # Invalid / duplicate subtype
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Blorf creature with haste until end of turn, where X is this creature's power. It's still a land.",
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental Elemental creature with haste until end of turn, where X is this creature's power. It's still a land.",
            # Trailing extra sentence
            "At the beginning of combat on your turn, up to one target land you control becomes an X/X Elemental creature with trample and haste until end of turn, where X is this creature's power. It's still a land. Draw a card.",
        )
        for bad in bad_lines:
            with self.subTest(bad_line=bad):
                self.assertIsNone(
                    animate_land_source_power_template(
                        bad, card_name=SAMPLE_CARD_NAME, source_is_permanent=True,
                    )
                )

    def test_spec_effect_program_and_clamp_invariants(self) -> None:
        # Clamping
        self.assertEqual(owner.clamped_animation_power(5), 5)
        self.assertEqual(owner.clamped_animation_power(0), 0)
        self.assertEqual(owner.clamped_animation_power(-3), 0)
        for bad_val in (True, 1.5, "3", None):
            with self.assertRaises(ValueError):
                owner.clamped_animation_power(bad_val)  # type: ignore[arg-type]

        # Invalid specs fail closed
        for kwargs in (
            {"creature_subtypes": ()},
            {"creature_subtypes": ("elemental",)},
            {"creature_subtypes": ("Elemental", "Elemental")},
            {"creature_subtypes": ("Blorf",)},
            {"keywords": ("Superhaste",)},
            {"keywords": ("Haste", "Haste")},
            {"keywords": ("Flying", "Trample", "Haste", "Vigilance")},
            {"up_to": 2},
            {"up_to": True},
            {"retain_types": False},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                owner.AnimateLandSourcePowerSpec(**kwargs)  # type: ignore[arg-type]

        # Valid program returns exact deps; altered program fails closed
        program = _make_program()
        self.assertTrue(owner.is_animate_land_source_power_program(program))
        deps = owner.animate_land_source_power_runtime_dependencies(program)
        self.assertIn("combat.damage.assignment.trample", deps)
        self.assertIn("combat.attack.haste", deps)

        for bad_override in (
            {"event": "permanent.enter"},
            {"active_zone": "hand"},
            {"cost_schema": {"text": "{1}"}},
            {"trigger_limit": 1},
            {"event_condition": {"all": [{"field": "step", "op": "eq", "value": "end"}]}},
            {"target_schema": {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["land"], "controller_relation": "opponent", "up_to": 1}},
        ):
            with self.subTest(bad_override=bad_override), self.assertRaises(ValueError):
                owner.animate_land_source_power_runtime_dependencies(_make_program(**bad_override))

    def test_active_db_oracle_text_matches_when_present(self) -> None:
        db_path = _active_card_db_path()
        if not db_path.is_file():
            self.skipTest(f"Card DB unavailable: {db_path}")
        db = CardDatabase(db_path)
        try:
            try:
                record = db.by_oracle_id(TARGET_ORACLE_ID)
            except KeyError:
                self.skipTest(f"Oracle {TARGET_ORACLE_ID} absent from compact DB {db_path.name}")
            first_line = record.oracle_text.splitlines()[0]
            compiled = animate_land_source_power_template(
                first_line,
                card_name=record.name,
                source_is_permanent=True,
            )
            self.assertIsNotNone(compiled, f"Failed to compile: {first_line!r}")
            self.assertEqual(compiled[0], owner.TEMPLATE)
            self.assertEqual(
                compiled[1],
                (
                    owner.animate_land_source_power_effect(
                        creature_subtypes=("Elemental",),
                        keywords=("Trample", "Haste"),
                    ),
                ),
            )
        finally:
            db.close()

    def test_reused_capabilities_are_trusted_when_registry_available(self) -> None:
        registry = load_default_capability_registry()
        spec = owner.AnimateLandSourcePowerSpec(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        closure = registry.closure(spec.capability_dependencies(), profile="traditional")
        self.assertTrue(closure.trusted, closure.blockers)
        for profile in ("commander_duel", "commander_review"):
            prof_closure = registry.closure(spec.capability_dependencies(), profile=profile)
            self.assertTrue(prof_closure.trusted, prof_closure.blockers)


class AnimateLandSourcePowerEngineTests(InheritedNativeFixture, unittest.TestCase):
    def _add_layer7c_pt_mod(
        self, engine, card, power_delta: int, toughness_delta: int, *, stack_ref: str = "S-MOD",
    ) -> None:
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(
                object_id=card.object_id,
                logical_object_id=card.logical_object_id,
                stack_ref=stack_ref,
            ),
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(
                ContinuousOperation("modify_power_toughness", [power_delta, toughness_delta]),
            ),
        )

    def _effective_types_and_keywords(self, engine, card):
        data = engine._effective_card_data(card)
        types, subtypes, supertypes = engine._type_parts(str(data.get("type_line") or ""))
        keywords = {str(k).casefold() for k in data.get("keywords", ())}
        return types, subtypes, supertypes, keywords

    def test_zero_targets_chosen_is_clean_noop(self) -> None:
        game = self.session(80508001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-noop")
        land = self.add(game.engine, "Plains", seat="A", ref="land-noop")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        before_ce = len(game.state.continuous_effects)

        unresolved = owner.animate_land_source_power_effect(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        item = SimpleNamespace(ref="S-NOOP", targets=(), context={})
        bound = owner.bind_animate_land_source_power(game.engine, item, unresolved)
        self.assertIsNone(bound["card"])

        result = owner.apply_animate_land_source_power(
            game.engine,
            {**bound, "_runtime_source": _runtime_source(source, stack_ref="S-NOOP"), "reason": "test"},
            actor="A",
            reason="test",
        )
        self.assertEqual(result, [])
        self.assertEqual(len(game.state.continuous_effects), before_ce)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        types, subtypes, _, keywords = self._effective_types_and_keywords(game.engine, land)
        self.assertIn("land", types)
        self.assertNotIn("creature", types)
        self.assertNotIn("elemental", subtypes)
        self.assertNotIn("trample", keywords)
        self.assertNotIn("haste", keywords)

    def test_animates_land_until_eot_and_retains_land_type_and_subtype(self) -> None:
        game = self.session(80508002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-anim")
        self._add_layer7c_pt_mod(game.engine, source, 1, 1)  # 2/2 -> 3/3
        land = self.add(game.engine, "Plains", seat="A", ref="land-plains")
        # Give the land a prior creature subtype to verify CR 205.1a/b replacement of creature subtype
        # while retaining Land card type and Plains land subtype.
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource(
                object_id=source.object_id,
                logical_object_id=source.logical_object_id,
                stack_ref="S-PRIOR-TYPE",
            ),
            targets=(land,),
            layer=Layer.TYPE,
            sublayer="4",
            operations=(
                ContinuousOperation("add_types", ("Creature",), field="card_types"),
                ContinuousOperation("add_types", ("Elf",), field="subtypes"),
            ),
        )
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        effect = owner.animate_land_source_power_effect(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        bound = {
            **effect,
            "card": land.ref,
            "_runtime_source": _runtime_source(source, stack_ref="S-ANIM-2"),
            "reason": "test",
        }
        result = owner.apply_animate_land_source_power(
            game.engine, bound, actor="A", reason="test",
        )
        self.assertEqual(result, [land.ref])
        self.assertNotEqual(authoritative_state_hash(game.state), before_hash)

        types, subtypes, _, keywords = self._effective_types_and_keywords(game.engine, land)
        self.assertIn("land", types)
        self.assertIn("creature", types)
        self.assertIn("plains", subtypes)
        self.assertIn("elemental", subtypes)
        self.assertNotIn("elf", subtypes)
        self.assertIn("trample", keywords)
        self.assertIn("haste", keywords)
        self.assertEqual(game.engine._numeric_stat(land.object_id, "power"), 3)
        self.assertEqual(game.engine._numeric_stat(land.object_id, "toughness"), 3)

        # Expire EOT continuous effects (canonical cleanup step owner)
        expired = expire_end_of_turn_continuous_effects(game.state)
        self.assertGreater(expired, 0)
        types_after, subtypes_after, _, keywords_after = self._effective_types_and_keywords(game.engine, land)
        self.assertIn("land", types_after)
        self.assertNotIn("creature", types_after)
        self.assertIn("plains", subtypes_after)
        self.assertNotIn("elemental", subtypes_after)
        self.assertNotIn("trample", keywords_after)
        self.assertNotIn("haste", keywords_after)

    def test_layer7_buffs_and_negative_power_clamped_to_zero(self) -> None:
        game = self.session(80508003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-buff")
        land_buff = self.add(game.engine, "Plains", seat="A", ref="land-buff")
        land_neg = self.add(game.engine, "Plains", seat="A", ref="land-neg")
        self._add_layer7c_pt_mod(game.engine, source, 4, 0)  # 2/2 -> 6/2
        self.checkpoint(game)

        effect = owner.animate_land_source_power_effect(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        res_buff = owner.apply_animate_land_source_power(
            game.engine,
            {**effect, "card": land_buff.ref, "_runtime_source": _runtime_source(source, stack_ref="S-BUFF")},
            actor="A",
            reason="test",
        )
        self.assertEqual(res_buff, [land_buff.ref])
        self.assertEqual(game.engine._numeric_stat(land_buff.object_id, "power"), 6)
        self.assertEqual(game.engine._numeric_stat(land_buff.object_id, "toughness"), 6)

        # Debuff source to negative effective power: 6 - 9 = -3 -> clamped to 0/0 (CR 107.1b)
        self._add_layer7c_pt_mod(game.engine, source, -9, 0)
        self.assertEqual(game.engine._numeric_stat(source.object_id, "power"), -3)
        res_neg = owner.apply_animate_land_source_power(
            game.engine,
            {**effect, "card": land_neg.ref, "_runtime_source": _runtime_source(source, stack_ref="S-NEG")},
            actor="A",
            reason="test",
        )
        self.assertEqual(res_neg, [land_neg.ref])
        self.assertEqual(game.engine._numeric_stat(land_neg.object_id, "power"), 0)
        self.assertEqual(game.engine._numeric_stat(land_neg.object_id, "toughness"), 0)

    def test_source_leaves_before_resolution_uses_lki_power(self) -> None:
        game = self.session(80508004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-lki")
        land = self.add(game.engine, "Plains", seat="A", ref="land-lki")
        self._add_layer7c_pt_mod(game.engine, source, 4, 2)  # 2/2 -> 6/4
        self.checkpoint(game)

        src_oid = source.object_id
        src_lid = source.logical_object_id
        program = _make_program()
        captured = owner.capture_animate_land_source_lki(game.engine, source, program)
        self.assertIn(owner.LKI_CONTEXT_FIELD, captured)
        self.assertIsNone(captured[owner.LKI_CONTEXT_FIELD]["departure_power"])

        stack_item = StackItem(
            stack_id="S-LKI-1",
            ref="S-LKI-1",
            kind="triggered_ability",
            controller="A",
            source_object_id=src_oid,
            label="combat animate",
            semantic_key=program.key,
            targets=[land.ref],
            context=dict(captured),
        )
        game.state.stack.append(stack_item)

        # Pin LKI right as source leaves the battlefield (CR 608.2h)
        owner.pin_animate_land_source_departures(game.engine, (source,))
        game.engine.move_card(source.object_id, "graveyard", reason="destroyed before resolution")
        self.assertEqual(stack_item.context[owner.LKI_CONTEXT_FIELD]["departure_power"], 6)

        effect = owner.animate_land_source_power_effect(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        bound = {
            **effect,
            "card": land.ref,
            "_runtime_source": ResolutionEffectSource(
                object_id=src_oid,
                logical_object_id=src_lid,
                stack_ref="S-LKI-1",
            ).to_dict(),
        }
        result = owner.apply_animate_land_source_power(
            game.engine, bound, actor="A", reason="test",
        )
        self.assertEqual(result, [land.ref])
        self.assertEqual(game.engine._numeric_stat(land.object_id, "power"), 6)
        self.assertEqual(game.engine._numeric_stat(land.object_id, "toughness"), 6)

        # Without pinned LKI, departed source fails closed
        game.state.stack.pop()
        with self.assertRaises(GameRuleError):
            owner.resolve_animate_land_source_power_value(
                game.engine,
                source_object_id=src_oid,
                source_logical_object_id=src_lid,
                item=SimpleNamespace(context={}),
            )

    def test_opponent_land_illegal_target_and_rollback_and_replay(self) -> None:
        game = self.session(80508005)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-opp")
        opp_land = self.add(game.engine, "Plains", seat="B", ref="land-opp")
        non_land = self.add(game.engine, "Grizzly Bears", seat="A", ref="bear-not-land")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        before_ce = len(game.state.continuous_effects)

        effect = owner.animate_land_source_power_effect(
            creature_subtypes=("Elemental",),
            keywords=("Trample", "Haste"),
        )
        # Opponent's land is rejected cleanly as a no-op (CR 608.2b)
        res_opp = owner.apply_animate_land_source_power(
            game.engine,
            {**effect, "card": opp_land.ref, "_runtime_source": _runtime_source(source, stack_ref="S-OPP")},
            actor="A",
            reason="test",
        )
        self.assertEqual(res_opp, [])
        self.assertEqual(len(game.state.continuous_effects), before_ce)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Non-land permanent fizzles cleanly
        res_nonland = owner.apply_animate_land_source_power(
            game.engine,
            {**effect, "card": non_land.ref, "_runtime_source": _runtime_source(source, stack_ref="S-NONLAND")},
            actor="A",
            reason="test",
        )
        self.assertEqual(res_nonland, [])
        self.assertEqual(len(game.state.continuous_effects), before_ce)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Malformed payload fails closed without mutating authoritative state
        with self.assertRaises(GameRuleError):
            owner.apply_animate_land_source_power(
                game.engine,
                {**effect, owner.FIELD: 999, "card": opp_land.ref, "_runtime_source": _runtime_source(source)},
                actor="A",
                reason="test",
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Replay(load=True) preserves authoritative hash on the checkpointed game
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
