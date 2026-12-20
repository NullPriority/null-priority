"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-b3-05`` (``p2-sb-65``).

Covers 2 cards:
1. Traverse Eternity (``ac5c2975-6a56-42c7-97c5-6a0e75c000bb``, WHO, ``{2}{U}{U}``)
   - Draw cards equal to the greatest mana value among historic permanents you control.
   - Artifacts, legendaries, and Sagas are historic (CR 700.6).
   - X in a permanent's mana cost counts as 0 when determining mana value
     (CR 202.3e / ruling 54436).
2. Truth or Consequences (``58d944fb-d1ba-4141-baaf-37dd10978656``, WHO, ``{2}{U}{R}``)
   - Secret council: each player secretly votes for ``"truth"`` or ``"consequences"``.
   - Votes remain hidden until every active player has voted, then reveal simultaneously
     via ``RecordChoiceIntent``.
   - Caster draws cards equal to ``truth`` votes.
   - Then chooses an active opponent at random via deterministic RNG and deals
     3 damage per ``consequences`` vote to that opponent through ``damage_fixed_set``.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.p2_b3_05_runtime import (
    P2_B3_05_OPS,
    TRAVERSE_ETERNITY_CAPABILITY,
    TRAVERSE_ETERNITY_DEPS,
    TRAVERSE_ETERNITY_HANDLER_ID,
    TRAVERSE_ETERNITY_NAME,
    TRAVERSE_ETERNITY_OP,
    TRAVERSE_ETERNITY_ORACLE_ID,
    TRAVERSE_ETERNITY_TEMPLATE_ID,
    TRUTH_OR_CONSEQUENCES_CAPABILITY,
    TRUTH_OR_CONSEQUENCES_DEPS,
    TRUTH_OR_CONSEQUENCES_HANDLER_ID,
    TRUTH_OR_CONSEQUENCES_NAME,
    TRUTH_OR_CONSEQUENCES_OP,
    TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
    TRUTH_OR_CONSEQUENCES_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
    TRUTH_OR_CONSEQUENCES_TEMPLATE_ID,
    is_historic_type_line,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_05.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_65.json"

_TARGET_ORACLE_IDS = (
    TRAVERSE_ETERNITY_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_ORACLE_ID,
)

# Real catalog fixture oracle IDs
_OID_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"  # Artifact {1} MV 1
_OID_GILDED_LOTUS = "9a02a9a7-39d9-4763-85d3-747a0540b60b"  # Artifact {5} MV 5
_OID_ISAMARU = "cfb756dd-6fe1-430a-8f04-8b10cac62a86"  # Legendary Creature {W} MV 1
_OID_ELESH_NORN = "958d71ff-c9f7-46f0-96ca-79e7f4d65a16"  # Legendary Creature {5}{W}{W} MV 7
_OID_ECD = "40c88392-2aa7-4e12-86a4-8d680219e670"  # Enchantment — Saga {3}{W}{W} MV 5
_OID_WALKING_BALLISTA = "4b515bb0-f275-4400-8032-3173b799ab40"  # Artifact Creature {X}{X} MV 0
_OID_DREADMAW = "08c7db90-c0cf-4482-b7ee-bb033e5996d2"  # Creature — Dinosaur {4}{G}{G} MV 6


def _cloned_registry_with_sb65_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "damage.batch.fixed_set")
    for cap_id, deps in (
        (TRAVERSE_ETERNITY_CAPABILITY, list(TRAVERSE_ETERNITY_DEPS)),
        (TRUTH_OR_CONSEQUENCES_CAPABILITY, list(TRUTH_OR_CONSEQUENCES_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb65_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B3_05_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 6501) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB65 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb65_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb65_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        if dec.payload_by_actor:
            actor = next(iter(dec.payload_by_actor))
            session.submit(f"pilot:{actor}", dec.decision_id, {"action": "keep"})
        else:
            break
    return session, trusted_reg


def _place_permanent(
    engine: CommanderEngine,
    seat: str,
    oid: str,
    obj_id: str,
) -> CardInstance:
    rec = engine.card_db.by_oracle_id(oid)
    card = CardInstance(
        object_id=obj_id,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        known_to=[seat],
        revealed_to=list(engine.state.turn_order),
        timestamp=engine.state.next_timestamp(),
    )
    engine.state.cards[obj_id] = card
    engine.state.players[seat].battlefield.append(obj_id)
    return card


def _put_spell_on_stack(
    engine: CommanderEngine,
    controller: str,
    oracle_id: str,
    obj_id: str,
    stack_id: str,
) -> StackItem:
    rec = engine.card_db.by_oracle_id(oracle_id)
    card = CardInstance(
        object_id=obj_id,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=controller,
        controller=controller,
        zone="stack",
        known_to=[controller],
        revealed_to=list(engine.state.turn_order),
        timestamp=engine.state.next_timestamp(),
    )
    engine.state.cards[obj_id] = card
    prog = next(
        p
        for p in engine.semantics.programs_for_oracle(oracle_id)
        if _is_sb65_program(p)
    )
    item = StackItem(
        stack_id=stack_id,
        kind="spell",
        controller=controller,
        source_object_id=obj_id,
        card_object_id=obj_id,
        label=rec.name,
        semantic_key=prog.key,
        source_identity=IdentitySnapshot(
            object_id=obj_id,
            logical_object_id=card.logical_object_id,
            oracle_id=oracle_id,
            name=rec.name,
            controller=controller,
            owner=controller,
            zone="stack",
        ),
    )
    engine.state.stack.append(item)
    return item


def _drive_priority_pass_to_resolve(engine: CommanderEngine, max_steps: int = 40) -> None:
    for _ in range(max_steps):
        if not engine.state.stack and engine.state.pending_decision is None:
            return
        dec = engine.state.pending_decision
        if dec is None:
            engine.resolve_top_of_stack()
            continue
        if dec.kind == "priority":
            actor = dec.actors[0]
            engine.submit_decision(f"pilot:{actor}", dec.decision_id, {"action": "pass"})
            if not engine.state.stack:
                return
            continue
        return


class TestP2SB65StaticContracts(unittest.TestCase):
    def test_wire_spec_loads_and_matches_contracts(self) -> None:
        all_handlers = load_p2_wire_spec_handlers()
        handlers = [h for h in all_handlers if h.source.startswith("p2_wire_specs.p2_b3_05:")]
        self.assertEqual(len(handlers), 2)
        faces = {f for h in handlers for f in h.face_names}
        self.assertIn(TRAVERSE_ETERNITY_NAME, faces)
        self.assertIn(TRUTH_OR_CONSEQUENCES_NAME, faces)

        raw = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        for entry in raw["handlers"]:
            self.assertNotIn("oracle_id", entry)
            self.assertNotIn("oracle_text_hash", entry)
            for node in entry["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)

    def test_choice_registry_binds_all_ops(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (
            TRAVERSE_ETERNITY_OP,
            TRUTH_OR_CONSEQUENCES_OP,
            TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
        ):
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")

    def test_cap_fragment_is_well_formed(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local cap-fragment not present")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["batch"], "p2-sb-65")
        ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(ids, {TRAVERSE_ETERNITY_CAPABILITY, TRUTH_OR_CONSEQUENCES_CAPABILITY})
        for row in data["capabilities"]:
            self.assertEqual(row["status"], "trusted")
            for oid in row["oracle_ids"]:
                self.assertIn(oid, _TARGET_ORACLE_IDS)

    def test_historic_type_line_helper(self) -> None:
        self.assertTrue(is_historic_type_line("Artifact"))
        self.assertTrue(is_historic_type_line("Artifact Creature — Construct"))
        self.assertTrue(is_historic_type_line("Legendary Creature — Dog"))
        self.assertTrue(is_historic_type_line("Legendary Planeswalker — Jace"))
        self.assertTrue(is_historic_type_line("Enchantment — Saga"))
        self.assertFalse(is_historic_type_line("Creature — Dinosaur"))
        self.assertFalse(is_historic_type_line("Basic Land — Plains"))
        self.assertFalse(is_historic_type_line("Enchantment"))
        self.assertFalse(is_historic_type_line(None))


class TestTraverseEternityE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_zero_historic_permanents_draws_zero(self) -> None:
        session, _ = _build_session(self.db, seed=6510)
        engine = session.engine
        _place_permanent(engine, "A", _OID_DREADMAW, "obj_dreadmaw_a")
        _place_permanent(engine, "B", _OID_ELESH_NORN, "obj_elesh_b")
        hand_before = len(engine.state.players["A"].hand)

        _put_spell_on_stack(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, "obj_te_1", "stk_te_1")
        engine.resolve_top_of_stack()

        self.assertEqual(len(engine.state.players["A"].hand), hand_before)

    def test_greatest_historic_mv_ignores_nonhistoric_and_opponents(self) -> None:
        session, _ = _build_session(self.db, seed=6511)
        engine = session.engine
        _place_permanent(engine, "A", _OID_SOL_RING, "obj_sr_a")  # historic MV 1
        _place_permanent(engine, "A", _OID_GILDED_LOTUS, "obj_gl_a")  # historic MV 5
        _place_permanent(engine, "A", _OID_ISAMARU, "obj_isamaru_a")  # historic MV 1
        _place_permanent(engine, "A", _OID_DREADMAW, "obj_dreadmaw_a")  # non-historic MV 6
        _place_permanent(engine, "B", _OID_ELESH_NORN, "obj_elesh_b")  # opp historic MV 7

        hand_before = len(engine.state.players["A"].hand)
        lib_before = len(engine.state.players["A"].library)

        _put_spell_on_stack(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, "obj_te_2", "stk_te_2")
        engine.resolve_top_of_stack()

        self.assertEqual(len(engine.state.players["A"].hand), hand_before + 5)
        self.assertEqual(len(engine.state.players["A"].library), lib_before - 5)

        # Projection privacy check: opponent packet exposes hand_n, not hand cards
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn("zones", pkt["state"]["players"]["A"])
        self.assertEqual(pkt["state"]["players"]["A"]["hand_n"], hand_before + 5)

    def test_saga_counts_as_historic(self) -> None:
        session, _ = _build_session(self.db, seed=6512)
        engine = session.engine
        _place_permanent(engine, "A", _OID_ECD, "obj_ecd_a")  # Saga MV 5
        hand_before = len(engine.state.players["A"].hand)

        _put_spell_on_stack(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, "obj_te_3", "stk_te_3")
        engine.resolve_top_of_stack()

        self.assertEqual(len(engine.state.players["A"].hand), hand_before + 5)

    def test_x_mana_cost_historic_counts_as_zero(self) -> None:
        session, _ = _build_session(self.db, seed=6513)
        engine = session.engine
        _place_permanent(engine, "A", _OID_WALKING_BALLISTA, "obj_wb_a")  # Artifact {X}{X} MV 0
        hand_before = len(engine.state.players["A"].hand)

        _put_spell_on_stack(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, "obj_te_4", "stk_te_4")
        engine.resolve_top_of_stack()

        self.assertEqual(len(engine.state.players["A"].hand), hand_before)


class TestTruthOrConsequencesE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _run_votes(
        self,
        votes: dict[str, str],
        *,
        seed: int = 6520,
        check_secrecy: bool = False,
    ) -> tuple[CommanderEngine, list[dict]]:
        session, _ = _build_session(self.db, seed=seed)
        engine = session.engine
        _put_spell_on_stack(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, "obj_toc", "stk_toc")
        engine.resolve_top_of_stack()

        submitted: list[str] = []
        for _ in range(4):
            dec = engine.state.pending_decision
            self.assertIsNotNone(dec, "Expected secret council vote decision")
            voter = next(iter(dec.payload_by_actor))
            if check_secrecy and submitted:
                # Prior votes must NOT be exposed in public_context or projection
                payload = dec.payload_by_actor[voter]
                self.assertNotIn("_votes", json.dumps(payload))
                self.assertNotIn("votes", payload.get("public_context", {}))
                pkt = StateProjector(engine.card_db, engine.state).packet(
                    f"pilot:{voter}", ProjectionCursor()
                )
                self.assertNotIn("_votes", json.dumps(pkt))
            engine.submit_decision(
                f"pilot:{voter}",
                dec.decision_id,
                {"action": "choose", "vote": votes[voter]},
            )
            submitted.append(voter)

        events = [
            e
            for e in engine.state.events
            if getattr(e, "code", None)
            in (TRUTH_OR_CONSEQUENCES_REVEAL_EVENT, TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        ]
        return engine, events

    def test_mixed_votes_draw_and_random_opponent_damage(self) -> None:
        votes = {"A": "truth", "B": "consequences", "C": "truth", "D": "consequences"}
        # Measure baseline opening hand before running
        base_session, _ = _build_session(self.db, seed=6521)
        hand_before = len(base_session.engine.state.players["A"].hand)

        engine, events = self._run_votes(votes, seed=6521, check_secrecy=True)
        self.assertEqual(len(engine.state.players["A"].hand), hand_before + 2)

        reveal = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT)
        self.assertEqual(reveal.details["truth_votes"], 2)
        self.assertEqual(reveal.details["consequences_votes"], 2)

        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        opp = chosen.details["opponent"]
        self.assertIn(opp, ("B", "C", "D"))
        self.assertEqual(chosen.details["damage"], 6)

        self.assertEqual(engine.state.players["A"].life, 40)
        for seat in ("B", "C", "D"):
            expected = 34 if seat == opp else 40
            self.assertEqual(engine.state.players[seat].life, expected)

    def test_all_truth_votes_draw_four_and_deal_zero_damage(self) -> None:
        votes = {"A": "truth", "B": "truth", "C": "truth", "D": "truth"}
        base_session, _ = _build_session(self.db, seed=6522)
        hand_before = len(base_session.engine.state.players["A"].hand)

        engine, events = self._run_votes(votes, seed=6522)
        self.assertEqual(len(engine.state.players["A"].hand), hand_before + 4)
        for seat in ("A", "B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, 40)
        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        self.assertEqual(chosen.details["damage"], 0)

    def test_all_consequences_votes_draw_zero_and_deal_twelve_damage(self) -> None:
        votes = {"A": "consequences", "B": "consequences", "C": "consequences", "D": "consequences"}
        base_session, _ = _build_session(self.db, seed=6523)
        hand_before = len(base_session.engine.state.players["A"].hand)

        engine, events = self._run_votes(votes, seed=6523)
        self.assertEqual(len(engine.state.players["A"].hand), hand_before)
        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        opp = chosen.details["opponent"]
        self.assertIn(opp, ("B", "C", "D"))
        self.assertEqual(engine.state.players[opp].life, 28)
        for seat in ("A", "B", "C", "D"):
            if seat != opp:
                self.assertEqual(engine.state.players[seat].life, 40)

    def test_deterministic_rng_same_seed_same_hash(self) -> None:
        votes = {"A": "consequences", "B": "truth", "C": "consequences", "D": "truth"}
        eng1, ev1 = self._run_votes(votes, seed=6524)
        eng2, ev2 = self._run_votes(votes, seed=6524)
        opp1 = next(e for e in ev1 if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT).details["opponent"]
        opp2 = next(e for e in ev2 if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT).details["opponent"]
        self.assertEqual(opp1, opp2)
        self.assertEqual(authoritative_state_hash(eng1.state), authoritative_state_hash(eng2.state))

    def test_invalid_vote_rejected(self) -> None:
        session, _ = _build_session(self.db, seed=6525)
        engine = session.engine
        _put_spell_on_stack(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, "obj_toc_bad", "stk_toc_bad")
        engine.resolve_top_of_stack()

        dec = engine.state.pending_decision
        self.assertIsNotNone(dec)
        voter = next(iter(dec.payload_by_actor))
        with self.assertRaises((SemanticChoiceError, ValueError)):
            engine.submit_decision(
                f"pilot:{voter}",
                dec.decision_id,
                {"action": "choose", "vote": "invalid_choice"},
            )


if __name__ == "__main__":
    unittest.main()
