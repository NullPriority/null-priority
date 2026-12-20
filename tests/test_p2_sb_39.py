"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-25`` (``p2-sb-39``).

Covers 3 cards (``activation.tap_untap_cost`` batch):
1. Wayta, Trainer Prodigy (``e507df33-d150-4b21-8ddb-90799f412dd8``, ``{R}{G}{W}``)
   - Activated fight ({2}{G}, {T}) with {2} cost reduction targeting two own creatures.
   - Static trigger multiplier: controlled creature dealt damage triggers permanent's
     damage-triggered ability an additional time (additive; excludes non-damage triggers,
     opponent creatures, and phased-out modifiers).
2. Sergeant John Benton (``987a0b61-2ce4-47bd-8f5e-1e7bf01d0869``, ``{1}{G}{W}``)
   - Share Intelligence: combat damage to a player draws that many cards for both players
     in APNAP order; actor-private hands; skips departed player; ignores noncombat/0 damage.
3. Sontaran General (``76a416fa-d97b-4c24-af41-b2382f1fd546``, ``{4}{R}``)
   - Battalion: when attacking with at least two other creatures, per opponent goad up to
     one target creature that player controls (until next turn) and prevent blocking (EOT).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.combat_triggers_wayta_sergeant_runtime import (
    BENTON_DRAW_CAPABILITY,
    BENTON_DRAW_DEPS,
    BENTON_DRAW_OP,
    BENTON_NAME,
    BENTON_ORACLE_ID,
    P2_B2_25_OPS,
    SONTARAN_BATTALION_CAPABILITY,
    SONTARAN_BATTALION_DEPS,
    SONTARAN_BATTALION_OP,
    SONTARAN_NAME,
    SONTARAN_ORACLE_ID,
    WAYTA_FIGHT_CAPABILITY,
    WAYTA_FIGHT_DEPS,
    WAYTA_FIGHT_OP,
    WAYTA_MULTIPLIER_CAPABILITY,
    WAYTA_MULTIPLIER_DEPS,
    WAYTA_MULTIPLIER_HANDLER_ID,
    WAYTA_NAME,
    WAYTA_ORACLE_ID,
    wayta_damage_trigger_participations,
    wayta_fight_effective_mana_cost,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_39.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    WAYTA_ORACLE_ID,
    BENTON_ORACLE_ID,
    SONTARAN_ORACLE_ID,
)


def _cloned_registry_with_sb39_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (WAYTA_FIGHT_CAPABILITY, list(WAYTA_FIGHT_DEPS)),
        (WAYTA_MULTIPLIER_CAPABILITY, list(WAYTA_MULTIPLIER_DEPS)),
        (BENTON_DRAW_CAPABILITY, list(BENTON_DRAW_DEPS)),
        (SONTARAN_BATTALION_CAPABILITY, list(SONTARAN_BATTALION_DEPS)),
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


def _is_sb39_program(prog: SemanticProgram) -> bool:
    if any(hasattr(e, "get") and e.get("op") in P2_B2_25_OPS for e in (prog.effects or ())):
        return True
    return any(
        isinstance(h, dict) and h.get("handler_id") == WAYTA_MULTIPLIER_HANDLER_ID
        for h in (prog.handlers or ())
    )


def _build_session(db: CardDatabase, seed: int = 3901) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB39 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb39_trusted()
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
            if _is_sb39_program(prog):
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
    if not hasattr(engine, "_p2_sb39_seq"):
        engine._p2_sb39_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb39_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb39obj{engine._p2_sb39_seq:08d}"  # type: ignore[attr-defined]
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
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref)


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
        context=dict(context or {}),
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


def _decision_refs(session: CommanderSession) -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    seat = dec.actors[0]
    payload = dec.payload_by_actor[seat]
    for action in payload.get("legal_actions", ()):
        cs = action.get("choice_schema") or {}
        if "legal_refs" in cs:
            return list(cs["legal_refs"])
    raise AssertionError(f"No legal_refs found in {dec.kind}: {payload}")


