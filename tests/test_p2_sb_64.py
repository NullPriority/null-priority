"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-sb-64``
(``p2-b3-04``).

Covers 2 cards:
1. The War Doctor (``d97553bf-6763-4a7b-8d82-1b438a22aa62``, WHO, ``{2}{R}{W}``)
   - Node 0: Whenever one or more other permanents phase out and whenever one
     or more other cards are put into exile from anywhere, put a time counter
     on The War Doctor (CR 111.6 tokens excluded; ruling 68815 simultaneous
     self phase-out excluded; one counter per batch).
   - Node 1: Whenever The War Doctor attacks, it deals damage equal to the
     number of time counters on it to any target. If a creature dealt damage
     this way would die this turn, exile it instead (ruling 68814 LKI;
     ``commit_damage_death_exile``).
2. This Is How It Ends (``53467cf4-5db2-4b9c-af2b-03b044c558cd``, WHO, ``{3}{B}``)
   - Node 0: Target creature's owner shuffles it into their library, then faces
     a villainous choice — They lose 5 life, or they shuffle another creature
     they own into their library (ruling 26641 both options always legal;
     stolen-creature owner vs controller distinction).
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage_death_exile_model import ResolvedDamageDeathExile
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.bounce_exile_war_how_runtime import (
    P2_B3_04_OPS,
    THE_WAR_DOCTOR_ATTACK_CAPABILITY,
    THE_WAR_DOCTOR_ATTACK_DEPS,
    THE_WAR_DOCTOR_ATTACK_OP,
    THE_WAR_DOCTOR_NAME,
    THE_WAR_DOCTOR_ORACLE_ID,
    THE_WAR_DOCTOR_TIME_COUNTER_CAPABILITY,
    THE_WAR_DOCTOR_TIME_COUNTER_DEPS,
    THE_WAR_DOCTOR_TIME_COUNTER_OP,
    THIS_IS_HOW_IT_ENDS_CAPABILITY,
    THIS_IS_HOW_IT_ENDS_DEPS,
    THIS_IS_HOW_IT_ENDS_NAME,
    THIS_IS_HOW_IT_ENDS_OP,
    THIS_IS_HOW_IT_ENDS_ORACLE_ID,
    apply_war_doctor_time_counter_for_exile,
    apply_war_doctor_time_counter_for_phase_out,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_TARGET_ORACLE_IDS = (
    THE_WAR_DOCTOR_ORACLE_ID,
    THIS_IS_HOW_IT_ENDS_ORACLE_ID,
)


def _cloned_registry_with_sb64_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "damage.batch.fixed_set")
    for cap_id, deps in (
        (THE_WAR_DOCTOR_TIME_COUNTER_CAPABILITY, list(THE_WAR_DOCTOR_TIME_COUNTER_DEPS)),
        (THE_WAR_DOCTOR_ATTACK_CAPABILITY, list(THE_WAR_DOCTOR_ATTACK_DEPS)),
        (THIS_IS_HOW_IT_ENDS_CAPABILITY, list(THIS_IS_HOW_IT_ENDS_DEPS)),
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


def _is_sb64_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B3_04_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 6401) -> tuple[CommanderSession, SemanticRegistry]:
    deck = DeckDefinition(
        "P2 SB64 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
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
            if _is_sb64_program(prog):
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
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        actions = dec.payload_by_actor.get(seat, {}).get("legal_actions", [])
        if not actions:
            break
        session.act(principal, {"action_id": actions[0]["action_id"]})
    return session, sem


def _place_permanent(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    name: str,
    oracle_id: str | None = None,
    owner: str,
    controller: str | None = None,
    token: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    rec = db.by_oracle_id(oracle_id) if oracle_id else db.lookup(name)
    assert rec is not None, f"Card not found in DB: {name!r} / {oracle_id!r}"
    oid = engine._next_ref("OBJ")
    known_to = list(engine.seats)
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(rec),
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=known_to,
        revealed_to=list(known_to),
        is_token=token,
    )
    engine.state.cards[oid] = card
    engine.state.players[ctrl].zones["battlefield"].append(oid)
    return card


def _place_spell_on_stack(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    oracle_id: str,
    owner: str,
    semantic_key: str,
    label: str,
) -> StackItem:
    rec = db.by_oracle_id(oracle_id)
    assert rec is not None, f"Card not found in DB: {oracle_id!r}"
    oid = engine._next_ref("OBJ")
    known_to = list(engine.seats)
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(rec),
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="stack",
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=known_to,
        revealed_to=list(known_to),
    )
    engine.state.cards[oid] = card
    sid = engine._next_ref("STK")
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", sid),
        ref=sid,
        kind="spell",
        controller=owner,
        label=label,
        source_object_id=card.object_id,
        card_object_id=card.object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
    )


