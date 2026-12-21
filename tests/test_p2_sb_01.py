"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-01`` (3 cards from ``p2-w06``).

Covers:
1. Brimaz, King of Oreskos (49471b65-be9d-4ded-b2e5-dfc81b306b54)
   - Node 2: Whenever Brimaz blocks a creature, create a 1/1 white Cat Soldier creature token
     with vigilance that's blocking that creature (CR 509.1b / 509.3b / 509.4; Scryfall 2014-02-01).
2. Rampaging Yao Guai (d37e8f75-c7cb-4270-bb2f-0125e972ed15)
   - Node 2: When this creature enters, destroy any number of target artifacts and/or enchantments
     with total mana value X or less (CR 107.3 / 202.3e; Scryfall 2024-03-08).
3. Mirko, Obsessive Theorist (1692f19e-4906-4808-965f-5f0284004f55)
   - Node 2: At the beginning of your end step, you may return target creature card with power
     less than Mirko's from your graveyard to the battlefield with a finality counter on it
     (CR 122.1h / 608.2h; Scryfall 2024-02-02).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
import unittest
import uuid
from pathlib import Path

from tests.p2_engine_fixture import engine_fixture_database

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
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w06 import (
    BRIMAZ_BLOCK_CAPABILITY,
    BRIMAZ_BLOCK_OP,
    BRIMAZ_BLOCK_TEMPLATE_ID,
    BRIMAZ_NAME,
    BRIMAZ_ORACLE_ID,
    BRIMAZ_RUNTIME_DEPS,
    MIRKO_CAPABILITY,
    MIRKO_END_STEP_OP,
    MIRKO_LKI_POWER_CONTEXT,
    MIRKO_NAME,
    MIRKO_ORACLE_ID,
    MIRKO_RUNTIME_DEPS,
    MIRKO_TEMPLATE_ID,
    YAO_GUAI_CAPABILITY,
    YAO_GUAI_ETB_OP,
    YAO_GUAI_NAME,
    YAO_GUAI_ORACLE_ID,
    YAO_GUAI_RUNTIME_DEPS,
    YAO_GUAI_TEMPLATE_ID,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_01.json"

_TARGET_ORACLE_IDS = (BRIMAZ_ORACLE_ID, YAO_GUAI_ORACLE_ID, MIRKO_ORACLE_ID)


def _cloned_registry_with_sb01_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    existing_ids = {c["id"] for c in raw["capabilities"]}
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (BRIMAZ_BLOCK_CAPABILITY, list(BRIMAZ_RUNTIME_DEPS)),
        (YAO_GUAI_CAPABILITY, list(YAO_GUAI_RUNTIME_DEPS)),
        (MIRKO_CAPABILITY, list(MIRKO_RUNTIME_DEPS)),
    ):
        if cap_id in existing_ids:
            continue
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
        existing_ids.add(cap_id)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB01 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb01_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if prog.ability_id == "trigger:front:n3":
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    target_keys = {
        prog.key
        for oid in _TARGET_ORACLE_IDS
        for prog in sem.programs_for_oracle(oid)
        if prog.ability_id == "trigger:front:n3"
    }
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    # Complete opening mulligans / setup into turn 1 priority for A if pending.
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


def _attach_card(engine: CommanderEngine, record: CardRecord, seat: str, zone: str, *, ref: str | None = None) -> CardInstance:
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
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(engine: CommanderEngine, name_or_oid: str, seat: str = "A", zone: str = "battlefield", *, by_oid: bool = False) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone)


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
) -> CardInstance:
    import re
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    rec = CardRecord(
        oracle_id=f"synth-{name.lower().replace(' ', '-')}-{mv}",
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
    engine._p2_sb01_synth[rec.oracle_id] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone)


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


def _pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 40):
    for _ in range(max_steps):
        if not session.state.stack and not session.state.pending_trigger_batches:
            dec = session.state.pending_decision
            if dec is None or dec.kind != "semantic.choice":
                return None
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def _fixture_database(cls: type[unittest.TestCase]) -> CardDatabase:
    return engine_fixture_database(
        cls, "functional02-recovery-cards.json", "announced-target-cardinality-cards.json",
        "attached-cast-restriction-cards.json", "per-player-query-life-cards.json", "p2-sb01-support.json",
    )