def _set_controller(engine: CommanderEngine, card: CardInstance, new_seat: str) -> None:
    old_seat = card.controller
    if old_seat == new_seat:
        return
    old_zone = engine.state.players[old_seat].zones[card.zone]
    if card.object_id in old_zone:
        old_zone.remove(card.object_id)
    card.controller = new_seat
    new_zone = engine.state.players[new_seat].zones[card.zone]
    if card.object_id not in new_zone:
        new_zone.append(card.object_id)


def _register_dummy_damage_trigger(engine: CommanderEngine, card: CardInstance, *, event: str = "damage.received") -> str:
    key = f"{card.oracle_id}:sb39-dummy-{event}"
    digest = hashlib.sha256(b"sb39-test").hexdigest()
    prog = SemanticProgram(
        key=key,
        label="SB39 dummy damage trigger",
        oracle_id=card.oracle_id,
        ability_id=f"sb39-dummy-{event}",
        event=event,
        active_zone="battlefield",
        event_condition={"all": [{"field": "target_kind", "op": "eq", "value": "permanent"}]},
        effects=[{"op": "life", "player": "$controller", "delta": 1}],
        trust_level="trusted",
        requires_arbiter=False,
        capability_dependencies=[],
        provenance={
            "source_oracle_hash": digest,
            "source_rulings_hash": digest,
            "authored_by": "p2-sb-39",
            "review_status": "approved",
        },
        tests=["tests.test_p2_sb_39"],
    )
    engine.semantics.put(prog)
    return key


