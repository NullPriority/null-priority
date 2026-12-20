"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-19`` (``p2-b2-04``).

Covers:
1. Immortal Obligation (b34080fe-69d1-4cc9-9feb-c37762f26a23, MKC)
   - Return target creature card from an opponent's graveyard to the battlefield under
     their control with a duty counter on it. For as long as that creature has a duty
     counter on it, it is goaded, can't attack you or a permanent you control, and can't
     block creatures you control (CR 115.1 / 122.6a / 400.7 / 611.2b / 701.38).
2. Innocuous Researcher (ef764497-800e-4cbd-805e-7635919a983c, MKC)
   - Parley attack trigger: each player reveals top card, controller investigates for
     each nonland card revealed, then each player draws a card (CR 508.1 / 603.2 /
     701.16a / 701.20; Scryfall 2024-02-02).
   - End-step trigger: optional untap all lands you control; if you do, you can't cast
     spells until your next turn — no window between untap and restriction, persists
     even if source leaves battlefield (CR 101.2 / 513.1 / 611.2b; Scryfall 2024-02-02).
3. Kaust, Eyes of the Glade (af78c13f-67f8-42bf-b012-482a48af4f31, MKC)
   - Combat damage trigger: whenever a creature you control that was turned face up this
     turn (before dealing combat damage — Scryfall 2024-02-02) deals combat damage to a
     player, draw a card (CR 510.1 / 603.2 / 708.8).
   - Activated ability: ``{T}: Turn target face-down attacking creature you control
     face up.`` (CR 115.1 / 508.1 / 602.2 / 708.8).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.attack_transition_engine_adapter import commit_engine_attack_declaration
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import (
    expire_counter_bound_attack_restrictions,
    expire_next_turn_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.block_prohibitions import block_prohibition_verdict
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.counter_bound_attack import counter_bound_attack_options
from quorune.rules.morph_actions import dispatch_permanent_turn_face_up
from quorune.rules.temporary_cast_restrictions import (
    active_temporary_cast_restrictions,
    restriction_matches_spell,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.p2_combat_triggers_02_runtime import (
    IMMORTAL_OBLIGATION_ANNOTATION,
    IMMORTAL_OBLIGATION_CAPABILITY,
    IMMORTAL_OBLIGATION_OP,
    IMMORTAL_OBLIGATION_ORACLE_ID,
    IMMORTAL_OBLIGATION_RUNTIME_DEPS,
    INNOCUOUS_END_STEP_CAPABILITY,
    INNOCUOUS_END_STEP_OP,
    INNOCUOUS_END_STEP_RUNTIME_DEPS,
    INNOCUOUS_PARLEY_CAPABILITY,
    INNOCUOUS_PARLEY_OP,
    INNOCUOUS_PARLEY_RUNTIME_DEPS,
    INNOCUOUS_RESEARCHER_ORACLE_ID,
    KAUST_DAMAGE_CAPABILITY,
    KAUST_DAMAGE_OP,
    KAUST_DAMAGE_RUNTIME_DEPS,
    KAUST_ORACLE_ID,
    KAUST_TURN_UP_CAPABILITY,
    KAUST_TURN_UP_OP,
    KAUST_TURN_UP_RUNTIME_DEPS,
    P2_B2_04_CAPABILITIES,
    P2_B2_04_OPS,
    P2_B2_04_ORACLE_IDS,
    source_was_turned_face_up_this_turn,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_19.json"

_TARGET_ORACLE_IDS = (
    IMMORTAL_OBLIGATION_ORACLE_ID,
    INNOCUOUS_RESEARCHER_ORACLE_ID,
    KAUST_ORACLE_ID,
)


def _cloned_registry_with_sb19_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (IMMORTAL_OBLIGATION_CAPABILITY, list(IMMORTAL_OBLIGATION_RUNTIME_DEPS)),
        (INNOCUOUS_PARLEY_CAPABILITY, list(INNOCUOUS_PARLEY_RUNTIME_DEPS)),
        (INNOCUOUS_END_STEP_CAPABILITY, list(INNOCUOUS_END_STEP_RUNTIME_DEPS)),
        (KAUST_DAMAGE_CAPABILITY, list(KAUST_DAMAGE_RUNTIME_DEPS)),
        (KAUST_TURN_UP_CAPABILITY, list(KAUST_TURN_UP_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB19 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb19_trusted()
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
    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if any(isinstance(eff, dict) and eff.get("op") in P2_B2_04_OPS for eff in prog.effects):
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
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    tapped: bool = False,
    face_down: bool = False,
) -> CardInstance:
    seq = getattr(engine, "_p2_sb19_seq", 0) + 1
    engine._p2_sb19_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb19-obj-{seq:06d}"
    slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{slug}-{seq:06d}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        tapped=tapped,
        face_down=face_down,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    if face_down:
        from quorune.manifest import MANIFEST_MARKER
        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics

        card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _push_program_item(
    engine: CommanderEngine,
    *,
    oracle_id: str,
    op: str,
    controller: str,
    kind: str,
    label: str,
    source: CardInstance | None = None,
    targets: tuple[str, ...] = (),
    context: dict | None = None,
) -> StackItem:
    prog = next(
        p for p in engine.semantics.programs_for_oracle(oracle_id)
        if any(isinstance(e, dict) and e.get("op") == op for e in p.effects)
    )
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind=kind,
        controller=controller,
        label=label,
        semantic_key=prog.key,
        source_object_id=source.object_id if source is not None else None,
        targets=list(targets),
        context={
            "currently_resolving": True,
            **({"targets": list(targets)} if targets else {}),
            **(context or {}),
        },
    )
    engine.state.stack.append(item)
    return item


def _resolve_top_item(engine: CommanderEngine) -> object:
    from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticSourceContext
    from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

    item = engine.state.stack[-1]
    prog = engine.semantics.get(item.semantic_key)
    raw = dict(prog.effects[0])
    bound_pair = _bind_original_occurrence_result(engine, item, raw)
    bound = bound_pair[1] if bound_pair is not None else raw
    source_card = engine.state.cards.get(item.source_object_id) if item.source_object_id else None
    ctx = ReadOnlyHandlerContext.from_sequences(
        actor=item.controller,
        default_reason=item.label,
        seats=engine.seats,
        active_seats=engine.active_seats,
        apnap_order=engine.apnap_order(),
        source=SemanticSourceContext(
            stack_ref=item.ref,
            object_id=item.source_object_id,
            logical_object_id=source_card.logical_object_id if source_card is not None else None,
            card_ref=source_card.ref if source_card is not None else None,
        ),
    )
    plan = default_semantic_handler_registry().lower(bound, ctx)
    return executor.execute_intent_plan(engine, plan)


class P2Sb19CompilationAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_compile_register_bind_all_three_cards(self) -> None:
        default_reg = load_default_capability_registry()
        trusted_reg = _cloned_registry_with_sb19_trusted()
        for name, oid in P2_B2_04_ORACLE_IDS.items():
            rec = self.db.by_oracle_id(oid)
            ir_default = compile_oracle_card(
                rec, capability_registry=default_reg, capability_profile="commander_review"
            )
            self.assertTrue(ir_default.faces[0].nodes, f"{name} compiled no nodes")
            for node in ir_default.faces[0].nodes:
                self.assertFalse(node.exact, f"{name}:{node.node_id} should fail closed without trusted cap")

            ir_trusted = compile_oracle_card(
                rec, capability_registry=trusted_reg, capability_profile="commander_review"
            )
            for node in ir_trusted.faces[0].nodes:
                self.assertTrue(node.lowerable, f"{name}:{node.node_id} not lowerable with trusted cap")
                self.assertIn(node.effects[0]["op"], P2_B2_04_OPS)

        sem_trusted = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem_trusted,
            [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS],
            trust_level="provisional",
            capability_registry=trusted_reg,
            capability_profile="commander_review",
        )
        for name, oid in P2_B2_04_ORACLE_IDS.items():
            progs = [
                p for p in sem_trusted.programs_for_oracle(oid)
                if any(isinstance(e, dict) and e.get("op") in P2_B2_04_OPS for e in p.effects)
            ]
            self.assertTrue(progs, f"{name} registered no p2_b2_04 programs")
            for prog in progs:
                bound = bind_semantic_program_runtime(
                    prog, capability_registry=trusted_reg, profile="commander_review"
                )
                self.assertIsNotNone(bound)

    def test_handlers_and_choices_registered_in_defaults(self) -> None:
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        registered_ops = {entry["operation"] for entry in hreg.inventory()}
        for op in P2_B2_04_OPS:
            if op == INNOCUOUS_END_STEP_OP:
                self.assertIsNotNone(creg.handler_for_operation(op))
            else:
                self.assertIn(op, registered_ops)

    def test_fragment_schema_and_evidence_refs(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-19")
        ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(ids, set(P2_B2_04_CAPABILITIES))
        for cap in doc["capabilities"]:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for key in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(cap[key], f"{cap['id']} missing {key}")


class P2Sb19ImmortalObligationEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_reanimates_with_duty_counter_goad_and_combat_restrictions(self) -> None:
        session, _ = _build_session(self.db, 2026122191)
        engine = session.engine
        bear_rec = self.db.lookup("Grizzly Bears")
        target = _attach_card(engine, bear_rec, "B", "graveyard", ref="B-gy-bear")
        a_creature = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-attacker")
        c_creature = _attach_card(engine, bear_rec, "C", "battlefield", ref="C-attacker")
        saved_state = copy.deepcopy(engine.state)

        def _run() -> tuple[str, dict]:
            t = next(c for c in engine.state.cards.values() if c.ref == target.ref)
            a_att = next(c for c in engine.state.cards.values() if c.ref == a_creature.ref)
            c_att = next(c for c in engine.state.cards.values() if c.ref == c_creature.ref)
            _push_program_item(
                engine,
                oracle_id=IMMORTAL_OBLIGATION_ORACLE_ID,
                op=IMMORTAL_OBLIGATION_OP,
                controller="A",
                kind="spell",
                label="Immortal Obligation",
                targets=(t.ref,),
            )
            _resolve_top_item(engine)
            engine.state.stack.pop()
            entered = next(c for c in engine.state.cards.values() if c.logical_object_id == t.logical_object_id)
            self.assertEqual(entered.zone, "battlefield")
            self.assertEqual(entered.controller, "B")
            self.assertEqual(entered.owner, "B")
            self.assertEqual(entered.counters.get("duty", 0), 1)
            self.assertTrue(any(d.player == "A" for d in entered.goaded_by))

            # Attack options exclude A while allowing C and D.
            options = counter_bound_attack_options(engine.state, entered, ("A", "C", "D"), ())
            self.assertNotIn("A", options)
            self.assertEqual(set(options), {"C", "D"})

            # Block verdict forbids blocking A's creature while allowing C's creature.
            self.assertIsNotNone(block_prohibition_verdict(engine, a_att, entered))
            self.assertIsNone(block_prohibition_verdict(engine, c_att, entered))

            return authoritative_state_hash(engine.state), {
                "zone": entered.zone,
                "duty": entered.counters.get("duty", 0),
                "options": options,
            }

        first_hash, first_obs = _run()
        engine.state = copy.deepcopy(saved_state)
        second_hash, second_obs = _run()
        self.assertEqual(first_hash, second_hash)
        self.assertEqual(first_obs, second_obs)

    def test_removing_duty_counter_ends_goad_and_restrictions(self) -> None:
        session, _ = _build_session(self.db, 2026122192)
        engine = session.engine
        bear_rec = self.db.lookup("Grizzly Bears")
        target = _attach_card(engine, bear_rec, "B", "graveyard", ref="B-gy-bear")
        a_creature = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-attacker")
        _push_program_item(
            engine,
            oracle_id=IMMORTAL_OBLIGATION_ORACLE_ID,
            op=IMMORTAL_OBLIGATION_OP,
            controller="A",
            kind="spell",
            label="Immortal Obligation",
            targets=(target.ref,),
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        entered = next(c for c in engine.state.cards.values() if c.logical_object_id == target.logical_object_id)
        self.assertEqual(entered.counters.get("duty", 0), 1)
        self.assertIsNotNone(block_prohibition_verdict(engine, a_creature, entered))

        # Remove duty counter and run canonical expiry owner.
        entered.counters.pop("duty", None)
        expire_counter_bound_attack_restrictions(engine.state, entered, "duty")

        self.assertFalse(any(d.player == "A" for d in entered.goaded_by))
        self.assertNotIn(IMMORTAL_OBLIGATION_ANNOTATION, entered.annotations)
        self.assertIn("A", counter_bound_attack_options(engine.state, entered, ("A", "C", "D"), ()))
        self.assertIsNone(block_prohibition_verdict(engine, a_creature, entered))

    def test_prevented_duty_counter_prevents_obligation(self) -> None:
        session, _ = _build_session(self.db, 2026122193)
        engine = session.engine
        bear_rec = self.db.lookup("Grizzly Bears")
        target = _attach_card(engine, bear_rec, "B", "graveyard", ref="B-gy-bear")
        a_creature = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-attacker")

        from quorune.semantic_runtime.p2_combat_triggers_02_runtime import (
            ImmortalObligationIntent,
            execute_immortal_obligation_intent,
        )

        # Simulate counter-placement prevention by stripping duty counter right after move via wrapper.
        orig_move = engine.move_object_intent

        def _move_no_duty(intent):
            res = orig_move(intent)
            for c in engine.state.cards.values():
                if c.logical_object_id == target.logical_object_id and c.zone == "battlefield":
                    c.counters.pop("duty", None)
            return res

        engine.move_object_intent = _move_no_duty  # type: ignore[method-assign]
        item = _push_program_item(
            engine,
            oracle_id=IMMORTAL_OBLIGATION_ORACLE_ID,
            op=IMMORTAL_OBLIGATION_OP,
            controller="A",
            kind="spell",
            label="Immortal Obligation",
            targets=(target.ref,),
        )
        out = execute_immortal_obligation_intent(
            engine,
            ImmortalObligationIntent("A", item.ref, target.ref, "duty", "Immortal Obligation"),
        )
        engine.state.stack.pop()
        self.assertEqual(out["duty_counter"], 0)
        self.assertFalse(out["goaded"])
        entered = next(c for c in engine.state.cards.values() if c.logical_object_id == target.logical_object_id)
        self.assertFalse(entered.goaded_by)
        self.assertIn("A", counter_bound_attack_options(engine.state, entered, ("A", "C", "D"), ()))
        self.assertIsNone(block_prohibition_verdict(engine, a_creature, entered))


class P2Sb19InnocuousResearcherEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_parley_reveals_investigates_nonlands_and_draws(self) -> None:
        session, _ = _build_session(self.db, 2026122194)
        engine = session.engine
        researcher = _attach_card(engine, self.db.by_oracle_id(INNOCUOUS_RESEARCHER_ORACLE_ID), "A", "battlefield")
        bear_rec = self.db.lookup("Grizzly Bears")
        forest_rec = self.db.lookup("Forest")
        # 2 nonlands (A, B) + 2 lands (C, D) => 2 Clues for A, and each player draws 1 card.
        _attach_card(engine, bear_rec, "A", "library", ref="A-top")
        _attach_card(engine, bear_rec, "B", "library", ref="B-top")
        _attach_card(engine, forest_rec, "C", "library", ref="C-top")
        _attach_card(engine, forest_rec, "D", "library", ref="D-top")
        before_hands = {s: len(engine.state.players[s].zones["hand"]) for s in engine.seats}
        saved_state = copy.deepcopy(engine.state)

        def _run() -> str:
            _push_program_item(
                engine,
                oracle_id=INNOCUOUS_RESEARCHER_ORACLE_ID,
                op=INNOCUOUS_PARLEY_OP,
                controller="A",
                kind="triggered_ability",
                label="Innocuous Researcher Parley",
                source=next(c for c in engine.state.cards.values() if c.ref == researcher.ref),
                context={"event": "creature.attacks"},
            )
            _resolve_top_item(engine)
            engine.state.stack.pop()
            clues = [
                c for c in engine.state.cards.values()
                if c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Clue Token"
            ]
            self.assertEqual(len(clues), 2)
            for seat in engine.seats:
                self.assertEqual(len(engine.state.players[seat].zones["hand"]), before_hands[seat] + 1)
            return authoritative_state_hash(engine.state)

        h1 = _run()
        engine.state = copy.deepcopy(saved_state)
        h2 = _run()
        self.assertEqual(h1, h2)

    def test_parley_all_lands_creates_no_clues(self) -> None:
        session, _ = _build_session(self.db, 2026122195)
        engine = session.engine
        researcher = _attach_card(engine, self.db.by_oracle_id(INNOCUOUS_RESEARCHER_ORACLE_ID), "A", "battlefield")
        forest_rec = self.db.lookup("Forest")
        for seat in engine.seats:
            _attach_card(engine, forest_rec, seat, "library", ref=f"{seat}-top-land")
        _push_program_item(
            engine,
            oracle_id=INNOCUOUS_RESEARCHER_ORACLE_ID,
            op=INNOCUOUS_PARLEY_OP,
            controller="A",
            kind="triggered_ability",
            label="Innocuous Researcher Parley",
            source=researcher,
            context={"event": "creature.attacks"},
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        clues = [c for c in engine.state.cards.values() if c.zone == "battlefield" and c.printed_name == "Clue Token"]
        self.assertEqual(len(clues), 0)

    def test_end_step_accept_untaps_all_lands_and_blocks_casting_until_next_turn(self) -> None:
        session, _ = _build_session(self.db, 2026122196)
        engine = session.engine
        forest_rec = self.db.lookup("Forest")
        l1 = _attach_card(engine, forest_rec, "A", "battlefield", tapped=True, ref="A-land-1")
        l2 = _attach_card(engine, forest_rec, "A", "battlefield", tapped=True, ref="A-land-2")
        b_land = _attach_card(engine, forest_rec, "B", "battlefield", tapped=True, ref="B-land-1")
        researcher = _attach_card(engine, self.db.by_oracle_id(INNOCUOUS_RESEARCHER_ORACLE_ID), "A", "battlefield")

        from quorune.semantic_runtime.p2_combat_triggers_02_runtime import (
            InnocuousResearcherEndStepIntent,
            execute_innocuous_researcher_end_step_intent,
        )

        item = _push_program_item(
            engine,
            oracle_id=INNOCUOUS_RESEARCHER_ORACLE_ID,
            op=INNOCUOUS_END_STEP_OP,
            controller="A",
            kind="triggered_ability",
            label="Innocuous Researcher End Step",
            source=researcher,
            context={"event": "step.begin"},
        )
        execute_innocuous_researcher_end_step_intent(
            engine,
            InnocuousResearcherEndStepIntent("A", item.ref, "Innocuous Researcher"),
        )
        engine.state.stack.pop()
        self.assertFalse(l1.tapped)
        self.assertFalse(l2.tapped)
        self.assertTrue(b_land.tapped)
        restrictions_a = active_temporary_cast_restrictions(engine, "A")
        self.assertTrue(restrictions_a)
        self.assertFalse(active_temporary_cast_restrictions(engine, "B"))
        # Matches any spell kind (creature or instant/sorcery).
        dummy_row = type("Row", (), {"types": ("creature",)})()
        self.assertTrue(any(restriction_matches_spell(r, dummy_row, origin="hand") for r in restrictions_a))

        # Expires when A's next turn begins.
        expire_next_turn_continuous_effects(engine.state, "A")
        self.assertFalse(active_temporary_cast_restrictions(engine, "A"))

    def test_end_step_decline_leaves_lands_tapped_and_casting_open(self) -> None:
        session, _ = _build_session(self.db, 2026122197)
        engine = session.engine
        l1 = _attach_card(engine, self.db.lookup("Forest"), "A", "battlefield", tapped=True, ref="A-land-1")
        handler = default_semantic_choice_registry().handler_for_operation(INNOCUOUS_END_STEP_OP)
        continuation = type("Cont", (), {"effect": {"player": "A"}, "stack_ref": "S1"})()
        completion = handler.complete(continuation, {"choice": "decline"}, engine)
        self.assertEqual(completion.intents, ())
        self.assertTrue(l1.tapped)
        self.assertFalse(active_temporary_cast_restrictions(engine, "A"))

    def test_end_step_restriction_persists_after_source_leaves(self) -> None:
        session, _ = _build_session(self.db, 2026122198)
        engine = session.engine
        researcher = _attach_card(engine, self.db.by_oracle_id(INNOCUOUS_RESEARCHER_ORACLE_ID), "A", "battlefield")
        # Move researcher to graveyard before resolving the ability (Scryfall 2024-02-02).
        researcher.zone = "graveyard"
        from quorune.semantic_runtime.p2_combat_triggers_02_runtime import (
            InnocuousResearcherEndStepIntent,
            execute_innocuous_researcher_end_step_intent,
        )

        item = _push_program_item(
            engine,
            oracle_id=INNOCUOUS_RESEARCHER_ORACLE_ID,
            op=INNOCUOUS_END_STEP_OP,
            controller="A",
            kind="triggered_ability",
            label="Innocuous Researcher End Step",
            source=researcher,
            context={"event": "step.begin"},
        )
        execute_innocuous_researcher_end_step_intent(
            engine,
            InnocuousResearcherEndStepIntent("A", item.ref, "Innocuous Researcher"),
        )
        engine.state.stack.pop()
        self.assertTrue(active_temporary_cast_restrictions(engine, "A"))


class P2Sb19KaustEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_combat_damage_from_creature_turned_face_up_this_turn_draws_card(self) -> None:
        session, _ = _build_session(self.db, 2026122199)
        engine = session.engine
        kaust = _attach_card(engine, self.db.by_oracle_id(KAUST_ORACLE_ID), "A", "battlefield", ref="A-kaust")
        face_down = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", ref="A-morph", face_down=True)
        ZoneTransitionOwner(engine).turn_face_up(face_down, viewers=tuple(engine.seats))
        engine._log(
            "A",
            "permanent.turn_face_up",
            "Turned face up.",
            {"object": face_down.ref},
            changed_objects=[face_down.object_id],
        )
        self.assertTrue(source_was_turned_face_up_this_turn(engine, face_down.object_id))
        before_hand = len(engine.state.players["A"].zones["hand"])
        _push_program_item(
            engine,
            oracle_id=KAUST_ORACLE_ID,
            op=KAUST_DAMAGE_OP,
            controller="A",
            kind="triggered_ability",
            label="Kaust Draw",
            source=kaust,
            context={
                "event": "damage.dealt",
                "combat": True,
                "target_kind": "player",
                "source_controller": "A",
                "source_object_id": face_down.object_id,
                "source_types": ["creature"],
            },
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand + 1)

    def test_combat_damage_without_turn_face_up_this_turn_does_not_draw(self) -> None:
        session, _ = _build_session(self.db, 2026122200)
        engine = session.engine
        kaust = _attach_card(engine, self.db.by_oracle_id(KAUST_ORACLE_ID), "A", "battlefield", ref="A-kaust")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", ref="A-bear")
        self.assertFalse(source_was_turned_face_up_this_turn(engine, bear.object_id))
        before_hand = len(engine.state.players["A"].zones["hand"])
        _push_program_item(
            engine,
            oracle_id=KAUST_ORACLE_ID,
            op=KAUST_DAMAGE_OP,
            controller="A",
            kind="triggered_ability",
            label="Kaust Draw",
            source=kaust,
            context={
                "event": "damage.dealt",
                "combat": True,
                "target_kind": "player",
                "source_controller": "A",
                "source_object_id": bear.object_id,
                "source_types": ["creature"],
            },
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand)

    def test_turn_face_up_after_combat_damage_does_not_retroactively_trigger(self) -> None:
        session, _ = _build_session(self.db, 2026122201)
        engine = session.engine
        kaust = _attach_card(engine, self.db.by_oracle_id(KAUST_ORACLE_ID), "A", "battlefield", ref="A-kaust")
        face_down = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", ref="A-morph", face_down=True)
        damage_seq = engine.state.event_sequence
        # Turn face up AFTER combat damage (Scryfall 2024-02-02).
        ZoneTransitionOwner(engine).turn_face_up(face_down, viewers=tuple(engine.seats))
        engine._log(
            "A",
            "permanent.turn_face_up",
            "Turned face up after damage.",
            {"object": face_down.ref},
            changed_objects=[face_down.object_id],
        )
        self.assertFalse(
            source_was_turned_face_up_this_turn(engine, face_down.object_id, before_event_id=damage_seq)
        )
        before_hand = len(engine.state.players["A"].zones["hand"])
        _push_program_item(
            engine,
            oracle_id=KAUST_ORACLE_ID,
            op=KAUST_DAMAGE_OP,
            controller="A",
            kind="triggered_ability",
            label="Kaust Draw",
            source=kaust,
            context={
                "event": "damage.dealt",
                "combat": True,
                "target_kind": "player",
                "source_controller": "A",
                "source_object_id": face_down.object_id,
                "source_types": ["creature"],
                "damage_event_sequence": damage_seq,
            },
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand)

    def test_tap_ability_turns_face_down_attacking_creature_face_up(self) -> None:
        session, _ = _build_session(self.db, 2026122202)
        engine = session.engine
        kaust = _attach_card(engine, self.db.by_oracle_id(KAUST_ORACLE_ID), "A", "battlefield", ref="A-kaust")
        attacker = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", ref="A-att", face_down=True)
        commit_engine_attack_declaration(
            engine,
            controller="A",
            chosen=[(attacker, {"target": "B", "kind": "player", "defending_player": "B"})],
        )
        _push_program_item(
            engine,
            oracle_id=KAUST_ORACLE_ID,
            op=KAUST_TURN_UP_OP,
            controller="A",
            kind="activated_ability",
            label="Kaust Turn Face Up",
            source=kaust,
            targets=(attacker.ref,),
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        self.assertFalse(attacker.face_down)
        self.assertTrue(source_was_turned_face_up_this_turn(engine, attacker.object_id))

    def test_tap_ability_ignores_nonattacking_face_down_creature(self) -> None:
        session, _ = _build_session(self.db, 2026122203)
        engine = session.engine
        kaust = _attach_card(engine, self.db.by_oracle_id(KAUST_ORACLE_ID), "A", "battlefield", ref="A-kaust")
        idle = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", ref="A-idle", face_down=True)
        _push_program_item(
            engine,
            oracle_id=KAUST_ORACLE_ID,
            op=KAUST_TURN_UP_OP,
            controller="A",
            kind="activated_ability",
            label="Kaust Turn Face Up",
            source=kaust,
            targets=(idle.ref,),
        )
        _resolve_top_item(engine)
        engine.state.stack.pop()
        self.assertTrue(idle.face_down)
        self.assertFalse(source_was_turned_face_up_this_turn(engine, idle.object_id))
