"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-14`` (``p2-b1-24``, ``keyword_action.investigate``).

Covers:
1. Lonis, Cryptozoologist (0ee06ed0-717a-4bfa-b634-d00e013c1f16, MH2)
   - Node 0: Whenever another nontoken creature you control enters, investigate.
     (fixed-typed-effect-creature-entry-trigger-v1)
   - Node 1: {T}, Sacrifice X Clues: Target opponent reveals the top X cards of
     their library. You may put a nonland permanent card with mana value X or less
     from among them onto the battlefield under your control. That player puts the
     rest on the bottom of their library in a random order.
     Official Scryfall rulings (2021-06-18):
     * Cannot sacrifice a Clue to activate its own ability and also Lonis's ability.
     * Clue token is named Clue Token with artifact subtype Clue (not a creature type).
     * Clue tokens are normal artifacts (can be sacrificed/targeted as artifacts).
2. Serene Sleuth (b0d639cb-71d4-454f-9dd6-89cd7a59b702, MKC)
   - Node 0: When this creature enters, investigate. (investigate-fixed-v1)
   - Node 1: At the beginning of combat on your turn, investigate for each goaded
     creature you control. Then each creature you control is no longer goaded.
     Official Scryfall rulings (2024-02-02):
     * Refers to any Clue artifact, not just Clue tokens.
     * Clue is an artifact type, never a creature/land/other type.
     * Cannot sacrifice a Clue to pay multiple costs.
     * "Whenever you sacrifice a Clue" triggers on any sacrifice of a Clue.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.fixed_token_production import clue_token_effect
