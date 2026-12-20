"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-45`` + ``p2-b2-46``
(``p2-sb-56``).

Covers 2 cards:
1. Prisoner's Dilemma (``fecbbc79-2f74-46b3-a049-45736f904f58``, MKC, ``{3}{R}{R}``)
   - Blocker: ``casting.flashback.fixed_mana`` (already trusted).
   - Secret opponent choice: ``"silence"`` or ``"snitch"`` (stored strictly in
     server-side continuation state until every active opponent has chosen).
   - Simultaneous reveal via ``RecordChoiceIntent`` and damage via ``damage_fixed_set``:
     - All silence -> 4 damage to each opponent.
     - All snitch -> 8 damage to each opponent.
     - Mixed -> 12 damage to each opponent who chose silence, 0 to snitchers.
   - Flashback ``{5}{R}{R}`` reuses trusted ``casting.flashback.fixed_mana``.
2. The Five Doctors (``dbdd93d2-f2c6-43f9-93e6-2185c7df83bc``, WHO, ``{5}{G}``)
   - Blocker: ``casting.kicker.fixed_mana`` (already trusted).
   - ``Kicker {5}`` reuses trusted ``casting.kicker.fixed_mana``.
   - Search library and/or graveyard for up to five Doctor cards (creature
     subtype ``Doctor``, NOT cards with "Doctor" in the name per ruling 69546),
     reveal them, put into hand (or onto the battlefield if kicked), shuffle
     library if searched.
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
from quorune.kicker import KICKER_ANNOTATION
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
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
from quorune.semantic_runtime.p2_b2_45_runtime import (
    P2_B2_45_OPS,
    PRISONERS_DILEMMA_CAPABILITY,
    PRISONERS_DILEMMA_DEPS,
    PRISONERS_DILEMMA_HANDLER_ID,
    PRISONERS_DILEMMA_NAME,
    PRISONERS_DILEMMA_OP,
    PRISONERS_DILEMMA_ORACLE_ID,
    PRISONERS_DILEMMA_REVEAL_EVENT,
    PRISONERS_DILEMMA_TEMPLATE_ID,
    THE_FIVE_DOCTORS_CAPABILITY,
    THE_FIVE_DOCTORS_DEPS,
    THE_FIVE_DOCTORS_HANDLER_ID,
    THE_FIVE_DOCTORS_NAME,
    THE_FIVE_DOCTORS_OP,
    THE_FIVE_DOCTORS_ORACLE_ID,
    THE_FIVE_DOCTORS_REVEAL_EVENT,
    THE_FIVE_DOCTORS_TEMPLATE_ID,
    is_doctor_card_row,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_56.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    PRISONERS_DILEMMA_ORACLE_ID,
    THE_FIVE_DOCTORS_ORACLE_ID,
)


def _cloned_registry_with_sb56_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "damage.batch.fixed_set")
    for cap_id, deps in (
        (PRISONERS_DILEMMA_CAPABILITY, list(PRISONERS_DILEMMA_DEPS)),
        (THE_FIVE_DOCTORS_CAPABILITY, list(THE_FIVE_DOCTORS_DEPS)),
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


def _is_sb56_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_45_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 5601) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB56 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb56_trusted()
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
            if _is_sb56_program(prog):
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
    position: str = "top",
    controller: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb56_seq"):
        engine._p2_sb56_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb56_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb56_seq  # type: ignore[attr-defined]
    object_id = f"sb56obj{seq:08d}"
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
    if zone == "library" and position == "top":
        engine.state.players[seat].zones[zone].append(card.object_id)
    elif zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _make_synthetic_card(
    *,
    oracle_id: str,
    name: str,
    type_line: str,
    mana_cost: str = "{1}{U}",
    power: str | None = "2",
    toughness: str | None = "2",
    oracle_text: str = "",
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2023-10-13",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"No compiled semantic program for {oracle_id} with op={op}")


def _push_spell(
    engine: CommanderEngine,
    card: CardInstance,
    semantic_key: str,
    *,
    label: str,
    context: dict | None = None,
) -> StackItem:
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=card.owner,
        label=label,
        source_object_id=card.object_id,
        card_object_id=card.object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context=dict(context or {}),
    )
    engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


