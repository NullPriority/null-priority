"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-06`` (top 3 from ``p2-b1-w05``).

Covers:
1. Shaun, Father of Synths (0bd11d6c-b707-4b37-b49c-a3274b2a5a81)
   - Node 0: Whenever you attack, you may create a tapped and attacking token copy of target
     attacking legendary creature you control other than Shaun (nonlegendary, +Artifact,
     +Creature, +Synth, independent defender, no attack triggers fired; Scryfall 2024-03-08).
   - Node 1: When Shaun leaves the battlefield, exile all Synth tokens you control (including
     tokens not created by Shaun, excluding nontoken Synths and opponents' Synth tokens).
2. The Motherlode, Excavator (5ae50388-7e36-4a83-a618-0148944c5099)
   - Node 0: When The Motherlode enters, choose target opponent; gain {E} equal to nonbasic
     lands that opponent controls at resolution (Scryfall 2024-03-08).
   - Node 1: Whenever The Motherlode attacks, you may pay {E}{E}{E}{E} once. When you do,
     reflexive trigger targets a nonbasic land defending player controls on stack; legal
     resolution destroys it and dynamically prevents non-flying creatures they control from
     blocking this turn; fizzling leaves energy paid and non-flyers able to block.
3. Admiral Brass, Unsinkable (4df179b4-7c6b-4e63-9d7d-62f4df377989)
   - Node 0: Mill four cards (already exact & lowerable).
   - Node 1: At the beginning of combat on your turn, optionally return target Pirate creature
     card from your graveyard with a finality counter, base P/T 4/4 (layer 7b), and haste EOT
     (CR 122.1h / 613.4b; Scryfall 2023-11-10).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
import unittest
import uuid
from pathlib import Path

import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional08-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None


_RECOVERY_DB_CACHE: CardDatabase | None = None


def _open_sb06_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH, _RECOVERY_DB_CACHE
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional08-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    if _RECOVERY_DB_CACHE is None:
        _RECOVERY_DB_CACHE = CardDatabase(_RECOVERY_DB_PATH)
        atexit.register(_RECOVERY_DB_CACHE.close)
    return _RECOVERY_DB_CACHE

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w05 import (
    ADMIRAL_BRASS_CAPABILITY,
    ADMIRAL_BRASS_NAME,
    ADMIRAL_BRASS_OP,
    ADMIRAL_BRASS_ORACLE_ID,
    ADMIRAL_BRASS_RUNTIME_DEPS,
    ADMIRAL_BRASS_TEMPLATE_ID,
    MOTHERLODE_ATTACK_CAPABILITY,
    MOTHERLODE_ATTACK_OP,
    MOTHERLODE_ATTACK_RUNTIME_DEPS,
    MOTHERLODE_ATTACK_TEMPLATE_ID,
    MOTHERLODE_ETB_CAPABILITY,
    MOTHERLODE_ETB_OP,
    MOTHERLODE_ETB_RUNTIME_DEPS,
    MOTHERLODE_ETB_TEMPLATE_ID,
    MOTHERLODE_NAME,
    MOTHERLODE_ORACLE_ID,
    MOTHERLODE_REFLEXIVE_RESOLVE_OP,
    MOTHERLODE_REFLEXIVE_TARGET_OP,
    P2_SB_06_ORACLE_IDS,
    SHAUN_ATTACK_CAPABILITY,
    SHAUN_ATTACK_DEST_OP,
    SHAUN_ATTACK_OP,
    SHAUN_ATTACK_RUNTIME_DEPS,
    SHAUN_ATTACK_TEMPLATE_ID,
    SHAUN_LTB_CAPABILITY,
    SHAUN_LTB_OP,
    SHAUN_LTB_RUNTIME_DEPS,
    SHAUN_LTB_TEMPLATE_ID,
    SHAUN_NAME,
    SHAUN_ORACLE_ID,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_06.json"


def _cloned_registry_with_sb06_trusted() -> CapabilityRegistry:
    # Start from the verified default registry so all existing trusted capabilities
    # (e.g. zone.mill.fixed for Admiral Brass's sibling node) stay verified-trusted.
    reg = copy.deepcopy(load_default_capability_registry())
    rows = reg._capabilities
    template = copy.deepcopy(rows["token.creation.fixed_attacking_definition"])
    for cap_id, deps in (
        (SHAUN_ATTACK_CAPABILITY, list(SHAUN_ATTACK_RUNTIME_DEPS)),
        (SHAUN_LTB_CAPABILITY, list(SHAUN_LTB_RUNTIME_DEPS)),
        (MOTHERLODE_ETB_CAPABILITY, list(MOTHERLODE_ETB_RUNTIME_DEPS)),
        (MOTHERLODE_ATTACK_CAPABILITY, list(MOTHERLODE_ATTACK_RUNTIME_DEPS)),
        (ADMIRAL_BRASS_CAPABILITY, list(ADMIRAL_BRASS_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        rows[cap_id] = row
    return reg


def _target_ability_ids(oid: str) -> set[str]:
    if oid in (SHAUN_ORACLE_ID, MOTHERLODE_ORACLE_ID):
        return {"trigger:front:n1", "trigger:front:n2"}
    if oid == ADMIRAL_BRASS_ORACLE_ID:
        return {"trigger:front:n2"}
    return set()


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB06 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb06_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in P2_SB_06_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    target_keys: set[str] = set()
    for oid in P2_SB_06_ORACLE_IDS:
        want = _target_ability_ids(oid)
        for prog in list(sem.programs_for_oracle(oid)):
            if prog.ability_id in want:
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
    engine._p2_sb06_synth = {}  # type: ignore[attr-defined]
    synth_map = engine._p2_sb06_synth  # type: ignore[attr-defined]

    class _SynthCardDbProxy:
        def __init__(self, inner: CardDatabase, extra: dict[str, CardRecord]) -> None:
            self._inner = inner
            self._extra = extra

        def by_oracle_id(self, oracle_id: str) -> CardRecord:
            rec = self._extra.get(oracle_id)
            if rec is not None:
                return rec
            return self._inner.by_oracle_id(oracle_id)

        def require_oracle_id(self, oracle_id: str) -> None:
            if oracle_id in self._extra:
                return None
            return self._inner.require_oracle_id(oracle_id)

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    engine.card_db = _SynthCardDbProxy(engine.card_db, synth_map)  # type: ignore[assignment]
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
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    object_id = uuid.uuid4().hex
    card_ref = ref or f"{seat}-{record.name.lower().replace(' ', '-').replace(',', '')}-{object_id[:6]}"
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
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    is_token: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, is_token=is_token)


def _add_synthetic(
    engine: CommanderEngine,
    seat: str,
    zone: str,
    *,
    name: str,
    type_line: str = "Creature — Bear",
    mana_cost: str = "{1}",
    power: str | None = "2",
    toughness: str | None = "2",
    keywords: tuple[str, ...] = (),
    is_token: bool = False,
) -> CardInstance:
    import re
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    rec = CardRecord(
        oracle_id=f"synth-{name.lower().replace(' ', '-').replace(',', '')}-{uuid.uuid4().hex[:6]}",
        name=name,
        mana_cost=mana_cost,
        mana_value=float(mv),
        type_line=type_line,
        oracle_text="",
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2024-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )
    engine._p2_sb06_synth[rec.oracle_id] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone, is_token=is_token)


def _legal_refs(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def _legal_values(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_values"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_values"])
    if "choice" in payload and "legal_values" in payload["choice"]:
        return list(payload["choice"]["legal_values"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def _pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 40):
    from quorune.trigger_processing import begin_pending_trigger_batch

    for _ in range(max_steps):
        if not session.state.stack and session.state.pending_trigger_batches:
            begin_pending_trigger_batch(session.engine)
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack and not session.state.pending_trigger_batches:
            return None
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def _drive_attack_declaration(engine: CommanderEngine, controller: str, assignments: list[tuple[str, str]]):
    from quorune.attack_transition_engine_adapter import (
        attack_transition_stack_items,
        commit_engine_attack_declaration,
    )
    from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

    # Enter combat / declare_attackers so CR 508.4 attacking-token entry attaches cleanly.
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"
    chosen = []
    for attacker_obj_id, recipient_ref in assignments:
        attacker_card = engine.state.cards[attacker_obj_id]
        recipient_card = next((c for c in engine.state.cards.values() if c.ref == recipient_ref), None)
        if recipient_card is None:
            details = {
                "target": recipient_ref,
                "kind": "player",
                "defending_player": recipient_ref,
            }
        else:
            ctypes = engine._effective_type_parts(recipient_card)[0]
            kind = "planeswalker" if "planeswalker" in ctypes else "battle"
            defending = recipient_card.battle_protector if kind == "battle" else recipient_card.controller
            details = {
                "target": recipient_card.object_id,
                "kind": kind,
                "defending_player": str(defending or recipient_card.controller),
                "logical_object_id": recipient_card.logical_object_id,
            }
        chosen.append((attacker_card, details))
    commit_engine_attack_declaration(engine, controller=controller, chosen=tuple(chosen))
    items = attack_transition_stack_items(engine)
    if items:
        enqueue_trigger_batch(engine, list(items))
        begin_pending_trigger_batch(engine)
    return items


class P2Sb06CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_sb06_db()
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb06_trusted()

    def test_native_rules_extension_and_fast_path_intact_p2_sb_06(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(Path(_quorune_rules_native.__file__).name.startswith("_quorune_rules_native") and Path(_quorune_rules_native.__file__).suffix.lower() in {".pyd", ".so"})
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)

    def test_handlers_and_choices_registered_p2_sb_06(self) -> None:
        hr = default_semantic_handler_registry()
        cr = default_semantic_choice_registry()
        self.assertIsNotNone(hr.describe(SHAUN_LTB_OP))
        self.assertIsNotNone(hr.describe(MOTHERLODE_REFLEXIVE_RESOLVE_OP))
        for op in (
            SHAUN_ATTACK_OP,
            SHAUN_ATTACK_DEST_OP,
            MOTHERLODE_ETB_OP,
            MOTHERLODE_ATTACK_OP,
            MOTHERLODE_REFLEXIVE_TARGET_OP,
            ADMIRAL_BRASS_OP,
        ):
            self.assertIn(op, cr.operations)

    def test_cap_fragment_schema_and_tests_present_p2_sb_06(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-06")
        caps = {row["id"]: row for row in doc["capabilities"]}
        self.assertEqual(
            set(caps),
            {
                SHAUN_ATTACK_CAPABILITY,
                SHAUN_LTB_CAPABILITY,
                MOTHERLODE_ETB_CAPABILITY,
                MOTHERLODE_ATTACK_CAPABILITY,
                ADMIRAL_BRASS_CAPABILITY,
            },
        )
        for cap_id, row in caps.items():
            self.assertEqual(row["status"], "tested", msg=cap_id)
            self.assertEqual(row["blockers"], [], msg=cap_id)
            for bucket in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(row[bucket], msg=f"{cap_id}.{bucket}")

    def test_compile_register_bind_all_three_cards_p2_sb_06(self) -> None:
        sreg = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in P2_SB_06_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sreg,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        expected = (
            (SHAUN_ORACLE_ID, SHAUN_NAME, [SHAUN_ATTACK_TEMPLATE_ID, SHAUN_LTB_TEMPLATE_ID]),
            (MOTHERLODE_ORACLE_ID, MOTHERLODE_NAME, [MOTHERLODE_ETB_TEMPLATE_ID, MOTHERLODE_ATTACK_TEMPLATE_ID]),
            (ADMIRAL_BRASS_ORACLE_ID, ADMIRAL_BRASS_NAME, ["mill-fixed-controller-v1", ADMIRAL_BRASS_TEMPLATE_ID]),
        )
        for oid, name, tmpls in expected:
            with self.subTest(card=name):
                rec = self.db.by_oracle_id(oid)
                ir = compile_oracle_card(rec, capability_registry=self.default_reg, capability_profile="commander_review")
                self.assertEqual([n.template_id for n in ir.faces[0].nodes], tmpls)
                for node in ir.faces[0].nodes:
                    self.assertTrue(node.lowerable)
                    self.assertTrue(node.exact, msg=(name, node.residual_ids))
                    self.assertEqual(node.residual_ids, ())
                fail_closed_ir = compile_oracle_card(rec, capability_registry=None, capability_profile="commander_review")
                self.assertFalse(all(n.exact for n in fail_closed_ir.faces[0].nodes))
                progs = sreg.programs_for_oracle(oid)
                self.assertEqual(len(progs), 2)
                for prog in progs:
                    binding = bind_semantic_program_runtime(
                        prog, capability_registry=self.trusted_reg, profile="commander_review"
                    )
                    self.assertFalse(
                        any("undeclared_runtime_dependency" in b for b in binding["blockers"]),
                        binding["blockers"],
                    )
                if oid == SHAUN_ORACLE_ID:
                    ltb_prog = next(p for p in progs if p.ability_id == "trigger:front:n2")
                    ltb_binding = bind_semantic_program_runtime(
                        ltb_prog, capability_registry=self.trusted_reg, profile="commander_review"
                    )
                    self.assertEqual(ltb_binding["unregistered_legacy_operations"], [])


class P2Sb06ShaunEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_sb06_db()

    def test_shaun_attack_creates_nonlegendary_synth_copy_with_independent_defender(self) -> None:
        session, _ = _build_session(self.db, 2026122061)
        engine = session.engine
        shaun = _add_card(engine, SHAUN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        leg = _add_synthetic(
            engine,
            "A",
            "battlefield",
            name="Legendary Test Hero",
            type_line="Legendary Creature — Human Warrior",
            mana_cost="{2}{R}",
            power="3",
            toughness="3",
        )
        leg.counters["+1/+1"] = 2  # Non-copiable!
        nonleg = _add_synthetic(
            engine,
            "A",
            "battlefield",
            name="Bear Cub",
            type_line="Creature — Bear",
            power="2",
            toughness="2",
        )
        # Declare all 3 attacking B: Shaun must trigger EXACTLY ONCE (CR 508.3c).
        items = _drive_attack_declaration(
            engine,
            "A",
            [(shaun.object_id, "B"), (leg.object_id, "B"), (nonleg.object_id, "B")],
        )
        shaun_items = [it for it in items if it.source_object_id == shaun.object_id]
        self.assertEqual(len(shaun_items), 1)

        # Resolve Shaun trigger -> target selection choice.
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        legal = _legal_refs(session, "A")
        self.assertIn(leg.ref, legal)
        self.assertNotIn(shaun.ref, legal)
        self.assertNotIn(nonleg.ref, legal)

        # Select leg -> independent defender choice (choose C while Shaun attacks B!).
        res = session.act("pilot:A", {"action_id": "choose", "cards": [leg.ref]})
        self.assertTrue(res.ok, res.summary)
        dec2 = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec2)
        defenders = _legal_values(session, "A")
        self.assertIn("B", defenders)
        self.assertIn("C", defenders)
        self.assertIn("D", defenders)
        self.assertNotIn("A", defenders)

        from unittest.mock import patch
        from quorune import token_creation as _tc
        from quorune.combat_relationship_state import current_attacker

        before_tokens = {c.object_id for c in engine.state.cards.values() if c.is_token}
        captured_combat: dict[str, object] = {}
        orig_create_tokens = _tc.create_tokens

        def _spy_create_tokens(host, *args, **kwargs):
            created = orig_create_tokens(host, *args, **kwargs)
            if created:
                tok_obj = next(c for c in host.state.cards.values() if c.ref == created[0])
                captured_combat["is_attacker"] = current_attacker(host.state.combat, tok_obj)
                captured_combat["tok_target"] = host.state.combat.attackers.get(tok_obj.object_id)
                captured_combat["shaun_target"] = host.state.combat.attackers.get(shaun.object_id)
                captured_combat["leg_target"] = host.state.combat.attackers.get(leg.object_id)
                captured_combat["tok_attacking_field"] = tok_obj.attacking
                captured_combat["tok_tapped"] = tok_obj.tapped
            return created

        with patch.object(_tc, "create_tokens", side_effect=_spy_create_tokens):
            res2 = session.act("pilot:A", {"action_id": "choose", "defender": "C"})
            self.assertTrue(res2.ok, res2.summary)
            _pass_until_choice_or_clear(session)

        after_tokens = [c for c in engine.state.cards.values() if c.is_token and c.object_id not in before_tokens]
        self.assertEqual(len(after_tokens), 1)
        tok = after_tokens[0]
        self.assertTrue(captured_combat.get("tok_tapped"))
        self.assertEqual(tok.controller, "A")
        self.assertEqual(tok.counters.get("+1/+1", 0), 0)  # Counters are NOT copied (CR 707.2).
        card_types, subtypes, supertypes = engine._effective_type_parts(tok)
        self.assertNotIn("legendary", supertypes)
        self.assertIn("artifact", card_types)
        self.assertIn("creature", card_types)
        self.assertIn("synth", subtypes)
        # Token entered combat attacking C independently of Shaun and leg attacking B!
        self.assertTrue(captured_combat.get("is_attacker"), captured_combat)
        self.assertEqual(captured_combat.get("tok_target"), "C")
        self.assertEqual(captured_combat.get("tok_attacking_field"), "C")
        self.assertEqual(captured_combat.get("shaun_target"), "B")
        self.assertEqual(captured_combat.get("leg_target"), "B")
        # Deterministic replay hash + hidden-info projection sanity.
        h1 = authoritative_state_hash(session.state)
        h2 = authoritative_state_hash(session.state)
        self.assertEqual(h1, h2)
        session.projector.state = session.engine.state
        proj_b = session.projector.packet("pilot:B", session._cursor("pilot:B"))
        self.assertIsInstance(proj_b, dict)

    def test_shaun_excludes_self_and_nonlegendary_and_supports_decline(self) -> None:
        session, _ = _build_session(self.db, 2026122062)
        engine = session.engine
        shaun = _add_card(engine, SHAUN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        leg = _add_synthetic(
            engine,
            "A",
            "battlefield",
            name="Legendary Ally",
            type_line="Legendary Creature — Elf",
            power="2",
            toughness="2",
        )
        _drive_attack_declaration(engine, "A", [(shaun.object_id, "B"), (leg.object_id, "B")])
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        _pass_until_choice_or_clear(session)
        self.assertEqual([c for c in engine.state.cards.values() if c.is_token], [])

    def test_shaun_ltb_exiles_all_controlled_synth_tokens_only(self) -> None:
        from quorune.semantic_runtime.intents import ZoneMoveIntent
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        session, _ = _build_session(self.db, 2026122063)
        engine = session.engine
        shaun = _add_card(engine, SHAUN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        own_synth_tok = _add_synthetic(
            engine,
            "A",
            "battlefield",
            name="Other Synth Token",
            type_line="Artifact Creature — Synth",
            is_token=True,
        )
        own_synth_nontoken = _add_synthetic(
            engine,
            "A",
            "battlefield",
            name="Real Synth Creature",
            type_line="Artifact Creature — Synth",
            is_token=False,
        )
        opp_synth_tok = _add_synthetic(
            engine,
            "B",
            "battlefield",
            name="Opponent Synth Token",
            type_line="Artifact Creature — Synth",
            is_token=True,
        )
        # Move Shaun off the battlefield -> fires permanent.leave.self trigger.
        engine.move_object_intent(
            ZoneMoveIntent(
                actor="A",
                object_ref=shaun.ref,
                expected_zones=("battlefield",),
                destination="graveyard",
                reason="test LTB",
                expected_zone_change_counter=shaun.zone_change_counter,
            )
        )
        # Ensure LTB trigger resolves.
        _pass_until_choice_or_clear(session)
        # Token was exiled and then ceased to exist per CR 704.5d SBA.
        self.assertEqual(own_synth_tok.zone, "outside")
        self.assertTrue(
            any(
                ev.code == "zone.move"
                and ev.details.get("object") == own_synth_tok.ref
                and ev.details.get("to") == "exile"
                for ev in engine.state.events
            ),
            "Expected zone.move to exile event for own Synth token",
        )
        self.assertEqual(own_synth_nontoken.zone, "battlefield")
        self.assertEqual(opp_synth_tok.zone, "battlefield")


class P2Sb06MotherlodeEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_sb06_db()

    def test_motherlode_etb_counts_target_opponent_nonbasic_lands_at_resolution(self) -> None:
        from quorune.semantic_runtime.intents import ZoneMoveIntent

        session, _ = _build_session(self.db, 2026122064)
        engine = session.engine
        _add_synthetic(engine, "B", "battlefield", name="Basic Island", type_line="Basic Land — Island", mana_cost="")
        _add_synthetic(engine, "B", "battlefield", name="Nonbasic A", type_line="Land", mana_cost="")
        _add_synthetic(engine, "B", "battlefield", name="Nonbasic B", type_line="Land — Mountain Forest", mana_cost="")
        _add_synthetic(engine, "C", "battlefield", name="Nonbasic C", type_line="Land", mana_cost="")
        motherlode = _add_card(engine, MOTHERLODE_ORACLE_ID, seat="A", zone="hand", by_oid=True)
        engine.move_object_intent(
            ZoneMoveIntent(
                actor="A",
                object_ref=motherlode.ref,
                expected_zones=("hand",),
                destination="battlefield",
                reason="test ETB",
                new_controller="A",
                expected_zone_change_counter=motherlode.zone_change_counter,
            )
        )
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        opps = _legal_values(session, "A")
        self.assertIn("B", opps)
        self.assertIn("C", opps)
        self.assertNotIn("A", opps)
        # Add another nonbasic land for B before resolution completes (checked AT resolution!).
        _add_synthetic(engine, "B", "battlefield", name="Nonbasic Late", type_line="Land", mana_cost="")
        res = session.act("pilot:A", {"action_id": "choose", "player": "B"})
        self.assertTrue(res.ok, res.summary)
        _pass_until_choice_or_clear(session)
        self.assertEqual(engine.state.players["A"].energy, 3)

    def test_motherlode_attack_reflexive_pays_once_destroys_land_and_blocks_nonflyers(self) -> None:
        from quorune.declaration_restriction_evaluation import evaluate_declaration_restrictions

        session, _ = _build_session(self.db, 2026122065)
        engine = session.engine
        motherlode = _add_card(engine, MOTHERLODE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        engine.state.players["A"].energy = 8  # Enough for 2x cost, must only pay once!
        nonbasic = _add_synthetic(engine, "B", "battlefield", name="Command Tower Test", type_line="Land", mana_cost="")
        basic = _add_synthetic(engine, "B", "battlefield", name="Basic Plains Test", type_line="Basic Land — Plains", mana_cost="")
        nonflyer = _add_synthetic(engine, "B", "battlefield", name="Ground Bear", type_line="Creature — Bear", power="2", toughness="2")
        flyer = _add_synthetic(engine, "B", "battlefield", name="Sky Bird", type_line="Creature — Bird", power="1", toughness="1", keywords=("Flying",))
        other_nonflyer = _add_synthetic(engine, "C", "battlefield", name="Seat C Bear", type_line="Creature — Bear", power="2", toughness="2")

        _drive_attack_declaration(engine, "A", [(motherlode.object_id, "B")])
        # Step 1: optional payment prompt.
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(_legal_values(session, "A"), ["pay", "decline"])
        res = session.act("pilot:A", {"action_id": "choose", "choice": "pay"})
        self.assertTrue(res.ok, res.summary)

        # Step 2: target nonbasic land prompt (excludes basic land!).
        dec2 = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec2)
        legal_lands = _legal_refs(session, "A")
        self.assertIn(nonbasic.ref, legal_lands)
        self.assertNotIn(basic.ref, legal_lands)
        res2 = session.act("pilot:A", {"action_id": "choose", "cards": [nonbasic.ref]})
        self.assertTrue(res2.ok, res2.summary)

        # Reflexive trigger (CR 603.12) was placed on the stack and resolved separately after the parent trigger.
        self.assertTrue(
            any(ev.code == "stack.trigger" and ev.details.get("event") == "trigger.reflexive" for ev in engine.state.events),
            "Expected real CR 603.12 reflexive trigger stack.trigger event",
        )
        self.assertEqual(engine.state.players["A"].energy, 4)  # Single payment of 4!

        # Resolve reflexive trigger.
        _pass_until_choice_or_clear(session)
        self.assertEqual(nonbasic.zone, "graveyard")
        self.assertEqual(basic.zone, "battlefield")

        # Check live block restriction: B's non-flyer cannot block, B's flyer CAN, C's non-flyer CAN.
        late_nonflyer = _add_synthetic(engine, "B", "battlefield", name="Late Bear", type_line="Creature — Bear", power="2", toughness="2")
        domains = {
            nonflyer.ref: (motherlode.ref,),
            late_nonflyer.ref: (motherlode.ref,),
            flyer.ref: (motherlode.ref,),
            other_nonflyer.ref: (motherlode.ref,),
        }
        remaining, _constraints, _ = evaluate_declaration_restrictions(engine, "block", domains)
        self.assertNotIn(nonflyer.ref, remaining)
        self.assertNotIn(late_nonflyer.ref, remaining)  # Entered later, still blocked!
        self.assertIn(flyer.ref, remaining)
        self.assertIn(other_nonflyer.ref, remaining)

    def test_motherlode_reflexive_fizzles_leaving_energy_paid_and_nonflyers_able_to_block(self) -> None:
        from unittest.mock import patch
        from quorune.declaration_restriction_evaluation import evaluate_declaration_restrictions
        from quorune.semantic_runtime.intents import ZoneMoveIntent
        from quorune import trigger_processing as _tp

        session, _ = _build_session(self.db, 2026122066)
        engine = session.engine
        motherlode = _add_card(engine, MOTHERLODE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        engine.state.players["A"].energy = 5
        nonbasic = _add_synthetic(engine, "B", "battlefield", name="Vanishing Land", type_line="Land", mana_cost="")
        nonflyer = _add_synthetic(engine, "B", "battlefield", name="Ground Guard", type_line="Creature — Soldier", power="2", toughness="2")

        _drive_attack_declaration(engine, "A", [(motherlode.object_id, "B")])
        _pass_until_choice_or_clear(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "choice": "pay"}).ok)
        _pass_until_choice_or_clear(session)

        # Simulate B bouncing the targeted nonbasic land in response to the reflexive trigger on stack.
        orig_enqueue = _tp.enqueue_trigger_batch
        bounced = {"done": False}

        def _enqueue_then_bounce(host, items, *args, **kwargs):
            res = orig_enqueue(host, items, *args, **kwargs)
            if not bounced["done"] and any(it.context.get("event") == "trigger.reflexive" for it in items):
                bounced["done"] = True
                if nonbasic.zone == "battlefield":
                    host.move_object_intent(
                        ZoneMoveIntent(
                            actor="B",
                            object_ref=nonbasic.ref,
                            expected_zones=("battlefield",),
                            destination="hand",
                            reason="bounce response",
                            expected_zone_change_counter=nonbasic.zone_change_counter,
                        )
                    )
            return res

        with patch.object(_tp, "enqueue_trigger_batch", side_effect=_enqueue_then_bounce):
            self.assertTrue(session.act("pilot:A", {"action_id": "choose", "cards": [nonbasic.ref]}).ok)
            _pass_until_choice_or_clear(session)

        self.assertTrue(bounced["done"])
        self.assertEqual(nonbasic.zone, "hand")
        # Energy stays paid; non-flyer CAN still block (Scryfall 2024-03-08 ruling)!
        self.assertEqual(engine.state.players["A"].energy, 1)
        remaining, _constraints, _ = evaluate_declaration_restrictions(engine, "block", {nonflyer.ref: (motherlode.ref,)})
        self.assertIn(nonflyer.ref, remaining)


class P2Sb06AdmiralBrassEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_sb06_db()

    def test_admiral_brass_reanimates_pirate_with_finality_base_4_4_and_haste(self) -> None:
        from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
        from quorune.continuous_effect_state import (
            ResolutionContinuousComponent,
            ResolutionEffectSource,
            create_resolution_continuous_effect_components,
        )
        from quorune.destruction import destroy_permanent_refs
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        session, _ = _build_session(self.db, 2026122067)
        engine = session.engine
        brass = _add_card(engine, ADMIRAL_BRASS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        pirate = _add_synthetic(
            engine,
            "A",
            "graveyard",
            name="Deckhand Pirate",
            type_line="Creature — Human Pirate",
            power="1",
            toughness="1",
        )
        # Fire beginning of combat step trigger for A.
        items = engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "A"},
            sources=tuple(engine._semantic_event_sources(zones={"battlefield"})),
        )
        self.assertTrue(items)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertIn(pirate.ref, _legal_refs(session, "A"))

        res = session.act("pilot:A", {"action_id": "choose", "cards": [pirate.ref]})
        self.assertTrue(res.ok, res.summary)
        _pass_until_choice_or_clear(session)

        self.assertEqual(pirate.zone, "battlefield")
        self.assertEqual(pirate.counters.get("finality", 0), 1)
        self.assertEqual(engine._numeric_stat(pirate.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(pirate.object_id, "toughness"), 4)
        self.assertIn("haste", {k.casefold() for k in engine._combat_keywords(pirate)})

        # +1/+1 counter still modifies the base 4/4 -> 5/5 (Scryfall 2023-11-10 ruling).
        pirate.counters["+1/+1"] = 1
        self.assertEqual(engine._numeric_stat(pirate.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(pirate.object_id, "toughness"), 5)

        # Finality counter exiles it instead of dying (CR 122.1h).
        destroy_permanent_refs(engine, (pirate.ref,), actor="B", reason="test finality")
        self.assertEqual(pirate.zone, "exile")

    def test_admiral_brass_excludes_non_pirates_and_opponent_gy_and_supports_decline(self) -> None:
        session, _ = _build_session(self.db, 2026122068)
        engine = session.engine
        _add_card(engine, ADMIRAL_BRASS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        pirate = _add_synthetic(
            engine,
            "A",
            "graveyard",
            name="Own Pirate",
            type_line="Creature — Pirate",
            power="2",
            toughness="1",
        )
        non_pirate = _add_synthetic(
            engine,
            "A",
            "graveyard",
            name="Own Goblin",
            type_line="Creature — Goblin",
            power="1",
            toughness="1",
        )
        opp_pirate = _add_synthetic(
            engine,
            "B",
            "graveyard",
            name="Opponent Pirate",
            type_line="Creature — Pirate",
            power="2",
            toughness="2",
        )
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "A"},
            sources=tuple(engine._semantic_event_sources(zones={"battlefield"})),
        )
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        legal = _legal_refs(session, "A")
        self.assertIn(pirate.ref, legal)
        self.assertNotIn(non_pirate.ref, legal)
        self.assertNotIn(opp_pirate.ref, legal)
        # Decline leaves Pirate in graveyard.
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        _pass_until_choice_or_clear(session)
        self.assertEqual(pirate.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
