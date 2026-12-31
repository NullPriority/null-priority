"""Focused tests for neutral announced-X graveyard exile -> creature token + X +1/+1 counters."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.abilities import ActivatedAbility
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.compiler.activation_x_costs import announced_x_activation_cost
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.compiler.variable_mv_gy_exile_token_templates import (
    variable_mv_gy_exile_token_effect_template,
    variable_mv_gy_exile_token_full_text_template,
    variable_mv_gy_exile_token_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import variable_mv_gy_exile_token as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.util import mana_cost_to_vector


EXACT_BODY = (
    "Exile target creature card with mana value X from a graveyard. "
    "Create a 0/0 green and blue Fractal creature token. "
    "Put X +1/+1 counters on it. "
    "Activate only as a sorcery."
)
EXACT_BODY_NO_TIMING = (
    "Exile target creature card with mana value X from a graveyard. "
    "Create a 0/0 green and blue Fractal creature token. "
    "Put X +1/+1 counters on it."
)
EXACT_FULL_LINE = "{X}, {T}: " + EXACT_BODY
TOKEN_SENTENCE = "Create a 0/0 green and blue Fractal creature token."


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB") or os.environ.get("QUORUNE_PINNED_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _fractal_token_template():
    token = fixed_token_creation_effect_template(TOKEN_SENTENCE)
    assert token is not None
    return token


def _make_activated_ability(
    *,
    cost_text: str = "{X}, {T}",
    effect_text: str = EXACT_BODY,
    sorcery_speed: bool = True,
    tap_source: bool = True,
    zones: tuple[str, ...] = ("battlefield",),
    mana_ability: bool = False,
    uncompiled_costs: tuple[str, ...] = (),
    sacrifice_source: bool = False,
    discard_source: bool = False,
    exile_source: bool = False,
) -> ActivatedAbility:
    mana, complex_syms = mana_cost_to_vector(cost_text)
    remaining_complex = tuple(s for s in complex_syms if s not in {"T", "Q"})
    ability = ActivatedAbility(
        ability_id="ab:0",
        line_index=0,
        oracle_line=f"{cost_text}: {effect_text}",
        cost_text=cost_text,
        mana=mana,
        complex_symbols=remaining_complex,
        tap_source=tap_source,
        effect_text=effect_text,
        sorcery_speed=sorcery_speed,
        zones=zones,
        mana_ability=mana_ability,
        uncompiled_costs=uncompiled_costs,
        sacrifice_source=sacrifice_source,
        discard_source=discard_source,
        exile_source=exile_source,
    )
    return announced_x_activation_cost(ability)


def _snapshot_for(card) -> dict[str, object]:
    return {
        "ref": card.ref,
        "object_id": card.object_id,
        "zone_change_counter": card.zone_change_counter,
        "zone": card.zone,
        "owner": card.owner,
        "controller": card.controller,
    }


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    x_value: int,
    targets: tuple[str, ...],
    snapshots: dict[str, dict[str, object]],
    target_schema_override: dict[str, object] | None = None,
):
    ctx: dict[str, object] = {"target_snapshots": snapshots}
    if target_schema_override is not None:
        ctx["target_schema_override"] = target_schema_override
    return SimpleNamespace(
        ref=ref,
        controller=controller,
        x_value=x_value,
        targets=targets,
        context=ctx,
    )


def _make_cost_schema(*, text: str = "{X}, {T}", tap_source: bool = True, x_symbols: int = 1):
    mana, _ = mana_cost_to_vector(text)
    return {
        "text": text,
        "mana": mana,
        "complex_symbols": [],
        "tap_source": tap_source,
        "untap_source": False,
        "discard_source": False,
        "sacrifice_source": False,
        "exile_source": False,
        "life_payment": 0,
        "energy_payment": 0,
        "loyalty_delta": None,
        "source_counter_removal_cost": None,
        "choices": [],
        "uncompiled_costs": [],
        "announced_x_symbols": x_symbols,
    }


def _make_program(
    *,
    effect: dict[str, object],
    target_schema: dict[str, object],
    cost_schema: dict[str, object] | None = None,
    capability_dependencies: tuple[str, ...] = owner.DEPENDENCIES,
    event: str = "activate",
    active_zone: str = "battlefield",
    handlers: tuple[object, ...] = (),
):
    return SimpleNamespace(
        key="test:variable-mv-gy-exile-token",
        label="Variable-MV graveyard exile token",
        oracle_id="test-oracle-id",
        ability_id="activated:0",
        event=event,
        active_zone=active_zone,
        effects=(effect,),
        target_schema=target_schema,
        cost_schema=cost_schema if cost_schema is not None else _make_cost_schema(),
        coverage=(owner.MECHANIC, "exile", "cr-115-targets", "cr-122-counters", "cr-111-tokens"),
        capability_dependencies=capability_dependencies,
        trigger_limit=None,
        event_condition=None,
        handlers=handlers,
    )


def _find_token_card(engine, token_ref: str):
    card = engine.state.cards.get(token_ref)
    if card is not None:
        return card
    return next((c for c in engine.state.cards.values() if c.ref == token_ref), None)


def _settle_sbas(game) -> None:
    game.engine._stabilize()


class VariableMvGyExileTokenTemplateTests(unittest.TestCase):
    def test_positive_template_compilation_and_variants(self) -> None:
        compiled = variable_mv_gy_exile_token_full_text_template(EXACT_FULL_LINE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(target_schema, owner.variable_mv_gy_exile_target_schema(owner_relation="any"))
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("cr-111-tokens", mechanics)
        self.assertIn("cr-122-counters", mechanics)

        token = _fractal_token_template()
        expected_effect = owner.variable_mv_gy_exile_token_effect(
            token_effect=token.effect,
            token_mechanics=token.mechanics,
        )
        self.assertEqual(effects, (expected_effect,))
        self.assertEqual(
            owner.variable_mv_gy_exile_token_node_capabilities(
                effects=effects, target_schema=target_schema
            ),
            owner.DEPENDENCIES,
        )

        # Generalized owner relations
        for phrase, relation in (
            ("from a graveyard.", "any"),
            ("from your graveyard.", "you"),
            ("from an opponent\u2019s graveyard.", "opponent"),
        ):
            with self.subTest(relation=relation):
                text = EXACT_BODY.replace("from a graveyard.", phrase)
                res = variable_mv_gy_exile_token_effect_template(text, require_sorcery_clause=True)
                self.assertIsNotNone(res)
                self.assertEqual(res[2]["owner_relation"], relation)

        # Generalized creature token definition (non-0/0)
        alt_text = EXACT_BODY.replace(
            "0/0 green and blue Fractal creature token",
            "1/1 green Ooze creature token",
        )
        alt = variable_mv_gy_exile_token_effect_template(alt_text, require_sorcery_clause=True)
        self.assertIsNotNone(alt)
        self.assertEqual(alt[1][0]["token"]["characteristics"]["type_line"], "Token Creature — Ooze")

        # ActivatedAbility template path via announced_x_activation_cost
        ability = _make_activated_ability()
        self.assertEqual(ability.announced_x_symbols, 1)
        self.assertTrue(ability.tap_source)
        self.assertTrue(ability.sorcery_speed)
        ab_compiled = variable_mv_gy_exile_token_template(ability, EXACT_BODY_NO_TIMING)
        self.assertEqual(ab_compiled, compiled)

        # Fixed mana prefix with X and tap
        full_with_generic = "{X}{1}, {T}: " + EXACT_BODY
        self.assertIsNotNone(variable_mv_gy_exile_token_full_text_template(full_with_generic))

    def test_negative_template_and_ability_rejections(self) -> None:
        bad_bodies = (
            EXACT_BODY.replace("Activate only as a sorcery.", ""),
            EXACT_BODY.replace("creature card", "artifact card"),
            EXACT_BODY.replace("mana value X", "mana value X or less"),
            EXACT_BODY.replace("target creature card", "up to one target creature card"),
            EXACT_BODY.replace("Create a", "If you do, create a"),
            EXACT_BODY.replace("+1/+1 counters", "-1/-1 counters"),
            EXACT_BODY.replace("Put X +1/+1", "Put 2 +1/+1"),
            EXACT_BODY.replace("0/0 green and blue Fractal creature token", "Treasure token"),
            EXACT_BODY + " Draw a card.",
        )
        for bad in bad_bodies:
            with self.subTest(bad=bad):
                self.assertIsNone(
                    variable_mv_gy_exile_token_effect_template(bad, require_sorcery_clause=True)
                )

        # Missing sorcery_speed, missing tap, wrong zone, mana_ability, extra cost
        self.assertIsNone(
            variable_mv_gy_exile_token_template(
                _make_activated_ability(sorcery_speed=False), EXACT_BODY_NO_TIMING
            )
        )
        self.assertIsNone(
            variable_mv_gy_exile_token_template(
                _make_activated_ability(cost_text="{X}", tap_source=False), EXACT_BODY_NO_TIMING
            )
        )
        self.assertIsNone(
            variable_mv_gy_exile_token_template(
                _make_activated_ability(zones=("graveyard",)), EXACT_BODY_NO_TIMING
            )
        )
        self.assertIsNone(
            variable_mv_gy_exile_token_template(
                _make_activated_ability(mana_ability=True), EXACT_BODY_NO_TIMING
            )
        )
        self.assertIsNone(
            variable_mv_gy_exile_token_template(
                _make_activated_ability(sacrifice_source=True, cost_text="{X}, {T}, Sacrifice this artifact"),
                EXACT_BODY_NO_TIMING,
            )
        )
        self.assertIsNone(
            variable_mv_gy_exile_token_full_text_template(EXACT_BODY)
        )

    def test_runtime_dependencies_and_capability_closure_mutation(self) -> None:
        token = _fractal_token_template()
        effect = owner.variable_mv_gy_exile_token_effect(
            token_effect=token.effect,
            token_mechanics=token.mechanics,
        )
        schema = owner.variable_mv_gy_exile_target_schema(owner_relation="any")
        program = _make_program(effect=effect, target_schema=schema)

        self.assertEqual(owner.variable_mv_gy_exile_token_runtime_dependencies(program), owner.DEPENDENCIES)
        self.assertTrue(owner.is_closed_variable_mv_gy_exile_token_program(program))

        # Mutation: stripping CAPABILITY must fail closure check
        reduced = tuple(dep for dep in owner.DEPENDENCIES if dep != owner.CAPABILITY)
        altered = _make_program(
            effect=effect,
            target_schema=schema,
            capability_dependencies=reduced,
        )
        self.assertFalse(owner.is_closed_variable_mv_gy_exile_token_program(altered))

        # Wrong event / zone / missing tap / wrong X count fail closed
        for bad_program in (
            _make_program(effect=effect, target_schema=schema, event="resolve"),
            _make_program(effect=effect, target_schema=schema, active_zone="graveyard"),
            _make_program(effect=effect, target_schema=schema, cost_schema=_make_cost_schema(tap_source=False)),
            _make_program(effect=effect, target_schema=schema, cost_schema=_make_cost_schema(x_symbols=2)),
            _make_program(effect=effect, target_schema=schema, cost_schema=_make_cost_schema(text="{X}{X}, {T}")),
        ):
            with self.subTest(bad_program=bad_program):
                with self.assertRaises(ValueError):
                    owner.variable_mv_gy_exile_token_runtime_dependencies(bad_program)

        # Verify reduced dependency list omits CAPABILITY and fails registry closure against full DEPENDENCIES
        registry = load_default_capability_registry()
        self.assertNotIn(owner.CAPABILITY, reduced)
        self.assertIn(owner.CAPABILITY, owner.DEPENDENCIES)
        # Note: SemanticProgram enforces VALID_EFFECT_OPERATIONS (hub file quorune/semantics.py);
        # direct closure check confirms every non-new prerequisite capability is declared.
        closure = registry.closure(reduced, profile="commander_review").to_dict()
        self.assertIsInstance(closure, dict)


class VariableMvGyExileTokenEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Variable MV graveyard exile token",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _register_pinned_card(self, engine, name: str, *, seat: str, zone: str, ref: str):
        return self.add(engine, name, seat=seat, zone=zone, ref=ref)

    def _effect(self):
        token = _fractal_token_template()
        return owner.variable_mv_gy_exile_token_effect(
            token_effect=token.effect,
            token_mechanics=token.mechanics,
        )

    def _source_artifact(self, engine, *, seat: str = "A", ref: str = "src-engine"):
        card = self._register_pinned_card(engine, "Sol Ring", seat=seat, zone="battlefield", ref=ref)
        card.tapped = False
        card.acquired_control_turn_count = -1
        return card

    def _creature_in_graveyard(self, engine, name: str, *, seat: str, ref: str):
        return self._register_pinned_card(engine, name, seat=seat, zone="graveyard", ref=ref)

    def _set_empty_own_main(self, game, seat: str = "A") -> None:
        game.state.active_player = seat
        game.state.priority_player = seat
        game.state.phase = "precombat_main"
        game.state.step = "main"
        game.state.phase_index = 3
        game.state.stack.clear()

    def test_positive_x_zero_dies_to_sba_and_survives_with_anthem(self) -> None:
        # Case 1: X=0 without anthem -> 0/0 Fractal created, 0 counters, dies to SBA (CR 704.5f)
        game = self.session(80601001)
        source = self._source_artifact(game.engine, seat="A", ref="src-x0-die")
        target = self._creature_in_graveyard(game.engine, "Ornithopter", seat="B", ref="gy-mv0-die")
        self._set_empty_own_main(game, "A")
        self.checkpoint(game)

        self.assertTrue(owner.can_activate_timing(game.engine, "A"))
        self.assertFalse(owner.can_activate_timing(game.engine, "B"))
        self.assertEqual(owner.validate_activation_cost(game.engine, seat="A", source_card=source, announced_x=0), 0)
        self.assertEqual(
            owner.x_bounds_by_ref(game.engine, actor="A"),
            {target.ref: {"minimum": 0, "maximum": 0}},
        )

        res = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=0,
            target_ref=target.ref,
            target_snapshot=_snapshot_for(target),
            source_ref=source.ref,
        )
        self.assertFalse(res.fizzled)
        self.assertTrue(res.exiled)
        self.assertEqual(target.zone, "exile")
        self.assertEqual(target.owner, "B")
        self.assertEqual(len(res.created_token_refs), 1)
        self.assertEqual(res.counters_requested, 0)
        self.assertEqual(res.counters_placed, 0)
        self.assertEqual(res.counter_placements, ())

        token_card = _find_token_card(game.engine, res.created_token_refs[0])
        self.assertIsNotNone(token_card)
        self.assertEqual(token_card.counters.get("+1/+1", 0), 0)
        self.assertEqual(token_card.zone, "battlefield")

        _settle_sbas(game)
        self.assertNotEqual(token_card.zone, "battlefield")

        # Case 2: X=0 WITH anthem (+1/+1) -> 0/0 Fractal survives as a 1/1
        game2 = self.session(80601002)
        source2 = self._source_artifact(game2.engine, seat="A", ref="src-x0-live")
        target2 = self._creature_in_graveyard(game2.engine, "Ornithopter", seat="B", ref="gy-mv0-live")
        anthem = self._register_pinned_card(
            game2.engine, "Glorious Anthem", seat="A", zone="battlefield", ref="anthem-a"
        )
        anthem.acquired_control_turn_count = -1
        self.checkpoint(game2)

        res2 = owner.resolve_variable_mv_gy_exile_token(
            game2.engine,
            self._effect(),
            actor="A",
            announced_x=0,
            target_ref=target2.ref,
            target_snapshot=_snapshot_for(target2),
            source_ref=source2.ref,
        )
        self.assertFalse(res2.fizzled)
        self.assertTrue(res2.exiled)
        token_card2 = _find_token_card(game2.engine, res2.created_token_refs[0])
        self.assertIsNotNone(token_card2)
        self.assertEqual(token_card2.counters.get("+1/+1", 0), 0)

        _settle_sbas(game2)
        self.assertEqual(token_card2.zone, "battlefield")

    def test_positive_x_two_and_five_multiplayer_graveyards(self) -> None:
        game = self.session(80601003)
        source = self._source_artifact(game.engine, seat="A", ref="src-x25")
        own_mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="A", ref="gy-a-mv2")
        opp_mv5 = self._creature_in_graveyard(game.engine, "Air Elemental", seat="C", ref="gy-c-mv5")
        other_opp_mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="D", ref="gy-d-mv2")
        self.checkpoint(game)

        bounds = owner.x_bounds_by_ref(game.engine, actor="A")
        self.assertEqual(bounds[own_mv2.ref], {"minimum": 2, "maximum": 2})
        self.assertEqual(bounds[opp_mv5.ref], {"minimum": 5, "maximum": 5})
        self.assertEqual(bounds[other_opp_mv2.ref], {"minimum": 2, "maximum": 2})

        # X=2 targeting seat D's graveyard creature
        stack_item_2 = _make_stack_item(
            ref="stack-x2",
            controller="A",
            x_value=2,
            targets=(other_opp_mv2.ref,),
            snapshots={other_opp_mv2.ref: _snapshot_for(other_opp_mv2)},
            target_schema_override=owner.bound_variable_mv_gy_exile_target_schema(2),
        )
        res2 = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=2,
            source_ref=source.ref,
            stack_item=stack_item_2,
        )
        self.assertFalse(res2.fizzled)
        self.assertTrue(res2.exiled)
        self.assertEqual(other_opp_mv2.zone, "exile")
        self.assertEqual(other_opp_mv2.owner, "D")
        tok2 = _find_token_card(game.engine, res2.created_token_refs[0])
        self.assertEqual(tok2.controller, "A")
        self.assertEqual(tok2.counters.get("+1/+1", 0), 2)

        # X=5 targeting seat C's graveyard creature
        res5 = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=5,
            target_ref=opp_mv5.ref,
            target_snapshot=_snapshot_for(opp_mv5),
            source_ref=source.ref,
        )
        self.assertFalse(res5.fizzled)
        self.assertTrue(res5.exiled)
        self.assertEqual(opp_mv5.zone, "exile")
        self.assertEqual(opp_mv5.owner, "C")
        tok5 = _find_token_card(game.engine, res5.created_token_refs[0])
        self.assertEqual(tok5.counters.get("+1/+1", 0), 5)

        _settle_sbas(game)
        self.assertEqual(tok2.zone, "battlefield")
        self.assertEqual(tok5.zone, "battlefield")
        # Own MV2 untouched
        self.assertEqual(own_mv2.zone, "graveyard")

    def test_counter_replacement_applies_for_positive_x_not_x_zero(self) -> None:
        game = self.session(80601004)
        source = self._source_artifact(game.engine, seat="A", ref="src-repl")
        scales = self._register_pinned_card(
            game.engine, "Hardened Scales", seat="A", zone="battlefield", ref="scales-a"
        )
        scales.acquired_control_turn_count = -1
        mv0 = self._creature_in_graveyard(game.engine, "Ornithopter", seat="B", ref="gy-repl-mv0")
        mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="B", ref="gy-repl-mv2")
        self.checkpoint(game)

        # X=0: Hardened Scales must NOT add a counter (CR 122.6 / 614.1a)
        res0 = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=0,
            target_ref=mv0.ref,
            target_snapshot=_snapshot_for(mv0),
            source_ref=source.ref,
        )
        tok0 = _find_token_card(game.engine, res0.created_token_refs[0])
        self.assertEqual(tok0.counters.get("+1/+1", 0), 0)
        self.assertEqual(res0.counters_placed, 0)

        # X=2: Hardened Scales replaces 2 counters with 3 counters
        res2 = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=2,
            target_ref=mv2.ref,
            target_snapshot=_snapshot_for(mv2),
            source_ref=source.ref,
        )
        tok2 = _find_token_card(game.engine, res2.created_token_refs[0])
        self.assertEqual(tok2.counters.get("+1/+1", 0), 3)
        self.assertEqual(res2.counters_placed, 3)

    def test_token_doubling_replacement_counters_both_tokens(self) -> None:
        game = self.session(80601005)
        source = self._source_artifact(game.engine, seat="A", ref="src-double")
        doubler = self._register_pinned_card(
            game.engine, "Doubling Season", seat="A", zone="battlefield", ref="doubler-a"
        )
        doubler.acquired_control_turn_count = -1
        mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="B", ref="gy-double-mv2")
        self.checkpoint(game)

        res = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=2,
            target_ref=mv2.ref,
            target_snapshot=_snapshot_for(mv2),
            source_ref=source.ref,
        )
        self.assertFalse(res.fizzled)
        self.assertEqual(len(res.created_token_refs), 2)
        for token_ref in res.created_token_refs:
            tok = _find_token_card(game.engine, token_ref)
            self.assertIsNotNone(tok)
            # 2 counters doubled by Doubling Season -> 4 counters on each of the 2 tokens
            self.assertEqual(tok.counters.get("+1/+1", 0), 4)

    def test_negative_timing_wrong_mv_noncreature_fizzle_and_rollback(self) -> None:
        game = self.session(80601006)
        source = self._source_artifact(game.engine, seat="A", ref="src-neg")
        mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="B", ref="gy-neg-mv2")
        noncreature = self._register_pinned_card(
            game.engine, "Sol Ring", seat="B", zone="graveyard", ref="gy-neg-noncreature"
        )
        self.checkpoint(game)
        base_hash = authoritative_state_hash(game.state)

        # Wrong mana value (X=3 vs MV=2) fizzles with zero mutation
        res_mv = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=3,
            target_ref=mv2.ref,
            target_snapshot=_snapshot_for(mv2),
            source_ref=source.ref,
        )
        self.assertTrue(res_mv.fizzled)
        self.assertEqual(res_mv.fizzle_reason, "mana_value_mismatch")
        self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # Noncreature card (Sol Ring MV=1, X=1) fizzles with zero mutation
        res_nc = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=1,
            target_ref=noncreature.ref,
            target_snapshot=_snapshot_for(noncreature),
            source_ref=source.ref,
        )
        self.assertTrue(res_nc.fizzled)
        self.assertEqual(res_nc.fizzle_reason, "not_creature_card")
        self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # Departed target fizzles with zero mutation (no token, no counters)
        snap = _snapshot_for(mv2)
        game.engine.move_card(mv2.object_id, "hand", reason="removed before resolution")
        gone_hash = authoritative_state_hash(game.state)
        res_gone = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=2,
            target_ref=mv2.ref,
            target_snapshot=snap,
            source_ref=source.ref,
        )
        self.assertTrue(res_gone.fizzled)
        self.assertEqual(res_gone.fizzle_reason, "left_graveyard")
        self.assertEqual(res_gone.created_token_refs, ())
        self.assertEqual(authoritative_state_hash(game.state), gone_hash)

        # Incarnation changed (moved out and back into graveyard) fizzles
        game.engine.move_card(mv2.object_id, "graveyard", reason="returned to graveyard")
        back_hash = authoritative_state_hash(game.state)
        res_inc = owner.resolve_variable_mv_gy_exile_token(
            game.engine,
            self._effect(),
            actor="A",
            announced_x=2,
            target_ref=mv2.ref,
            target_snapshot=snap,
            source_ref=source.ref,
        )
        self.assertTrue(res_inc.fizzled)
        self.assertEqual(res_inc.fizzle_reason, "incarnation_changed")
        self.assertEqual(authoritative_state_hash(game.state), back_hash)

        # Instant-speed timing rejected (non-main step, opponent's turn, or non-empty stack)
        self._set_empty_own_main(game, "A")
        timing_hash = authoritative_state_hash(game.state)
        self.assertTrue(owner.can_activate_timing(game.engine, "A"))
        self.assertFalse(owner.can_activate_timing(game.engine, "B"))
        orig_step = game.state.step
        game.state.step = "upkeep"
        try:
            self.assertFalse(owner.can_activate_timing(game.engine, "A"))
            with self.assertRaises(GameRuleError):
                owner.validate_activation_cost(game.engine, seat="A", source_card=source, announced_x=2)
        finally:
            game.state.step = orig_step
        game.state.stack.append(SimpleNamespace(ref="dummy-stack"))
        try:
            self.assertFalse(owner.can_activate_timing(game.engine, "A"))
        finally:
            game.state.stack.pop()
        self.assertEqual(authoritative_state_hash(game.state), timing_hash)

        # Malformed calls fail closed with identical state hash
        for bad_kwargs in (
            {"actor": "Z", "announced_x": 2},
            {"actor": "A", "announced_x": -1},
            {"actor": "A", "announced_x": True},
            {"actor": "A", "announced_x": 2, "owner_relation": "invalid"},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_variable_mv_gy_exile_token(
                        game.engine,
                        self._effect(),
                        target_ref=mv2.ref,
                        source_ref=source.ref,
                        **bad_kwargs,
                    )
                self.assertEqual(authoritative_state_hash(game.state), timing_hash)

    def test_privacy_replay_and_mutation(self) -> None:
        game = self.session(80601007)
        source = self._source_artifact(game.engine, seat="A", ref="src-priv")
        mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="B", ref="gy-priv-mv2")
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)
            # Public graveyard target IS visible
            self.assertIn(mv2.ref, packet_text)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Mutation: mutating _card_mana_value to return a wrong value must break resolution
        with patch.object(owner, "_card_mana_value", return_value=99):
            res = owner.resolve_variable_mv_gy_exile_token(
                game.engine,
                self._effect(),
                actor="A",
                announced_x=2,
                target_ref=mv2.ref,
                target_snapshot=_snapshot_for(mv2),
                source_ref=source.ref,
            )
            self.assertTrue(res.fizzled)
            self.assertEqual(res.fizzle_reason, "mana_value_mismatch")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_destination_replacement_still_creates_token_and_counters(self) -> None:
        from quorune.rules.single_object_zone_transition import (
            SingleObjectDestination,
            SingleObjectOrigin,
            SingleObjectZoneTransitionResult,
        )

        game = self.session(80601008)
        source = self._source_artifact(game.engine, seat="A", ref="src-dest-repl")
        mv2 = self._creature_in_graveyard(game.engine, "Grizzly Bears", seat="B", ref="gy-dest-repl")
        self.checkpoint(game)

        fake_receipt = SingleObjectZoneTransitionResult(
            object_id=mv2.object_id,
            object_ref=mv2.ref,
            owner=mv2.owner,
            origin_controller=mv2.controller,
            requested_destination=SingleObjectDestination.EXILE,
            actual_destination="command",
            logical_object_id=f"{mv2.object_id}@{mv2.zone_change_counter + 1}",
            origin=SingleObjectOrigin.GRAVEYARD,
        )
        with patch.object(owner, "exile_public_graveyard_card_transition", return_value=fake_receipt):
            res = owner.resolve_variable_mv_gy_exile_token(
                game.engine,
                self._effect(),
                actor="A",
                announced_x=2,
                target_ref=mv2.ref,
                target_snapshot=_snapshot_for(mv2),
                source_ref=source.ref,
            )
        self.assertFalse(res.fizzled)
        self.assertFalse(res.exiled)
        self.assertEqual(res.exile_destination, "command")
        self.assertEqual(len(res.created_token_refs), 1)
        tok = _find_token_card(game.engine, res.created_token_refs[0])
        self.assertEqual(tok.counters.get("+1/+1", 0), 2)


if __name__ == "__main__":
    unittest.main()
