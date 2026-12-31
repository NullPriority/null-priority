"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-10`` (``p2-b1-15``, Energy PIP family).

Covers:
1. Plasma Caster (1c50c637-750c-4e31-a69c-915430fc3194)
   - Node 1: Equipped creature gets +1/+1 (baseline continuous-attached-fixed-characteristics-v1).
   - Node 2: Whenever equipped creature attacks, you get {E}{E} (place_player_counters).
   - Node 3: Pay {E}{E}: Choose target creature blocking equipped creature; flip a coin —
     win exiles it, loss deals 1 damage from Plasma Caster to it (CR 608.2b / 608.2h / 705.1).
     Scryfall 2024-03-08 rulings:
       * If Plasma Caster leaves the battlefield or moves to another creature before resolution,
         the ability still resolves normally using the activation-time equipped creature.
       * If the target leaves the battlefield or stops blocking the equipped creature before
         resolution, it fizzles and NO coin is flipped.
2. Rex, Cyber-Hound (7ad52f9c-48d8-486f-90b7-73ce5cb3b9db)
   - Node 1: Whenever Rex deals combat damage to a player, they mill 2 cards and you get {E}{E}.
   - Node 2: Pay {E}{E}: Exile target creature card in any graveyard with a brain counter.
     Activate only as a sorcery (CR 602.5d).
   - Node 3: Rex has all activated abilities of all cards in exile with brain counters on them.
     Scryfall 2024-03-08 rulings:
       * Gains ONLY activated abilities (never triggered or static abilities).
       * Self-reference substitution (CR 201.5b): donor card name replaced by Rex, Cyber-Hound.
