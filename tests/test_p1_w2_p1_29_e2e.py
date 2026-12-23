"""Live E2E tests for P1-29: Memory Vampire combat-damage dispatch, Unbound Flourishing & Ashling effect ops."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
import unittest

from common import keep_all, resolve_pinned_card_db
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.carddb import CardDatabase
from quorune.damage import DamageBatchResult, DamageEvent
from inherited_composition_fixture import InheritedNativeFixture
from quorune.rules.capabilities import load_default_capability_registry
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_contracts import effect_family_contract
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.ashling_the_limitless import (
    ASHLING_EFFECT_HANDLERS,
    ASHLING_NAME,
    END_STEP_PAYMENT_COST_TEXT,
    END_STEP_PAYMENT_OPERATION,
    TOKEN_COPY_OPERATION,
    apply_ashling_token_copy_effect,
)
from quorune.rules.memory_vampire import (
    MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
    MEMORY_VAMPIRE_OPERATION,
    MEMORY_VAMPIRE_ORACLE_ID,
    MemoryVampireTriggerBinding,
    memory_vampire_combat_trigger_items,
    resolve_memory_vampire_evidence_step,
    resolve_memory_vampire_mill,
    resolve_memory_vampire_reflexive_cast,
)
from quorune.rules.unbound_flourishing import (
    COPY_MARKER_FIELD,
    COPY_X_OPERATION,
    DOUBLE_X_OPERATION,
    UNBOUND_FLOURISHING_EFFECT_HANDLERS,
    UNBOUND_NAME,
    apply_unbound_flourishing_copy_x_effect,
    apply_unbound_flourishing_double_x_effect,
)
from quorune.semantic_runtime import default_semantic_interpreter
from quorune.semantics import SemanticProgram, VALID_EFFECT_OPERATIONS
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


def _install_pinned_db_lookup(engine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    orig_record = engine.card_record

    def _by_oracle_id(oracle_id: str):
        try:
            return orig_db.by_oracle_id(oracle_id)
        except KeyError:
            return db.by_oracle_id(oracle_id)

    def _require_oracle_id(oracle_id: str):
        try:
            return orig_db.require_oracle_id(oracle_id)
        except KeyError:
            return db.require_oracle_id(oracle_id)

    def _record(card):
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    class _CompositeCardDb:
        def __getattr__(self, name: str):
            return getattr(orig_db, name)

        by_oracle_id = staticmethod(_by_oracle_id)
        require_oracle_id = staticmethod(_require_oracle_id)

    engine.card_db = _CompositeCardDb()
    engine.card_record = _record


def _make_deck(name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [
            DeckEntry("Kenrith, the Returned King", 1, "commander"),
            DeckEntry("Memory Vampire", 1),
            DeckEntry("Ashling, the Limitless", 1),
            DeckEntry("Unbound Flourishing", 1),
            DeckEntry("Flamekin Harbinger", 1),
            DeckEntry("Endless One", 1),
            DeckEntry("Blaze", 1),
            DeckEntry("Grizzly Bears", 1),
            DeckEntry("Hill Giant", 1),
            DeckEntry("Shivan Dragon", 1),
            DeckEntry("Lightning Bolt", 1),
            DeckEntry("Forest", 15),
            DeckEntry("Island", 10),
            DeckEntry("Mountain", 15),
            DeckEntry("Plains", 10),
            DeckEntry("Swamp", 10),
        ],
        ["Kenrith, the Returned King"],
    )


def _make_session(db: CardDatabase, seed: int) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {"A": _make_deck("P129-A"), "B": _make_deck("P129-B")},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        ),
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.active_player = "A"
    engine.state.priority_player = "A"
    engine.state.phase = "combat"
    engine.state.step = "combat_damage"
    engine.state.stack.clear()
    _install_pinned_db_lookup(engine, db)
    return session


def _place_card(
    engine,
    db: CardDatabase,
    name: str,
    *,
    seat: str,
    zone: str,
    ref: str,
    phased_out: bool = False,
    is_token: bool = False,
) -> CardInstance:
    rec = db.lookup(name, fuzzy=False)
    assert rec is not None, f"Card not found in pinned DB: {name}"
    oid = f"p129:{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        zone_timestamp=engine._next_zone_timestamp(),
        phased_out=phased_out,
        known_to=list(engine.seats) if zone in {"battlefield", "graveyard", "exile"} else [seat],
        revealed_to=list(engine.seats) if zone == "battlefield" else [],
    )
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(oid)
    return card


def _damage_event(
    source: CardInstance,
    *,
    target: str = "B",
    target_kind: str = "player",
    target_object_id: str | None = None,
    target_logical_object_id: str | None = None,
    assigned_amount: int = 4,
    dealt_amount: int = 4,
    prevented_amount: int = 0,
    combat: bool = True,
    source_logical_object_id: str | None = None,
) -> DamageEvent:
    return DamageEvent(
        source=source.ref,
        source_object_id=source.object_id,
        source_logical_object_id=source_logical_object_id or source.logical_object_id,
        source_oracle_id=source.oracle_id,
        source_commander_designation_id=None,
        source_controller=source.controller,
        source_owner=source.owner,
        source_types=("creature",),
        source_subtypes=("vampire",),
        source_colors=("U", "B"),
        source_keywords=("flying",),
        source_is_commander=False,
        target=target,
        target_kind=target_kind,
        target_object_id=target_object_id,
        target_controller=target if target_kind == "player" else "B",
        target_types=() if target_kind == "player" else ("creature",),
        target_subtypes=(),
        assigned_amount=assigned_amount,
        dealt_amount=dealt_amount,
        prevented_amount=prevented_amount,
        combat=combat,
        target_logical_object_id=target_logical_object_id,
        source_zone=source.zone,
    )


class P1W2P129E2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pinned_db = CardDatabase(PINNED_DB)

    # ------------------------------------------------------------------
    # Legacy binding invariants. The live session below exercises native damage dispatch.
    # ------------------------------------------------------------------

    def test_p1_29_memory_vampire_binding_mill_and_payment(self) -> None:
        session = _make_session(self.pinned_db, 20262901)
        engine = session.engine
        vampire = _place_card(engine, self.pinned_db, "Memory Vampire", seat="A", zone="battlefield", ref="MV1")
        self.assertEqual(vampire.oracle_id, MEMORY_VAMPIRE_ORACLE_ID)

        # Evidence cards in A's graveyard: Shivan Dragon (6) + Hill Giant (4) = 10 >= 9
        ev1 = _place_card(engine, self.pinned_db, "Shivan Dragon", seat="A", zone="graveyard", ref="EV1")
        ev2 = _place_card(engine, self.pinned_db, "Hill Giant", seat="A", zone="graveyard", ref="EV2")
        # Defending player B's library has 3 cards on top to mill (top is last index)
        lib_b1 = _place_card(engine, self.pinned_db, "Mountain", seat="B", zone="library", ref="LB1")
        lib_b2 = _place_card(engine, self.pinned_db, "Lightning Bolt", seat="B", zone="library", ref="LB2")
        lib_b3 = _place_card(engine, self.pinned_db, "Forest", seat="B", zone="library", ref="LB3")
        lib_b = engine.state.players["B"].zones["library"]
        for card in (lib_b1, lib_b2, lib_b3):
            lib_b.remove(card.object_id)
        lib_b.extend([lib_b1.object_id, lib_b2.object_id, lib_b3.object_id])

        ev = _damage_event(vampire, target="B", assigned_amount=2, dealt_amount=2, combat=True)
        result = DamageBatchResult(
            events=(ev,),
            changed_objects=(),
            changed_players=("B",),
            lifelink_gains=(),
            event_batch_id="batch:p129-mv-1",
        )
        trigger_batch = memory_vampire_combat_trigger_items(engine, result.events)
        mv_items = [
            item
            for item in trigger_batch
            if isinstance(item, StackItem)
            and item.semantic_key == f"{MEMORY_VAMPIRE_OPERATION}:combat_damage"
        ]
        self.assertEqual(len(mv_items), 1)
        trig = mv_items[0]
        self.assertEqual(trig.kind, "triggered_ability")
        self.assertEqual(trig.controller, "A")
        self.assertEqual(trig.source_object_id, vampire.object_id)
        self.assertEqual(trig.context["op"], MEMORY_VAMPIRE_OPERATION)
        self.assertEqual(trig.context["defending_player"], "B")
        self.assertEqual(trig.context["damage_amount"], 2)
        self.assertEqual(trig.context["source_ref"], vampire.ref)
        self.assertEqual(trig.context["source_logical_object_id"], vampire.logical_object_id)

        # Privacy check: emitted trigger context contains only public combat facts
        forbidden_keys = {"library", "hand", "legal_refs", "evidence_refs", "milled_refs"}
        self.assertTrue(forbidden_keys.isdisjoint(trig.context.keys()))

        # Feed emitted binding directly into mill -> collect evidence 9 -> reflexive cast
        binding = MemoryVampireTriggerBinding.from_dict(trig.context["memory_vampire_binding"])
        mill_res = resolve_memory_vampire_mill(engine, binding, ("B",))
        self.assertEqual(set(mill_res.milled_by_player["B"]), {lib_b3.ref, lib_b2.ref})
        self.assertEqual(lib_b1.zone, "library")
        self.assertEqual(lib_b2.zone, "graveyard")
        self.assertEqual(lib_b3.zone, "graveyard")

        evidence_res = resolve_memory_vampire_evidence_step(
            engine,
            binding,
            selected_evidence_refs=(ev1.ref, ev2.ref),
        )
        self.assertTrue(evidence_res.evidence_collected)
        self.assertIsNotNone(evidence_res.reflexive_offer)
        # Privacy: opponent sees empty reflexive offer; controller sees only nonland Lightning Bolt
        self.assertEqual(evidence_res.reflexive_offer.choice_view("B"), {})
        self.assertEqual(evidence_res.reflexive_offer.legal_refs, (lib_b2.ref,))
        self.assertNotIn(lib_b3.ref, evidence_res.reflexive_offer.legal_refs)

        desc = resolve_memory_vampire_reflexive_cast(
            engine,
            evidence_res.reflexive_offer,
            actor="A",
            action="cast",
            target_ref=lib_b2.ref,
        )
        self.assertIsNotNone(desc)
        self.assertTrue(desc.without_paying_mana_cost)
        self.assertEqual(desc.evidence_paid, MEMORY_VAMPIRE_EVIDENCE_AMOUNT)

    def test_p1_29_memory_vampire_binding_exclusions(self) -> None:
        session = _make_session(self.pinned_db, 20262902)
        engine = session.engine
        vampire = _place_card(engine, self.pinned_db, "Memory Vampire", seat="A", zone="battlefield", ref="MV_EXC")
        bears = _place_card(engine, self.pinned_db, "Grizzly Bears", seat="A", zone="battlefield", ref="GB_EXC")
        defender_creature = _place_card(engine, self.pinned_db, "Hill Giant", seat="B", zone="battlefield", ref="HG_EXC")

        cases = (
            ("non_combat", _damage_event(vampire, combat=False, dealt_amount=4)),
            ("prevented_zero", _damage_event(vampire, combat=True, dealt_amount=0, prevented_amount=4)),
            (
                "permanent_target",
                _damage_event(
                    vampire,
                    target=defender_creature.ref,
                    target_kind="permanent",
                    target_object_id=defender_creature.object_id,
                    target_logical_object_id=defender_creature.logical_object_id,
                    combat=True,
                    dealt_amount=4,
                ),
            ),
            ("non_vampire_source", _damage_event(bears, combat=True, dealt_amount=2)),
            (
                "stale_incarnation",
                _damage_event(
                    vampire,
                    combat=True,
                    dealt_amount=4,
                    source_logical_object_id="stale-logical-id",
                ),
            ),
        )
        for label, ev in cases:
            with self.subTest(case=label):
                batch = memory_vampire_combat_trigger_items(engine, (ev,))
                mv_items = [
                    it for it in batch if isinstance(it, StackItem) and it.context.get("op") == MEMORY_VAMPIRE_OPERATION
                ]
                self.assertEqual(mv_items, [])

        # Phased-out Memory Vampire does not trigger
        vampire.phased_out = True
        phased_batch = memory_vampire_combat_trigger_items(engine, (_damage_event(vampire),))
        self.assertEqual(
            [it for it in phased_batch if isinstance(it, StackItem) and it.context.get("op") == MEMORY_VAMPIRE_OPERATION],
            [],
        )

    def test_p1_29_memory_vampire_binding_replay_determinism(self) -> None:
        base_session = _make_session(self.pinned_db, 20262903)
        base_engine = base_session.engine
        vampire = _place_card(base_engine, self.pinned_db, "Memory Vampire", seat="A", zone="battlefield", ref="MV_DET")
        snap = json.dumps(base_engine.state.to_dict())

        def _run():
            eng = CommanderEngine(self.pinned_db, GameState.from_dict(json.loads(snap)), base_engine.semantics)
            eng.permissions.reissue_pending()
            live_vamp = eng.state.cards[vampire.object_id]
            ev = _damage_event(live_vamp, combat=True, dealt_amount=3)
            batch = memory_vampire_combat_trigger_items(eng, (ev,))
            mv_items = [
                it for it in batch if isinstance(it, StackItem) and it.context.get("op") == MEMORY_VAMPIRE_OPERATION
            ]
            self.assertEqual(len(mv_items), 1)
            return mv_items[0].to_dict(), authoritative_state_hash(eng.state)

        self.assertEqual(_run(), _run())

    # ------------------------------------------------------------------
    # Effect contracts, VALID_EFFECT_OPERATIONS & DomainEffectHandler lowering
    # ------------------------------------------------------------------

    def test_p1_29_effect_ops_registered_and_lowerable(self) -> None:
        contract = effect_family_contract("objects-stack-and-tokens.v1")
        interpreter = default_semantic_interpreter()
        for op in (DOUBLE_X_OPERATION, COPY_X_OPERATION, TOKEN_COPY_OPERATION):
            with self.subTest(op=op):
                self.assertIn(op, VALID_EFFECT_OPERATIONS)
                self.assertIn(op, contract.operations)
                prog = SemanticProgram(
                    key=f"test:p129:{op}",
                    label=op,
                    effects=[{"op": op}],
                )
                self.assertEqual(prog.effects[0]["op"], op)
                plan = interpreter.lower_for_seats(
                    {"op": op},
                    actor="A",
                    default_reason="p129",
                    seats=("A", "B"),
                    active_seats=("A", "B"),
                    apnap_order=("A", "B"),
                )
                self.assertIsNotNone(plan)
                self.assertEqual(plan.operation, op)

    # ------------------------------------------------------------------
    # Unbound Flourishing execution handlers
    # ------------------------------------------------------------------

    def test_p1_29_unbound_flourishing_double_x_and_copy_x_handlers(self) -> None:
        session = _make_session(self.pinned_db, 20262904)
        engine = session.engine
        _place_card(engine, self.pinned_db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF1")
        endless = _place_card(engine, self.pinned_db, "Endless One", seat="A", zone="stack", ref="EO1")
        blaze = _place_card(engine, self.pinned_db, "Blaze", seat="A", zone="stack", ref="BLZ1")

        spell_x = StackItem(
            stack_id="stk:p129-endless",
            ref="S:EO1",
            kind="spell",
            controller="A",
            label="Endless One",
            card_object_id=endless.object_id,
            x_value=3,
            visibility=["A", "B"],
        )
        blaze_item = StackItem(
            stack_id="stk:p129-blaze",
            ref="S:BLZ1",
            kind="spell",
            controller="A",
            label="Blaze",
            card_object_id=blaze.object_id,
            targets=["B"],
            x_value=4,
            visibility=["A", "B"],
        )
        act_item = StackItem(
            stack_id="stk:p129-act",
            ref="S:ACT1",
            kind="activated_ability",
            controller="A",
            label="Cinder Elemental ability",
            targets=["B"],
            x_value=5,
            visibility=["A", "B"],
        )
        engine.state.stack.extend([spell_x, blaze_item, act_item])

        # Double X (1 copy -> 6, 1 more -> 12)
        doubled = UNBOUND_FLOURISHING_EFFECT_HANDLERS[DOUBLE_X_OPERATION](
            engine,
            {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": spell_x.stack_id, "factor": 2},
            actor="A",
            operation=DOUBLE_X_OPERATION,
            reason="test",
        )
        self.assertEqual(doubled, 6)
        self.assertEqual(spell_x.x_value, 6)
        doubled_twice = apply_unbound_flourishing_double_x_effect(
            engine,
            {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": spell_x.ref, "factor": 2},
            actor="A",
        )
        self.assertEqual(doubled_twice, 12)

        # Copy spell keeping target & retargeting
        spell_copy = UNBOUND_FLOURISHING_EFFECT_HANDLERS[COPY_X_OPERATION](
            engine,
            {
                "op": COPY_X_OPERATION,
                "controller": "A",
                "copied_item_id": blaze_item.stack_id,
                "new_targets": ["A"],
            },
            actor="A",
            operation=COPY_X_OPERATION,
            reason="test",
        )
        self.assertEqual(spell_copy.kind, "spell_copy")
        self.assertEqual(spell_copy.x_value, 4)
        self.assertEqual(spell_copy.targets, ["A"])
        self.assertTrue(spell_copy.context["is_copy"])
        self.assertTrue(spell_copy.context["retargeted"])
        self.assertEqual(spell_copy.context[COPY_MARKER_FIELD], 1)
        self.assertIn(spell_copy, engine.state.stack)

        # Copy activated ability via live engine.apply_effect (proves full dispatch without touching engine.py)
        act_copy = engine.apply_effect(
            {"op": COPY_X_OPERATION, "controller": "A", "copied_item_id": act_item.stack_id},
            actor="A",
        )
        self.assertEqual(act_copy.kind, "activated_ability_copy")
        self.assertEqual(act_copy.x_value, 5)
        self.assertEqual(act_copy.targets, ["B"])
        self.assertFalse(act_copy.context["retargeted"])

        # Double X via live engine.apply_effect
        self.assertEqual(
            engine.apply_effect(
                {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": spell_x.stack_id, "factor": 2},
                actor="A",
            ),
            24,
        )

        # Negative checks: wrong actor, missing item, invalid factor
        with self.assertRaises(GameRuleError):
            apply_unbound_flourishing_double_x_effect(
                engine,
                {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": spell_x.stack_id},
                actor="B",
            )
        with self.assertRaises(GameRuleError):
            apply_unbound_flourishing_double_x_effect(
                engine,
                {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": "missing"},
                actor="A",
            )
        with self.assertRaises(GameRuleError):
            apply_unbound_flourishing_double_x_effect(
                engine,
                {"op": DOUBLE_X_OPERATION, "controller": "A", "target_item_id": spell_x.stack_id, "factor": 3},
                actor="A",
            )
        with self.assertRaises(GameRuleError):
            apply_unbound_flourishing_copy_x_effect(
                engine,
                {"op": COPY_X_OPERATION, "controller": "A", "copied_item_id": blaze_item.stack_id},
                actor="B",
            )

    # ------------------------------------------------------------------
    # Ashling, the Limitless token-copy execution handler
    # ------------------------------------------------------------------

    def test_p1_29_ashling_token_copy_handler_creates_token_and_delayed_trigger(self) -> None:
        session = _make_session(self.pinned_db, 20262905)
        engine = session.engine
        _place_card(engine, self.pinned_db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH1")
        sacrificed = _place_card(engine, self.pinned_db, "Flamekin Harbinger", seat="A", zone="graveyard", ref="FH_SAC")
        token_elem = _place_card(
            engine,
            self.pinned_db,
            "Flamekin Harbinger",
            seat="A",
            zone="graveyard",
            ref="FH_TOK",
            is_token=True,
        )

        # Negative: token Elemental rejected, wrong controller rejected, missing object rejected
        with self.assertRaises(GameRuleError):
            apply_ashling_token_copy_effect(
                engine,
                {"op": TOKEN_COPY_OPERATION, "controller": "A", "copied_object_id": token_elem.object_id},
                actor="A",
            )
        with self.assertRaises(GameRuleError):
            apply_ashling_token_copy_effect(
                engine,
                {"op": TOKEN_COPY_OPERATION, "controller": "A", "copied_object_id": sacrificed.object_id},
                actor="B",
            )
        with self.assertRaises(GameRuleError):
            apply_ashling_token_copy_effect(
                engine,
                {"op": TOKEN_COPY_OPERATION, "controller": "A", "copied_object_id": "missing"},
                actor="A",
            )

        # Positive: creates token copy via live engine.apply_effect with haste until EOT and delayed end-step trigger
        outcome = engine.apply_effect(
            {"op": TOKEN_COPY_OPERATION, "controller": "A", "copied_object_id": sacrificed.object_id},
            actor="A",
        )
        self.assertEqual(len(outcome["created_refs"]), 1)
        self.assertEqual(len(outcome["delayed_trigger_ids"]), 1)
        self.assertTrue(outcome["haste_until_end_of_turn"])
        self.assertEqual(outcome["pay_cost"], END_STEP_PAYMENT_COST_TEXT)

        token_ref = outcome["created_refs"][0]
        token_card = next(c for c in engine.state.cards.values() if c.ref == token_ref)
        self.assertTrue(token_card.is_token)
        self.assertEqual(token_card.zone, "battlefield")
        self.assertEqual(token_card.controller, "A")
        self.assertEqual(token_card.printed_name, "Flamekin Harbinger")
        self.assertIn("Haste", token_card.temporary_keywords)

        trig = next(
            t for t in engine.state.delayed_triggers if t.trigger_id == outcome["delayed_trigger_ids"][0]
        )
        self.assertTrue(trig.active)
        self.assertEqual(trig.controller, "A")
        self.assertEqual(trig.event_kind, "step.begin")
        self.assertEqual(trig.condition, {"step": "end_step", "player": "A"})
        self.assertTrue(trig.once)
        self.assertEqual(trig.referred_object_ids, [token_card.object_id])
        effect, = trig.stack_template["context"]["dynamic_effects"]
        self.assertEqual(effect["op"], END_STEP_PAYMENT_OPERATION)
        self.assertEqual(effect["schema_version"], 3)
        self.assertEqual(effect["player"], "A")
        self.assertEqual(effect["token_name"], "Flamekin Harbinger")
        self.assertEqual(effect["tokens"], [{"ref": token_ref, "identity": token_card.logical_object_id}])
        self.assertEqual(effect["pay_cost"], END_STEP_PAYMENT_COST_TEXT)
        self.assertEqual(effect["cost"], {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1})



class MemoryCombatTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                             DeckEntry("Plains", 99)], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def rejected(self, game, actor, **payload):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(actor, {"action_id": "choose", **payload}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_damage_mill_optional_evidence_and_reflexive_cast(self):
        for mode in ("cast", "decline", "no-targets", "skip-evidence", "insufficient", "respond"):
            with self.subTest(mode=mode):
                self.play_hit(mode)

    def play_hit(self, mode):
        game = self.session(122288)
        game.state.config.semantic_policy = "trusted_only"
        vampire = self.add(game.engine, "Memory Vampire", ref="vampire")
        proofs = [self.add(game.engine, "Colossal Dreadmaw", zone="graveyard", ref=f"proof{i}")
                  for i in range(1 if mode == "insufficient" else 2)]
        prize = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B", ref="prize")
        self.add(game.engine, "Mountain", zone="graveyard", seat="B", ref="land")
        self.add(game.engine, "Elite Vanguard", zone="graveyard", seat="C", ref="wrong")
        if mode == "respond":
            answer = self.add(game.engine, "Cremate", seat="B", zone="hand")
            self.add(game.engine, "Swamp", seat="B")
        responded = False
        scenario.prepare_checkpoint(self, game, vampire)
        before = {s: len(game.state.players[s].zones["library"]) for s in "ABCD"}
        self.attack(game, [(vampire, "B")])
        triggers = choices = 0
        for _ in range(48):
            state = game.state
            actor = game.pending_principals()[0]
            decision = state.pending_decision
            if decision.kind == "priority":
                if mode == "respond" and triggers == 2 and actor == "pilot:B" and not responded:
                    self.assertIn("evidence_parent_key", state.stack[-1].context)
                    self.cast(game, "B", answer, ["prize"])
                    responded = True
                    continue
                if state.step == "end_combat":
                    break
                cmd = {"action_id": "pass"}
            elif decision.kind == "combat.blockers":
                cmd = {"action_id": "block", "blocks": {}}
            elif decision.kind == "semantic.target":
                triggers += 1
                self.assertEqual("pilot:A", actor)
                if triggers == 1:
                    self.rejected(game, actor, targets=["B", "B"])
                    targets = [] if mode == "no-targets" else ["B", "C"]
                else:
                    self.rejected(game, actor, targets=["wrong"])
                    self.rejected(game, actor, targets=["land"])
                    targets = ["prize"]
                cmd = {"action_id": "choose", "targets": targets}
            else:
                self.assertEqual("semantic.choice", decision.kind)
                self.assertEqual("pilot:A", actor)
                choices += 1
                if triggers == 1:
                    self.rejected(game, actor, cards=["proof0"])
                    self.rejected(game, actor, cards=["proof0", "proof0"])
                    self.rejected(game, actor, cards=["proof0", "prize"])
                    cards = [] if mode == "skip-evidence" else ["proof0", "proof1"]
                    cmd = {"action_id": "choose", "cards": cards}
                else:
                    cmd = ({"action_id": "choose", "choice": "decline"} if mode == "decline"
                           else {"action_id": "choose", "choice": "cast", "cast": {}})
            result = scenario.accepted_action(self, game.act, actor, cmd)
        else:
            self.fail("Combat did not finish")
        paid = mode not in {"skip-evidence", "insufficient"}
        self.assertEqual(2 if paid else 1, triggers)
        self.assertEqual(2 if paid and mode != "respond" else int(mode != "insufficient"), choices)
        self.assertEqual(responded, mode == "respond")
        for seat in "ABCD":
            milled = 4 if mode != "no-targets" and seat in "BC" else 0
            drawn = int(seat == "B" and mode == "respond")
            self.assertEqual(before[seat] - milled - drawn, len(game.state.players[seat].zones["library"]))
        for proof in proofs:
            self.assertEqual("exile" if paid else "graveyard", game.state.cards[proof.object_id].zone)
        card = game.state.cards[prize.object_id]
        if mode == "respond":
            self.assertEqual("exile", card.zone)
        elif paid and mode != "decline":
            self.assertEqual(("battlefield", "A"), (card.zone, card.controller))
        else:
            self.assertEqual("graveyard", card.zone)
        self.replay(game)


if __name__ == "__main__":
    unittest.main()
