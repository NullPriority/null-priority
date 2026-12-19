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
from quorune.carddb import CardDatabase, CardRecord
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.ring_state import current_ring_state
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.counter_replacements import (
    EXCLUDE_QUANTITY_REPLACEMENT_SOURCE_FIELD,
    ONLY_QUANTITY_REPLACEMENT_SOURCE_FIELD,
    CounterQuantityReplacementV2Handler,
)
from tests.test_a290_2_test_transmute import build_fixture_database


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
ROOT = Path(__file__).resolve().parents[1]


def _registry_without(capability_id: str) -> CapabilityRegistry:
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


class Batch7Wave1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.pinned_db = CardDatabase(PINNED_DB)
        base_db_path = Path(cls._tmp.name) / "b7_w1_base.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            base_db_path,
        )
        cls.fixture_db = CardDatabase(base_db_path)
        cls.deck = DeckDefinition(
            "Batch 7 Wave 1 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.caps = load_default_capability_registry()
        # Use pinned_db directly for runtime sessions where pinned cards are added.
        cls.db = cls.pinned_db
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture_db.close()
        cls.pinned_db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.caps,
            profile=engine.state.config.review_profile,
        )
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _ready_mana(self, session, seat: str, mana: dict[str, int]) -> None:
        pool = session.engine.state.players[seat].mana_pool
        for color in ("W", "U", "B", "R", "G", "C"):
            pool[color] = mana.get(color, 0)

    def _drain_stack(self, session) -> None:
        for _ in range(25):
            decision = session.state.pending_decision
            if decision is None:
                return
            if decision.kind == "priority":
                if not session.state.stack:
                    return
                pass_current(session)
            elif decision.kind == "semantic.choice":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                actions = ctx.get("legal_actions") or []
                schema = actions[0].get("choice_schema") if actions else (ctx.get("choice_schema") or ctx)
                if schema.get("shape") == "ordered_partition":
                    refs = list(schema.get("legal_refs") or [])
                    result = session.act(principal, {"action_id": "choose", "cards": {"top": refs, "bottom": []}})
                    self.assertTrue(result.ok, result.summary)
                elif "legal_refs" in schema:
                    refs = list(schema.get("legal_refs") or [])
                    result = session.act(
                        principal,
                        {"action_id": "choose", "objects": refs[:1]},
                    )
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.fail(f"Unexpected semantic.choice ctx: {ctx!r}")
            else:
                self.fail(f"Unexpected decision kind: {decision.kind!r}")
        self.fail("Stack did not finish resolving")

    def _strict_bind_ok(self, name: str, registry: CapabilityRegistry | None = None) -> tuple[bool, tuple[str, ...]]:
        caps = registry if registry is not None else self.caps
        record = self.db.lookup(name)
        from quorune.semantics import SemanticRegistry
        sem = SemanticRegistry()
        program = compile_best_available_card_program(
            self.db, record,
            semantic_registry=sem,
            capability_registry=caps,
            capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=caps, profile="commander_review")
        return bool(bound["strict_capability_ready"]), tuple(bound.get("blockers") or ())

    # ------------------------------------------------------------------
    # 1. Winged Hive Tyrant
    # ------------------------------------------------------------------
    def test_winged_hive_tyrant_grants_flying_and_haste_only_to_other_countered_creatures(self) -> None:
        session = self._session(70101)
        engine = session.engine
        tyrant = add_fixture_permanent(engine, self.db, seat="A", name="Winged Hive Tyrant", ref="tyrant")
        with_counter = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="bear_c")
        without_counter = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="bear_n")
        opp_counter = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="opp_c")
        place_counters_on_refs(
            engine, actor="A", object_refs=[tyrant.ref, with_counter.ref, opp_counter.ref],
            counter_name="+1/+1", amount=1, reason="setup counters",
        )
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        kw_with = {k.casefold() for k in engine._effective_card_data(with_counter).get("keywords", [])}
        kw_without = {k.casefold() for k in engine._effective_card_data(without_counter).get("keywords", [])}
        kw_opp = {k.casefold() for k in engine._effective_card_data(opp_counter).get("keywords", [])}
        kw_tyrant = {k.casefold() for k in engine._effective_card_data(tyrant).get("keywords", [])}

        self.assertTrue({"flying", "haste"} <= kw_with, kw_with)
        self.assertFalse("flying" in kw_without or "haste" in kw_without, kw_without)
        self.assertFalse("flying" in kw_opp or "haste" in kw_opp, kw_opp)
        self.assertTrue({"flying", "haste"} <= kw_tyrant, kw_tyrant)
        assert_fixture_replays(self, session, self.db, "winged_hive_tyrant")

    def test_winged_hive_tyrant_fail_closed_missing_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Winged Hive Tyrant")
        self.assertTrue(ok, blockers)
        ok_missing, blockers_missing = self._strict_bind_ok(
            "Winged Hive Tyrant", _registry_without("continuous.ability.fixed_query_keyword_grant"),
        )
        self.assertFalse(ok_missing)
        self.assertTrue(blockers_missing)

        altered = replace(
            self.db.lookup("Winged Hive Tyrant"),
            oracle_id="00000000-0000-4000-8000-000000b70101",
            name="Altered Tyrant",
            oracle_text="Other creatures you control with counters on them have flying and vigilance.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 2. Mowu, Loyal Companion
    # ------------------------------------------------------------------
    def test_mowu_only_increases_plus_one_counters_on_itself(self) -> None:
        session = self._session(70102)
        engine = session.engine
        mowu = add_fixture_permanent(engine, self.db, seat="A", name="Mowu, Loyal Companion", ref="mowu")
        other = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="other_bear")
        prepare_fixture_main_phase(session, "A")

        place_counters_on_refs(
            engine, actor="A", object_refs=[mowu.ref], counter_name="+1/+1", amount=1, reason="one on mowu",
        )
        self.assertEqual(2, mowu.counters.get("+1/+1", 0))
        place_counters_on_refs(
            engine, actor="A", object_refs=[mowu.ref], counter_name="+1/+1", amount=2, reason="two more on mowu",
        )
        self.assertEqual(5, mowu.counters.get("+1/+1", 0))
        place_counters_on_refs(
            engine, actor="A", object_refs=[other.ref], counter_name="+1/+1", amount=1, reason="one on other",
        )
        self.assertEqual(1, other.counters.get("+1/+1", 0))
        place_counters_on_refs(
            engine, actor="A", object_refs=[mowu.ref], counter_name="shield", amount=1, reason="shield on mowu",
        )
        self.assertEqual(1, mowu.counters.get("shield", 0))
        session.initial_checkpoint = checkpoint_envelope(session.state)
        assert_fixture_replays(self, session, self.db, "mowu_loyal_companion")

    def test_mowu_rejects_conflicting_source_flags_and_missing_capability(self) -> None:
        ok, blockers = self._strict_bind_ok("Mowu, Loyal Companion")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Mowu, Loyal Companion", _registry_without("counter.placement.quantity_replacement"),
        )
        self.assertFalse(ok_missing)

        handler = CounterQuantityReplacementV2Handler()
        descriptor = {
            "handler_id": handler.handler_id,
            "schema_version": handler.schema_version,
            "event": "place_counters",
            "condition": {
                "counter_type": "+1/+1",
                "target_controller_relation": "source_controller",
                "target_types_all": ["creature"],
                ONLY_QUANTITY_REPLACEMENT_SOURCE_FIELD: True,
                EXCLUDE_QUANTITY_REPLACEMENT_SOURCE_FIELD: True,
            },
            "modification": {"multiplier": 1, "additional": 1},
        }
        with self.assertRaises(SemanticNodeError):
            handler.validate(descriptor)

    # ------------------------------------------------------------------
    # 3. Tyrant Guard
    # ------------------------------------------------------------------
    def test_tyrant_guard_grants_hexproof_indestructible_without_prevention_shields(self) -> None:
        session = self._session(70103)
        engine = session.engine
        guard = add_fixture_permanent(engine, self.db, seat="A", name="Tyrant Guard", ref="guard")
        countered = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="tg_c")
        bare = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="tg_n")
        artifact = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="tg_art")
        place_counters_on_refs(
            engine, actor="A", object_refs=[countered.ref, artifact.ref],
            counter_name="+1/+1", amount=1, reason="setup tg counters",
        )
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate = next(row["id"] for row in actions if row["id"].startswith(f"activate:{guard.ref}:"))
        result = session.act("pilot:A", {"action_id": activate})
        self.assertTrue(result.ok, result.summary)
        self._drain_stack(session)

        self.assertNotIn(guard.object_id, engine.state.players["A"].zones["battlefield"])
        kw_c = {k.casefold() for k in engine._effective_card_data(countered).get("keywords", [])}
        kw_n = {k.casefold() for k in engine._effective_card_data(bare).get("keywords", [])}
        kw_a = {k.casefold() for k in engine._effective_card_data(artifact).get("keywords", [])}
        self.assertTrue({"hexproof", "indestructible"} <= kw_c, kw_c)
        self.assertFalse("hexproof" in kw_n or "indestructible" in kw_n, kw_n)
        self.assertFalse("hexproof" in kw_a or "indestructible" in kw_a, kw_a)
        shields = getattr(engine.state, "damage_prevention_shields", ())
        self.assertEqual(0, len(shields))
        assert_fixture_replays(self, session, self.db, "tyrant_guard")

    def test_tyrant_guard_fail_closed_missing_capability(self) -> None:
        ok, blockers = self._strict_bind_ok("Tyrant Guard")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Tyrant Guard", _registry_without("activation.source_zone_change.fixed"),
        )
        self.assertFalse(ok_missing)

    # ------------------------------------------------------------------
    # 4. Horses of the Bruinen
    # ------------------------------------------------------------------
    def test_horses_of_the_bruinen_bounces_two_scries_and_tempts(self) -> None:
        session = self._session(70104)
        engine = session.engine
        spell = self._add_card(session, "Horses of the Bruinen", seat="A", zone="hand", ref="horses2")
        target1 = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="hb_t1")
        target2 = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="hb_t2")
        self._ready_mana(session, "A", {"U": 2, "C": 3})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        result = session.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [target1.ref, target2.ref]},
        )
        self.assertTrue(result.ok, result.summary)
        self._drain_stack(session)

        self.assertEqual(0, len(engine.state.players["B"].zones["battlefield"]))
        self.assertEqual(2, sum(
            1 for oid in engine.state.players["B"].zones["hand"]
            if engine.state.cards[oid].printed_name == "Grizzly Bears"
        ))
        ring = current_ring_state(engine, "A")
        self.assertIsNotNone(ring)
        self.assertEqual(1, ring.temptation_count)
        assert_fixture_replays(self, session, self.db, "horses_of_the_bruinen_two")

    def test_horses_of_the_bruinen_zero_targets_and_missing_ring_cap_fails(self) -> None:
        ok, blockers = self._strict_bind_ok("Horses of the Bruinen")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Horses of the Bruinen", _registry_without("designation.ring.temptation"),
        )
        self.assertFalse(ok_missing)

        session = self._session(70105)
        engine = session.engine
        spell = self._add_card(session, "Horses of the Bruinen", seat="A", zone="hand", ref="horses0")
        self._ready_mana(session, "A", {"U": 2, "C": 3})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        result = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": []})
        self.assertTrue(result.ok, result.summary)
        self._drain_stack(session)
        ring = current_ring_state(engine, "A")
        self.assertIsNotNone(ring)
        self.assertEqual(1, ring.temptation_count)
        assert_fixture_replays(self, session, self.db, "horses_of_the_bruinen_zero")

    def _advance_to_end_step(self, session) -> None:
        for _ in range(40):
            if (session.state.phase, session.state.step) == ("ending", "end_step"):
                return
            if session.state.pending_decision and session.state.pending_decision.kind == "priority":
                pass_current(session)
            else:
                self.fail(f"Unexpected decision while advancing: {session.state.pending_decision!r}")
        self.fail("Did not reach end step")

    # ------------------------------------------------------------------
    # 5. Sabertooth Mauler
    # ------------------------------------------------------------------
    def test_sabertooth_mauler_end_step_requires_creature_death(self) -> None:
        # Case A: no creature died this turn -> stays tapped with 0 counters.
        session_no = self._session(70106)
        engine_no = session_no.engine
        mauler_no = add_fixture_permanent(engine_no, self.db, seat="A", name="Sabertooth Mauler", ref="mauler_no")
        mauler_no.tapped = True
        prepare_fixture_main_phase(session_no, "A")
        self._advance_to_end_step(session_no)
        self._drain_stack(session_no)
        self.assertEqual(0, mauler_no.counters.get("+1/+1", 0))
        self.assertTrue(mauler_no.tapped)

        # Case B: a creature died this turn -> gets +1/+1 counter and untaps.
        session_yes = self._session(70107)
        engine_yes = session_yes.engine
        mauler_yes = add_fixture_permanent(engine_yes, self.db, seat="A", name="Sabertooth Mauler", ref="mauler_yes")
        mauler_yes.tapped = True
        victim = add_fixture_permanent(engine_yes, self.db, seat="B", name="Grizzly Bears", ref="victim")
        prepare_fixture_main_phase(session_yes, "A")
        engine_yes.move_card(victim.object_id, "graveyard", reason="test death", semantic_events=True)
        session_yes.initial_checkpoint = checkpoint_envelope(session_yes.state)
        self._advance_to_end_step(session_yes)
        self._drain_stack(session_yes)
        self.assertEqual(1, mauler_yes.counters.get("+1/+1", 0))
        self.assertFalse(mauler_yes.tapped)
        assert_fixture_replays(self, session_yes, self.db, "sabertooth_mauler")

    def test_sabertooth_mauler_fail_closed_missing_untap_cap_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Sabertooth Mauler")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Sabertooth Mauler", _registry_without("permanent.untap.effect"),
        )
        self.assertFalse(ok_missing)

        altered = replace(
            self.db.lookup("Sabertooth Mauler"),
            oracle_id="00000000-0000-4000-8000-000000b70105",
            name="Altered Mauler",
            oracle_text="At the beginning of your end step, if a creature died this turn, put two +1/+1 counters on this creature and untap it.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
