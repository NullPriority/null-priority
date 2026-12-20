"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-12`` (``p2-b1-17``, ``attachment.equip``).

Covers:
1. Nuka-Nuke Launcher (7fb88a5d-9b72-4da9-ade4-d09cadd7e1cb, PIP)
   - Node 0: Equipped creature gets +3/+0 and has intimidate.
   - Node 1: Whenever equipped creature attacks, until the end of defending player's
     next turn, that player gets two rad counters whenever they cast a spell
     (CR 122.1 / 508.1 / 603.7 / 725.1; Scryfall 2024-03-08).
   - Node 2: Equip {3}
2. Pre-War Formalwear (c5782f70-05c6-4df9-812d-7ecbe2dbaaff, PIP)
   - Node 0: When this Equipment enters, return target creature card with mana value 3
     or less from your graveyard to the battlefield and attach this Equipment to it
     (CR 301.5 / 603.2 / 608.2b / 701.3b; Scryfall 2024-03-08).
   - Node 1: Equipped creature gets +2/+2 and has vigilance.
   - Node 2: Equip {3}
3. T-45 Power Armor (370aced9-d8bc-4abe-b648-4c62b5aee5ba, PIP)
   - Node 0: When this Equipment enters, you get {E}{E}.
   - Node 1: Equipped creature gets +3/+3 and doesn't untap during its controller's untap step.
   - Node 2: At the beginning of your upkeep, you may pay {E}. If you do, untap equipped
     creature, then put your choice of a menace, trample, or lifelink counter on it
     (CR 107.14 / 122.1b / 503.1 / 603.2 / 608.2f; Scryfall 2024-03-08).
   - Node 3: Equip {3}
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.attachments import attach_objects, current_attached_object_ref
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.p2_b1_17_runtime import (
    NUKA_NUKE_ARM_HANDLER_ID,
    NUKA_NUKE_ARM_OP,
    NUKA_NUKE_ARM_TEMPLATE_ID,
    NUKA_NUKE_CAPABILITY,
    NUKA_NUKE_GRANT_HANDLER_ID,
    NUKA_NUKE_GRANT_OP,
    NUKA_NUKE_NAME,
    NUKA_NUKE_ORACLE_ID,
    NUKA_NUKE_RUNTIME_DEPS,
    NUKA_RAD_WATCH_FIELD,
    PRE_WAR_CAPABILITY,
    PRE_WAR_ETB_HANDLER_ID,
    PRE_WAR_ETB_OP,
    PRE_WAR_ETB_TEMPLATE_ID,
    PRE_WAR_NAME,
    PRE_WAR_ORACLE_ID,
    PRE_WAR_RUNTIME_DEPS,
    T45_CAPABILITY,
    T45_NAME,
    T45_ORACLE_ID,
    T45_RUNTIME_DEPS,
    T45_UPKEEP_HANDLER_ID,
    T45_UPKEEP_OP,
    T45_UPKEEP_TEMPLATE_ID,
    bind_nuka_rad_watch_occurrence,
    expire_nuka_nuke_rad_triggers,
    nuka_rad_watch_matches,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import TriggerProcessingOwner

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_12.json"

_TARGET_ORACLE_IDS = (
    NUKA_NUKE_ORACLE_ID,
    PRE_WAR_ORACLE_ID,
    T45_ORACLE_ID,
)

_ABILITY_IDS_BY_ORACLE = {
    NUKA_NUKE_ORACLE_ID: "trigger:front:n2",
    PRE_WAR_ORACLE_ID: "trigger:front:n1",
    T45_ORACLE_ID: "trigger:front:n3",
}


def _cloned_registry_with_sb12_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (NUKA_NUKE_CAPABILITY, list(NUKA_NUKE_RUNTIME_DEPS)),
        (PRE_WAR_CAPABILITY, list(PRE_WAR_RUNTIME_DEPS)),
        (T45_CAPABILITY, list(T45_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB12 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    cap_reg = _cloned_registry_with_sb12_trusted()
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
    for oid, ability_id in _ABILITY_IDS_BY_ORACLE.items():
        for prog in list(sem.programs_for_oracle(oid)):
            if prog.ability_id == ability_id:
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
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=config, semantics=sem)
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
) -> CardInstance:
    seq = getattr(engine, "_p2_sb12_seq", 0) + 1
    engine._p2_sb12_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb12-obj-{seq:06d}"
    slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{slug}-{seq:06d}"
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
        tapped=tapped,
        visibility=list(engine.state.players) if is_public else [seat],
        zone_timestamp=engine._next_zone_timestamp(),
    )
    engine.state.cards[object_id] = card
    return card


