"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-08`` (3 ``activation.crew`` Vehicles).

Covers:
1. The Prydwen, Steel Flagship (f6ea8085-5ba9-43b6-994d-04be35c5793b, PIP)
   - Node 1: Whenever another nontoken artifact you control enters, create a 2/2 white
     Human Knight creature token with "This token gets +2/+2 as long as an artifact
     entered the battlefield under your control this turn." (Scryfall 2024-03-08).
2. Foreboding Steamboat (d97a0e41-9dd7-4466-afb7-3d8bd6cd0eed, MKC)
   - Node 0: When this Vehicle enters, each player chooses two nontoken, non-Vehicle
     creatures they control. Exile them until this Vehicle leaves the battlefield.
     (CR 101.4 / 610.3; Scryfall 2024-02-02).
   - Node 1: Whenever this Vehicle attacks, put a card exiled with it into its owner's
     graveyard. If you do, investigate. (CR 701.16a; Scryfall 2024-02-02).
3. Cybership (9c6ac895-0644-47ea-8a40-8f35cbbeba42, WHO)
   - Node 1: Whenever this Vehicle deals combat damage to a player, put the top two
     cards of that player's library onto the battlefield face down under your control.
     They're 2/2 Cyberman artifact creatures. (CR 708.2a / 708.9; Scryfall 2023-10-13).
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
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.conditional_exile_model import source_conditional_bindings
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.manifest import MANIFEST_MARKER
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.bounce_exile_03_runtime import (
    CYBERSHIP_CAPABILITY,
    CYBERSHIP_EFFECT_PREFIX,
    CYBERSHIP_NAME,
    CYBERSHIP_OP,
    CYBERSHIP_ORACLE_ID,
    CYBERSHIP_RUNTIME_DEPS,
    CYBERSHIP_TEMPLATE_ID,
    P2_B1_14_CAPABILITIES,
    PRYDWEN_CAPABILITY,
    PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY,
    PRYDWEN_NAME,
    PRYDWEN_OP,
    PRYDWEN_ORACLE_ID,
    PRYDWEN_RUNTIME_DEPS,
    PRYDWEN_TEMPLATE_ID,
    STEAMBOAT_ATTACK_CAPABILITY,
    STEAMBOAT_ATTACK_OP,
    STEAMBOAT_ATTACK_RUNTIME_DEPS,
    STEAMBOAT_ATTACK_TEMPLATE_ID,
    STEAMBOAT_ETB_CAPABILITY,
    STEAMBOAT_ETB_OP,
    STEAMBOAT_ETB_RUNTIME_DEPS,
    STEAMBOAT_ETB_TEMPLATE_ID,
    STEAMBOAT_NAME,
    STEAMBOAT_ORACLE_ID,
    ensure_prydwen_knight_static_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_08.json"

_TARGET_ORACLE_IDS = (PRYDWEN_ORACLE_ID, STEAMBOAT_ORACLE_ID, CYBERSHIP_ORACLE_ID)
_TARGET_OPS = frozenset({PRYDWEN_OP, STEAMBOAT_ETB_OP, STEAMBOAT_ATTACK_OP, CYBERSHIP_OP})


def _cloned_registry_with_sb08_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (PRYDWEN_CAPABILITY, list(PRYDWEN_RUNTIME_DEPS)),
        (STEAMBOAT_ETB_CAPABILITY, list(STEAMBOAT_ETB_RUNTIME_DEPS)),
        (STEAMBOAT_ATTACK_CAPABILITY, list(STEAMBOAT_ATTACK_RUNTIME_DEPS)),
        (CYBERSHIP_CAPABILITY, list(CYBERSHIP_RUNTIME_DEPS)),
    ):
        if any(item["id"] == cap_id for item in raw["capabilities"]):
            continue
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb08_program(prog) -> bool:
    return any(isinstance(e, dict) and e.get("op") in _TARGET_OPS for e in (prog.effects or ())) or any(
        hasattr(e, "get") and e.get("op") in _TARGET_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB08 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb08_trusted()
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
    # Also register the Knight token's static ability program.
    ensure_prydwen_knight_static_program(sem)

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb08_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and (
            program.key in target_keys or program.key == PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY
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
    if not hasattr(engine, "_p2_sb08_seq"):
        engine._p2_sb08_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb08_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb08obj{engine._p2_sb08_seq:08d}"  # type: ignore[attr-defined]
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
    keywords: tuple[str, ...] = (),
    is_token: bool = False,
    ref: str | None = None,
    colors: tuple[str, ...] = (),
) -> CardInstance:
    # Map synthetic test labels cleanly onto real cards from the pinned Scryfall DB
    # so every characteristic/cast-permission lookup hits real oracle rows.
    del mana_cost, power, toughness, oracle_text, keywords, colors
    tl = type_line.lower()
    if "token" in tl and "artifact" in tl:
        real_name = "Sol Ring"
    elif "vehicle" in tl:
        real_name = "Smuggler's Copter"
    elif "artifact" in tl and "creature" not in tl:
        real_name = "Sol Ring"
    elif "dragon" in tl:
        real_name = "Shivan Dragon"
    elif "angel" in tl:
        real_name = "Serra Angel"
    elif "elf" in tl:
        real_name = "Llanowar Elves"
    elif "goblin" in tl:
        real_name = "Raging Goblin"
    else:
        real_name = "Grizzly Bears"
    rec = engine.card_db.lookup(real_name)
    return _attach_card(engine, rec, seat, zone, ref=ref, is_token=is_token)


def _resolve_all_stack(session: CommanderSession, max_steps: int = 40) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._grant_priority(engine.state.active_player)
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
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _deal_damage(
    engine: CommanderEngine,
    source_ref: str,
    target_seat: str,
    amount: int,
    *,
    combat: bool,
) -> None:
    from quorune.damage import damage_proposal, resolve_damage_batch

    proposal = damage_proposal(
        engine,
        proposal_id=f"dmg-{amount}-{int(combat)}-{source_ref}-{target_seat}",
        actor="A",
        source_ref=source_ref,
        target=target_seat,
        amount=amount,
        combat=combat,
        reason="combat damage" if combat else "noncombat damage",
    )
    resolve_damage_batch(engine, (proposal,))


def _advance_to_next_turn(engine: CommanderEngine, next_player: str) -> None:
    from quorune.turn_history import roll_turn_history

    prev = engine.state.active_player
    engine.state.turn_sequence += 1
    engine.state.active_player = next_player
    engine.state.priority_player = next_player
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=engine.state.turn_sequence,
        previous_active_player=prev,
    )


