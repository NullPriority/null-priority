"""Stage B E2E tests for P2 Batch ``p2-b3-02`` (``p2-sb-62``).

Covers:
1. The Sixth Doctor (``49cb8d81-d8a0-4ae7-9750-6788a3e9c81b``)
2. The Toymaker's Trap (``8e93ea21-5e3f-448e-a175-96c8438c328e``)
"""

from __future__ import annotations

import copy
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.p2_b3_02_choices import (
    ToymakersTrapGuessChoiceHandler,
    ToymakersTrapOpponentChoiceHandler,
    ToymakersTrapSecretChoiceHandler,
)
from quorune.semantic_runtime.p2_b3_02_runtime import (
    P2_B3_02_ORACLE_IDS,
    THE_SIXTH_DOCTOR_COPY_OP,
    THE_SIXTH_DOCTOR_NAME,
    THE_SIXTH_DOCTOR_ORACLE_ID,
    THE_SIXTH_DOCTOR_SNAPSHOT_CONTEXT,
    THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION,
    THE_TOYMAKERS_TRAP_GUESS_OP,
    THE_TOYMAKERS_TRAP_NAME,
    THE_TOYMAKERS_TRAP_ORACLE_ID,
    THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT,
    THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP,
    THE_TOYMAKERS_TRAP_UPKEEP_OP,
    TheSixthDoctorCopyIntent,
    ToymakersTrapOpponentPickedIntent,
    ToymakersTrapResolveGuessIntent,
    ToymakersTrapSecretChosenIntent,
    bind_p2_b3_02_effect,
    capture_spell_copy_snapshot_p2_b3_02,
    execute_p2_b3_02_intent,
    is_historic_type_line_p2_b3_02,
    record_sixth_doctor_triggered_this_turn,
    sixth_doctor_has_triggered_this_turn,
    strip_legendary_characteristics_p2_b3_02,
    toymakers_trap_available_numbers,
    toymakers_trap_chosen_numbers,
)
from quorune.characteristic_evaluation import type_parts

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_02.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_62.json"


def _db_path() -> str:
    env_path = os.environ.get("MTG_CARD_DB")
    if env_path and Path(env_path).exists():
        return env_path
    fallback = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")
    if fallback.exists():
        return str(fallback)
    raise unittest.SkipTest("MTG_CARD_DB not available")


def _make_engine(seats: tuple[str, ...] = ("A", "B"), *, game_id: str = "p2-sb-62-game") -> CommanderEngine:
    db = CardDatabase(_db_path())
    engine = CommanderEngine(db, list(seats), game_id=game_id)
    for seat in seats:
        player = engine.state.players[seat]
        player.life = 40
        for i in range(5):
            ref = engine._next_ref("O")
            oid = engine._stable_runtime_id("card", f"{seat}-lib-{i}")
            card = CardInstance(
                object_id=oid,
                ref=ref,
                oracle_id="00000000-0000-0000-0000-000000000000",
                printed_name="Swamp",
                owner=seat,
                controller=seat,
                zone="library",
                zone_timestamp=engine._next_zone_timestamp(),
                known_to=[],
                revealed_to=[],
            )
            engine.state.cards[oid] = card
            player.zones["library"].append(oid)
    return engine


def _place_permanent(engine: CommanderEngine, seat: str, name: str, *, oracle_id: str | None = None) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("O")
    oid = engine._stable_runtime_id("card", f"{seat}-{name}-{ref}")
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id or rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["battlefield"].append(oid)
    return card


def _place_spell_on_stack(engine: CommanderEngine, seat: str, name: str) -> tuple[CardInstance, StackItem]:
    rec = engine.card_db.lookup(name)
    card_ref = engine._next_ref("O")
    card_oid = engine._stable_runtime_id("card", f"{seat}-spell-{card_ref}")
    card = CardInstance(
        object_id=card_oid,
        ref=card_ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="stack",
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card_oid] = card
    engine.state.stack_card_ids.append(card_oid) if hasattr(engine.state, "stack_card_ids") else None
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=seat,
        label=rec.name,
        card_object_id=card_oid,
        visibility=list(engine.seats),
    )
    engine.state.stack.append(item)
    return card, item