def _program_for_op(sem: SemanticRegistry, oracle_id: str, op: str):
    for prog in sem.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog
    raise AssertionError(f"No program found for oracle={oracle_id!r} op={op!r}")


def _resolve_stack_item(session: CommanderSession, item: StackItem, responses: list[dict]) -> None:
    engine = session.engine
    if engine.state.pending_decision is not None:
        engine.permissions.close_decision()
        engine.state.pending_decision = None
    engine.state.stack.append(item)
    engine._prepare_stack_resolution()
    idx = 0
    for _ in range(12):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        actor = next(iter(dec.payload_by_actor))
        if idx >= len(responses):
            raise AssertionError(f"Unexpected extra decision: {dec.kind} actor={actor} payload={dec.payload_by_actor.get(actor)}")
        resp = responses[idx]
        idx += 1
        res = session.act(f"pilot:{actor}", {"action_id": "choose", **resp})
        if not res.ok:
            raise AssertionError(f"Choice rejected for {actor}: {res.summary}")


class TestP2SB64(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_64_registry_and_programs_wired(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (THE_WAR_DOCTOR_TIME_COUNTER_OP, THE_WAR_DOCTOR_ATTACK_OP, THIS_IS_HOW_IT_ENDS_OP):
            self.assertIsNotNone(reg.handler_for_operation(op), f"Missing choice handler for {op}")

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
        wd_time = _program_for_op(sem, THE_WAR_DOCTOR_ORACLE_ID, THE_WAR_DOCTOR_TIME_COUNTER_OP)
        wd_atk = _program_for_op(sem, THE_WAR_DOCTOR_ORACLE_ID, THE_WAR_DOCTOR_ATTACK_OP)
        tihe = _program_for_op(sem, THIS_IS_HOW_IT_ENDS_ORACLE_ID, THIS_IS_HOW_IT_ENDS_OP)
        self.assertEqual(wd_time.event, "permanent.phases_out")
        self.assertEqual(wd_atk.event, "creature.attacks")
        self.assertEqual(tihe.event, "resolve")

    def test_p2_sb_64_war_doctor_phase_out_and_exile_counters(self) -> None:
        session, _ = _build_session(self.db, seed=6402)
        engine = session.engine
        doc = _place_permanent(
            engine, self.db, name=THE_WAR_DOCTOR_NAME, oracle_id=THE_WAR_DOCTOR_ORACLE_ID, owner="A"
        )
        other1 = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B")
        other2 = _place_permanent(engine, self.db, name="Grizzly Bears", owner="C")
        tok = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B", token=True)

        # Simultaneous batch of 2 other permanents -> exactly 1 time counter
        awarded = apply_war_doctor_time_counter_for_phase_out(engine, [other1, other2])
        self.assertEqual(awarded, [doc.ref])
        self.assertEqual(doc.counters.get("time", 0), 1)

        # Ruling 68815: War Doctor phasing out simultaneously with others -> 0 counters added
        awarded = apply_war_doctor_time_counter_for_phase_out(engine, [doc, other1])
        self.assertEqual(awarded, [])
        self.assertEqual(doc.counters.get("time", 0), 1)

        # Exile batch of 2 non-token cards -> exactly 1 time counter
        awarded = apply_war_doctor_time_counter_for_exile(engine, [other1, other2])
        self.assertEqual(awarded, [doc.ref])
        self.assertEqual(doc.counters.get("time", 0), 2)

        # CR 111.6: token exiled alone does NOT trigger War Doctor
        awarded = apply_war_doctor_time_counter_for_exile(engine, [tok])
        self.assertEqual(awarded, [])
        self.assertEqual(doc.counters.get("time", 0), 2)

        # Self exiled alone does NOT trigger War Doctor
        awarded = apply_war_doctor_time_counter_for_exile(engine, [doc])
        self.assertEqual(awarded, [])
        self.assertEqual(doc.counters.get("time", 0), 2)

    def test_p2_sb_64_war_doctor_attack_deals_damage_and_exile_on_death(self) -> None:
        session, sem = _build_session(self.db, seed=6403)
        engine = session.engine
        doc = _place_permanent(
            engine, self.db, name=THE_WAR_DOCTOR_NAME, oracle_id=THE_WAR_DOCTOR_ORACLE_ID, owner="A"
        )
        doc.counters["time"] = 3
        bear = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B")
        prog = _program_for_op(sem, THE_WAR_DOCTOR_ORACLE_ID, THE_WAR_DOCTOR_ATTACK_OP)

        # Attack trigger targeting player B -> 3 damage
        sid1 = engine._next_ref("STK")
        item1 = StackItem(
            stack_id=sid1,
            ref=sid1,
            kind="trigger",
            controller="A",
            label="The War Doctor attack trigger",
            card_object_id=None,
            source_object_id=doc.object_id,
            semantic_key=prog.key,
            context={"source_ref": doc.ref, "source_logical_object_id": doc.logical_object_id},
        )
        life_before = engine.state.players["B"].life
        _resolve_stack_item(session, item1, [{"target": "B"}])
        self.assertEqual(engine.state.players["B"].life, life_before - 3)

        # Attack trigger targeting creature bear -> 3 damage + ResolvedDamageDeathExile registered
        sid2 = engine._next_ref("STK")
        item2 = StackItem(
            stack_id=sid2,
            ref=sid2,
            kind="trigger",
            controller="A",
            label="The War Doctor attack trigger",
            card_object_id=None,
            source_object_id=doc.object_id,
            semantic_key=prog.key,
            context={"source_ref": doc.ref, "source_logical_object_id": doc.logical_object_id},
        )
        bear_logical = bear.logical_object_id
        _resolve_stack_item(session, item2, [{"target": bear.ref}])
        if bear.zone == "battlefield":
            engine._check_state_based_actions()
        bear = engine.state.cards[bear.object_id]
        self.assertEqual(bear.zone, "exile")
        self.assertIn(bear.object_id, engine.state.players["B"].zones["exile"])
        self.assertNotIn(bear.object_id, engine.state.players["B"].zones["graveyard"])
        death_exile_effects = [
            e for e in (engine.state.continuous_effects or ())
            if isinstance(e, ResolvedDamageDeathExile)
        ]
        self.assertTrue(death_exile_effects, "Expected ResolvedDamageDeathExile replacement to be registered")
        locked_ids = {obj.logical_object_id for eff in death_exile_effects for obj in eff.locked_objects}
        self.assertIn(bear_logical, locked_ids)

    def test_p2_sb_64_war_doctor_attack_lki_after_leaving(self) -> None:
        session, sem = _build_session(self.db, seed=6404)
        engine = session.engine
        doc = _place_permanent(
            engine, self.db, name=THE_WAR_DOCTOR_NAME, oracle_id=THE_WAR_DOCTOR_ORACLE_ID, owner="A"
        )
        doc.counters["time"] = 4
        prog = _program_for_op(sem, THE_WAR_DOCTOR_ORACLE_ID, THE_WAR_DOCTOR_ATTACK_OP)
        sid = engine._next_ref("STK")
        item = StackItem(
            stack_id=sid,
            ref=sid,
            kind="trigger",
            controller="A",
            label="The War Doctor attack trigger",
            card_object_id=None,
            source_object_id=doc.object_id,
            semantic_key=prog.key,
            context={
                "source_ref": doc.ref,
                "source_logical_object_id": doc.logical_object_id,
                "_source_time_counters": 4,
            },
        )
        # Simulate War Doctor leaving the battlefield before trigger resolves (ruling 68814)
        engine.state.players["A"].zones["battlefield"].remove(doc.object_id)
        doc.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(doc.object_id)
        doc.counters.clear()

        life_before = engine.state.players["C"].life
        _resolve_stack_item(session, item, [{"target": "C"}])
        self.assertEqual(engine.state.players["C"].life, life_before - 4)

    def test_p2_sb_64_this_is_how_it_ends_lose_5_life(self) -> None:
        session, sem = _build_session(self.db, seed=6405)
        engine = session.engine
        # Creature owned by B, stolen/controlled by C -> B shuffles & B chooses!
        bear = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B", controller="C")
        prog = _program_for_op(sem, THIS_IS_HOW_IT_ENDS_ORACLE_ID, THIS_IS_HOW_IT_ENDS_OP)
        item = _place_spell_on_stack(
            engine,
            self.db,
            oracle_id=THIS_IS_HOW_IT_ENDS_ORACLE_ID,
            owner="A",
            semantic_key=prog.key,
            label=THIS_IS_HOW_IT_ENDS_NAME,
        )
        b_life_before = engine.state.players["B"].life
        c_life_before = engine.state.players["C"].life
        _resolve_stack_item(session, item, [{"target": bear.ref}, {"choice": "lose_5_life"}])
        self.assertEqual(bear.zone, "library")
        self.assertIn(bear.object_id, engine.state.players["B"].zones["library"])
        self.assertEqual(engine.state.players["B"].life, b_life_before - 5)
        self.assertEqual(engine.state.players["C"].life, c_life_before)

    def test_p2_sb_64_this_is_how_it_ends_shuffle_another_owned_creature(self) -> None:
        session, sem = _build_session(self.db, seed=6406)
        engine = session.engine
        first = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B")
        # Second creature owned by B but controlled by D (tests "they own")
        second = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B", controller="D")
        prog = _program_for_op(sem, THIS_IS_HOW_IT_ENDS_ORACLE_ID, THIS_IS_HOW_IT_ENDS_OP)
        item = _place_spell_on_stack(
            engine,
            self.db,
            oracle_id=THIS_IS_HOW_IT_ENDS_ORACLE_ID,
            owner="A",
            semantic_key=prog.key,
            label=THIS_IS_HOW_IT_ENDS_NAME,
        )
        b_life_before = engine.state.players["B"].life
        _resolve_stack_item(
            session,
            item,
            [
                {"target": first.ref},
                {"choice": "shuffle_another_creature"},
                {"target": second.ref},
            ],
        )
        self.assertEqual(first.zone, "library")
        self.assertEqual(second.zone, "library")
        self.assertEqual(engine.state.players["B"].life, b_life_before)

    def test_p2_sb_64_this_is_how_it_ends_impossible_option_legal(self) -> None:
        session, sem = _build_session(self.db, seed=6407)
        engine = session.engine
        only_creature = _place_permanent(engine, self.db, name="Grizzly Bears", owner="B")
        prog = _program_for_op(sem, THIS_IS_HOW_IT_ENDS_ORACLE_ID, THIS_IS_HOW_IT_ENDS_OP)
        item = _place_spell_on_stack(
            engine,
            self.db,
            oracle_id=THIS_IS_HOW_IT_ENDS_ORACLE_ID,
            owner="A",
            semantic_key=prog.key,
            label=THIS_IS_HOW_IT_ENDS_NAME,
        )
        b_life_before = engine.state.players["B"].life
        # Ruling 26641: choosing shuffle_another_creature with no other creatures is legal and does nothing.
        _resolve_stack_item(
            session,
            item,
            [{"target": only_creature.ref}, {"choice": "shuffle_another_creature"}],
        )
        self.assertEqual(only_creature.zone, "library")
        self.assertEqual(engine.state.players["B"].life, b_life_before)


if __name__ == "__main__":
    unittest.main()