class P2Sb01CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _fixture_database(cls)
        cls.default_reg = CapabilityRegistry(read_capability_registry_document(_REGISTRY_PATH))
        cls.trusted_reg = _cloned_registry_with_sb01_trusted()

    def test_native_rules_extension_and_fast_path_intact_p2_sb_01(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(Path(_quorune_rules_native.__file__).name.startswith("_quorune_rules_native") and Path(_quorune_rules_native.__file__).suffix.lower() in {".pyd", ".so"})
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)

    def test_handlers_and_choices_registered_p2_sb_01(self) -> None:
        hr = default_semantic_handler_registry()
        cr = default_semantic_choice_registry()
        self.assertIsNotNone(hr.describe(BRIMAZ_BLOCK_OP))
        self.assertIn(YAO_GUAI_ETB_OP, cr.operations)
        self.assertIn(MIRKO_END_STEP_OP, cr.operations)

    def test_cap_fragment_schema_and_tests_present_p2_sb_01(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-01")
        caps = {row["id"]: row for row in doc["capabilities"]}
        self.assertEqual(set(caps), {BRIMAZ_BLOCK_CAPABILITY, YAO_GUAI_CAPABILITY, MIRKO_CAPABILITY})
        for cap_id, row in caps.items():
            self.assertEqual(row["status"], "tested", msg=cap_id)
            self.assertEqual(row["blockers"], [], msg=cap_id)
            for bucket in ("positive_tests", "negative_tests", "interaction_tests", "multiplayer_tests", "privacy_tests", "replay_tests"):
                self.assertTrue(row[bucket], msg=f"{cap_id}.{bucket}")

    def test_compile_register_bind_all_three_cards_p2_sb_01(self) -> None:
        sreg = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sreg,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        expected = (
            (BRIMAZ_ORACLE_ID, BRIMAZ_NAME, BRIMAZ_BLOCK_TEMPLATE_ID, 2, "fixed-typed-effect-source-attacks-trigger-v1"),
            (YAO_GUAI_ORACLE_ID, YAO_GUAI_NAME, YAO_GUAI_TEMPLATE_ID, 2, "dynamic-self-entry-counter-v1"),
            (MIRKO_ORACLE_ID, MIRKO_NAME, MIRKO_TEMPLATE_ID, 2, "fixed-library-action-trigger-v1"),
        )
        for oid, name, tmpl, node_idx, sibling_tmpl in expected:
            with self.subTest(card=name):
                rec = self.db.by_oracle_id(oid)
                ir_default = compile_oracle_card(rec, capability_registry=self.default_reg, capability_profile="commander_review")
                node_default = ir_default.faces[0].nodes[node_idx]
                self.assertEqual(node_default.template_id, tmpl)
                self.assertTrue(node_default.lowerable)
                self.assertFalse(node_default.exact)
                self.assertTrue(node_default.residual_ids)
                self.assertEqual(ir_default.faces[0].nodes[1].template_id, sibling_tmpl)
                progs = sreg.programs_for_oracle(oid)
                self.assertEqual(len(progs), 3)
                n3 = next(p for p in progs if p.ability_id == "trigger:front:n3")
                binding = bind_semantic_program_runtime(n3, capability_registry=self.trusted_reg, profile="commander_review")
                if oid == BRIMAZ_ORACLE_ID:
                    self.assertEqual(binding["unregistered_legacy_operations"], [])
                    self.assertFalse(
                        any("undeclared_runtime_dependency" in b for b in binding["blockers"]),
                        binding["blockers"],
                    )


class P2Sb01BrimazEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _fixture_database(cls)

    def test_brimaz_block_creates_blocking_cat_soldier_token_without_refiring_block_trigger(self) -> None:
        from quorune.block_transition_engine_adapter import (
            EngineBlockTransitionQuery,
            _block_transition_trigger_items,
            commit_engine_block_declaration,
        )
        from quorune.block_transitions import build_block_transition
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        session, _ = _build_session(self.db, 2026122001)
        engine = session.engine
        brimaz = _add_card(engine, BRIMAZ_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        attacker = _add_card(engine, "Hill Giant", seat="B", zone="battlefield")
        # Hold an instant-speed response for B so auto-pass stops right after S1 resolves in declare_blockers.
        _add_card(engine, "Mountain", seat="B", zone="battlefield")
        _add_card(engine, "Lightning Bolt", seat="B", zone="hand")
        engine.state.active_player = "B"
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat.attackers_declared = True
        engine.state.combat.blockers_declared = True
        engine.state.combat.attackers[attacker.object_id] = "A"
        attacker.attacking = "A"

        commit_engine_block_declaration(engine, controller="A", chosen=[(brimaz, attacker)])
        event = build_block_transition(EngineBlockTransitionQuery(engine))
        items, _, _ = _block_transition_trigger_items(engine, event, put_blocking=False)
        self.assertEqual(len(items), 1)
        enqueue_trigger_batch(engine, items)
        begin_pending_trigger_batch(engine)
        self.assertEqual(len(engine.state.stack), 1)
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 1)
        tok = tokens[0]
        self.assertEqual(tok.printed_name, "Cat Soldier Token")
        self.assertEqual(tok.blocking, attacker.object_id)
        self.assertIn(tok.object_id, engine.state.combat.blockers[attacker.object_id])
        self.assertIn("Vigilance", engine._effective_card_data(tok)["keywords"])
        self.assertEqual(engine._numeric_stat(tok.object_id, "power"), 1)
        self.assertEqual(engine._numeric_stat(tok.object_id, "toughness"), 1)
        # Scryfall 2014-02-01 ruling: token entering blocking does NOT fire another "blocks" trigger.
        self.assertEqual(len(engine.state.stack), 0)
        self.assertEqual(len(engine.state.pending_trigger_batches), 0)
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_brimaz_blocking_multiple_attackers_creates_one_token_per_attacker(self) -> None:
        from quorune.block_transition_engine_adapter import (
            EngineBlockTransitionQuery,
            _block_transition_trigger_items,
            commit_engine_block_declaration,
        )
        from quorune.block_transitions import build_block_transition
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        session, _ = _build_session(self.db, 2026122002)
        engine = session.engine
        brimaz = _add_card(engine, BRIMAZ_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        a1 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")
        a2 = _add_card(engine, "Hill Giant", seat="B", zone="battlefield")
        # Hold an instant-speed response for B so auto-pass stops after each trigger resolves in declare_blockers.
        _add_card(engine, "Mountain", seat="B", zone="battlefield")
        _add_card(engine, "Lightning Bolt", seat="B", zone="hand")
        engine.state.active_player = "B"
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat.attackers_declared = True
        engine.state.combat.blockers_declared = True
        for att in (a1, a2):
            engine.state.combat.attackers[att.object_id] = "A"
            att.attacking = "A"

        commit_engine_block_declaration(engine, controller="A", chosen=[(brimaz, a1), (brimaz, a2)])
        event = build_block_transition(EngineBlockTransitionQuery(engine))
        items, _, _ = _block_transition_trigger_items(engine, event, put_blocking=False)
        # CR 509.3b / Scryfall 2014-02-01: triggers once per blocked creature.
        self.assertEqual(len(items), 2)
        engine.state.pending_decision = None
        enqueue_trigger_batch(engine, items)
        begin_pending_trigger_batch(engine)
        if session.state.pending_decision is not None and session.state.pending_decision.kind != "priority":
            order_dec = session.state.pending_decision
            refs = [entry["id"] for entry in order_dec.payload_by_actor["A"]["triggers"]]
            res = session.act(session.pending_principals()[0], {"action_id": "order", "order": refs})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(engine.state.stack), 2, (engine.state.pending_decision, engine.state.pending_trigger_batches))
        # Resolve both Brimaz triggers one by one while staying in combat.
        self.assertIsNone(_pass_until_choice_or_clear(session))

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 2)
        self.assertEqual({tok.blocking for tok in tokens}, {a1.object_id, a2.object_id})

    def test_brimaz_attacker_removed_before_resolution_still_creates_token(self) -> None:
        from quorune.block_transition_engine_adapter import (
            EngineBlockTransitionQuery,
            _block_transition_trigger_items,
            commit_engine_block_declaration,
        )
        from quorune.block_transitions import build_block_transition
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        session, _ = _build_session(self.db, 2026122003)
        engine = session.engine
        brimaz = _add_card(engine, BRIMAZ_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        attacker = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")
        engine.state.active_player = "B"
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat.attackers_declared = True
        engine.state.combat.blockers_declared = True
        engine.state.combat.attackers[attacker.object_id] = "A"
        attacker.attacking = "A"

        commit_engine_block_declaration(engine, controller="A", chosen=[(brimaz, attacker)])
        event = build_block_transition(EngineBlockTransitionQuery(engine))
        items, _, _ = _block_transition_trigger_items(engine, event, put_blocking=False)
        enqueue_trigger_batch(engine, items)
        begin_pending_trigger_batch(engine)

        engine.move_card(attacker.object_id, "graveyard", reason="removed")
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 1)
        self.assertIsNone(tokens[0].blocking)


