"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-13`` (``p2-sb-73``).

Covers 2 cards:
1. Elven Farsight (``04b35e95-2963-4a0a-bd1c-d516cda2dd37``, LTC, ``{G}``)
   - Scry 3, then you may reveal the top card of your library. If a creature card
     is revealed this way, draw a card.
   - Reuses built-in ``ScryChoiceHandler`` via ``prepend_effects``.
   - Verifies reveal creature -> drawn, reveal noncreature -> not drawn,
     decline reveal -> hidden & not drawn, empty library -> clean auto-continue.
2. Erestor of the Council (``b65e1dff-9423-4840-a6af-78cb3e6f4f31``, LTC, ``{1}{G}{U}``)
   - Whenever players finish voting, each opponent who voted for a choice you voted
     for creates a Treasure token. You scry X, where X is the number of opponents
     who voted for a choice you didn't vote for. Draw a card.
   - Verifies single-vote, multi-vote (opponent both matches and disagrees -> 1
     Treasure AND +1 to X), controller abstained, opponent abstained, X == 0 skips
     scry, Erestor off-battlefield does not trigger, and full live trigger resolution.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.draw_library_elven_erestor_runtime import (
    ELVEN_FARSIGHT_CAPABILITY,
    ELVEN_FARSIGHT_DEPS,
    ELVEN_FARSIGHT_NAME,
    ELVEN_FARSIGHT_ORACLE_ID,
    ELVEN_FARSIGHT_RESOLVE_OP,
    ELVEN_FARSIGHT_REVEAL_EVENT,
    ELVEN_FARSIGHT_REVEAL_OP,
    ERESTOR_CAPABILITY,
    ERESTOR_DEPS,
    ERESTOR_DRAW_OP,
    ERESTOR_EVENT,
    ERESTOR_NAME,
    ERESTOR_OP,
    ERESTOR_ORACLE_ID,
    ERESTOR_TREASURE_EVENT,
    P2_B3_13_OPS,
    compute_erestor_vote_outcome,
    detect_erestor_voting_finished_triggers,
    normalize_vote_ballots,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_73.json"
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_13.json"
_TARGET_ORACLE_IDS = (
    ELVEN_FARSIGHT_ORACLE_ID,
    ERESTOR_ORACLE_ID,
)


def _cloned_registry_with_sb73_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "damage.batch.fixed_set")
    for cap_id, deps in (
        (ELVEN_FARSIGHT_CAPABILITY, list(ELVEN_FARSIGHT_DEPS)),
        (ERESTOR_CAPABILITY, list(ERESTOR_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row["id"] = cap_id
        row["status"] = "trusted"
        row["dependencies"] = deps
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb73_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B3_13_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 7301) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB73 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb73_trusted()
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
            if _is_sb73_program(prog):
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
    object_id: str | None = None,
    ref: str | None = None,
    top_of_library: bool = False,
) -> CardInstance:
    state = engine.state
    oid = object_id or f"obj_{len(state.cards) + 1}_{record.name.replace(' ', '_').lower()}"
    card_ref = ref or oid
    card = CardInstance(
        object_id=oid,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        known_to=[],
        revealed_to=[],
    )
    state.cards[oid] = card
    if zone == "stack":
        pass
    elif top_of_library and zone == "library":
        state.players[seat].zones["library"].append(oid)
    else:
        state.players[seat].zones[zone].append(oid)
    return card


def _answer_scry(session: CommanderSession, seat: str, top_refs: list[str], bottom_refs: list[str]) -> None:
    dec = session.state.pending_decision
    assert dec is not None
    payload = dec.payload_by_actor[seat]
    actions = payload.get("legal_actions", [])
    action_id = actions[0].get("action_id") or actions[0].get("id")
    res = session.act(
        f"pilot:{seat}",
        {
            "action_id": action_id,
            "cards": {
                "top": list(top_refs),
                "bottom": list(bottom_refs),
            },
        },
    )
    if not res.ok:
        raise AssertionError(f"Scry rejected for {seat}: {res.summary}")


def _answer_reveal(session: CommanderSession, seat: str, reveal: bool) -> None:
    dec = session.state.pending_decision
    assert dec is not None
    payload = dec.payload_by_actor[seat]
    actions = payload.get("legal_actions", [])
    action_id = actions[0].get("action_id") or actions[0].get("id")
    res = session.act(
        f"pilot:{seat}",
        {
            "action_id": action_id,
            "reveal": bool(reveal),
        },
    )
    if not res.ok:
        raise AssertionError(f"Reveal rejected for {seat}: {res.summary}")


def _resolve_stack_with_choices(
    engine: CommanderEngine,
    session: CommanderSession,
    *,
    scry_handler=None,
    reveal_choice: bool | None = None,
) -> list[str]:
    """Drive the top stack item to resolution, returning seen semantic choice ops."""
    seen_ops: list[str] = []
    if engine.state.pending_decision is not None:
        engine.permissions.close_decision()
    if engine.state.stack:
        engine._prepare_stack_resolution()
    for _ in range(20):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "semantic.choice":
            actor = next(iter(dec.payload_by_actor))
            payload = dec.payload_by_actor[actor]
            actions = payload.get("legal_actions", [])
            schema = actions[0].get("choice_schema", {}) if actions else {}
            op = payload.get("operation") or ("scry" if schema.get("field") == "cards" else "")
            seen_ops.append(op)
            if op == "scry":
                legal_refs = list(schema.get("legal_refs", []))
                if scry_handler is not None:
                    top_refs, bottom_refs = scry_handler(legal_refs)
                else:
                    top_refs, bottom_refs = legal_refs, []
                _answer_scry(session, actor, top_refs, bottom_refs)
                continue
            if op == ELVEN_FARSIGHT_REVEAL_OP:
                _answer_reveal(session, actor, bool(reveal_choice))
                continue
            raise AssertionError(f"Unexpected semantic choice op: {op!r} payload={payload!r}")
        if dec is None or dec.kind == "priority":
            break
    return seen_ops


def _treasure_count(engine: CommanderEngine, seat: str) -> int:
    count = 0
    for oid in engine.state.players[seat].zones["battlefield"]:
        card = engine.state.cards[oid]
        if card.printed_name == "Treasure" and card.is_token:
            count += 1
    return count


class TestP2SB73RegistrationAndSpec(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_oracle_ids_and_wire_spec_clean(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        for oid, expected_name in (
            (ELVEN_FARSIGHT_ORACLE_ID, ELVEN_FARSIGHT_NAME),
            (ERESTOR_ORACLE_ID, ERESTOR_NAME),
        ):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, expected_name)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces), 1)

        handlers = load_p2_wire_spec_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b3_13:p2-b3-13-elven-farsight", sources)
        self.assertIn("p2_wire_specs.p2_b3_13:p2-b3-13-erestor-of-the-council", sources)

    def test_choice_registry_and_fragment(self) -> None:
        reg = default_semantic_choice_registry()
        for op in P2_B3_13_OPS:
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op!r}")
            desc = reg.describe(op)
            self.assertEqual(desc["operation"], op)

        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch"], "p2-sb-73")
            cap_ids = {c["id"] for c in frag["capabilities"]}
            self.assertEqual(cap_ids, {ELVEN_FARSIGHT_CAPABILITY, ERESTOR_CAPABILITY})

    def test_register_generated_programs_lowers_both_cards(self) -> None:
        sem = SemanticRegistry()
        default_reg = load_default_capability_registry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        for oid in _TARGET_ORACLE_IDS:
            progs = list(sem.programs_for_oracle(oid))
            self.assertTrue(any(_is_sb73_program(p) for p in progs), f"No p2_b3_13 program for {oid}")