def _drive_prisoners_dilemma(
    session: CommanderSession,
    choices_by_seat: dict[str, str],
) -> list[dict]:
    """Resolve top stack item driving sequential Prisoner's Dilemma choices."""
    engine = session.engine
    captured_packets: list[dict] = []
    engine._prepare_stack_resolution()
    for _ in range(10):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        actor = next(iter(dec.payload_by_actor))
        pkt = StateProjector(engine.card_db, engine.state).packet(
            f"pilot:{actor}", ProjectionCursor()
        )
        captured_packets.append(pkt)
        choice_val = choices_by_seat[actor]
        res = session.act(
            f"pilot:{actor}",
            {"action_id": "choose", "choice": choice_val},
        )
        if not res.ok:
            raise AssertionError(f"Choice rejected for {actor}: {res.summary}")
    return captured_packets


def _drive_five_doctors(
    session: CommanderSession,
    actor: str,
    selected_refs: list[str],
) -> dict | None:
    engine = session.engine
    engine._prepare_stack_resolution()
    dec = session.state.pending_decision
    if dec is None or dec.kind == "priority":
        return None
    pkt = StateProjector(engine.card_db, engine.state).packet(
        f"pilot:{actor}", ProjectionCursor()
    )
    res = session.act(f"pilot:{actor}", {"action_id": "choose", "cards": selected_refs})
    if not res.ok:
        raise AssertionError(f"Five Doctors choice rejected: {res.summary}")
    return pkt


