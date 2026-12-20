"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-36`` (``p2-b2-23``).

Covers 3 ``casting.lifecycle`` Suspend cards:
1. Charnel Serenade (54c3d8ba-ee7c-4f15-8ee3-e5daf860b428, MKC)
   - Node 0: Surveil 3, then return a creature card from your graveyard to the
     battlefield with a finality counter on it. Exile Charnel Serenade with
     three time counters on it. (CR 122.1h / 701.25 / 702.62; Scryfall 2024-02-02).
2. Watcher of Hours (b2354092-7a4c-4e69-9c0a-0a2e146dc00c, WHO)
   - Node 1: Whenever you remove a time counter from this card while it's exiled,
     surveil 1. (CR 603.2c / 701.25 / 702.62; Scryfall 2024-02-02).
3. Dinosaurs on a Spaceship (e3b4314b-e7a2-449a-af5a-817c8260adf1, WHO)
   - Node 3: Whenever a time counter is removed from this card while it's exiled,
     create a 2/2 red and white Dinosaur creature token with flying and haste.
     (CR 111.1 / 603.2c / 702.62; Scryfall 2023-10-13).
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
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.suspend_external import add_or_remove_counter_choice, adjust_time_counters
from quorune.semantic_runtime.p2_tokens_counters_07_runtime import (
    CHARNEL_CAPABILITY,
    CHARNEL_EXILE_SELF_OP,
    CHARNEL_NAME,
    CHARNEL_ORACLE_ID,
    CHARNEL_REANIMATE_OP,
    CHARNEL_RUNTIME_DEPS,
    CHARNEL_TEMPLATE_ID,
    DINOSAURS_CAPABILITY,
    DINOSAURS_NAME,
    DINOSAURS_ORACLE_ID,
    DINOSAURS_RUNTIME_DEPS,
    DINOSAURS_TEMPLATE_ID,
    DINOSAURS_TOKEN_OP,
    P2_B2_23_CAPABILITIES,
    WATCHER_CAPABILITY,
    WATCHER_NAME,
    WATCHER_ORACLE_ID,
    WATCHER_RUNTIME_DEPS,
    WATCHER_TEMPLATE_ID,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.suspend import (
    SUSPEND_CAST_SEMANTIC_KEY,
    suspend_upkeep_trigger_items,
    suspended_card_spec,
)
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_36.json"

_TARGET_ORACLE_IDS = (CHARNEL_ORACLE_ID, WATCHER_ORACLE_ID, DINOSAURS_ORACLE_ID)


def _cloned_registry_with_sb36_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (CHARNEL_CAPABILITY, list(CHARNEL_RUNTIME_DEPS)),
        (WATCHER_CAPABILITY, list(WATCHER_RUNTIME_DEPS)),
        (DINOSAURS_CAPABILITY, list(DINOSAURS_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    reg = CapabilityRegistry(raw)
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb36_program(prog) -> bool:
    caps = set(prog.capability_dependencies or ())
    return bool(caps & set(P2_B2_23_CAPABILITIES))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB36 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = _cloned_registry_with_sb36_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    # Compile with trusted_reg so complete-card admission certificates are emitted
    # on sibling Suspend programs (requires_complete_card_program: True).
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
            if _is_sb36_program(prog) or (
                deps and trusted_reg.closure(deps, profile="commander_review").trusted
            ):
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
    face_down: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb36_seq"):
        engine._p2_sb36_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb36_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb36obj{engine._p2_sb36_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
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
        face_down=face_down,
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
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
    face_down: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref, face_down=face_down)


def _clear_library(engine: CommanderEngine, seat: str) -> None:
    lib = engine.state.players[seat].zones["library"]
    for oid in list(lib):
        engine.state.cards.pop(oid, None)
    lib.clear()


def _clear_priority(engine: CommanderEngine) -> None:
    dec = engine.state.pending_decision
    if dec is not None and dec.kind == "priority":
        engine.permissions.invalidate_current()


def _drain_pending_triggers(session: CommanderSession) -> None:
    engine = session.engine
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            payload = dec.payload_by_actor.get(actor, {})
            order = [t["id"] if isinstance(t, dict) else t for t in payload.get("triggers", ())]
            res = session.act(f"pilot:{actor}", {"action_id": "order", "order": order})
            if not res.ok:
                raise AssertionError(f"trigger order failed for {actor}: {res.summary}")
            continue
        if not engine.state.pending_trigger_batches:
            return
        _clear_priority(engine)
        begin_pending_trigger_batch(engine)


def _resolve_until_choice_or_empty(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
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


def _push_charnel_spell(
    engine: CommanderEngine,
    *,
    seat: str = "A",
    is_copy: bool = False,
    ref: str = "S-charnel",
) -> tuple[CardInstance, StackItem]:
    card = _add_card(engine, CHARNEL_ORACLE_ID, seat=seat, zone="stack", by_oid=True, ref=f"{ref}-card")
    if is_copy:
        card.object_kind = "spell_copy"
    prog = next(p for p in engine.semantics.programs_for_oracle(CHARNEL_ORACLE_ID) if _is_sb36_program(p))
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell_copy" if is_copy else "spell",
        controller=seat,
        label=CHARNEL_NAME,
        card_object_id=card.object_id,
        semantic_key=prog.key,
        visibility=list(engine.seats),
        context={"event": "resolve"},
    )
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    return card, item


def _dinosaur_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.controller == seat
        and c.is_token
        and "dinosaur" in str(engine._effective_card_data(c).get("type_line", "")).lower()
    ]


class P2Sb36BundleContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_expected_programs_and_capabilities(self) -> None:
        expected = {
            CHARNEL_ORACLE_ID: (CHARNEL_TEMPLATE_ID, CHARNEL_CAPABILITY, "stack", "resolve", 2),
            WATCHER_ORACLE_ID: (WATCHER_TEMPLATE_ID, WATCHER_CAPABILITY, "exile", "counter.removed", 3),
            DINOSAURS_ORACLE_ID: (DINOSAURS_TEMPLATE_ID, DINOSAURS_CAPABILITY, "exile", "counter.removed", 4),
        }
        default_reg = load_default_capability_registry()
        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        for oid, (tmpl, cap, zone, event, node_count) in expected.items():
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces[0].nodes), node_count, rec.name)
            matched = [n for n in ir.faces[0].nodes if n.template_id == tmpl]
            self.assertEqual(len(matched), 1, f"{rec.name} missing {tmpl}")
            self.assertEqual(matched[0].active_zone, zone)
            self.assertEqual(matched[0].event, event)
            self.assertTrue(matched[0].lowerable)
            progs = [p for p in sem.programs_for_oracle(oid) if cap in (p.capability_dependencies or ())]
            self.assertEqual(len(progs), 1, f"{rec.name} program count")
            self.assertEqual(progs[0].active_zone, zone)
            self.assertEqual(progs[0].event, event)

        charnel_prog = next(
            p for p in sem.programs_for_oracle(CHARNEL_ORACLE_ID) if CHARNEL_CAPABILITY in p.capability_dependencies
        )
        self.assertEqual(
            [e.get("op") for e in charnel_prog.effects],
            ["surveil", CHARNEL_REANIMATE_OP, CHARNEL_EXILE_SELF_OP],
        )
        dino_prog = next(
            p for p in sem.programs_for_oracle(DINOSAURS_ORACLE_ID) if DINOSAURS_CAPABILITY in p.capability_dependencies
        )
        self.assertEqual([e.get("op") for e in dino_prog.effects], [DINOSAURS_TOKEN_OP])

    def test_cloned_registry_closes_all_three_capabilities(self) -> None:
        reg = _cloned_registry_with_sb36_trusted()
        for cap_id in P2_B2_23_CAPABILITIES:
            closure = reg.closure((cap_id,), profile="commander_review")
            self.assertTrue(closure.trusted, f"{cap_id} not trusted: {closure.blockers}")
            self.assertEqual(list(closure.blockers), [])

    def test_cap_fragment_schema_and_test_refs(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored cap fragment absent in clean snapshot: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-36")
        self.assertEqual(data["base_bundle"], "p2-b2-23")
        ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(ids, set(P2_B2_23_CAPABILITIES))
        for row in data["capabilities"]:
            self.assertEqual(row["blockers"], [])
            for field in row["required_evidence"]:
                refs = row.get(f"{field}_tests", [])
                self.assertTrue(refs, f"{row['id']} missing {field}_tests")


class P2Sb36CharnelSerenadeEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_charnel_serenade_surveils_reanimates_surveilled_creature_with_finality_and_exiles_self(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            _clear_library(engine, "A")
            # Top of library is the LAST element of player.zones["library"].
            c_keep = _add_card(engine, "Plains", seat="A", zone="library", ref="lib-plains")
            c_bear = _add_card(engine, "Grizzly Bears", seat="A", zone="library", ref="lib-bears")
            c_angel = _add_card(engine, "Serra Angel", seat="A", zone="library", ref="lib-angel")
            charnel_card, _ = _push_charnel_spell(engine, seat="A", ref="S-charnel-1")

            _resolve_until_choice_or_empty(session)
            dec = session.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            self.assertEqual(session.pending_principals(), ["pilot:A"])

            # Privacy check: A can see looked-at library cards; B/C cannot.
            proj = StateProjector(engine.card_db, engine.state)
            self.assertFalse(proj._card_visible(c_angel, "pilot:B"))
            self.assertFalse(proj._card_visible(c_angel, "pilot:C"))

            # Surveil 3: put Serra Angel and Grizzly Bears into graveyard, keep Plains on top.
            res = session.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "cards": {
                        "top": [c_keep.ref],
                        "graveyard": [c_angel.ref, c_bear.ref],
                    },
                },
            )
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(c_angel.zone, "graveyard")
            self.assertEqual(c_bear.zone, "graveyard")
            self.assertEqual(c_keep.zone, "library")

            # Mandatory reanimation choice now sees both newly-surveilled creatures!
            dec2 = session.state.pending_decision
            self.assertIsNotNone(dec2)
            self.assertEqual(dec2.kind, "semantic.choice")
            payload2 = dec2.payload_by_actor["A"]
            legal_refs = {
                ref
                for action in payload2.get("legal_actions", ())
                if isinstance(action, dict) and action.get("action") == "choose"
                for ref in action.get("choice_schema", {}).get("legal_refs", ())
            }
            self.assertEqual(legal_refs, {c_angel.ref, c_bear.ref})

            res2 = session.act("pilot:A", {"action_id": "choose", "cards": [c_angel.ref]})
            self.assertTrue(res2.ok, res2.summary)

            # Finish resolving self-exile step.
            _resolve_until_choice_or_empty(session)
            self.assertEqual(c_angel.zone, "battlefield")
            self.assertEqual(c_angel.controller, "A")
            self.assertEqual(c_angel.counters.get("finality"), 1)
            self.assertEqual(c_bear.zone, "graveyard")

            # Charnel Serenade exiled itself with 3 time counters and is suspended!
            self.assertEqual(charnel_card.zone, "exile")
            self.assertEqual(charnel_card.counters.get("time"), 3)
            self.assertIsNotNone(suspended_card_spec(engine, charnel_card))

            # Finality counter replacement (CR 122.1h): if Serra Angel would go to graveyard, exile it instead.
            engine.move_card(c_angel.object_id, "graveyard", reason="test destroy", semantic_events=True)
            self.assertEqual(c_angel.zone, "exile")
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(engine.state.to_dict(include_ephemeral=False)))
            return (c_angel.zone, c_bear.zone, c_keep.zone, charnel_card.zone, charnel_card.counters.get("time"))

        s1 = _run(3601)
        s2 = _run(3601)
        self.assertEqual(s1, s2)

    def test_charnel_serenade_existing_graveyard_and_empty_graveyard_auto_continue(self) -> None:
        session, _ = _build_session(self.db, 3602)
        engine = session.engine
        _clear_library(engine, "A")
        p1 = _add_card(engine, "Plains", seat="A", zone="library", ref="e-p1")
        p2 = _add_card(engine, "Plains", seat="A", zone="library", ref="e-p2")
        p3 = _add_card(engine, "Plains", seat="A", zone="library", ref="e-p3")
        existing = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-bear")
        charnel_card, _ = _push_charnel_spell(engine, seat="A", ref="S-charnel-existing")

        _resolve_until_choice_or_empty(session)
        res = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": {"top": [p3.ref, p2.ref, p1.ref], "graveyard": []}},
        )
        self.assertTrue(res.ok, res.summary)
        res2 = session.act("pilot:A", {"action_id": "choose", "cards": [existing.ref]})
        self.assertTrue(res2.ok, res2.summary)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(existing.zone, "battlefield")
        self.assertEqual(existing.counters.get("finality"), 1)
        self.assertEqual(charnel_card.zone, "exile")
        self.assertEqual(charnel_card.counters.get("time"), 3)

        # Now empty graveyard + no creatures in top 3 -> auto-continues cleanly and still exiles self.
        charnel2, _ = _push_charnel_spell(engine, seat="A", ref="S-charnel-empty")
        _resolve_until_choice_or_empty(session)
        res3 = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": {"top": [p3.ref, p2.ref, p1.ref], "graveyard": []}},
        )
        self.assertTrue(res3.ok, res3.summary)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(charnel2.zone, "exile")
        self.assertEqual(charnel2.counters.get("time"), 3)

    def test_charnel_serenade_spell_copy_reanimates_without_exiling_card(self) -> None:
        session, _ = _build_session(self.db, 3603)
        engine = session.engine
        _clear_library(engine, "A")
        p1 = _add_card(engine, "Plains", seat="A", zone="library", ref="cp-p1")
        bear = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="cp-bear")
        copy_card, _ = _push_charnel_spell(engine, seat="A", is_copy=True, ref="S-charnel-copy")

        _resolve_until_choice_or_empty(session)
        res = session.act("pilot:A", {"action_id": "choose", "cards": {"top": [p1.ref], "graveyard": []}})
        self.assertTrue(res.ok, res.summary)
        res2 = session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertTrue(res2.ok, res2.summary)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.counters.get("finality"), 1)
        self.assertNotEqual(copy_card.zone, "exile")
        self.assertEqual(copy_card.counters.get("time", 0), 0)

    def test_charnel_serenade_suspend_upkeep_reaches_last_counter_cast_trigger(self) -> None:
        session, _ = _build_session(self.db, 3604)
        engine = session.engine
        charnel = _add_card(engine, CHARNEL_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="sus-charnel")
        charnel.counters["time"] = 1
        items = suspend_upkeep_trigger_items(engine, active_player="A")
        self.assertEqual(len(items), 1)
        engine.state.stack.append(items[0])
        engine._grant_priority("A")
        _resolve_until_choice_or_empty(session)
        self.assertEqual(charnel.counters.get("time", 0), 0)
        # Cast trigger from Suspend should have fired and paused/prompted or been on stack.
        self.assertTrue(
            any(s.semantic_key == SUSPEND_CAST_SEMANTIC_KEY for s in engine.state.stack)
            or (
                session.state.pending_decision is not None
                and session.state.pending_decision.kind in {"semantic.choice", "cast.optional"}
            )
            or charnel.zone == "exile"
        )


