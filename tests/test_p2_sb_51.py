"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-36`` (``p2-sb-51``).

Covers 2 Doctor Who (WHO) cards:
1. Gallifrey Stands (``52680471-a407-418b-9e74-c32308322772``, ``{4}{W}{U}``)
   - Node 0: Already exact via ``move-fixed-public-set-70432c57fb293da7-v1``
     (when Gallifrey Stands enters, return all Doctor cards from your graveyard to your hand).
   - Node 1: At the beginning of your upkeep, you may put a Doctor creature card
     from your hand onto the battlefield. Then if you control thirteen or more
     Doctors, you win the game. (Actor-private choice, non-intervening-if win check.)
2. The Eighth Doctor (``0956bc16-ff04-4e96-8059-ef62afa2405f``, ``{4}{W}{U}``)
   - Node 0: Already exact via ``mill-fixed-controller-v1``
     (when The Eighth Doctor enters, mill three cards).
   - Node 1: Once during each of your turns, you may play a historic land or cast
     a historic permanent spell from your graveyard. If you do, it gains
     "If this permanent would leave the battlefield, exile it instead of putting
     it anywhere else." (CR 305.1, 400.7, 614.1a, 700.6.)
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.zone_transition_model import ZoneTransitionKind
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.land_play_permissions import consume_land_play_permission, selected_land_play_permission
from quorune.rules.source_land_plays import source_land_offer_variants
from quorune.rules.zone_action_permissions import compiled_land_play_permission, compiled_zone_cast_permission
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_static_control_07_runtime import (
    EIGHTH_DOCTOR_CAPABILITY,
    EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION,
    EIGHTH_DOCTOR_NAME,
    EIGHTH_DOCTOR_ORACLE_ID,
    EIGHTH_DOCTOR_RUNTIME_DEPS,
    EIGHTH_DOCTOR_TEMPLATE_ID,
    EIGHTH_DOCTOR_USAGE_ANNOTATION,
    GALLIFREY_CAPABILITY,
    GALLIFREY_NAME,
    GALLIFREY_ORACLE_ID,
    GALLIFREY_PUT_HANDLER_ID,
    GALLIFREY_PUT_OP,
    GALLIFREY_RUNTIME_DEPS,
    GALLIFREY_TEMPLATE_ID,
    GALLIFREY_WIN_HANDLER_ID,
    GALLIFREY_WIN_OP,
    P2_B2_36_CAPABILITIES,
    EighthDoctorLandPlayChoice,
    commit_eighth_doctor_spell_cast,
    count_controlled_doctors,
    eighth_doctor_land_play_permission,
    eighth_doctor_ltb_exile_replacements,
    eighth_doctor_sources,
    eighth_doctor_spell_cast_permission,
    ensure_eighth_doctor_program,
    is_historic_land_type_line,
    is_historic_permanent_spell_type_line,
    is_historic_type_line,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_TARGET_ORACLE_IDS = (GALLIFREY_ORACLE_ID, EIGHTH_DOCTOR_ORACLE_ID)


def _cloned_registry_with_sb51_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "trigger.placement.apnap")
    for cap_id, deps in (
        (GALLIFREY_CAPABILITY, list(GALLIFREY_RUNTIME_DEPS)),
        (EIGHTH_DOCTOR_CAPABILITY, list(EIGHTH_DOCTOR_RUNTIME_DEPS)),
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
    reg = CapabilityRegistry(raw)
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb51_program(prog) -> bool:
    caps = set(prog.capability_dependencies or ())
    return bool(caps & set(P2_B2_36_CAPABILITIES))


def _lookup_optional(db: CardDatabase, name: str):
    try:
        return db.lookup(name)
    except Exception:
        return None


def _build_session(db: CardDatabase, seed: int = 5101) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB51 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = _cloned_registry_with_sb51_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            deps = tuple(prog.capability_dependencies or ())
            if _is_sb51_program(prog) or (
                deps and trusted_reg.closure(deps, profile="commander_review").trusted
            ):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)
    target_keys.add(ensure_eighth_doctor_program(sem, trust_level="trusted"))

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
) -> CardInstance:
    if not hasattr(engine, "_p2_sb51_seq"):
        engine._p2_sb51_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb51_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb51obj{engine._p2_sb51_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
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
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    ref: str | None = None,
) -> CardInstance:
    return _attach_card(engine, engine.card_db.lookup(name), seat, zone, ref=ref)