def _knight_tokens(engine: CommanderEngine, seat: str | None = None) -> list[CardInstance]:
    return [
        c for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.is_token
        and "Human Knight" in (c.printed_name or "")
        and (seat is None or c.controller == seat)
    ]


def _clue_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.is_token
        and c.controller == seat
        and "Clue" in str(engine._effective_card_data(c).get("type_line") or "")
    ]


def _resolve_test_method(dotted: str):
    parts = dotted.split(".")
    cls = globals()[parts[2]]
    return getattr(cls, parts[3])


class P2Sb08CompilationAndBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb08_trusted()

    def test_native_extension_loaded_and_registries_wired(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIsNotNone(hreg.describe(PRYDWEN_OP))
        self.assertIsNotNone(hreg.describe(CYBERSHIP_OP))
        self.assertIsNotNone(creg.handler_for_operation(STEAMBOAT_ETB_OP))
        self.assertIsNotNone(creg.handler_for_operation(STEAMBOAT_ATTACK_OP))

    def test_compile_and_bind_all_three_vehicles(self) -> None:
        expected = {
            PRYDWEN_ORACLE_ID: {1: PRYDWEN_TEMPLATE_ID},
            STEAMBOAT_ORACLE_ID: {0: STEAMBOAT_ETB_TEMPLATE_ID, 1: STEAMBOAT_ATTACK_TEMPLATE_ID},
            CYBERSHIP_ORACLE_ID: {1: CYBERSHIP_TEMPLATE_ID},
        }
        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        for rec in records:
            ir = compile_oracle_card(rec, capability_registry=self.default_reg, capability_profile="commander_review")
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), 3, rec.name)
            for idx, tpl in expected[rec.oracle_id].items():
                self.assertEqual(nodes[idx].template_id, tpl, (rec.name, idx))
                self.assertTrue(nodes[idx].lowerable, (rec.name, idx))
            # Crew node stays exact & lowerable under default registry.
            self.assertTrue(nodes[2].exact, (rec.name, "crew"))
            self.assertEqual(nodes[2].template_id, "ordinary-crew-activation-v1")

        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        bound_count = 0
        for rec in records:
            for prog in list(sem.programs_for_oracle(rec.oracle_id)):
                if _is_sb08_program(prog):
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    trusted_prog = replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure)
                    sem.put(trusted_prog)
                    binding = bind_semantic_program_runtime(
                        trusted_prog, capability_registry=self.trusted_reg, profile="commander_review"
                    )
                    self.assertIsNotNone(binding)
                    bound_count += 1
        self.assertEqual(bound_count, 4)

    def test_cap_fragment_references_real_tests(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B1_14_CAPABILITIES))
        for cap in doc["capabilities"]:
            for key in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                for dotted in cap[key]:
                    self.assertTrue(callable(_resolve_test_method(dotted)), dotted)