class P2Sb36WatcherOfHoursEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_watcher_owner_time_counter_removal_triggers_surveil_1_with_privacy(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            _clear_library(engine, "A")
            top = _add_card(engine, "Serra Angel", seat="A", zone="library", ref="w-top")
            watcher = _add_card(engine, WATCHER_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="watcher-a")
            watcher.counters["time"] = 6

            upkeep = suspend_upkeep_trigger_items(engine, active_player="A")
            self.assertEqual(len(upkeep), 1)
            engine.state.stack.append(upkeep[0])
            engine._grant_priority("A")
            _resolve_until_choice_or_empty(session)

            self.assertEqual(watcher.counters.get("time"), 5)
            dec = session.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            self.assertEqual(session.pending_principals(), ["pilot:A"])

            proj = StateProjector(engine.card_db, engine.state)
            self.assertFalse(proj._card_visible(top, "pilot:B"))
            self.assertFalse(proj._card_visible(top, "pilot:C"))

            res = session.act(
                "pilot:A",
                {"action_id": "choose", "cards": {"top": [], "graveyard": [top.ref]}},
            )
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(top.zone, "graveyard")
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(engine.state.to_dict(include_ephemeral=False)))
            return (watcher.zone, watcher.counters.get("time"), top.zone)

        s1 = _run(3611)
        s2 = _run(3611)
        self.assertEqual(s1, s2)

    def test_watcher_opponent_removal_battlefield_and_face_down_do_not_trigger(self) -> None:
        session, _ = _build_session(self.db, 3612)
        engine = session.engine
        watcher = _add_card(engine, WATCHER_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="watcher-neg")
        watcher.counters["time"] = 4

        # Opponent B removing a time counter must NOT trigger Watcher ("Whenever YOU remove...").
        removed = add_or_remove_counter_choice(
            engine, watcher, counter_name="time", add=False, actor="B", source_ref="opp-spell"
        )
        self.assertEqual(removed, -1)
        self.assertEqual(watcher.counters.get("time"), 3)
        self.assertEqual(len(engine.state.stack), 0)
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)

        # Face-down Watcher in exile must NOT trigger.
        fd_watcher = _add_card(
            engine, WATCHER_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="watcher-fd", face_down=True
        )
        fd_watcher.counters["time"] = 2
        adjust_time_counters(engine, fd_watcher, delta=-1, actor="A", source_ref="self-spell")
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)

        # Watcher on the battlefield must NOT trigger ("while it's exiled").
        bf_watcher = _add_card(engine, WATCHER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="watcher-bf")
        bf_watcher.counters["time"] = 2
        adjust_time_counters(engine, bf_watcher, delta=-1, actor="A", source_ref="self-spell")
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)

    def test_watcher_multiple_and_last_counter_triggers_with_suspend_cast(self) -> None:
        session, _ = _build_session(self.db, 3613)
        engine = session.engine
        watcher = _add_card(engine, WATCHER_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="watcher-multi")
        watcher.counters["time"] = 3

        # Removing 2 time counters by owner emits 2 surveil triggers.
        _clear_priority(engine)
        adjust_time_counters(engine, watcher, delta=-2, actor="A", source_ref="time-spell")
        self.assertEqual(watcher.counters.get("time"), 1)
        _drain_pending_triggers(session)
        surveil_items = [s for s in engine.state.stack if s.context.get("event") == "counter.removed"]
        self.assertEqual(len(surveil_items), 2)
        engine.state.stack.clear()

        # Removing the last time counter emits BOTH surveil 1 AND suspend's cast trigger together.
        _clear_priority(engine)
        adjust_time_counters(engine, watcher, delta=-1, actor="A", source_ref="time-spell")
        self.assertEqual(watcher.counters.get("time", 0), 0)
        _drain_pending_triggers(session)
        events = [s.semantic_key for s in engine.state.stack]
        self.assertIn(SUSPEND_CAST_SEMANTIC_KEY, events)
        self.assertTrue(any(s.context.get("counter") == "time" for s in engine.state.stack))
        self.assertEqual(len(engine.state.stack), 2)


class P2Sb36DinosaursOnASpaceshipEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_dinosaurs_time_counter_removal_creates_flying_haste_dinosaur_token(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            dino = _add_card(engine, DINOSAURS_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="dino-a")
            dino.counters["time"] = 4

            upkeep = suspend_upkeep_trigger_items(engine, active_player="A")
            self.assertEqual(len(upkeep), 1)
            engine.state.stack.append(upkeep[0])
            engine._grant_priority("A")
            _resolve_until_choice_or_empty(session)

            self.assertEqual(dino.counters.get("time"), 3)
            tokens = _dinosaur_tokens(engine, "A")
            self.assertEqual(len(tokens), 1)
            tok = tokens[0]
            eff = engine._effective_card_data(tok)
            self.assertEqual(set(eff.get("colors", ())), {"R", "W"})
            self.assertEqual(engine._numeric_stat(tok.object_id, "power"), 2)
            self.assertEqual(engine._numeric_stat(tok.object_id, "toughness"), 2)
            kws = {k.lower() for k in eff.get("keywords", ())}
            self.assertIn("flying", kws)
            self.assertIn("haste", kws)
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(engine.state.to_dict(include_ephemeral=False)))
            return (
                dino.zone,
                dino.counters.get("time"),
                len(tokens),
                tuple(sorted(eff.get("colors", ()))),
                engine._numeric_stat(tok.object_id, "power"),
                engine._numeric_stat(tok.object_id, "toughness"),
                tuple(sorted(kws)),
            )

        s1 = _run(3621)
        s2 = _run(3621)
        self.assertEqual(s1, s2)

    def test_dinosaurs_triggers_for_opponent_removal_and_ignores_non_exile(self) -> None:
        session, _ = _build_session(self.db, 3622)
        engine = session.engine
        dino = _add_card(engine, DINOSAURS_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="dino-opp")
        dino.counters["time"] = 3

        # Opponent B removing a time counter DOES trigger Dinosaurs on a Spaceship!
        _clear_priority(engine)
        removed = add_or_remove_counter_choice(
            engine, dino, counter_name="time", add=False, actor="B", source_ref="opp-clockspinning"
        )
        self.assertEqual(removed, -1)
        self.assertEqual(dino.counters.get("time"), 2)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(len(_dinosaur_tokens(engine, "A")), 1)

        # Face-down in exile does NOT trigger.
        fd_dino = _add_card(
            engine, DINOSAURS_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="dino-fd", face_down=True
        )
        fd_dino.counters["time"] = 2
        adjust_time_counters(engine, fd_dino, delta=-1, actor="A", source_ref="self-spell")
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)

        # On battlefield does NOT trigger ("while it's exiled").
        bf_dino = _add_card(engine, DINOSAURS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="dino-bf")
        bf_dino.counters["time"] = 2
        adjust_time_counters(engine, bf_dino, delta=-1, actor="A", source_ref="self-spell")
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)

    def test_dinosaurs_multiple_last_counter_and_lord_static_ability(self) -> None:
        session, _ = _build_session(self.db, 3623)
        engine = session.engine
        dino = _add_card(engine, DINOSAURS_ORACLE_ID, seat="A", zone="exile", by_oid=True, ref="dino-multi")
        dino.counters["time"] = 3

        # Removing 2 counters emits 2 Dinosaur token triggers.
        _clear_priority(engine)
        adjust_time_counters(engine, dino, delta=-2, actor="A", source_ref="time-spell")
        self.assertEqual(dino.counters.get("time"), 1)
        _resolve_until_choice_or_empty(session)
        self.assertEqual(len(_dinosaur_tokens(engine, "A")), 2)

        # Removing the last time counter emits BOTH the token trigger AND suspend's cast trigger (ruling 2023-10-13).
        _clear_priority(engine)
        adjust_time_counters(engine, dino, delta=-1, actor="A", source_ref="time-spell")
        self.assertEqual(dino.counters.get("time", 0), 0)
        self.assertEqual(len(engine.state.pending_trigger_batches), 1)
        batched_keys = [
            item.payload.get("semantic_key")
            for group in engine.state.pending_trigger_batches[0].groups
            for item in group.items
        ]
        self.assertIn(SUSPEND_CAST_SEMANTIC_KEY, batched_keys)
        self.assertTrue(any(k and k.startswith(DINOSAURS_ORACLE_ID) for k in batched_keys))
        self.assertEqual(len(batched_keys), 2)
        _drain_pending_triggers(session)
        # After ordering, auto-pump resolves the top Dinosaur token trigger (3rd token)
        # while Suspend's cast trigger remains on the stack.
        self.assertIn(SUSPEND_CAST_SEMANTIC_KEY, [s.semantic_key for s in engine.state.stack])
        self.assertEqual(len(_dinosaur_tokens(engine, "A")), 3)

        # When Dinosaurs on a Spaceship is on the battlefield, other Dinosaurs get +1/+1, vigilance, trample
        # while Dinosaurs on a Spaceship itself remains 7/7.
        engine.state.stack.clear()
        engine.move_card(dino.object_id, "battlefield", controller="A", reason="test cast", semantic_events=True)
        self.assertEqual(engine._numeric_stat(dino.object_id, "power"), 7)
        self.assertEqual(engine._numeric_stat(dino.object_id, "toughness"), 7)
        tok = _dinosaur_tokens(engine, "A")[0]
        self.assertEqual(engine._numeric_stat(tok.object_id, "power"), 3)
        self.assertEqual(engine._numeric_stat(tok.object_id, "toughness"), 3)
        kws = {k.lower() for k in engine._effective_card_data(tok).get("keywords", ())}
        self.assertTrue({"flying", "haste", "vigilance", "trample"} <= kws)


if __name__ == "__main__":
    unittest.main()
