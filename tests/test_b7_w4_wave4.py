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
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.source_protection_choice_shapes import (
    validate_white_creature_protection_result,
    white_creature_protection_result,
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


class Batch7Wave4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Batch 7 Wave 4 Deck",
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
        for _ in range(35):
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
                res = session.act(principal, {"action_id": "order", "order": [row["id"] for row in triggers]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind: {decision.kind!r}")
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
    # 1. Akroma's Blessing
    # ------------------------------------------------------------------
    def test_b7w4_akromas_blessing_protects_all_controlled_creatures_including_nonwhite(self) -> None:
        session = self._session(74101)
        engine = session.engine
        spell = self._add_card(session, "Akroma's Blessing", seat="A", zone="hand", ref="akroma_s")
        green_bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="ak_green")
        white_knight = add_fixture_permanent(engine, self.db, seat="A", name="White Knight", ref="ak_white")
        opp_bear = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="ak_opp")
        self._ready_mana(session, "A", {"W": 1, "C": 2})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{spell.ref}"})
        self.assertTrue(res.ok, res.summary)
        chose = False
        for _ in range(10):
            dec = session.state.pending_decision
            if dec is None:
                break
            if dec.kind == "priority":
                pass_current(session)
            elif dec.kind == "semantic.choice":
                pick = session.act("pilot:A", {"action_id": "choose", "option": "R"})
                self.assertTrue(pick.ok, pick.summary)
                chose = True
                break
            else:
                self.fail(f"Unexpected decision: {dec.kind!r}")
        self.assertTrue(chose)
        self._drain_stack(session)

        def _has_pro_red(card) -> bool:
            fragments = engine._effective_card_data(card).get("ability_fragments") or ()
            return any(
                isinstance(f, dict)
                and f.get("kind") == "protection"
                and isinstance(f.get("value"), dict)
                and f["value"].get("quality_kind") == "color"
                and f["value"].get("quality") == "R"
                for f in fragments
            )

        for card in (green_bear, white_knight):
            self.assertTrue(_has_pro_red(card), f"{card.ref} missing protection from R")
        self.assertFalse(_has_pro_red(opp_bear), "opponent creature must not gain protection")
        assert_fixture_replays(self, session, self.db, "akromas_blessing_red")

    def test_b7w4_akromas_blessing_fail_closed_validation_and_capability(self) -> None:
        ok, blockers = self._strict_bind_ok("Akroma's Blessing")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Akroma's Blessing", _registry_downgrading("continuous.resolution.white_creature_protection_choice"),
        )
        self.assertFalse(ok_missing)

        with self.assertRaises(ValueError):
            validate_white_creature_protection_result(
                white_creature_protection_result("R", "B", white_only=False), "A", white_only=False,
            )
        with self.assertRaises(ValueError):
            validate_white_creature_protection_result(
                white_creature_protection_result("Z", "A", white_only=False), "A", white_only=False,
            )
        altered = replace(
            self.db.lookup("Akroma's Blessing"),
            oracle_id="00000000-0000-4000-8000-000000b70401",
            name="Altered Blessing",
            oracle_text="Choose a color. Creatures you don't control gain protection from the chosen color until end of turn.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 2. Sanguine Indulgence
    # ------------------------------------------------------------------
    def test_b7w4_sanguine_indulgence_reduces_cost_only_after_gaining_3_life(self) -> None:
        # Case A: 2 life gained -> NOT reduced; {B} fails, {3}{B} needed.
        session_2 = self._session(74102)
        eng_2 = session_2.engine
        spell_2 = self._add_card(session_2, "Sanguine Indulgence", seat="A", zone="hand", ref="si_2")
        gy_2 = self._add_card(session_2, "Grizzly Bears", seat="A", zone="graveyard", ref="si_gy_2")
        heal_2 = self._add_card(session_2, "Chaplain's Blessing", seat="A", zone="hand", ref="si_heal_2")
        from quorune.semantic_runtime.intents import LifeChangeIntent

        self._ready_mana(session_2, "A", {"B": 1, "W": 1})
        prepare_fixture_main_phase(session_2, "A")
        eng_2.apply_life_change_intent(LifeChangeIntent(actor="A", player="A", amount=2, reason="setup 2 life"))
        denied = session_2.act("pilot:A", {"action_id": f"cast:{spell_2.ref}", "targets": [gy_2.ref]})
        self.assertFalse(denied.ok)

        # Case B: gain 5 life with real Chaplain's Blessing -> cost drops from {3}{B} to {B}!
        session_yes = self._session(74103)
        eng_yes = session_yes.engine
        spell_yes = self._add_card(session_yes, "Sanguine Indulgence", seat="A", zone="hand", ref="si_yes")
        gy_yes = self._add_card(session_yes, "Grizzly Bears", seat="A", zone="graveyard", ref="si_gy_yes")
        heal_yes = self._add_card(session_yes, "Chaplain's Blessing", seat="A", zone="hand", ref="si_heal_yes")
        self._ready_mana(session_yes, "A", {"W": 1, "B": 1})
        prepare_fixture_main_phase(session_yes, "A")
        session_yes.initial_checkpoint = checkpoint_envelope(session_yes.state)

        r_heal = session_yes.act("pilot:A", {"action_id": f"cast:{heal_yes.ref}"})
        self.assertTrue(r_heal.ok, r_heal.summary)
        self._drain_stack(session_yes)
        self.assertEqual(45, eng_yes.state.players["A"].life)

        r_si = session_yes.act("pilot:A", {"action_id": f"cast:{spell_yes.ref}", "targets": [gy_yes.ref]})
        self.assertTrue(r_si.ok, r_si.summary)
        self._drain_stack(session_yes)
        self.assertEqual(1, sum(
            1 for oid in eng_yes.state.players["A"].zones["hand"]
            if eng_yes.state.cards[oid].printed_name == "Grizzly Bears"
        ))
        assert_fixture_replays(self, session_yes, self.db, "sanguine_indulgence_reduced")

    def test_b7w4_sanguine_indulgence_fail_closed_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Sanguine Indulgence")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Sanguine Indulgence", _registry_downgrading("continuous.characteristics.fixed_public_state"),
        )
        self.assertFalse(ok_missing)

        altered = replace(
            self.db.lookup("Sanguine Indulgence"),
            oracle_id="00000000-0000-4000-8000-000000b70402",
            name="Altered Indulgence",
            oracle_text="This spell costs {3} less to cast if you've gained 3 or more life last turn.\nReturn up to two target creature cards from your graveyard to your hand.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 3. Oran-Rief Ooze
    # ------------------------------------------------------------------
    def test_b7w4_oran_rief_ooze_counters_only_attacking_creatures_with_plus_one_counter(self) -> None:
        session = self._session(74104)
        engine = session.engine
        ooze = add_fixture_permanent(engine, self.db, seat="A", name="Oran-Rief Ooze", ref="oro_src")
        atk_with = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="oro_atk_c")
        atk_bare = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="oro_atk_n")
        stay_with = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="oro_stay_c")
        for c in (ooze, atk_with, atk_bare, stay_with):
            c.entered_battlefield_turn_sequence = 0
            c.acquired_control_turn_count = 0
        place_counters_on_refs(
            engine, actor="A", object_refs=[ooze.ref, atk_with.ref, stay_with.ref],
            counter_name="+1/+1", amount=1, reason="setup ooze counters",
        )
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        self._advance_to_step(session, "combat", "declare_attackers")
        atk = session.act(
            "pilot:A",
            {"action_id": "attack", "attackers": {ooze.ref: "B", atk_with.ref: "B", atk_bare.ref: "B"}},
        )
        self.assertTrue(atk.ok, atk.summary)
        self._drain_stack(session)

        self.assertEqual(2, ooze.counters.get("+1/+1", 0))
        self.assertEqual(2, atk_with.counters.get("+1/+1", 0))
        self.assertEqual(0, atk_bare.counters.get("+1/+1", 0))
        self.assertEqual(1, stay_with.counters.get("+1/+1", 0))
        assert_fixture_replays(self, session, self.db, "oran_rief_ooze_attack")

    def test_b7w4_oran_rief_ooze_fail_closed_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Oran-Rief Ooze")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Oran-Rief Ooze", _registry_downgrading("counter.producer.fixed_effect"),
        )
        self.assertFalse(ok_missing)

        altered = replace(
            self.db.lookup("Oran-Rief Ooze"),
            oracle_id="00000000-0000-4000-8000-000000b70403",
            name="Altered Ooze",
            oracle_text="Whenever this creature attacks, put a +1/+1 counter on each blocking creature with a +1/+1 counter on it.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
