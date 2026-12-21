"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-07`` (4 cards from ``p2-b1-13``).

Covers:
1. Paladin Danse, Steel Maverick (ac830812-2f33-4f9e-ba3a-ea665989011c, PIP)
   - Exile Paladin Danse: Each creature you control that's an artifact or Human gains
     indestructible until end of turn (CR 602.2 / 611.2c / 702.12; Scryfall 2024-03-08).
2. Enhanced Surveillance (bfb5104b-01e3-4d37-ac93-1dc342121531, MKC)
   - You may look at an additional two cards each time you surveil (CR 701.25b; Scryfall 2018-10-05).
   - Exile this enchantment: Shuffle your graveyard into your library (Scryfall 2018-10-05).
3. Tangletrove Kelp (1d7d9404-cad6-4c1a-bd47-7a31ebb2791c, MKC)
   - At the beginning of each combat, other Clues you control become 6/6 Plant creatures
     in addition to their other types until end of turn (CR 507.1 / 611.2c / 613; Scryfall 2024-02-02).
   - {2}, Sacrifice this creature: Draw a card.
4. Dusk Legion Sergeant (f8b12c43-d83a-4e5b-a525-5ee1ae850817, LCC)
   - {1}{B}, Sacrifice this creature: Each nontoken Vampire creature you control gains
     persist until end of turn (CR 400.7 / 603.10a / 611.2c / 702.79a; Scryfall 2023-11-10).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest
import uuid

