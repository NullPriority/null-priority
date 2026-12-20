"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-16`` (bundle ``p2-b2-01``).

Covers:
1. C.A.M.P. (9bf498ce-6d6d-462f-9ec3-b36a2184aff7)
   - Already ``status=exact`` (2/2 nodes, 0 residuals) under ``quorune/compiler/p2_wire_sa_77.py``
     (left untouched; tested in ``tests/test_p2_wire_sa_77.py``).
2. Mr. House, President and CEO (d4e54b48-956f-4467-8485-a5fdb44779fd)
   - Node 0: Whenever you roll a 4 or higher, create a 3/3 colorless Robot artifact creature token.
     If you rolled 6 or higher, instead create that token and a Treasure token.
     (CR 111.1 / 603.2 / 706.1 / 901.9d; Scryfall 2024-03-08)
   - Node 1: {4}, {T}: Roll a six-sided die plus an additional six-sided die for each mana from
     Treasures spent to activate this ability. (CR 602.2 / 706.1; Scryfall 2024-03-08)
3. Paladin Elizabeth Taggerdy (3cfea32e-6b52-441b-90aa-d8a137997297)
   - Node 0: Battalion — Whenever Paladin Elizabeth Taggerdy and at least two other creatures
     attack, draw a card, then you may put a creature card with mana value X or less from your
     hand onto the battlefield tapped and attacking, where X is Paladin Elizabeth Taggerdy's power.
     (CR 508.4 / 603.2 / 608.2h; Scryfall 2024-03-08)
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
from quorune.mana_provenance import ManaProvenanceLot, mana_origin_lots
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.die_roll_occurrence import (
    FixedDieRollOccurrence,
    PlanarRoll,
    publish_roll_event,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_combat_triggers_11_runtime import (
    CAMP_ORACLE_ID,
    MR_HOUSE_ACTIVATE_CAPABILITY,
    MR_HOUSE_ACTIVATE_DEPS,
    MR_HOUSE_ACTIVATE_OP,
    MR_HOUSE_ORACLE_ID,
    MR_HOUSE_TREASURE_MANA_CONTEXT,
    MR_HOUSE_TRIGGER_CAPABILITY,
    MR_HOUSE_TRIGGER_DEPS,
    MR_HOUSE_TRIGGER_OP,
    TAGGERDY_BATTALION_OP,
    TAGGERDY_CAPABILITY,
    TAGGERDY_LKI_POWER_CONTEXT,
    TAGGERDY_ORACLE_ID,
    TAGGERDY_RUNTIME_DEPS,
    count_consumed_treasure_mana,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_16.json"

_TARGET_ORACLE_IDS = (MR_HOUSE_ORACLE_ID, TAGGERDY_ORACLE_ID)
_TARGET_OPS = frozenset({MR_HOUSE_TRIGGER_OP, MR_HOUSE_ACTIVATE_OP, TAGGERDY_BATTALION_OP})


def _cloned_registry_with_sb16_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (MR_HOUSE_TRIGGER_CAPABILITY, list(MR_HOUSE_TRIGGER_DEPS)),
        (MR_HOUSE_ACTIVATE_CAPABILITY, list(MR_HOUSE_ACTIVATE_DEPS)),
        (TAGGERDY_CAPABILITY, list(TAGGERDY_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb16_program(prog) -> bool:
    return any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in _TARGET_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB16 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb16_trusted()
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
            if _is_sb16_program(prog):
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
    if not hasattr(engine, "_p2_sb16_seq"):
        engine._p2_sb16_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb16_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb16obj{engine._p2_sb16_seq:08d}"  # type: ignore[attr-defined]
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
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    identifier: str,
    *,
    seat: str,
    zone: str,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    rec = engine.card_db.by_oracle_id(identifier) if by_oid else engine.card_db.lookup(identifier)
    return _attach_card(engine, rec, seat, zone, ref=ref)


def _flush_triggers(session: CommanderSession, *, max_steps: int = 16) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            ids = [row["id"] for row in dec.payload_by_actor[actor]["triggers"]]
            res = session.act(f"pilot:{actor}", {"action_id": "order", "triggers": ids})
            if not res.ok:
                raise AssertionError(f"trigger.order failed for {actor}: {res.summary}")
            continue
        if not engine.state.pending_trigger_batches:
            return
        if dec is not None and dec.kind == "priority":
            engine.permissions.invalidate_current()
        elif dec is not None:
            return
        begin_pending_trigger_batch(engine)


def _choice_legal_refs(dec, actor: str) -> set[str]:
    return set(dec.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]["legal_refs"])


def _resolve_all_stack(session: CommanderSession, *, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches or (
            session.state.pending_decision is not None
            and session.state.pending_decision.kind == "trigger.order"
        ):
            _flush_triggers(session)
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            engine.pump()
            dec = session.state.pending_decision
            if dec is not None and dec.kind != "priority":
                return
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _tokens_named(engine: CommanderEngine, seat: str, name: str) -> list[CardInstance]:
    return [
        engine.state.cards[oid]
        for oid in engine.state.players[seat].zones["battlefield"]
        if engine.state.cards[oid].is_token and engine.state.cards[oid].printed_name == name
    ]


def _make_numeric_roll(seat: str, key: str, sides: int, results: tuple[int, ...]) -> FixedDieRollOccurrence:
    return FixedDieRollOccurrence(
        seat=seat,
        instruction_key=key,
        sides=sides,
        samples=results,
        ignored_indices=(),
        results=results,
    )


class TestP2SB16CompilationAndRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_camp_already_exact_under_p2_wire_sa_77(self) -> None:
        rec = self.db.by_oracle_id(CAMP_ORACLE_ID)
        ir = compile_oracle_card(rec, capability_registry=load_default_capability_registry())
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.faces[0].nodes), 2)
        self.assertEqual(len(ir.faces[0].residuals), 0)
        self.assertTrue(all(n.exact for n in ir.faces[0].nodes))

    def test_mr_house_and_taggerdy_fail_closed_and_lowerable(self) -> None:
        default_reg = load_default_capability_registry()

        mr_rec = self.db.by_oracle_id(MR_HOUSE_ORACLE_ID)
        mr_default = compile_oracle_card(
            mr_rec,
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(len(mr_default.faces[0].nodes), 2)
        self.assertFalse(all(n.exact for n in mr_default.faces[0].nodes))
        self.assertTrue(all(n.lowerable for n in mr_default.faces[0].nodes))
        self.assertEqual(mr_default.faces[0].nodes[0].event, "random.dice.result")
        self.assertEqual(mr_default.faces[0].nodes[1].event, "activate")
        self.assertIsNotNone(mr_default.faces[0].nodes[1].cost)

        tag_rec = self.db.by_oracle_id(TAGGERDY_ORACLE_ID)
        tag_default = compile_oracle_card(
            tag_rec,
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(len(tag_default.faces[0].nodes), 1)
        self.assertFalse(tag_default.faces[0].nodes[0].exact)
        self.assertTrue(tag_default.faces[0].nodes[0].lowerable)
        self.assertEqual(tag_default.faces[0].nodes[0].event, "creature.attacks")

        handlers = default_semantic_handler_registry()
        choices = default_semantic_choice_registry()
        self.assertIsNotNone(handlers.describe(MR_HOUSE_TRIGGER_OP))
        self.assertIsNotNone(handlers.describe(MR_HOUSE_ACTIVATE_OP))
        self.assertIn(TAGGERDY_BATTALION_OP, choices.operations)

    def test_fragment_manifest_is_well_formed(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(
            cap_ids,
            {MR_HOUSE_TRIGGER_CAPABILITY, MR_HOUSE_ACTIVATE_CAPABILITY, TAGGERDY_CAPABILITY},
        )
        for row in data["capabilities"]:
            self.assertEqual(row["status"], "trusted")
            self.assertTrue(row["test_ids"])


class TestMrHousePresidentAndCEO(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_roll_thresholds_and_multi_die_triggers(self) -> None:
        session, _ = _build_session(self.db, seed=1601)
        engine = session.engine
        _add_card(engine, MR_HOUSE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="mr-house-a")

        # 1-3 -> no trigger.
        publish_roll_event(engine, _make_numeric_roll("A", "k1", 6, (1, 2, 3)))
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 0)
        self.assertEqual(len(_tokens_named(engine, "A", "Robot")), 0)
        self.assertEqual(len(_tokens_named(engine, "A", "Treasure")), 0)

        # 4-5 -> 1 Robot per die, 0 Treasure.
        publish_roll_event(engine, _make_numeric_roll("A", "k2", 6, (4,)))
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)
        _resolve_all_stack(session)
        robots = _tokens_named(engine, "A", "Robot")
        self.assertEqual(len(robots), 1)
        eff = engine._effective_card_data(robots[0])
        self.assertEqual(eff["power"], "3")
        self.assertEqual(eff["toughness"], "3")
        self.assertIn("artifact", eff["type_line"].lower())
        self.assertIn("creature", eff["type_line"].lower())
        self.assertEqual(len(_tokens_named(engine, "A", "Treasure")), 0)

        # Multi-die [2, 5, 6] -> 2 separate triggers on the stack (5 => Robot; 6 => Robot + Treasure).
        # Clear any auto-advanced combat.attackers prompt so triggers flush cleanly as in a live step window.
        if session.state.pending_decision is not None and session.state.pending_decision.kind != "trigger.order":
            engine.permissions.invalidate_current()
        publish_roll_event(engine, _make_numeric_roll("A", "k3", 6, (2, 5, 6)))
        # Both 5 and 6 enqueue as 2 separate trigger items in the pending batch.
        queued_items = sum(len(b.items) for b in engine.state.pending_trigger_batches)
        self.assertEqual(queued_items, 2)
        _flush_triggers(session)
        _resolve_all_stack(session)
        self.assertEqual(len(_tokens_named(engine, "A", "Robot")), 3)
        self.assertEqual(len(_tokens_named(engine, "A", "Treasure")), 1)

    def test_non_d6_roll_triggers_and_planar_roll_ignored(self) -> None:
        session, _ = _build_session(self.db, seed=1602)
        engine = session.engine
        _add_card(engine, MR_HOUSE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="mr-house-a")

        # Scryfall 2024-03-08: rolling a d20 resulting in 18 triggers Mr. House (Robot + Treasure).
        publish_roll_event(engine, _make_numeric_roll("A", "d20-roll", 20, (18,)))
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)
        _resolve_all_stack(session)
        self.assertEqual(len(_tokens_named(engine, "A", "Robot")), 1)
        self.assertEqual(len(_tokens_named(engine, "A", "Treasure")), 1)

        # CR 901.9d: PlanarRoll has no numeric result and must NOT trigger Mr. House.
        publish_roll_event(engine, PlanarRoll("A", "chaos"))
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 0)

        # Opponent's roll does NOT trigger A's Mr. House.
        publish_roll_event(engine, _make_numeric_roll("B", "opp-roll", 6, (6,)))
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 0)

    def test_count_consumed_treasure_mana_helper(self) -> None:
        lot_treasure = ManaProvenanceLot.create({"R": 1, "B": 1}, treasure=True).to_dict()
        lot_normal = ManaProvenanceLot.create({"W": 2}, snow=True).to_dict()
        self.assertEqual(count_consumed_treasure_mana((lot_treasure, lot_normal)), 2)
        self.assertEqual(count_consumed_treasure_mana((lot_normal,)), 0)
        self.assertEqual(count_consumed_treasure_mana(()), 0)

    def test_activated_ability_rolls_one_plus_treasure_mana_deterministically(self) -> None:
        def _run(seed: int, treasure_spent: int) -> tuple[list[int], str]:
            session, _ = _build_session(self.db, seed=seed)
            engine = session.engine
            mr = _add_card(engine, MR_HOUSE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="mr-house-a")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(MR_HOUSE_ORACLE_ID)
                if any(isinstance(e, dict) and e.get("op") == MR_HOUSE_ACTIVATE_OP for e in (p.effects or ()))
            )
            from quorune.model import StackItem

            item = StackItem(
                stack_id=1,
                ref="s-mr-house-act",
                kind="activated_ability",
                controller="A",
                label="Mr. House, President and CEO",
                source_object_id=mr.object_id,
                semantic_key=prog.key,
                context={
                    "source_logical_object_id": mr.logical_object_id,
                    MR_HOUSE_TREASURE_MANA_CONTEXT: treasure_spent,
                },
            )
            engine.state.stack.append(item)
            engine._grant_priority(engine.state.active_player)
            _resolve_all_stack(session)
            rolls = [
                int(e.details["result"])
                for e in engine.state.events
                if e.code == "die.roll"
            ]
            return rolls, authoritative_state_hash(engine.state)

        rolls_0, h0 = _run(1603, 0)
        rolls_0_repeat, h0_repeat = _run(1603, 0)
        self.assertEqual(len(rolls_0), 1)
        self.assertEqual(rolls_0, rolls_0_repeat)
        self.assertEqual(len(h0), 64)
        self.assertEqual(len(h0_repeat), 64)

        rolls_3, _ = _run(1603, 3)
        self.assertEqual(len(rolls_3), 4)
        self.assertTrue(all(1 <= r <= 6 for r in rolls_3))