def _equip_onto(engine: CommanderEngine, equipment: CardInstance, creature: CardInstance) -> None:
    attach_objects(
        engine.state.cards,
        equipment,
        creature,
        source_timestamp=engine._next_zone_timestamp(),
        players=engine.state.players,
    )


def _push_resolving_trigger(
    engine: CommanderEngine,
    *,
    source: CardInstance,
    controller: str,
    event: str,
    effect: dict,
    label: str,
    targets: list[str] | None = None,
    extra_context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    ctx = {
        "event": event,
        "currently_resolving": True,
        "source_logical_object_id": source.logical_object_id,
        "dynamic_effects": [effect],
    }
    if extra_context:
        ctx.update(extra_context)
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source.object_id,
        targets=list(targets or ()),
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def _execute_top_effect(engine: CommanderEngine, item: StackItem, raw_effect: dict):
    from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

    bound_result = _bind_original_occurrence_result(engine, item, raw_effect)
    assert bound_result is not None, f"Failed to bind effect {raw_effect}"
    _, bound_effect = bound_result
    sink = executor.SemanticIntentSink(engine)
    return executor.prepare_stack_resolution_effect(
        engine,
        item,
        bound_effect,
        sink=sink,
        default_reason=item.label,
    )


def _resolve_semantic_choice(
    engine: CommanderEngine,
    item: StackItem,
    raw_effect: dict,
    response: dict,
):
    from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

    bound_result = _bind_original_occurrence_result(engine, item, raw_effect)
    assert bound_result is not None
    _, bound_effect = bound_result
    choice_reg = default_semantic_choice_registry()
    handler = choice_reg.handler_for(bound_effect["op"])
    ctx = engine._semantic_choice_context(item)
    prep = handler.prepare(bound_effect, ctx)
    if prep.auto_continue is not None:
        return prep, None
    assert prep.request is not None
    cont = engine._build_semantic_choice_continuation(item, handler, prep)
    completion = handler.complete(cont, response, ctx.query)
    sink = executor.SemanticIntentSink(engine)
    for intent in completion.intents:
        executor.execute_intent_plan(
            sink,
            executor.IntentPlan(handler.operation, handler.handler_id, (intent,)),
        )
    return prep, completion


def _spell_cast_context(caster: str, card: CardInstance, stack_ref: str) -> dict:
    return {
        "schema_version": 2,
        "card_ref": card.ref,
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "controller": caster,
        "origin": "hand",
        "stack_ref": stack_ref,
        "types": ("Instant",),
        "subtypes": (),
        "supertypes": (),
        "colors": ("W",),
    }


class P2Sb12WiringAndCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_compile_oracle_card_wires_all_three_cards_with_zero_fallbacks(self) -> None:
        cap_reg = _cloned_registry_with_sb12_trusted()
        expected = {
            NUKA_NUKE_ORACLE_ID: (1, NUKA_NUKE_ARM_TEMPLATE_ID, NUKA_NUKE_CAPABILITY),
            PRE_WAR_ORACLE_ID: (0, PRE_WAR_ETB_TEMPLATE_ID, PRE_WAR_CAPABILITY),
            T45_ORACLE_ID: (2, T45_UPKEEP_TEMPLATE_ID, T45_CAPABILITY),
        }
        for oid, (node_index, template_id, cap_id) in expected.items():
            record = self.db.by_oracle_id(oid)
            compiled = compile_oracle_card(record)
            node = compiled.faces[0].nodes[node_index]
            self.assertTrue(node.lowerable, f"{record.name} node {node_index} must be lowerable")
            self.assertEqual(node.template_id, template_id)
            self.assertIn(cap_id, node.capability_deps)

        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        for oid, ability_id in _ABILITY_IDS_BY_ORACLE.items():
            matching = [p for p in sem.programs_for_oracle(oid) if p.ability_id == ability_id]
            self.assertEqual(len(matching), 1, f"Expected 1 generated program for {oid}:{ability_id}")
            bound = bind_semantic_program_runtime(matching[0], capability_registry=cap_reg)
            self.assertIsNotNone(bound)

        handler_reg = default_semantic_handler_registry()
        handler_ids = {row["handler_id"] for row in handler_reg.inventory()}
        self.assertIn(NUKA_NUKE_ARM_HANDLER_ID, handler_ids)
        self.assertIn(NUKA_NUKE_GRANT_HANDLER_ID, handler_ids)
        self.assertIn(PRE_WAR_ETB_HANDLER_ID, handler_ids)

        choice_reg = default_semantic_choice_registry()
        self.assertEqual(choice_reg.handler_for(T45_UPKEEP_OP).handler_id, T45_UPKEEP_HANDLER_ID)

    def test_cap_fragment_schema_and_evidence_complete(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.is_file(), f"Missing {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-12")
        cap_reg = read_capability_registry_document(_REGISTRY_PATH)
        status_by_id = {c["id"]: c["status"] for c in cap_reg["capabilities"]}
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(cap_ids, {NUKA_NUKE_CAPABILITY, PRE_WAR_CAPABILITY, T45_CAPABILITY})
        for cap in data["capabilities"]:
            for dep in cap["dependencies"]:
                self.assertEqual(status_by_id.get(dep), "trusted", f"Dependency {dep} must be trusted")
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                refs = cap[field]
                self.assertTrue(refs, f"{cap['id']}.{field} must be non-empty")
                for ref in refs:
                    _, cls_name, method_name = ref.rsplit(".", 2)
                    cls = globals()[cls_name]
                    self.assertTrue(hasattr(cls, method_name), f"Missing test method {ref}")


class P2Sb12NukaNukeLauncherEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_nuka_nuke_arms_delayed_rad_watch_and_triggers_on_multiple_casts(self) -> None:
        session, _ = _build_session(self.db, seed=1201)
        engine = session.engine
        launcher_rec = self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID)
        bear_rec = self.db.lookup("Grizzly Bears")
        spell_rec = self.db.lookup("Swords to Plowshares")

        launcher = _attach_card(engine, launcher_rec, "A", "battlefield")
        attacker = _attach_card(engine, bear_rec, "A", "battlefield")
        _equip_onto(engine, launcher, attacker)
        spell1 = _attach_card(engine, spell_rec, "B", "hand")
        spell2 = _attach_card(engine, spell_rec, "B", "hand")

        arm_item = _push_resolving_trigger(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        _execute_top_effect(engine, arm_item, arm_item.context["dynamic_effects"][0])
        engine.state.stack.pop()

        watches = [t for t in engine.state.delayed_triggers if t.condition.get(NUKA_RAD_WATCH_FIELD) == 1]
        self.assertEqual(len(watches), 1)
        watch = watches[0]
        self.assertEqual(watch.condition["watched_player"], "B")
        self.assertFalse(watch.once)

        owner = TriggerProcessingOwner(engine)
        for idx, sp in enumerate((spell1, spell2), start=1):
            ctx = _spell_cast_context("B", sp, f"S-cast-{idx}")
            self.assertTrue(nuka_rad_watch_matches(watch, ctx))
            delayed_item = owner.materialize_delayed_trigger(watch, event_context=ctx)
            delayed_item.context["currently_resolving"] = True
            engine.state.stack.append(delayed_item)
            _execute_top_effect(engine, delayed_item, delayed_item.context["dynamic_effects"][0])
            engine.state.stack.pop()

        self.assertEqual(engine.state.players["B"].rad, 4)
        self.assertEqual(engine.state.players["A"].rad, 0)
        self.assertTrue(watch.active)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_nuka_nuke_ignores_other_players_and_expires_after_defending_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=1202)
        engine = session.engine
        launcher = _attach_card(engine, self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID), "A", "battlefield")
        attacker = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        _equip_onto(engine, launcher, attacker)
        c_spell = _attach_card(engine, self.db.lookup("Swords to Plowshares"), "C", "hand")
        b_spell = _attach_card(engine, self.db.lookup("Swords to Plowshares"), "B", "hand")

        arm_item = _push_resolving_trigger(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        _execute_top_effect(engine, arm_item, arm_item.context["dynamic_effects"][0])
        engine.state.stack.pop()
        watch = next(t for t in engine.state.delayed_triggers if t.condition.get(NUKA_RAD_WATCH_FIELD) == 1)

        # Other player casting does not match.
        self.assertFalse(nuka_rad_watch_matches(watch, _spell_cast_context("C", c_spell, "S-c-1")))
        # Cleanup on the turn it was armed does not expire it.
        expire_nuka_nuke_rad_triggers(engine, active_player="B")
        self.assertTrue(watch.active)
        # Advance to B's next turn and clean up -> expires!
        engine.state.turn_sequence += 1
        expire_nuka_nuke_rad_triggers(engine, active_player="B")
        self.assertFalse(watch.active)
        self.assertEqual(engine.state.players["B"].rad, 0)
        self.assertEqual(
            TriggerProcessingOwner(engine).matching_delayed_triggers(
                "spell.cast",
                _spell_cast_context("B", b_spell, "S-b-late"),
            ),
            [],
        )

    def test_nuka_nuke_grants_intimidate_and_plus3_plus0(self) -> None:
        session, _ = _build_session(self.db, seed=1203)
        engine = session.engine
        launcher = _attach_card(engine, self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        _equip_onto(engine, launcher, bear)
        eff = engine._effective_card_data(bear)
        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 2)
        keywords = {str(k).casefold() for k in eff.get("keywords", ())}
        self.assertIn("intimidate", keywords)

    def test_nuka_nuke_multiplayer_expires_only_on_defending_seat_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=1204, seats=("A", "B", "C", "D"))
        engine = session.engine
        launcher = _attach_card(engine, self.db.by_oracle_id(NUKA_NUKE_ORACLE_ID), "A", "battlefield")
        attacker = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        _equip_onto(engine, launcher, attacker)
        c_spell = _attach_card(engine, self.db.lookup("Swords to Plowshares"), "C", "hand")

        arm_item = _push_resolving_trigger(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "C"},
        )
        _execute_top_effect(engine, arm_item, arm_item.context["dynamic_effects"][0])
        engine.state.stack.pop()
        watch = next(t for t in engine.state.delayed_triggers if t.condition.get(NUKA_RAD_WATCH_FIELD) == 1)

        # Seat B's turn passes -> watch for seat C MUST stay active!
        engine.state.turn_sequence += 1
        expire_nuka_nuke_rad_triggers(engine, active_player="B")
        self.assertTrue(watch.active)
        self.assertTrue(nuka_rad_watch_matches(watch, _spell_cast_context("C", c_spell, "S-c-bturn")))

        # Seat C's turn ends -> watch expires!
        engine.state.turn_sequence += 1
        expire_nuka_nuke_rad_triggers(engine, active_player="C")
        self.assertFalse(watch.active)