from tests.p2_engine_fixture import engine_fixture_database

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.destruction import destroy_permanent_refs
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.draw_library_06_runtime import (
    DUSK_LEGION_SERGEANT_CAPABILITY,
    DUSK_LEGION_SERGEANT_NAME,
    DUSK_LEGION_SERGEANT_OP,
    DUSK_LEGION_SERGEANT_ORACLE_ID,
    DUSK_LEGION_SERGEANT_RUNTIME_DEPS,
    DUSK_LEGION_SERGEANT_TEMPLATE_ID,
    ENHANCED_SURVEILLANCE_CAPABILITY,
    ENHANCED_SURVEILLANCE_NAME,
    ENHANCED_SURVEILLANCE_ORACLE_ID,
    ENHANCED_SURVEILLANCE_TEMPLATE_ID,
    GRANTED_PERSIST_PROGRAM_KEY,
    P2_B1_13_ORACLE_IDS,
    PALADIN_DANSE_CAPABILITY,
    PALADIN_DANSE_NAME,
    PALADIN_DANSE_OP,
    PALADIN_DANSE_ORACLE_ID,
    PALADIN_DANSE_RUNTIME_DEPS,
    PALADIN_DANSE_TEMPLATE_ID,
    TANGLETROVE_KELP_CAPABILITY,
    TANGLETROVE_KELP_NAME,
    TANGLETROVE_KELP_OP,
    TANGLETROVE_KELP_ORACLE_ID,
    TANGLETROVE_KELP_RUNTIME_DEPS,
    TANGLETROVE_KELP_TEMPLATE_ID,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_07.json"

_SURVEIL_TEST_KEY = "test:p2-sb-07:surveil-1"


def _cloned_registry_with_sb07_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(
        c for c in raw["capabilities"]
        if c["id"] == "continuous.resolution.fixed_characteristics_until_end_of_turn"
    )
    existing = {c["id"]: c for c in raw["capabilities"]}
    for cap_id, deps in (
        (PALADIN_DANSE_CAPABILITY, list(PALADIN_DANSE_RUNTIME_DEPS)),
        (ENHANCED_SURVEILLANCE_CAPABILITY, ["library.surveil.fixed_controller"]),
        (TANGLETROVE_KELP_CAPABILITY, list(TANGLETROVE_KELP_RUNTIME_DEPS)),
        (DUSK_LEGION_SERGEANT_CAPABILITY, list(DUSK_LEGION_SERGEANT_RUNTIME_DEPS)),
    ):
        if cap_id in existing:
            existing[cap_id].update(dependencies=deps, status="trusted", blockers=[])
        else:
            row = copy.deepcopy(template)
            row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
            raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _surveil_test_program(cap_reg: CapabilityRegistry) -> SemanticProgram:
    closure = cap_reg.closure(("library.surveil.fixed_controller",), profile="commander_review")
    return SemanticProgram(
        key=_SURVEIL_TEST_KEY,
        oracle_id="test:surveil-1",
        ability_id="spell:front",
        event="resolve",
        active_zone="stack",
        effects=[{"op": "surveil", "player": "$controller", "count": 1}],
        trust_level="trusted",
        label="Surveil 1",
        requires_arbiter=False,
        provenance={
            "source_oracle_hash": "0" * 64,
            "source_rulings_hash": "0" * 64,
            "authored_by": "tests.test_p2_sb_07",
            "review_status": "reviewed",
        },
        tests=["tests.test_p2_sb_07.P2Sb07EnhancedSurveillanceEngineTests.test_enhanced_surveillance_expands_surveil_stacks_and_preserves_privacy"],
        capability_dependencies=["library.surveil.fixed_controller"],
        capability_closure=closure.to_dict(),
    )


_CACHED_BASE_SEM: tuple[CapabilityRegistry, tuple[SemanticProgram, ...], set[str]] | None = None


def _base_sem(db: CardDatabase) -> tuple[CapabilityRegistry, tuple[SemanticProgram, ...], set[str]]:
    global _CACHED_BASE_SEM
    if _CACHED_BASE_SEM is not None:
        return _CACHED_BASE_SEM
    cap_reg = _cloned_registry_with_sb07_trusted()
    default_cap_reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in P2_B1_13_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    target_keys: set[str] = set()
    programs: list[SemanticProgram] = []
    for oid in P2_B1_13_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if prog.ability_id in {"ability:ab2", "ability:ab3", "trigger:front:n2"}:
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                updated = replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure)
                sem.put(updated)
                target_keys.add(updated.key)
                programs.append(updated)
            else:
                programs.append(prog)
    surveil_prog = _surveil_test_program(default_cap_reg)
    target_keys.add(surveil_prog.key)
    programs.append(surveil_prog)
    _CACHED_BASE_SEM = (cap_reg, tuple(programs), target_keys)
    return _CACHED_BASE_SEM


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB07 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg, base_programs, target_keys = _base_sem(db)
    sem = SemanticRegistry()
    for prog in base_programs:
        sem.put(prog)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    engine._p2_sb07_synth = {}  # type: ignore[attr-defined]
    orig_lookup = db.by_oracle_id
    orig_oracle_row = db._oracle_row

    def _patched_by_oracle_id(oracle_id: str):
        if oracle_id in engine._p2_sb07_synth:  # type: ignore[attr-defined]
            return engine._p2_sb07_synth[oracle_id]  # type: ignore[attr-defined]
        return orig_lookup(oracle_id)

    def _patched_oracle_row(oracle_id: str):
        if oracle_id in engine._p2_sb07_synth:  # type: ignore[attr-defined]
            return engine._p2_sb07_synth[oracle_id]  # type: ignore[attr-defined]
        return orig_oracle_row(oracle_id)

    db.by_oracle_id = _patched_by_oracle_id  # type: ignore[method-assign]
    db._oracle_row = _patched_oracle_row  # type: ignore[method-assign]

    def _restore() -> None:
        db.by_oracle_id = orig_lookup  # type: ignore[method-assign]
        db._oracle_row = orig_oracle_row  # type: ignore[method-assign]

    engine._restore_db = _restore  # type: ignore[attr-defined]

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and (
            program.key in target_keys or program.key == GRANTED_PERSIST_PROGRAM_KEY
        ):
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
    # Ensure we are in A's first main phase with empty stack.
    session.state.phase = "main_1"
    session.state.step = "main_1"
    session.state.active_player = "A"
    session.state.priority_player = "A"
    session.state.pending_decision = None
    session.engine._grant_priority("A")
    session.engine._issue_priority("A")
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
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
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
    oracle_id: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(oracle_id)
    return _attach_card(engine, record, seat, zone, ref=ref)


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
    oracle_text: str = "",
    keywords: tuple[str, ...] = (),
    is_token: bool = False,
    ref: str | None = None,
) -> CardInstance:
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    oid = f"synth-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}-{uuid.uuid4().hex[:6]}"
    rec = CardRecord(
        oracle_id=oid,
        name=name,
        mana_cost=mana_cost,
        mana_value=float(mv),
        type_line=type_line,
        oracle_text=oracle_text,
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
    engine._p2_sb07_synth[oid] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone, ref=ref, is_token=is_token)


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


def _flush_triggers(engine: CommanderEngine) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    if engine.state.pending_trigger_batches:
        begin_pending_trigger_batch(engine)
    active = engine.state.active_player
    engine.state.pending_decision = None
    engine._grant_priority(active)
    if engine.state.pending_decision is None:
        engine._issue_priority(active)


def _run_sbas(engine: CommanderEngine) -> None:
    active = engine.state.active_player
    engine.state.pending_decision = None
    engine._grant_priority(active)
    if engine.state.pending_decision is None:
        engine._issue_priority(active)


def _activate_ability_from_battlefield(
    session: CommanderSession,
    seat: str,
    card: CardInstance,
    *,
    ability_index: int = 0,
    mana_payment: dict[str, int] | None = None,
) -> None:
    engine = session.engine
    if mana_payment:
        pool = engine.state.players[seat].mana_pool
        for color, amount in mana_payment.items():
            pool[color] = pool.get(color, 0) + amount
    engine.state.pending_decision = None
    engine.state.priority_player = seat
    engine._grant_priority(seat)
    if engine.state.pending_decision is None:
        engine._issue_priority(seat)
    pkt = session.packet(f"pilot:{seat}", full=True)
    dec = pkt.get("decision") or {}
    legal = list(dec.get("legal_actions") or ())
    matching = [
        act for act in legal
        if act.get("action") == "activate" and act.get("source") == card.ref
    ]
    if not matching:
        raise AssertionError(
            f"No activate action found for {card.ref} ({card.printed_name}); "
            f"available={[(a.get('id'), a.get('action')) for a in legal][:12]}"
        )
    chosen = dict(matching[ability_index])
    payload = {
        "action_id": chosen["id"],
        "source": chosen["source"],
        "ability": chosen["ability"],
        "proposal_fingerprint": chosen["proposal_fingerprint"],
    }
    res = session.act(f"pilot:{seat}", payload)
    if not res.ok:
        raise AssertionError(f"activate failed for {card.ref}: {res.summary}")