class TestErestorBallotLogic(unittest.TestCase):
    def test_normalize_and_single_votes(self) -> None:
        ballots = {"A": "elf", "B": "elf", "C": "human", "D": "elf"}
        self.assertEqual(
            normalize_vote_ballots(ballots),
            {"A": ("elf",), "B": ("elf",), "C": ("human",), "D": ("elf",)},
        )
        matching, scry_x, non_matching = compute_erestor_vote_outcome("A", ("A", "B", "C", "D"), ballots)
        self.assertEqual(matching, ("B", "D"))
        self.assertEqual(scry_x, 1)
        self.assertEqual(non_matching, ("C",))

    def test_multi_vote_opponent_matches_and_disagrees_counts_once_each(self) -> None:
        # D cast two votes: "elf" (matches A) and "human" (does not match A).
        ballots = [
            ("A", "elf"),
            ("B", ("elf", "elf")),  # duplicate matching vote -> still 1 Treasure, 0 non-matching
            ("C", ("human", "dwarf")),  # 2 non-matching votes -> still counts once toward X
            ("D", "elf"),
            ("D", "human"),
        ]
        matching, scry_x, non_matching = compute_erestor_vote_outcome("A", ("A", "B", "C", "D"), ballots)
        self.assertEqual(matching, ("B", "D"))
        self.assertEqual(scry_x, 2)
        self.assertEqual(non_matching, ("C", "D"))

    def test_abstain_cases(self) -> None:
        # Controller did not vote: 0 Treasures, every voting opponent counts toward X.
        matching, scry_x, non_matching = compute_erestor_vote_outcome(
            "A", ("A", "B", "C", "D"), {"B": "elf", "C": "human"}
        )
        self.assertEqual(matching, ())
        self.assertEqual(scry_x, 2)
        self.assertEqual(non_matching, ("B", "C"))


