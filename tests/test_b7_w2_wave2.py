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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_dual_damage_model import FixedTargetControllerDamageSpec
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.resolution_conditions import controller_damage_result_is_fixed
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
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


class Batch7Wave2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Batch 7 Wave 2 Deck",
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
        for _ in range(30):
            decision = session.state.pending_decision
            if decision is None:
                return
            if decision.kind == "priority":
                if not session.state.stack:
                    return
                pass_current(session)
            elif decision.kind == "trigger.order":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                triggers = ctx.get("triggers") or ctx.get("items") or []
                order = [row["id"] for row in triggers]
                res = session.act(principal, {"action_id": "order", "order": order})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind while draining stack: {decision.kind!r}")
        self.fail("Stack did not finish resolving")

    def _advance_to_step(self, session, target_phase: str, target_step: str) -> None:
        for _ in range(40):
            if (session.state.phase, session.state.step) == (target_phase, target_step):
                return
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "priority":
                pass_current(session)
            else:
                self.fail(f"Unexpected decision advancing to {(target_phase, target_step)}: {decision!r}")
        self.fail(f"Did not reach {(target_phase, target_step)}")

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

    # ------------------------------------------------------------------
    # 1. Chandra's Outrage
    # ------------------------------------------------------------------
    def test_chandras_outrage_damages_opponent_creature_and_its_controller(self) -> None:
        session = self._session(72101)
        engine = session.engine
        spell = self._add_card(session, "Chandra's Outrage", seat="A", zone="hand", ref="outrage_opp")
        giant = add_fixture_permanent(engine, self.db, seat="B", name="Hill Giant", ref="b_giant")
        self._ready_mana(session, "A", {"R": 2, "C": 2})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        result = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [giant.ref]})
        self.assertTrue(result.ok, result.summary)
        self._drain_stack(session)

        self.assertNotIn(giant.object_id, engine.state.players["B"].zones["battlefield"])
        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual(40, engine.state.players["A"].life)
        assert_fixture_replays(self, session, self.db, "chandras_outrage_opp")

    def test_chandras_outrage_damages_own_controller_when_targeting_own_creature(self) -> None:
        session = self._session(72102)
        engine = session.engine
        spell = self._add_card(session, "Chandra's Outrage", seat="A", zone="hand", ref="outrage_own")
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="a_bear")
        self._ready_mana(session, "A", {"R": 2, "C": 2})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        result = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [bear.ref]})
        self.assertTrue(result.ok, result.summary)
        self._drain_stack(session)

        self.assertNotIn(bear.object_id, engine.state.players["A"].zones["battlefield"])
        self.assertEqual(38, engine.state.players["A"].life)
        self.assertEqual(40, engine.state.players["B"].life)
        assert_fixture_replays(self, session, self.db, "chandras_outrage_own")

    def test_chandras_outrage_fail_closed_descriptor_cap_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Chandra's Outrage")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Chandra's Outrage", _registry_downgrading("damage.batch.fixed_target_and_controller"),
        )
        self.assertFalse(ok_missing)

        with self.assertRaises(ValueError):
            FixedTargetControllerDamageSpec.from_dict(
                {"schema_version": 2, "target_amount": 4, "controller_amount": 2, "recipient": "owner"},
            )
        with self.assertRaises(ValueError):
            FixedTargetControllerDamageSpec.from_dict(
                {"schema_version": 3, "target_amount": 4, "controller_amount": 2, "recipient": "target_controller"},
            )

        altered = replace(
            self.db.lookup("Chandra's Outrage"),
            oracle_id="00000000-0000-4000-8000-000000b70201",
            name="Altered Outrage",
            oracle_text="Altered Outrage deals 4 damage to any target and 2 damage to that creature's controller.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 2. Gloom Sower
    # ------------------------------------------------------------------
    def test_gloom_sower_drains_blocking_creatures_controller(self) -> None:
        session = self._session(72103)
        engine = session.engine
        sower = add_fixture_permanent(engine, self.db, seat="A", name="Gloom Sower", ref="sower")
        blocker = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="b_blocker")
        sower.entered_battlefield_turn_sequence = 0
        sower.acquired_control_turn_count = 0
        blocker.entered_battlefield_turn_sequence = 0
        blocker.acquired_control_turn_count = 0
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        self._advance_to_step(session, "combat", "declare_attackers")
        atk = session.act("pilot:A", {"action_id": "attack", "attackers": {sower.ref: "B"}})
        self.assertTrue(atk.ok, atk.summary)
        self._advance_to_step(session, "combat", "declare_blockers")
        blk = session.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: sower.ref}})
        self.assertTrue(blk.ok, blk.summary)
        self._drain_stack(session)

        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual(42, engine.state.players["A"].life)
        assert_fixture_replays(self, session, self.db, "gloom_sower_blocked")

    def test_gloom_sower_unblocked_and_fail_closed(self) -> None:
        ok, blockers = self._strict_bind_ok("Gloom Sower")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Gloom Sower", _registry_downgrading("trigger.event.block_pair_counterpart"),
        )
        self.assertFalse(ok_missing)

        session = self._session(72104)
        engine = session.engine
        sower = add_fixture_permanent(engine, self.db, seat="A", name="Gloom Sower", ref="sower_u")
        other = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="b_stay_back")
        sower.entered_battlefield_turn_sequence = 0
        sower.acquired_control_turn_count = 0
        other.entered_battlefield_turn_sequence = 0
        other.acquired_control_turn_count = 0
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        self._advance_to_step(session, "combat", "declare_attackers")
        atk = session.act("pilot:A", {"action_id": "attack", "attackers": {sower.ref: "B"}})
        self.assertTrue(atk.ok, atk.summary)
        self._advance_to_step(session, "combat", "declare_blockers")
        blk = session.act("pilot:B", {"action_id": "block", "blocks": {}})
        self.assertTrue(blk.ok, blk.summary)
        self._drain_stack(session)

        self.assertEqual(40, engine.state.players["A"].life)
        self.assertEqual(40, engine.state.players["B"].life)
        assert_fixture_replays(self, session, self.db, "gloom_sower_unblocked")

    # ------------------------------------------------------------------
    # 3. Sarkhan's Rage
    # ------------------------------------------------------------------
    def test_sarkhans_rage_deals_self_damage_without_dragon_and_skips_with_dragon(self) -> None:
        # Case A: no Dragon -> deals 5 to B and 2 to A.
        session_no = self._session(72105)
        eng_no = session_no.engine
        spell_no = self._add_card(session_no, "Sarkhan's Rage", seat="A", zone="hand", ref="sr_no")
        self._ready_mana(session_no, "A", {"R": 1, "C": 4})
        prepare_fixture_main_phase(session_no, "A")
        session_no.initial_checkpoint = checkpoint_envelope(session_no.state)

        res_no = session_no.act("pilot:A", {"action_id": f"cast:{spell_no.ref}", "targets": ["B"]})
        self.assertTrue(res_no.ok, res_no.summary)
        self._drain_stack(session_no)
        self.assertEqual(35, eng_no.state.players["B"].life)
        self.assertEqual(38, eng_no.state.players["A"].life)
        assert_fixture_replays(self, session_no, self.db, "sarkhans_rage_no_dragon")

        # Case B: controls a Dragon -> deals 5 to B and 0 to A.
        session_yes = self._session(72106)
        eng_yes = session_yes.engine
        spell_yes = self._add_card(session_yes, "Sarkhan's Rage", seat="A", zone="hand", ref="sr_yes")
        add_fixture_permanent(eng_yes, self.db, seat="A", name="Shivan Dragon", ref="a_dragon")
        self._ready_mana(session_yes, "A", {"R": 1, "C": 4})
        prepare_fixture_main_phase(session_yes, "A")
        session_yes.initial_checkpoint = checkpoint_envelope(session_yes.state)

        res_yes = session_yes.act("pilot:A", {"action_id": f"cast:{spell_yes.ref}", "targets": ["B"]})
        self.assertTrue(res_yes.ok, res_yes.summary)
        self._drain_stack(session_yes)
        self.assertEqual(35, eng_yes.state.players["B"].life)
        self.assertEqual(40, eng_yes.state.players["A"].life)
        assert_fixture_replays(self, session_yes, self.db, "sarkhans_rage_with_dragon")

    def test_sarkhans_rage_fail_closed_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Sarkhan's Rage")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Sarkhan's Rage", _registry_downgrading("damage.amount.positive"),
        )
        self.assertFalse(ok_missing)

        self.assertFalse(
            controller_damage_result_is_fixed(
                ({"op": "damage", "source": "$source", "target": "$target.0", "amount": 2},),
                ("cr-120-damage",),
            )
        )
        self.assertFalse(
            controller_damage_result_is_fixed(
                ({"op": "damage", "source": "$source", "target": "$controller", "amount": 0},),
                ("cr-120-damage",),
            )
        )

    # ------------------------------------------------------------------
    # 4. Vodalian Wave-Knight
    # ------------------------------------------------------------------
    def test_vodalian_wave_knight_puts_one_counter_on_each_other_merfolk_or_knight(self) -> None:
        session = self._session(72107)
        engine = session.engine
        source = add_fixture_permanent(engine, self.db, seat="A", name="Vodalian Wave-Knight", ref="vwk_src")
        other_both = add_fixture_permanent(engine, self.db, seat="A", name="Vodalian Wave-Knight", ref="vwk_other")
        merfolk = add_fixture_permanent(engine, self.db, seat="A", name="Merfolk of the Pearl Trident", ref="a_merfolk")
        knight = add_fixture_permanent(engine, self.db, seat="A", name="White Knight", ref="a_knight")
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="a_bear_v")
        opp_merfolk = add_fixture_permanent(engine, self.db, seat="B", name="Merfolk of the Pearl Trident", ref="b_merfolk")
        draw_spell = self._add_card(session, "Divination", seat="A", zone="hand", ref="div_vwk")
        self._ready_mana(session, "A", {"U": 1, "C": 2})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{draw_spell.ref}"})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        self.assertEqual(2, source.counters.get("+1/+1", 0))      # 2 draws * 1 from vwk_other!
        self.assertEqual(2, other_both.counters.get("+1/+1", 0))  # 2 draws * 1 (NOT 2x!) from source!
        self.assertEqual(4, merfolk.counters.get("+1/+1", 0))     # 2 draws * 2 wave-knights!
        self.assertEqual(4, knight.counters.get("+1/+1", 0))      # 2 draws * 2 wave-knights!
        self.assertEqual(0, bear.counters.get("+1/+1", 0))
        self.assertEqual(0, opp_merfolk.counters.get("+1/+1", 0))
        assert_fixture_replays(self, session, self.db, "vodalian_wave_knight_pair")

    def test_vodalian_wave_knight_fail_closed_and_single_source_count(self) -> None:
        ok, blockers = self._strict_bind_ok("Vodalian Wave-Knight")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Vodalian Wave-Knight", _registry_downgrading("counter.producer.fixed_effect"),
        )
        self.assertFalse(ok_missing)

        # Single Vodalian Wave-Knight does NOT put a counter on itself.
        session = self._session(72108)
        engine = session.engine
        source = add_fixture_permanent(engine, self.db, seat="A", name="Vodalian Wave-Knight", ref="vwk_solo")
        merfolk = add_fixture_permanent(engine, self.db, seat="A", name="Merfolk of the Pearl Trident", ref="solo_m")
        knight = add_fixture_permanent(engine, self.db, seat="A", name="White Knight", ref="solo_k")
        draw_spell = self._add_card(session, "Divination", seat="A", zone="hand", ref="div_solo")
        self._ready_mana(session, "A", {"U": 1, "C": 2})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{draw_spell.ref}"})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)
        self.assertEqual(0, source.counters.get("+1/+1", 0))
        self.assertEqual(2, merfolk.counters.get("+1/+1", 0))
        self.assertEqual(2, knight.counters.get("+1/+1", 0))
        assert_fixture_replays(self, session, self.db, "vodalian_wave_knight_solo")

        altered = replace(
            self.db.lookup("Vodalian Wave-Knight"),
            oracle_id="00000000-0000-4000-8000-000000b70204",
            name="Altered Wave-Knight",
            oracle_text="Whenever you draw a card, put a +1/+1 counter on each other Merfolk and Knight you control.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