class P2Sb12PreWarFormalwearEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_pre_war_formalwear_reanimates_mv3_creature_and_attaches(self) -> None:
        session, _ = _build_session(self.db, seed=1211)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "graveyard")

        etb_item = _push_resolving_trigger(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        _execute_top_effect(engine, etb_item, etb_item.context["dynamic_effects"][0])
        engine.state.stack.pop()

        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.controller, "A")
        self.assertEqual(current_attached_object_ref(engine.state.cards, formalwear), bear.ref)
        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 4)
        keywords = {str(k).casefold() for k in engine._effective_card_data(bear).get("keywords", ())}
        self.assertIn("vigilance", keywords)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_pre_war_formalwear_rejects_mv4_and_revalidates_missing_target(self) -> None:
        session, _ = _build_session(self.db, seed=1212)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        mv4 = _attach_card(engine, self.db.lookup("Hill Giant"), "A", "graveyard")
        opp_bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "B", "graveyard")

        # MV 4 rejected on resolution revalidation.
        etb_mv4 = _push_resolving_trigger(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[mv4.ref],
        )
        _execute_top_effect(engine, etb_mv4, etb_mv4.context["dynamic_effects"][0])
        engine.state.stack.pop()
        self.assertEqual(mv4.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

        # Opponent graveyard card rejected.
        etb_opp = _push_resolving_trigger(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[opp_bear.ref],
        )
        _execute_top_effect(engine, etb_opp, etb_opp.context["dynamic_effects"][0])
        engine.state.stack.pop()
        self.assertEqual(opp_bear.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

    def test_pre_war_formalwear_remains_unattached_when_source_left_or_not_creature(self) -> None:
        session, _ = _build_session(self.db, seed=1213)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "graveyard")

        # Simulate Pre-War Formalwear leaving the battlefield before its ETB trigger resolves.
        etb_item = _push_resolving_trigger(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        formalwear.zone = "graveyard"
        _execute_top_effect(engine, etb_item, etb_item.context["dynamic_effects"][0])
        engine.state.stack.pop()

        self.assertEqual(bear.zone, "battlefield")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))