3. Synth Eradicator (c68f09d8-a1eb-449b-8bf5-4251d7a14337)
   - Node 1: Haste (baseline).
   - Node 2: Whenever this creature attacks, exile top card of library; choose {E}{E} OR
     play that card this turn under normal costs and timing rules.
     Scryfall 2024-03-08 ruling: normal costs and timing rules apply (land only during
     controller's main phase with empty stack; expires at end of turn).
   - Node 3: {T}, Pay {E}{E}{E}: Deals 3 damage to any target (baseline compiled).
"""

from __future__ import annotations


import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import uuid

from tests.p2_engine_fixture import engine_fixture_database

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage import damage_proposal
from quorune.engine import CommanderEngine
from quorune.impulse_access import expire_temporary_play_permissions, temporary_play_permission_is_current
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
from quorune.rules.random_selection import flip_fixed_coin
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.tokens_counters_08_runtime import (
    PLASMA_CASTER_ATTACK_CAPABILITY,
    PLASMA_CASTER_COIN_CAPABILITY,
    PLASMA_CASTER_COIN_DEPS,
    PLASMA_CASTER_COIN_OP,
    PLASMA_CASTER_EQUIPPED_CONTEXT,
    PLASMA_CASTER_NAME,
    PLASMA_CASTER_ORACLE_ID,
    REX_BRAIN_COUNTER,
    REX_COMBAT_CAPABILITY,
    REX_COMBAT_DEPS,
    REX_COMBAT_OP,
    REX_EXILE_CAPABILITY,
    REX_EXILE_DEPS,
    REX_EXILE_OP,
    REX_NAME,
    REX_ORACLE_ID,
    REX_STATIC_CAPABILITY,
    SYNTH_ATTACK_CAPABILITY,
    SYNTH_ATTACK_DEPS,
    SYNTH_ATTACK_OP,
    SYNTH_NAME,
    SYNTH_ORACLE_ID,
    _substitute_self_reference,
    rex_brain_exile_activated_abilities,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from session_fixture_support import (
    build_predicate_promoted_session,
    pass_until_choice_or_clear as _pass_until_choice_or_clear,
)
from tests.engine_card_fixture_support import attach_engine_record_card

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_10.json"

_TARGET_ORACLE_IDS = (PLASMA_CASTER_ORACLE_ID, REX_ORACLE_ID, SYNTH_ORACLE_ID)

_NEW_CAPABILITIES = (
    (PLASMA_CASTER_ATTACK_CAPABILITY, ("counter.producer.fixed_player_effect", "trigger.placement.apnap")),
    (PLASMA_CASTER_COIN_CAPABILITY, PLASMA_CASTER_COIN_DEPS),
    (REX_COMBAT_CAPABILITY, REX_COMBAT_DEPS),
    (REX_EXILE_CAPABILITY, REX_EXILE_DEPS),
    (REX_STATIC_CAPABILITY, ()),
    (SYNTH_ATTACK_CAPABILITY, SYNTH_ATTACK_DEPS),
)


def _cloned_registry_with_sb10_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "counter.producer.fixed_player_effect")
    existing = {c["id"] for c in raw["capabilities"]}
    for cap_id, deps in _NEW_CAPABILITIES:
        if cap_id in existing:
            continue
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=list(deps), status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int = 101) -> tuple[CommanderSession, CapabilityRegistry]:
    cap_reg = _cloned_registry_with_sb10_trusted()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    ops = {
        PLASMA_CASTER_COIN_OP,
        REX_COMBAT_OP,
        REX_EXILE_OP,
        SYNTH_ATTACK_OP,
        "p2_b1_15_rex_brain_exile_activations",
    }
    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB10 Test",
        seed=seed,
        capability_registry=cap_reg,
        promote_predicate=lambda prog: (
            any(isinstance(e, dict) and e.get("op") in ops for e in prog.effects)
            or REX_STATIC_CAPABILITY in (prog.capability_dependencies or ())
            or PLASMA_CASTER_ATTACK_CAPABILITY in (prog.capability_dependencies or ())
            or (prog.oracle_id == SYNTH_ORACLE_ID and prog.event == "activate")
        ),
    )
    engine = session.engine
    engine._p2_sb10_synth = {}  # type: ignore[attr-defined]
    orig_card_record = engine.card_record

    def _card_record(card):
        oid = getattr(card, "oracle_id", None) if not isinstance(card, str) else card
        if oid in engine._p2_sb10_synth:  # type: ignore[attr-defined]
            return engine._p2_sb10_synth[oid]  # type: ignore[attr-defined]
        return orig_card_record(card)

    engine.card_record = _card_record  # type: ignore[method-assign]
    return session, cap_reg


def _attach_card(engine: CommanderEngine, record: CardRecord, seat: str, zone: str, *, ref: str | None = None) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        seat,
        zone,
        object_id=uuid.uuid4().hex,
        ref_slug_mode="simple",
        ref_suffix_mode="id_prefix6",
        require_zone=True,
        ref=ref,
    )


def _add_card(engine: CommanderEngine, name_or_oid: str, seat: str = "A", zone: str = "battlefield", *, by_oid: bool = False) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone)


def _add_real_creature(engine: CommanderEngine, seat: str, zone: str, name: str = "Grizzly Bears") -> CardInstance:
    return _add_card(engine, name, seat=seat, zone=zone)


def _set_energy(engine: CommanderEngine, seat: str, amount: int) -> None:
    engine.state.players[seat].energy = max(0, int(amount))


def _energy(engine: CommanderEngine, seat: str) -> int:
    return int(engine.state.players[seat].energy)


def _equip(engine: CommanderEngine, equipment: CardInstance, creature: CardInstance) -> None:
    if equipment.attached_to and equipment.attached_to in engine.state.cards:
        old = engine.state.cards[equipment.attached_to]
        if equipment.object_id in old.attachments:
            old.attachments.remove(equipment.object_id)
    equipment.attached_to = creature.object_id
    if equipment.object_id not in creature.attachments:
        creature.attachments.append(equipment.object_id)


def _setup_combat_block(engine: CommanderEngine, attacker: CardInstance, defender_seat: str, blocker: CardInstance) -> None:
    engine.state.step = "declare_blockers"
    engine.state.combat.attackers[attacker.object_id] = defender_seat
    engine.state.combat.attack_target_context[attacker.object_id] = {
        "target": defender_seat,
        "kind": "player",
        "defending_player": defender_seat,
    }
    attacker.attacking = defender_seat
    blocker.blocking = attacker.object_id
    engine.state.combat.blockers[attacker.object_id] = [blocker.object_id]


def _find_plasma_caster_win_loss_seeds(actor: str, target_logical_id: str) -> tuple[int, int]:
    """Find deterministic seeds producing a win and a loss for a known stack_ref."""
    win_seed = None
    loss_seed = None
    for seed in range(1, 200):
        won = flip_fixed_coin(
            seed=seed,
            instruction_key=f"p2_b1_15:plasma_caster:s-test:{target_logical_id}",
            seat=actor,
        )
        if won and win_seed is None:
            win_seed = seed
        elif not won and loss_seed is None:
            loss_seed = seed
        if win_seed is not None and loss_seed is not None:
            return win_seed, loss_seed
    raise AssertionError("Could not locate win/loss seeds")


class P2Sb10CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb10-cards.json")
        cls.trusted_reg = _cloned_registry_with_sb10_trusted()

    def test_native_rules_extension_and_wire_discovery(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(Path(_quorune_rules_native.__file__).name.startswith("_quorune_rules_native") and Path(_quorune_rules_native.__file__).suffix.lower() in {".pyd", ".so"})
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if "p2_b1_15" in h.source]
        self.assertEqual(len(handlers), 3)

    def test_compile_register_and_bind_all_three_cards(self) -> None:
        from quorune.semantic_runtime.tokens_counters_08_runtime import (
            PLASMA_CASTER_COIN_OP,
            REX_COMBAT_OP,
            REX_EXILE_OP,
        )

        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIsNotNone(hreg.describe(PLASMA_CASTER_COIN_OP))
        self.assertIsNotNone(hreg.describe(REX_COMBAT_OP))
        self.assertIsNotNone(hreg.describe(REX_EXILE_OP))
        self.assertIn(SYNTH_ATTACK_OP, creg.operations)

        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        sem = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        for rec in records:
            ir = compile_oracle_card(
                rec,
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            for node in face.nodes:
                self.assertTrue(node.lowerable, f"{rec.name} {node.node_id} not lowerable: {node.text!r}")
            progs = list(sem.programs_for_oracle(rec.oracle_id))
            self.assertGreaterEqual(len(progs), 2, f"{rec.name} missing generated programs")
            for prog in progs:
                if any(isinstance(e, dict) and e.get("op") == SYNTH_ATTACK_OP for e in prog.effects):
                    self.assertIn(SYNTH_ATTACK_OP, creg.operations)
                elif any(isinstance(e, dict) and e.get("op") == "p2_b1_15_rex_brain_exile_activations" for e in prog.effects):
                    continue
                else:
                    binding = bind_semantic_program_runtime(
                        prog,
                        capability_registry=self.trusted_reg,
                        profile="commander_review",
                    )
                    self.assertIsInstance(binding, dict)
                    self.assertEqual(binding.get("unregistered_legacy_operations", []), [])

    def test_cap_fragment_schema_valid(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-10")
        cap_ids = {c["id"] for c in doc["capabilities"]}
        expected = {cid for cid, _ in _NEW_CAPABILITIES}
        self.assertEqual(cap_ids, expected)
        for cap in doc["capabilities"]:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for bucket in ("positive_tests", "negative_tests", "interaction_tests", "multiplayer_tests", "privacy_tests", "replay_tests"):
                self.assertTrue(cap[bucket], f"{cap['id']} missing {bucket}")


def _resolve_item_via_session(session: CommanderSession, item: StackItem):
    engine = session.engine
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    return _pass_until_choice_or_clear(session)


def _resolve_triggers_via_session(session: CommanderSession, triggers: list[StackItem]):
    from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

    engine = session.engine
    enqueue_trigger_batch(engine, triggers)
    begin_pending_trigger_batch(engine)
    engine._grant_priority(engine.state.active_player)
    return _pass_until_choice_or_clear(session)


class P2Sb10PlasmaCasterEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb10-cards.json")

    def test_equipped_attack_grants_energy_and_other_attacker_does_not(self) -> None:
        session, _ = _build_session(self.db, seed=11)
        engine = session.engine
        caster = _add_card(engine, PLASMA_CASTER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        equipped = _add_real_creature(engine, "A", "battlefield", "Grizzly Bears")
        other = _add_real_creature(engine, "A", "battlefield", "Hill Giant")
        _equip(engine, caster, equipped)
        self.assertEqual(_energy(engine, "A"), 0)

        # Attack with unequipped creature -> NO energy trigger.
        triggers_other: list[StackItem] = []
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"event_id": "atk-other", "card": other.ref, "source": other.ref, "controller": "A"},
            trigger_batch=triggers_other,
        )
        self.assertFalse(any(t.source_object_id == caster.object_id for t in triggers_other))

        # Attack with equipped creature -> +2 energy trigger.
        triggers_eq: list[StackItem] = []
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"event_id": "atk-eq", "card": equipped.ref, "source": equipped.ref, "controller": "A"},
            trigger_batch=triggers_eq,
        )
        pc_triggers = [t for t in triggers_eq if t.source_object_id == caster.object_id]
        self.assertEqual(len(pc_triggers), 1)
        _resolve_triggers_via_session(session, pc_triggers)
        self.assertEqual(_energy(engine, "A"), 2)

    def test_coin_flip_win_exiles_and_loss_deals_one_damage(self) -> None:
        for want_win in (True, False):
            session, _ = _build_session(self.db, seed=1)
            engine = session.engine
            caster = _add_card(engine, PLASMA_CASTER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
            equipped = _add_real_creature(engine, "A", "battlefield", "Grizzly Bears")
            blocker = _add_real_creature(engine, "B", "battlefield", "Hill Giant")
            chosen_seed = None
            for cand in range(1, 200):
                if flip_fixed_coin(seed=cand, instruction_key=f"p2_b1_15:plasma_caster:s-pc-1:{blocker.logical_object_id}", seat="A") == want_win:
                    chosen_seed = cand
                    break
            self.assertIsNotNone(chosen_seed)
            engine.state.config = replace(engine.state.config, seed=chosen_seed)
            _equip(engine, caster, equipped)
            _set_energy(engine, "A", 2)
            _setup_combat_block(engine, equipped, "B", blocker)

            prog = next(
                p for p in engine.semantics.programs_for_oracle(PLASMA_CASTER_ORACLE_ID)
                if any(isinstance(e, dict) and e.get("op") == PLASMA_CASTER_COIN_OP for e in p.effects)
            )
            item = StackItem(
                stack_id=1,
                ref="s-pc-1",
                kind="activated_ability",
                controller="A",
                label=PLASMA_CASTER_NAME,
                source_object_id=caster.object_id,
                semantic_key=prog.key,
                targets=[blocker.ref],
                context={
                    "source_logical_object_id": caster.logical_object_id,
                    "targets_revalidated": True,
                    "target_snapshots": [{"logical_object_id": blocker.logical_object_id}],
                    PLASMA_CASTER_EQUIPPED_CONTEXT: {
                        "ref": equipped.ref,
                        "object_id": equipped.object_id,
                        "logical_object_id": equipped.logical_object_id,
                    },
                },
            )
            _resolve_item_via_session(session, item)

            if want_win:
                self.assertEqual(blocker.zone, "exile")
                self.assertEqual(blocker.marked_damage, 0)
            else:
                self.assertEqual(blocker.zone, "battlefield")
                self.assertEqual(blocker.marked_damage, 1)
            self.assertTrue(any(e.code == "coin.flip" for e in engine.state.events))
            # Replay determinism sanity check.
            self.assertTrue(authoritative_state_hash(engine.state))

    def test_ruling_equipment_removed_or_moved_still_resolves(self) -> None:
        """Scryfall 2024-03-08: Plasma Caster leaving or moving before resolution still resolves."""
        session, _ = _build_session(self.db, seed=7)
        engine = session.engine
        caster = _add_card(engine, PLASMA_CASTER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        equipped = _add_real_creature(engine, "A", "battlefield", "Grizzly Bears")
        other = _add_real_creature(engine, "A", "battlefield", "Isamaru, Hound of Konda")
        blocker = _add_real_creature(engine, "B", "battlefield", "Hill Giant")
        _equip(engine, caster, equipped)
        _setup_combat_block(engine, equipped, "B", blocker)

        prog = next(
            p for p in engine.semantics.programs_for_oracle(PLASMA_CASTER_ORACLE_ID)
            if any(isinstance(e, dict) and e.get("op") == PLASMA_CASTER_COIN_OP for e in p.effects)
        )
        item = StackItem(
            stack_id=1,
            ref="s-pc-lki",
            kind="activated_ability",
            controller="A",
            label=PLASMA_CASTER_NAME,
            source_object_id=caster.object_id,
            semantic_key=prog.key,
            targets=[blocker.ref],
            context={
                "source_logical_object_id": caster.logical_object_id,
                "targets_revalidated": True,
                "target_snapshots": [{"logical_object_id": blocker.logical_object_id}],
                PLASMA_CASTER_EQUIPPED_CONTEXT: {
                    "ref": equipped.ref,
                    "object_id": equipped.object_id,
                    "logical_object_id": equipped.logical_object_id,
                },
            },
        )
        # Move Plasma Caster to another creature before resolution.
        _equip(engine, caster, other)
        _resolve_item_via_session(session, item)
        # Must still flip a coin and either exile or deal 1 damage.
        self.assertTrue(any(e.code == "coin.flip" for e in engine.state.events))
        self.assertTrue(blocker.zone == "exile" or blocker.marked_damage == 1)

    def test_ruling_target_removed_or_unblocked_fizzles_without_flipping(self) -> None:
        """Scryfall 2024-03-08: Illegal target at resolution fizzles and NO coin is flipped."""
        session, _ = _build_session(self.db, seed=13)
        engine = session.engine
        caster = _add_card(engine, PLASMA_CASTER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        equipped = _add_real_creature(engine, "A", "battlefield", "Grizzly Bears")
        blocker = _add_real_creature(engine, "B", "battlefield", "Hill Giant")
        _equip(engine, caster, equipped)
        _setup_combat_block(engine, equipped, "B", blocker)

        prog = next(
            p for p in engine.semantics.programs_for_oracle(PLASMA_CASTER_ORACLE_ID)
            if any(isinstance(e, dict) and e.get("op") == PLASMA_CASTER_COIN_OP for e in p.effects)
        )
        item = StackItem(
            stack_id=1,
            ref="s-pc-fizzle",
            kind="activated_ability",
            controller="A",
            label=PLASMA_CASTER_NAME,
            source_object_id=caster.object_id,
            semantic_key=prog.key,
            targets=[blocker.ref],
            context={
                "source_logical_object_id": caster.logical_object_id,
                "targets_revalidated": True,
                "target_snapshots": [{"logical_object_id": blocker.logical_object_id}],
                PLASMA_CASTER_EQUIPPED_CONTEXT: {
                    "ref": equipped.ref,
                    "object_id": equipped.object_id,
                    "logical_object_id": equipped.logical_object_id,
                },
            },
        )
        # Remove blocker from combat before resolution.
        engine.state.combat.blockers[equipped.object_id].clear()
        _resolve_item_via_session(session, item)
        self.assertFalse(any(e.code == "coin.flip" for e in engine.state.events))
        self.assertEqual(blocker.zone, "battlefield")
        self.assertEqual(blocker.marked_damage, 0)


class P2Sb10RexEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb10-cards.json")

    def test_combat_damage_to_player_mills_two_and_grants_energy(self) -> None:
        session, _ = _build_session(self.db, seed=21)
        engine = session.engine
        rex = _add_card(engine, REX_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        b_lib_before = len(engine.state.players["B"].zones["library"])
        b_gy_before = len(engine.state.players["B"].zones["graveyard"])
        self.assertEqual(_energy(engine, "A"), 0)

        proposal = damage_proposal(
            engine,
            proposal_id="rex-cd-1",
            actor="A",
            source_ref=rex.ref,
            target="B",
            amount=2,
            combat=True,
            reason="combat damage",
        )
        triggers: list[StackItem] = []
        engine._dispatch_semantic_event(
            "damage.dealt",
            {
                "event_id": "rex-ev-1",
                "card": rex.ref,
                "source": rex.ref,
                "source_object_id": rex.object_id,
                "source_logical_object_id": rex.logical_object_id,
                "target": "B",
                "target_kind": "player",
                "player": "B",
                "combat": True,
                "amount": 2,
            },
            trigger_batch=triggers,
        )
        rex_triggers = [t for t in triggers if t.source_object_id == rex.object_id]
        self.assertEqual(len(rex_triggers), 1)
        _resolve_triggers_via_session(session, rex_triggers)
        self.assertEqual(len(engine.state.players["B"].zones["library"]), b_lib_before - 2)
        self.assertEqual(len(engine.state.players["B"].zones["graveyard"]), b_gy_before + 2)
        self.assertEqual(_energy(engine, "A"), 2)

    def test_noncombat_damage_does_not_trigger_mill_or_energy(self) -> None:
        session, _ = _build_session(self.db, seed=22)
        engine = session.engine
        rex = _add_card(engine, REX_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        triggers: list[StackItem] = []
        engine._dispatch_semantic_event(
            "damage.dealt",
            {
                "event_id": "rex-nc-1",
                "card": rex.ref,
                "source": rex.ref,
                "source_object_id": rex.object_id,
                "source_logical_object_id": rex.logical_object_id,
                "target": "B",
                "target_kind": "player",
                "player": "B",
                "combat": False,
                "amount": 2,
            },
            trigger_batch=triggers,
        )
        self.assertFalse(any(t.source_object_id == rex.object_id for t in triggers))

    def test_sorcery_speed_exile_from_any_graveyard_with_brain_counter(self) -> None:
        session, _ = _build_session(self.db, seed=23)
        engine = session.engine
        rex = _add_card(engine, REX_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        opp_creature = _add_real_creature(engine, "B", "graveyard", "Grizzly Bears")
        _set_energy(engine, "A", 2)

        # Verify sorcery_speed=True on Rex's compiled activation.
        ab = next(a for a in engine._activated_abilities(rex) if "brain counter" in a.oracle_line.lower())
        self.assertTrue(ab.sorcery_speed)
        self.assertEqual(ab.energy_payment, 2)

        prog = next(
            p for p in engine.semantics.programs_for_oracle(REX_ORACLE_ID)
            if any(isinstance(e, dict) and e.get("op") == REX_EXILE_OP for e in p.effects)
        )
        item = StackItem(
            stack_id=1,
            ref="s-rex-exile",
            kind="activated_ability",
            controller="A",
            label=REX_NAME,
            source_object_id=rex.object_id,
            semantic_key=prog.key,
            targets=[opp_creature.ref],
            context={
                "source_logical_object_id": rex.logical_object_id,
                "targets_revalidated": True,
                "target_snapshots": [{"logical_object_id": opp_creature.logical_object_id}],
            },
        )
        _resolve_item_via_session(session, item)
        self.assertEqual(opp_creature.zone, "exile")
        self.assertEqual(int(opp_creature.counters.get(REX_BRAIN_COUNTER, 0)), 1)

    def test_ruling_rex_gains_only_activated_abilities_with_self_reference_substitution(self) -> None:
        """Scryfall 2024-03-08: Rex gains ONLY activated abilities and substitutes self-reference."""
        self.assertEqual(
            _substitute_self_reference(
                "{T}: Draw a card, then discard a card. Put a quest counter on Arcade Gannon.",
                "Arcade Gannon",
                "Rex, Cyber-Hound",
            ),
            "{T}: Draw a card, then discard a card. Put a quest counter on Rex, Cyber-Hound.",
        )

        session, _ = _build_session(self.db, seed=24)
        engine = session.engine
        rex = _add_card(engine, REX_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        # Exile Synth Eradicator WITH a brain counter (it has Haste [static], attack trigger, and {T}, Pay {E}{E}{E} activated).
        synth_with_brain = _add_card(engine, SYNTH_ORACLE_ID, seat="B", zone="exile", by_oid=True)
        synth_with_brain.counters[REX_BRAIN_COUNTER] = 1
        # Exile a second Synth Eradicator WITHOUT a brain counter — must NOT grant duplicate abilities.
        _add_card(engine, SYNTH_ORACLE_ID, seat="C", zone="exile", by_oid=True)

        granted = rex_brain_exile_activated_abilities(engine, rex)
        self.assertEqual(len(granted), 1)
        self.assertIn("3 damage", granted[0].oracle_line)
        self.assertEqual(granted[0].energy_payment, 3)
        self.assertTrue(granted[0].tap_source)
        # Verify Rex's live _activated_abilities() includes the granted ability!
        all_rex_abs = engine._activated_abilities(rex)
        self.assertTrue(any("3 damage" in a.oracle_line for a in all_rex_abs))
        # Triggered/static abilities from the donor are never granted.
        self.assertFalse(any("Whenever" in a.oracle_line or "Haste" in a.oracle_line for a in granted))


class P2Sb10SynthEradicatorEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from common import resolve_pinned_card_db
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Registered ability", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _registered_synth_choice(self, seed, *, empty=False):
        game = self.session(seed)
        source = self.add(game.engine, SYNTH_NAME)
        source.acquired_control_turn_count = game.state.players["A"].turns_begun
        top = self.add(game.engine, "Plains", ref="private-library-top", zone="library")
        if empty:
            for oid in list(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "graveyard", log=False)
        scenario.prepare_checkpoint(self, game, source, mana={})
        if not empty:
            self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.attack(game, [(source, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertEqual("graveyard" if empty else "exile", game.state.cards[top.object_id].zone)
        self.assertEqual(0, _energy(game.engine, "A"))
        return game, top

    def test_synth_registered_attack_exiles_before_energy_decision(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                game, top = self._registered_synth_choice(12760201 + empty, empty=empty)
                request = {"action_id": "choose", "get_energy": True}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:C", request)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**request, "get_energy": 1})
                scenario.accepted_action(self, game.act, "pilot:A", request)
                self.assertEqual(2, _energy(game.engine, "A"))
                self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
                self.replay(game, load=True)

    def test_synth_registered_permission_cost_timing_and_incarnation(self):
        game, top = self._registered_synth_choice(12760204)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "get_energy": False})
        game = self.replay(game, load=True)
        card = game.state.cards[top.object_id]
        permission = card.annotations["temporary_play_permission"]
        self.assertTrue(temporary_play_permission_is_current(game.state, "A", card, permission))
        self.assertFalse(permission["without_mana_cost"])
        self.assertEqual(0, _energy(game.engine, "A"))
        command = {"action_id": "play-land:" + card.ref}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.until(game, lambda g: g.state.phase == "postcombat_main" and g.state.priority_player == "A")
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

    def test_synth_haste_energy_three_damage_and_target_recheck(self):
        for energy in (2, 3):
            with self.subTest(energy=energy):
                game = self.session(12760210 + energy)
                source = self.add(game.engine, SYNTH_NAME)
                source.acquired_control_turn_count = game.state.players["A"].turns_begun
                _set_energy(game.engine, "A", energy)
                scenario.prepare_checkpoint(self, game, source, mana={})
                command = {"action_id": "activate:" + source.ref + ":ab3", "targets": ["B"], "pay": "auto"}
                if energy == 2:
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                    continue
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertIn(command["action_id"], [a["id"] for a in actions])
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": []})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(0, _energy(game.engine, "A"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(37, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_synth_exile_price_authority_and_branch_omission(self):
        from quorune.rules.linked_landfall_play import exploration_program_dependencies
        from quorune.semantic_runtime import tokens_counters_08_runtime as owner
        from unittest.mock import patch

        original_ir = self.assert_shared_capability_required(SYNTH_ORACLE_ID, SYNTH_ATTACK_CAPABILITY)
        record = self.db.by_oracle_id(SYNTH_ORACLE_ID)
        attack, = [node for node in original_ir.faces[0].nodes if node.event == "creature.attacks"]
        self.assertTrue(attack.exact and attack.lowerable)
        self.assertEqual(record.oracle_text.splitlines()[1], attack.text)
        self.assertEqual("battlefield", attack.active_zone)
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, attack.event_condition)
        self.assertEqual(({"op": SYNTH_ATTACK_OP, "p2_b1_15_version": 1, "energy": 2},), tuple(attack.effects))
        self.assertTrue({SYNTH_ATTACK_CAPABILITY, *SYNTH_ATTACK_DEPS} <= set(attack.capability_dependencies))
        for altered in (attack.text.replace("{E}{E}", "{E}"), attack.text.replace("attacks,", "blocks,"),
                        attack.text.replace("play that card", "cast that card"), attack.text + " Draw a card."):
            self.assertNotEqual(attack.text, altered)
            changed = replace(record, oracle_text=record.oracle_text.replace(attack.text, altered))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertFalse(any(SYNTH_ATTACK_CAPABILITY in node.capability_dependencies
                                 or any(effect.get("op") == SYNTH_ATTACK_OP for effect in node.effects)
                                 for face in ir.faces for node in face.nodes), altered)
        game, top = self._registered_synth_choice(12760220)
        program, = game.engine.semantics.programs_for_oracle(SYNTH_ORACLE_ID, event="creature.attacks")
        self.assertIn(SYNTH_ATTACK_CAPABILITY, exploration_program_dependencies(program))
        for change in ({"event": "land.enter"}, {"event_condition": None},
                       {"effects": [{**program.effects[0], "energy": 1}]}):
            with self.assertRaises(ValueError):
                exploration_program_dependencies(replace(program, **change))
        original = owner.execute_synth_attack_exile_choice_intent
        with patch.object(owner, "execute_synth_attack_exile_choice_intent", return_value={}) as omitted:
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "get_energy": True})
            self.assertEqual(1, omitted.call_count)
            self.assertEqual(0, _energy(game.engine, "A"))
        self.assertIs(original, owner.execute_synth_attack_exile_choice_intent)
        self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
        game, _ = self._registered_synth_choice(12760220)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "get_energy": True})
        self.assertEqual(2, _energy(game.engine, "A"))

    def test_attack_exiles_top_choose_energy_vs_play_this_turn(self) -> None:
        # Branch 1: choose get_energy=True -> +2 energy, NO play permission.
        s1, _ = _build_session(self.db, seed=31)
        e1 = s1.engine
        synth1 = _add_card(e1, SYNTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        top1_id = e1.state.players["A"].zones["library"][-1]
        top1 = e1.state.cards[top1_id]
        triggers1: list[StackItem] = []
        e1._dispatch_semantic_event(
            "creature.attacks",
            {"event_id": "synth-atk-1", "card": synth1.ref, "source": synth1.ref, "controller": "A"},
            trigger_batch=triggers1,
        )
        self.assertEqual(len(triggers1), 1)
        _resolve_triggers_via_session(session=s1, triggers=triggers1)
        dec1 = e1.state.pending_decision
        self.assertIsNotNone(dec1)
        self.assertEqual(dec1.kind, "semantic.choice")
        res1 = s1.act(s1.pending_principals()[0], {"action_id": "choose", "get_energy": True})
        self.assertTrue(res1.ok, res1.summary)
        self.assertEqual(top1.zone, "exile")
        self.assertEqual(_energy(e1, "A"), 2)
        self.assertNotIn("temporary_play_permission", top1.annotations)

        # Branch 2: choose get_energy=False -> 0 energy, temporary_play_permission granted for end_of_turn.
        s2, _ = _build_session(self.db, seed=31)
        e2 = s2.engine
        synth2 = _add_card(e2, SYNTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        top2_id = e2.state.players["A"].zones["library"][-1]
        top2 = e2.state.cards[top2_id]
        triggers2: list[StackItem] = []
        e2._dispatch_semantic_event(
            "creature.attacks",
            {"event_id": "synth-atk-2", "card": synth2.ref, "source": synth2.ref, "controller": "A"},
            trigger_batch=triggers2,
        )
        _resolve_triggers_via_session(s2, triggers2)
        res2 = s2.act(s2.pending_principals()[0], {"action_id": "choose", "get_energy": False})
        self.assertTrue(res2.ok, res2.summary)
        self.assertEqual(top2.zone, "exile")
        self.assertEqual(_energy(e2, "A"), 0)
        perm = top2.annotations.get("temporary_play_permission")
        self.assertIsNotNone(perm)
        self.assertTrue(temporary_play_permission_is_current(e2.state, "A", top2, perm))

    def test_ruling_exiled_land_follows_normal_timing_and_expires_eot(self) -> None:
        """Scryfall 2024-03-08: Normal costs and timing rules apply; permission expires EOT."""
        session, _ = _build_session(self.db, seed=32)
        engine = session.engine
        synth = _add_card(engine, SYNTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        # Put a Plains on top of A's library.
        plains = _add_card(engine, "Plains", seat="A", zone="library")
        triggers: list[StackItem] = []
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"event_id": "synth-atk-land", "card": synth.ref, "source": synth.ref, "controller": "A"},
            trigger_batch=triggers,
        )
        _resolve_triggers_via_session(session, triggers)
        res = session.act(session.pending_principals()[0], {"action_id": "choose", "get_energy": False})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(plains.zone, "exile")
        perm = plains.annotations.get("temporary_play_permission")
        self.assertIsNotNone(perm)
        self.assertTrue(perm.get("allow_land"))
        self.assertFalse(perm.get("without_mana_cost"))

        # Expire at end of turn -> permission cleared.
        expire_temporary_play_permissions(engine.state, active_player=engine.state.active_player)
        self.assertNotIn("temporary_play_permission", plains.annotations)

    def test_haste_and_tap_pay_three_energy_deals_three_damage(self) -> None:
        session, _ = _build_session(self.db, seed=33)
        engine = session.engine
        synth = _add_card(engine, SYNTH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        synth.entered_battlefield_turn_sequence = engine.state.turn_sequence
        self.assertIn("Haste", engine._effective_card_data(synth).get("keywords", ()))
        _set_energy(engine, "A", 3)
        b_life_before = engine.state.players["B"].life

        prog = next(p for p in engine.semantics.programs_for_oracle(SYNTH_ORACLE_ID) if p.event == "activate")
        item = StackItem(
            stack_id=1,
            ref="s-synth-bolt",
            kind="activated_ability",
            controller="A",
            label=SYNTH_NAME,
            source_object_id=synth.object_id,
            semantic_key=prog.key,
            targets=["B"],
            context={"source_logical_object_id": synth.logical_object_id, "targets_revalidated": True},
        )
        _resolve_item_via_session(session, item)
        self.assertEqual(engine.state.players["B"].life, b_life_before - 3)


if __name__ == "__main__":
    unittest.main()