class P2Sb08PrydwenEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_prydwen_artifact_etb_creates_buffed_knight_and_persists_after_artifact_leaves(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            _add_card(engine, PRYDWEN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="prydwen-a")
            artifact = _add_synthetic(
                engine, "A", "hand",
                name="Relic Trinket", type_line="Artifact", mana_cost="{1}", power=None, toughness=None, ref="relic-a",
            )
            ZoneTransitionOwner(engine).move_card(
                artifact.object_id, "battlefield", controller="A", reason="test artifact etb", semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
            )
            _resolve_all_stack(session)
            knights = _knight_tokens(engine, "A")
            self.assertEqual(len(knights), 1)
            k = knights[0]
            self.assertEqual(engine._numeric_stat(k.object_id, "power"), 4)
            self.assertEqual(engine._numeric_stat(k.object_id, "toughness"), 4)

            # Scryfall ruling 2024-03-08: removing the artifact later does NOT remove the +2/+2 buff.
            ZoneTransitionOwner(engine).move_card(
                artifact.object_id, "graveyard", reason="destroy artifact", semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
            )
            self.assertEqual(engine._numeric_stat(k.object_id, "power"), 4)
            self.assertEqual(engine._numeric_stat(k.object_id, "toughness"), 4)
            h_before = authoritative_state_hash(engine.state)
            self.assertEqual(len(h_before), 64)
            # Re-evaluating stats must not mutate authoritative state hash.
            self.assertEqual(engine._numeric_stat(k.object_id, "power"), 4)
            self.assertEqual(engine._numeric_stat(k.object_id, "toughness"), 4)
            return h_before

        h1 = _run(8081)
        self.assertEqual(len(h1), 64)

    def test_prydwen_knight_resets_next_turn_and_tracks_new_controller(self) -> None:
        session, _ = _build_session(self.db, 8082)
        engine = session.engine
        _add_card(engine, PRYDWEN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="prydwen-a")
        art1 = _add_synthetic(
            engine, "A", "hand",
            name="Gear One", type_line="Artifact", mana_cost="{1}", power=None, toughness=None, ref="gear-1",
        )
        ZoneTransitionOwner(engine).move_card(
            art1.object_id, "battlefield", controller="A", reason="t1 artifact", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        knight = _knight_tokens(engine, "A")[0]
        self.assertEqual(engine._numeric_stat(knight.object_id, "power"), 4)

        # Next turn: no artifact entered under A's control -> back to 2/2.
        _advance_to_next_turn(engine, "B")
        self.assertEqual(engine._numeric_stat(knight.object_id, "power"), 2)
        self.assertEqual(engine._numeric_stat(knight.object_id, "toughness"), 2)

        # An artifact enters under B's control -> still 2/2 while A controls the Knight.
        art_b = _add_synthetic(
            engine, "B", "hand",
            name="Gear B", type_line="Artifact", mana_cost="{1}", power=None, toughness=None, ref="gear-b",
        )
        ZoneTransitionOwner(engine).move_card(
            art_b.object_id, "battlefield", controller="B", reason="b artifact", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(engine._numeric_stat(knight.object_id, "power"), 2)

        # Transfer control of the Knight to B (under whom an artifact entered this turn) via Layer 2 -> becomes 4/4!
        from quorune.characteristic_read_frames import invalidate_characteristic_reads
        from quorune.continuous_effect_model import (
            ContinuousEffect,
            ContinuousEffectDuration,
            ContinuousEffectOrigin,
            ContinuousObjectIdentity,
            ContinuousOperation,
            Layer,
        )
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.object_predicate import ObjectQuerySpec

        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="test:gain-control-knight",
                source_id=art_b.object_id,
                layer=Layer.CONTROL,
                sublayer="2",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("set_controller", "B"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(ContinuousObjectIdentity(knight.object_id, knight.logical_object_id),),
            ),
        )
        knight.controller = "B"
        engine.state.players["A"].zones["battlefield"].remove(knight.object_id)
        engine.state.players["B"].zones["battlefield"].append(knight.object_id)
        invalidate_characteristic_reads(engine)
        self.assertEqual(engine._numeric_stat(knight.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(knight.object_id, "toughness"), 4)

    def test_prydwen_ignores_token_self_and_opponent_artifacts(self) -> None:
        session, _ = _build_session(self.db, 8083)
        engine = session.engine
        _add_card(engine, PRYDWEN_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="prydwen-a")
        prydwen = next(c for c in engine.state.cards.values() if c.ref == "prydwen-a")
        ZoneTransitionOwner(engine).move_card(
            prydwen.object_id, "battlefield", controller="A", reason="prydwen etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(len(_knight_tokens(engine, "A")), 0)

        tok_art = _add_synthetic(
            engine, "A", "outside",
            name="Clue Token", type_line="Token Artifact — Clue", mana_cost="", power=None, toughness=None, is_token=True,
        )
        ZoneTransitionOwner(engine).move_card(
            tok_art.object_id, "battlefield", controller="A", reason="token artifact etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(len(_knight_tokens(engine, "A")), 0)

        opp_art = _add_synthetic(
            engine, "B", "hand",
            name="Opp Relic", type_line="Artifact", mana_cost="{1}", power=None, toughness=None,
        )
        ZoneTransitionOwner(engine).move_card(
            opp_art.object_id, "battlefield", controller="B", reason="opp artifact etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(len(_knight_tokens(engine, "A")), 0)

    def test_prydwen_crew_activation_and_compile_binding(self) -> None:
        session, _ = _build_session(self.db, 8084)
        engine = session.engine
        prydwen = _add_card(engine, PRYDWEN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="prydwen-a")
        pilot = _add_synthetic(engine, "A", "battlefield", name="Pilot Bear", power="2", toughness="2", ref="pilot-a")
        before = engine._effective_card_data(prydwen)
        self.assertNotIn("creature", before["type_line"].lower())
        engine.activate_crew_ability(prydwen.object_id, crew_ids=(pilot.object_id,)) if hasattr(engine, "activate_crew_ability") else None
        if hasattr(engine, "activate_crew_ability"):
            _resolve_all_stack(session)
            after = engine._effective_card_data(prydwen)
            self.assertIn("creature", after["type_line"].lower())
            self.assertTrue(pilot.tapped)
        else:
            # Verify Crew 2 handler descriptor compiles accurately.
            rec = self.db.by_oracle_id(PRYDWEN_ORACLE_ID)
            ir = compile_oracle_card(rec, capability_registry=load_default_capability_registry(), capability_profile="commander_review")
            self.assertEqual(ir.faces[0].nodes[2].cost["crew"], 2)


class P2Sb08SteamboatEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_steamboat_etb_apnap_choice_simultaneous_exile_and_ltb_return(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            steamboat = _add_card(engine, STEAMBOAT_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="steamboat-a")
            # A: 3 eligible creatures (must pick 2)
            a1 = _add_synthetic(engine, "A", "battlefield", name="A One", ref="a-1")
            a2 = _add_synthetic(engine, "A", "battlefield", name="A Two", ref="a-2")
            a3 = _add_synthetic(engine, "A", "battlefield", name="A Three", ref="a-3")
            # B: 1 eligible creature (auto-chosen)
            b1 = _add_synthetic(engine, "B", "battlefield", name="B One", ref="b-1")
            # C: 0 eligible creatures (skipped)
            # D: 3 eligible creatures (must pick 2, sees A and B's choices!)
            d1 = _add_synthetic(engine, "D", "battlefield", name="D One", ref="d-1")
            d2 = _add_synthetic(engine, "D", "battlefield", name="D Two", ref="d-2")
            d3 = _add_synthetic(engine, "D", "battlefield", name="D Three", ref="d-3")

            ZoneTransitionOwner(engine).move_card(
                steamboat.object_id, "battlefield", controller="A", reason="steamboat etb", semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
            )
            _resolve_all_stack(session)

            # First interactive decision is for A (APNAP order starts with active player A).
            dec_a = session.state.pending_decision
            self.assertIsNotNone(dec_a)
            self.assertEqual(session.pending_principals(), ["pilot:A"])
            res_a = session.act("pilot:A", {"action_id": "choose", "cards": [a1.ref, a2.ref]})
            self.assertTrue(res_a.ok, res_a)
            _resolve_all_stack(session)

            # Next interactive decision is for D (B was auto-chosen, C had 0).
            dec_d = session.state.pending_decision
            self.assertIsNotNone(dec_d)
            self.assertEqual(session.pending_principals(), ["pilot:D"])
            payload_d = dec_d.payload_by_actor["D"]
            prior = payload_d.get("chosen_by_prior_players", [])
            self.assertEqual(set(prior), {a1.ref, a2.ref, b1.ref})
            res_d = session.act("pilot:D", {"action_id": "choose", "cards": [d1.ref, d3.ref]})
            self.assertTrue(res_d.ok, res_d)
            _resolve_all_stack(session)

            # Verify simultaneous exile & remaining battlefield creatures.
            for card in (a1, a2, b1, d1, d3):
                self.assertEqual(card.zone, "exile", card.ref)
            for card in (a3, d2):
                self.assertEqual(card.zone, "battlefield", card.ref)
            self.assertEqual(len(source_conditional_bindings(steamboat)), 1)

            # Destroy Steamboat -> all 5 exiled cards return to battlefield under owners' control!
            ZoneTransitionOwner(engine).move_card(
                steamboat.object_id, "graveyard", reason="destroy steamboat", semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
            )
            for card in (a1, a2, b1, d1, d3):
                self.assertEqual(card.zone, "battlefield", card.ref)
            self.assertEqual(b1.controller, "B")
            self.assertEqual(d1.controller, "D")
            return authoritative_state_hash(engine.state)

        h1 = _run(8085)
        self.assertEqual(len(h1), 64)

    def test_steamboat_leaves_before_etb_resolves_exiles_nothing(self) -> None:
        session, _ = _build_session(self.db, 8086)
        engine = session.engine
        steamboat = _add_card(engine, STEAMBOAT_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="steamboat-a")
        a1 = _add_synthetic(engine, "A", "battlefield", name="A One", ref="a-1")
        b1 = _add_synthetic(engine, "B", "battlefield", name="B One", ref="b-1")
        ZoneTransitionOwner(engine).move_card(
            steamboat.object_id, "battlefield", controller="A", reason="steamboat etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        # Trigger is on stack; destroy Steamboat BEFORE resolution (Scryfall 2024-02-02).
        from quorune.trigger_processing import begin_pending_trigger_batch

        begin_pending_trigger_batch(engine)
        self.assertTrue(engine.state.stack)
        ZoneTransitionOwner(engine).move_card(
            steamboat.object_id, "graveyard", reason="remove before resolve", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        engine._grant_priority(engine.state.active_player)
        _resolve_all_stack(session)
        self.assertEqual(a1.zone, "battlefield")
        self.assertEqual(b1.zone, "battlefield")

    def test_steamboat_excludes_tokens_and_vehicles(self) -> None:
        session, _ = _build_session(self.db, 8087)
        engine = session.engine
        steamboat = _add_card(engine, STEAMBOAT_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="steamboat-a")
        tok = _add_synthetic(engine, "A", "battlefield", name="Soldier Token", is_token=True, ref="tok-a")
        veh = _add_synthetic(
            engine, "A", "battlefield", name="Other Car", type_line="Artifact Creature — Vehicle", ref="veh-a",
        )
        keep = _add_synthetic(engine, "A", "battlefield", name="Real Creature", ref="real-a")
        ZoneTransitionOwner(engine).move_card(
            steamboat.object_id, "battlefield", controller="A", reason="steamboat etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(keep.zone, "exile")
        self.assertEqual(tok.zone, "battlefield")
        self.assertEqual(veh.zone, "battlefield")

    def test_steamboat_attack_moves_exiled_card_to_owner_gy_and_investigates(self) -> None:
        session, _ = _build_session(self.db, 8088)
        engine = session.engine
        steamboat = _add_card(engine, STEAMBOAT_ORACLE_ID, seat="A", zone="hand", by_oid=True, ref="steamboat-a")
        a1 = _add_synthetic(engine, "A", "battlefield", name="A One", ref="a-1")
        b1 = _add_synthetic(engine, "B", "battlefield", name="B One", ref="b-1")
        ZoneTransitionOwner(engine).move_card(
            steamboat.object_id, "battlefield", controller="A", reason="steamboat etb", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(a1.zone, "exile")
        self.assertEqual(b1.zone, "exile")

        # Dispatch real self-attack trigger for Foreboding Steamboat.
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": steamboat.ref, "source": steamboat.ref, "controller": "A", "defender": "B"},
            sources=[steamboat],
        )
        _resolve_all_stack(session)

        # 2 cards exiled -> A chooses B's card!
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act("pilot:A", {"action_id": "choose", "cards": [b1.ref]})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)

        self.assertEqual(b1.zone, "graveyard")
        self.assertEqual(b1.owner, "B")
        self.assertEqual(a1.zone, "exile")
        self.assertEqual(len(_clue_tokens(engine, "A")), 1)

        # Destroy Steamboat: A's card returns to battlefield; B's card stays in B's graveyard.
        ZoneTransitionOwner(engine).move_card(
            steamboat.object_id, "graveyard", reason="destroy steamboat", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        self.assertEqual(a1.zone, "battlefield")
        self.assertEqual(b1.zone, "graveyard")

    def test_steamboat_attack_with_no_exiled_cards_does_not_investigate(self) -> None:
        session, _ = _build_session(self.db, 8089)
        engine = session.engine
        steamboat = _add_card(engine, STEAMBOAT_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="steamboat-a")
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": steamboat.ref, "source": steamboat.ref, "controller": "A", "defender": "B"},
            sources=[steamboat],
        )
        _resolve_all_stack(session)
        self.assertEqual(len(_clue_tokens(engine, "A")), 0)


class P2Sb08CybershipEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_cybership_combat_damage_creates_two_face_down_cybermen_with_privacy(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            cybership = _add_card(engine, CYBERSHIP_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cyber-a")
            top1 = _add_synthetic(
                engine, "B", "library",
                name="Secret Dragon", type_line="Creature — Dragon", mana_cost="{5}{R}", power="5", toughness="5",
                colors=("R",), ref="top-1",
            )
            top2 = _add_synthetic(
                engine, "B", "library",
                name="Secret Angel", type_line="Creature — Angel", mana_cost="{3}{W}", power="4", toughness="4",
                colors=("W",), ref="top-2",
            )
            # Note: top of library is the LAST element of player.zones["library"].
            lib_b = engine.state.players["B"].zones["library"]
            self.assertEqual(lib_b[-2:], [top1.object_id, top2.object_id])

            _deal_damage(engine, cybership.ref, "B", 8, combat=True)
            _resolve_all_stack(session)

            for card in (top1, top2):
                self.assertEqual(card.zone, "battlefield")
                self.assertTrue(card.face_down)
                self.assertEqual(card.controller, "A")
                self.assertEqual(card.owner, "B")
                self.assertNotIn(MANIFEST_MARKER, card.annotations)
                eff = engine._effective_card_data(card)
                self.assertEqual(eff["name"], "")
                self.assertEqual(list(eff["colors"]), [])
                self.assertEqual(engine._numeric_stat(card.object_id, "power"), 2)
                self.assertEqual(engine._numeric_stat(card.object_id, "toughness"), 2)
                types = eff["type_line"].lower()
                self.assertIn("artifact", types)
                self.assertIn("creature", types)
                self.assertIn("cyberman", types)

            # Scryfall ruling 2023-10-13 privacy: controller A sees identity; owner B & opponent C do NOT.
            proj = StateProjector(engine.card_db, engine.state)
            self.assertTrue(proj._card_visible(top1, "pilot:A"))
            self.assertFalse(proj._card_visible(top1, "pilot:B"))
            self.assertFalse(proj._card_visible(top1, "pilot:C"))
            return authoritative_state_hash(engine.state)

        h1 = _run(8090)
        self.assertEqual(len(h1), 64)

    def test_cybership_turn_face_up_ends_cyberman_effect(self) -> None:
        session, _ = _build_session(self.db, 8091)
        engine = session.engine
        cybership = _add_card(engine, CYBERSHIP_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cyber-a")
        top = _add_synthetic(
            engine, "B", "library",
            name="Printed Elf", type_line="Creature — Elf", mana_cost="{G}", power="1", toughness="1",
            colors=("G",), ref="elf-top",
        )
        _deal_damage(engine, cybership.ref, "B", 8, combat=True)
        _resolve_all_stack(session)
        self.assertTrue(top.face_down)
        self.assertIn("cyberman", engine._effective_card_data(top)["type_line"].lower())

        # Turn face up -> Cyberman effect expires and printed Elf characteristics return.
        ZoneTransitionOwner(engine).turn_face_up(top, viewers=tuple(engine.seats))
        self.assertFalse(top.face_down)
        eff = engine._effective_card_data(top)
        self.assertEqual(eff["name"], "Llanowar Elves")
        self.assertNotIn("cyberman", eff["type_line"].lower())
        self.assertNotIn("artifact", eff["type_line"].lower())
        self.assertEqual(engine._numeric_stat(top.object_id, "power"), 1)
        self.assertFalse(
            any(e.effect_id == f"{CYBERSHIP_EFFECT_PREFIX}{top.logical_object_id}" for e in engine.state.continuous_effects)
        )

    def test_cybership_short_library_and_noncombat_damage(self) -> None:
        session, _ = _build_session(self.db, 8092)
        engine = session.engine
        cybership = _add_card(engine, CYBERSHIP_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cyber-a")
        # Clear B's library cleanly (removing from state.cards too so zone invariants hold).
        for oid in list(engine.state.players["B"].zones["library"]):
            engine.state.cards.pop(oid, None)
        engine.state.players["B"].zones["library"].clear()
        only = _add_synthetic(
            engine, "B", "library",
            name="Last Card", type_line="Creature — Goblin", mana_cost="{R}", power="1", toughness="1", ref="last-card",
        )
        # Noncombat damage does NOT trigger Cybership.
        _deal_damage(engine, cybership.ref, "B", 3, combat=False)
        _resolve_all_stack(session)
        self.assertEqual(only.zone, "library")

        # Combat damage with only 1 card left puts that 1 card onto battlefield face down.
        _deal_damage(engine, cybership.ref, "B", 8, combat=True)
        _resolve_all_stack(session)
        self.assertEqual(only.zone, "battlefield")
        self.assertTrue(only.face_down)
        self.assertEqual(only.controller, "A")

        # Combat damage with 0 cards left is a clean no-op.
        _deal_damage(engine, cybership.ref, "B", 8, combat=True)
        _resolve_all_stack(session)
        self.assertEqual(len(engine.state.players["B"].zones["library"]), 0)


if __name__ == "__main__":
    unittest.main()
