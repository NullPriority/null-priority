"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-33`` (``p2-sb-48``).

Covers 2 Doctor Who (WHO) ``counter.lifecycle`` (Vanishing) cards:
1. Idris, Soul of the TARDIS (``abb5210f-597c-450d-9239-6253a9136680``, ``{1}{U}{R}``, 3/3)
   - Vanishing 3 (native ``vanishing-fixed-entry-counter-v1``, ``vanishing-upkeep-v1``,
     ``vanishing-sacrifice-v1``).
   - Imprint (ETB): exile another artifact you control until Idris leaves the battlefield
     (CR 610.3; does not target; if Idris leaves before resolution, nothing is exiled).
   - Linked static ability: Idris has all activated and triggered abilities of the exiled
     card and gets +X/+X where X is its mana value (Layer 6 + Layer 7c ``UNTIL_SOURCE_LEAVES``).
   - When Idris leaves the battlefield (including via Vanishing 3 sacrifice), the exiled
     artifact returns under its owner's control and Idris loses the bonus and granted abilities.
   - Artifact tokens cease to exist in exile (CR 111.7 / 111.8): no link, no +X/+X, no abilities.
2. Regenerations Restored (``a1e691f3-a3e9-4cfa-a761-d7e020364dfa``, ``{W}{U}``)
   - Vanishing 12 (native).
   - Triggered ability: whenever one or more time counters are removed from this enchantment,
     scry 1 (actor-private ``LibraryPartitionChoice``) and gain 1 life (native ``life`` op).
     Removing multiple time counters at once triggers only once.
   - If Regenerations Restored is still on the battlefield with 0 time counters when the
     trigger resolves, exile it and enqueue the CR 603.12 reflexive trigger to take an extra
     turn after this one (CR 500.8).
   - If Vanishing sacrifices it first (already in graveyard), scry 1 and gain 1 life still
     happen, but no exile and no extra turn.
   - If a time counter is added back before resolution, scry 1 and gain 1 life still happen,
     but no exile and no extra turn.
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
from quorune.counter_removal import (
    CounterRemoval,
    commit_counter_removals,
    plan_counter_removals,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_bounce_exile_02_runtime import (
    IDRIS_IMPRINT_ANNOTATION,
    IDRIS_IMPRINT_CAPABILITY,
    IDRIS_IMPRINT_HANDLER_ID,
    IDRIS_IMPRINT_OP,
    IDRIS_IMPRINT_RUNTIME_DEPS,
    IDRIS_IMPRINT_TEMPLATE_ID,
    IDRIS_NAME,
    IDRIS_ORACLE_ID,
    IDRIS_STATIC_CAPABILITY,
    IDRIS_STATIC_RUNTIME_DEPS,
    IDRIS_STATIC_TEMPLATE_ID,
    P2_B2_33_OPS,
    REGENERATIONS_CAPABILITY,
    REGENERATIONS_CHECK_EXILE_HANDLER_ID,
    REGENERATIONS_CHECK_EXILE_OP,
    REGENERATIONS_EXTRA_TURN_HANDLER_ID,
    REGENERATIONS_EXTRA_TURN_OP,
    REGENERATIONS_NAME,
    REGENERATIONS_ORACLE_ID,
    REGENERATIONS_RUNTIME_DEPS,
    REGENERATIONS_TEMPLATE_ID,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_48.json"
_TARGET_ORACLE_IDS = (IDRIS_ORACLE_ID, REGENERATIONS_ORACLE_ID)
_TARGET_CAPABILITIES = frozenset({
    IDRIS_IMPRINT_CAPABILITY,
    IDRIS_STATIC_CAPABILITY,
    REGENERATIONS_CAPABILITY,
})
_HELPER_ARTIFACT_NAMES = ("Sol Ring", "Ichor Wellspring", "Wayfarer's Bauble")


def _cloned_registry_with_sb48_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"]
        if c["id"] == "zone.exile_until_source_departure.fixed"
    )
    for cap_id, deps in (
        (IDRIS_IMPRINT_CAPABILITY, list(IDRIS_IMPRINT_RUNTIME_DEPS)),
        (IDRIS_STATIC_CAPABILITY, list(IDRIS_STATIC_RUNTIME_DEPS)),
        (REGENERATIONS_CAPABILITY, list(REGENERATIONS_RUNTIME_DEPS)),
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


def _is_sb48_program(prog) -> bool:
    if prog.oracle_id in _TARGET_ORACLE_IDS and (
        (prog.provenance or {}).get("template_id") in {
            IDRIS_IMPRINT_TEMPLATE_ID,
            IDRIS_STATIC_TEMPLATE_ID,
            REGENERATIONS_TEMPLATE_ID,
        }
    ):
        return True
    if any(
        cap in _TARGET_CAPABILITIES
        for cap in (prog.capability_dependencies or ())
    ):
        return True
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_33_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 4801) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB48 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb48_trusted()
    sem = SemanticRegistry()

    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    for art_name in _HELPER_ARTIFACT_NAMES:
        records.append(db.lookup(art_name))

    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for rec in records:
        for prog in list(sem.programs_for_oracle(rec.oracle_id)):
            closure = dict(prog.capability_closure or {})
            if _is_sb48_program(prog):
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
            elif (
                closure.get("trusted") is True
                and closure.get("blockers") == []
            ):
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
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
    for _ in range(24):
        if engine.state.phase == "precombat_main" and engine.state.active_player == "A":
            break
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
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
    if not hasattr(engine, "_p2_sb48_seq"):
        engine._p2_sb48_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb48_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb48obj{engine._p2_sb48_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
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
        zone_timestamp=engine._next_zone_timestamp(),
    )
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name: str,
    seat: str,
    zone: str,
    *,
    is_token: bool = False,
) -> CardInstance:
    return _attach_card(engine, engine.card_db.lookup(name), seat, zone, is_token=is_token)