class P2Sb56MetadataAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_prisoners_dilemma_compiles_with_spec_p2_sb_56(self) -> None:
        rec = self.db.by_oracle_id(PRISONERS_DILEMMA_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb56_trusted(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == PRISONERS_DILEMMA_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], PRISONERS_DILEMMA_OP)
        self.assertIn("casting.flashback.fixed_mana", node.capability_closure)

    def test_the_five_doctors_compiles_with_spec_p2_sb_56(self) -> None:
        rec = self.db.by_oracle_id(THE_FIVE_DOCTORS_ORACLE_ID)
        compiled = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb56_trusted(),
            capability_profile="commander_review",
        )
        matched = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.template_id == THE_FIVE_DOCTORS_TEMPLATE_ID
        ]
        self.assertEqual(len(matched), 1)
        node = matched[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.effects[0]["op"], THE_FIVE_DOCTORS_OP)
        self.assertIn("casting.kicker.fixed_mana", node.capability_closure)

    def test_choice_handlers_registered_p2_sb_56(self) -> None:
        reg = default_semantic_choice_registry()
        pd_handler = reg.handler_for_operation(PRISONERS_DILEMMA_OP)
        fd_handler = reg.handler_for_operation(THE_FIVE_DOCTORS_OP)
        self.assertIsNotNone(pd_handler)
        self.assertIsNotNone(fd_handler)
        self.assertEqual(pd_handler.handler_id, PRISONERS_DILEMMA_HANDLER_ID)
        self.assertEqual(fd_handler.handler_id, THE_FIVE_DOCTORS_HANDLER_ID)

    def test_cap_fragment_validates_against_repo_indices_p2_sb_56(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_56.json not present on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()
        this_source = Path(__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", this_source))
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for r in cap["official_rules"]:
                self.assertIn(r, known_rules, f"Unknown rule {r} in {cap['id']}")
            for dep in cap["dependencies"]:
                self.assertIsNotNone(default_reg.capability(dep), f"Unknown dep {dep} in {cap['id']}")
            for bucket in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                for test_ref in cap[bucket]:
                    method_name = test_ref.rsplit(".", 1)[-1]
                    self.assertIn(f"def {method_name}(", this_source)


class P2Sb56PrisonersDilemmaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _setup_spell(self, seed: int) -> tuple[CommanderSession, CardInstance]:
        session, _ = _build_session(self.db, seed=seed)
        engine = session.engine
        rec = self.db.by_oracle_id(PRISONERS_DILEMMA_ORACLE_ID)
        card = _attach_card(engine, rec, "A", "stack")
        key = _find_program_key(engine, PRISONERS_DILEMMA_ORACLE_ID, PRISONERS_DILEMMA_OP)
        _push_spell(engine, card, key, label=PRISONERS_DILEMMA_NAME)
        return session, card

    def test_all_silence_deals_4_to_each_opponent_p2_sb_56(self) -> None:
        session, _ = self._setup_spell(5610)
        engine = session.engine
        before = {s: engine.state.players[s].life for s in ("A", "B", "C", "D")}
        _drive_prisoners_dilemma(session, {"B": "silence", "C": "silence", "D": "silence"})
        self.assertEqual(engine.state.players["A"].life, before["A"])
        for opp in ("B", "C", "D"):
            self.assertEqual(engine.state.players[opp].life, before[opp] - 4)
        reveal_events = [e for e in engine.state.events if e.code == PRISONERS_DILEMMA_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 1)
        self.assertEqual(reveal_events[0].details["outcome"], "all_silence")

    def test_all_snitch_deals_8_to_each_opponent_p2_sb_56(self) -> None:
        session, _ = self._setup_spell(5611)
        engine = session.engine
        before = {s: engine.state.players[s].life for s in ("A", "B", "C", "D")}
        _drive_prisoners_dilemma(session, {"B": "snitch", "C": "snitch", "D": "snitch"})
        self.assertEqual(engine.state.players["A"].life, before["A"])
        for opp in ("B", "C", "D"):
            self.assertEqual(engine.state.players[opp].life, before[opp] - 8)
        reveal_events = [e for e in engine.state.events if e.code == PRISONERS_DILEMMA_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 1)
        self.assertEqual(reveal_events[0].details["outcome"], "all_snitch")

    def test_mixed_deals_12_to_silence_choosers_only_p2_sb_56(self) -> None:
        session, _ = self._setup_spell(5612)
        engine = session.engine
        before = {s: engine.state.players[s].life for s in ("A", "B", "C", "D")}
        packets = _drive_prisoners_dilemma(
            session, {"B": "silence", "C": "snitch", "D": "silence"}
        )
        # Privacy: while C is choosing, C's decision packet must NOT reveal B's choice
        self.assertGreaterEqual(len(packets), 2)
        c_dec = packets[1].get("decision") or {}
        c_pub = json.dumps(c_dec.get("public_context") or {})
        self.assertNotIn("silence", c_pub)
        self.assertNotIn("snitch", c_pub)

        self.assertEqual(engine.state.players["A"].life, before["A"])
        self.assertEqual(engine.state.players["B"].life, before["B"] - 12)
        self.assertEqual(engine.state.players["C"].life, before["C"])
        self.assertEqual(engine.state.players["D"].life, before["D"] - 12)
        reveal_events = [e for e in engine.state.events if e.code == PRISONERS_DILEMMA_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 1)
        self.assertEqual(reveal_events[0].details["outcome"], "mixed")

    def test_invalid_choice_and_abstain_rejected_p2_sb_56(self) -> None:
        session, _ = self._setup_spell(5613)
        engine = session.engine
        engine._prepare_stack_resolution()
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        actor = next(iter(dec.payload_by_actor))
        bad_val = session.act(f"pilot:{actor}", {"action_id": "choose", "choice": "betray"})
        self.assertFalse(bad_val.ok)
        abstain = session.act(f"pilot:{actor}", {"action_id": "pass"})
        self.assertFalse(abstain.ok)

    def test_prisoners_dilemma_replay_hash_deterministic_p2_sb_56(self) -> None:
        session, _ = self._setup_spell(5614)
        engine = session.engine
        snap = copy.deepcopy(engine.state)
        choices = {"B": "silence", "C": "snitch", "D": "snitch"}
        _drive_prisoners_dilemma(session, choices)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _drive_prisoners_dilemma(session, choices)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb56TheFiveDoctorsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _setup_spell(
        self,
        seed: int,
        *,
        kicked: bool = False,
    ) -> tuple[CommanderSession, CardInstance, list[CardInstance], CardInstance]:
        session, _ = _build_session(self.db, seed=seed)
        engine = session.engine
        spell_rec = self.db.by_oracle_id(THE_FIVE_DOCTORS_ORACLE_ID)
        spell_card = _attach_card(engine, spell_rec, "A", "stack")

        doctors: list[CardInstance] = []
        for idx in range(3):
            doc_rec = _make_synthetic_card(
                oracle_id=f"00000000-0000-0000-0000-00000000d00{idx}",
                name=f"Test Doctor #{idx + 1}",
                type_line="Legendary Creature — Time Lord Doctor",
            )
            zone = "graveyard" if idx == 2 else "library"
            doctors.append(_attach_card(engine, doc_rec, "A", zone))

        # Ruling 69546 decoy: has "Doctor" in name but NOT Doctor subtype
        decoy_rec = _make_synthetic_card(
            oracle_id="00000000-0000-0000-0000-00000000de01",
            name="Doctor's Assistant",
            type_line="Creature — Human",
        )
        decoy = _attach_card(engine, decoy_rec, "A", "library")
        self.assertFalse(is_doctor_card_row(decoy_rec))

        key = _find_program_key(engine, THE_FIVE_DOCTORS_ORACLE_ID, THE_FIVE_DOCTORS_OP)
        ctx = {KICKER_ANNOTATION: True} if kicked else {}
        _push_spell(engine, spell_card, key, label=THE_FIVE_DOCTORS_NAME, context=ctx)
        return session, spell_card, doctors, decoy

    def test_unkicked_puts_doctors_into_hand_and_excludes_decoy_p2_sb_56(self) -> None:
        session, _, doctors, decoy = self._setup_spell(5620, kicked=False)
        engine = session.engine
        selected = [d.ref for d in doctors]
        pkt = _drive_five_doctors(session, "A", selected)
        self.assertIsNotNone(pkt)
        legal_refs = pkt["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        for d in doctors:
            self.assertIn(d.ref, legal_refs)
            self.assertEqual(engine.state.cards[d.object_id].zone, "hand")
        self.assertNotIn(decoy.ref, legal_refs)
        self.assertEqual(engine.state.cards[decoy.object_id].zone, "library")
        reveals = [e for e in engine.state.events if e.code == THE_FIVE_DOCTORS_REVEAL_EVENT]
        self.assertEqual(len(reveals), 1)
        self.assertFalse(reveals[0].details["kicked"])

    def test_kicked_puts_doctors_onto_battlefield_p2_sb_56(self) -> None:
        session, _, doctors, decoy = self._setup_spell(5621, kicked=True)
        engine = session.engine
        selected = [d.ref for d in doctors]
        _drive_five_doctors(session, "A", selected)
        for d in doctors:
            self.assertEqual(engine.state.cards[d.object_id].zone, "battlefield")
            self.assertEqual(engine.state.cards[d.object_id].controller, "A")
        self.assertEqual(engine.state.cards[decoy.object_id].zone, "library")
        reveals = [e for e in engine.state.events if e.code == THE_FIVE_DOCTORS_REVEAL_EVENT]
        self.assertEqual(len(reveals), 1)
        self.assertTrue(reveals[0].details["kicked"])

    def test_decoy_selection_and_duplicates_rejected_p2_sb_56(self) -> None:
        session, _, doctors, decoy = self._setup_spell(5622, kicked=False)
        session.engine._prepare_stack_resolution()
        bad_decoy = session.act("pilot:A", {"action_id": "choose", "cards": [decoy.ref]})
        self.assertFalse(bad_decoy.ok)
        bad_dup = session.act("pilot:A", {"action_id": "choose", "cards": [doctors[0].ref, doctors[0].ref]})
        self.assertFalse(bad_dup.ok)

    def test_the_five_doctors_replay_hash_deterministic_p2_sb_56(self) -> None:
        session, _, doctors, _ = self._setup_spell(5623, kicked=True)
        engine = session.engine
        snap = copy.deepcopy(engine.state)
        selected = [d.ref for d in doctors]
        _drive_five_doctors(session, "A", selected)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _drive_five_doctors(session, "A", selected)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
