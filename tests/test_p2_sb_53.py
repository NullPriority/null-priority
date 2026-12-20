"""Stage B real CommanderEngine E2E tests for P2 Bundles ``p2-b2-39`` & ``p2-b2-40`` (``p2-sb-53``).

Covers 2 single-card bundles:
1. Bronzebeak Foragers (``p2-b2-39``, ``0f5f6f3e-1b3c-43e2-b11d-bd454366845c``, ``{3}{W}``)
   - ETB trigger: for each opponent, exile up to one target nonland permanent until LTB
     (CR 610.3; Scryfall 2023-11-10 rulings: leaves before resolve -> exile nothing;
     tokens cease to exist and don't return; cards moved out of exile don't return).
   - Activated ``{X}{W}``: put target card with mana value X exiled with Bronzebeak
     into its owner's graveyard and gain X life (CR 107.3, 602.2, 608.2b, 610.3).
2. Strax, Sontaran Nurse (``p2-b2-40``, ``ffde2558-2168-4b40-a31a-86d160bdb289``, ``{3}{R}{G}``)
   - Vigilance, trample (CR 702.19, 702.20).
   - Grenades! (``{2}, {T}, Sacrifice an artifact``): choose a player at random; when you do,
     Strax fights another target creature that player controls (Scryfall 2023-10-13:
     random player, controller chooses creature; cannot target Strax itself).
   - Glory of Battle: whenever Strax deals damage to a creature, put a +1/+1 counter on Strax
     (Scryfall 2023-10-13: lethal damage kills Strax before the counter can save it).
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
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_b2_39_runtime import (
    BRONZEBEAK_ACTIVATE_CAPABILITY,
    BRONZEBEAK_ACTIVATE_DEPS,
    BRONZEBEAK_ACTIVATE_OP,
    BRONZEBEAK_ETB_CAPABILITY,
    BRONZEBEAK_ETB_DEPS,
    BRONZEBEAK_ETB_OP,
    BRONZEBEAK_NAME,
    BRONZEBEAK_ORACLE_ID,
    P2_B2_39_OPS,
    STRAX_GRENADES_CAPABILITY,
    STRAX_GRENADES_DEPS,
    STRAX_GRENADES_OP,
    STRAX_NAME,
    STRAX_ORACLE_ID,
    bronzebeak_linked_exiled_cards,
    deterministic_random_player_p2_b2_40,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_53.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    BRONZEBEAK_ORACLE_ID,
    STRAX_ORACLE_ID,
)


def _cloned_registry_with_sb53_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (BRONZEBEAK_ETB_CAPABILITY, list(BRONZEBEAK_ETB_DEPS)),
        (BRONZEBEAK_ACTIVATE_CAPABILITY, list(BRONZEBEAK_ACTIVATE_DEPS)),
        (STRAX_GRENADES_CAPABILITY, list(STRAX_GRENADES_DEPS)),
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
    default_reg = load_default_capability_registry()
    if default_reg.evidence_fingerprint:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb53_program(prog: SemanticProgram) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B2_39_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int = 5301) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB53 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb53_trusted()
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
            if _is_sb53_program(prog):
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
    if not hasattr(engine, "_p2_sb53_seq"):
        engine._p2_sb53_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb53_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb53obj{engine._p2_sb53_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command"}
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
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else 0,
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
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref, is_token=is_token)


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(f"Missing semantic program for {oracle_id} op={op}")


def _push_and_resolve_item(
    session: CommanderSession,
    *,
    ref: str,
    kind: str,
    controller: str,
    label: str,
    source_card: CardInstance,
    semantic_key: str,
    targets: list[str] | None = None,
    context: dict | None = None,
) -> None:
    engine = session.engine
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=source_card.object_id if kind in {"spell", "spell_copy"} else None,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        targets=list(targets or ()),
        context={
            "source_logical_object_id": source_card.logical_object_id,
            "source_ref": source_card.ref,
            **dict(context or {}),
        },
    )
    engine.state.stack.append(item)
    if engine.state.pending_decision is None:
        engine._issue_priority(controller)
    for _ in range(16):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            if engine.state.pending_decision is None:
                engine._issue_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            return
        if not engine.state.stack and not engine.state.pending_trigger_batches:
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"Failed passing priority: {res.summary}")


class P2Sb53FragmentAndSpecTests(unittest.TestCase):
    def test_wire_spec_and_fragment_integrity_p2_sb_53(self) -> None:
        if not _FRAGMENT_PATH.is_file():
            self.skipTest("local/cap-fragments/p2_sb_53.json absent in this environment")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-53")
        ri = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        rule_ids = {r["rule_id"] for r in ri["rules"]}
        reg = read_capability_registry_document(_REGISTRY_PATH)
        reg_ids = {c["id"] for c in reg["capabilities"]}
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for r_id in cap["official_rules"]:
                self.assertIn(r_id, rule_ids, f"Unknown rule_id: {r_id}")
            for dep in cap["dependencies"]:
                self.assertIn(dep, reg_ids, f"Unknown dependency: {dep}")


class P2Sb53BronzebeakForagersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_etb_exiles_one_per_opponent_and_activate_moves_to_gy_with_life_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5301)
        engine = session.engine
        foragers = _add_card(engine, BRONZEBEAK_ORACLE_ID, "A", "battlefield", by_oid=True)
        opp_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        opp_c = _add_card(engine, "Isamaru, Hound of Konda", "C", "battlefield")
        tok_d = _add_card(engine, "Isamaru, Hound of Konda", "D", "battlefield", is_token=True)

        etb_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ETB_OP)
        _push_and_resolve_item(
            session,
            ref="st_bb_etb_1",
            kind="triggered_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} ETB",
            source_card=foragers,
            semantic_key=etb_key,
            targets=[opp_b.ref, opp_c.ref, tok_d.ref],
        )
        self.assertEqual(engine.state.cards[opp_b.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[opp_c.object_id].zone, "exile")
        linked = bronzebeak_linked_exiled_cards(engine, foragers.object_id, foragers.logical_object_id)
        linked_ids = {c.object_id for c in linked}
        self.assertIn(opp_b.object_id, linked_ids)
        self.assertIn(opp_c.object_id, linked_ids)
        self.assertNotIn(tok_d.object_id, linked_ids)

        life_before = engine.state.players["A"].life
        act_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ACTIVATE_OP)
        _push_and_resolve_item(
            session,
            ref="st_bb_act_1",
            kind="activated_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} Activate",
            source_card=foragers,
            semantic_key=act_key,
            targets=[opp_b.ref],
            context={"announced_x": 1},
        )
        self.assertEqual(engine.state.cards[opp_b.object_id].zone, "graveyard")
        self.assertEqual(engine.state.players["A"].life, life_before + 1)

        linked_after = bronzebeak_linked_exiled_cards(engine, foragers.object_id, foragers.logical_object_id)
        linked_after_ids = {c.object_id for c in linked_after}
        self.assertNotIn(opp_b.object_id, linked_after_ids)
        self.assertIn(opp_c.object_id, linked_after_ids)

    def test_etb_source_leaves_before_resolution_exiles_nothing_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5302)
        engine = session.engine
        foragers = _add_card(engine, BRONZEBEAK_ORACLE_ID, "A", "battlefield", by_oid=True)
        opp_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        etb_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ETB_OP)

        engine.move_card(foragers.object_id, "graveyard", reason="removal before resolve")
        _push_and_resolve_item(
            session,
            ref="st_bb_etb_early",
            kind="triggered_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} ETB",
            source_card=foragers,
            semantic_key=etb_key,
            targets=[opp_b.ref],
        )
        self.assertEqual(engine.state.cards[opp_b.object_id].zone, "battlefield")

    def test_activate_wrong_mana_value_fizzles_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5303)
        engine = session.engine
        foragers = _add_card(engine, BRONZEBEAK_ORACLE_ID, "A", "battlefield", by_oid=True)
        opp_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        etb_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ETB_OP)
        _push_and_resolve_item(
            session,
            ref="st_bb_etb_mv",
            kind="triggered_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} ETB",
            source_card=foragers,
            semantic_key=etb_key,
            targets=[opp_b.ref],
        )
        life_before = engine.state.players["A"].life
        act_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ACTIVATE_OP)
        _push_and_resolve_item(
            session,
            ref="st_bb_act_mv",
            kind="activated_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} Activate",
            source_card=foragers,
            semantic_key=act_key,
            targets=[opp_b.ref],
            context={"announced_x": 3},
        )
        self.assertEqual(engine.state.cards[opp_b.object_id].zone, "exile")
        self.assertEqual(engine.state.players["A"].life, life_before)

    def test_bronzebeak_privacy_and_replay_hash_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5304)
        engine = session.engine
        foragers = _add_card(engine, BRONZEBEAK_ORACLE_ID, "A", "battlefield", by_oid=True)
        opp_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        etb_key = _find_program_key(engine, BRONZEBEAK_ORACLE_ID, BRONZEBEAK_ETB_OP)
        snap = copy.deepcopy(engine.state)

        _push_and_resolve_item(
            session,
            ref="st_bb_etb_rpl",
            kind="triggered_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} ETB",
            source_card=foragers,
            semantic_key=etb_key,
            targets=[opp_b.ref],
        )
        hash1 = authoritative_state_hash(engine.state)

        projector = StateProjector(engine)
        proj = projector.project("A", ProjectionCursor())
        opp_b_view = next(p for p in proj["players"] if p["seat"] == "B")
        self.assertIn("hand_n", opp_b_view)
        self.assertNotIn("zones", opp_b_view)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        foragers_r = engine.state.cards[foragers.object_id]
        opp_b_r = engine.state.cards[opp_b.object_id]
        _push_and_resolve_item(
            session,
            ref="st_bb_etb_rpl",
            kind="triggered_ability",
            controller="A",
            label=f"{BRONZEBEAK_NAME} ETB",
            source_card=foragers_r,
            semantic_key=etb_key,
            targets=[opp_b_r.ref],
        )
        hash2 = authoritative_state_hash(engine.state)
        self.assertEqual(hash1, hash2)


class P2Sb53StraxSontaranNurseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_grenades_random_player_fight_and_excludes_self_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5310)
        engine = session.engine
        strax = _add_card(engine, STRAX_ORACLE_ID, "A", "battlefield", by_oid=True)
        target_a = _add_card(engine, "Isamaru, Hound of Konda", "A", "battlefield")
        target_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        target_c = _add_card(engine, "Isamaru, Hound of Konda", "C", "battlefield")
        target_d = _add_card(engine, "Isamaru, Hound of Konda", "D", "battlefield")
        targets_by_seat = {"A": target_a, "B": target_b, "C": target_c, "D": target_d}

        gren_key = _find_program_key(engine, STRAX_ORACLE_ID, STRAX_GRENADES_OP)
        chosen_seat = deterministic_random_player_p2_b2_40(
            engine,
            stack_ref="st_strax_1",
            source_object_id=strax.object_id,
            candidates=("A", "B", "C", "D"),
        )
        target = targets_by_seat[chosen_seat]
        _push_and_resolve_item(
            session,
            ref="st_strax_1",
            kind="activated_ability",
            controller="A",
            label=f"{STRAX_NAME} Grenades!",
            source_card=strax,
            semantic_key=gren_key,
            targets=[target.ref],
            context={"chosen_player": chosen_seat},
        )
        self.assertEqual(engine.state.cards[strax.object_id].damage_marked, 2)
        self.assertEqual(engine.state.cards[target.object_id].zone, "graveyard")

    def test_grenades_cannot_fight_self_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5311)
        engine = session.engine
        strax = _add_card(engine, STRAX_ORACLE_ID, "A", "battlefield", by_oid=True)
        gren_key = _find_program_key(engine, STRAX_ORACLE_ID, STRAX_GRENADES_OP)

        _push_and_resolve_item(
            session,
            ref="st_strax_self",
            kind="activated_ability",
            controller="A",
            label=f"{STRAX_NAME} Grenades!",
            source_card=strax,
            semantic_key=gren_key,
            targets=[strax.ref],
            context={"chosen_player": "A"},
        )
        self.assertEqual(engine.state.cards[strax.object_id].damage_marked, 0)

    def test_strax_lethal_fight_dies_before_counter_saves_it_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5312)
        engine = session.engine
        strax = _add_card(engine, STRAX_ORACLE_ID, "A", "battlefield", by_oid=True)
        big = _add_card(engine, "Colossal Dreadmaw", "B", "battlefield")
        gren_key = _find_program_key(engine, STRAX_ORACLE_ID, STRAX_GRENADES_OP)
        _push_and_resolve_item(
            session,
            ref="st_strax_lethal",
            kind="activated_ability",
            controller="A",
            label=f"{STRAX_NAME} Grenades!",
            source_card=strax,
            semantic_key=gren_key,
            targets=[big.ref],
            context={"chosen_player": "B"},
        )
        # Per Scryfall 2023-10-13 ruling: Strax dies before the +1/+1 counter can save it.
        self.assertEqual(engine.state.cards[strax.object_id].zone, "graveyard")

    def test_strax_privacy_and_replay_hash_p2_sb_53(self) -> None:
        session, _ = _build_session(self.db, seed=5313)
        engine = session.engine
        strax = _add_card(engine, STRAX_ORACLE_ID, "A", "battlefield", by_oid=True)
        opp_b = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield")
        gren_key = _find_program_key(engine, STRAX_ORACLE_ID, STRAX_GRENADES_OP)
        snap = copy.deepcopy(engine.state)

        _push_and_resolve_item(
            session,
            ref="st_strax_rpl",
            kind="activated_ability",
            controller="A",
            label=f"{STRAX_NAME} Grenades!",
            source_card=strax,
            semantic_key=gren_key,
            targets=[opp_b.ref],
            context={"chosen_player": "B"},
        )
        hash1 = authoritative_state_hash(engine.state)

        projector = StateProjector(engine)
        proj = projector.project("A", ProjectionCursor())
        opp_b_view = next(p for p in proj["players"] if p["seat"] == "B")
        self.assertIn("hand_n", opp_b_view)
        self.assertNotIn("zones", opp_b_view)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        strax_r = engine.state.cards[strax.object_id]
        opp_b_r = engine.state.cards[opp_b.object_id]
        _push_and_resolve_item(
            session,
            ref="st_strax_rpl",
            kind="activated_ability",
            controller="A",
            label=f"{STRAX_NAME} Grenades!",
            source_card=strax_r,
            semantic_key=gren_key,
            targets=[opp_b_r.ref],
            context={"chosen_player": "B"},
        )
        hash2 = authoritative_state_hash(engine.state)
        self.assertEqual(hash1, hash2)


if __name__ == "__main__":
    unittest.main()
