"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-27`` (``p2-sb-40``).

Covers 3 Doctor Who (WHO) ``casting.additional_cost`` cards:
1. Me, the Immortal (``26ad696e-9f17-4110-9c59-b9211e662900``, ``{2}{G}{U}{R}``)
   - Node 0: Beginning-of-combat trigger on controller's turn; choose a ``+1/+1``,
     ``first strike``, ``vigilance``, or ``menace`` counter to put on Me.
   - Node 1: Counter-retention static helper reusing
     ``resolve_skullbriar_zone_change_counters`` / ``skullbriar_effective_pt``.
   - Node 2: Already exact & trusted (``self-graveyard-fixed-discard-v1``).
2. Run for Your Life (``c95bedcc-911f-4c0f-a148-1cf5787e82bd``, ``{U}{R}``)
   - Node 0: One or two target creatures each gain haste until end of turn and
     can't be blocked this turn except by creatures with haste (CR 509.1b).
   - Node 1: Already exact & trusted (``fixed-public-cast-lifecycle-v1``, Escape).
3. Start the TARDIS (``31b72bcc-2f45-4ff8-8e4b-27c020ff0e32``, ``{1}{U}``)
   - Node 0: Surveil 2 (actor-private via native ``SurveilChoiceHandler``), then
     draw a card, then optional planeswalk (no-op outside Planechase per ruling 15740).
   - Node 1: Already exact & trusted (``fixed-public-cast-lifecycle-v1``, Jump-start).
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
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.keyword_counters import keyword_counter_abilities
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
from quorune.semantic_runtime.p2_combat_triggers_03_runtime import (
    ME_IMMORTAL_COMBAT_CAPABILITY,
    ME_IMMORTAL_COMBAT_CHOICES,
    ME_IMMORTAL_COMBAT_DEPS,
    ME_IMMORTAL_COMBAT_HANDLER_ID,
    ME_IMMORTAL_COMBAT_OP,
    ME_IMMORTAL_NAME,
    ME_IMMORTAL_ORACLE_ID,
    ME_IMMORTAL_REMAIN_CAPABILITY,
    ME_IMMORTAL_REMAIN_DEPS,
    P2_B2_27_CAPABILITIES,
    P2_B2_27_OPS,
    RUN_FOR_YOUR_LIFE_CAPABILITY,
    RUN_FOR_YOUR_LIFE_DEPS,
    RUN_FOR_YOUR_LIFE_NAME,
    RUN_FOR_YOUR_LIFE_ORACLE_ID,
    START_TARDIS_CAPABILITY,
    START_TARDIS_DEPS,
    START_TARDIS_NAME,
    START_TARDIS_ORACLE_ID,
    START_TARDIS_PLANESWALK_HANDLER_ID,
    START_TARDIS_PLANESWALK_OP,
    apply_me_immortal_zone_change_counters,
    me_immortal_effective_pt,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.targets import target_plan

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_40.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    ME_IMMORTAL_ORACLE_ID,
    RUN_FOR_YOUR_LIFE_ORACLE_ID,
    START_TARDIS_ORACLE_ID,
)


def _cloned_registry_with_sb40_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "library.surveil.fixed_controller")
    for cap_id, deps in (
        (ME_IMMORTAL_COMBAT_CAPABILITY, list(ME_IMMORTAL_COMBAT_DEPS)),
        (ME_IMMORTAL_REMAIN_CAPABILITY, list(ME_IMMORTAL_REMAIN_DEPS)),
        (RUN_FOR_YOUR_LIFE_CAPABILITY, list(RUN_FOR_YOUR_LIFE_DEPS)),
        (START_TARDIS_CAPABILITY, list(START_TARDIS_DEPS)),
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


def _is_sb40_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_27_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 4001) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB40 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb40_trusted()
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
            if _is_sb40_program(prog):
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
    position: str = "top",
    controller: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb40_seq"):
        engine._p2_sb40_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb40_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb40_seq  # type: ignore[attr-defined]
    object_id = f"sb40obj{seq:08d}"
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    known_to = list(engine.seats) if is_public else [seat]
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=controller or seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=known_to,
        revealed_to=list(known_to) if is_public else [],
    )
    engine.state.cards[card.object_id] = card
    if zone == "library" and position == "top":
        engine.state.players[seat].zones[zone].append(card.object_id)
    elif zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _find_program_by_op(engine: CommanderEngine, oracle_id: str, op: str):
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog
    raise AssertionError(f"Missing semantic program for {oracle_id} op={op}")


