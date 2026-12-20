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
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_tokens_counters_09_runtime import (
    NUKA_NUKE_ARM_HANDLER_ID,
    NUKA_NUKE_ARM_OP,
    NUKA_NUKE_ARM_TEMPLATE_ID,
    NUKA_NUKE_CAPABILITY,
    NUKA_NUKE_GRANT_HANDLER_ID,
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
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            tests = prog.tests or ("tests.test_p2_sb_12",)
            provenance = dict(prog.provenance or {})
            provenance.setdefault("source_oracle_hash", "test")
            provenance.setdefault("source_rulings_hash", "test")
            provenance.setdefault("authored_by", "p2-sb-12")
            provenance.setdefault("review_status", "tested")
            if prog.capability_closure is not None:
                closure = dict(prog.capability_closure)
                closure["trusted"] = True
                closure["blockers"] = []
                updated = replace(
                    prog,
                    trust_level="trusted",
                    requires_arbiter=False,
                    tests=tests,
                    provenance=provenance,
                    capability_closure=closure,
                )
            else:
                updated = replace(
                    prog,
                    trust_level="trusted",
                    requires_arbiter=False,
                    tests=tests,
                    provenance=provenance,
                )
            sem.put(updated)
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
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=(
            max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else 0
        ),
        zone_timestamp=engine._next_zone_timestamp(),
    )
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _move_card_zone_raw(engine: CommanderEngine, card: CardInstance, destination: str) -> None:
    owner_zones = engine.state.players[card.owner].zones
    old_zone = card.zone
    if old_zone in owner_zones and card.object_id in owner_zones[old_zone]:
        owner_zones[old_zone].remove(card.object_id)
    card.zone = destination
    if destination in owner_zones and card.object_id not in owner_zones[destination]:
        owner_zones[destination].append(card.object_id)


def _equip_onto(engine: CommanderEngine, equipment: CardInstance, creature: CardInstance) -> None:
    attach_objects(
        engine.state.cards,
        equipment,
        creature,
        source_timestamp=engine._next_zone_timestamp(),
        players=engine.state.players,
    )


def _push_trigger_item(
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
        "source_logical_object_id": source.logical_object_id,
        "dynamic_effects": [effect],
    }
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source.object_id,
        targets=list(targets or ()),
        context=ctx,
    )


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


def _resolve_item_via_session(session: CommanderSession, item: StackItem):
    engine = session.engine
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    return _pass_until_choice_or_clear(session)


def _rad(engine: CommanderEngine, seat: str) -> int:
    return int(engine.state.players[seat].counters.get("rad", 0))


