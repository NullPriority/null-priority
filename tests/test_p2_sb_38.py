"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-38`` (``p2-b2-24``).

Covers 3 ``casting.lifecycle`` cards:
1. Ecstatic Beauty (724d933c-6e5f-458c-9b39-83b4662693ea, WHO)
   - Node 0: Exile the top three cards of your library. You may play those cards
     until end of turn. Put four time counters on each of those cards that has
     suspend. (CR 122.6a / 608.2c / 702.62a / 702.62b; Scryfall 2024-02-02).
   - Node 1: Suspend 4—{R} (native ``casting.lifecycle.fixed_public``).
2. Impending Flux (7089512e-f9b6-4d8e-bccc-29e6785cc041, WHO)
   - Node 0: Paradox — Impending Flux deals X damage to each opponent and each
     creature they control, where X is 1 plus the number of spells you've cast
     from anywhere other than your hand this turn. (CR 120.3 / 608.2c;
     Scryfall 2023-10-13 #35493-#35498).
   - Node 1: Foretell {1}{R}{R} (native ``casting.lifecycle.fixed_public``).
3. The Foretold Soldier (02a45719-ee4a-49c4-96ec-a140cd6e1547, WHO)
   - Node 0/1: Must be blocked if able; can't be blocked by more than one creature.
   - Node 2: Whenever this creature deals damage, exile it face down. It becomes
     foretold. (CR 111.7 / 400.7 / 406.3a / 603.2 / 702.143a / 702.143d;
     Scryfall 2023-10-13 #823, #825, #826).
   - Node 3: Foretell {1}{G} (native ``casting.lifecycle.fixed_public``).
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
from quorune.cast_lifecycles import current_foretell
from quorune.compiled_cast_lifecycles import compiled_staged_prices
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.impulse_access import current_temporary_play_permission, expire_temporary_play_permissions
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.suspend_external import is_suspended_card
from quorune.semantic_runtime.p2_b2_24_runtime import (
    ECSTATIC_BEAUTY_CAPABILITY,
    ECSTATIC_BEAUTY_NAME,
    ECSTATIC_BEAUTY_OP,
    ECSTATIC_BEAUTY_ORACLE_ID,
    ECSTATIC_BEAUTY_RUNTIME_DEPS,
    ECSTATIC_BEAUTY_TEMPLATE_ID,
    FORETOLD_SOLDIER_CAPABILITY,
    FORETOLD_SOLDIER_NAME,
    FORETOLD_SOLDIER_OP,
    FORETOLD_SOLDIER_ORACLE_ID,
    FORETOLD_SOLDIER_RUNTIME_DEPS,
    FORETOLD_SOLDIER_TEMPLATE_ID,
    IMPENDING_FLUX_CAPABILITY,
    IMPENDING_FLUX_NAME,
    IMPENDING_FLUX_OP,
    IMPENDING_FLUX_ORACLE_ID,
    IMPENDING_FLUX_RUNTIME_DEPS,
    IMPENDING_FLUX_TEMPLATE_ID,
    P2_B2_24_CAPABILITIES,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.suspend import suspend_upkeep_trigger_items
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.turn_history import roll_turn_history

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_38.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"

_TARGET_ORACLE_IDS = (
    ECSTATIC_BEAUTY_ORACLE_ID,
    IMPENDING_FLUX_ORACLE_ID,
    FORETOLD_SOLDIER_ORACLE_ID,
)


def _cloned_registry_with_sb38_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "zone.impulse_access.fixed")
    for cap_id, deps in (
        (ECSTATIC_BEAUTY_CAPABILITY, list(ECSTATIC_BEAUTY_RUNTIME_DEPS)),
        (IMPENDING_FLUX_CAPABILITY, list(IMPENDING_FLUX_RUNTIME_DEPS)),
        (FORETOLD_SOLDIER_CAPABILITY, list(FORETOLD_SOLDIER_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    reg = CapabilityRegistry(raw)
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb38_program(prog) -> bool:
    caps = set(prog.capability_dependencies or ())
    return bool(caps & set(P2_B2_24_CAPABILITIES))


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    extra_card_names: tuple[str, ...] = (),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB38 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = _cloned_registry_with_sb38_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    for name in extra_card_names:
        rec = db.lookup(name)
        if all(r.oracle_id != rec.oracle_id for r in records):
            records.append(rec)
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for rec in records:
        for prog in list(sem.programs_for_oracle(rec.oracle_id)):
            deps = tuple(prog.capability_dependencies or ())
            if _is_sb38_program(prog) or (
                deps and trusted_reg.closure(deps, profile="commander_review").trusted
            ):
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
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, trusted_reg


def _advance_turn_sequence(engine: CommanderEngine) -> None:
    next_seq = engine.state.turn_sequence + 1
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=next_seq,
        previous_active_player=engine.state.active_player,
    )
    engine.state.turn_sequence = next_seq


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    controller: str | None = None,
    ref: str | None = None,
    is_token: bool = False,
    object_kind: str | None = None,
    face_down: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb38_seq"):
        engine._p2_sb38_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb38_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb38obj{engine._p2_sb38_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:8]}"
    actual_controller = controller or seat
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=actual_controller,
        zone=zone,
        is_token=is_token,
        object_kind=object_kind if object_kind is not None else ("token" if is_token else "card"),
        face_down=face_down,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[actual_controller if zone == "battlefield" else seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    controller: str | None = None,
    by_oid: bool = False,
    ref: str | None = None,
    is_token: bool = False,
    object_kind: str | None = None,
    face_down: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(
        engine,
        record,
        seat,
        zone,
        controller=controller,
        ref=ref,
        is_token=is_token,
        object_kind=object_kind,
        face_down=face_down,
    )


def _clear_library(engine: CommanderEngine, seat: str) -> None:
    lib = engine.state.players[seat].zones["library"]
    for oid in list(lib):
        engine.state.cards.pop(oid, None)
    lib.clear()


def _clear_priority(engine: CommanderEngine) -> None:
    dec = engine.state.pending_decision
    if dec is not None and dec.kind == "priority":
        engine.permissions.invalidate_current()


def _find_program_key(engine: CommanderEngine, oracle_id: str, op_name: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(eff.get("op") == op_name for eff in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"No program found for oracle={oracle_id} op={op_name}")


def _push_spell_item(
    engine: CommanderEngine,
    card: CardInstance,
    *,
    seat: str,
    semantic_key: str,
    kind: str = "spell",
    cast_origin: str = "hand",
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=seat,
        label=card.printed_name,
        card_object_id=card.object_id,
        source_object_id=card.object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context={"cast_origin": cast_origin},
    )
    engine.state.stack.append(item)
    return item


def _resolve_stack(session: CommanderSession, max_steps: int = 48) -> None:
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
            continue
        if not engine.state.stack:
            return
        if dec is None:
            engine._issue_priority(engine.state.active_player)
            continue
        if dec.kind == "priority":
            actor = dec.actors[0]
            res = session.act(f"pilot:{actor}", {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"pass failed for {actor}: {res.summary}")
            continue
        break


def _packet_contains(packet: dict, needle: str) -> bool:
    return needle in json.dumps(packet, sort_keys=True)


class P2Sb38WireAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_lowers_all_three_cards_p2_sb_38(self) -> None:
        ecstatic_ir = compile_oracle_card(self.db.by_oracle_id(ECSTATIC_BEAUTY_ORACLE_ID))
        self.assertEqual(ecstatic_ir.faces[0].nodes[0].template_id, ECSTATIC_BEAUTY_TEMPLATE_ID)
        self.assertTrue(ecstatic_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(ecstatic_ir.faces[0].nodes[0].effects[0]["op"], ECSTATIC_BEAUTY_OP)
        self.assertIn(ECSTATIC_BEAUTY_CAPABILITY, ecstatic_ir.faces[0].nodes[0].capability_dependencies)

        flux_ir = compile_oracle_card(self.db.by_oracle_id(IMPENDING_FLUX_ORACLE_ID))
        self.assertEqual(flux_ir.faces[0].nodes[0].template_id, IMPENDING_FLUX_TEMPLATE_ID)
        self.assertTrue(flux_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(flux_ir.faces[0].nodes[0].effects[0]["op"], IMPENDING_FLUX_OP)
        self.assertIn(IMPENDING_FLUX_CAPABILITY, flux_ir.faces[0].nodes[0].capability_dependencies)

        soldier_ir = compile_oracle_card(self.db.by_oracle_id(FORETOLD_SOLDIER_ORACLE_ID))
        self.assertEqual(soldier_ir.faces[0].nodes[2].template_id, FORETOLD_SOLDIER_TEMPLATE_ID)
        self.assertTrue(soldier_ir.faces[0].nodes[2].lowerable)
        self.assertEqual(soldier_ir.faces[0].nodes[2].event, "damage.dealt.self")
        self.assertEqual(soldier_ir.faces[0].nodes[2].effects[0]["op"], FORETOLD_SOLDIER_OP)
        self.assertIn(FORETOLD_SOLDIER_CAPABILITY, soldier_ir.faces[0].nodes[2].capability_dependencies)

    def test_fragment_validates_rules_deps_and_refs_p2_sb_38(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local cap-fragment absent on Linux CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["worker"], "p2-sb-38")
        self.assertEqual(frag["base_bundle"], "p2-b2-24")
        rule_idx = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        rules = rule_idx["rules"] if isinstance(rule_idx, dict) and "rules" in rule_idx else rule_idx
        known_rules = (
            {r.get("id") or r.get("rule_id") for r in rules if isinstance(r, dict)}
            if isinstance(rules, list)
            else set(rules.keys())
        )
        reg = load_default_capability_registry()
        cap_ids = {c["id"] for c in frag["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_24_CAPABILITIES))
        for entry in frag["capabilities"]:
            self.assertEqual(entry.get("dependency_fail_closed_status"), "passed")
            for rid in entry["official_rules"]:
                self.assertIn(rid, known_rules, f"Unknown rule {rid}")
            for dep in entry["dependencies"]:
                self.assertTrue(
                    reg.closure((dep,), profile="commander_review").trusted,
                    f"Dependency {dep} is not trusted",
                )
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(entry[field], f"Missing {field} on {entry['id']}")
        raw_text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", raw_text))


class P2Sb38EcstaticBeautyEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ecstatic_beauty_exiles_top_three_grants_eot_play_and_adds_time_counters_to_suspend_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3801, extra_card_names=("Rift Bolt",))
        engine = session.engine
        _clear_library(engine, "A")
        # Library list is bottom -> top.
        hidden_bottom = _add_card(engine, "Mountain", "A", "library", ref="A-hidden-mountain")
        suspend_two = _add_card(engine, ECSTATIC_BEAUTY_NAME, "A", "library", ref="A-top-ecstatic")
        non_suspend = _add_card(engine, "Plains", "A", "library", ref="A-top-plains")
        suspend_one = _add_card(engine, "Rift Bolt", "A", "library", ref="A-top-rift-bolt")

        spell_card = _add_card(engine, ECSTATIC_BEAUTY_NAME, "A", "stack", ref="A-cast-ecstatic")
        sem_key = _find_program_key(engine, ECSTATIC_BEAUTY_ORACLE_ID, ECSTATIC_BEAUTY_OP)
        _push_spell_item(engine, spell_card, seat="A", semantic_key=sem_key, cast_origin="hand")

        _resolve_stack(session)

        for card in (suspend_one, non_suspend, suspend_two):
            self.assertEqual(card.zone, "exile")
            self.assertFalse(card.face_down)
            perm = current_temporary_play_permission(engine.state, "A", card)
            self.assertIsNotNone(perm, f"Expected EOT play permission for {card.printed_name}")
            self.assertEqual(perm["duration"], "until_end_of_turn")
            self.assertIsNone(current_temporary_play_permission(engine.state, "B", card))

        # Only cards with Suspend get 4 time counters and become suspended (CR 702.62b).
        self.assertEqual(suspend_one.counters.get("time", 0), 4)
        self.assertEqual(suspend_two.counters.get("time", 0), 4)
        self.assertEqual(non_suspend.counters.get("time", 0), 0)
        self.assertTrue(is_suspended_card(engine, suspend_one))
        self.assertTrue(is_suspended_card(engine, suspend_two))
        self.assertFalse(is_suspended_card(engine, non_suspend))

        # Suspend upkeep trigger discovery sees both suspended cards.
        upkeep_items = suspend_upkeep_trigger_items(engine, active_player="A")
        upkeep_sources = {it.source_object_id for it in upkeep_items}
        self.assertIn(suspend_one.object_id, upkeep_sources)
        self.assertIn(suspend_two.object_id, upkeep_sources)
        self.assertNotIn(non_suspend.object_id, upkeep_sources)

        # Privacy: bottom Mountain remains in library and hidden from opponents B/C/D.
        self.assertEqual(hidden_bottom.zone, "library")
        for opp in ("B", "C", "D"):
            pkt = StateProjector(engine.card_db, engine.state).packet(f"pilot:{opp}", ProjectionCursor())
            self.assertFalse(_packet_contains(pkt, "A-hidden-mountain"))

        # End-of-turn expiration removes play permission but preserves suspend counters.
        expire_temporary_play_permissions(engine.state, active_player="A")
        for card in (suspend_one, non_suspend, suspend_two):
            self.assertIsNone(current_temporary_play_permission(engine.state, "A", card))
        self.assertEqual(suspend_one.counters.get("time", 0), 4)
        self.assertTrue(is_suspended_card(engine, suspend_one))

        # Replay determinism via GameState round-trip hash.
        before_hash = authoritative_state_hash(engine.state)
        roundtrip = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(authoritative_state_hash(roundtrip), before_hash)

    def test_ecstatic_beauty_short_and_empty_library_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3802)
        engine = session.engine
        _clear_library(engine, "A")
        only_card = _add_card(engine, "Plains", "A", "library", ref="A-only-plains")
        spell_one = _add_card(engine, ECSTATIC_BEAUTY_NAME, "A", "stack", ref="A-cast-ecstatic-1")
        sem_key = _find_program_key(engine, ECSTATIC_BEAUTY_ORACLE_ID, ECSTATIC_BEAUTY_OP)
        _push_spell_item(engine, spell_one, seat="A", semantic_key=sem_key, cast_origin="hand")
        _resolve_stack(session)

        self.assertEqual(only_card.zone, "exile")
        self.assertIsNotNone(current_temporary_play_permission(engine.state, "A", only_card))
        self.assertEqual(only_card.counters.get("time", 0), 0)

        # Second resolution with empty library cleanly exiles 0 cards.
        spell_two = _add_card(engine, ECSTATIC_BEAUTY_NAME, "A", "stack", ref="A-cast-ecstatic-2")
        _push_spell_item(engine, spell_two, seat="A", semantic_key=sem_key, cast_origin="hand")
        _resolve_stack(session)
        self.assertEqual(engine.state.players["A"].zones["library"], [])

    def test_ecstatic_beauty_replay_snapshot_determinism_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3803, extra_card_names=("Rift Bolt",))
        engine = session.engine
        _clear_library(engine, "A")
        plains = _add_card(engine, "Plains", "A", "library", ref="A-snap-plains")
        rift = _add_card(engine, "Rift Bolt", "A", "library", ref="A-snap-rift")
        spell = _add_card(engine, ECSTATIC_BEAUTY_NAME, "A", "stack", ref="A-snap-ecstatic")
        sem_key = _find_program_key(engine, ECSTATIC_BEAUTY_ORACLE_ID, ECSTATIC_BEAUTY_OP)
        _push_spell_item(engine, spell, seat="A", semantic_key=sem_key, cast_origin="hand")
        # Clear pending priority symmetrically before snapshot so both runs issue
        # fresh valid capabilities against the exact same game_id and object_ids.
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        snap = copy.deepcopy(engine.state)

        _resolve_stack(session)
        h1 = authoritative_state_hash(engine.state)
        self.assertEqual(authoritative_state_hash(GameState.from_dict(engine.state.to_dict())), h1)
        self.assertEqual((plains.zone, rift.zone, rift.counters.get("time", 0)), ("exile", "exile", 4))

        engine.state = snap
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        _resolve_stack(session)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb38ImpendingFluxEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_impending_flux_base_damage_hits_opponents_and_their_creatures_only_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3811)
        engine = session.engine
        a_life_before = engine.state.players["A"].life
        opp_lives_before = {seat: engine.state.players[seat].life for seat in ("B", "C", "D")}
        own_creature = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="A-own-bear")
        b_creature = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="B-bear")
        c_creature = _add_card(engine, "Isamaru, Hound of Konda", "C", "battlefield", ref="C-isamaru")

        # Hand cast does NOT increment Paradox X.
        engine._record_turn_history("spell_cast", actor="A", object_incarnation="cast-base-hand", amount=1, origin="hand", types=("instant",))
        # Opponent exile cast does NOT increment A's Paradox X.
        engine._record_turn_history("spell_cast", actor="B", object_incarnation="cast-base-opp", amount=3, origin="exile", types=("sorcery",))

        flux = _add_card(engine, IMPENDING_FLUX_NAME, "A", "stack", ref="A-flux-hand")
        sem_key = _find_program_key(engine, IMPENDING_FLUX_ORACLE_ID, IMPENDING_FLUX_OP)
        _push_spell_item(engine, flux, seat="A", semantic_key=sem_key, cast_origin="hand")
        _resolve_stack(session)

        self.assertEqual(engine.state.players["A"].life, a_life_before)
        self.assertEqual(own_creature.marked_damage, 0)
        for seat in ("B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, opp_lives_before[seat] - 1)
        self.assertEqual(b_creature.marked_damage, 1)
        self.assertEqual(c_creature.marked_damage, 1)

    def test_impending_flux_paradox_counts_self_from_exile_and_other_nonhand_casts_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3812)
        engine = session.engine
        opp_lives_before = {seat: engine.state.players[seat].life for seat in ("B", "C", "D")}
        own_bear = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="A-paradox-bear")
        b_bear = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="B-paradox-bear")  # 2/2 -> dies to 3
        d_titan = _add_card(engine, "The Foretold Soldier", "D", "battlefield", ref="D-paradox-soldier")  # 6/6 -> survives with 3

        # 1 hand (excluded), 1 graveyard (counted), 1 exile = Impending Flux itself (counted) => X = 1 + 2 = 3.
        engine._record_turn_history("spell_cast", actor="A", object_incarnation="cast-pdx-hand", amount=1, origin="hand", types=("sorcery",))
        engine._record_turn_history("spell_cast", actor="A", object_incarnation="cast-pdx-gy", amount=2, origin="graveyard", types=("instant",))
        engine._record_turn_history("spell_cast", actor="A", object_incarnation="cast-pdx-exile", amount=3, origin="exile", types=("sorcery",))

        flux = _add_card(engine, IMPENDING_FLUX_NAME, "A", "stack", ref="A-flux-exile")
        sem_key = _find_program_key(engine, IMPENDING_FLUX_ORACLE_ID, IMPENDING_FLUX_OP)
        _push_spell_item(engine, flux, seat="A", semantic_key=sem_key, cast_origin="exile")
        _resolve_stack(session)

        self.assertEqual(own_bear.marked_damage, 0)
        for seat in ("B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, opp_lives_before[seat] - 3)
        self.assertEqual(b_bear.zone, "graveyard")
        self.assertEqual(d_titan.zone, "battlefield")
        self.assertEqual(d_titan.marked_damage, 3)

        # Replay round-trip check.
        before_hash = authoritative_state_hash(engine.state)
        self.assertEqual(authoritative_state_hash(GameState.from_dict(engine.state.to_dict())), before_hash)

    def test_impending_flux_uncast_spell_copy_does_not_inflate_x_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3813)
        engine = session.engine
        opp_lives_before = {seat: engine.state.players[seat].life for seat in ("B", "C", "D")}
        # Only 1 non-hand spell cast (original from exile); spell_copy is NOT cast (Scryfall #35498).
        engine._record_turn_history("spell_cast", actor="A", object_incarnation="cast-copy-orig", amount=3, origin="exile", types=("sorcery",))
        flux_copy_obj = _add_card(engine, IMPENDING_FLUX_NAME, "A", "stack", ref="A-flux-copy", object_kind="spell_copy")
        sem_key = _find_program_key(engine, IMPENDING_FLUX_ORACLE_ID, IMPENDING_FLUX_OP)
        _push_spell_item(engine, flux_copy_obj, seat="A", semantic_key=sem_key, kind="spell_copy", cast_origin="stack")
        _resolve_stack(session)

        for seat in ("B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, opp_lives_before[seat] - 2)


class P2Sb38TheForetoldSoldierEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_foretold_soldier_damage_exiles_face_down_owner_private_and_casts_later_turn_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3821)
        engine = session.engine
        # Owned by A, controlled by B (Scryfall #825: only owner A may see/cast it).
        soldier = _add_card(engine, FORETOLD_SOLDIER_NAME, "A", "battlefield", controller="B", ref="A-soldier-ctrl-B")
        proposal = damage_proposal(
            engine,
            proposal_id="p2-sb-38:soldier-combat-hit",
            actor="B",
            source_ref=soldier.ref,
            target="C",
            amount=6,
            combat=True,
            reason="combat damage test",
        )
        resolve_damage_batch(engine, [proposal])
        _resolve_stack(session)

        self.assertEqual(soldier.zone, "exile")
        self.assertTrue(soldier.face_down)
        self.assertEqual(soldier.known_to, ["A"])
        self.assertEqual(soldier.revealed_to, [])
        designation = current_foretell(soldier)
        self.assertIsNotNone(designation)

        # Privacy: in projected state, opponents B, C, D cannot see the face-down
        # exiled card's name or oracle_id (public event log / activity defs may
        # still name the permanent from when it was face up on the battlefield).
        for seat in ("B", "C", "D"):
            pkt = StateProjector(engine.card_db, engine.state).packet(f"pilot:{seat}", ProjectionCursor())
            self.assertFalse(_packet_contains(pkt.get("state", {}), FORETOLD_SOLDIER_NAME))
            self.assertFalse(_packet_contains(pkt.get("state", {}), FORETOLD_SOLDIER_ORACLE_ID))
            self.assertFalse(_packet_contains(pkt, FORETOLD_SOLDIER_ORACLE_ID))

        owner_pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertTrue(_packet_contains(owner_pkt.get("state", {}), FORETOLD_SOLDIER_NAME))

        # Cannot cast on the same turn it became foretold (Scryfall #826).
        self.assertEqual(compiled_staged_prices(engine, "A", soldier), {})
        self.assertEqual(compiled_staged_prices(engine, "B", soldier), {})

        # On a later turn, owner A has Foretell {1}{G}; former controller B does not.
        _advance_turn_sequence(engine)
        a_prices = compiled_staged_prices(engine, "A", soldier)
        self.assertIn("foretell", a_prices)
        self.assertEqual(a_prices["foretell"].mana_cost, {"B": 0, "C": 0, "G": 1, "GENERIC": 1, "R": 0, "U": 0, "W": 0})
        self.assertEqual(compiled_staged_prices(engine, "B", soldier), {})

        # Replay round-trip determinism.
        before_hash = authoritative_state_hash(engine.state)
        self.assertEqual(authoritative_state_hash(GameState.from_dict(engine.state.to_dict())), before_hash)

    def test_foretold_soldier_noncombat_damage_triggers_and_zero_damage_does_not_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3822)
        engine = session.engine
        soldier = _add_card(engine, FORETOLD_SOLDIER_NAME, "A", "battlefield", ref="A-soldier-noncombat")
        target = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="B-target-isamaru")

        # 0 damage must NOT trigger.
        zero_prop = damage_proposal(
            engine,
            proposal_id="p2-sb-38:soldier-zero",
            actor="A",
            source_ref=soldier.ref,
            target=target.ref,
            amount=0,
            combat=False,
            reason="zero damage negative",
        )
        resolve_damage_batch(engine, [zero_prop])
        _resolve_stack(session)
        self.assertEqual(soldier.zone, "battlefield")

        # Positive noncombat damage DOES trigger.
        dmg_prop = damage_proposal(
            engine,
            proposal_id="p2-sb-38:soldier-noncombat",
            actor="A",
            source_ref=soldier.ref,
            target=target.ref,
            amount=1,
            combat=False,
            reason="noncombat damage test",
        )
        resolve_damage_batch(engine, [dmg_prop])
        _resolve_stack(session)
        self.assertEqual(soldier.zone, "exile")
        self.assertTrue(soldier.face_down)
        self.assertIsNotNone(current_foretell(soldier))

    def test_foretold_soldier_left_battlefield_copy_without_foretell_and_token_p2_sb_38(self) -> None:
        session, _ = _build_session(self.db, 3823)
        engine = session.engine
        soldier = _add_card(engine, FORETOLD_SOLDIER_NAME, "A", "battlefield", ref="A-soldier-ltb")
        prop = damage_proposal(
            engine,
            proposal_id="p2-sb-38:soldier-ltb",
            actor="A",
            source_ref=soldier.ref,
            target="B",
            amount=6,
            combat=True,
            reason="ltb negative",
        )
        resolve_damage_batch(engine, [prop])
        # Move soldier to graveyard before trigger resolves -> trigger must no-op (CR 400.7).
        engine.move_card(soldier.object_id, "graveyard", reason="removed before trigger")
        _resolve_stack(session)
        self.assertEqual(soldier.zone, "graveyard")
        self.assertIsNone(current_foretell(soldier))

        # Copy card lacking printed Foretell (Scryfall #823): becomes foretold, cannot be cast this way.
        bear_copy = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="A-bear-copy-soldier")
        soldier_key = _find_program_key(engine, FORETOLD_SOLDIER_ORACLE_ID, FORETOLD_SOLDIER_OP)
        copy_ref = engine._next_ref("S")
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", copy_ref),
                ref=copy_ref,
                kind="triggered_ability",
                controller="A",
                label="The Foretold Soldier — deals damage",
                source_object_id=bear_copy.object_id,
                semantic_key=soldier_key,
                visibility=list(engine.seats),
                context={
                    "event": "damage.dealt.self",
                    "card": bear_copy.ref,
                    "source_logical_object_id": bear_copy.logical_object_id,
                },
            )
        )
        _resolve_stack(session)
        self.assertEqual(bear_copy.zone, "exile")
        self.assertTrue(bear_copy.face_down)
        self.assertIsNotNone(current_foretell(bear_copy))
        _advance_turn_sequence(engine)
        self.assertEqual(compiled_staged_prices(engine, "A", bear_copy), {})

        # Token copy: exiled (object_kind == "token"), NOT marked foretold (CR 111.7).
        token_copy = _add_card(engine, FORETOLD_SOLDIER_NAME, "A", "battlefield", ref="A-token-soldier", is_token=True)
        tok_prop = damage_proposal(
            engine,
            proposal_id="p2-sb-38:token-hit",
            actor="A",
            source_ref=token_copy.ref,
            target="D",
            amount=6,
            combat=True,
            reason="token copy negative",
        )
        resolve_damage_batch(engine, [tok_prop])
        _resolve_stack(session)
        self.assertIsNone(current_foretell(token_copy))


if __name__ == "__main__":
    unittest.main()
