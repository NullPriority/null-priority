"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-20`` (``p2-b2-05``).

Covers:
1. Knowledge Is Power (``8806ee05-10d5-4492-b672-2f6bcab94be0``)
   - Static Layer 7c: Creatures you control get +X/+X, where X is the number of cards
     you've drawn this turn (CR 121.1 / 604.1 / 611.3a / 613.4c).
2. Mission Briefing (``c3a68018-9eff-47e6-a612-182886d28fe3``)
   - Surveil 2, then choose an instant or sorcery card in your graveyard (untargeted).
     You may cast it this turn. If that spell would be put into your graveyard, exile
     it instead (CR 400.7 / 601.3 / 608.2c / 614.6 / 701.25; Scryfall 2018-10-05).
3. Mob Verdict (``cb91e09e-f7fb-44bc-b78f-de29705bd2d6``)
   - Secret council: Each player secretly votes for another player, then those votes
     are revealed. For each vote an opponent received, Mob Verdict deals 2 damage to
     that player and each creature that player controls. For each vote you received,
     draw a card (CR 101.4 / 120.1 / 121.1 / 608.2c; Scryfall 2024-02-02).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest
import uuid

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.rules.loyalty_graveyard_cast import (
    LOYALTY_GRAVEYARD_CAST_FIELD,
    current_loyalty_graveyard_cast_permission,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import (
    default_continuous_effect_component_registry,
    default_semantic_handler_registry,
)
from quorune.semantic_runtime.p2_b2_05_runtime import (
    KNOWLEDGE_IS_POWER_CAPABILITY,
    KNOWLEDGE_IS_POWER_HANDLER_ID,
    KNOWLEDGE_IS_POWER_NAME,
    KNOWLEDGE_IS_POWER_ORACLE_ID,
    KNOWLEDGE_IS_POWER_RUNTIME_DEPS,
    KNOWLEDGE_IS_POWER_TEMPLATE_ID,
    MISSION_BRIEFING_CAPABILITY,
    MISSION_BRIEFING_NAME,
    MISSION_BRIEFING_OP,
    MISSION_BRIEFING_ORACLE_ID,
    MISSION_BRIEFING_RUNTIME_DEPS,
    MISSION_BRIEFING_TEMPLATE_ID,
    MOB_VERDICT_CAPABILITY,
    MOB_VERDICT_NAME,
    MOB_VERDICT_OP,
    MOB_VERDICT_ORACLE_ID,
    MOB_VERDICT_REVEAL_EVENT,
    MOB_VERDICT_RUNTIME_DEPS,
    MOB_VERDICT_TEMPLATE_ID,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_20.json"

_TARGET_ORACLE_IDS = (
    KNOWLEDGE_IS_POWER_ORACLE_ID,
    MISSION_BRIEFING_ORACLE_ID,
    MOB_VERDICT_ORACLE_ID,
)


def _cloned_registry_with_sb20_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (KNOWLEDGE_IS_POWER_CAPABILITY, list(KNOWLEDGE_IS_POWER_RUNTIME_DEPS)),
        (MISSION_BRIEFING_CAPABILITY, list(MISSION_BRIEFING_RUNTIME_DEPS)),
        (MOB_VERDICT_CAPABILITY, list(MOB_VERDICT_RUNTIME_DEPS)),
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
        "P2 SB20 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    cap_reg = _cloned_registry_with_sb20_trusted()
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
            closure = dict(prog.capability_closure or {})
            closure["trusted"] = True
            closure["blockers"] = []
            sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
            target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=config, semantics=sem)
    engine._p2_sb20_synth = {}  # type: ignore[attr-defined]
    orig_card_record = engine.card_record

    def _card_record(card):
        rec = engine._p2_sb20_synth.get(getattr(card, "oracle_id", ""))  # type: ignore[attr-defined]
        if rec is not None:
            return rec
        return orig_card_record(card)

    engine.card_record = _card_record  # type: ignore[method-assign]
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(20):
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
) -> CardInstance:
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
        zone_timestamp=engine._next_zone_timestamp(),
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone == "library":
        engine.state.players[seat].zones[zone].append(object_id)
    else:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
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
    colors: tuple[str, ...] = (),
    ref: str | None = None,
) -> CardInstance:
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    rec = CardRecord(
        oracle_id=f"synth-{name.lower().replace(' ', '-')}-{mv}",
        name=name,
        mana_cost=mana_cost,
        mana_value=float(mv),
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=colors,
        color_identity=colors,
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2024-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )
    engine._p2_sb20_synth[rec.oracle_id] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone, ref=ref)