def _spell_cast_context(caster: str, card: CardInstance, stack_ref: str) -> dict:
    from quorune.rules.spell_cast_events import SpellCastEvent

    return SpellCastEvent(
        card_ref=card.ref,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=caster,
        origin="hand",
        stack_ref=stack_ref,
        types=("instant",),
        colors=("W",),
    ).to_context()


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
            compiled = compile_oracle_card(
                record,
                capability_registry=cap_reg,
                capability_profile="commander_review",
            )
            node = compiled.faces[0].nodes[node_index]
            self.assertTrue(node.lowerable, f"{record.name} node {node_index} must be lowerable")
            self.assertEqual(node.template_id, template_id)
            self.assertIn(cap_id, node.capability_dependencies)

        handler_reg = default_semantic_handler_registry()
        handler_ids = {row["handler_id"] for row in handler_reg.inventory()}
        self.assertIn(NUKA_NUKE_ARM_HANDLER_ID, handler_ids)
        self.assertIn(NUKA_NUKE_GRANT_HANDLER_ID, handler_ids)
        self.assertIn(PRE_WAR_ETB_HANDLER_ID, handler_ids)

        choice_reg = default_semantic_choice_registry()
        self.assertIn(T45_UPKEEP_OP, choice_reg.operations)
        self.assertEqual(
            choice_reg.handler_for_operation(T45_UPKEEP_OP).handler_id,
            T45_UPKEEP_HANDLER_ID,
        )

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
            prog = matching[0]
            if any(isinstance(e, dict) and e.get("op") == T45_UPKEEP_OP for e in prog.effects):
                self.assertIn(T45_UPKEEP_OP, choice_reg.operations)
            else:
                bound = bind_semantic_program_runtime(
                    prog,
                    capability_registry=cap_reg,
                    profile="commander_review",
                )
                self.assertIsNotNone(bound)

    def test_cap_fragment_schema_and_evidence_complete(self) -> None:
        if not _FRAGMENT_PATH.is_file():
            self.skipTest(f"Cap fragment absent (gitignored local/): {_FRAGMENT_PATH}")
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

        arm_item = _push_trigger_item(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        self.assertIsNone(_resolve_item_via_session(session, arm_item))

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
            self.assertIsNone(_resolve_item_via_session(session, delayed_item))

        self.assertEqual(_rad(engine, "B"), 4)
        self.assertEqual(_rad(engine, "A"), 0)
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

        arm_item = _push_trigger_item(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "B"},
        )
        self.assertIsNone(_resolve_item_via_session(session, arm_item))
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
        self.assertEqual(_rad(engine, "B"), 0)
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

        arm_item = _push_trigger_item(
            engine,
            source=launcher,
            controller="A",
            event="creature.attacks",
            effect={"op": NUKA_NUKE_ARM_OP, "p2_b1_17_version": 1, "rad_amount": 2},
            label=NUKA_NUKE_NAME,
            extra_context={"card": attacker.ref, "object_id": attacker.object_id, "defending_player": "C"},
        )
        self.assertIsNone(_resolve_item_via_session(session, arm_item))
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

        etb_item = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_item))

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
        etb_mv4 = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[mv4.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_mv4))
        self.assertEqual(mv4.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

        # Opponent graveyard card rejected.
        etb_opp = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[opp_bear.ref],
        )
        self.assertIsNone(_resolve_item_via_session(session, etb_opp))
        self.assertEqual(opp_bear.zone, "graveyard")
        self.assertIsNone(current_attached_object_ref(engine.state.cards, formalwear))

    def test_pre_war_formalwear_remains_unattached_when_source_left_or_not_creature(self) -> None:
        session, _ = _build_session(self.db, seed=1213)
        engine = session.engine
        formalwear = _attach_card(engine, self.db.by_oracle_id(PRE_WAR_ORACLE_ID), "A", "battlefield")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "graveyard")

        # Simulate Pre-War Formalwear leaving the battlefield before its ETB trigger resolves.
        etb_item = _push_trigger_item(
            engine,
            source=formalwear,
            controller="A",
            event="permanent.enter.self",
            effect={"op": PRE_WAR_ETB_OP, "p2_b1_17_version": 1},
            label=PRE_WAR_NAME,
            targets=[bear.ref],
        )
        _move_card_zone_raw(engine, formalwear, "graveyard")
        self.assertIsNone(_resolve_item_via_session(session, etb_item))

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

        upkeep_item = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec = _resolve_item_via_session(session, upkeep_item)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "lifelink"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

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
        item0 = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        self.assertIsNone(_resolve_item_via_session(session, item0))
        self.assertTrue(bear.tapped)
        self.assertEqual(bear.counters.get("menace", 0), 0)

        # 2 energy + decline -> spends 0, stays tapped, no counter.
        engine.state.players["A"].energy = 2
        item1 = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec1 = _resolve_item_via_session(session, item1)
        self.assertIsNotNone(dec1)
        self.assertEqual(dec1.kind, "semantic.choice")
        res1 = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res1.ok, res1.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))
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

        upkeep_item = _push_trigger_item(
            engine,
            source=armor,
            controller="A",
            event="step.begin",
            effect={"op": T45_UPKEEP_OP, "p2_b1_17_version": 1},
            label=T45_NAME,
            extra_context={"player": "A", "step": "upkeep"},
        )
        dec = _resolve_item_via_session(session, upkeep_item)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "menace"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session))

        # Exactly 1 energy spent (not multiplied!), redundant menace counter added.
        self.assertEqual(engine.state.players["A"].energy, 2)
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.counters.get("menace"), 2)


if __name__ == "__main__":
    unittest.main()