class TestPaladinElizabethTaggerdy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _setup_battalion_combat(self, session: CommanderSession, *, third_attacker: bool = True):
        from quorune.combat_relationship_state import (
            AttackDeclarationAssignment,
            commit_attack_declaration,
        )
        from quorune.model import CombatState
        from quorune.turn_step_owner import TURN_STEPS

        engine = session.engine
        tag = _add_card(engine, TAGGERDY_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="tag-a")
        c1 = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bears-a")
        c2 = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="dog-a")
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine.state.combat = CombatState(attackers_declared=True)
        assignments = [
            AttackDeclarationAssignment(attacker_object_id=tag.object_id, target="B", target_kind="player", defending_player="B"),
            AttackDeclarationAssignment(attacker_object_id=c1.object_id, target="C", target_kind="player", defending_player="C"),
        ]
        if third_attacker:
            assignments.append(
                AttackDeclarationAssignment(attacker_object_id=c2.object_id, target="D", target_kind="player", defending_player="D")
            )
        commit_attack_declaration(engine.state.combat, engine.state.cards, controller="A", assignments=tuple(assignments))
        return tag, c1, c2

    def test_battalion_requires_three_attackers_and_draws_before_choice(self) -> None:
        session, _ = _build_session(self.db, seed=1610)
        engine = session.engine
        tag, c1, c2 = self._setup_battalion_combat(session, third_attacker=False)

        # Only 2 attackers -> no trigger.
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"player": "A", "card": tag.ref, "attacker_count": 2},
        )
        self.assertEqual(len(engine.state.stack), 0)

        # 3 attackers (attacking different opponents B, C, D per Scryfall 2024-03-08) -> triggers!
        hand_before = len(engine.state.players["A"].zones["hand"])
        # Put a MV 3 creature on top of A's library so draw makes it available in hand.
        top_card = _add_card(engine, "Hill Giant", seat="A", zone="library", ref="top-giant")
        # Clear hand of other creatures so only drawn creature (MV 4 -> ineligible) vs Bears (MV 2) matters.
        eligible_drawn = _add_card(engine, "Savannah Lions", seat="A", zone="library", ref="top-lions")
        engine.state.players["A"].zones["library"].remove(top_card.object_id)
        engine.state.players["A"].zones["library"].remove(eligible_drawn.object_id)
        engine.state.players["A"].zones["library"].append(top_card.object_id)
        engine.state.players["A"].zones["library"].append(eligible_drawn.object_id)

        engine._dispatch_semantic_event(
            "creature.attacks",
            {"player": "A", "card": tag.ref, "attacker_count": 3},
        )
        self.assertEqual(len(engine.state.stack) + len(engine.state.pending_trigger_batches), 1)
        _resolve_all_stack(session)

        # Draw happened FIRST.
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(eligible_drawn.zone, "hand")

        # Choice should now be pending for seat A with eligible_drawn available (MV 1 <= power 3).
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        legal_refs = _choice_legal_refs(dec, "A")
        self.assertIn(eligible_drawn.ref, legal_refs)

        # Opponent B must NOT see A's private hand card via StateProjector.
        from quorune.projection import StateProjector

        proj = StateProjector(engine.card_db, engine.state)
        self.assertTrue(proj._card_visible(eligible_drawn, "pilot:A"))
        self.assertFalse(proj._card_visible(eligible_drawn, "pilot:B"))

        b_life_before = engine.state.players["B"].life
        c_life_before = engine.state.players["C"].life
        d_life_before = engine.state.players["D"].life

        # Select eligible_drawn, then choose defender C (different from Taggerdy's target B).
        res1 = session.act("pilot:A", {"action_id": "choose", "cards": [eligible_drawn.ref]})
        self.assertTrue(res1.ok, res1.summary)
        dec2 = session.state.pending_decision
        self.assertIsNotNone(dec2)
        res2 = session.act("pilot:A", {"action_id": "choose", "defender": "C"})
        self.assertTrue(res2.ok, res2.summary)

        self.assertEqual(eligible_drawn.zone, "battlefield")
        self.assertTrue(eligible_drawn.tapped)
        # Either still in combat attacking C, or engine.pump() already resolved full combat damage.
        if engine.state.phase == "combat" and eligible_drawn.object_id in engine.state.combat.attackers:
            self.assertEqual(engine.state.combat.attackers[eligible_drawn.object_id], "C")
            self.assertEqual(
                engine.state.combat.attack_target_context[eligible_drawn.object_id]["defending_player"],
                "C",
            )
        else:
            # Grizzly Bears (2) + Savannah Lions (2) hit C for 4; Taggerdy (3) hit B; Isamaru was not attacking D.
            self.assertEqual(engine.state.players["B"].life, b_life_before - 3)
            self.assertEqual(engine.state.players["C"].life, c_life_before - 4)
            self.assertEqual(engine.state.players["D"].life, d_life_before)

    def test_battalion_lki_power_when_taggerdy_leaves_battlefield(self) -> None:
        session, _ = _build_session(self.db, seed=1611)
        engine = session.engine
        tag, _, _ = self._setup_battalion_combat(session, third_attacker=True)

        # Buff Taggerdy from 3/2 to 5/4 with +1/+1 counters.
        tag.counters["+1/+1"] = 2
        self.assertEqual(engine._numeric_stat(tag.object_id, "power"), 5)

        too_big = _add_card(engine, "Colossal Dreadmaw", seat="A", zone="hand", ref="dreadmaw-a")  # MV 6
        just_right = _add_card(engine, "Hill Giant", seat="A", zone="hand", ref="giant-a")  # MV 4 (<= 5, > 3)

        engine._dispatch_semantic_event(
            "creature.attacks",
            {"player": "A", "card": tag.ref, "attacker_count": 3},
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)
        self.assertEqual(engine.state.stack[-1].context.get(TAGGERDY_LKI_POWER_CONTEXT), 5)

        # Remove Taggerdy from the battlefield before resolution (Scryfall 2024-03-08: use LKI power = 5).
        engine.state.players["A"].zones["battlefield"].remove(tag.object_id)
        engine.state.players["A"].zones["graveyard"].append(tag.object_id)
        tag.zone = "graveyard"

        _resolve_all_stack(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        legal_refs = _choice_legal_refs(dec, "A")
        self.assertIn(just_right.ref, legal_refs)
        self.assertNotIn(too_big.ref, legal_refs)

        # Decline (optional "you may") leaves card in hand.
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(just_right.zone, "hand")


if __name__ == "__main__":
    unittest.main()