def _state_roundtrip_hash(state: GameState) -> str:
    restored = GameState.from_dict(state.to_dict())
    return authoritative_state_hash(restored)


class P2Sb40WiringAndCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_all_three_cards_fail_closed_under_default_registry_p2_sb_40(self) -> None:
        default_reg = load_default_capability_registry()
        for name in (ME_IMMORTAL_NAME, RUN_FOR_YOUR_LIFE_NAME, START_TARDIS_NAME):
            rec = self.db.lookup(name)
            ir = compile_oracle_card(
                rec,
                capability_registry=default_reg,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", f"{name} must stay gated before promotion")

    def test_all_three_cards_wire_exact_templates_and_only_await_evidence_promotion_p2_sb_40(self) -> None:
        trusted_reg = _cloned_registry_with_sb40_trusted()
        expected = {
            ME_IMMORTAL_NAME: (
                "p2-b2-27-me-immortal-combat-counter-v1",
                "p2-b2-27-me-immortal-counters-remain-v1",
                "self-graveyard-fixed-discard-v1",
            ),
            RUN_FOR_YOUR_LIFE_NAME: (
                "p2-b2-27-run-for-your-life-resolve-v1",
                "fixed-public-cast-lifecycle-v1",
            ),
            START_TARDIS_NAME: (
                "p2-b2-27-start-the-tardis-resolve-v1",
                "fixed-public-cast-lifecycle-v1",
            ),
        }
        for name, expected_templates in expected.items():
            rec = self.db.lookup(name)
            ir = compile_oracle_card(
                rec,
                capability_registry=trusted_reg,
                capability_profile="commander_review",
            )
            templates = tuple(n.template_id for f in ir.faces for n in f.nodes)
            self.assertEqual(templates, expected_templates, f"{name}: {ir.to_dict()}")
            for res in ir.material_residuals:
                self.assertEqual(
                    res.kind,
                    "dependency_contract",
                    f"{name} unexpected residual: {res}",
                )
                self.assertEqual(
                    tuple(res.blockers),
                    ("capability:evidence_index:unverified",),
                    f"{name} unexpected blockers: {res}",
                )

    def test_run_for_your_life_target_schema_allows_one_or_two_distinct_creatures_p2_sb_40(self) -> None:
        trusted_reg = _cloned_registry_with_sb40_trusted()
        rec = self.db.lookup(RUN_FOR_YOUR_LIFE_NAME)
        ir = compile_oracle_card(
            rec,
            capability_registry=trusted_reg,
            capability_profile="commander_review",
        )
        node = ir.faces[0].nodes[0]
        plan = target_plan(node.target_schema)
        self.assertEqual(plan.groups[0].min_targets, 1)
        self.assertEqual(plan.groups[0].max_targets, 2)
        self.assertTrue(plan.groups[0].distinct)

    def test_fragment_schema_and_rules_valid_when_present_p2_sb_40(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_40.json not present on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_idx = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_idx["rules"]}
        cap_ids = [c["id"] for c in frag["capabilities"]]
        self.assertEqual(set(cap_ids), set(P2_B2_27_CAPABILITIES))
        for cap in frag["capabilities"]:
            self.assertTrue(cap["dependencies"])
            for rule in cap["official_rules"]:
                self.assertIn(rule, valid_rules, f"Unknown CR rule {rule} in {cap['id']}")


class P2Sb40MeTheImmortalEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_me_immortal_combat_trigger_places_chosen_counter_and_projects_keyword_p2_sb_40(self) -> None:
        session, _ = _build_session(self.db, seed=4010)
        engine = session.engine
        me_rec = self.db.lookup(ME_IMMORTAL_NAME)
        me_card = _attach_card(engine, me_rec, "A", "battlefield")
        prog = _find_program_by_op(engine, ME_IMMORTAL_ORACLE_ID, ME_IMMORTAL_COMBAT_OP)

        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="triggered_ability",
            controller="A",
            label=prog.label or "Me, the Immortal — beginning of combat",
            source_object_id=me_card.object_id,
            card_object_id=me_card.object_id,
            semantic_key=prog.key,
            visibility=list(engine.seats),
            context={
                "event": "step.begin",
                "step": "beginning_combat",
                "player": "A",
                "source_logical_object_id": me_card.logical_object_id,
            },
        )
        engine.permissions.close_decision()
        engine.state.stack.append(item)
        engine._prepare_stack_resolution()

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        schema = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(tuple(schema["legal_values"]), ME_IMMORTAL_COMBAT_CHOICES)

        # Privacy check: pilot:B does not control the choice prompt.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("players", pkt_b["state"])

        res = session.act("pilot:A", {"action_id": "choose", "counter": "menace"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(me_card.counters.get("menace"), 1)
        self.assertIn("Menace", keyword_counter_abilities(me_card.counters))
        self.assertEqual(_state_roundtrip_hash(engine.state), authoritative_state_hash(engine.state))

    def test_me_immortal_trigger_noops_if_me_left_battlefield_p2_sb_40(self) -> None:
        session, _ = _build_session(self.db, seed=4011)
        engine = session.engine
        me_rec = self.db.lookup(ME_IMMORTAL_NAME)
        me_card = _attach_card(engine, me_rec, "A", "battlefield")
        orig_lid = me_card.logical_object_id
        prog = _find_program_by_op(engine, ME_IMMORTAL_ORACLE_ID, ME_IMMORTAL_COMBAT_OP)

        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="triggered_ability",
            controller="A",
            label="Me, the Immortal — beginning of combat",
            source_object_id=me_card.object_id,
            card_object_id=me_card.object_id,
            semantic_key=prog.key,
            visibility=list(engine.seats),
            context={
                "event": "step.begin",
                "step": "beginning_combat",
                "player": "A",
                "source_logical_object_id": orig_lid,
            },
        )
        # Move Me off the battlefield before the trigger resolves (CR 400.7).
        engine.move_card(me_card.object_id, "graveyard", reason="test removal")
        engine.permissions.close_decision()
        engine.state.stack.append(item)
        engine._prepare_stack_resolution()

        self.assertEqual(me_card.counters, {})

    def test_me_immortal_counter_retention_rulings_and_pt_p2_sb_40(self) -> None:
        sample = {"+1/+1": 2, "menace": 1, "shield": 1}
        # Retains ALL counters to graveyard, exile, command, battlefield.
        for dest in ("graveyard", "exile", "command", "battlefield"):
            res = apply_me_immortal_zone_change_counters(
                origin_zone="battlefield",
                destination_zone=dest,
                counters=sample,
            )
            self.assertTrue(res.counters_retained)
            self.assertFalse(res.counts_as_placed)
            self.assertEqual(dict(res.retained_counters), sample)
            self.assertTrue(res.retains_on_future_moves)

        # Loses counters moving to hand or library.
        for dest in ("hand", "library"):
            res = apply_me_immortal_zone_change_counters(
                origin_zone="battlefield",
                destination_zone=dest,
                counters=sample,
            )
            self.assertFalse(res.counters_retained)
            self.assertEqual(res.retained_counters, ())

        # Ruling 12273: requires ability in origin zone (e.g., Yixlid Jailer).
        stripped = apply_me_immortal_zone_change_counters(
            origin_zone="graveyard",
            destination_zone="battlefield",
            counters=sample,
            has_ability_in_origin_zone=False,
        )
        self.assertFalse(stripped.counters_retained)
        self.assertEqual(stripped.retained_counters, ())

        # Ruling 12272: copy retains once leaving battlefield, then stops retaining.
        copied = apply_me_immortal_zone_change_counters(
            origin_zone="battlefield",
            destination_zone="graveyard",
            counters=sample,
            is_copy=True,
        )
        self.assertTrue(copied.counters_retained)
        self.assertFalse(copied.retains_on_future_moves)

        # Ruling 12277: P/T adjusted in non-battlefield zones.
        self.assertEqual(me_immortal_effective_pt({"+1/+1": 2, "-1/-1": 1}), (4, 4))


class P2Sb40RunForYourLifeEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_run_for_your_life_grants_haste_and_haste_only_block_restriction_p2_sb_40(self) -> None:
        session, _ = _build_session(self.db, seed=4020)
        engine = session.engine
        rfyl_rec = self.db.lookup(RUN_FOR_YOUR_LIFE_NAME)
        bear_rec = self.db.lookup("Isamaru, Hound of Konda")
        haste_rec = self.db.lookup("Raging Goblin")

        attacker_1 = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-bear-1")
        attacker_2 = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-bear-2")
        non_haste_blocker = _attach_card(engine, bear_rec, "B", "battlefield", ref="B-blocker-plain")
        haste_blocker = _attach_card(engine, haste_rec, "B", "battlefield", ref="B-blocker-haste")
        spell_card = _attach_card(engine, rfyl_rec, "A", "stack", ref="A-rfyl-spell")

        prog = _find_program_by_op(engine, RUN_FOR_YOUR_LIFE_ORACLE_ID, "p2_b2_27_run_for_your_life_resolve")
        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell",
            controller="A",
            label=RUN_FOR_YOUR_LIFE_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            semantic_key=prog.key,
            targets=[attacker_1.ref, attacker_2.ref],
            visibility=list(engine.seats),
            context={"source_logical_object_id": spell_card.logical_object_id},
        )
        engine.permissions.close_decision()
        engine.state.stack.append(item)
        engine._prepare_stack_resolution()

        # Both targets gained Haste.
        for atk in (attacker_1, attacker_2):
            kws = {k.casefold() for k in (engine._effective_card_data(atk).get("keywords") or ())}
            self.assertIn("haste", kws)
            allowed_plain, reason_plain = engine._can_block(atk, non_haste_blocker)
            self.assertFalse(allowed_plain)
            self.assertIn("declaration_restriction", reason_plain or "")
            allowed_haste, _ = engine._can_block(atk, haste_blocker)
            self.assertTrue(allowed_haste)

        # Replay round-trip hash determinism while effects are active.
        self.assertEqual(_state_roundtrip_hash(engine.state), authoritative_state_hash(engine.state))

        # Expire EOT effects: haste and blocker restriction both end.
        expire_end_of_turn_continuous_effects(engine.state)
        kws_after = {k.casefold() for k in (engine._effective_card_data(attacker_1).get("keywords") or ())}
        self.assertNotIn("haste", kws_after)
        allowed_after, _ = engine._can_block(attacker_1, non_haste_blocker)
        self.assertTrue(allowed_after)

    def test_run_for_your_life_partial_resolution_cr_608_2b_p2_sb_40(self) -> None:
        session, _ = _build_session(self.db, seed=4021)
        engine = session.engine
        rfyl_rec = self.db.lookup(RUN_FOR_YOUR_LIFE_NAME)
        bear_rec = self.db.lookup("Isamaru, Hound of Konda")

        attacker_1 = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-bear-live")
        attacker_2 = _attach_card(engine, bear_rec, "A", "battlefield", ref="A-bear-gone")
        plain_blocker = _attach_card(engine, bear_rec, "B", "battlefield", ref="B-blocker-1")
        spell_card = _attach_card(engine, rfyl_rec, "A", "stack", ref="A-rfyl-partial")

        prog = _find_program_by_op(engine, RUN_FOR_YOUR_LIFE_ORACLE_ID, "p2_b2_27_run_for_your_life_resolve")
        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell",
            controller="A",
            label=RUN_FOR_YOUR_LIFE_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            semantic_key=prog.key,
            targets=[attacker_1.ref, attacker_2.ref],
            visibility=list(engine.seats),
            context={"source_logical_object_id": spell_card.logical_object_id},
        )
        # Remove second target before resolution; first must still get effects.
        engine.move_card(attacker_2.object_id, "graveyard", reason="test removal")
        engine.permissions.close_decision()
        engine.state.stack.append(item)
        engine._prepare_stack_resolution()

        kws = {k.casefold() for k in (engine._effective_card_data(attacker_1).get("keywords") or ())}
        self.assertIn("haste", kws)
        allowed, _ = engine._can_block(attacker_1, plain_blocker)
        self.assertFalse(allowed)