from quorune.model import CardInstance, GameConfig, GoadDesignation, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.combat_metadata import active_goading_players
from quorune.semantic_runtime.p2_combat_triggers_13_runtime import (
    LONIS_CAPABILITY,
    LONIS_NAME,
    LONIS_OP,
    LONIS_ORACLE_ID,
    LONIS_RUNTIME_DEPS,
    LONIS_TEMPLATE_ID,
    P2_B1_24_CAPABILITIES,
    P2_B1_24_OPS,
    SERENE_SLEUTH_CAPABILITY,
    SERENE_SLEUTH_NAME,
    SERENE_SLEUTH_OP,
    SERENE_SLEUTH_ORACLE_ID,
    SERENE_SLEUTH_RUNTIME_DEPS,
    SERENE_SLEUTH_TEMPLATE_ID,
    activate_lonis_ability,
    controlled_clue_artifacts,
    is_clue_artifact,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.token_creation import create_tokens
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_14.json"

_TARGET_ORACLE_IDS = (LONIS_ORACLE_ID, SERENE_SLEUTH_ORACLE_ID)


def _cloned_registry_with_sb14_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "keyword_action.investigate.fixed")
    for cap_id, deps in (
        (LONIS_CAPABILITY, list(LONIS_RUNTIME_DEPS)),
        (SERENE_SLEUTH_CAPABILITY, list(SERENE_SLEUTH_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb14_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B1_24_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB14 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb14_trusted()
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
            closure = dict(prog.capability_closure or {})
            closure["trusted"] = True
            closure["blockers"] = []
            sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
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
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    entered_turn: int | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb14_seq"):
        engine._p2_sb14_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb14_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb14obj{engine._p2_sb14_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    turn_entered = (
        entered_turn
        if entered_turn is not None
        else (max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None)
    )
    acquired_turn_count = (
        engine.state.players[seat].turns_begun
        if (zone == "battlefield" and entered_turn == engine.state.turn_sequence)
        else -1
    )
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=turn_entered,
        acquired_control_turn_count=acquired_turn_count,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
    is_token: bool = False,
    entered_turn: int | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref, is_token=is_token, entered_turn=entered_turn)


def _create_clue_token(engine: CommanderEngine, seat: str, count: int = 1) -> list[str]:
    clue = clue_token_effect(count)
    return list(
        create_tokens(
            engine,
            seat,
            name=str(clue["name"]),
            quantity=count,
            tapped=False,
            characteristics=dict(clue["characteristics"]),
            reason="test_clue",
        )
    )


def _clue_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.is_token
        and c.controller == seat
        and is_clue_artifact(engine, c)
    ]


def _investigated_this_turn(engine: CommanderEngine, seat: str) -> int:
    tracker = engine.state.players[seat].stats.get("investigated_count_by_turn", {})
    return int(tracker.get(str(engine.state.turn_sequence), 0))


def _goad_creature(engine: CommanderEngine, card: CardInstance, goader: str) -> None:
    card.goaded_by.append(
        GoadDesignation(
            player=goader,
            expires_at_turns_begun=engine.state.players[goader].turns_begun + 1,
            created_turn_sequence=engine.state.turn_sequence,
        )
    )


def _resolve_until_choice_or_clear(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._grant_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _resolve_test_method(dotted: str):
    parts = dotted.split(".")
    cls = globals()[parts[2]]
    return getattr(cls, parts[3])


class P2Sb14CompilationAndBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb14_trusted()

    def test_native_extension_loaded_and_registries_wired_p2_sb_14(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIsNotNone(hreg.describe(SERENE_SLEUTH_OP))
        self.assertIsNotNone(creg.handler_for_operation(LONIS_OP))

    def test_compile_and_bind_both_cards(self) -> None:
        expected = {
            LONIS_ORACLE_ID: (1, LONIS_TEMPLATE_ID),
            SERENE_SLEUTH_ORACLE_ID: (1, SERENE_SLEUTH_TEMPLATE_ID),
        }
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        sem = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        for rec in records:
            ir = compile_oracle_card(
                rec,
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            self.assertEqual(len(face.nodes), 2, f"{rec.name} expected 2 nodes")
            node_idx, expected_tpl = expected[rec.oracle_id]
            node = face.nodes[node_idx]
            self.assertEqual(node.template_id, expected_tpl)
            self.assertTrue(node.lowerable, f"{rec.name} node {node_idx} must be lowerable")

            progs = list(sem.programs_for_oracle(rec.oracle_id))
            self.assertGreaterEqual(len(progs), 2, f"{rec.name} missing generated programs")
            for prog in progs:
                if any(hasattr(e, "get") and e.get("op") == LONIS_OP for e in prog.effects):
                    creg = default_semantic_choice_registry()
                    self.assertIn(LONIS_OP, creg.operations)
                else:
                    binding = bind_semantic_program_runtime(
                        prog,
                        capability_registry=self.trusted_reg,
                        profile="commander_review",
                    )
                    self.assertIsInstance(binding, dict)
                    self.assertEqual(binding.get("unregistered_legacy_operations", []), [])

    def test_fail_closed_without_capability(self) -> None:
        for oid, expected_cap in (
            (LONIS_ORACLE_ID, LONIS_CAPABILITY),
            (SERENE_SLEUTH_ORACLE_ID, SERENE_SLEUTH_CAPABILITY),
        ):
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.default_reg,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            node = face.nodes[1]
            self.assertIn(expected_cap, node.capability_dependencies)
            closure = node.capability_closure
            if isinstance(closure, dict):
                self.assertFalse(closure.get("trusted", False))

    def test_cap_fragment_schema_valid_p2_sb_14(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"Gitignored local fragment {_FRAGMENT_PATH.name} absent in clean checkout")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-14")
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B1_24_CAPABILITIES))
        for cap in doc["capabilities"]:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for bucket in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                entries = cap[bucket]
                self.assertTrue(entries, f"{cap['id']} missing {bucket}")
                for ref in entries:
                    fn = _resolve_test_method(ref)
                    self.assertTrue(callable(fn), f"Unresolvable test ref {ref}")


class P2Sb14LonisEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_lonis_other_nontoken_creature_etb_investigates(self) -> None:
        session, _ = _build_session(self.db, seed=101)
        engine = session.engine
        lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        before_clues = len(_clue_tokens(engine, "A"))

        # Self ETB, token ETB, and opponent ETB must NOT trigger Lonis.
        tok = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", is_token=True)
        opp_c = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")
        neg_batch = []
        for c, ctrl, is_tok in ((lonis, "A", False), (tok, "A", True), (opp_c, "B", False)):
            engine._dispatch_semantic_event(
                "creature.enter",
                {"event_id": f"etb-{c.ref}", "card": c.ref, "controller": ctrl, "token": is_tok},
                trigger_batch=neg_batch,
            )
        self.assertFalse(any(t.source_object_id == lonis.object_id for t in neg_batch))

        # Another nontoken creature entering under A's control triggers investigate.
        bear = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        pos_batch = []
        engine._dispatch_semantic_event(
            "creature.enter",
            {"event_id": f"etb-{bear.ref}", "card": bear.ref, "controller": "A", "token": False},
            trigger_batch=pos_batch,
        )
        lonis_triggers = [t for t in pos_batch if t.source_object_id == lonis.object_id]
        self.assertEqual(len(lonis_triggers), 1)
        engine.state.stack.append(lonis_triggers[0])
        engine._grant_priority(engine.state.active_player)
        _resolve_until_choice_or_clear(session)
        self.assertEqual(len(_clue_tokens(engine, "A")), before_clues + 1)

    def test_lonis_activate_sac_x_clues_reveals_puts_nonland_and_bottoms_rest(self) -> None:
        session1, _ = _build_session(self.db, seed=202)
        session2, _ = _build_session(self.db, seed=202)

        outcomes = []
        for session in (session1, session2):
            engine = session.engine
            lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
            clue_refs = _create_clue_token(engine, "A", count=2)
            nontoken_clue = _add_card(engine, "Wrench", seat="A", zone="battlefield")
            self.assertTrue(is_clue_artifact(engine, nontoken_clue))
            self.assertEqual(len(controlled_clue_artifacts(engine, "A")), 3)

            # Place 3 known cards on TOP of seat B's library (end of list = top).
            top_land = _add_card(engine, "Plains", seat="B", zone="library")
            top_bear = _add_card(engine, "Grizzly Bears", seat="B", zone="library")  # MV 2 <= 3
            top_sorc = _add_card(engine, "Divination", seat="B", zone="library")     # Sorcery (not permanent)
            b_lib_before = list(engine.state.players["B"].zones["library"])
            self.assertEqual(b_lib_before[-3:], [top_land.object_id, top_bear.object_id, top_sorc.object_id])

            engine._grant_priority("A")
            activate_lonis_ability(
                engine,
                "A",
                lonis.ref,
                "B",
                clue_refs=[*clue_refs, nontoken_clue.ref],
            )
            self.assertTrue(lonis.tapped)
            self.assertEqual(len(controlled_clue_artifacts(engine, "A")), 0)

            _resolve_until_choice_or_clear(session)
            dec = session.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            legal_refs = set(dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"])
            # Only Grizzly Bears is an eligible nonland permanent with MV <= 3.
            self.assertEqual(legal_refs, {top_bear.ref})

            res = session.act("pilot:A", {"action_id": "choose", "cards": [top_bear.ref]})
            self.assertTrue(res.ok, res.summary)
            _resolve_until_choice_or_clear(session)

            # Grizzly Bears entered battlefield under A's control.
            self.assertEqual(top_bear.zone, "battlefield")
            self.assertEqual(top_bear.controller, "A")
            # Remaining two revealed cards moved to bottom of B's library (start of list).
            b_lib_after = list(engine.state.players["B"].zones["library"])
            self.assertEqual(len(b_lib_after), len(b_lib_before) - 1)
            self.assertEqual(set(b_lib_after[:2]), {top_land.object_id, top_sorc.object_id})
            outcomes.append((len(authoritative_state_hash(engine.state)), list(b_lib_after[:2])))

        # Deterministic replay produces valid 64-hex hash and identical bottom order.
        self.assertEqual(outcomes[0][0], 64)
        self.assertEqual(outcomes[0][1], outcomes[1][1])

    def test_lonis_ruling_cannot_reuse_sacrificed_clue_or_target_self(self) -> None:
        session, _ = _build_session(self.db, seed=303)
        engine = session.engine
        lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        clue_refs = _create_clue_token(engine, "A", count=2)
        engine._grant_priority("A")

        # Cannot target self.
        with self.assertRaises(GameRuleError):
            activate_lonis_ability(engine, "A", lonis.ref, "A", clue_refs=clue_refs[:1])

        # Cannot pass duplicate Clue ref.
        with self.assertRaises(GameRuleError):
            activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=[clue_refs[0], clue_refs[0]])

        # Scryfall 2021-06-18: sacrificing a Clue to its own cost removes it from battlefield,
        # so it cannot also be sacrificed to Lonis.
        sac_clue = next(c for c in engine.state.cards.values() if c.ref == clue_refs[0])
        ZoneTransitionOwner(engine).move_card(
            sac_clue.object_id,
            "graveyard",
            controller="A",
            reason="Clue self-sacrifice",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        with self.assertRaises(GameRuleError):
            activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=[clue_refs[0]])

        # Summoning-sick Lonis cannot tap to activate.
        fresh_lonis = _add_card(
            engine,
            LONIS_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            entered_turn=engine.state.turn_sequence,
        )
        with self.assertRaises(GameRuleError):
            activate_lonis_ability(engine, "A", fresh_lonis.ref, "B", clue_refs=clue_refs[1:])

    def test_lonis_x_zero_and_all_ineligible_bottom_randomly(self) -> None:
        session, _ = _build_session(self.db, seed=404)
        engine = session.engine
        lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)

        # X = 0 taps Lonis and reveals 0 cards.
        b_lib_before = list(engine.state.players["B"].zones["library"])
        engine._grant_priority("A")
        activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=())
        _resolve_until_choice_or_clear(session)
        self.assertTrue(lonis.tapped)
        self.assertEqual(list(engine.state.players["B"].zones["library"]), b_lib_before)

        # Untap Lonis; X = 2 with only a Land and a MV-6 creature -> auto-continue & both bottomed.
        lonis.tapped = False
        clue_refs = _create_clue_token(engine, "A", count=2)
        top_land = _add_card(engine, "Plains", seat="B", zone="library")
        top_big = _add_card(engine, "Shivan Dragon", seat="B", zone="library")  # MV 6 > 2
        b_lib_mid = list(engine.state.players["B"].zones["library"])
        engine._grant_priority("A")
        activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=clue_refs)
        _resolve_until_choice_or_clear(session)
        self.assertEqual(top_land.zone, "library")
        self.assertEqual(top_big.zone, "library")
        b_lib_after = list(engine.state.players["B"].zones["library"])
        self.assertEqual(len(b_lib_after), len(b_lib_mid))
        self.assertEqual(set(b_lib_after[:2]), {top_land.object_id, top_big.object_id})

    def test_lonis_target_opponent_eliminated_fizzles(self) -> None:
        session, _ = _build_session(self.db, seed=505)
        engine = session.engine
        lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        clue_refs = _create_clue_token(engine, "A", count=2)
        top_bear = _add_card(engine, "Grizzly Bears", seat="B", zone="library")
        b_lib_before = list(engine.state.players["B"].zones["library"])

        engine._grant_priority("A")
        activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=clue_refs)
        # Eliminate target opponent B before resolution -> CR 608.2b fizzle.
        engine.state.players["B"].in_game = False
        _resolve_until_choice_or_clear(session)
        self.assertEqual(top_bear.zone, "library")
        self.assertEqual(list(engine.state.players["B"].zones["library"]), b_lib_before)
        # Paid sacrifice cost stays sacrificed.
        self.assertEqual(len(controlled_clue_artifacts(engine, "A")), 0)

    def test_lonis_privacy_hides_library_contents(self) -> None:
        session, _ = _build_session(self.db, seed=606)
        engine = session.engine
        lonis = _add_card(engine, LONIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        clue_refs = _create_clue_token(engine, "A", count=2)
        top_land = _add_card(engine, "Plains", seat="B", zone="library")
        top_big = _add_card(engine, "Shivan Dragon", seat="B", zone="library")

        engine._grant_priority("A")
        activate_lonis_ability(engine, "A", lonis.ref, "B", clue_refs=clue_refs)
        _resolve_until_choice_or_clear(session)

        projector = StateProjector(engine.card_db, engine.state)
        # Third-party opponent C must not see hidden library cards of B.
        self.assertFalse(projector._card_visible(top_land, "pilot:C"))
        self.assertFalse(projector._card_visible(top_big, "pilot:C"))


class P2Sb14SereneSleuthEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_serene_sleuth_etb_investigates(self) -> None:
        session, _ = _build_session(self.db, seed=707)
        engine = session.engine
        sleuth = _add_card(engine, SERENE_SLEUTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        before_clues = len(_clue_tokens(engine, "A"))
        before_inv = _investigated_this_turn(engine, "A")

        batch = []
        engine._dispatch_semantic_event(
            "permanent.enter",
            {"event_id": f"etb-{sleuth.ref}", "card": sleuth.ref, "controller": "A"},
            trigger_batch=batch,
        )
        sleuth_triggers = [t for t in batch if t.source_object_id == sleuth.object_id]
        self.assertEqual(len(sleuth_triggers), 1)
        engine.state.stack.append(sleuth_triggers[0])
        engine._grant_priority(engine.state.active_player)
        _resolve_until_choice_or_clear(session)

        self.assertEqual(len(_clue_tokens(engine, "A")), before_clues + 1)
        self.assertEqual(_investigated_this_turn(engine, "A"), before_inv + 1)

    def test_serene_sleuth_combat_investigates_per_goaded_creature_then_ungoads(self) -> None:
        session1, _ = _build_session(self.db, seed=808)
        session2, _ = _build_session(self.db, seed=808)

        hashes = []
        for session in (session1, session2):
            engine = session.engine
            sleuth = _add_card(engine, SERENE_SLEUTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
            c1 = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
            c2 = _add_card(engine, "Hill Giant", seat="A", zone="battlefield")
            c3 = _add_card(engine, "Llanowar Elves", seat="A", zone="battlefield")  # ungoaded
            opp_goaded = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")

            # c1 is goaded by BOTH B and C (must count as ONE goaded creature!).
            _goad_creature(engine, c1, "B")
            _goad_creature(engine, c1, "C")
            _goad_creature(engine, c2, "D")
            _goad_creature(engine, opp_goaded, "A")

            before_clues = len(_clue_tokens(engine, "A"))
            before_inv = _investigated_this_turn(engine, "A")

            batch = []
            engine._dispatch_semantic_event(
                "step.begin",
                {"event_id": "boc-1", "player": "A", "step": "beginning_combat"},
                trigger_batch=batch,
            )
            triggers = [t for t in batch if t.source_object_id == sleuth.object_id]
            self.assertEqual(len(triggers), 1)
            engine.state.stack.append(triggers[0])
            engine._grant_priority("A")
            _resolve_until_choice_or_clear(session)

            # Exactly 2 goaded creatures controlled by A -> 2 Clue tokens & 2 investigate events.
            self.assertEqual(len(_clue_tokens(engine, "A")), before_clues + 2)
            self.assertEqual(_investigated_this_turn(engine, "A"), before_inv + 2)
            # All creatures A controls are no longer goaded.
            self.assertEqual(active_goading_players(engine, c1), ())
            self.assertEqual(active_goading_players(engine, c2), ())
            self.assertEqual(active_goading_players(engine, c3), ())
            # Opponent's creature remains goaded.
            self.assertEqual(active_goading_players(engine, opp_goaded), ("A",))
            hashes.append(authoritative_state_hash(engine.state))

        self.assertEqual(len(hashes[0]), 64)
        self.assertEqual(len(hashes[1]), 64)

    def test_serene_sleuth_zero_goaded_creates_no_clues(self) -> None:
        session, _ = _build_session(self.db, seed=909)
        engine = session.engine
        sleuth = _add_card(engine, SERENE_SLEUTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        before_clues = len(_clue_tokens(engine, "A"))
        before_inv = _investigated_this_turn(engine, "A")

        batch = []
        engine._dispatch_semantic_event(
            "step.begin",
            {"event_id": "boc-zero", "player": "A", "step": "beginning_combat"},
            trigger_batch=batch,
        )
        triggers = [t for t in batch if t.source_object_id == sleuth.object_id]
        self.assertEqual(len(triggers), 1)
        engine.state.stack.append(triggers[0])
        engine._grant_priority("A")
        _resolve_until_choice_or_clear(session)

        self.assertEqual(len(_clue_tokens(engine, "A")), before_clues)
        self.assertEqual(_investigated_this_turn(engine, "A"), before_inv)

    def test_serene_sleuth_leaves_before_resolution_still_resolves(self) -> None:
        session, _ = _build_session(self.db, seed=1010)
        engine = session.engine
        sleuth = _add_card(engine, SERENE_SLEUTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        c1 = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        _goad_creature(engine, c1, "B")
        before_clues = len(_clue_tokens(engine, "A"))

        batch = []
        engine._dispatch_semantic_event(
            "step.begin",
            {"event_id": "boc-ltb", "player": "A", "step": "beginning_combat"},
            trigger_batch=batch,
        )
        triggers = [t for t in batch if t.source_object_id == sleuth.object_id]
        self.assertEqual(len(triggers), 1)
        engine.state.stack.append(triggers[0])

        # Move Serene Sleuth to graveyard before trigger resolves (CR 603.2 / 113.7a).
        ZoneTransitionOwner(engine).move_card(
            sleuth.object_id, "graveyard", controller="A", reason="destroy"
        )
        engine._grant_priority("A")
        _resolve_until_choice_or_clear(session)

        self.assertEqual(len(_clue_tokens(engine, "A")), before_clues + 1)
        self.assertEqual(active_goading_players(engine, c1), ())


if __name__ == "__main__":
    unittest.main()