def _clear_priority(engine: CommanderEngine) -> None:
    dec = engine.state.pending_decision
    if dec is not None and dec.kind == "priority":
        engine.permissions.invalidate_current()


def _resolve_until_choice_or_empty(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.winner is not None:
            return
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            payload = dec.payload_by_actor.get(actor, {})
            order = [t["id"] if isinstance(t, dict) else t for t in payload.get("triggers", ())]
            res = session.act(f"pilot:{actor}", {"action_id": "order", "order": order})
            if not res.ok:
                raise AssertionError(f"trigger order failed for {actor}: {res.summary}")
            continue
        if engine.state.pending_trigger_batches and (dec is None or dec.kind == "priority"):
            _clear_priority(engine)
            begin_pending_trigger_batch(engine)
            dec = session.state.pending_decision
            if dec is not None and dec.kind != "priority":
                continue
            engine._grant_priority(engine.state.active_player)
            engine.pump()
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
            engine.pump()
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _refresh_priority(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def _cast_from_graveyard(
    session: CommanderSession,
    seat: str,
    card: CardInstance,
    *,
    priority_window_holds: dict | None = None,
) -> None:
    eng = session.engine
    eng.state.active_player = seat
    eng.state.phase = "precombat_main"
    eng.state.step = "main"
    _refresh_priority(session, seat)
    res = session.act(
        f"pilot:{seat}",
        {"action_id": f"cast:{card.ref}", "pay": "auto"},
        priority_window_holds=priority_window_holds,
    )
    assert res.ok, f"Failed to cast {card.printed_name} from graveyard: {res.summary}"


def _queue_gallifrey_upkeep_trigger(engine: CommanderEngine, gallifrey: CardInstance) -> str:
    program = next(
        p
        for p in engine.semantics.programs_for_oracle(GALLIFREY_ORACLE_ID)
        if p.active_zone == "battlefield" and p.event == "step.begin"
    )
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=gallifrey.controller,
        label="Gallifrey Stands — upkeep",
        source_object_id=gallifrey.object_id,
        semantic_key=program.key,
        visibility=list(engine.seats),
        context={
            "event": "step.begin",
            "step": "upkeep",
            "player": gallifrey.controller,
        },
    )
    engine.state.stack.append(item)
    return ref


def _doctor_card_names(db: CardDatabase) -> list[str]:
    candidates = [
        "The First Doctor",
        "The Second Doctor",
        "The Third Doctor",
        "The Fourth Doctor",
        "The Fifth Doctor",
        "The Sixth Doctor",
        "The Seventh Doctor",
        "The Eighth Doctor",
        "The Ninth Doctor",
        "The Tenth Doctor",
        "The Eleventh Doctor",
        "The Twelfth Doctor",
        "The Thirteenth Doctor",
        "The Fourteenth Doctor",
        "The Fifteenth Doctor",
        "The War Doctor",
    ]
    return [n for n in candidates if _lookup_optional(db, n) is not None]


class P2Sb51GallifreyStandsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        if _lookup_optional(cls.db, GALLIFREY_NAME) is None:
            raise unittest.SkipTest(f"{GALLIFREY_NAME} not present in pinned catalog")
        cls.doctors = _doctor_card_names(cls.db)
        if len(cls.doctors) < 14:
            raise unittest.SkipTest(f"Need >=14 Doctor cards in catalog, found {len(cls.doctors)}")

    def test_compile_and_registry_wiring_gallifrey_p2_sb_51(self) -> None:
        rec = self.db.lookup(GALLIFREY_NAME)
        self.assertEqual(rec.oracle_id, GALLIFREY_ORACLE_ID)
        caps = load_default_capability_registry()
        oc = compile_oracle_card(rec, capability_registry=caps)
        face = oc.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertEqual(face.nodes[0].template_id, "move-fixed-public-set-70432c57fb293da7-v1")
        node1 = face.nodes[1]
        self.assertEqual(node1.template_id, GALLIFREY_TEMPLATE_ID)
        self.assertEqual(node1.event, "step.begin")
        self.assertEqual(tuple(e["op"] for e in node1.effects), (GALLIFREY_PUT_OP, GALLIFREY_WIN_OP))

        trusted_oc = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb51_trusted(),
            capability_profile="commander_review",
        )
        self.assertIn(GALLIFREY_CAPABILITY, trusted_oc.faces[0].nodes[1].capability_closure or ())

        handlers = {h["handler_id"] for h in default_semantic_handler_registry().inventory()}
        self.assertIn(GALLIFREY_WIN_HANDLER_ID, handlers)
        desc = default_semantic_choice_registry().describe(GALLIFREY_PUT_OP)
        self.assertEqual(desc["handler_id"], GALLIFREY_PUT_HANDLER_ID)

    def test_upkeep_puts_doctor_creature_and_wins_at_thirteen_p2_sb_51(self) -> None:
        session, _ = _build_session(self.db, seed=5101)
        engine = session.engine
        gallifrey = _add_card(engine, GALLIFREY_NAME, "A", "battlefield")
        for doc_name in self.doctors[:12]:
            _add_card(engine, doc_name, "A", "battlefield")
        hand_doc = _add_card(engine, self.doctors[12], "A", "hand")
        self.assertEqual(count_controlled_doctors(engine, "A"), 12)

        _queue_gallifrey_upkeep_trigger(engine, gallifrey)
        _resolve_until_choice_or_empty(session)

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertIn("A", dec.payload_by_actor)
        legal_refs = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(legal_refs, [hand_doc.ref])

        # Privacy: opponent B must not see A's private hand card ref in projection
        packet_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn(hand_doc.ref, repr(packet_b))

        res = session.act("pilot:A", {"action_id": "choose", "cards": [hand_doc.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNotNone(res.summary)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(hand_doc.zone, "battlefield")
        self.assertEqual(count_controlled_doctors(engine, "A"), 13)
        self.assertEqual(engine.state.winner, "A")

    def test_upkeep_decline_with_thirteen_doctors_still_wins_p2_sb_51(self) -> None:
        session, _ = _build_session(self.db, seed=5102)
        engine = session.engine
        gallifrey = _add_card(engine, GALLIFREY_NAME, "A", "battlefield")
        for doc_name in self.doctors[:13]:
            _add_card(engine, doc_name, "A", "battlefield")
        hand_doc = _add_card(engine, self.doctors[13], "A", "hand")

        _queue_gallifrey_upkeep_trigger(engine, gallifrey)
        _resolve_until_choice_or_empty(session)
        self.assertIsNotNone(session.state.pending_decision)
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        _resolve_until_choice_or_empty(session)

        self.assertEqual(hand_doc.zone, "hand")
        self.assertEqual(count_controlled_doctors(engine, "A"), 13)
        self.assertEqual(engine.state.winner, "A")

    def test_upkeep_empty_hand_with_twelve_doctors_does_not_win_p2_sb_51(self) -> None:
        session, _ = _build_session(self.db, seed=5103)
        engine = session.engine
        gallifrey = _add_card(engine, GALLIFREY_NAME, "A", "battlefield")
        for doc_name in self.doctors[:12]:
            _add_card(engine, doc_name, "A", "battlefield")
        # Opponent doctors must not count toward seat A's total
        _add_card(engine, self.doctors[12], "B", "battlefield")
        non_doc = _add_card(engine, "Plains", "A", "hand")

        _queue_gallifrey_upkeep_trigger(engine, gallifrey)
        _resolve_until_choice_or_empty(session)
        dec = session.state.pending_decision
        self.assertTrue(dec is None or dec.kind == "priority")
        self.assertEqual(non_doc.zone, "hand")
        self.assertEqual(count_controlled_doctors(engine, "A"), 12)
        self.assertIsNone(engine.state.winner)

    def test_gallifrey_deterministic_replay_hash_p2_sb_51(self) -> None:
        session, _ = _build_session(self.db, seed=5104)
        engine = session.engine
        gallifrey = _add_card(engine, GALLIFREY_NAME, "A", "battlefield")
        for doc_name in self.doctors[:12]:
            _add_card(engine, doc_name, "A", "battlefield")
        hand_doc = _add_card(engine, self.doctors[12], "A", "hand")
        _queue_gallifrey_upkeep_trigger(engine, gallifrey)
        _resolve_until_choice_or_empty(session)
        snap = copy.deepcopy(engine.state)

        hashes: list[str] = []
        for _ in range(2):
            engine.state = copy.deepcopy(snap)
            engine.permissions = CapabilityManager(engine.state)
            res = session.act("pilot:A", {"action_id": "choose", "cards": [hand_doc.ref]})
            self.assertTrue(res.ok, res.summary)
            _resolve_until_choice_or_empty(session)
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb51EighthDoctorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        if _lookup_optional(cls.db, EIGHTH_DOCTOR_NAME) is None:
            raise unittest.SkipTest(f"{EIGHTH_DOCTOR_NAME} not present in pinned catalog")
        cls.historic_land = (
            "Academy Ruins"
            if _lookup_optional(cls.db, "Academy Ruins") is not None
            else ("Seat of the Synod" if _lookup_optional(cls.db, "Seat of the Synod") is not None else None)
        )
        cls.historic_spell = "Sol Ring" if _lookup_optional(cls.db, "Sol Ring") is not None else None
        cls.nonhistoric_creature = "Grizzly Bears" if _lookup_optional(cls.db, "Grizzly Bears") is not None else None

    def test_compile_and_historic_classification_p2_sb_51(self) -> None:
        rec = self.db.lookup(EIGHTH_DOCTOR_NAME)
        self.assertEqual(rec.oracle_id, EIGHTH_DOCTOR_ORACLE_ID)
        caps = load_default_capability_registry()
        oc = compile_oracle_card(rec, capability_registry=caps)
        face = oc.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertEqual(face.nodes[0].template_id, "mill-fixed-controller-v1")
        node1 = face.nodes[1]
        self.assertEqual(node1.template_id, EIGHTH_DOCTOR_TEMPLATE_ID)
        self.assertEqual(node1.kind, "static_ability")

        trusted_oc = compile_oracle_card(
            rec,
            capability_registry=_cloned_registry_with_sb51_trusted(),
            capability_profile="commander_review",
        )
        self.assertIn(EIGHTH_DOCTOR_CAPABILITY, trusted_oc.faces[0].nodes[1].capability_closure or ())

        self.assertTrue(is_historic_type_line("Legendary Creature — Time Lord Doctor"))
        self.assertTrue(is_historic_type_line("Artifact"))
        self.assertTrue(is_historic_type_line("Enchantment — Saga"))
        self.assertFalse(is_historic_type_line("Basic Land — Plains"))
        self.assertTrue(is_historic_land_type_line("Legendary Land"))
        self.assertTrue(is_historic_land_type_line("Artifact Land"))
        self.assertTrue(is_historic_land_type_line("Enchantment Land — Saga"))
        self.assertFalse(is_historic_land_type_line("Basic Land — Plains"))
        self.assertTrue(is_historic_permanent_spell_type_line("Artifact"))
        self.assertTrue(is_historic_permanent_spell_type_line("Legendary Creature — Elf"))
        self.assertFalse(is_historic_permanent_spell_type_line("Legendary Sorcery"))
        self.assertFalse(is_historic_permanent_spell_type_line("Legendary Instant"))
        self.assertFalse(is_historic_permanent_spell_type_line("Legendary Land"))
        self.assertFalse(is_historic_permanent_spell_type_line("Creature — Bear"))

    def test_graveyard_historic_land_play_once_per_turn_and_ltb_exile_p2_sb_51(self) -> None:
        if self.historic_land is None:
            self.skipTest("No historic land fixture card in pinned catalog")
        session, _ = _build_session(self.db, seed=5111)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players["A"].land_plays_remaining = 2

        doctor = _add_card(engine, EIGHTH_DOCTOR_NAME, "A", "battlefield")
        h_land = _add_card(engine, self.historic_land, "A", "graveyard")
        h_land2 = _add_card(engine, self.historic_land, "A", "graveyard")
        plains = _add_card(engine, "Plains", "A", "graveyard")

        self.assertTrue(compiled_land_play_permission(engine, "A", h_land))
        self.assertFalse(compiled_land_play_permission(engine, "A", plains))
        self.assertFalse(eighth_doctor_land_play_permission(engine, "B", h_land))

        # Action catalog offer surface includes graveyard historic land via source_land_offer_variants
        variants = source_land_offer_variants(
            engine,
            "A",
            h_land,
            {"id": f"play-land:{h_land.ref}", "action": "play_land", "label": f"Play {self.historic_land}"},
        )
        self.assertEqual(len(variants), 1)
        self.assertEqual(variants[0]["permission_source"], doctor.ref)

        selected = selected_land_play_permission(
            engine, "A", {"card": h_land.ref, "from": "graveyard"},
        )
        self.assertIsInstance(selected, EighthDoctorLandPlayChoice)
        engine.move_card(
            h_land.object_id,
            "battlefield",
            controller="A",
            putting_player="A",
            reason="land play",
            semantic_events=True,
        )
        consume_land_play_permission(
            engine, "A", selected, played_card=h_land, type_line=self.db.lookup(self.historic_land).type_line,
        )
        self.assertEqual(h_land.zone, "battlefield")
        self.assertIn(EIGHTH_DOCTOR_USAGE_ANNOTATION, doctor.annotations)
        self.assertIn(EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION, h_land.annotations)
        self.assertFalse(compiled_land_play_permission(engine, "A", h_land2))
        self.assertEqual(eighth_doctor_sources(engine, "A"), ())

        replacements = eighth_doctor_ltb_exile_replacements(engine.state)
        self.assertEqual(len(replacements), 1)
        engine.move_card(h_land.object_id, "graveyard", reason="destroy", semantic_events=True)
        self.assertEqual(h_land.zone, "exile")

    def test_graveyard_historic_spell_cast_cr4007_ltb_exile_p2_sb_51(self) -> None:
        if self.historic_spell is None or self.nonhistoric_creature is None:
            self.skipTest("Missing Sol Ring or Grizzly Bears in pinned catalog")
        session, _ = _build_session(self.db, seed=5112)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"

        doctor = _add_card(engine, EIGHTH_DOCTOR_NAME, "A", "battlefield")
        sol_ring = _add_card(engine, self.historic_spell, "A", "graveyard")
        bears = _add_card(engine, self.nonhistoric_creature, "A", "graveyard")

        self.assertTrue(compiled_zone_cast_permission(engine, "A", sol_ring))
        self.assertFalse(compiled_zone_cast_permission(engine, "A", bears))
        self.assertFalse(eighth_doctor_spell_cast_permission(engine, "B", sol_ring))

        engine.state.players["A"].mana_pool["C"] = 1
        _cast_from_graveyard(session, "A", sol_ring)
        self.assertIn(EIGHTH_DOCTOR_USAGE_ANNOTATION, doctor.annotations)
        self.assertEqual(eighth_doctor_sources(engine, "A"), ())

        _resolve_until_choice_or_empty(session)
        self.assertEqual(sol_ring.zone, "battlefield")
        self.assertEqual(len(eighth_doctor_ltb_exile_replacements(engine.state)), 1)

        engine.move_card(sol_ring.object_id, "hand", reason="bounce", semantic_events=True)
        self.assertEqual(sol_ring.zone, "exile")

    def test_eighth_doctor_countered_spell_does_not_gain_ltb_exile_p2_sb_51(self) -> None:
        from quorune.turn_priority_model import PriorityWindowHolds

        if self.historic_spell is None:
            self.skipTest("Missing Sol Ring in pinned catalog")
        session, _ = _build_session(self.db, seed=5113)
        engine = session.engine
        engine.state.active_player = "A"
        _add_card(engine, EIGHTH_DOCTOR_NAME, "A", "battlefield")
        sol_ring = _add_card(engine, self.historic_spell, "A", "graveyard")
        engine.state.players["A"].mana_pool["C"] = 1
        _cast_from_graveyard(
            session,
            "A",
            sol_ring,
            priority_window_holds={"A": PriorityWindowHolds(steps=(), preserve_empty=True)},
        )
        self.assertEqual(sol_ring.zone, "stack")
        # Counter the spell on the stack -> goes straight to graveyard
        engine.state.stack = [s for s in engine.state.stack if s.card_object_id != sol_ring.object_id]
        engine.move_card(
            sol_ring.object_id,
            "graveyard",
            transition_kind=ZoneTransitionKind.COUNTERED_SPELL,
            reason="countered",
            semantic_events=True,
        )
        self.assertEqual(sol_ring.zone, "graveyard")
        self.assertEqual(len(eighth_doctor_ltb_exile_replacements(engine.state)), 0)
        engine.move_card(sol_ring.object_id, "battlefield", controller="A", reason="reanimate", semantic_events=True)
        self.assertEqual(len(eighth_doctor_ltb_exile_replacements(engine.state)), 0)
        engine.move_card(sol_ring.object_id, "graveyard", reason="destroy", semantic_events=True)
        self.assertEqual(sol_ring.zone, "graveyard")

    def test_eighth_doctor_opponent_turn_and_blink_reset_p2_sb_51(self) -> None:
        if self.historic_spell is None:
            self.skipTest("Missing Sol Ring in pinned catalog")
        session, _ = _build_session(self.db, seed=5114)
        engine = session.engine
        doctor = _add_card(engine, EIGHTH_DOCTOR_NAME, "A", "battlefield")
        sol_ring = _add_card(engine, self.historic_spell, "A", "graveyard")

        engine.state.active_player = "B"
        self.assertEqual(eighth_doctor_sources(engine, "A"), ())
        self.assertFalse(compiled_zone_cast_permission(engine, "A", sol_ring))

        engine.state.active_player = "A"
        self.assertEqual(len(eighth_doctor_sources(engine, "A")), 1)
        doctor.annotations[EIGHTH_DOCTOR_USAGE_ANNOTATION] = {
            "logical_object_id": doctor.logical_object_id,
            "turn_sequence": engine.state.turn_sequence,
        }
        self.assertEqual(eighth_doctor_sources(engine, "A"), ())
        engine.move_card(doctor.object_id, "exile", reason="blink-out", semantic_events=False)
        engine.move_card(doctor.object_id, "battlefield", controller="A", reason="blink-in", semantic_events=False)
        self.assertEqual(len(eighth_doctor_sources(engine, "A")), 1)

    def test_eighth_doctor_privacy_and_replay_hash_p2_sb_51(self) -> None:
        if self.historic_spell is None:
            self.skipTest("Missing Sol Ring in pinned catalog")
        session, _ = _build_session(self.db, seed=5115)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        _add_card(engine, EIGHTH_DOCTOR_NAME, "A", "battlefield")
        sol_ring = _add_card(engine, self.historic_spell, "A", "graveyard")
        secret_hand = _add_card(engine, "Plains", "A", "hand")
        engine.state.players["A"].mana_pool["C"] = 1
        _refresh_priority(session, "A")
        snap = copy.deepcopy(engine.state)

        hashes: list[str] = []
        for _ in range(2):
            engine.state = copy.deepcopy(snap)
            engine.permissions = CapabilityManager(engine.state)
            packet_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
            self.assertNotIn(secret_hand.ref, repr(packet_b))
            cur_sol = engine.state.cards[sol_ring.object_id]
            _cast_from_graveyard(session, "A", cur_sol)
            _resolve_until_choice_or_empty(session)
            engine.move_card(cur_sol.object_id, "graveyard", reason="destroy", semantic_events=True)
            self.assertEqual(cur_sol.zone, "exile")
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
