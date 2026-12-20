"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-01``
(``p2-sb-61``).

Covers 2 cards:
1. The Rani (``ac9b0bdf-caf8-4dba-a900-e59de35e77d7``, WHO, ``{1}{U}{B}{R}``)
   - Node 0: Whenever The Rani enters or attacks, create a red Aura enchantment
     token named Mark of the Rani attached to another target creature. That
     token has enchant creature and "Enchanted creature gets +2/+2 and is goaded."
   - Node 1: Whenever a goaded creature deals combat damage to one of your
     opponents, investigate.
2. The Seventh Doctor (``43e1b053-2cb9-4b1d-9e38-100cfa7267b6``, WHO, ``{3}{W}{U}``)
   - Node 0: Whenever The Seventh Doctor attacks, choose a card in your hand.
     Defending player guesses whether that card's mana value is greater than
     the number of artifacts you control. If they guessed wrong, you may cast
     it without paying its mana cost. If you don't cast a spell this way,
     investigate.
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
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GoadDesignation, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_b3_01_runtime import (
    P2_B3_01_OPS,
    THE_RANI_INVESTIGATE_CAPABILITY,
    THE_RANI_INVESTIGATE_DEPS,
    THE_RANI_INVESTIGATE_HANDLER_ID,
    THE_RANI_INVESTIGATE_OP,
    THE_RANI_MARK_CAPABILITY,
    THE_RANI_MARK_DEPS,
    THE_RANI_MARK_HANDLER_ID,
    THE_RANI_MARK_OP,
    THE_RANI_MARK_TOKEN_NAME,
    THE_RANI_NAME,
    THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_CAPABILITY,
    THE_SEVENTH_DOCTOR_DEPS,
    THE_SEVENTH_DOCTOR_HANDLER_ID,
    THE_SEVENTH_DOCTOR_NAME,
    THE_SEVENTH_DOCTOR_OP,
    THE_SEVENTH_DOCTOR_ORACLE_ID,
    is_creature_goaded,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_61.json"

_GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"
_DIVINATION_OID = "273b339c-964b-4a18-8eb5-ceb8abcdfd9e"
_PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"

_TARGET_ORACLE_IDS = (
    THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_ORACLE_ID,
)


def _cloned_registry_with_sb61_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "keyword_action.investigate.fixed")
    for cap_id, deps in (
        (THE_RANI_MARK_CAPABILITY, list(THE_RANI_MARK_DEPS)),
        (THE_RANI_INVESTIGATE_CAPABILITY, list(THE_RANI_INVESTIGATE_DEPS)),
        (THE_SEVENTH_DOCTOR_CAPABILITY, list(THE_SEVENTH_DOCTOR_DEPS)),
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


def _is_sb61_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B3_01_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 6101) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB61 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb61_trusted()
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
            if _is_sb61_program(prog):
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
    if not hasattr(engine, "_p2_sb61_seq"):
        engine._p2_sb61_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb61_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb61_seq  # type: ignore[attr-defined]
    object_id = f"sb61obj{seq:08d}"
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


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"No compiled semantic program for {oracle_id} with op={op}")


def _push_trigger(
    engine: CommanderEngine,
    source_card: CardInstance,
    semantic_key: str,
    *,
    label: str,
    context: dict | None = None,
) -> StackItem:
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="triggered_ability",
        controller=source_card.controller,
        label=label,
        source_object_id=source_card.object_id,
        card_object_id=None,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context=dict(context or {}),
    )
    engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


def _clue_tokens_controlled_by(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.controller == seat
        and c.is_token
        and c.printed_name == "Clue Token"
    ]


def _drive_stack_item(session: CommanderSession, responder) -> list[dict]:
    """Drive the top stack item until it finishes resolving or no decision remains."""
    engine = session.engine
    captured: list[dict] = []
    engine._prepare_stack_resolution()
    for _ in range(16):
        dec = engine.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        pkt = StateProjector(engine.card_db, engine.state).packet(principal, ProjectionCursor())
        captured.append({"seat": seat, "decision": pkt["decision"]})
        payload = responder(seat, dec.payload_by_actor.get(seat, {}), pkt["decision"])
        session.act(principal, payload)
    return captured