def _grant_mana(engine: CommanderEngine, seat: str, mana: dict[str, int]) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amt in mana.items():
        pool[color] = pool.get(color, 0) + amt


def _refresh_priority(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def _pass_priority_until_decision(session: CommanderSession, max_steps: int = 80) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    eng = session.engine
    for _ in range(max_steps):
        if eng.state.pending_trigger_batches and (
            eng.state.pending_decision is None or eng.state.pending_decision.kind == "priority"
        ):
            if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
                eng.permissions.close_decision()
                eng.state.pending_decision = None
            begin_pending_trigger_batch(eng)
            if eng.state.pending_decision is not None and eng.state.pending_decision.kind != "priority":
                return
            if eng.state.pending_decision is None:
                eng._issue_priority(eng.state.active_player)
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            return
        if not eng.state.stack and not eng.state.pending_trigger_batches:
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"Failed passing priority: {res.summary}")


def _order_triggers_so_top_matches(session: CommanderSession, top_substring: str) -> None:
    """If a ``trigger.order`` decision is pending, order bottom-to-top so the
    matching trigger is on TOP (resolves FIRST).
    """
    dec = session.state.pending_decision
    if dec is None or dec.kind != "trigger.order":
        return
    seat = dec.actors[0]
    triggers = list(dec.payload_by_actor[seat]["triggers"])
    matching = [t["id"] for t in triggers if top_substring in str(t.get("label") or "")]
    others = [t["id"] for t in triggers if t["id"] not in matching]
    ordered = others + matching  # bottom-to-top -> matching resolves FIRST
    res = session.act(f"pilot:{seat}", {"action_id": "order", "order": ordered})
    if not res.ok:
        raise AssertionError(f"Trigger order failed for {seat}: {res.summary}")


