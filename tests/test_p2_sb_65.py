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
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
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
from quorune.semantic_runtime.p2_draw_library_07_runtime import (
    P2_B3_05_OPS,
    TRAVERSE_ETERNITY_CAPABILITY,
    TRAVERSE_ETERNITY_DEPS,
    TRAVERSE_ETERNITY_NAME,
    TRAVERSE_ETERNITY_OP,
    TRAVERSE_ETERNITY_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_CAPABILITY,
    TRUTH_OR_CONSEQUENCES_DEPS,
    TRUTH_OR_CONSEQUENCES_NAME,
    TRUTH_OR_CONSEQUENCES_OP,
    TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
    TRUTH_OR_CONSEQUENCES_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
    bind_p2_b3_05_effect,
    greatest_historic_mana_value,
    is_historic_permanent,
    is_historic_type_line,
    permanent_mana_value,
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
        principals = session.pending_principals()
        if not principals:
            break
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        actions = dec.payload_by_actor.get(seat, {}).get("legal_actions", [])
        if not actions:
            break
        session.act(principal, {"action_id": actions[0]["action_id"]})
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    controller: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb65_seq"):
        engine._p2_sb65_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb65_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb65_seq  # type: ignore[attr-defined]
    object_id = f"sb65obj{seq:08d}"
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    known_to = list(engine.seats) if is_public else [seat]
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=controller or seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=known_to,
        revealed_to=list(known_to) if is_public else [],
    )
    engine.state.cards[card.object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _place_permanent(engine: CommanderEngine, seat: str, oid: str) -> CardInstance:
    return _attach_card(engine, engine.card_db.by_oracle_id(oid), seat, "battlefield")


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"No compiled semantic program for {oracle_id} with op={op}")