class P2Sb61MetadataAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_the_rani_compiles_with_spec_p2_sb_61(self) -> None:
        rec = self.db.by_oracle_id(THE_RANI_ORACLE_ID)
        ir = compile_oracle_card(rec)
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0].effects[0]["op"], THE_RANI_MARK_OP)
        self.assertEqual(nodes[1].effects[0]["op"], THE_RANI_INVESTIGATE_OP)

    def test_the_seventh_doctor_compiles_with_spec_p2_sb_61(self) -> None:
        rec = self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID)
        ir = compile_oracle_card(rec)
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].effects[0]["op"], THE_SEVENTH_DOCTOR_OP)

    def test_fragment_and_registry_handlers_p2_sb_61(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertEqual(
            reg.handler_for_operation(THE_RANI_MARK_OP).handler_id,
            THE_RANI_MARK_HANDLER_ID,
        )
        self.assertEqual(
            reg.handler_for_operation(THE_RANI_INVESTIGATE_OP).handler_id,
            THE_RANI_INVESTIGATE_HANDLER_ID,
        )
        self.assertEqual(
            reg.handler_for_operation(THE_SEVENTH_DOCTOR_OP).handler_id,
            THE_SEVENTH_DOCTOR_HANDLER_ID,
        )
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-61")
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")


class P2Sb61TheRaniTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_the_rani_mark_token_creates_attached_aura_plus2_goad_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6110)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        _push_trigger(engine, rani, key, label=THE_RANI_NAME)

        def _pick_bears(seat, payload, _dec):
            actions = payload.get("legal_actions", [])
            action_id = actions[0]["action_id"]
            return {"action_id": action_id, "target": bears.ref}

        _drive_stack_item(session, _pick_bears)

        marks = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield"
            and c.is_token
            and c.printed_name == THE_RANI_MARK_TOKEN_NAME
        ]
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0].attached_to, bears.object_id)
        self.assertEqual(marks[0].controller, "A")
        self.assertTrue(is_creature_goaded(engine, bears))
        self.assertTrue(any(d.player == "A" for d in bears.goaded_by))
        self.assertEqual(engine._numeric_stat(bears.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bears.object_id, "toughness"), 4)

    def test_the_rani_mark_cannot_target_self_and_autocontinues_when_alone_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6111)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        _push_trigger(engine, rani, key, label=THE_RANI_NAME)

        engine._prepare_stack_resolution()
        marks = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield"
            and c.is_token
            and c.printed_name == THE_RANI_MARK_TOKEN_NAME
        ]
        self.assertEqual(len(marks), 0)

    def test_the_rani_goaded_combat_damage_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6112)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        bears.goaded_by = [GoadDesignation(player="A", expires_at_turns_begun=2, created_turn_sequence=1)]
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_INVESTIGATE_OP)
        _push_trigger(
            engine,
            rani,
            key,
            label=THE_RANI_NAME,
            context={
                "combat": True,
                "target_kind": "player",
                "target": "C",
                "source_object_id": bears.object_id,
            },
        )
        engine._prepare_stack_resolution()
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_rani_ungoaded_or_noncombat_does_not_investigate_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6113)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_INVESTIGATE_OP)
        _push_trigger(
            engine,
            rani,
            key,
            label=THE_RANI_NAME,
            context={
                "combat": True,
                "target_kind": "player",
                "target": "C",
                "source_object_id": bears.object_id,
            },
        )
        engine._prepare_stack_resolution()
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 0)

    def test_the_rani_replay_hash_deterministic_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6114)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        snap = copy.deepcopy(engine.state)

        def _pick(seat, payload, _dec):
            return {"action_id": payload["legal_actions"][0]["action_id"], "target": bears.ref}

        _push_trigger(engine, rani, key, label=THE_RANI_NAME)
        _drive_stack_item(session, _pick)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _push_trigger(engine, engine.state.cards[rani.object_id], key, label=THE_RANI_NAME)
        _drive_stack_item(session, _pick)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb61TheSeventhDoctorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_the_seventh_doctor_wrong_guess_cast_free_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6120)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        _attach_card(engine, self.db.by_oracle_id(_SOL_RING_OID), "A", "battlefield")
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            action_id = payload["legal_actions"][0]["action_id"]
            phase = (dec or {}).get("public_context", {}).get("phase")
            if phase == "choose_card":
                return {"action_id": action_id, "card": divination.ref}
            if phase == "guess":
                pub = (dec or {}).get("public_context", {})
                # Privacy check: defending player must NOT see chosen card ref/name/mv.
                self.assertEqual(pub.get("artifact_count"), 1)
                self.assertNotIn("Divination", json.dumps(pub))
                self.assertNotIn(divination.ref, json.dumps(pub))
                return {"action_id": action_id, "guess": "not_greater"}
            if phase == "cast_offer":
                return {"action_id": action_id, "decision": "cast"}
            raise AssertionError(f"Unexpected phase {phase!r}")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "stack")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 0)

    def test_the_seventh_doctor_wrong_guess_decline_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6121)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            action_id = payload["legal_actions"][0]["action_id"]
            phase = (dec or {}).get("public_context", {}).get("phase")
            if phase == "choose_card":
                return {"action_id": action_id, "card": divination.ref}
            if phase == "guess":
                return {"action_id": action_id, "guess": "not_greater"}
            if phase == "cast_offer":
                return {"action_id": action_id, "decision": "decline"}
            raise AssertionError(f"Unexpected phase {phase!r}")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_correct_guess_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6122)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            action_id = payload["legal_actions"][0]["action_id"]
            phase = (dec or {}).get("public_context", {}).get("phase")
            if phase == "choose_card":
                return {"action_id": action_id, "card": divination.ref}
            if phase == "guess":
                return {"action_id": action_id, "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r}")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_land_wrong_guess_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6123)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        plains = _attach_card(engine, self.db.by_oracle_id(_PLAINS_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            action_id = payload["legal_actions"][0]["action_id"]
            phase = (dec or {}).get("public_context", {}).get("phase")
            if phase == "choose_card":
                return {"action_id": action_id, "card": plains.ref}
            if phase == "guess":
                return {"action_id": action_id, "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r}")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[plains.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_replay_hash_deterministic_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6124)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        snap = copy.deepcopy(engine.state)

        def _respond(seat, payload, dec):
            action_id = payload["legal_actions"][0]["action_id"]
            phase = (dec or {}).get("public_context", {}).get("phase")
            if phase == "choose_card":
                return {"action_id": action_id, "card": divination.ref}
            if phase == "guess":
                return {"action_id": action_id, "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r}")

        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )
        _drive_stack_item(session, _respond)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _push_trigger(
            engine,
            engine.state.cards[doc.object_id],
            key,
            label=THE_SEVENTH_DOCTOR_NAME,
            context={"defending_player": "B"},
        )
        _drive_stack_item(session, _respond)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