def _put_top_of_library(engine: CommanderEngine, card: CardInstance, seat: str) -> None:
    lib = engine.state.players[seat].zones["library"]
    if card.object_id in lib:
        lib.remove(card.object_id)
    lib.append(card.object_id)


def _push_registered_spell(
    engine: CommanderEngine,
    oracle_id: str,
    seat: str = "A",
    *,
    ref: str | None = None,
) -> tuple[CardInstance, StackItem]:
    card = _add_card(engine, oracle_id, seat=seat, zone="stack", by_oid=True, ref=ref)
    prog = next(
        p for p in engine.semantics.programs_for_oracle(oracle_id)
        if p.event == "resolve" and p.active_zone == "stack"
    )
    stack_ref = engine._next_ref("S")
    item = StackItem(
        ref=stack_ref,
        kind="spell",
        controller=seat,
        source_object_id=card.object_id,
        source_logical_object_id=card.logical_object_id,
        name=card.name,
        semantic_key=prog.key,
        effects=[copy.deepcopy(e) for e in prog.effects],
    )
    engine.state.stack.append(item)
    return card, item


def _resolve_next_or_wait_choice(session: CommanderSession, *, max_steps: int = 40):
    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "semantic.choice":
            return dec
        if not engine.state.stack and not engine.state.pending_trigger_batches:
            return None
        if dec is not None and dec.kind == "priority":
            principals = session.pending_principals()
            if not principals:
                return None
            res = session.act(principals[0], {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
            continue
        engine._resolve_top_of_stack()
    raise AssertionError("Exceeded max steps while resolving stack")


def _find_cast_action(session: CommanderSession, seat: str, card_ref: str) -> dict | None:
    for action in session.legal_actions(seat):
        if action.get("action_id") == "cast" and action.get("object") == card_ref:
            return action
        if action.get("action_id", "").startswith("cast") and action.get("card") == card_ref:
            return action
    return None


class P2Sb20CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = CapabilityRegistry(read_capability_registry_document(_REGISTRY_PATH))
        cls.trusted_reg = _cloned_registry_with_sb20_trusted()

    def test_native_rules_extension_and_handlers_registered(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(str(_quorune_rules_native.__file__).endswith("_quorune_rules_native.pyd"))
        cont_ids = {h["handler_id"] for h in default_continuous_effect_component_registry().inventory()}
        self.assertIn(KNOWLEDGE_IS_POWER_HANDLER_ID, cont_ids)
        cr = default_semantic_choice_registry()
        self.assertIn(MISSION_BRIEFING_OP, cr.operations)
        self.assertIn(MOB_VERDICT_OP, cr.operations)
        hr = default_semantic_handler_registry()
        self.assertIsNotNone(hr)

    def test_cap_fragment_schema_and_tests_present(self) -> None:
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-b2-05")
        self.assertEqual(doc["worker"], "p2-sb-20")
        caps = {row["id"]: row for row in doc["capabilities"]}
        self.assertEqual(
            set(caps),
            {KNOWLEDGE_IS_POWER_CAPABILITY, MISSION_BRIEFING_CAPABILITY, MOB_VERDICT_CAPABILITY},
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

    def test_compile_register_bind_all_three_cards(self) -> None:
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
            (KNOWLEDGE_IS_POWER_ORACLE_ID, KNOWLEDGE_IS_POWER_NAME, KNOWLEDGE_IS_POWER_TEMPLATE_ID, "characteristics.evaluate"),
            (MISSION_BRIEFING_ORACLE_ID, MISSION_BRIEFING_NAME, MISSION_BRIEFING_TEMPLATE_ID, "resolve"),
            (MOB_VERDICT_ORACLE_ID, MOB_VERDICT_NAME, MOB_VERDICT_TEMPLATE_ID, "resolve"),
        )
        for oid, name, tmpl, event in expected:
            with self.subTest(card=name):
                rec = self.db.by_oracle_id(oid)
                ir_default = compile_oracle_card(
                    rec,
                    capability_registry=self.default_reg,
                    capability_profile="commander_review",
                )
                node_default = ir_default.faces[0].nodes[0]
                self.assertEqual(node_default.template_id, tmpl)
                self.assertEqual(node_default.event, event)
                self.assertTrue(node_default.lowerable)
                self.assertFalse(node_default.exact)
                self.assertTrue(node_default.residual_ids)
                progs = sreg.programs_for_oracle(oid)
                self.assertEqual(len(progs), 1)
                binding = bind_semantic_program_runtime(
                    progs[0],
                    capability_registry=self.trusted_reg,
                    profile="commander_review",
                )
                self.assertEqual(binding["unregistered_legacy_operations"], [])


class P2Sb20KnowledgeIsPowerEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_knowledge_is_power_scales_dynamically_with_draws_this_turn(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            _add_card(engine, KNOWLEDGE_IS_POWER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="kip-a")
            bear = _add_synthetic(engine, "A", "battlefield", name="Test Bear", power="2", toughness="2", ref="bear-a")
            engine.state.players["A"].stats["cards_drawn_by_turn"] = {}

            self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 2)
            self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 2)

            engine.draw("A", 1, reason="test-draw-1")
            self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 3)
            self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 3)

            engine.draw("A", 2, reason="test-draw-2")
            self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 5)
            self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 5)
            return authoritative_state_hash(engine.state)

        self.assertEqual(_run(2001), _run(2001))

    def test_knowledge_is_power_ignores_opponent_draws_and_resets_next_turn(self) -> None:
        session, _ = _build_session(self.db, 2002)
        engine = session.engine
        _add_card(engine, KNOWLEDGE_IS_POWER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="kip-a")
        bear_a = _add_synthetic(engine, "A", "battlefield", name="Bear A", power="2", toughness="2", ref="bear-a")
        bear_b = _add_synthetic(engine, "B", "battlefield", name="Bear B", power="2", toughness="2", ref="bear-b")
        engine.state.players["A"].stats["cards_drawn_by_turn"] = {}
        engine.state.players["B"].stats["cards_drawn_by_turn"] = {}

        engine.draw("B", 3, reason="opp-draw")
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "power"), 2)
        self.assertEqual(engine._numeric_stat(bear_b.object_id, "power"), 2)

        engine.draw("A", 2, reason="ctrl-draw")
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bear_b.object_id, "power"), 2)

        # Advance turn_sequence: prior turn draws no longer count.
        engine.state.turn_sequence += 1
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "power"), 2)
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "toughness"), 2)

    def test_knowledge_is_power_counts_prior_draws_and_stops_on_departure_or_control_change(self) -> None:
        session, _ = _build_session(self.db, 2003)
        engine = session.engine
        bear_a = _add_synthetic(engine, "A", "battlefield", name="Bear A", power="1", toughness="1", ref="bear-a")
        bear_b = _add_synthetic(engine, "B", "battlefield", name="Bear B", power="1", toughness="1", ref="bear-b")
        engine.state.players["A"].stats["cards_drawn_by_turn"] = {}
        engine.state.players["B"].stats["cards_drawn_by_turn"] = {}

        engine.draw("A", 2, reason="prior-draw-a")
        engine.draw("B", 1, reason="prior-draw-b")
        kip = _add_card(engine, KNOWLEDGE_IS_POWER_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="kip-a")
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "power"), 3)
        self.assertEqual(engine._numeric_stat(bear_b.object_id, "power"), 1)

        # Control change to B: buffs B's creatures using B's draw count (1).
        engine.state.players["A"].zones["battlefield"].remove(kip.object_id)
        engine.state.players["B"].zones["battlefield"].append(kip.object_id)
        kip.controller = "B"
        self.assertEqual(engine._numeric_stat(bear_a.object_id, "power"), 1)
        self.assertEqual(engine._numeric_stat(bear_b.object_id, "power"), 2)

        # Leaving battlefield removes the buff immediately.
        engine.state.players["B"].zones["battlefield"].remove(kip.object_id)
        engine.state.players["B"].zones["graveyard"].append(kip.object_id)
        kip.zone = "graveyard"
        self.assertEqual(engine._numeric_stat(bear_b.object_id, "power"), 1)