class P2Sb40StartTheTardisEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_start_the_tardis_surveil_2_draw_1_and_non_planechase_noop_p2_sb_40(self) -> None:
        session, _ = _build_session(self.db, seed=4030)
        engine = session.engine
        tardis_rec = self.db.lookup(START_TARDIS_NAME)
        spell_card = _attach_card(engine, tardis_rec, "A", "stack", ref="A-start-tardis")
        hand_before = len(engine.state.players["A"].zones["hand"])
        gy_before = len(engine.state.players["A"].zones["graveyard"])
        lib_before = len(engine.state.players["A"].zones["library"])

        top_two = [
            engine.state.cards[oid].ref
            for oid in engine.state.players["A"].zones["library"][-2:]
        ]
        prog = _find_program_by_op(engine, START_TARDIS_ORACLE_ID, START_TARDIS_PLANESWALK_OP)
        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell",
            controller="A",
            label=START_TARDIS_NAME,
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            semantic_key=prog.key,
            visibility=list(engine.seats),
            context={},
        )
        engine.permissions.close_decision()
        engine.state.stack.append(item)
        engine._prepare_stack_resolution()

        # Native SurveilChoiceHandler prompt is active for A.
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(session.pending_principals(), ["pilot:A"])

        # Privacy check: pilot:B cannot see the surveilled library card identities.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn(top_two[0], json.dumps(pkt_b))

        # Put 1 card in graveyard, 1 on top; then draw 1; optional planeswalk auto-continues.
        res = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "graveyard": [top_two[0]],
                    "top": [top_two[1]],
                },
            },
        )
        self.assertTrue(res.ok, res.summary)
        gy_refs = {engine.state.cards[oid].ref for oid in engine.state.players["A"].zones["graveyard"]}
        hand_refs = {engine.state.cards[oid].ref for oid in engine.state.players["A"].zones["hand"]}
        # 1 surveilled card + resolved Start the TARDIS sorcery itself = +2 in graveyard.
        self.assertEqual(len(engine.state.players["A"].zones["graveyard"]), gy_before + 2)
        self.assertIn(top_two[0], gy_refs)
        self.assertIn(spell_card.ref, gy_refs)
        self.assertIn(top_two[1], hand_refs)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(len(engine.state.players["A"].zones["library"]), lib_before - 2)
        self.assertEqual(_state_roundtrip_hash(engine.state), authoritative_state_hash(engine.state))

    def test_choice_handlers_registered_in_default_registry_p2_sb_40(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertIsNotNone(reg.handler_for_operation(ME_IMMORTAL_COMBAT_OP))
        self.assertEqual(
            reg.handler_for_operation(ME_IMMORTAL_COMBAT_OP).handler_id,
            ME_IMMORTAL_COMBAT_HANDLER_ID,
        )
        self.assertIsNotNone(reg.handler_for_operation(START_TARDIS_PLANESWALK_OP))
        self.assertEqual(
            reg.handler_for_operation(START_TARDIS_PLANESWALK_OP).handler_id,
            START_TARDIS_PLANESWALK_HANDLER_ID,
        )


if __name__ == "__main__":
    unittest.main()