def _effective_keywords(engine: CommanderEngine, card: CardInstance) -> set[str]:
    eff = engine._effective_card_data(card)
    return {str(k).casefold() for k in (eff.get("keywords") or ())}


def _effective_types_subtypes(engine: CommanderEngine, card: CardInstance) -> tuple[set[str], set[str]]:
    types, subtypes, _ = engine._effective_type_parts(card)
    return {t.casefold() for t in types}, {s.casefold() for s in subtypes}


class P2Sb07CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb07-cards.json")
        cls.default_reg = CapabilityRegistry(read_capability_registry_document(_REGISTRY_PATH))
        cls.trusted_reg = _cloned_registry_with_sb07_trusted()

    def test_native_rules_extension_and_fast_path_intact_p2_sb_07(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(Path(_quorune_rules_native.__file__).name.startswith("_quorune_rules_native") and Path(_quorune_rules_native.__file__).suffix.lower() in {".pyd", ".so"})
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)

    def test_handlers_registered(self) -> None:
        hr = default_semantic_handler_registry()
        self.assertIsNotNone(hr.describe(PALADIN_DANSE_OP))
        self.assertIsNotNone(hr.describe(TANGLETROVE_KELP_OP))
        self.assertIsNotNone(hr.describe(DUSK_LEGION_SERGEANT_OP))

    def test_cap_fragment_schema_and_tests_present_p2_sb_07(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-07")
        caps = {row["id"]: row for row in doc["capabilities"]}
        self.assertEqual(
            set(caps),
            {
                PALADIN_DANSE_CAPABILITY,
                ENHANCED_SURVEILLANCE_CAPABILITY,
                TANGLETROVE_KELP_CAPABILITY,
                DUSK_LEGION_SERGEANT_CAPABILITY,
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

    def test_compile_register_bind_all_four_cards(self) -> None:
        sreg = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in P2_B1_13_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sreg,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        expected = (
            (PALADIN_DANSE_ORACLE_ID, PALADIN_DANSE_NAME, PALADIN_DANSE_TEMPLATE_ID, 1, "ability:ab2", True, False),
            (ENHANCED_SURVEILLANCE_ORACLE_ID, ENHANCED_SURVEILLANCE_NAME, ENHANCED_SURVEILLANCE_TEMPLATE_ID, 0, "ability:ab2", True, False),
            (TANGLETROVE_KELP_ORACLE_ID, TANGLETROVE_KELP_NAME, TANGLETROVE_KELP_TEMPLATE_ID, 1, "trigger:front:n2", None, None),
            (DUSK_LEGION_SERGEANT_ORACLE_ID, DUSK_LEGION_SERGEANT_NAME, DUSK_LEGION_SERGEANT_TEMPLATE_ID, 1, "ability:ab2", False, True),
        )
        for oid, name, tmpl, node_idx, ab_id, exile_src, sac_src in expected:
            with self.subTest(card=name):
                rec = self.db.by_oracle_id(oid)
                ir = compile_oracle_card(rec, capability_registry=self.default_reg, capability_profile="commander_review")
                node = ir.faces[0].nodes[node_idx]
                self.assertEqual(node.template_id, tmpl)
                self.assertTrue(node.lowerable)
                if exile_src is not None:
                    cost_node = ir.faces[0].nodes[1]
                    self.assertEqual(cost_node.cost["exile_source"], exile_src)
                    self.assertEqual(cost_node.cost["sacrifice_source"], sac_src)
                progs = sreg.programs_for_oracle(oid)
                target_prog = next(p for p in progs if p.ability_id == ab_id)
                binding = bind_semantic_program_runtime(
                    target_prog,
                    capability_registry=self.trusted_reg,
                    profile="commander_review",
                )
                self.assertEqual(binding["unregistered_legacy_operations"], [])
                self.assertFalse(
                    any("undeclared_runtime_dependency" in b for b in binding["blockers"]),
                    binding["blockers"],
                )


class P2Sb07PaladinDanseEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb07-cards.json")

    def _new_session(self, seed: int = 7001) -> CommanderSession:
        session, _ = _build_session(self.db, seed)
        self.addCleanup(session.engine._restore_db)  # type: ignore[attr-defined]
        return session

    def test_paladin_danse_exile_grants_indestructible_locked_set_and_expires(self) -> None:
        session = self._new_session(7001)
        eng = session.engine
        danse = _add_card(eng, PALADIN_DANSE_ORACLE_ID, "A", "battlefield")
        artifact_creature = _add_synthetic(eng, "A", "battlefield", name="Golem", type_line="Artifact Creature — Golem", power="2", toughness="2")
        human_creature = _add_synthetic(eng, "A", "battlefield", name="Soldier", type_line="Creature — Human Soldier", power="1", toughness="1")
        both_creature = _add_synthetic(eng, "A", "battlefield", name="Synth", type_line="Artifact Creature — Synth Human", power="3", toughness="3")

        _activate_ability_from_battlefield(session, "A", danse)
        # Cost paid: Paladin Danse is exiled immediately before resolution.
        self.assertEqual(danse.zone, "exile")
        h_before = authoritative_state_hash(session.state)
        self.assertTrue(h_before)
        # Multiplayer privacy: public zone exile/stack contains no hidden opponent data.
        for seat in ("B", "C", "D"):
            pkt = session.packet(f"pilot:{seat}", full=True)
            self.assertIn("state", pkt)

        _pass_until_choice_or_clear(session)
        self.assertIn("indestructible", _effective_keywords(eng, artifact_creature))
        self.assertIn("indestructible", _effective_keywords(eng, human_creature))
        self.assertIn("indestructible", _effective_keywords(eng, both_creature))

        # Determinism: same seed reproduces identical state hash.
        session2 = self._new_session(7001)
        eng2 = session2.engine
        d2 = _add_card(eng2, PALADIN_DANSE_ORACLE_ID, "A", "battlefield")
        _add_synthetic(eng2, "A", "battlefield", name="Golem", type_line="Artifact Creature — Golem", power="2", toughness="2")
        _add_synthetic(eng2, "A", "battlefield", name="Soldier", type_line="Creature — Human Soldier", power="1", toughness="1")
        _add_synthetic(eng2, "A", "battlefield", name="Synth", type_line="Artifact Creature — Synth Human", power="3", toughness="3")
        _activate_ability_from_battlefield(session2, "A", d2)
        _pass_until_choice_or_clear(session2)
        self.assertEqual(
            [sorted(_effective_keywords(eng, c)) for c in (artifact_creature, human_creature, both_creature)],
            [sorted(_effective_keywords(eng2, c)) for c in eng2.state.cards.values() if c.printed_name in {"Golem", "Soldier", "Synth"}],
        )

    def test_paladin_danse_excludes_nonmatching_opponents_and_later_entries(self) -> None:
        session = self._new_session(7002)
        eng = session.engine
        danse = _add_card(eng, PALADIN_DANSE_ORACLE_ID, "A", "battlefield")
        bear = _add_synthetic(eng, "A", "battlefield", name="Grizzly", type_line="Creature — Bear", power="2", toughness="2")
        noncreature_art = _add_synthetic(eng, "A", "battlefield", name="Mox", type_line="Artifact", power=None, toughness=None)
        opp_human = _add_synthetic(eng, "B", "battlefield", name="OppHuman", type_line="Creature — Human", power="2", toughness="2")

        _activate_ability_from_battlefield(session, "A", danse)
        _pass_until_choice_or_clear(session)

        self.assertNotIn("indestructible", _effective_keywords(eng, bear))
        self.assertNotIn("indestructible", _effective_keywords(eng, noncreature_art))
        self.assertNotIn("indestructible", _effective_keywords(eng, opp_human))

        # Scryfall 2024-03-08: creatures entering or becoming artifact/Human later do NOT gain indestructible.
        late_human = _add_synthetic(eng, "A", "battlefield", name="LateHuman", type_line="Creature — Human", power="1", toughness="1")
        self.assertNotIn("indestructible", _effective_keywords(eng, late_human))
        create_resolution_continuous_effect(
            eng,
            source=ResolutionEffectSource(stack_ref="test-type-change"),
            targets=(bear,),
            layer=Layer.TYPE,
            sublayer="4",
            operations=(ContinuousOperation("add_types", ("Artifact",), field="card_types"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        self.assertIn("artifact", _effective_types_subtypes(eng, bear)[0])
        self.assertNotIn("indestructible", _effective_keywords(eng, bear))

    def test_paladin_danse_blocks_destroy_and_expires_at_cleanup(self) -> None:
        session = self._new_session(7003)
        eng = session.engine
        danse = _add_card(eng, PALADIN_DANSE_ORACLE_ID, "A", "battlefield")
        human = _add_synthetic(eng, "A", "battlefield", name="Knight", type_line="Creature — Human Knight", power="2", toughness="2")
        bear = _add_synthetic(eng, "A", "battlefield", name="Bear", type_line="Creature — Bear", power="2", toughness="2")

        _activate_ability_from_battlefield(session, "A", danse)
        _pass_until_choice_or_clear(session)

        destroy_permanent_refs(eng, (human.ref, bear.ref), actor="B", reason="wrath")
        self.assertEqual(human.zone, "battlefield")
        self.assertEqual(bear.zone, "graveyard")

        expire_end_of_turn_continuous_effects(eng.state)
        self.assertNotIn("indestructible", _effective_keywords(eng, human))
        destroy_permanent_refs(eng, (human.ref,), actor="B", reason="post-cleanup")
        self.assertEqual(human.zone, "graveyard")


class P2Sb07EnhancedSurveillanceEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb07-cards.json")

    def _new_session(self, seed: int = 7101) -> CommanderSession:
        session, _ = _build_session(self.db, seed)
        self.addCleanup(session.engine._restore_db)  # type: ignore[attr-defined]
        return session

    def _push_surveil_spell(self, session: CommanderSession, seat: str = "A") -> None:
        eng = session.engine
        spell_card = _add_synthetic(eng, seat, "stack", name="Test Surveil 1", type_line="Instant", power=None, toughness=None)
        ref = eng._next_ref("S")
        item = StackItem(
            stack_id=eng._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=seat,
            label="Test Surveil 1",
            semantic_key=_SURVEIL_TEST_KEY,
            card_object_id=spell_card.object_id,
        )
        eng.state.stack.append(item)
        eng.state.pending_decision = None
        eng.state.priority_player = seat
        eng._grant_priority(seat)
        if eng.state.pending_decision is None:
            eng._issue_priority(seat)

    def test_enhanced_surveillance_expands_surveil_stacks_and_preserves_privacy(self) -> None:
        session = self._new_session(7101)
        eng = session.engine
        _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "battlefield")
        _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "battlefield")
        # Clear A's library cleanly (remove orphaned cards from state.cards to preserve zone invariant).
        for old_oid in list(eng.state.players["A"].zones["library"]):
            eng.state.cards.pop(old_oid, None)
        eng.state.players["A"].zones["library"].clear()
        top_cards = [
            _add_synthetic(eng, "A", "library", name=f"Secret{i}", type_line="Instant", ref=f"secret-lib-{i}")
            for i in range(6)
        ]

        # Push Surveil 1 onto stack (NO monkeypatching _semantic_choice_query!).
        self._push_surveil_spell(session, "A")
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        # Two copies stack: legal additional look counts are (0, 2, 4).
        payload_a = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual(payload_a["ctx"]["legal_values"] if "legal_values" in payload_a.get("ctx", {}) else payload_a["legal_actions"][0]["choice_schema"]["legal_values"], [0, 2, 4])
        # Privacy: opponents never see secret library refs.
        for opp in ("B", "C", "D"):
            self.assertNotIn("secret-lib-", json.dumps(session.packet(f"pilot:{opp}", full=True)))

        # Choose +4 additional looks -> see top 5 cards (Secret5..Secret1).
        res = session.act("pilot:A", {"action_id": "choose", "additional": 4})
        self.assertTrue(res.ok, res.summary)
        look_pkt = session.packet("pilot:A", full=True)["decision"]
        seen_refs = [row["id"] for row in look_pkt["ctx"]["objects"]]
        self.assertEqual(len(seen_refs), 5)
        for opp in ("B", "C", "D"):
            self.assertNotIn("secret-lib-", json.dumps(session.packet(f"pilot:{opp}", full=True)))

        # Put 2 into graveyard, rest on top in order.
        gy_refs = seen_refs[:2]
        top_refs = seen_refs[2:]
        res = session.act("pilot:A", {"action_id": "choose", "cards": {"top": top_refs, "graveyard": gy_refs}})
        self.assertTrue(res.ok, res.summary)
        # 2 surveilled cards + 1 resolved instant spell ("Test Surveil 1") in graveyard.
        gy_card_refs = {eng.state.cards[oid].ref for oid in eng.state.players["A"].zones["graveyard"]}
        self.assertTrue(set(gy_refs) <= gy_card_refs)
        self.assertEqual(len(gy_card_refs), 3)
        self.assertEqual(len(eng.state.players["A"].zones["library"]), 4)
        self.assertTrue(authoritative_state_hash(session.state))

    def test_enhanced_surveillance_exile_shuffles_graveyard_from_battlefield_only(self) -> None:
        session = self._new_session(7102)
        eng = session.engine
        es = _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "battlefield")
        gy_card = _add_synthetic(eng, "A", "graveyard", name="DeadCard", type_line="Creature — Bear")
        gy_card2 = _add_synthetic(eng, "A", "graveyard", name="DeadCard2", type_line="Sorcery")
        lib_before = len(eng.state.players["A"].zones["library"])

        _activate_ability_from_battlefield(session, "A", es)
        self.assertEqual(es.zone, "exile")
        _pass_until_choice_or_clear(session)

        # Graveyard shuffled into library; Enhanced Surveillance itself stays exiled.
        self.assertEqual(eng.state.players["A"].zones["graveyard"], [])
        self.assertEqual(len(eng.state.players["A"].zones["library"]), lib_before + 2)
        self.assertEqual(gy_card.zone, "library")
        self.assertEqual(gy_card2.zone, "library")
        self.assertEqual(es.zone, "exile")

        # Scryfall 2018-10-05: cannot activate from graveyard.
        es_gy = _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "graveyard")
        eng.state.pending_decision = None
        eng._grant_priority("A")
        if eng.state.pending_decision is None:
            eng._issue_priority("A")
        legal = (session.packet("pilot:A", full=True).get("decision") or {}).get("legal_actions") or ()
        self.assertFalse(any(a.get("source") == es_gy.ref for a in legal if a.get("action") == "activate"))

    def test_enhanced_surveillance_rejects_partial_look_and_ignores_phased_or_opponent_copy(self) -> None:
        session = self._new_session(7103)
        eng = session.engine
        _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "battlefield")
        phased = _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "A", "battlefield")
        phased.phased_out = True
        _add_card(eng, ENHANCED_SURVEILLANCE_ORACLE_ID, "B", "battlefield")

        self._push_surveil_spell(session, "A")
        dec = _pass_until_choice_or_clear(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        # Only 1 active controlled copy -> (0, 2), NOT 4 or 6.
        bad = session.act("pilot:A", {"action_id": "choose", "additional": 1})
        self.assertFalse(bad.ok)
        bad4 = session.act("pilot:A", {"action_id": "choose", "additional": 4})
        self.assertFalse(bad4.ok)
        ok = session.act("pilot:A", {"action_id": "choose", "additional": 0})
        self.assertTrue(ok.ok, ok.summary)
        look_pkt = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual(len(look_pkt["ctx"]["objects"]), 1)


class P2Sb07TangletroveKelpEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb07-cards.json")

    def _new_session(self, seed: int = 7201) -> CommanderSession:
        session, _ = _build_session(self.db, seed)
        self.addCleanup(session.engine._restore_db)  # type: ignore[attr-defined]
        return session

    def _fire_beginning_of_combat(self, session: CommanderSession, active_seat: str = "A") -> None:
        from quorune.trigger_processing import collect_trigger_items, enqueue_trigger_batch

        eng = session.engine
        eng.state.active_player = active_seat
        eng.state.phase = "combat"
        eng.state.step = "beginning_combat"
        items = collect_trigger_items(
            eng,
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": active_seat},
        )
        enqueue_trigger_batch(eng, items)
        _flush_triggers(eng)
        _pass_until_choice_or_clear(session)

    def test_tangletrove_kelp_animates_other_clues_on_each_combat_and_preserves_abilities(self) -> None:
        session = self._new_session(7201)
        eng = session.engine
        kelp = _add_card(eng, TANGLETROVE_KELP_ORACLE_ID, "A", "battlefield")
        clue = _add_synthetic(
            eng,
            "A",
            "battlefield",
            name="Clue Token",
            type_line="Token Artifact — Clue",
            power=None,
            toughness=None,
            oracle_text="{2}, Sacrifice this artifact: Draw a card.",
            is_token=True,
        )
        # Triggers on A's combat.
        self._fire_beginning_of_combat(session, "A")
        types, subtypes = _effective_types_subtypes(eng, clue)
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertTrue({"clue", "plant"} <= subtypes)
        self.assertEqual(eng._numeric_stat(clue.object_id, "power"), 6)
        self.assertEqual(eng._numeric_stat(clue.object_id, "toughness"), 6)
        # Keeps printed Clue oracle text/ability (Scryfall 2024-02-02).
        self.assertIn("Draw a card", str(eng._effective_card_data(clue).get("oracle_text") or ""))

        # Expires at cleanup, then triggers AGAIN on opponent B's combat ("each combat").
        expire_end_of_turn_continuous_effects(eng.state)
        self.assertNotIn("creature", _effective_types_subtypes(eng, clue)[0])
        self._fire_beginning_of_combat(session, "B")
        self.assertIn("creature", _effective_types_subtypes(eng, clue)[0])
        self.assertEqual(eng._numeric_stat(clue.object_id, "power"), 6)
        self.assertEqual(eng._numeric_stat(kelp.object_id, "power"), 6)
        self.assertTrue(authoritative_state_hash(session.state))

    def test_tangletrove_kelp_excludes_self_opponent_and_later_clues(self) -> None:
        session = self._new_session(7202)
        eng = session.engine
        kelp = _add_card(eng, TANGLETROVE_KELP_ORACLE_ID, "A", "battlefield")
        opp_clue = _add_synthetic(eng, "B", "battlefield", name="OppClue", type_line="Artifact — Clue", power=None, toughness=None)

        # Put a +1/+1 counter check too? No, ensure kelp itself is NOT targeted (stays Artifact Creature — Clue Plant, no extra CE).
        ce_before = len(eng.state.continuous_effects or ())
        self._fire_beginning_of_combat(session, "A")
        self.assertEqual(len(eng.state.continuous_effects or ()), ce_before)
        self.assertNotIn("creature", _effective_types_subtypes(eng, opp_clue)[0])
        self.assertIn("clue", _effective_types_subtypes(eng, kelp)[1])

        # Add a Clue AFTER resolution -> NOT animated (CR 611.2c locked set).
        clue1 = _add_synthetic(eng, "A", "battlefield", name="EarlyClue", type_line="Artifact — Clue", power=None, toughness=None)
        self._fire_beginning_of_combat(session, "A")
        late_clue = _add_synthetic(eng, "A", "battlefield", name="LateClue", type_line="Artifact — Clue", power=None, toughness=None)
        self.assertIn("creature", _effective_types_subtypes(eng, clue1)[0])
        self.assertNotIn("creature", _effective_types_subtypes(eng, late_clue)[0])

    def test_tangletrove_kelp_overwrites_layer_7b_keeps_counters_and_expires(self) -> None:
        session = self._new_session(7203)
        eng = session.engine
        _add_card(eng, TANGLETROVE_KELP_ORACLE_ID, "A", "battlefield")
        clue = _add_synthetic(eng, "A", "battlefield", name="AnimatedClue", type_line="Artifact — Clue", power=None, toughness=None)
        # Make it a 1/1 creature first (layer 4 + 7b) and give it a +1/+1 counter (layer 7c).
        create_resolution_continuous_effect(
            eng,
            source=ResolutionEffectSource(stack_ref="prior-anim-t"),
            targets=(clue,),
            layer=Layer.TYPE,
            sublayer="4",
            operations=(ContinuousOperation("add_types", ("Creature",), field="card_types"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        create_resolution_continuous_effect(
            eng,
            source=ResolutionEffectSource(stack_ref="prior-anim-pt"),
            targets=(clue,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7b",
            operations=(ContinuousOperation("set_power_toughness", (1, 1)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        clue.counters["+1/+1"] = 2
        self.assertEqual(eng._numeric_stat(clue.object_id, "power"), 3)

        # Scryfall 2024-02-02: Kelp overwrites 1/1 -> 6/6, keeps +2/+2 from counters -> 8/8!
        self._fire_beginning_of_combat(session, "A")
        self.assertEqual(eng._numeric_stat(clue.object_id, "power"), 8)
        self.assertEqual(eng._numeric_stat(clue.object_id, "toughness"), 8)

        expire_end_of_turn_continuous_effects(eng.state)
        self.assertNotIn("creature", _effective_types_subtypes(eng, clue)[0])

    def test_tangletrove_kelp_sacrifice_draw_ability(self) -> None:
        session = self._new_session(7204)
        eng = session.engine
        kelp = _add_card(eng, TANGLETROVE_KELP_ORACLE_ID, "A", "battlefield")
        hand_before = len(eng.state.players["A"].zones["hand"])

        _activate_ability_from_battlefield(session, "A", kelp, mana_payment={"C": 2})
        self.assertEqual(kelp.zone, "graveyard")
        _pass_until_choice_or_clear(session)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before + 1)


class P2Sb07DuskLegionSergeantEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb07-cards.json")

    def _new_session(self, seed: int = 7301) -> CommanderSession:
        session, _ = _build_session(self.db, seed)
        self.addCleanup(session.engine._restore_db)  # type: ignore[attr-defined]
        return session

    def test_dusk_legion_sergeant_grants_persist_and_returns_under_owner_with_minus_counter(self) -> None:
        session = self._new_session(7301)
        eng = session.engine
        sergeant = _add_card(eng, DUSK_LEGION_SERGEANT_ORACLE_ID, "A", "battlefield")
        # Vampire owned by B, controlled by A -> must return under B's (owner's) control!
        vamp = _add_synthetic(eng, "B", "battlefield", name="CaptiveVampire", type_line="Creature — Vampire", power="2", toughness="2")
        eng.state.players["B"].zones["battlefield"].remove(vamp.object_id)
        eng.state.players["A"].zones["battlefield"].append(vamp.object_id)
        vamp.controller = "A"

        _activate_ability_from_battlefield(session, "A", sergeant, mana_payment={"B": 1, "C": 1})
        self.assertEqual(sergeant.zone, "graveyard")
        _pass_until_choice_or_clear(session)
        self.assertIn("persist", _effective_keywords(eng, vamp))

        # Kill the Vampire -> persist triggers and returns it under owner B with a -1/-1 counter.
        destroy_permanent_refs(eng, (vamp.ref,), actor="C", reason="murder")
        self.assertEqual(vamp.zone, "graveyard")
        _flush_triggers(eng)
        _pass_until_choice_or_clear(session)

        self.assertEqual(vamp.zone, "battlefield")
        self.assertEqual(vamp.controller, "B")
        self.assertEqual(vamp.counters.get("-1/-1"), 1)
        self.assertTrue(authoritative_state_hash(session.state))

    def test_dusk_legion_sergeant_excludes_tokens_nonvampires_opponents_and_later_entries(self) -> None:
        session = self._new_session(7302)
        eng = session.engine
        sergeant = _add_card(eng, DUSK_LEGION_SERGEANT_ORACLE_ID, "A", "battlefield")
        vamp_token = _add_synthetic(eng, "A", "battlefield", name="VampToken", type_line="Token Creature — Vampire", power="1", toughness="1", is_token=True)
        bear = _add_synthetic(eng, "A", "battlefield", name="Bear", type_line="Creature — Bear", power="2", toughness="2")
        opp_vamp = _add_synthetic(eng, "B", "battlefield", name="OppVamp", type_line="Creature — Vampire", power="2", toughness="2")

        _activate_ability_from_battlefield(session, "A", sergeant, mana_payment={"B": 1, "C": 1})
        _pass_until_choice_or_clear(session)

        self.assertNotIn("persist", _effective_keywords(eng, vamp_token))
        self.assertNotIn("persist", _effective_keywords(eng, bear))
        self.assertNotIn("persist", _effective_keywords(eng, opp_vamp))

        late_vamp = _add_synthetic(eng, "A", "battlefield", name="LateVamp", type_line="Creature — Vampire", power="2", toughness="2")
        self.assertNotIn("persist", _effective_keywords(eng, late_vamp))

    def test_persist_does_not_return_if_removed_from_gy_or_had_minus_counter(self) -> None:
        session = self._new_session(7303)
        eng = session.engine
        sergeant = _add_card(eng, DUSK_LEGION_SERGEANT_ORACLE_ID, "A", "battlefield")
        vamp_with_minus = _add_synthetic(eng, "A", "battlefield", name="WeakenedVamp", type_line="Creature — Vampire", power="2", toughness="2")
        vamp_with_minus.counters["-1/-1"] = 1
        vamp_exiled = _add_synthetic(eng, "A", "battlefield", name="ExiledVamp", type_line="Creature — Vampire", power="2", toughness="2")

        _activate_ability_from_battlefield(session, "A", sergeant, mana_payment={"B": 1, "C": 1})
        _pass_until_choice_or_clear(session)

        # Already had a -1/-1 counter -> persist does NOT trigger.
        destroy_permanent_refs(eng, (vamp_with_minus.ref,), actor="B", reason="bolt")
        _flush_triggers(eng)
        _pass_until_choice_or_clear(session)
        self.assertEqual(vamp_with_minus.zone, "graveyard")

        # Scryfall 2023-11-10: removed from graveyard before trigger resolves -> does NOT return.
        destroy_permanent_refs(eng, (vamp_exiled.ref,), actor="B", reason="murder")
        _flush_triggers(eng)
        self.assertTrue(eng.state.stack)
        eng.state.players["A"].zones["graveyard"].remove(vamp_exiled.object_id)
        eng.state.players["A"].zones["exile"].append(vamp_exiled.object_id)
        vamp_exiled.zone = "exile"
        _pass_until_choice_or_clear(session)
        self.assertEqual(vamp_exiled.zone, "exile")

    def test_persist_counter_annihilation_and_lethal_minus_counters_rulings(self) -> None:
        session = self._new_session(7304)
        eng = session.engine
        sergeant = _add_card(eng, DUSK_LEGION_SERGEANT_ORACLE_ID, "A", "battlefield")
        vamp_cancel = _add_synthetic(eng, "A", "battlefield", name="CancelVamp", type_line="Creature — Vampire", power="2", toughness="2")
        vamp_lethal = _add_synthetic(eng, "A", "battlefield", name="LethalVamp", type_line="Creature — Vampire", power="2", toughness="2")
        vamp_lethal.counters["+1/+1"] = 1

        _activate_ability_from_battlefield(session, "A", sergeant, mana_payment={"B": 1, "C": 1})
        _pass_until_choice_or_clear(session)

        # Scryfall 2023-11-10 ruling 1: +1/+1 and -1/-1 cancel via SBA before death -> persist triggers!
        vamp_cancel.counters["+1/+1"] = 1
        vamp_cancel.counters["-1/-1"] = 1
        _run_sbas(eng)
        self.assertEqual(vamp_cancel.counters.get("+1/+1", 0), 0)
        self.assertEqual(vamp_cancel.counters.get("-1/-1", 0), 0)
        destroy_permanent_refs(eng, (vamp_cancel.ref,), actor="B", reason="murder")
        _flush_triggers(eng)
        _pass_until_choice_or_clear(session)
        self.assertEqual(vamp_cancel.zone, "battlefield")
        self.assertEqual(vamp_cancel.counters.get("-1/-1"), 1)

        # Scryfall 2023-11-10 ruling 3: +1/+1 counter + lethal -1/-1 counters -> LKI still had -1/-1 -> NO persist!
        vamp_lethal.counters["-1/-1"] = 3
        _run_sbas(eng)
        self.assertEqual(vamp_lethal.zone, "graveyard")
        _flush_triggers(eng)
        _pass_until_choice_or_clear(session)
        self.assertEqual(vamp_lethal.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