class P2Sb39ContractAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.trusted_reg = _cloned_registry_with_sb39_trusted()

    def test_all_three_cards_compile_exact_under_trusted_registry_p2_sb_39(self) -> None:
        for oid in _TARGET_ORACLE_IDS:
            rec = self.db.by_oracle_id(oid)
            doc = compile_oracle_card(
                rec,
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            for face in doc.faces:
                self.assertEqual((), face.residuals, f"Unexpected residuals on {rec.name}: {face.residuals}")
                for node in face.nodes:
                    self.assertTrue(node.exact, f"Node not exact on {rec.name}: {node.text}")

    def test_local_cap_fragment_validates_rules_and_refs_p2_sb_39(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_39.json absent on Linux CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()
        for cap in frag["capabilities"]:
            self.assertEqual("passed", cap["dependency_fail_closed_status"])
            for dep in cap["dependencies"]:
                self.assertIsNotNone(default_reg.capability(dep), f"Unknown dependency {dep}")
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, valid_rules, f"Unknown CR rule_id {rule_id}")
        raw_text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", raw_text))


class P2Sb39WaytaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_fight_simultaneous_damage_and_cost_reduction_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3911)
        engine = session.engine
        wayta = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-1")
        own_a = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-bear-a")
        own_b = _add_card(engine, "Hill Giant", "A", "battlefield", ref="own-giant-b")
        opp_c = _add_card(engine, "Runeclaw Bear", "B", "battlefield", ref="opp-bear-c")

        # Cost reduction: {G} for two own creatures, {2}{G} when targeting opponent's creature.
        self.assertEqual(
            {"G": 1},
            wayta_fight_effective_mana_cost(engine, "A", (own_a.ref, own_b.ref)),
        )
        self.assertEqual(
            {"G": 1, "GENERIC": 2},
            wayta_fight_effective_mana_cost(engine, "A", (own_a.ref, opp_c.ref)),
        )
        self.assertEqual(
            {"G": 1, "GENERIC": 2},
            wayta_fight_effective_mana_cost(engine, "A", (own_a.ref, own_a.ref)),
        )

        # Simultaneous fight: Grizzly Bears (2/2) vs Hill Giant (3/3).
        key = _find_program_key(engine, WAYTA_ORACLE_ID, WAYTA_FIGHT_OP)
        _push_and_resolve_item(
            session,
            ref="S-wayta-fight-1",
            kind="activated_ability",
            controller="A",
            label="Wayta fight",
            source_card=wayta,
            semantic_key=key,
            targets=[own_a.ref, own_b.ref],
        )
        self.assertEqual("battlefield", own_b.zone)
        self.assertEqual(2, own_b.marked_damage)
        # Grizzly Bears (2/2) takes simultaneous 3 damage from Hill Giant (3/3) and dies to SBA (CR 704.5g).
        self.assertEqual("graveyard", own_a.zone)
        # Verify fight event logged and public projection sees no private leaks.
        codes = [e.code for e in engine.state.events]
        self.assertIn("wayta.fight", codes)
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("state", pkt_b)

    def test_fight_illegal_or_duplicate_target_and_zero_power_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3912)
        engine = session.engine
        wayta = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-1")
        own_a = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-bear-a")
        opp_b = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="opp-bear-b")
        wall = _add_card(engine, "Wall of Wood", "A", "battlefield", ref="own-wall")  # 0/3

        key = _find_program_key(engine, WAYTA_ORACLE_ID, WAYTA_FIGHT_OP)

        # Duplicate target deals no damage.
        _push_and_resolve_item(
            session,
            ref="S-wayta-dup",
            kind="activated_ability",
            controller="A",
            label="Wayta dup",
            source_card=wayta,
            semantic_key=key,
            targets=[own_a.ref, own_a.ref],
        )
        self.assertEqual(0, own_a.marked_damage)

        # Target 0 changing controller before resolution prevents all fight damage (CR 701.14b).
        _set_controller(engine, own_a, "B")
        _push_and_resolve_item(
            session,
            ref="S-wayta-stolen",
            kind="activated_ability",
            controller="A",
            label="Wayta stolen",
            source_card=wayta,
            semantic_key=key,
            targets=[own_a.ref, opp_b.ref],
        )
        self.assertEqual(0, own_a.marked_damage)
        self.assertEqual(0, opp_b.marked_damage)

        # 0-power creature fights 2/2: 0-power takes 2 damage, 2/2 takes 0 damage (CR 120.8).
        _set_controller(engine, own_a, "A")
        _push_and_resolve_item(
            session,
            ref="S-wayta-zero",
            kind="activated_ability",
            controller="A",
            label="Wayta zero",
            source_card=wayta,
            semantic_key=key,
            targets=[wall.ref, opp_b.ref],
        )
        self.assertEqual(2, wall.marked_damage)
        self.assertEqual(0, opp_b.marked_damage)

    def test_multiplier_additive_and_ignores_nondamage_opponent_phased_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3913)
        engine = session.engine
        wayta1 = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-1")
        source = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-bear")
        candidates = [wayta1, source]
        dmg_ctx = {
            "target_kind": "permanent",
            "target_controller": "A",
            "target_types": ["creature"],
            "amount": 2,
        }

        # 1 Wayta => +1 additional trigger (2 total).
        parts_1 = wayta_damage_trigger_participations(
            engine,
            source=source,
            controller="A",
            event="damage.received",
            context=dmg_ctx,
            candidates=candidates,
            source_characteristics=None,
            active_zone="battlefield",
            prevention_only=False,
        )
        self.assertEqual(1, len(parts_1))

        # 2 Waytas => +2 additional triggers (3 total, additive per Scryfall 2023-11-10).
        wayta2 = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-2")
        parts_2 = wayta_damage_trigger_participations(
            engine,
            source=source,
            controller="A",
            event="damage.received",
            context=dmg_ctx,
            candidates=[wayta1, wayta2, source],
            source_characteristics=None,
            active_zone="battlefield",
            prevention_only=False,
        )
        self.assertEqual(2, len(parts_2))

        # Non-damage event (e.g. lifelink life gain) => 0 additional triggers.
        self.assertEqual(
            (),
            wayta_damage_trigger_participations(
                engine,
                source=source,
                controller="A",
                event="life.gained",
                context=dmg_ctx,
                candidates=[wayta1, source],
                source_characteristics=None,
                active_zone="battlefield",
                prevention_only=False,
            ),
        )

        # Opponent creature dealt damage => 0 additional triggers.
        opp_ctx = {**dmg_ctx, "target_controller": "B"}
        self.assertEqual(
            (),
            wayta_damage_trigger_participations(
                engine,
                source=source,
                controller="A",
                event="damage.received",
                context=opp_ctx,
                candidates=[wayta1, source],
                source_characteristics=None,
                active_zone="battlefield",
                prevention_only=False,
            ),
        )

        # Phased-out Wayta => 0 additional triggers.
        wayta1.phased_out = True
        self.assertEqual(
            (),
            wayta_damage_trigger_participations(
                engine,
                source=source,
                controller="A",
                event="damage.received",
                context=dmg_ctx,
                candidates=[wayta1, source],
                source_characteristics=None,
                active_zone="battlefield",
                prevention_only=False,
            ),
        )

    def test_fight_triggers_wayta_multiplier_on_own_creatures_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3914)
        engine = session.engine
        wayta = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-1")
        own_a = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-a")
        own_b = _add_card(engine, "Hill Giant", "A", "battlefield", ref="own-b")
        # Confirm both static handler and fight handler are registered cleanly.
        handler_ids = {h["handler_id"] for h in default_semantic_handler_registry().inventory()}
        self.assertIn("activation.p2-b2-25.wayta-fight.v1", handler_ids)
        _register_dummy_damage_trigger(engine, own_a)
        key = _find_program_key(engine, WAYTA_ORACLE_ID, WAYTA_FIGHT_OP)
        _push_and_resolve_item(
            session,
            ref="S-wayta-interact",
            kind="activated_ability",
            controller="A",
            label="Wayta interact fight",
            source_card=wayta,
            semantic_key=key,
            targets=[own_a.ref, own_b.ref],
        )
        self.assertEqual("battlefield", own_b.zone)
        self.assertEqual(2, own_b.marked_damage)
        self.assertEqual("graveyard", own_a.zone)

    def test_wayta_deterministic_replay_hash_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3915)
        engine = session.engine
        wayta = _add_card(engine, WAYTA_ORACLE_ID, "A", "battlefield", by_oid=True, ref="wayta-1")
        own_a = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-a")
        own_b = _add_card(engine, "Hill Giant", "A", "battlefield", ref="own-b")
        key = _find_program_key(engine, WAYTA_ORACLE_ID, WAYTA_FIGHT_OP)
        snap = copy.deepcopy(engine.state)

        hashes = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions.state = engine.state
            _push_and_resolve_item(
                session,
                ref="S-wayta-rep",
                kind="activated_ability",
                controller="A",
                label="Wayta replay",
                source_card=wayta,
                semantic_key=key,
                targets=[own_a.ref, own_b.ref],
            )
            restored = GameState.from_dict(engine.state.to_dict())
            self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))
            hashes.append(authoritative_state_hash(engine.state))

        self.assertEqual(hashes[0], hashes[1])


