from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    pass_current,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.counter_movement_templates import (
    source_departure_counter_transfer_binding,
)
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.departure_counter_copy import (
    DEPARTURE_COUNTER_COPY_CAPABILITY,
    other_death_counter_copy_condition,
)
from quorune.rules.departure_counter_transfer import (
    DEPARTURE_COUNTER_TRANSFER_CAPABILITY,
    departure_counter_transfer_program_dependencies,
)
from quorune.semantics import SemanticRegistry


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _registry_downgrading(capability_id: str) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    found = False
    for entry in raw["capabilities"]:
        if entry["id"] == capability_id:
            entry["status"] = "implemented"
            found = True
    if not found:
        raise AssertionError(f"Unknown capability {capability_id}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        return CapabilityRegistry.from_path(path)


class Batch7Wave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Batch 7 Wave 5 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.caps = load_default_capability_registry()
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _strict_bind_ok(self, name: str, registry: CapabilityRegistry | None = None) -> tuple[bool, tuple[str, ...]]:
        caps = registry if registry is not None else self.caps
        record = self.db.lookup(name)
        program = compile_best_available_card_program(
            self.db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=caps,
            capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=caps, profile="commander_review")
        return bool(bound["strict_capability_ready"]), tuple(bound.get("blockers") or ())

    def _flush_pending_triggers(self, session) -> None:
        engine = session.engine
        if engine.state.pending_trigger_batches:
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine.permissions.invalidate_current()
            engine._grant_priority("A")
            engine.pump()

    def _resolve_triggers(self, session, *, chosen_targets: list[str] | None = None) -> dict[str, list[str]]:
        seen_options: dict[str, list[str]] = {}
        engine = session.engine
        for _ in range(40):
            if engine.state.pending_trigger_batches:
                self._flush_pending_triggers(session)
            decision = session.state.pending_decision
            if decision is None:
                return seen_options
            if decision.kind == "priority":
                if not session.state.stack:
                    return seen_options
                pass_current(session)
            elif decision.kind == "trigger.order":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                triggers = ctx.get("triggers") or ctx.get("items") or []
                res = session.act(principal, {"action_id": "order", "order": [row["id"] for row in triggers]})
                self.assertTrue(res.ok, res.summary)
            elif decision.kind in {"trigger.target", "target.choose", "semantic.target"}:
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                raw_options = ctx.get("candidates") or ctx.get("options") or ctx.get("legal_targets") or []
                options = [
                    str(row["ref"] if isinstance(row, dict) and "ref" in row else row)
                    for row in raw_options
                ]
                seen_options.setdefault(decision.kind, []).extend(options)
                pick = chosen_targets.pop(0) if chosen_targets else options[0]
                res = session.act(principal, {"action_id": "choose", "targets": [pick]})
                if not res.ok:
                    res = session.act(principal, {"action_id": "target", "targets": [pick]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind: {decision.kind!r} ctx={getattr(decision, 'context', None)!r}")
        self.fail("Stack did not finish resolving")

    # ------------------------------------------------------------------
    # 1. Buzzard-Wasp Colony
    # ------------------------------------------------------------------
    def test_b7w5_buzzard_wasp_colony_copies_counters_from_other_controlled_creature_death(self) -> None:
        session = self._session(75101)
        engine = session.engine
        colony = add_fixture_permanent(engine, self.db, seat="A", name="Buzzard-Wasp Colony", ref="bwc_src")
        ally_with = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="bwc_ally_c")
        ally_bare = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="bwc_ally_0")
        opp_with = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="bwc_opp_c")
        register_current_fixture_programs(
            self.db, engine.semantics, (self.db.lookup("Buzzard-Wasp Colony"),),
            capability_registry=self.caps,
            profile=engine.state.config.review_profile,
        )
        place_counters_on_refs(
            engine, actor="A", object_refs=[ally_with.ref], counter_name="+1/+1", amount=2, reason="setup plus",
        )
        place_counters_on_refs(
            engine, actor="A", object_refs=[ally_with.ref], counter_name="flying", amount=1, reason="setup flying",
        )
        place_counters_on_refs(
            engine, actor="B", object_refs=[opp_with.ref], counter_name="+1/+1", amount=3, reason="setup opp",
        )
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        # Bare ally dies -> must NOT trigger Buzzard-Wasp Colony
        engine.move_card(ally_bare.object_id, "graveyard", reason="bare ally dies", semantic_events=True)
        self._resolve_triggers(session)
        self.assertEqual({}, dict(colony.counters))

        # Opponent creature with counters dies -> must NOT trigger Buzzard-Wasp Colony
        engine.move_card(opp_with.object_id, "graveyard", reason="opp dies", semantic_events=True)
        self._resolve_triggers(session)
        self.assertEqual({}, dict(colony.counters))

        # Other controlled creature with +1/+1 and flying counters dies -> Colony gains them
        engine.move_card(ally_with.object_id, "graveyard", reason="ally with counters dies", semantic_events=True)
        self._flush_pending_triggers(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        self._resolve_triggers(session)
        self.assertEqual(2, colony.counters.get("+1/+1", 0))
        self.assertEqual(1, colony.counters.get("flying", 0))
        assert_fixture_replays(self, session, self.db, "buzzard_wasp_colony_death_copy")

        # Colony itself dying with counters must NOT self-trigger
        engine.move_card(colony.object_id, "graveyard", reason="colony dies", semantic_events=True)
        self.assertEqual(0, len(engine.state.pending_trigger_batches))
        self.assertEqual("graveyard", colony.zone)

    def test_b7w5_buzzard_wasp_colony_fail_closed_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Buzzard-Wasp Colony")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Buzzard-Wasp Colony", _registry_downgrading(DEPARTURE_COUNTER_COPY_CAPABILITY),
        )
        self.assertFalse(ok_missing)

        cond = other_death_counter_copy_condition()
        self.assertIn({"field": "card", "op": "ne", "value": "$source.ref"}, cond["all"])
        self.assertIn({"field": "previous_controller", "op": "eq", "value": "$source.controller"}, cond["all"])

        altered = replace(
            self.db.lookup("Buzzard-Wasp Colony"),
            oracle_id="00000000-0000-4000-8000-000000b70501",
            name="Altered Colony",
            oracle_text="Whenever any creature dies, if it had counters on it, put its counters on this creature.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 2. Hei Bai, Spirit of Balance
    # ------------------------------------------------------------------
    def test_b7w5_hei_bai_transfers_counters_to_target_controlled_creature_on_leave(self) -> None:
        session = self._session(75102)
        engine = session.engine
        hei_bai = add_fixture_permanent(engine, self.db, seat="A", name="Hei Bai, Spirit of Balance", ref="hb_src")
        ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="hb_ally")
        opp = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="hb_opp")
        register_current_fixture_programs(
            self.db, engine.semantics, (self.db.lookup("Hei Bai, Spirit of Balance"),),
            capability_registry=self.caps,
            profile=engine.state.config.review_profile,
        )
        place_counters_on_refs(
            engine, actor="A", object_refs=[hei_bai.ref], counter_name="+1/+1", amount=2, reason="setup hei bai plus",
        )
        place_counters_on_refs(
            engine, actor="A", object_refs=[hei_bai.ref], counter_name="shield", amount=1, reason="setup hei bai shield",
        )
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        engine.move_card(hei_bai.object_id, "exile", reason="hei bai leaves", semantic_events=True)
        self._flush_pending_triggers(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        seen = self._resolve_triggers(session, chosen_targets=[ally.ref])
        if seen:
            all_opts = [opt for opts in seen.values() for opt in opts]
            self.assertNotIn(opp.ref, all_opts)
        self.assertEqual(2, ally.counters.get("+1/+1", 0))
        self.assertEqual(1, ally.counters.get("shield", 0))
        self.assertEqual(0, opp.counters.get("+1/+1", 0))
        assert_fixture_replays(self, session, self.db, "hei_bai_leave_transfer")

    def test_b7w5_hei_bai_fail_closed_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Hei Bai, Spirit of Balance")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Hei Bai, Spirit of Balance", _registry_downgrading(DEPARTURE_COUNTER_TRANSFER_CAPABILITY),
        )
        self.assertFalse(ok_missing)

        self.assertIsNone(
            source_departure_counter_transfer_binding(
                "When Hei Bai leaves the battlefield, put its counters on target permanent you control.",
                card_name="Hei Bai, Spirit of Balance",
            )
        )
        self.assertIsNone(
            source_departure_counter_transfer_binding(
                "When Hei Bai leaves the battlefield, put its counters on target creature.",
                card_name="Hei Bai, Spirit of Balance",
            )
        )
        self.assertIsNone(
            source_departure_counter_transfer_binding(
                "When Grizzly Bears leaves the battlefield, put its counters on target creature you control.",
                card_name="Hei Bai, Spirit of Balance",
            )
        )

        # Mutated counter_kinds on source-departure program must fail closed
        record = self.db.lookup("Hei Bai, Spirit of Balance")
        semantics = SemanticRegistry()
        register_current_fixture_programs(
            self.db, semantics, (record,),
            capability_registry=self.caps,
            profile="commander_review",
        )
        transfer = next(
            p for p in semantics.programs_for_oracle(record.oracle_id)
            if DEPARTURE_COUNTER_TRANSFER_CAPABILITY in p.capability_dependencies
        )
        mutated_effects = ({**transfer.effects[0], "counter_kinds": ["+1/+1"]},)
        mutated = replace(transfer, effects=mutated_effects)
        with self.assertRaises(ValueError):
            departure_counter_transfer_program_dependencies(mutated)

        altered = replace(
            record,
            oracle_id="00000000-0000-4000-8000-000000b70502",
            name="Altered Hei Bai",
            oracle_text="When Altered Hei Bai leaves the battlefield, put its counters on target creature an opponent controls.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