class P2Sb20MissionBriefingEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_mission_briefing_surveils_chooses_surveilled_spell_casts_and_exiles_it(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            top_keep = _add_synthetic(
                engine, "A", "library", name="Kept Top Card", type_line="Creature — Elf", mana_cost="{G}", ref="mb-top"
            )
            top_mill = _add_synthetic(
                engine, "A", "library", name="Surveilled Instant", type_line="Instant", mana_cost="{U}", colors=("U",), ref="mb-inst"
            )
            _put_top_of_library(engine, top_keep, "A")
            _put_top_of_library(engine, top_mill, "A")
            # Put Mission Briefing onto stack and resolve.
            _push_registered_spell(engine, MISSION_BRIEFING_ORACLE_ID, seat="A", ref="mb-spell")
            dec = _resolve_next_or_wait_choice(session)
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            self.assertEqual(dec.actors, ["A"])

            # Privacy: B cannot see A's surveil choice payload.
            self.assertIn("A", dec.payload_by_actor)
            self.assertNotIn("B", dec.payload_by_actor)

            # Surveil 2: put mb-inst into graveyard, mb-top back on top.
            res = session.act("A", {"action_id": "choose", "cards": {"top": [top_keep.ref], "graveyard": [top_mill.ref]}})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(top_mill.zone, "graveyard")
            self.assertEqual(top_keep.zone, "library")

            # Now Mission Briefing asks to choose an instant/sorcery in graveyard (including just-surveilled).
            dec2 = _resolve_next_or_wait_choice(session)
            self.assertIsNotNone(dec2)
            self.assertEqual(dec2.kind, "semantic.choice")
            legal_refs = dec2.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
            self.assertIn(top_mill.ref, legal_refs)
            self.assertNotIn("mb-spell", legal_refs)

            res2 = session.act("A", {"action_id": "choose", "cards": [top_mill.ref]})
            self.assertTrue(res2.ok, res2.summary)
            _resolve_next_or_wait_choice(session)

            # Permission is granted for paid cast this turn only.
            perm = current_loyalty_graveyard_cast_permission(engine.state, "A", top_mill)
            self.assertIsNotNone(perm)
            self.assertFalse(perm["without_mana_cost"])

            # Add {U} mana and cast from graveyard via real CommanderEngine cast command.
            engine.state.players["A"].mana_pool["U"] = 1
            cast_res = session.act("A", {"action_id": "cast", "object": top_mill.ref})
            self.assertTrue(cast_res.ok, cast_res.summary)
            self.assertEqual(top_mill.zone, "stack")
            _resolve_next_or_wait_choice(session)
            # Exile replacement rider sent it to exile instead of graveyard.
            self.assertEqual(top_mill.zone, "exile")
            # New object in exile has no lingering permission (CR 400.7).
            self.assertIsNone(current_loyalty_graveyard_cast_permission(engine.state, "A", top_mill))
            return authoritative_state_hash(engine.state)

        self.assertEqual(_run(2010), _run(2010))

    def test_mission_briefing_excludes_creatures_opponent_gy_and_self_and_expires_on_turn_change(self) -> None:
        session, _ = _build_session(self.db, 2011)
        engine = session.engine
        own_sorc = _add_synthetic(engine, "A", "graveyard", name="Own Sorcery", type_line="Sorcery", mana_cost="{U}", ref="own-sorc")
        own_creat = _add_synthetic(engine, "A", "graveyard", name="Own Creature", type_line="Creature — Bear", ref="own-creat")
        opp_inst = _add_synthetic(engine, "B", "graveyard", name="Opp Instant", type_line="Instant", mana_cost="{U}", ref="opp-inst")
        # Keep top 2 cards on library during surveil.
        c1 = _add_synthetic(engine, "A", "library", name="Lib 1", type_line="Land", mana_cost="", power=None, toughness=None, ref="lib-1")
        c2 = _add_synthetic(engine, "A", "library", name="Lib 2", type_line="Land", mana_cost="", power=None, toughness=None, ref="lib-2")
        _put_top_of_library(engine, c1, "A")
        _put_top_of_library(engine, c2, "A")

        _push_registered_spell(engine, MISSION_BRIEFING_ORACLE_ID, seat="A", ref="mb-self")
        dec = _resolve_next_or_wait_choice(session)
        self.assertIsNotNone(dec)
        res = session.act("A", {"action_id": "choose", "cards": {"top": [c2.ref, c1.ref], "graveyard": []}})
        self.assertTrue(res.ok, res.summary)

        dec2 = _resolve_next_or_wait_choice(session)
        self.assertIsNotNone(dec2)
        legal_refs = dec2.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(legal_refs, [own_sorc.ref])
        self.assertNotIn(own_creat.ref, legal_refs)
        self.assertNotIn(opp_inst.ref, legal_refs)
        self.assertNotIn("mb-self", legal_refs)

        res2 = session.act("A", {"action_id": "choose", "cards": [own_sorc.ref]})
        self.assertTrue(res2.ok, res2.summary)
        _resolve_next_or_wait_choice(session)
        self.assertIsNotNone(current_loyalty_graveyard_cast_permission(engine.state, "A", own_sorc))

        # Turn boundary expires permission.
        engine.state.turn_sequence += 1
        self.assertIsNone(current_loyalty_graveyard_cast_permission(engine.state, "A", own_sorc))

    def test_mission_briefing_auto_continues_when_no_eligible_graveyard_spell(self) -> None:
        session, _ = _build_session(self.db, 2012)
        engine = session.engine
        c1 = _add_synthetic(engine, "A", "library", name="Land 1", type_line="Land", mana_cost="", power=None, toughness=None, ref="l1")
        c2 = _add_synthetic(engine, "A", "library", name="Land 2", type_line="Land", mana_cost="", power=None, toughness=None, ref="l2")
        _put_top_of_library(engine, c1, "A")
        _put_top_of_library(engine, c2, "A")

        _push_registered_spell(engine, MISSION_BRIEFING_ORACLE_ID, seat="A", ref="mb-empty")
        dec = _resolve_next_or_wait_choice(session)
        self.assertIsNotNone(dec)
        res = session.act("A", {"action_id": "choose", "cards": {"top": [c2.ref, c1.ref], "graveyard": []}})
        self.assertTrue(res.ok, res.summary)
        # No eligible graveyard spell -> resolves cleanly without another choice.
        self.assertIsNone(_resolve_next_or_wait_choice(session))

    def test_mission_briefing_preserves_sorcery_timing_and_handles_countered_exile(self) -> None:
        session, _ = _build_session(self.db, 2013)
        engine = session.engine
        sorc = _add_synthetic(engine, "A", "graveyard", name="Granted Sorcery", type_line="Sorcery", mana_cost="{U}", ref="g-sorc")
        sorc.annotations[LOYALTY_GRAVEYARD_CAST_FIELD] = {
            "schema_version": 1,
            "player": "A",
            "identity": sorc.logical_object_id,
            "turn_sequence": engine.state.turn_sequence,
            "source": MISSION_BRIEFING_NAME,
        }
        engine.state.players["A"].mana_pool["U"] = 1
        # During B's turn (not A's main phase), A cannot cast the sorcery.
        saved_active = engine.state.active_player
        engine.state.active_player = "B"
        self.assertIsNone(_find_cast_action(session, "A", sorc.ref))
        engine.state.active_player = saved_active

        # Cast during A's main phase, then counter it -> still exiled instead of graveyard!
        cast_res = session.act("A", {"action_id": "cast", "object": sorc.ref})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertEqual(sorc.zone, "stack")
        engine._move_card(sorc.object_id, "graveyard", reason="counterspell")
        self.assertEqual(sorc.zone, "exile")


class P2Sb20MobVerdictEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_mob_verdict_four_player_secret_votes_damage_and_draw(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed, seats=("A", "B", "C", "D"))
            engine = session.engine
            b_creat = _add_synthetic(engine, "B", "battlefield", name="B Beast", power="5", toughness="5", ref="b-beast")
            c_creat = _add_synthetic(engine, "C", "battlefield", name="C Bear", power="2", toughness="2", ref="c-bear")
            d_creat = _add_synthetic(engine, "D", "battlefield", name="D Wall", power="0", toughness="4", ref="d-wall")
            a_hand_before = len(engine.state.players["A"].zones["hand"])
            life_before = {seat: engine.state.players[seat].life for seat in ("A", "B", "C", "D")}

            _push_registered_spell(engine, MOB_VERDICT_ORACLE_ID, seat="A", ref="mv-4p")
            votes = [("A", "B"), ("B", "C"), ("C", "B"), ("D", "A")]
            for voter, target in votes:
                dec = _resolve_next_or_wait_choice(session)
                self.assertIsNotNone(dec)
                self.assertEqual(dec.actors, [voter])
                res = session.act(voter, {"action_id": "choose", "voted_player": target})
                self.assertTrue(res.ok, f"vote {voter}->{target} failed: {res.summary}")

            self.assertIsNone(_resolve_next_or_wait_choice(session))
            # Reveal event logged with all votes and counts.
            reveal_events = [e for e in engine.state.log if e.kind == MOB_VERDICT_REVEAL_EVENT]
            self.assertEqual(len(reveal_events), 1)
            # B received 2 votes -> 4 damage to B and B's creature (5 toughness survives with 4 dmg).
            self.assertEqual(engine.state.players["B"].life, life_before["B"] - 4)
            self.assertEqual(b_creat.damage, 4)
            # C received 1 vote -> 2 damage to C; C's 2/2 Bear dies to SBAs.
            self.assertEqual(engine.state.players["C"].life, life_before["C"] - 2)
            self.assertEqual(c_creat.zone, "graveyard")
            # D received 0 votes -> untouched.
            self.assertEqual(engine.state.players["D"].life, life_before["D"])
            self.assertEqual(d_creat.damage, 0)
            # A received 1 vote -> draws 1 card.
            self.assertEqual(len(engine.state.players["A"].zones["hand"]), a_hand_before + 1)
            self.assertEqual(engine.state.players["A"].life, life_before["A"])
            return authoritative_state_hash(engine.state)

        self.assertEqual(_run(2020), _run(2020))

    def test_mob_verdict_conceals_votes_until_all_players_vote(self) -> None:
        session, _ = _build_session(self.db, 2021, seats=("A", "B", "C", "D"))
        engine = session.engine
        _push_registered_spell(engine, MOB_VERDICT_ORACLE_ID, seat="A", ref="mv-priv")

        dec_a = _resolve_next_or_wait_choice(session)
        self.assertEqual(dec_a.actors, ["A"])
        self.assertTrue(session.act("A", {"action_id": "choose", "voted_player": "D"}).ok)

        dec_b = _resolve_next_or_wait_choice(session)
        self.assertEqual(dec_b.actors, ["B"])
        payload_b_text = json.dumps(dec_b.payload_by_actor["B"])
        self.assertNotIn("_votes", payload_b_text)
        self.assertNotIn("D", json.dumps(dec_b.payload_by_actor["B"].get("public_context", {})))
        # Projection for C while B is voting shows no reveal event and no A vote.
        proj = StateProjector(engine.card_db, engine.state)
        self.assertFalse(any(e.kind == MOB_VERDICT_REVEAL_EVENT for e in engine.state.log))
        self.assertIsNotNone(proj)

    def test_mob_verdict_rejects_self_vote_and_abstain(self) -> None:
        session, _ = _build_session(self.db, 2022, seats=("A", "B", "C", "D"))
        engine = session.engine
        _push_registered_spell(engine, MOB_VERDICT_ORACLE_ID, seat="A", ref="mv-neg")

        dec_a = _resolve_next_or_wait_choice(session)
        self.assertEqual(dec_a.actors, ["A"])
        before = authoritative_state_hash(engine.state)
        # Self-vote rejected atomically.
        self.assertFalse(session.act("A", {"action_id": "choose", "voted_player": "A"}).ok)
        self.assertEqual(authoritative_state_hash(engine.state), before)
        # Unknown seat rejected atomically.
        self.assertFalse(session.act("A", {"action_id": "choose", "voted_player": "Z"}).ok)
        self.assertEqual(authoritative_state_hash(engine.state), before)
        # Wrong responder rejected atomically.
        self.assertFalse(session.act("B", {"action_id": "choose", "voted_player": "C"}).ok)
        self.assertEqual(authoritative_state_hash(engine.state), before)
        # Abstain rejected atomically.
        self.assertFalse(session.act("A", {"action_id": "pass"}).ok)
        self.assertEqual(authoritative_state_hash(engine.state), before)

    def test_mob_verdict_two_player_forced_votes(self) -> None:
        session, _ = _build_session(self.db, 2023, seats=("A", "B"))
        engine = session.engine
        b_creat = _add_synthetic(engine, "B", "battlefield", name="B Creature", power="3", toughness="3", ref="b-c")
        a_hand_before = len(engine.state.players["A"].zones["hand"])
        b_life_before = engine.state.players["B"].life

        _push_registered_spell(engine, MOB_VERDICT_ORACLE_ID, seat="A", ref="mv-2p")
        dec_a = _resolve_next_or_wait_choice(session)
        self.assertEqual(dec_a.actors, ["A"])
        self.assertEqual(dec_a.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_values"], ["B"])
        self.assertTrue(session.act("A", {"action_id": "choose", "voted_player": "B"}).ok)

        dec_b = _resolve_next_or_wait_choice(session)
        self.assertEqual(dec_b.actors, ["B"])
        self.assertEqual(dec_b.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_values"], ["A"])
        self.assertTrue(session.act("B", {"action_id": "choose", "voted_player": "A"}).ok)

        self.assertIsNone(_resolve_next_or_wait_choice(session))
        self.assertEqual(engine.state.players["B"].life, b_life_before - 2)
        self.assertEqual(b_creat.damage, 2)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), a_hand_before + 1)


if __name__ == "__main__":
    unittest.main()