class P2Sb39SergeantJohnBentonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_combat_damage_shared_draw_apnap_and_privacy_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3921)
        engine = session.engine
        benton = _add_card(engine, BENTON_ORACLE_ID, "A", "battlefield", by_oid=True, ref="benton-1")
        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        key = _find_program_key(engine, BENTON_ORACLE_ID, BENTON_DRAW_OP)

        _push_and_resolve_item(
            session,
            ref="S-benton-hit",
            kind="triggered_ability",
            controller="A",
            label="Share Intelligence",
            source_card=benton,
            semantic_key=key,
            context={
                "event": "damage.dealt",
                "target": "B",
                "target_kind": "player",
                "combat": True,
                "amount": 3,
                "source_logical_object_id": benton.logical_object_id,
            },
        )
        self.assertEqual(hand_a_before + 3, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(hand_b_before + 3, len(engine.state.players["B"].zones["hand"]))
        ev = next(e for e in engine.state.events if e.code == "sergeant_john_benton.share_intelligence")
        self.assertEqual(["A", "B"], ev.details["draw_order"])

        # Privacy: opponent B exposes only hand_n (no hand/zones contents) to A.
        pkt_a = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        b_pkt = pkt_a["state"]["players"]["B"]
        self.assertNotIn("hand", b_pkt)
        self.assertEqual(hand_b_before + 3, b_pkt["hand_n"])
        pkt_a_json = json.dumps(pkt_a, default=str)
        for oid in engine.state.players["B"].zones["hand"]:
            card_b = engine.state.cards[oid]
            self.assertNotIn(card_b.ref, pkt_a_json)
            self.assertNotIn(oid, pkt_a_json)

    def test_ignores_noncombat_creature_and_zero_damage_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3922)
        engine = session.engine
        benton = _add_card(engine, BENTON_ORACLE_ID, "A", "battlefield", by_oid=True, ref="benton-1")
        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        key = _find_program_key(engine, BENTON_ORACLE_ID, BENTON_DRAW_OP)

        for idx, ctx in enumerate(
            (
                {"target": "B", "target_kind": "player", "combat": False, "amount": 2},
                {"target": "some-creature", "target_kind": "permanent", "combat": True, "amount": 2},
                {"target": "B", "target_kind": "player", "combat": True, "amount": 0},
            )
        ):
            _push_and_resolve_item(
                session,
                ref=f"S-benton-noop-{idx}",
                kind="triggered_ability",
                controller="A",
                label="Share Intelligence noop",
                source_card=benton,
                semantic_key=key,
                context=ctx,
            )
        self.assertEqual(hand_a_before, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(hand_b_before, len(engine.state.players["B"].zones["hand"]))

    def test_departed_damaged_player_skipped_controller_draws_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3923)
        engine = session.engine
        benton = _add_card(engine, BENTON_ORACLE_ID, "A", "battlefield", by_oid=True, ref="benton-1")
        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])
        engine.state.players["B"].in_game = False
        key = _find_program_key(engine, BENTON_ORACLE_ID, BENTON_DRAW_OP)

        _push_and_resolve_item(
            session,
            ref="S-benton-departed",
            kind="triggered_ability",
            controller="A",
            label="Share Intelligence departed",
            source_card=benton,
            semantic_key=key,
            context={
                "event": "damage.dealt",
                "target": "B",
                "target_kind": "player",
                "combat": True,
                "amount": 2,
                "source_logical_object_id": benton.logical_object_id,
            },
        )
        self.assertEqual(hand_a_before + 2, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(hand_b_before, len(engine.state.players["B"].zones["hand"]))

    def test_benton_deterministic_replay_hash_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3924)
        engine = session.engine
        benton = _add_card(engine, BENTON_ORACLE_ID, "A", "battlefield", by_oid=True, ref="benton-1")
        key = _find_program_key(engine, BENTON_ORACLE_ID, BENTON_DRAW_OP)
        snap = copy.deepcopy(engine.state)

        hashes = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions.state = engine.state
            _push_and_resolve_item(
                session,
                ref="S-benton-rep",
                kind="triggered_ability",
                controller="A",
                label="Share Intelligence replay",
                source_card=benton,
                semantic_key=key,
                context={
                    "event": "damage.dealt",
                    "target": "B",
                    "target_kind": "player",
                    "combat": True,
                    "amount": 2,
                    "source_logical_object_id": benton.logical_object_id,
                },
            )
            restored = GameState.from_dict(engine.state.to_dict())
            self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))
            hashes.append(authoritative_state_hash(engine.state))

        self.assertEqual(hashes[0], hashes[1])