class P2Sb01YaoGuaiEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _fixture_database(cls)

    def _enqueue_yao_guai_etb(self, engine: CommanderEngine, yao_guai, *, cast_x: int | None):
        from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        ctx = {
            "card": yao_guai.ref,
            "controller": yao_guai.controller,
            "source_logical_object_id": yao_guai.logical_object_id,
            "card_object_identity": yao_guai.logical_object_id,
        }
        if cast_x is not None:
            ctx[ENTRY_X_FIELD] = EntryXInformation(yao_guai.object_id, yao_guai.logical_object_id, cast_x).to_dict()
        engine._dispatch_semantic_event("permanent.enter", ctx, sources=(yao_guai,))
        if engine.state.pending_trigger_batches:
            begin_pending_trigger_batch(engine)

    def test_yao_guai_etb_destroys_up_to_x_total_mv_including_x_cost_and_token_and_indestructible(self) -> None:
        session, _ = _build_session(self.db, 2026122011)
        engine = session.engine
        yao = _add_card(engine, YAO_GUAI_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        sol_ring = _add_card(engine, "Sol Ring", seat="B", zone="battlefield")  # MV 1 Artifact
        x_art = _add_card(engine, "Astral Cornucopia", seat="B", zone="battlefield")  # {X}{X}{X} -> MV 0
        treasure_ref = engine.create_token("B", name="Treasure", quantity=1, characteristics={"type_line": "Token Artifact — Treasure"})[0]
        treasure_card = next(c for c in engine.state.cards.values() if c.ref == treasure_ref)
        darksteel = _add_card(engine, "Darksteel Citadel", seat="B", zone="battlefield")  # Indestructible Artifact Land (MV 0)
        bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")  # Creature (MV 2)

        self._enqueue_yao_guai_etb(engine, yao, cast_x=1)
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice", getattr(dec, "prompt", dec))
        legal = set(_legal_refs(session, "A"))
        self.assertIn(sol_ring.ref, legal)
        self.assertIn(x_art.ref, legal)
        self.assertIn(treasure_card.ref, legal)
        self.assertIn(darksteel.ref, legal)
        self.assertNotIn(bear.ref, legal)

        # Total MV = 1 (Sol Ring) + 0 ({X}{X}{X}) + 0 (Treasure) + 0 (Darksteel Citadel) = 1 <= X=1.
        res = session.act("pilot:A", {
            "action_id": "choose",
            "cards": [sol_ring.ref, x_art.ref, treasure_card.ref, darksteel.ref],
        })
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        self.assertEqual(engine.state.cards[sol_ring.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[x_art.object_id].zone, "graveyard")
        self.assertNotEqual(engine.state.cards[treasure_card.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[darksteel.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[bear.object_id].zone, "battlefield")

    def test_yao_guai_rejects_over_budget_duplicate_and_creature_targets(self) -> None:
        session, _ = _build_session(self.db, 2026122012)
        engine = session.engine
        yao = _add_card(engine, YAO_GUAI_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        a1 = _add_card(engine, "Arcane Signet", seat="B", zone="battlefield")  # MV 2 Artifact
        a2 = _add_card(engine, "Seal of Cleansing", seat="B", zone="battlefield")  # MV 2 Enchantment
        bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")  # Creature

        self._enqueue_yao_guai_etb(engine, yao, cast_x=3)
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        before = authoritative_state_hash(engine.state)
        for bad in ([a1.ref, a2.ref], [a1.ref, a1.ref], [bear.ref]):
            res = session.act("pilot:A", {"action_id": "choose", "cards": bad})
            self.assertFalse(res.ok, f"Should reject {bad}")
            self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_yao_guai_allows_zero_targets_and_noncast_entry_has_x_zero(self) -> None:
        session, _ = _build_session(self.db, 2026122013)
        engine = session.engine
        yao = _add_card(engine, YAO_GUAI_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        sol_ring = _add_card(engine, "Sol Ring", seat="B", zone="battlefield")  # MV 1
        darksteel = _add_card(engine, "Darksteel Citadel", seat="B", zone="battlefield")  # MV 0

        self._enqueue_yao_guai_etb(engine, yao, cast_x=None)
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        legal = set(_legal_refs(session, "A"))
        self.assertNotIn(sol_ring.ref, legal)
        self.assertIn(darksteel.ref, legal)

        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        self.assertEqual(engine.state.cards[sol_ring.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[darksteel.object_id].zone, "battlefield")


class P2Sb01MirkoEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _fixture_database(cls)

    def _trigger_mirko_end_step(self, engine: CommanderEngine, mirko):
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        engine.state.active_player = "A"
        engine.state.phase = "ending"
        engine.state.step = "end_step"
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "ending", "step": "end_step", "player": "A"},
            sources=(mirko,),
        )
        if engine.state.pending_trigger_batches:
            begin_pending_trigger_batch(engine)

    def test_mirko_end_step_reanimates_with_finality_counter_and_exiles_on_death(self) -> None:
        from quorune.effect_runtime.registry import dispatch_effect

        session, _ = _build_session(self.db, 2026122021)
        engine = session.engine
        mirko = _add_card(engine, MIRKO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        mirko.counters["+1/+1"] = 2  # power 3
        self.assertEqual(engine._numeric_stat(mirko.object_id, "power"), 3)

        small = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard")
        self._trigger_mirko_end_step(engine, mirko)
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice", session.state.stack[-1].context if session.state.stack else dec)
        self.assertEqual(_legal_refs(session, "A"), [small.ref])

        res = session.act("pilot:A", {"action_id": "choose", "cards": [small.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        returned = engine.state.cards[small.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertEqual(returned.counters.get("finality", 0), 1)

        # CR 122.1h / Scryfall 2024-02-02: if it would die (battlefield -> graveyard), exile it instead!
        dispatch_effect(engine, {"op": "destroy", "card": small.ref}, actor="B", operation="destroy", reason="lethal")
        self.assertEqual(engine.state.cards[small.object_id].zone, "exile")

    def test_mirko_excludes_equal_greater_power_and_opponent_gy_and_supports_decline(self) -> None:
        session, _ = _build_session(self.db, 2026122022)
        engine = session.engine
        mirko = _add_card(engine, MIRKO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        mirko.counters["+1/+1"] = 2  # power 3

        small = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard")  # 2/2
        equal = _add_card(engine, "Hill Giant", seat="A", zone="graveyard")  # 3/3
        big = _add_card(engine, "Rumbling Baloth", seat="A", zone="graveyard")  # 4/4
        opp = _add_card(engine, "Llanowar Elves", seat="B", zone="graveyard")  # 1/1 opponent GY

        self._trigger_mirko_end_step(engine, mirko)
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        legal = set(_legal_refs(session, "A"))
        self.assertEqual(legal, {small.ref})
        self.assertNotIn(equal.ref, legal)
        self.assertNotIn(big.ref, legal)
        self.assertNotIn(opp.ref, legal)

        before = authoritative_state_hash(engine.state)
        for bad in (equal.ref, big.ref, opp.ref):
            r = session.act("pilot:A", {"action_id": "choose", "cards": [bad]})
            self.assertFalse(r.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))

        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        self.assertEqual(engine.state.cards[small.object_id].zone, "graveyard")

    def test_mirko_uses_last_known_power_when_mirko_leaves_before_resolution(self) -> None:
        session, _ = _build_session(self.db, 2026122023)
        engine = session.engine
        mirko = _add_card(engine, MIRKO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        mirko.counters["+1/+1"] = 2  # power 3
        small = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard")

        self._trigger_mirko_end_step(engine, mirko)
        self.assertEqual(len(engine.state.stack), 1)
        self.assertEqual(engine.state.stack[-1].context.get(MIRKO_LKI_POWER_CONTEXT), 3)

        engine.move_card(mirko.object_id, "graveyard", reason="removed")
        engine._grant_priority(engine.state.active_player)
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        # Both Grizzly Bears (power 2) and departed Mirko (power 1) are strictly less than LKI power 3!
        self.assertEqual(set(_legal_refs(session, "A")), {small.ref, mirko.ref})
        res = session.act("pilot:A", {"action_id": "choose", "cards": [small.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        self.assertEqual(engine.state.cards[small.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[small.object_id].counters.get("finality", 0), 1)


if __name__ == "__main__":
    unittest.main()