class TestElvenFarsightLiveE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _cast_elven_farsight_stack_item(self, engine: CommanderEngine) -> StackItem:
        rec = self.db.by_oracle_id(ELVEN_FARSIGHT_ORACLE_ID)
        card = _attach_card(engine, rec, "A", "stack")
        semantic_key = next(
            (
                prog.key
                for prog in engine.semantics.programs_for_oracle(ELVEN_FARSIGHT_ORACLE_ID)
                if any(hasattr(e, "get") and e.get("op") == ELVEN_FARSIGHT_RESOLVE_OP for e in (prog.effects or ()))
            ),
            None,
        )
        self.assertIsNotNone(semantic_key, "Elven Farsight semantic program not registered")
        if engine.state.pending_decision is not None:
            engine.permissions.close_decision()
        item = StackItem(
            stack_id="stack_elven_farsight_1",
            ref="stack_elven_farsight_1",
            kind="spell",
            controller="A",
            card_object_id=card.object_id,
            source_object_id=card.object_id,
            semantic_key=semantic_key,
            visibility=list(engine.seats),
            label=ELVEN_FARSIGHT_NAME,
            context={"semantic_node_id": "front:n1"},
        )
        engine.state.stack.append(item)
        return item

    def test_scry3_reveal_creature_draws_card(self) -> None:
        session, _ = _build_session(self.db, seed=7311)
        engine = session.engine
        creature_rec = self.db.lookup("Isamaru, Hound of Konda")
        land_rec = self.db.lookup("Forest")
        c1 = _attach_card(engine, land_rec, "A", "library", object_id="ef_top_land", ref="ef_top_land", top_of_library=True)
        c2 = _attach_card(engine, creature_rec, "A", "library", object_id="ef_creature", ref="ef_creature", top_of_library=True)
        c3 = _attach_card(engine, land_rec, "A", "library", object_id="ef_land2", ref="ef_land2", top_of_library=True)
        hand_before = len(engine.state.players["A"].zones["hand"])

        self._cast_elven_farsight_stack_item(engine)
        # Put creature on top, both lands on bottom.
        seen_ops = _resolve_stack_with_choices(
            engine,
            session,
            scry_handler=lambda refs: ([c2.ref], [r for r in refs if r != c2.ref]),
            reveal_choice=True,
        )
        self.assertEqual(seen_ops, ["scry", ELVEN_FARSIGHT_REVEAL_OP])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertIn(c2.object_id, engine.state.players["A"].zones["hand"])
        reveal_events = [ev for ev in engine.state.events if ev.code == ELVEN_FARSIGHT_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 1)
        rev = reveal_events[0]
        self.assertEqual(rev.details["card_ref"], c2.ref)
        self.assertTrue(rev.details["is_creature"])
        for opp in ("B", "C", "D"):
            self.assertIn(opp, rev.changed_players)
        # Verify both lands moved to bottom (index 0..1).
        lib = engine.state.players["A"].zones["library"]
        self.assertIn(c1.object_id, lib[:2])
        self.assertIn(c3.object_id, lib[:2])

    def test_scry3_reveal_noncreature_does_not_draw(self) -> None:
        session, _ = _build_session(self.db, seed=7312)
        engine = session.engine
        land_rec = self.db.lookup("Forest")
        top_land = _attach_card(engine, land_rec, "A", "library", object_id="ef_nc_top", ref="ef_nc_top", top_of_library=True)
        hand_before = len(engine.state.players["A"].zones["hand"])

        self._cast_elven_farsight_stack_item(engine)
        seen_ops = _resolve_stack_with_choices(
            engine,
            session,
            scry_handler=lambda refs: (refs, []),
            reveal_choice=True,
        )
        self.assertEqual(seen_ops, ["scry", ELVEN_FARSIGHT_REVEAL_OP])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(engine.state.players["A"].zones["library"][-1], top_land.object_id)
        self.assertIn("B", top_land.revealed_to)
        self.assertTrue(any(ev.code == ELVEN_FARSIGHT_REVEAL_EVENT for ev in engine.state.events))

    def test_scry3_decline_reveal_stays_hidden_and_no_draw(self) -> None:
        session, _ = _build_session(self.db, seed=7313)
        engine = session.engine
        creature_rec = self.db.lookup("Isamaru, Hound of Konda")
        top_creature = _attach_card(
            engine, creature_rec, "A", "library", object_id="ef_hid_top", ref="ef_hid_top", top_of_library=True
        )
        hand_before = len(engine.state.players["A"].zones["hand"])

        self._cast_elven_farsight_stack_item(engine)
        seen_ops = _resolve_stack_with_choices(
            engine,
            session,
            scry_handler=lambda refs: (refs, []),
            reveal_choice=False,
        )
        self.assertEqual(seen_ops, ["scry", ELVEN_FARSIGHT_REVEAL_OP])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        self.assertNotIn("B", top_creature.revealed_to)
        self.assertFalse(any(ev.code == ELVEN_FARSIGHT_REVEAL_EVENT for ev in engine.state.events))

        # Verify StateProjector does not leak hidden hand/library info.
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("hand_n", pkt["state"]["players"]["A"])
        self.assertNotIn("hand", pkt["state"]["players"]["A"])

    def test_empty_library_auto_continues(self) -> None:
        session, _ = _build_session(self.db, seed=7314)
        engine = session.engine
        engine.state.players["A"].zones["library"].clear()
        hand_before = len(engine.state.players["A"].zones["hand"])

        self._cast_elven_farsight_stack_item(engine)
        seen_ops = _resolve_stack_with_choices(engine, session)
        self.assertEqual(seen_ops, [])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        self.assertFalse(any(ev.code == ELVEN_FARSIGHT_REVEAL_EVENT for ev in engine.state.events))