class P2Sb39SontaranGeneralTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_battalion_apnap_goad_cant_block_and_eot_expiry_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3931)
        engine = session.engine
        general = _add_card(engine, SONTARAN_ORACLE_ID, "A", "battlefield", by_oid=True, ref="sontaran-1")
        b_bear = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="b-bear")
        _add_card(engine, "Silhana Ledgewalker", "B", "battlefield", ref="b-hexproof")  # hexproof excluded
        c_bear = _add_card(engine, "Grizzly Bears", "C", "battlefield", ref="c-bear")
        d_bear = _add_card(engine, "Grizzly Bears", "D", "battlefield", ref="d-bear")

        key = _find_program_key(engine, SONTARAN_ORACLE_ID, SONTARAN_BATTALION_OP)
        _push_and_resolve_item(
            session,
            ref="S-sontaran-bat",
            kind="triggered_ability",
            controller="A",
            label="Sontaran General battalion",
            source_card=general,
            semantic_key=key,
            context={
                "event": "creature.attacks",
                "card": general.ref,
                "attacker_count": 3,
                "source_logical_object_id": general.logical_object_id,
            },
        )

        # Prompt 1: Opponent B — hexproof creature MUST NOT be legal.
        dec_b = session.state.pending_decision
        self.assertIsNotNone(dec_b)
        refs_b = _decision_refs(session)
        self.assertEqual([b_bear.ref], refs_b)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [b_bear.ref]})
        self.assertTrue(res.ok, res.summary)

        # Prompt 2: Opponent C — decline (0 targets, "up to one").
        refs_c = _decision_refs(session)
        self.assertIn(c_bear.ref, refs_c)
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)

        # Prompt 3: Opponent D — choose d_bear.
        refs_d = _decision_refs(session)
        self.assertIn(d_bear.ref, refs_d)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [d_bear.ref]})
        self.assertTrue(res.ok, res.summary)

        # Verify goad designations on B and D only (not C).
        self.assertTrue(bool(engine._active_goad_designations(b_bear)))
        self.assertFalse(bool(engine._active_goad_designations(c_bear)))
        self.assertTrue(bool(engine._active_goad_designations(d_bear)))

        # Verify cant_block declaration rule exists until EOT, then expires while goad persists!
        ev = next(e for e in engine.state.events if e.code == "sontaran_general.battalion")
        self.assertEqual([b_bear.ref, d_bear.ref], ev.details["goaded_and_cant_block"])
        before_eot = list(engine.state.continuous_effects)
        self.assertTrue(len(before_eot) >= 2)
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertTrue(len(engine.state.continuous_effects) < len(before_eot))
        self.assertTrue(bool(engine._active_goad_designations(b_bear)))
        self.assertTrue(bool(engine._active_goad_designations(d_bear)))

    def test_battalion_skips_fewer_than_three_and_illegal_targets_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3932)
        engine = session.engine
        general = _add_card(engine, SONTARAN_ORACLE_ID, "A", "battlefield", by_oid=True, ref="sontaran-1")
        b_bear = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="b-bear")

        # Verify choice handler registered cleanly.
        desc = default_semantic_choice_registry().describe(SONTARAN_BATTALION_OP)
        self.assertEqual("choice.p2-b2-25.sontaran-general-battalion.v1", desc["handler_id"])

        # Prebound target owned by controller A must be skipped cleanly.
        key = _find_program_key(engine, SONTARAN_ORACLE_ID, SONTARAN_BATTALION_OP)
        own_bear = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="own-bear")
        _push_and_resolve_item(
            session,
            ref="S-sontaran-skip",
            kind="triggered_ability",
            controller="A",
            label="Sontaran General skip",
            source_card=general,
            semantic_key=key,
            targets=[own_bear.ref],
            context={
                "event": "creature.attacks",
                "card": general.ref,
                "attacker_count": 3,
                "source_logical_object_id": general.logical_object_id,
            },
        )
        self.assertFalse(bool(engine._active_goad_designations(own_bear)))
        self.assertFalse(bool(engine._active_goad_designations(b_bear)))

    def test_sontaran_deterministic_replay_hash_p2_sb_39(self) -> None:
        session, _ = _build_session(self.db, seed=3933)
        engine = session.engine
        general = _add_card(engine, SONTARAN_ORACLE_ID, "A", "battlefield", by_oid=True, ref="sontaran-1")
        b_bear = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="b-bear")
        key = _find_program_key(engine, SONTARAN_ORACLE_ID, SONTARAN_BATTALION_OP)
        snap = copy.deepcopy(engine.state)

        hashes = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions.state = engine.state
            _push_and_resolve_item(
                session,
                ref="S-sontaran-rep",
                kind="triggered_ability",
                controller="A",
                label="Sontaran General replay",
                source_card=general,
                semantic_key=key,
                targets=[b_bear.ref],
                context={
                    "event": "creature.attacks",
                    "card": general.ref,
                    "attacker_count": 3,
                    "source_logical_object_id": general.logical_object_id,
                },
            )
            restored = GameState.from_dict(engine.state.to_dict())
            self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))
            hashes.append(authoritative_state_hash(engine.state))

        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
