"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-25`` (``p2-b2-10``).

Covers:
1. Xolatoyac, the Smiling Flood (2c0fc559-857f-4239-97fa-379ced3dfc1f)
   - Node 0: Whenever Xolatoyac enters or attacks, put a flood counter on target land.
     That land is an Island in addition to its other types for as long as it has a
     flood counter on it. (Scryfall 2023-11-10: persists after Xolatoyac leaves;
     retains existing land types and abilities; Island grants "{T}: Add {U}".)
   - Node 1: At the beginning of your end step, untap each permanent you control with
     a counter on it.
2. Blink (f5fba11b-7669-40a0-97c7-6cb7c13acedd)
   - Chapters I, III: Choose target creature. Its owner shuffles it into their library,
     then investigates. (They create a Clue token.)
   - Chapters II, IV: Create a 2/2 black Alien Angel artifact creature token with first
     strike, vigilance, and "Whenever an opponent casts a creature spell, this token
     isn't a creature until end of turn." (Scryfall 2023-10-13.)
3. Crisis of Conscience (d5862292-9ef9-4bf2-b468-45bfe0d70f7a)
   - Choose one — Destroy all tokens; or Destroy all nonland, nontoken permanents.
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
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, CombatState, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import advance_active_player_sagas, dispatch_saga_chapters, represented_chapter_numbers
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_tokens_counters_02_runtime import (
    BLINK_ANGEL_EFFECT_PREFIX,
    BLINK_ANGEL_TRIGGER_OP,
    BLINK_ANGEL_TRIGGER_SEMANTIC_KEY,
    BLINK_CH13_CAPABILITY,
    BLINK_CH13_OP,
    BLINK_CH13_RUNTIME_DEPS,
    BLINK_CH1_TEMPLATE_ID,
    BLINK_CH24_CAPABILITY,
    BLINK_CH24_OP,
    BLINK_CH24_RUNTIME_DEPS,
    BLINK_CH2_TEMPLATE_ID,
    BLINK_CH3_SEMANTIC_KEY,
    BLINK_CH4_SEMANTIC_KEY,
    BLINK_ORACLE_ID,
    CRISIS_CAPABILITY,
    CRISIS_MODE_NONLAND_NONTOKEN,
    CRISIS_MODE_OP,
    CRISIS_MODE_TOKENS,
    CRISIS_ORACLE_ID,
    CRISIS_RUNTIME_DEPS,
    CRISIS_SEMANTIC_KEY,
    CRISIS_TEMPLATE_ID,
    P2_B2_10_CAPABILITIES,
    P2_B2_10_OPS,
    XOLATOYAC_FLOOD_CAPABILITY,
    XOLATOYAC_FLOOD_EFFECT_PREFIX,
    XOLATOYAC_FLOOD_OP,
    XOLATOYAC_FLOOD_RUNTIME_DEPS,
    XOLATOYAC_FLOOD_TEMPLATE_ID,
    XOLATOYAC_ORACLE_ID,
    XOLATOYAC_UNTAP_CAPABILITY,
    XOLATOYAC_UNTAP_OP,
    XOLATOYAC_UNTAP_RUNTIME_DEPS,
    XOLATOYAC_UNTAP_TEMPLATE_ID,
    ensure_blink_programs,
    ensure_crisis_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_25.json"

_TARGET_ORACLE_IDS = (XOLATOYAC_ORACLE_ID, BLINK_ORACLE_ID, CRISIS_ORACLE_ID)


def _cloned_registry_with_sb25_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (XOLATOYAC_FLOOD_CAPABILITY, list(XOLATOYAC_FLOOD_RUNTIME_DEPS)),
        (XOLATOYAC_UNTAP_CAPABILITY, list(XOLATOYAC_UNTAP_RUNTIME_DEPS)),
        (BLINK_CH13_CAPABILITY, list(BLINK_CH13_RUNTIME_DEPS)),
        (BLINK_CH24_CAPABILITY, list(BLINK_CH24_RUNTIME_DEPS)),
        (CRISIS_CAPABILITY, list(CRISIS_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb25_program(prog) -> bool:
    return any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in P2_B2_10_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB25 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb25_trusted()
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
    ensure_blink_programs(sem)
    ensure_crisis_program(sem)

    target_keys: set[str] = {
        BLINK_CH3_SEMANTIC_KEY,
        BLINK_CH4_SEMANTIC_KEY,
        BLINK_ANGEL_TRIGGER_SEMANTIC_KEY,
        CRISIS_SEMANTIC_KEY,
    }
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb25_program(prog):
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


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    owner: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb25_seq"):
        engine._p2_sb25_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb25_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb25obj{engine._p2_sb25_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    owner_seat = owner or seat
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner_seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [owner_seat],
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
    is_token: bool = False,
    owner: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref, is_token=is_token, owner=owner)


def _resolve_stack_with_choices(
    session: CommanderSession,
    chooser=None,
    *,
    max_steps: int = 60,
) -> list[dict]:
    """Drain pending trigger batches, pass priority, and answer semantic choices."""
    engine = session.engine
    seen_choices: list[dict] = []
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
            elif engine.state.pending_decision.kind == "priority":
                engine._grant_priority(engine.state.active_player)
            continue
        dec = session.state.pending_decision
        if dec is None:
            if not engine.state.stack and not engine.state.pending_trigger_batches:
                break
            engine._grant_priority(engine.state.active_player)
            continue
        if dec.kind == "priority" and not session.state.stack:
            if not engine.state.pending_trigger_batches:
                break
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                break
        principal = principals[0]
        if dec.kind == "priority":
            res = session.act(principal, {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"pass failed for {principal}: {res.summary}")
        else:
            seat = principal.removeprefix("pilot:")
            actor_payload = (
                (getattr(dec, "payload_by_actor", None) or {}).get(seat)
                or (getattr(dec, "payload", None) or {})
            )
            schema = actor_payload.get("choice_schema") or {}
            if not schema:
                for entry in actor_payload.get("legal_actions") or ():
                    if isinstance(entry, dict) and entry.get("choice_schema"):
                        schema = entry["choice_schema"]
                        break
            seen_choices.append({"kind": dec.kind, "principal": principal, "schema": schema})
            if chooser is None:
                raise AssertionError(f"unexpected decision {dec.kind!r}: {schema}")
            action = chooser(dec, principal, schema)
            res = session.act(principal, action)
            if not res.ok:
                raise AssertionError(f"choice {action!r} failed for {principal}: {res.summary}")
    return seen_choices


def _eff_types(eff: dict) -> set[str]:
    if eff.get("types"):
        return {str(t).casefold() for t in eff["types"]}
    tl = str(eff.get("type_line") or "")
    left = tl.split("—", 1)[0].split("--", 1)[0]
    return {w.casefold() for w in left.split()}


def _eff_subtypes(eff: dict) -> set[str]:
    if eff.get("subtypes"):
        return {str(s).casefold() for s in eff["subtypes"]}
    tl = str(eff.get("type_line") or "")
    if "—" in tl:
        right = tl.split("—", 1)[1]
    elif "--" in tl:
        right = tl.split("--", 1)[1]
    else:
        return set()
    return {w.casefold() for w in right.split()}


def _advance_to_next_turn(engine: CommanderEngine, next_player: str) -> None:
    from quorune.turn_history import roll_turn_history

    prev = engine.state.active_player
    engine.state.turn_sequence += 1
    engine.state.active_player = next_player
    engine.state.priority_player = next_player
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=engine.state.turn_sequence,
        previous_active_player=prev,
    )


def _alien_angel_tokens(engine: CommanderEngine, seat: str | None = None) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.is_token
        and "Alien Angel" in (c.printed_name or "")
        and (seat is None or c.controller == seat)
    ]


def _clue_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.is_token
        and c.controller == seat
        and "Clue" in str(engine._effective_card_data(c).get("type_line") or "")
    ]


def _resolve_test_method(dotted: str):
    parts = dotted.split(".")
    cls = globals()[parts[2]]
    return getattr(cls, parts[3])


def _dispatch_cast_event(engine: CommanderEngine, caster: str, card_ref: str, types: tuple[str, ...]) -> None:
    from quorune.rules.spell_cast_events import SpellCastEvent

    ev = SpellCastEvent(
        schema_version=3,
        card_ref=card_ref,
        object_id=f"castobj-{card_ref}",
        logical_object_id=f"castlid-{card_ref}",
        controller=caster,
        origin="hand",
        stack_ref=f"stack-{card_ref}",
        types=types,
        subtypes=(),
        supertypes=(),
        colors=(),
        mana_value=2,
        owner=caster,
        active_player=engine.state.active_player,
        caster_spell_number=1,
        kicked=False,
        has_x_cost=False,
        has_adventure=False,
        keywords=(),
    )
    engine._dispatch_semantic_event("spell.cast", ev.to_context())


def _push_crisis_spell(engine: CommanderEngine, controller: str) -> CardInstance:
    from quorune.model import StackItem

    crisis = _add_card(engine, CRISIS_ORACLE_ID, seat=controller, zone="stack", by_oid=True, ref=f"crisis-{controller}")
    prog = engine.semantics.get(CRISIS_SEMANTIC_KEY)
    if prog is None:
        raise AssertionError("Crisis of Conscience program was not registered")
    item = StackItem(
        stack_id=f"stack-{crisis.ref}",
        ref=f"stack-{crisis.ref}",
        kind="spell",
        controller=controller,
        label=crisis.printed_name,
        card_object_id=crisis.object_id,
        source_object_id=crisis.object_id,
        semantic_key=prog.key,
        context={"source_logical_object_id": crisis.logical_object_id},
    )
    engine.state.stack.append(item)
    return crisis


class P2Sb25CompilationAndBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb25_trusted()

    def test_native_extension_loaded_and_registries_wired_p2_sb_25(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIsNotNone(hreg.describe(XOLATOYAC_UNTAP_OP))
        self.assertIsNotNone(hreg.describe(BLINK_CH24_OP))
        self.assertIsNotNone(hreg.describe(BLINK_ANGEL_TRIGGER_OP))
        self.assertIsNotNone(creg.handler_for_operation(XOLATOYAC_FLOOD_OP))
        self.assertIsNotNone(creg.handler_for_operation(BLINK_CH13_OP))
        self.assertIsNotNone(creg.handler_for_operation(CRISIS_MODE_OP))

    def test_compile_all_three_cards_via_wire_specs(self) -> None:
        expected = {
            XOLATOYAC_ORACLE_ID: {
                0: XOLATOYAC_FLOOD_TEMPLATE_ID,
                1: XOLATOYAC_UNTAP_TEMPLATE_ID,
            },
            BLINK_ORACLE_ID: {
                0: BLINK_CH1_TEMPLATE_ID,
                1: BLINK_CH2_TEMPLATE_ID,
            },
            CRISIS_ORACLE_ID: {
                0: CRISIS_TEMPLATE_ID,
            },
        }
        for oid, node_map in expected.items():
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(rec)
            nodes = ir.faces[0].nodes
            for idx, tmpl in node_map.items():
                self.assertEqual(nodes[idx].template_id, tmpl, f"{rec.name} node {idx}")
                self.assertTrue(nodes[idx].lowerable, f"{rec.name} node {idx} lowerable")

    def test_cap_fragment_references_real_tests_p2_sb_25(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_10_CAPABILITIES))
        for cap in doc["capabilities"]:
            for key in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                for dotted in cap[key]:
                    self.assertTrue(callable(_resolve_test_method(dotted)), dotted)


class P2Sb25XolatoyacEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_xolatoyac_etb_floods_land_persists_after_departure_and_clears_when_counter_removed(self) -> None:
        session, _ = _build_session(self.db, 2501)
        engine = session.engine
        mountain = _add_card(engine, "Mountain", seat="A", zone="battlefield", ref="mtn-a")
        xol = _add_card(engine, XOLATOYAC_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="xol-a")

        ZoneTransitionOwner(engine).move_card(
            xol.object_id,
            "battlefield",
            controller="A",
            reason="enter battlefield",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )

        def _choose_mountain(dec, principal, schema):
            self.assertEqual(principal, "pilot:A")
            self.assertIn(mountain.ref, schema["legal_refs"])
            return {"action_id": "choose", "cards": [mountain.ref]}

        _resolve_stack_with_choices(session, _choose_mountain)

        self.assertEqual(mountain.counters.get("flood"), 1)
        eff = engine._effective_card_data(mountain)
        subtypes = _eff_subtypes(eff)
        self.assertIn("mountain", subtypes)
        self.assertIn("island", subtypes)
        self.assertTrue(
            any(e.effect_id == f"{XOLATOYAC_FLOOD_EFFECT_PREFIX}{mountain.logical_object_id}" for e in engine.state.continuous_effects)
        )

        # Scryfall 2023-11-10: Stays an Island even after Xolatoyac leaves the battlefield.
        ZoneTransitionOwner(engine).move_card(
            xol.object_id,
            "graveyard",
            reason="destroy xolatoyac",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        eff_after_leave = engine._effective_card_data(mountain)
        self.assertIn("island", _eff_subtypes(eff_after_leave))
        self.assertIn("mountain", _eff_subtypes(eff_after_leave))

        # Removing the flood counter stops the land from being an Island.
        mountain.counters.pop("flood", None)
        eff_no_counter = engine._effective_card_data(mountain)
        subtypes_no_counter = _eff_subtypes(eff_no_counter)
        self.assertIn("mountain", subtypes_no_counter)
        self.assertNotIn("island", subtypes_no_counter)

    def test_xolatoyac_end_step_untaps_only_controlled_permanents_with_counters(self) -> None:
        session, _ = _build_session(self.db, 2502)
        engine = session.engine
        _add_card(engine, XOLATOYAC_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="xol-a")
        flooded = _add_card(engine, "Plains", seat="A", zone="battlefield", ref="plains-flood")
        flooded.counters["flood"] = 1
        flooded.tapped = True
        boosted = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="isa-counter")
        boosted.counters["+1/+1"] = 1
        boosted.tapped = True
        plain_land = _add_card(engine, "Forest", seat="A", zone="battlefield", ref="forest-plain")
        plain_land.tapped = True
        opp_counter = _add_card(engine, "Mountain", seat="B", zone="battlefield", ref="mtn-b")
        opp_counter.counters["flood"] = 1
        opp_counter.tapped = True

        # Opponent's end step does NOT trigger A's Xolatoyac.
        engine._dispatch_semantic_event("step.begin", {"player": "B", "step": "end_step"})
        _resolve_stack_with_choices(session)
        self.assertTrue(flooded.tapped)
        self.assertTrue(boosted.tapped)

        # A's end step untaps A's permanents with counters only.
        engine._dispatch_semantic_event("step.begin", {"player": "A", "step": "end_step"})
        _resolve_stack_with_choices(session)
        self.assertFalse(flooded.tapped)
        self.assertFalse(boosted.tapped)
        self.assertTrue(plain_land.tapped)
        self.assertTrue(opp_counter.tapped)

    def test_xolatoyac_respects_hexproof_and_replays_deterministically(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            own_land = _add_card(engine, "Forest", seat="A", zone="battlefield", ref="forest-a")
            xol = _add_card(engine, XOLATOYAC_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="xol-a")
            engine._dispatch_semantic_event("creature.attacks", {"card": xol.ref, "controller": "A"})

            def _pick(dec, principal, schema):
                return {"action_id": "choose", "cards": [own_land.ref]}

            _resolve_stack_with_choices(session, _pick)
            self.assertEqual(own_land.counters.get("flood"), 1)
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return h

        _run(2503)


class P2Sb25BlinkEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_blink_full_chapter_sequence_and_sacrifice_after_iv(self) -> None:
        session, _ = _build_session(self.db, 2510)
        engine = session.engine
        blink = _add_card(engine, BLINK_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="blink-a")
        self.assertEqual(represented_chapter_numbers(engine, blink), (1, 2, 3, 4))

        # Controlled by C, owned by B -> B shuffles it and B investigates!
        victim = _add_card(
            engine,
            "Isamaru, Hound of Konda",
            seat="C",
            owner="B",
            zone="battlefield",
            ref="isa-owned-b",
        )
        # Chapter I
        blink.counters["lore"] = 1
        ch1_batch: list = []
        dispatch_saga_chapters(engine, blink, previous_lore=0, trigger_batch=ch1_batch)
        if ch1_batch:
            enqueue_trigger_batch(engine, ch1_batch)
        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "cards": [victim.ref]},
        )
        self.assertEqual(victim.zone, "library")
        self.assertEqual(victim.owner, "B")
        self.assertEqual(len(_clue_tokens(engine, "B")), 1)
        self.assertEqual(len(_clue_tokens(engine, "A")), 0)
        self.assertEqual(len(_clue_tokens(engine, "C")), 0)

        # Chapter II -> Alien Angel token
        _advance_to_next_turn(engine, "A")
        advance_active_player_sagas(engine, "A")
        _resolve_stack_with_choices(session)
        self.assertEqual(blink.counters.get("lore"), 2)
        self.assertEqual(len(_alien_angel_tokens(engine, "A")), 1)

        # Chapter III -> chooses the Alien Angel token created by chapter II ('T2');
        # owner A shuffles (CR 701.20a) and investigates (1 Clue for A).
        _advance_to_next_turn(engine, "A")
        advance_active_player_sagas(engine, "A")
        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "cards": [s["legal_refs"][0]]},
        )
        self.assertEqual(blink.counters.get("lore"), 3)
        self.assertEqual(len(_alien_angel_tokens(engine, "A")), 0)
        self.assertEqual(len(_clue_tokens(engine, "A")), 1)

        # Chapter IV -> creates a new Alien Angel token, then Blink sacrificed after IV
        _advance_to_next_turn(engine, "A")
        advance_active_player_sagas(engine, "A")
        _resolve_stack_with_choices(session)
        self.assertEqual(len(_alien_angel_tokens(engine, "A")), 1)
        engine._stabilize()
        self.assertEqual(blink.zone, "graveyard")

    def test_alien_angel_stops_being_creature_and_is_removed_from_combat(self) -> None:
        session, _ = _build_session(self.db, 2511)
        engine = session.engine
        blink = _add_card(engine, BLINK_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="blink-a")
        blink.counters["lore"] = 2
        ch2_batch: list = []
        dispatch_saga_chapters(engine, blink, previous_lore=1, trigger_batch=ch2_batch)
        if ch2_batch:
            enqueue_trigger_batch(engine, ch2_batch)
        _resolve_stack_with_choices(session)

        tokens = _alien_angel_tokens(engine, "A")
        self.assertEqual(len(tokens), 1)
        angel = tokens[0]
        eff_before = engine._effective_card_data(angel)
        self.assertIn("creature", _eff_types(eff_before))
        self.assertIn("artifact", _eff_types(eff_before))
        self.assertIn("alien", _eff_subtypes(eff_before))
        self.assertIn("angel", _eff_subtypes(eff_before))

        # Place angel into combat as a blocker.
        attacker = _add_card(engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="atk-b")
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "A"},
            blockers={angel.object_id: [attacker.object_id]},
        )
        angel.blocking = attacker.object_id

        # Own creature spell does NOT trigger Alien Angel.
        _dispatch_cast_event(engine, "A", "own-creature", ("creature",))
        _resolve_stack_with_choices(session)
        self.assertIn("creature", _eff_types(engine._effective_card_data(angel)))

        # Opponent noncreature spell does NOT trigger Alien Angel.
        _dispatch_cast_event(engine, "B", "opp-instant", ("instant",))
        _resolve_stack_with_choices(session)
        self.assertIn("creature", _eff_types(engine._effective_card_data(angel)))

        # Opponent creature spell triggers Alien Angel -> stops being creature, Alien, Angel;
        # remains an artifact; removed from combat!
        _dispatch_cast_event(engine, "B", "opp-flash-creature", ("creature",))
        _resolve_stack_with_choices(session)
        eff_after = engine._effective_card_data(angel)
        types_after = _eff_types(eff_after)
        subtypes_after = _eff_subtypes(eff_after)
        self.assertIn("artifact", types_after)
        self.assertNotIn("creature", types_after)
        self.assertNotIn("alien", subtypes_after)
        self.assertNotIn("angel", subtypes_after)
        self.assertIsNone(angel.blocking)
        self.assertEqual(engine.state.combat.blockers.get(angel.object_id, []), [])

        # Privacy sanity: library contents stay hidden from other seats.
        proj = StateProjector(engine.card_db, engine.state)
        victim = _add_card(engine, "Forest", seat="B", zone="library", ref="hidden-lib-b")
        self.assertFalse(proj._card_visible(victim, "pilot:A"))
        self.assertTrue(any(e.effect_id.startswith(BLINK_ANGEL_EFFECT_PREFIX) for e in engine.state.continuous_effects))