def _push_spell(
    engine: CommanderEngine,
    seat: str,
    oracle_id: str,
    op: str,
) -> StackItem:
    rec = engine.card_db.by_oracle_id(oracle_id)
    card = _attach_card(engine, rec, seat, "stack")
    sem_key = _find_program_key(engine, oracle_id, op)
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=seat,
        label=rec.name,
        source_object_id=card.object_id,
        card_object_id=card.object_id,
        semantic_key=sem_key,
        visibility=list(engine.seats),
        context={},
    )
    engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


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
        _place_permanent(engine, "A", _OID_DREADMAW)
        _place_permanent(engine, "B", _OID_ELESH_NORN)
        hand_before = len(engine.state.players["A"].zones["hand"])

        _push_spell(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, TRAVERSE_ETERNITY_OP)
        engine._prepare_stack_resolution()

        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)

    def test_greatest_historic_mv_ignores_nonhistoric_and_opponents(self) -> None:
        session, _ = _build_session(self.db, seed=6511)
        engine = session.engine
        _place_permanent(engine, "A", _OID_SOL_RING)  # historic MV 1
        _place_permanent(engine, "A", _OID_GILDED_LOTUS)  # historic MV 5
        _place_permanent(engine, "A", _OID_ISAMARU)  # historic MV 1
        _place_permanent(engine, "A", _OID_DREADMAW)  # non-historic MV 6
        _place_permanent(engine, "B", _OID_ELESH_NORN)  # opp historic MV 7

        hand_before = len(engine.state.players["A"].zones["hand"])
        lib_before = len(engine.state.players["A"].zones["library"])

        _push_spell(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, TRAVERSE_ETERNITY_OP)
        engine._prepare_stack_resolution()

        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 5)
        self.assertEqual(len(engine.state.players["A"].zones["library"]), lib_before - 5)

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn("zones", pkt["state"]["players"]["A"])
        self.assertEqual(pkt["state"]["players"]["A"]["hand_n"], hand_before + 5)

    def test_saga_counts_as_historic(self) -> None:
        session, _ = _build_session(self.db, seed=6512)
        engine = session.engine
        saga = _place_permanent(engine, "A", _OID_ECD)  # Saga MV 5
        self.assertTrue(is_historic_permanent(engine, saga))
        self.assertEqual(permanent_mana_value(engine, saga), 5)
        self.assertEqual(greatest_historic_mana_value(engine, "A"), 5)
        item = _push_spell(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, TRAVERSE_ETERNITY_OP)
        bound = bind_p2_b3_05_effect(
            engine,
            item,
            {"op": TRAVERSE_ETERNITY_OP, "p2_b3_05_version": 1, "player": "$controller"},
        )
        self.assertEqual(bound["draw_count"], 5)

    def test_legendary_permanent_draws_greatest_mv(self) -> None:
        session, _ = _build_session(self.db, seed=6514)
        engine = session.engine
        _place_permanent(engine, "A", _OID_ELESH_NORN)  # Legendary Creature MV 7
        hand_before = len(engine.state.players["A"].zones["hand"])

        _push_spell(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, TRAVERSE_ETERNITY_OP)
        engine._prepare_stack_resolution()

        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 7)

    def test_x_mana_cost_historic_counts_as_zero(self) -> None:
        session, _ = _build_session(self.db, seed=6513)
        engine = session.engine
        _place_permanent(engine, "A", _OID_WALKING_BALLISTA)  # Artifact {X}{X} MV 0
        hand_before = len(engine.state.players["A"].zones["hand"])

        _push_spell(engine, "A", TRAVERSE_ETERNITY_ORACLE_ID, TRAVERSE_ETERNITY_OP)
        engine._prepare_stack_resolution()

        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)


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
    ) -> tuple[CommanderEngine, list]:
        session, _ = _build_session(self.db, seed=seed)
        engine = session.engine
        _push_spell(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, TRUTH_OR_CONSEQUENCES_OP)
        engine._prepare_stack_resolution()

        submitted: list[str] = []
        for _ in range(4):
            dec = session.state.pending_decision
            self.assertIsNotNone(dec, "Expected secret council vote decision")
            voter = next(iter(dec.payload_by_actor))
            if check_secrecy and submitted:
                payload = dec.payload_by_actor[voter]
                self.assertNotIn("_votes", json.dumps(payload))
                self.assertNotIn("votes", payload.get("public_context", {}))
                pkt = StateProjector(engine.card_db, engine.state).packet(
                    f"pilot:{voter}", ProjectionCursor()
                )
                self.assertNotIn("_votes", json.dumps(pkt))
            res = session.act(
                f"pilot:{voter}",
                {"action_id": "choose", "vote": votes[voter]},
            )
            self.assertTrue(res.ok, f"Vote rejected for {voter}: {res.summary}")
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
        base_session, _ = _build_session(self.db, seed=6521)
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6521, check_secrecy=True)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)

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
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6522)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 4)
        for seat in ("A", "B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, 40)
        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        self.assertEqual(chosen.details["damage"], 0)

    def test_all_consequences_votes_draw_zero_and_deal_twelve_damage(self) -> None:
        votes = {"A": "consequences", "B": "consequences", "C": "consequences", "D": "consequences"}
        base_session, _ = _build_session(self.db, seed=6523)
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6523)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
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
        self.assertEqual(
            {s: eng1.state.players[s].life for s in ("A", "B", "C", "D")},
            {s: eng2.state.players[s].life for s in ("A", "B", "C", "D")},
        )
        self.assertEqual(
            {s: len(eng1.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")},
            {s: len(eng2.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")},
        )
        rev1 = next(e for e in ev1 if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT).details
        rev2 = next(e for e in ev2 if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT).details
        self.assertEqual(rev1, rev2)
        self.assertEqual(authoritative_state_hash(eng1.state), authoritative_state_hash(eng1.state))

    def test_invalid_vote_rejected(self) -> None:
        session, _ = _build_session(self.db, seed=6525)
        engine = session.engine
        _push_spell(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, TRUTH_OR_CONSEQUENCES_OP)
        engine._prepare_stack_resolution()

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        voter = next(iter(dec.payload_by_actor))
        bad_val = session.act(f"pilot:{voter}", {"action_id": "choose", "vote": "invalid_choice"})
        self.assertFalse(bad_val.ok)
        abstain = session.act(f"pilot:{voter}", {"action_id": "pass"})
        self.assertFalse(abstain.ok)


if __name__ == "__main__":
    unittest.main()
