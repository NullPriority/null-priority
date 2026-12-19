"""Focused tests for Batch 4 Wave 3 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
from types import SimpleNamespace
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules import source_power_self_counters as spc
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_subscriptions import source_event_intervening_recheck
from quorune.rules.spell_cast_events import (
    OFF_TURN_CAST_DRAW_DEPENDENCIES,
    OFF_TURN_CAST_DRAW_FIELD,
    OFF_TURN_CAST_DRAW_TEMPLATE,
    SpellCastEventError,
    bind_off_turn_cast_draw,
    off_turn_cast_condition,
    off_turn_cast_draw_effect,
    off_turn_cast_draw_program_dependencies,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch4Wave3CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_glademuse_off_turn_cast_draw_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Glademuse", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), OFF_TURN_CAST_DRAW_TEMPLATE)
        self.assertEqual(set(prog.capability_dependencies), set(OFF_TURN_CAST_DRAW_DEPENDENCIES))
        bound = bind_semantic_program_runtime(
            prog, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(bound["strict"], bound)
        self.assertEqual(bound["blockers"], [])

        # Fail-closed program dependency checks.
        for bad in (
            replace(prog, event="creature.attacks"),
            replace(prog, target_schema={"count": 1}),
            replace(prog, event_condition=None),
            replace(prog, effects=({**off_turn_cast_draw_effect(), "count": 2},)),
            replace(prog, effects=({**off_turn_cast_draw_effect(), "private": False},)),
        ):
            with self.assertRaises(SpellCastEventError):
                off_turn_cast_draw_program_dependencies(bad)

        # Negative compiler mutation must not match Glademuse's owner.
        for old, new in (
            ("if it's not their turn", "if it's your turn"),
            ("that player draws a card", "you draw a card"),
        ):
            with self.subTest(mutation=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review")
                self.assertFalse(any(n.template_id == OFF_TURN_CAST_DRAW_TEMPLATE for n in mut_ir.faces[0].nodes))

        # Behavioral intervening-if recheck and binding.
        def make_host(active_player, active_seats=("A", "B", "C")):
            return SimpleNamespace(
                active_seats=set(active_seats),
                state=SimpleNamespace(
                    active_player=active_player,
                    players={s: SimpleNamespace() for s in ("A", "B", "C")},
                ),
                semantics={prog.key: prog},
                semantic_program_is_current_trusted=lambda p: p is prog,
            )

        ctx = {"event": "spell.cast", "controller": "B", "stack": "s-1", "currently_resolving": True}
        item = SimpleNamespace(
            kind="triggered_ability", semantic_key=prog.key, targets=(), context=ctx,
        )
        # Off-turn (active=A, caster=B) -> draws for B privately.
        self.assertTrue(source_event_intervening_recheck(make_host("A"), prog, context=ctx, controller="A", source_object_id="g-1"))
        self.assertEqual(
            bind_off_turn_cast_draw(make_host("A"), item, off_turn_cast_draw_effect()),
            {"op": "draw", "player": "B", "count": 1, "private": True},
        )
        # On-turn (active=B, caster=B) -> intervening-if fails, returns None.
        self.assertFalse(source_event_intervening_recheck(make_host("B"), prog, context=ctx, controller="A", source_object_id="g-1"))
        self.assertIsNone(bind_off_turn_cast_draw(make_host("B"), item, off_turn_cast_draw_effect()))
        # Departed caster -> returns None.
        self.assertIsNone(bind_off_turn_cast_draw(make_host("A", active_seats=("A", "C")), item, off_turn_cast_draw_effect()))
        # Tampered event/effect -> SpellCastEventError.
        bad_item = SimpleNamespace(
            kind="triggered_ability", semantic_key=prog.key, targets=(),
            context={**ctx, "currently_resolving": False},
        )
        with self.assertRaises(SpellCastEventError):
            bind_off_turn_cast_draw(make_host("A"), bad_item, off_turn_cast_draw_effect())

    def test_heroes_bane_source_power_self_counters_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Heroes' Bane", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for p in programs:
            bound = bind_semantic_program_runtime(
                p, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        act = programs[1]
        self.assertEqual(act.provenance.get("template_id"), spc.TEMPLATE)
        self.assertEqual(set(act.capability_dependencies), set(spc.DEPENDENCIES))

        # Negative compiler mutations must not match Heroes' Bane's owner.
        mut = replace(record, oracle_text=record.oracle_text.replace("its power", "its toughness"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Fail-closed program dependency checks.
        base = SimpleNamespace(
            event=act.event, active_zone=act.active_zone, target_schema=act.target_schema,
            event_condition=act.event_condition, handlers=act.handlers,
            trigger_limit=act.trigger_limit, effects=act.effects, coverage=act.coverage,
            provenance=act.provenance,
        )
        for overrides in (
            {"event": "creature.attacks"},
            {"target_schema": {"count": 1}},
            {"handlers": ()},
            {"effects": ({**spc.self_power_counters_effect(), "counter": "-1/-1"},)},
        ):
            with self.assertRaises(ValueError):
                spc.runtime_dependencies(SimpleNamespace(**{**base.__dict__, **overrides}))

        # Behavioral bind with live source power snapshot (4 -> 4 counters, 0 -> None).
        from unittest.mock import patch

        item = SimpleNamespace(
            kind="activated_ability", semantic_key=act.key, targets=(),
            context={"currently_resolving": True},
        )
        host = SimpleNamespace(
            semantics={act.key: act},
            semantic_program_is_current_trusted=lambda p: p is act,
        )
        with patch("quorune.scalar_effect_amounts.resolve_scalar_effect_amount", return_value=4):
            self.assertEqual(
                spc.bind(host, item, spc.self_power_counters_effect()),
                {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "source": "$source", "amount": 4},
            )
        with patch("quorune.scalar_effect_amounts.resolve_scalar_effect_amount", return_value=0):
            self.assertIsNone(spc.bind(host, item, spc.self_power_counters_effect()))
        # Triggered ability or altered effect fails closed.
        bad_item = SimpleNamespace(
            kind="triggered_ability", semantic_key=act.key, targets=(),
            context={"currently_resolving": True},
        )
        with self.assertRaises(ValueError):
            spc.bind(host, bad_item, spc.self_power_counters_effect())


if __name__ == "__main__":
    unittest.main()