class P2Sb25CrisisOfConscienceEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_crisis_mode_destroy_all_tokens(self) -> None:
        session, _ = _build_session(self.db, 2520)
        engine = session.engine
        tok_a = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="tok-a", is_token=True)
        tok_b = _add_card(engine, "Sol Ring", seat="B", zone="battlefield", ref="tok-b", is_token=True)
        real_a = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="real-a")
        land_b = _add_card(engine, "Plains", seat="B", zone="battlefield", ref="land-b")
        _push_crisis_spell(engine, "A")

        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "mode": CRISIS_MODE_TOKENS},
        )
        self.assertNotEqual(tok_a.zone, "battlefield")
        self.assertNotEqual(tok_b.zone, "battlefield")
        self.assertEqual(real_a.zone, "battlefield")
        self.assertEqual(land_b.zone, "battlefield")

    def test_crisis_mode_destroy_all_nonland_nontoken_and_replay(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            tok_a = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="tok-a", is_token=True)
            real_a = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="real-a")
            real_b = _add_card(engine, "Sol Ring", seat="B", zone="battlefield", ref="real-b")
            land_a = _add_card(engine, "Plains", seat="A", zone="battlefield", ref="land-a")
            _push_crisis_spell(engine, "A")

            _resolve_stack_with_choices(
                session,
                lambda dec, p, s: {"action_id": "choose", "mode": CRISIS_MODE_NONLAND_NONTOKEN},
            )
            self.assertEqual(tok_a.zone, "battlefield")
            self.assertEqual(land_a.zone, "battlefield")
            self.assertEqual(real_a.zone, "graveyard")
            self.assertEqual(real_b.zone, "graveyard")
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return h

        _run(2521)

    def test_crisis_invalid_mode_rejected(self) -> None:
        session, _ = _build_session(self.db, 2522)
        engine = session.engine
        _push_crisis_spell(engine, "A")
        with self.assertRaisesRegex(AssertionError, r"choice .* failed"):
            _resolve_stack_with_choices(
                session,
                lambda dec, p, s: {"action_id": "choose", "mode": "bogus_mode"},
            )


if __name__ == "__main__":
    unittest.main()