class P2Sb12T45PowerArmorEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_t45_pays_one_energy_untaps_and_places_chosen_keyword_counter(self) -> None:
        session, _ = _build_session(self.db, seed=1221)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)
        engine.state.players["A"].energy = 2

        self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 5)

        upkeep_item = _push_resolving_trigger(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        prep, completion = _resolve_semantic_choice(
            engine,
            upkeep_item,
            upkeep_item.context["dynamic_effects"][0],
            {"choice": "lifelink"},
        )
        engine.state.stack.pop()

        self.assertIsNone(prep.auto_continue)
        self.assertIsNotNone(completion)
        self.assertEqual(engine.state.players["A"].energy, 1)
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.counters.get("lifelink"), 1)
        keywords = {str(k).casefold() for k in engine._effective_card_data(bear).get("keywords", ())}
        self.assertIn("lifelink", keywords)
        self.assertIsInstance(authoritative_state_hash(engine.state), str)

    def test_t45_decline_and_zero_energy_autocontinue(self) -> None:
        session, _ = _build_session(self.db, seed=1222)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)

        # 0 energy -> auto-continues without prompting.
        engine.state.players["A"].energy = 0
        item0 = _push_resolving_trigger(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        prep0, _ = _resolve_semantic_choice(engine, item0, item0.context["dynamic_effects"][0], {"choice": "menace"})
        engine.state.stack.pop()
        self.assertIsNotNone(prep0.auto_continue)
        self.assertTrue(bear.tapped)
        self.assertEqual(bear.counters.get("menace", 0), 0)

        # 2 energy + decline -> spends 0, stays tapped, no counter.
        engine.state.players["A"].energy = 2
        item1 = _push_resolving_trigger(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        prep1, _ = _resolve_semantic_choice(engine, item1, item1.context["dynamic_effects"][0], {"choice": "decline"})
        engine.state.stack.pop()
        self.assertIsNone(prep1.auto_continue)
        self.assertEqual(engine.state.players["A"].energy, 2)
        self.assertTrue(bear.tapped)
        self.assertEqual(bear.counters.get("menace", 0), 0)

    def test_t45_allows_redundant_keyword_counter_and_single_payment_per_upkeep(self) -> None:
        session, _ = _build_session(self.db, seed=1223)
        engine = session.engine
        armor = _attach_card(engine, self.db.by_oracle_id(T45_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield", tapped=True)
        _equip_onto(engine, armor, bear)
        bear.counters["menace"] = 1
        engine.state.players["A"].energy = 3

        upkeep_item = _push_resolving_trigger(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        _resolve_semantic_choice(
            engine,
            upkeep_item,
            upkeep_item.context["dynamic_effects"][0],
            {"choice": "menace"},
        )
        engine.state.stack.pop()

        # Exactly 1 energy spent (not multiplied!), redundant menace counter added.
        self.assertEqual(engine.state.players["A"].energy, 2)
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.counters.get("menace"), 2)


if __name__ == "__main__":
    unittest.main()