def _make_trigger_item(engine: CommanderEngine, seat: str, source: CardInstance, *, extra_context: dict | None = None) -> StackItem:
    ref = engine._next_ref("S")
    ctx = {
        "currently_resolving": True,
        "source_logical_object_id": source.logical_object_id,
        "source_ref": source.ref,
    }
    if extra_context:
        ctx.update(extra_context)
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=seat,
        label=f"{source.printed_name} trigger",
        card_object_id=None,
        source_object_id=source.object_id,
        visibility=list(engine.seats),
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def _choice_ctx(engine: CommanderEngine, actor: str, stack_controller: str) -> SimpleNamespace:
    query = SimpleNamespace(
        active_seats=tuple(engine.seats),
    )
    return SimpleNamespace(
        actor=actor,
        stack_controller=stack_controller,
        query=query,
    )


class P2Sb62WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_oracle_ids_and_registry_p2_sb_62(self) -> None:
        raw_spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        self.assertEqual(len(raw_spec["handlers"]), 2)
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                if "exact_material" in node["match"]:
                    self.assertNotIn("(", node["match"]["exact_material"])
                    self.assertNotIn(")", node["match"]["exact_material"])

        db = CardDatabase(_db_path())
        for name, expected_oid in P2_B3_02_ORACLE_IDS.items():
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces), 1)
            self.assertEqual(len(ir.faces[0].nodes), 1)

        registry = default_semantic_choice_registry()
        for op in (THE_TOYMAKERS_TRAP_UPKEEP_OP, THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP, THE_TOYMAKERS_TRAP_GUESS_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")

    def test_cap_fragment_schema_p2_sb_62(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_62.json not present in git checkout")
        raw = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["bundle"], "p2-sb-62")
        self.assertEqual(len(raw["capabilities"]), 2)
        for cap in raw["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            self.assertEqual(cap["status"], "tested")
            self.assertIn("id", cap)
            self.assertIn("official_rules", cap)
            self.assertIn("implementation_components", cap)
            self.assertIn("positive_tests", cap)
            self.assertIn("negative_tests", cap)
            self.assertIn("privacy_tests", cap)
            self.assertIn("replay_tests", cap)
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
        base = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        existing_ids = {c["id"] for c in base["capabilities"]}
        merged = dict(base)
        merged["capabilities"] = list(base["capabilities"]) + [
            c for c in raw["capabilities"] if c["id"] not in existing_ids
        ]
        reg = CapabilityRegistry(merged)
        self.assertIsNotNone(reg)


class P2Sb62TheSixthDoctorTests(unittest.TestCase):
    def test_historic_and_strip_legendary_helpers_p2_sb_62(self) -> None:
        self.assertTrue(is_historic_type_line_p2_b3_02("Artifact"))
        self.assertTrue(is_historic_type_line_p2_b3_02("Legendary Creature — Time Lord Doctor"))
        self.assertTrue(is_historic_type_line_p2_b3_02("Enchantment — Saga"))
        self.assertFalse(is_historic_type_line_p2_b3_02("Creature — Human"))
        self.assertFalse(is_historic_type_line_p2_b3_02("Instant"))
        self.assertFalse(is_historic_type_line_p2_b3_02("Sorcery"))

        cleaned = strip_legendary_characteristics_p2_b3_02({
            "name": "The Sixth Doctor",
            "type_line": "Legendary Creature — Time Lord Doctor",
            "supertypes": ["legendary"],
        })
        self.assertEqual(cleaned["type_line"], "Creature — Time Lord Doctor")
        self.assertEqual(cleaned["supertypes"], [])
        _, _, supertypes = type_parts(cleaned["type_line"])
        self.assertNotIn("legendary", supertypes)

    def test_copy_live_legendary_spell_nonlegendary_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        doctor = _place_permanent(engine, "A", THE_SIXTH_DOCTOR_NAME, oracle_id=THE_SIXTH_DOCTOR_ORACLE_ID)
        # Cast a legendary artifact/creature spell (use The Sixth Doctor's own record for a guaranteed legendary spell).
        _, spell_item = _place_spell_on_stack(engine, "A", THE_SIXTH_DOCTOR_NAME)
        trigger_item = _make_trigger_item(
            engine, "A", doctor, extra_context={"source_stack": spell_item.ref},
        )
        bound = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_SIXTH_DOCTOR_COPY_OP, "p2_b3_02_version": 1})
        self.assertIsNotNone(bound)
        intent = TheSixthDoctorCopyIntent(
            actor="A",
            stack_ref=trigger_item.ref,
            source_stack_ref=bound["source_stack_ref"],
            source_object_id=doctor.object_id,
            source_logical_object_id=doctor.logical_object_id,
            spell_snapshot=bound["spell_snapshot"],
        )
        actor, result = execute_p2_b3_02_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertTrue(result["copied"])
        self.assertTrue(result["nonlegendary"])
        self.assertFalse(result["lki"])

        copy_item = next(s for s in engine.state.stack if s.ref == result["copy_stack_ref"])
        self.assertEqual(copy_item.kind, "spell_copy")
        copy_card = engine.state.cards[copy_item.card_object_id]
        copy_chars = copy_card.annotations.get("object_characteristics") or copy_card.annotations.get("copy_overrides") or {}
        if "type_line" in copy_chars:
            _, _, supertypes = type_parts(copy_chars["type_line"])
            self.assertNotIn("legendary", supertypes)

    def test_copy_from_lki_snapshot_when_original_left_stack_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        doctor = _place_permanent(engine, "A", THE_SIXTH_DOCTOR_NAME, oracle_id=THE_SIXTH_DOCTOR_ORACLE_ID)
        _, spell_item = _place_spell_on_stack(engine, "A", THE_SIXTH_DOCTOR_NAME)
        snap = capture_spell_copy_snapshot_p2_b3_02(engine, spell_item)
        # Simulate original spell countered / removed from stack before trigger resolves.
        engine.state.stack.remove(spell_item)

        trigger_item = _make_trigger_item(
            engine,
            "A",
            doctor,
            extra_context={
                "source_stack": spell_item.ref,
                THE_SIXTH_DOCTOR_SNAPSHOT_CONTEXT: snap,
            },
        )
        bound = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_SIXTH_DOCTOR_COPY_OP, "p2_b3_02_version": 1})
        intent = TheSixthDoctorCopyIntent(
            actor="A",
            stack_ref=trigger_item.ref,
            source_stack_ref=bound["source_stack_ref"],
            source_object_id=doctor.object_id,
            source_logical_object_id=doctor.logical_object_id,
            spell_snapshot=bound["spell_snapshot"],
        )
        _, result = execute_p2_b3_02_intent(engine, intent)
        self.assertTrue(result["copied"])
        self.assertTrue(result["nonlegendary"])
        self.assertTrue(result["lki"])
        copy_item = next(s for s in engine.state.stack if s.ref == result["copy_stack_ref"])
        self.assertEqual(copy_item.kind, "spell_copy")

    def test_once_per_turn_tracking_and_reset_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        doctor = _place_permanent(engine, "A", THE_SIXTH_DOCTOR_NAME, oracle_id=THE_SIXTH_DOCTOR_ORACLE_ID)
        engine.state.turn_number = 1
        engine.state.active_seat = "A"
        self.assertFalse(sixth_doctor_has_triggered_this_turn(engine, doctor))
        record_sixth_doctor_triggered_this_turn(engine, doctor)
        self.assertTrue(sixth_doctor_has_triggered_this_turn(engine, doctor))

        # Opponent's turn resets once-per-turn window.
        engine.state.active_seat = "B"
        self.assertFalse(sixth_doctor_has_triggered_this_turn(engine, doctor))
        # Next turn resets too.
        engine.state.turn_number = 2
        engine.state.active_seat = "A"
        self.assertFalse(sixth_doctor_has_triggered_this_turn(engine, doctor))

        # A new object (flickered) can trigger again on the same turn.
        engine.state.turn_number = 1
        engine.state.active_seat = "A"
        doctor2 = _place_permanent(engine, "A", THE_SIXTH_DOCTOR_NAME, oracle_id=THE_SIXTH_DOCTOR_ORACLE_ID)
        self.assertFalse(sixth_doctor_has_triggered_this_turn(engine, doctor2))


