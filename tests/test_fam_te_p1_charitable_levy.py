"""Focused compiler, guard, live E2E, and replay tests for Charitable Levy (P1)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import noncreature_cast_collection_sacrifice as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectP1CharitableLevyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        pinned = CardDatabase(PINNED_DB)
        try:
            rec = pinned.lookup("Charitable Levy", fuzzy=False)
            extra = Path(cls.temporary.name) / "charitable-levy.json"
            extra.write_text(json.dumps({
                "schema_version": 1,
                "fixture_kind": "public_exact_list_card_data",
                "source": "candidate287/catalog/cards.sqlite3",
                "cards": [{
                    "oracle_id": rec.oracle_id,
                    "name": rec.name,
                    "mana_cost": rec.mana_cost,
                    "cmc": rec.mana_value,
                    "type_line": rec.type_line,
                    "oracle_text": rec.oracle_text,
                    "power": rec.power,
                    "toughness": rec.toughness,
                    "loyalty": rec.loyalty,
                    "defense": rec.defense,
                    "colors": list(rec.colors),
                    "color_identity": list(rec.color_identity),
                    "keywords": list(rec.keywords),
                    "produced_mana": list(rec.produced_mana),
                    "layout": rec.layout,
                    "released_at": rec.released_at,
                    "legalities": dict(rec.legalities),
                }],
            }), encoding="utf-8")
        finally:
            pinned.close()
        path = Path(cls.temporary.name) / "fam-te-p1-charitable-levy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            extra,
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = cls.db
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_charitable_levy_compiles_exact_and_binds_strictly(self):
        record = self.db.lookup("Charitable Levy", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "spell.cast")
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual((rules.instruction(),), node.effects)
        self.assertEqual(rules.CONDITION, node.event_condition)
        self.assertTrue(set(rules.DEPENDENCIES).issubset(node.capability_dependencies))

        program = compile_best_available_card_program(
            self.db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_charitable_levy_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            ability_id="trigger:front:n2",
            event="spell.cast",
            active_zone="battlefield",
            event_condition=rules.CONDITION,
            effects=(rules.instruction(),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=rules.DEPENDENCIES,
        )
        self.assertEqual(rules.DEPENDENCIES, rules.program_dependencies(good))
        for mut in (
            {"event": "permanent.enter"},
            {"active_zone": "hand"},
            {"target_schema": {"count": 1}},
            {"trigger_limit": {"per_turn": 1}},
            {"event_condition": None},
        ):
            with self.subTest(mut=mut), self.assertRaises(ValueError):
                rules.program_dependencies(SimpleNamespace(**{**good.__dict__, **mut}))

    def test_charitable_levy_collects_3_sacrifices_draws_and_fetches_plains_tapped_and_replays(self):
        record = self.db.lookup("Charitable Levy", fuzzy=False)
        game = self.session(20261701)
        engine = game.engine
        register_generated_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        levy = self.add(engine, "Charitable Levy", seat="A", zone="battlefield", ref="LEVY")
        prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == "spell.cast"
        )
        self.assertTrue(engine.semantic_program_is_current_trusted(prog))

        bad_item = StackItem(
            stack_id="stack-cl-bad", ref="STACK-CL-BAD", kind="triggered_ability", controller="A",
            label="Bad Levy", source_object_id=levy.object_id, semantic_key=prog.key,
            context={"event": "permanent.enter"},
        )
        with self.assertRaises(GameRuleError):
            bind_ability_resolution_ordinals(engine, bad_item, list(prog.effects))

        def flush(seat: str = "A") -> None:
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine._grant_priority(seat)
            engine.pump()

        def dispatch_cast(types: list[str], player: str = "B") -> None:
            engine._dispatch_semantic_event(
                "spell.cast",
                {"event": "spell.cast", "player": player, "types": types},
            )
            flush("A")

        self.prepare(game, active="A")
        hand_before = len(engine.state.players["A"].zones["hand"])
        plains_bf_before = [
            oid for oid in engine.state.players["A"].zones["battlefield"]
            if "Plains" in engine.card_record(oid).name
        ]
        # Ensure at least one Plains is in A's library.
        plains_in_lib = [
            oid for oid in engine.state.players["A"].zones["library"]
            if "Plains" in engine.card_record(oid).name
        ]
        self.assertTrue(plains_in_lib)

        # Creature spell must NOT trigger Charitable Levy.
        dispatch_cast(["creature"], player="B")
        self.assertFalse(any(i.source_object_id == levy.object_id for i in engine.state.stack))

        # Counters 1 and 2: stays on battlefield, no draw, no search.
        for n in (1, 2):
            dispatch_cast(["instant"], player="B")
            triggers = [i for i in engine.state.stack if i.source_object_id == levy.object_id]
            self.assertEqual(1, len(triggers))
            self.checkpoint(game)
            self.resolve(game)
            self.assertEqual("battlefield", engine.state.cards[levy.object_id].zone)
            self.assertEqual(n, engine.state.cards[levy.object_id].counters.get("collection", 0))
            self.assertEqual(hand_before, len(engine.state.players["A"].zones["hand"]))

        # Counter 3: sacrifices Levy, draws 1, offers optional Plains search -> accept & fetch tapped Plains.
        dispatch_cast(["artifact"], player="C")
        triggers = [i for i in engine.state.stack if i.source_object_id == levy.object_id]
        self.assertEqual(1, len(triggers))
        self.checkpoint(game)
        self.resolve(game)
        # Accept optional search and select a Plains through the engine's prompts.
        for _ in range(6):
            decision = engine.state.pending_decision
            if decision is None or decision.kind == "priority":
                break
            payload = decision.payload_by_actor.get("A", {})
            op = payload.get("operation")
            principal = game.pending_principals()[0]
            if decision.kind == "semantic.choice" and op == "offer_optional_effect":
                res = game.act(principal, {"action_id": "choose", "choice": "apply"})
            elif decision.kind == "semantic.search" and op == "search":
                schema = payload["legal_actions"][0]["choice_schema"]
                refs = schema["legal_refs"]
                res = game.act(principal, {"action_id": "choose", "search_cards": [refs[0]]})
            else:
                self.fail(f"Unexpected decision kind={decision.kind!r} payload={payload!r}")
            self.assertTrue(res.ok, res.summary)

        self.assertEqual("graveyard", engine.state.cards[levy.object_id].zone)
        self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))
        plains_bf_after = [
            oid for oid in engine.state.players["A"].zones["battlefield"]
            if "Plains" in engine.card_record(oid).name
        ]
        self.assertEqual(len(plains_bf_before) + 1, len(plains_bf_after))
        fetched = next(oid for oid in plains_bf_after if oid not in plains_bf_before)
        self.assertTrue(engine.state.cards[fetched].tapped)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