class TestErestorLiveE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_voting_finished_treasures_scry_x_and_draw(self) -> None:
        session, _ = _build_session(self.db, seed=7321)
        engine = session.engine
        erestor_rec = self.db.by_oracle_id(ERESTOR_ORACLE_ID)
        _attach_card(engine, erestor_rec, "A", "battlefield", object_id="erestor_bf")
        hand_before = len(engine.state.players["A"].zones["hand"])

        ballots = [
            ("A", "elf"),
            ("B", "elf"),       # matches A -> Treasure
            ("C", "human"),     # disagrees -> +1 to X
            ("D", "elf"),       # matches A -> Treasure
            ("D", "human"),     # disagrees -> +1 to X (total X = 2)
        ]
        items = detect_erestor_voting_finished_triggers(engine, ballots, vote_source_label="council_vote")
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0].card_object_id)
        self.assertTrue(engine.state.pending_trigger_batches)

        # Place trigger onto stack and resolve.
        begin_pending_trigger_batch(engine)
        self.assertEqual(len(engine.state.stack), 1)

        scry_seen_len: list[int] = []

        def _scry(refs):
            scry_seen_len.append(len(refs))
            return (refs, [])

        seen_ops = _resolve_stack_with_choices(engine, session, scry_handler=_scry)
        self.assertEqual(seen_ops, ["scry"])
        self.assertEqual(scry_seen_len, [2])
        self.assertEqual(_treasure_count(engine, "A"), 0)
        self.assertEqual(_treasure_count(engine, "B"), 1)
        self.assertEqual(_treasure_count(engine, "C"), 0)
        self.assertEqual(_treasure_count(engine, "D"), 1)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertTrue(any(ev.code == ERESTOR_TREASURE_EVENT for ev in engine.state.events))

    def test_all_opponents_match_skips_scry_and_draws(self) -> None:
        session, _ = _build_session(self.db, seed=7322)
        engine = session.engine
        erestor_rec = self.db.by_oracle_id(ERESTOR_ORACLE_ID)
        _attach_card(engine, erestor_rec, "A", "battlefield", object_id="erestor_bf_all")
        hand_before = len(engine.state.players["A"].zones["hand"])

        ballots = {"A": "peace", "B": "peace", "C": "peace", "D": "peace"}
        items = detect_erestor_voting_finished_triggers(engine, ballots)
        self.assertEqual(len(items), 1)
        begin_pending_trigger_batch(engine)

        seen_ops = _resolve_stack_with_choices(engine, session)
        self.assertEqual(seen_ops, [])  # X == 0 -> no scry prompt
        self.assertEqual(_treasure_count(engine, "B"), 1)
        self.assertEqual(_treasure_count(engine, "C"), 1)
        self.assertEqual(_treasure_count(engine, "D"), 1)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

    def test_erestor_off_battlefield_does_not_trigger(self) -> None:
        session, _ = _build_session(self.db, seed=7323)
        engine = session.engine
        erestor_rec = self.db.by_oracle_id(ERESTOR_ORACLE_ID)
        _attach_card(engine, erestor_rec, "A", "graveyard", object_id="erestor_gy")

        items = detect_erestor_voting_finished_triggers(engine, {"A": "x", "B": "x"})
        self.assertEqual(items, [])
        self.assertFalse(engine.state.pending_trigger_batches)

    def test_deterministic_state_hash(self) -> None:
        from quorune.model import GameState

        # Verify ballot outcome is order-independent.
        b1 = [("A", "yes"), ("B", "yes"), ("C", "no"), ("D", "no")]
        b2 = [("D", "no"), ("B", "yes"), ("A", "yes"), ("C", "no")]
        self.assertEqual(
            compute_erestor_vote_outcome("A", ("A", "B", "C", "D"), b1),
            compute_erestor_vote_outcome("A", ("A", "B", "C", "D"), b2),
        )

        # Verify authoritative_state_hash is stable across state round-trip.
        session, _ = _build_session(self.db, seed=7399)
        engine = session.engine
        erestor_rec = self.db.by_oracle_id(ERESTOR_ORACLE_ID)
        _attach_card(engine, erestor_rec, "A", "battlefield", object_id="erestor_det")
        detect_erestor_voting_finished_triggers(engine, b1)
        begin_pending_trigger_batch(engine)
        _resolve_stack_with_choices(engine, session)
        h_before = authoritative_state_hash(engine.state)
        round_tripped = GameState.from_dict(engine.state.to_dict())
        h_after = authoritative_state_hash(round_tripped)
        self.assertEqual(h_before, h_after)


if __name__ == "__main__":
    unittest.main()