def _choice_legal_refs(session: CommanderSession) -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    seat = dec.actors[0]
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload and "legal_refs" in payload["choice_schema"]:
        return list(payload["choice_schema"]["legal_refs"])
    for action in payload.get("legal_actions", ()):
        cs = action.get("choice_schema") or {}
        if "legal_refs" in cs:
            return list(cs["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"No legal_refs found in decision: {dec.kind} {payload}")


def _submit_choice(session: CommanderSession, seat: str, payload: dict) -> None:
    action = {"action_id": "choose", **payload}
    res = session.act(f"pilot:{seat}", action)
    if not res.ok:
        raise AssertionError(f"Choice failed for {seat}: {res.summary} payload={action}")


def _cast_spell(session: CommanderSession, seat: str, card: CardInstance) -> None:
    _refresh_priority(session, seat)
    res = session.act(f"pilot:{seat}", {"action_id": f"cast:{card.ref}", "pay": "auto"})
    if not res.ok:
        raise AssertionError(f"Cast failed for {card.printed_name}: {res.summary}")


def _remove_time_counters(eng: CommanderEngine, card: CardInstance, amount: int) -> None:
    plan = plan_counter_removals(
        eng,
        (
            CounterRemoval(
                object_id=card.object_id,
                counter_name="time",
                amount=amount,
                expected_zone="battlefield",
                expected_logical_object_id=card.logical_object_id,
            ),
        ),
    )
    commit_counter_removals(eng, plan)


def _restore_snapshot_capabilities(engine: CommanderEngine) -> None:
    from quorune.permissions import CapabilityManager

    engine.permissions = CapabilityManager(engine.state)


class P2Sb48ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_both_cards_exact_p2_sb_48(self) -> None:
        for name, expected_nodes in ((IDRIS_NAME, 5), (REGENERATIONS_NAME, 4)):
            rec = self.db.lookup(name)
            ir = compile_oracle_card(rec)
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), expected_nodes, f"Unexpected node count for {name}")
            for idx, node in enumerate(nodes):
                self.assertTrue(
                    node.lowerable,
                    f"{name} node[{idx}] not lowerable: {node.text!r}",
                )

    def test_handlers_and_choices_registered_p2_sb_48(self) -> None:
        choice_reg = default_semantic_choice_registry()
        idris_choice = choice_reg.handler_for_operation(IDRIS_IMPRINT_OP)
        self.assertEqual(idris_choice.handler_id, IDRIS_IMPRINT_HANDLER_ID)
        from quorune.semantic_runtime import default_semantic_handler_registry
        sem_reg = default_semantic_handler_registry()
        check_desc = sem_reg.describe(REGENERATIONS_CHECK_EXILE_OP)
        extra_desc = sem_reg.describe(REGENERATIONS_EXTRA_TURN_OP)
        self.assertIsNotNone(check_desc)
        self.assertIsNotNone(extra_desc)
        self.assertEqual(check_desc["handler_id"], REGENERATIONS_CHECK_EXILE_HANDLER_ID)
        self.assertEqual(extra_desc["handler_id"], REGENERATIONS_EXTRA_TURN_HANDLER_ID)

    def test_cap_fragment_valid_if_present_p2_sb_48(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored cap fragment absent: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-48")
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(
            cap_ids,
            {IDRIS_IMPRINT_CAPABILITY, IDRIS_STATIC_CAPABILITY, REGENERATIONS_CAPABILITY},
        )
        for cap in data["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            self.assertTrue(cap["official_rules"])
            self.assertTrue(cap["positive_tests"])
            self.assertTrue(cap["negative_tests"])
            self.assertTrue(cap["replay_tests"])


class P2Sb48IdrisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_idris_imprints_sol_ring_gains_mana_ability_pump_and_returns_on_ltb_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4801)
        eng = session.engine

        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        wellspring = _add_card(eng, "Ichor Wellspring", "A", "battlefield")
        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})

        _cast_spell(session, "A", idris)
        _pass_priority_until_decision(session)

        # Idris entered with 3 time counters (Vanishing 3) and Imprint trigger asks to choose.
        self.assertEqual(idris.zone, "battlefield")
        self.assertEqual(idris.counters.get("time", 0), 3)
        self.assertEqual(session.pending_principals(), ["pilot:A"])

        legal = _choice_legal_refs(session)
        self.assertIn(sol_ring.ref, legal)
        self.assertIn(wellspring.ref, legal)
        self.assertNotIn(idris.ref, legal)

        # Choose Sol Ring (MV 1, {T}: Add {C}{C}).
        _submit_choice(session, "A", {"cards": [sol_ring.ref]})
        _pass_priority_until_decision(session)

        self.assertEqual(sol_ring.zone, "exile")
        self.assertEqual(wellspring.zone, "battlefield")
        self.assertEqual(eng._numeric_stat(idris.object_id, "power"), 4)
        self.assertEqual(eng._numeric_stat(idris.object_id, "toughness"), 4)
        self.assertIn(IDRIS_IMPRINT_ANNOTATION, idris.annotations)

        # Idris gained Sol Ring's mana ability ({T}: Add {C}{C}).
        abilities = eng._activated_abilities(idris)
        mana_abilities = [a for a in abilities if a.mana_ability]
        self.assertTrue(mana_abilities, "Idris should have gained Sol Ring's mana ability")

        # When Idris leaves the battlefield, Sol Ring automatically returns to A's battlefield.
        owner = ZoneTransitionOwner(eng)
        owner.move_cards_simultaneously(
            [(idris.object_id, "graveyard")],
            reason="destroy idris",
            transition_kinds={idris.object_id: ZoneTransitionKind.ORDINARY},
        )
        _pass_priority_until_decision(session)

        self.assertEqual(idris.zone, "graveyard")
        self.assertEqual(sol_ring.zone, "battlefield")
        self.assertEqual(sol_ring.controller, "A")

    def test_idris_imprints_ichor_wellspring_gains_triggered_ability_and_mv2_pump_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4802)
        eng = session.engine

        wellspring = _add_card(eng, "Ichor Wellspring", "A", "battlefield")
        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})

        _cast_spell(session, "A", idris)
        _pass_priority_until_decision(session)

        _submit_choice(session, "A", {"cards": [wellspring.ref]})
        _pass_priority_until_decision(session)

        self.assertEqual(wellspring.zone, "exile")
        # 3/3 base + 2/2 (Ichor Wellspring MV=2) = 5/5
        self.assertEqual(eng._numeric_stat(idris.object_id, "power"), 5)
        self.assertEqual(eng._numeric_stat(idris.object_id, "toughness"), 5)

        eff = eng._effective_card_data(idris)
        granted_trigs = [
            f for f in (eff.get("ability_fragments") or ())
            if getattr(f, "semantic_key", None) or (isinstance(f, dict) and f.get("kind") == "granted_triggered")
        ]
        self.assertTrue(granted_trigs, "Idris should have gained Ichor Wellspring's triggered ability")

    def test_idris_leaves_before_imprint_resolves_exiles_nothing_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4803)
        eng = session.engine

        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})

        _cast_spell(session, "A", idris)
        # Resolve Idris spell so it enters and puts Imprint trigger on stack.
        for _ in range(10):
            if idris.zone == "battlefield":
                break
            dec = session.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            session.act(session.pending_principals()[0], {"action_id": "pass"})

        self.assertEqual(idris.zone, "battlefield")
        # Remove Idris before the Imprint trigger resolves (CR 610.3).
        owner = ZoneTransitionOwner(eng)
        owner.move_cards_simultaneously(
            [(idris.object_id, "graveyard")],
            reason="instant removal before imprint resolves",
            transition_kinds={idris.object_id: ZoneTransitionKind.ORDINARY},
        )
        _pass_priority_until_decision(session)

        # Sol Ring must NOT be exiled at all!
        self.assertEqual(sol_ring.zone, "battlefield")
        self.assertNotIn(IDRIS_IMPRINT_ANNOTATION, idris.annotations)

    def test_idris_exiles_artifact_token_no_link_no_pump_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4804)
        eng = session.engine

        token = _add_card(eng, "Sol Ring", "A", "battlefield", is_token=True)
        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})

        _cast_spell(session, "A", idris)
        _pass_priority_until_decision(session)
        _submit_choice(session, "A", {"cards": [token.ref]})
        _pass_priority_until_decision(session)

        # Token ceased to exist (CR 111.7 / 111.8): no link, Idris stays 3/3.
        self.assertEqual(eng._numeric_stat(idris.object_id, "power"), 3)
        self.assertEqual(eng._numeric_stat(idris.object_id, "toughness"), 3)
        self.assertNotIn(IDRIS_IMPRINT_ANNOTATION, idris.annotations)

    def test_idris_no_other_artifacts_auto_continues_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4805)
        eng = session.engine

        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})

        _cast_spell(session, "A", idris)
        _pass_priority_until_decision(session)

        self.assertEqual(idris.zone, "battlefield")
        self.assertEqual(eng._numeric_stat(idris.object_id, "power"), 3)
        self.assertEqual(eng._numeric_stat(idris.object_id, "toughness"), 3)

    def test_idris_deterministic_replay_hash_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4806)
        eng = session.engine
        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        idris = _add_card(eng, IDRIS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "U": 1, "R": 1})
        _refresh_priority(session, "A")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                _restore_snapshot_capabilities(eng)
            _cast_spell(session, "A", eng.state.cards[idris.object_id])
            _pass_priority_until_decision(session)
            _submit_choice(session, "A", {"cards": [eng.state.cards[sol_ring.object_id].ref]})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb48RegenerationsRestoredTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_regenerations_enters_with_12_and_multi_remove_triggers_once_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4810)
        eng = session.engine

        regen = _add_card(eng, REGENERATIONS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"W": 1, "U": 1})
        start_life = eng.state.players["A"].life

        _cast_spell(session, "A", regen)
        _pass_priority_until_decision(session)

        self.assertEqual(regen.zone, "battlefield")
        self.assertEqual(regen.counters.get("time", 0), 12)

        # Remove 5 time counters at once -> triggers ONLY ONCE ("one or more").
        _remove_time_counters(eng, regen, 5)
        _pass_priority_until_decision(session)

        # Scry 1 decision is actor-private to A.
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        opp_pkt = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        opp_dec = opp_pkt.get("decision") or {}
        opp_refs = (
            opp_dec.get("legal_actions", [{}])[0]
            .get("choice_schema", {})
            .get("legal_refs", [])
            if isinstance(opp_dec, dict) and opp_dec.get("legal_actions")
            else []
        )
        top_refs = _choice_legal_refs(session)
        self.assertEqual(len(top_refs), 1)
        self.assertEqual(opp_refs, [], "Opponent must not see A's scry 1 card")

        # Keep top card on top.
        _submit_choice(session, "A", {"cards": {"top": top_refs, "bottom": []}})
        _pass_priority_until_decision(session)

        # Gained exactly 1 life (NOT 5), still on battlefield with 7 time counters, no extra turn.
        self.assertEqual(eng.state.players["A"].life, start_life + 1)
        self.assertEqual(regen.zone, "battlefield")
        self.assertEqual(regen.counters.get("time", 0), 7)
        self.assertFalse(eng.state.extra_turns, "No extra turn while time counters remain")

    def test_regenerations_last_counter_exiles_and_grants_extra_turn_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4811)
        eng = session.engine

        regen = _add_card(eng, REGENERATIONS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"W": 1, "U": 1})
        _cast_spell(session, "A", regen)
        _pass_priority_until_decision(session)

        start_life = eng.state.players["A"].life
        # Set to 1 time counter, then remove the last one.
        regen.counters["time"] = 1
        _remove_time_counters(eng, regen, 1)
        _pass_priority_until_decision(session)
        # Put Regenerations Restored's own trigger on top (resolves before Vanishing sacrifice).
        _order_triggers_so_top_matches(session, "Whenever one or more time counters")
        _pass_priority_until_decision(session)
        # Complete scry 1 -> put on bottom.
        top_refs = _choice_legal_refs(session)
        _submit_choice(session, "A", {"cards": {"top": [], "bottom": top_refs}})
        _pass_priority_until_decision(session)

        self.assertEqual(eng.state.players["A"].life, start_life + 1)
        self.assertEqual(regen.zone, "exile")
        self.assertTrue(
            any(entry.player == "A" and entry.extra for entry in eng.state.extra_turns),
            "Exiling Regenerations Restored with 0 time counters must schedule an extra turn for A",
        )

    def test_regenerations_sacrificed_first_still_scries_gains_life_no_extra_turn_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4812)
        eng = session.engine

        regen = _add_card(eng, REGENERATIONS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"W": 1, "U": 1})
        _cast_spell(session, "A", regen)
        _pass_priority_until_decision(session)

        start_life = eng.state.players["A"].life
        regen.counters["time"] = 1
        _remove_time_counters(eng, regen, 1)
        _pass_priority_until_decision(session)
        # Put Vanishing sacrifice trigger on top so it resolves FIRST.
        _order_triggers_so_top_matches(session, "Vanishing")
        _pass_priority_until_decision(session)
        # Scry 1 still happens!
        top_refs = _choice_legal_refs(session)
        _submit_choice(session, "A", {"cards": {"top": top_refs, "bottom": []}})
        _pass_priority_until_decision(session)

        self.assertEqual(regen.zone, "graveyard")
        self.assertEqual(eng.state.players["A"].life, start_life + 1)
        self.assertFalse(
            any(entry.extra for entry in eng.state.extra_turns),
            "No extra turn if Regenerations Restored was sacrificed before its trigger resolved",
        )

    def test_regenerations_counter_added_back_before_resolution_no_exile_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4813)
        eng = session.engine

        regen = _add_card(eng, REGENERATIONS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"W": 1, "U": 1})
        _cast_spell(session, "A", regen)
        _pass_priority_until_decision(session)

        start_life = eng.state.players["A"].life
        regen.counters["time"] = 1
        _remove_time_counters(eng, regen, 1)
        # Add a time counter back before resolution.
        regen.counters["time"] = 1
        _pass_priority_until_decision(session)
        _order_triggers_so_top_matches(session, "Whenever one or more time counters")
        _pass_priority_until_decision(session)
        # Complete scry 1 -> Regenerations Restored's trigger resolves FIRST while
        # Vanishing's sacrifice trigger is beneath it on the stack.
        # Regenerations Restored sees 1 time counter so it does NOT exile itself and
        # does NOT schedule an extra turn.  Then session.act auto-passes through
        # Vanishing 12's sacrifice trigger beneath it (CR 702.63a: no intervening-if,
        # so Vanishing sacrifices it to the graveyard rather than exile).
        top_refs = _choice_legal_refs(session)
        _submit_choice(session, "A", {"cards": {"top": top_refs, "bottom": []}})
        _pass_priority_until_decision(session)

        self.assertEqual(eng.state.players["A"].life, start_life + 1)
        self.assertEqual(regen.zone, "graveyard")
        self.assertFalse(any(entry.extra for entry in eng.state.extra_turns))
        self.assertFalse(
            any(ev.code == "turn.extra_scheduled" for ev in eng.state.events),
            "Regenerations Restored must not schedule an extra turn when a time counter was added back",
        )

    def test_regenerations_deterministic_replay_hash_p2_sb_48(self) -> None:
        session, _ = _build_session(self.db, seed=4814)
        eng = session.engine
        regen = _add_card(eng, REGENERATIONS_NAME, "A", "hand")
        _grant_mana(eng, "A", {"W": 1, "U": 1})
        _cast_spell(session, "A", regen)
        _pass_priority_until_decision(session)
        eng.state.cards[regen.object_id].counters["time"] = 3
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                _restore_snapshot_capabilities(eng)
            _remove_time_counters(eng, eng.state.cards[regen.object_id], 1)
            _pass_priority_until_decision(session)
            top_refs = _choice_legal_refs(session)
            _submit_choice(session, "A", {"cards": {"top": top_refs, "bottom": []}})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