class P2Sb62TheToymakersTrapTests(unittest.TestCase):
    def test_duel_wrong_guess_privacy_life_loss_and_draw_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        trap = _place_permanent(engine, "A", THE_TOYMAKERS_TRAP_NAME, oracle_id=THE_TOYMAKERS_TRAP_ORACLE_ID)
        trigger_item = _make_trigger_item(engine, "A", trap)
        secret_handler = ToymakersTrapSecretChoiceHandler()
        guess_handler = ToymakersTrapGuessChoiceHandler()

        bound_secret = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_TOYMAKERS_TRAP_UPKEEP_OP, "p2_b3_02_version": 1})
        prep_secret = secret_handler.prepare(bound_secret, _choice_ctx(engine, "A", "A"))
        self.assertIsNotNone(prep_secret.request)
        self.assertIsInstance(prep_secret.request.choice, ScalarChoice)
        self.assertEqual(prep_secret.request.choice.legal_values, (1, 2, 3, 4, 5))

        cont_secret = SimpleNamespace(effect=prep_secret.continuation_effect)
        comp_secret = secret_handler.complete(cont_secret, {"number": 3}, _choice_ctx(engine, "A", "A"))
        _, res_secret = execute_p2_b3_02_intent(engine, comp_secret.intents[0])
        self.assertTrue(res_secret["secret_recorded"])
        self.assertEqual(res_secret["prepend_effects"][0]["op"], THE_TOYMAKERS_TRAP_GUESS_OP)
        self.assertEqual(res_secret["prepend_effects"][0]["guessing_opponent"], "B")

        # Privacy check: opponent B's StateProjector packet must NOT leak secret number 3!
        opp_packet = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn("toymakers_trap_pending_secret", json.dumps(opp_packet))
        for ev in opp_packet.get("events", ()):
            self.assertNotIn("3", str(ev.get("payload", {})))

        bound_guess = bind_p2_b3_02_effect(engine, trigger_item, res_secret["prepend_effects"][0])
        self.assertNotIn(THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT, bound_guess)
        self.assertNotIn("secret", json.dumps(bound_guess).lower())

        prep_guess = guess_handler.prepare(bound_guess, _choice_ctx(engine, "B", "A"))
        self.assertIsNotNone(prep_guess.request)
        self.assertNotIn("3", prep_guess.request.prompt)
        cont_guess = SimpleNamespace(effect=prep_guess.continuation_effect)
        # B guesses 4 (wrong! secret is 3) -> B loses 4 (guess, NOT 3!), A draws 1.
        comp_guess = guess_handler.complete(cont_guess, {"number": 4}, _choice_ctx(engine, "B", "A"))
        _, res_guess = execute_p2_b3_02_intent(engine, comp_guess.intents[0])

        self.assertEqual(res_guess["revealed"], 3)
        self.assertEqual(res_guess["guess"], 4)
        self.assertFalse(res_guess["guessed_right"])
        self.assertFalse(res_guess["sacrificed"])
        self.assertEqual(res_guess["life_lost"], 4)
        self.assertEqual(res_guess["drew"], 1)
        self.assertEqual(engine.state.players["B"].life, 36)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), 1)
        self.assertEqual(trap.zone, "battlefield")
        self.assertEqual(toymakers_trap_chosen_numbers(trap), (3,))
        self.assertEqual(toymakers_trap_available_numbers(trap), (1, 2, 4, 5))
        self.assertNotIn(THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT, trigger_item.context)

    def test_duel_right_guess_sacrifices_enchantment_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        trap = _place_permanent(engine, "A", THE_TOYMAKERS_TRAP_NAME, oracle_id=THE_TOYMAKERS_TRAP_ORACLE_ID)
        trigger_item = _make_trigger_item(engine, "A", trap)
        secret_handler = ToymakersTrapSecretChoiceHandler()
        guess_handler = ToymakersTrapGuessChoiceHandler()

        bound_secret = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_TOYMAKERS_TRAP_UPKEEP_OP, "p2_b3_02_version": 1})
        prep_secret = secret_handler.prepare(bound_secret, _choice_ctx(engine, "A", "A"))
        comp_secret = secret_handler.complete(SimpleNamespace(effect=prep_secret.continuation_effect), {"number": 2}, _choice_ctx(engine, "A", "A"))
        _, res_secret = execute_p2_b3_02_intent(engine, comp_secret.intents[0])

        bound_guess = bind_p2_b3_02_effect(engine, trigger_item, res_secret["prepend_effects"][0])
        prep_guess = guess_handler.prepare(bound_guess, _choice_ctx(engine, "B", "A"))
        comp_guess = guess_handler.complete(SimpleNamespace(effect=prep_guess.continuation_effect), {"number": 2}, _choice_ctx(engine, "B", "A"))
        _, res_guess = execute_p2_b3_02_intent(engine, comp_guess.intents[0])

        self.assertTrue(res_guess["guessed_right"])
        self.assertTrue(res_guess["sacrificed"])
        self.assertEqual(engine.state.players["B"].life, 40)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), 0)
        self.assertEqual(trap.zone, "graveyard")

    def test_exhaustion_auto_continues_and_rejects_repeat_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B"))
        trap = _place_permanent(engine, "A", THE_TOYMAKERS_TRAP_NAME, oracle_id=THE_TOYMAKERS_TRAP_ORACLE_ID)
        trap.annotations[THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION] = [1, 2, 3, 4]
        trigger_item = _make_trigger_item(engine, "A", trap)
        secret_handler = ToymakersTrapSecretChoiceHandler()

        bound = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_TOYMAKERS_TRAP_UPKEEP_OP, "p2_b3_02_version": 1})
        prep = secret_handler.prepare(bound, _choice_ctx(engine, "A", "A"))
        self.assertEqual(prep.request.choice.legal_values, (5,))
        with self.assertRaises(SemanticChoiceError):
            secret_handler.complete(SimpleNamespace(effect=prep.continuation_effect), {"number": 3}, _choice_ctx(engine, "A", "A"))

        trap.annotations[THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION] = [1, 2, 3, 4, 5]
        bound_empty = bind_p2_b3_02_effect(engine, trigger_item, {"op": THE_TOYMAKERS_TRAP_UPKEEP_OP, "p2_b3_02_version": 1})
        prep_empty = secret_handler.prepare(bound_empty, _choice_ctx(engine, "A", "A"))
        self.assertIsNone(prep_empty.request)
        self.assertIsInstance(prep_empty.auto_continue, AutoContinue)

    def test_multiplayer_opponent_selection_and_replay_determinism_p2_sb_62(self) -> None:
        engine = _make_engine(("A", "B", "C"), game_id="p2-sb-62-mp")
        trap = _place_permanent(engine, "A", THE_TOYMAKERS_TRAP_NAME, oracle_id=THE_TOYMAKERS_TRAP_ORACLE_ID)
        trigger_item = _make_trigger_item(engine, "A", trap)
        snap = copy.deepcopy(engine.state)

        def _run(eng: CommanderEngine, trig_ref: str) -> dict:
            trig = next(s for s in eng.state.stack if s.ref == trig_ref)
            secret_h = ToymakersTrapSecretChoiceHandler()
            opp_h = ToymakersTrapOpponentChoiceHandler()
            guess_h = ToymakersTrapGuessChoiceHandler()

            b1 = bind_p2_b3_02_effect(eng, trig, {"op": THE_TOYMAKERS_TRAP_UPKEEP_OP, "p2_b3_02_version": 1})
            p1 = secret_h.prepare(b1, _choice_ctx(eng, "A", "A"))
            c1 = secret_h.complete(SimpleNamespace(effect=p1.continuation_effect), {"number": 5}, _choice_ctx(eng, "A", "A"))
            _, r1 = execute_p2_b3_02_intent(eng, c1.intents[0])
            self.assertEqual(r1["prepend_effects"][0]["op"], THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP)

            b2 = bind_p2_b3_02_effect(eng, trig, r1["prepend_effects"][0])
            p2 = opp_h.prepare(b2, _choice_ctx(eng, "A", "A"))
            self.assertEqual(p2.request.choice.legal_values, ("B", "C"))
            c2 = opp_h.complete(SimpleNamespace(effect=p2.continuation_effect), {"player": "C"}, _choice_ctx(eng, "A", "A"))
            _, r2 = execute_p2_b3_02_intent(eng, c2.intents[0])
            self.assertEqual(r2["prepend_effects"][0]["guessing_opponent"], "C")

            # Verify neither B nor C sees secret 5 before reveal.
            for opp in ("B", "C"):
                pkt = StateProjector(eng.card_db, eng.state).packet(f"pilot:{opp}", ProjectionCursor())
                self.assertNotIn("toymakers_trap_pending_secret", json.dumps(pkt))

            b3 = bind_p2_b3_02_effect(eng, trig, r2["prepend_effects"][0])
            p3 = guess_h.prepare(b3, _choice_ctx(eng, "C", "A"))
            c3 = guess_h.complete(SimpleNamespace(effect=p3.continuation_effect), {"number": 1}, _choice_ctx(eng, "C", "A"))
            _, r3 = execute_p2_b3_02_intent(eng, c3.intents[0])
            return {
                "result": r3,
                "life_b": eng.state.players["B"].life,
                "life_c": eng.state.players["C"].life,
                "hand_a": len(eng.state.players["A"].zones["hand"]),
                "chosen": toymakers_trap_chosen_numbers(eng.state.cards[trap.object_id]),
            }

        out1 = _run(engine, trigger_item.ref)
        self.assertEqual(out1["life_b"], 40)
        self.assertEqual(out1["life_c"], 39)
        self.assertEqual(out1["hand_a"], 1)
        self.assertEqual(out1["chosen"], (5,))

        replay_engine = CommanderEngine(engine.card_db, ["A", "B", "C"], game_id="p2-sb-62-mp")
        replay_engine.state = copy.deepcopy(snap)
        out2 = _run(replay_engine, trigger_item.ref)
        self.assertEqual(out1, out2)


if __name__ == "__main__":
    unittest.main()
