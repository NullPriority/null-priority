"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-45`` (``p2-b2-30``).

Covers:
1. Genesis of the Daleks (71ff4603-9f7a-459e-b5b3-9b39583f1dc7)
   - Chapters I, II, III: native Saga chapter compiler creates 1/2/3 3/3 black Dalek
     artifact creature tokens with Menace (enforced via ``current_menace_restriction``).
   - Chapter IV: Target opponent faces a villainous choice (CR 701.55) —
     A) Destroy all Dalek creatures and each of your opponents loses life equal to the
        total power of Daleks that died this turn (earlier + now; indestructible does
        not die and is not counted).
     B) Destroy all non-Dalek creatures.
   - Scryfall 2023-10-13: both options remain legal even when empty/impossible.
   - Final chapter IV sacrifices Genesis of the Daleks on SBA (CR 714.4).
2. The Flood of Mars (677bd655-b240-4862-912c-29209fb295e1)
   - Islandwalk enforced natively via ``engine_combat_evasion_verdict``.
   - Water Always Wins: whenever this creature attacks, put a flood counter on another
     target creature or land. If it's a creature, it becomes a copy of this creature
     (Layer 1 with ``COPIABLE_ORACLE_FIELD`` so it gains Islandwalk & attack trigger).
     If it's a land, it becomes an Island in addition to its other types (indefinite
     Layer 4 ``ZONE_OBJECT`` — persists even if flood counter removed or source leaves).
   - Scryfall 2023-10-13: creature-land (Dryad Arbor) becomes a copy first, so it is
     no longer a land and does NOT become an Island.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native  # noqa: F401
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_evaluation import type_parts
from quorune.combat_evasion_engine_adapter import engine_combat_evasion_verdict
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.destruction import destroy_permanent_refs
from quorune.engine import CommanderEngine
from quorune.entry_copy import copiable_oracle_id
from quorune.menace import current_menace_restriction
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import (
    dispatch_saga_chapters,
    represented_chapter_numbers,
)
from quorune.semantic_runtime.tokens_counters_13_runtime import (
    FLOOD_OF_MARS_CAPABILITY,
    FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX,
    FLOOD_OF_MARS_ORACLE_ID,
    FLOOD_OF_MARS_RUNTIME_DEPS,
    FLOOD_OF_MARS_TEMPLATE_ID,
    GENESIS_CH4_CAPABILITY,
    GENESIS_CH4_RUNTIME_DEPS,
    GENESIS_CH4_TEMPLATE_ID,
    GENESIS_ORACLE_ID,
    P2_B2_30_CAPABILITIES,
    P2_B2_30_OPS,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_45.json"

_TARGET_ORACLE_IDS = (GENESIS_ORACLE_ID, FLOOD_OF_MARS_ORACLE_ID)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB45 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    from common import register_current_fixture_programs

    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_current_fixture_programs(db, sem, records, capability_registry=default_reg)
    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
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
    return session, default_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    owner: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb45_seq"):
        engine._p2_sb45_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb45_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb45obj{engine._p2_sb45_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    owner_seat = owner or seat
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner_seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [owner_seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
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
    is_token: bool = False,
    owner: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref, is_token=is_token, owner=owner)


def _grant_keyword(engine: CommanderEngine, card: CardInstance, keyword: str) -> None:
    stamp = engine._next_zone_timestamp()
    effect = ContinuousEffect(
        effect_id=f"sb45-kw:{card.logical_object_id}:{keyword}:{stamp}",
        source_id=card.object_id,
        layer=Layer.ABILITY,
        sublayer="6",
        timestamp=stamp,
        operations=(ContinuousOperation("add_ability", keyword),),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
    )
    commit_continuous_effect(engine.state, effect)


def _eff_types(eff: dict) -> set[str]:
    return type_parts(str(eff.get("type_line") or ""))[0]


def _eff_subtypes(eff: dict) -> set[str]:
    return type_parts(str(eff.get("type_line") or ""))[1]


def _dalek_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    out: list[CardInstance] = []
    for oid in engine.state.players[seat].zones["battlefield"]:
        card = engine.state.cards.get(oid)
        if card is None or not card.is_token:
            continue
        eff = engine._effective_card_data(card)
        if "dalek" in _eff_subtypes(eff):
            out.append(card)
    return out


def _resolve_stack_with_choices(
    session: CommanderSession,
    chooser=None,
    *,
    max_steps: int = 80,
) -> list[dict]:
    """Drain pending trigger batches, pass priority, and answer semantic choices."""
    engine = session.engine
    seen_choices: list[dict] = []
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            # These fixtures injected a batch after the engine offered priority.
            # Retire that offer before stabilization issues trigger placement.
            if engine.state.pending_decision is not None:
                engine.permissions.close_decision()
                engine.state.pending_decision = None
            engine._grant_priority(engine.state.active_player)
            continue
        dec = session.state.pending_decision
        if dec is None:
            if not engine.state.stack and not engine.state.pending_trigger_batches:
                break
            engine._grant_priority(engine.state.active_player)
            continue
        if dec.kind == "priority" and not session.state.stack:
            if not engine.state.pending_trigger_batches:
                break
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                break
        principal = principals[0]
        if dec.kind == "priority":
            res = session.act(principal, {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"pass failed for {principal}: {res.summary}")
        else:
            seat = principal.removeprefix("pilot:")
            actor_payload = dec.payload_by_actor.get(seat, {})
            legal_actions = actor_payload.get("legal_actions", [])
            schema = legal_actions[0].get("choice_schema", {}) if legal_actions else {}
            prompt = str(actor_payload.get("prompt", ""))
            seen_choices.append({"principal": principal, "prompt": prompt, "schema": schema})
            if chooser is None:
                raise AssertionError(f"Unexpected decision for {principal}: {prompt} / {schema}")
            action = chooser(dec, principal, schema)
            res = session.act(principal, action)
            if not res.ok:
                raise AssertionError(f"choice {action!r} failed for {principal}: {res.summary}")
    return seen_choices


def _resolve_test_method(dotted: str):
    import importlib

    parts = dotted.split(".")
    for split in range(len(parts) - 1, 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:split]))
        except ModuleNotFoundError:
            continue
        for attr in parts[split:]:
            obj = getattr(obj, attr)
        return obj
    raise AssertionError(f"Cannot resolve test method {dotted!r}")


class P2Sb45SpecAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_specs_compile_target_nodes_p2_sb_45(self) -> None:
        expected = {
            GENESIS_ORACLE_ID: {3: GENESIS_CH4_TEMPLATE_ID},
            FLOOD_OF_MARS_ORACLE_ID: {1: FLOOD_OF_MARS_TEMPLATE_ID},
        }
        for oid, node_map in expected.items():
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(rec)
            nodes = ir.faces[0].nodes
            for idx, tmpl in node_map.items():
                self.assertEqual(nodes[idx].template_id, tmpl, f"{rec.name} node {idx}")
                self.assertTrue(nodes[idx].lowerable, f"{rec.name} node {idx} lowerable")

    def test_cap_fragment_references_real_tests_p2_sb_45(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_30_CAPABILITIES))
        for cap in doc["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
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


class _RegisteredChapterFixture(InheritedNativeFixture):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Saga chapters", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()


class RegisteredChapterAndAttackTests(_RegisteredChapterFixture, unittest.TestCase):
    def test_cast_genesis_opponent_decides_after_chapter_targeting(self):
        for branch in ("A.", "B."):
            with self.subTest(branch=branch):
                game = self.session(70302105)
                saga = self.add(game.engine, "Genesis of the Daleks", zone="hand", ref="genesis")
                plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{n}") for n in (2, 3, 4)]
                bear = self.add(game.engine, "Grizzly Bears", seat="D")
                private = self.add(game.engine, "Island", seat="D", zone="hand", ref="dalek-private")
                self.assert_closed(game, saga)
                self.prepare(game, mana={"C": 7, "B": 2, "U": 3})
                self.checkpoint(game)
                self.cast(game, "A", saga)
                self.assertIsNone(self.resolve(game))
                for plan, expected in zip(plans, (1, 3, 6)):
                    self.assertEqual(expected, len(_dalek_tokens(game.engine, "A")))
                    self.cast(game, "A", plan)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    result = game.act("pilot:A", {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"})
                    self.assertTrue(result.ok, result.summary)
                    if expected != 6:
                        self.assertIsNone(self.resolve(game))
                self.target(game, "A", ["B"])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(["pilot:B"], list(game.pending_principals()))
                packet = game.packet("pilot:B", full=True)
                self.assertNotIn(private.ref, json.dumps(packet))
                options = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_values"]
                selected, = (value for value in options if value.startswith(branch))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "value": selected}).ok)
                self.assertFalse(game.act("pilot:B", {"action_id": "choose", "value": "invalid"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:B", {"action_id": "choose", "value": selected})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
                self.assertEqual("battlefield" if branch == "A." else "graveyard", game.state.cards[bear.object_id].zone)
                self.assertEqual(0 if branch == "A." else 6, len(_dalek_tokens(game.engine, "A")))
                for seat in "BCD":
                    self.assertEqual(22 if branch == "A." else 40, game.state.players[seat].life)
                self.replay(game, load=True)

    def test_flood_attack_announces_another_land_or_creature(self):
        for name in ("Mountain", "Dryad Arbor"):
            with self.subTest(name=name):
                game = self.session(70302106)
                source = self.add(game.engine, "The Flood of Mars", ref="flood-source")
                source.acquired_control_turn_count = -1
                target = self.add(game.engine, name, seat="B")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "C")])
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                self.assertEqual(1, current.counters["flood"])
                data = game.engine._effective_card_data(current)
                if name == "Mountain":
                    self.assertTrue({"mountain", "island"} <= _eff_subtypes(data))
                else:
                    self.assertEqual(FLOOD_OF_MARS_ORACLE_ID, copiable_oracle_id(current))
                    self.assertNotIn("land", _eff_types(data))
                self.replay(game, load=True)


class P2Sb45GenesisOfTheDaleksTests(_RegisteredChapterFixture, unittest.TestCase):
    def _trigger_ch4(self, engine: CommanderEngine, saga: CardInstance) -> None:
        saga.counters["lore"] = 4
        batch: list = []
        dispatch_saga_chapters(engine, saga, previous_lore=3, trigger_batch=batch)
        if batch:
            enqueue_trigger_batch(engine, batch)

    def test_genesis_option_a_destroys_daleks_and_counts_turn_deaths_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4501)
        engine = session.engine
        saga = _add_card(engine, GENESIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="gen-a")
        self.assertEqual(represented_chapter_numbers(engine, saga), (1, 2, 3, 4))

        # A Dalek dies earlier this turn (3 power).
        earlier = _add_card(engine, "Dalek Drone", seat="A", zone="battlefield", ref="dalek-early")
        destroy_permanent_refs(engine, [earlier.ref], actor="A", reason="pre-chapter removal")
        self.assertEqual(earlier.zone, "graveyard")

        # Another Dalek (3 power) and a non-Dalek (2/2) are on battlefield for Chapter IV.
        live_dalek = _add_card(engine, "Dalek Squadron", seat="B", zone="battlefield", ref="dalek-live")
        bear = _add_card(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="bear-c")

        self._trigger_ch4(engine, saga)

        def _choose(dec, principal, schema):
            values = schema.get("legal_values", [])
            if principal == "pilot:A":
                self.assertEqual("semantic.target", dec.kind)
                return {"action_id": "choose", "targets": ["B"]}
            self.assertEqual(principal, "pilot:B")
            self.assertEqual(len(values), 2)
            # Option A starts with "A."
            opt_a = next(v for v in values if v.startswith("A."))
            return {"action_id": "choose", "value": opt_a}

        seen = _resolve_stack_with_choices(session, _choose)
        self.assertEqual(len(seen), 2)
        self.assertEqual(live_dalek.zone, "graveyard")
        self.assertEqual(bear.zone, "battlefield")
        # Controller A stays at 40; all three opponents B, C, D lose 3 + 3 = 6 life.
        self.assertEqual(engine.state.players["A"].life, 40)
        for opp in ("B", "C", "D"):
            self.assertEqual(engine.state.players[opp].life, 34, opp)
        engine._stabilize()
        self.assertEqual(saga.zone, "graveyard")

    def test_genesis_option_b_destroys_non_daleks_and_chapters_make_menace_daleks_p2_sb_45(self) -> None:
        session = self.session(4502)
        engine = session.engine
        saga = self.add(engine, "Genesis of the Daleks", zone="hand", ref="gen-a")
        bear_b = self.add(engine, "Grizzly Bears", seat="B", ref="bear-b")
        isa_a = self.add(engine, "Isamaru, Hound of Konda", ref="isa-a")
        plans = [self.add(engine, "Contentious Plan", zone="hand", ref=f"plan-{n}") for n in (2, 3, 4)]
        self.assert_closed(session, saga)
        self.prepare(session, mana={"C": 7, "B": 2, "U": 3})
        self.checkpoint(session)
        self.cast(session, "A", saga)
        self.assertIsNone(self.resolve(session))
        for chapter, plan in enumerate(plans, 1):
            self.assertEqual(chapter, session.state.cards[saga.object_id].counters["lore"])
            tokens = _dalek_tokens(engine, "A")
            self.assertEqual((1, 3, 6)[chapter - 1], len(tokens))
            for token in tokens:
                tok_eff = engine._effective_card_data(token)
                self.assertIn("artifact", _eff_types(tok_eff))
                self.assertIn("creature", _eff_types(tok_eff))
                self.assertIn("dalek", _eff_subtypes(tok_eff))
                self.assertIn("menace", {str(k).casefold() for k in (tok_eff.get("keywords") or ())})
            self.cast(session, "A", plan)
            self.assertEqual("semantic.choice", self.resolve(session).kind)
            result = session.act("pilot:A", {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"})
            self.assertTrue(result.ok, result.summary)
            if chapter != 3:
                self.assertIsNone(self.resolve(session))
        self.target(session, "A", ["C"])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(["pilot:C"], list(session.pending_principals()))
        packet = session.packet("pilot:C", full=True)
        choices = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_values"]
        option, = (value for value in choices if value.startswith("B."))
        result = session.act("pilot:C", {"action_id": "choose", "value": option})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.cards[bear_b.object_id].zone, "graveyard")
        self.assertEqual(session.state.cards[isa_a.object_id].zone, "graveyard")
        self.assertEqual(len(_dalek_tokens(engine, "A")), 6)
        self.assertEqual(engine.state.players["B"].life, 40)
        self.assertEqual(session.state.cards[saga.object_id].zone, "graveyard")
        self.replay(session, load=True)

    def test_genesis_invalid_choice_rejected_and_empty_board_options_legal_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4503)
        engine = session.engine
        saga = _add_card(engine, GENESIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="gen-a")
        self._trigger_ch4(engine, saga)

        # Reject invalid option first.
        def _bad(dec, principal, schema):
            if principal == "pilot:A":
                return {"action_id": "choose", "targets": ["B"]}
            return {"action_id": "choose", "value": "NOT_A_REAL_OPTION"}

        with self.assertRaisesRegex(AssertionError, r"choice .* failed"):
            _resolve_stack_with_choices(session, _bad)

        # Fresh session with zero creatures: Scryfall 2023-10-13 both options remain legal.
        session2, _ = _build_session(self.db, 4504)
        engine2 = session2.engine
        saga2 = _add_card(engine2, GENESIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="gen-a2")
        self._trigger_ch4(engine2, saga2)

        def _pick_empty_a(dec, principal, schema):
            values = schema.get("legal_values", [])
            if principal == "pilot:A":
                return {"action_id": "choose", "targets": ["B"]}
            self.assertEqual(len(values), 2)
            opt_a = next(v for v in values if v.startswith("A."))
            return {"action_id": "choose", "value": opt_a}

        _resolve_stack_with_choices(session2, _pick_empty_a)
        self.assertEqual(engine2.state.players["B"].life, 40)

    def test_genesis_option_a_indestructible_and_menace_combat_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4505)
        engine = session.engine
        saga = _add_card(engine, GENESIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="gen-a")
        indes_dalek = _add_card(engine, "Dalek Drone", seat="A", zone="battlefield", ref="dalek-indes")
        _grant_keyword(engine, indes_dalek, "Indestructible")
        _grant_keyword(engine, indes_dalek, "Menace")
        mortal_dalek = _add_card(engine, "Dalek Squadron", seat="A", zone="battlefield", ref="dalek-mortal")

        # Menace enforcement check (CR 702.111): must be blocked by 0 or >= 2 creatures.
        menace = current_menace_restriction(
            engine._effective_card_data(indes_dalek),
            indes_dalek.ref,
            is_attacking=True,
        )
        self.assertIsNotNone(menace)
        assert menace is not None
        self.assertEqual(menace.minimum_blockers, 2)

        self._trigger_ch4(engine, saga)

        def _pick_a(dec, principal, schema):
            values = schema.get("legal_values", [])
            if principal == "pilot:A":
                return {"action_id": "choose", "targets": ["B"]}
            return {"action_id": "choose", "value": next(v for v in values if v.startswith("A."))}

        _resolve_stack_with_choices(session, _pick_a)
        self.assertEqual(indes_dalek.zone, "battlefield")
        self.assertEqual(mortal_dalek.zone, "graveyard")
        # Only mortal_dalek died (3 power); indestructible Dalek survived -> NOT counted!
        for opp in ("B", "C", "D"):
            self.assertEqual(engine.state.players[opp].life, 37, opp)

    def test_genesis_projection_hides_opponent_hand_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4506)
        engine = session.engine
        secret = _add_card(engine, "Dalek Drone", seat="A", zone="hand", ref="secret-a")
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("state", pkt)
        self.assertNotIn(secret.ref, json.dumps(pkt))

    def test_genesis_deterministic_replay_hash_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4507)
        engine = session.engine
        saga = _add_card(engine, GENESIS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="gen-a")
        _add_card(engine, "Dalek Drone", seat="A", zone="battlefield", ref="dalek-a")
        self._trigger_ch4(engine, saga)
        snap = copy.deepcopy(engine.state)

        def _pick_a(dec, principal, schema):
            values = schema.get("legal_values", [])
            if principal == "pilot:A":
                return {"action_id": "choose", "targets": ["B"]}
            return {"action_id": "choose", "value": next(v for v in values if v.startswith("A."))}

        hashes: list[str] = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions = CapabilityManager(engine.state)
            _resolve_stack_with_choices(session, _pick_a)
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(len(hashes[0]), 64)
        self.assertEqual(hashes[0], hashes[1])


class P2Sb45FloodOfMarsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_flood_of_mars_turns_land_into_island_and_enables_islandwalk_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4511)
        engine = session.engine
        flood = _add_card(engine, FLOOD_OF_MARS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="flood-a")
        plains_b = _add_card(engine, "Plains", seat="B", zone="battlefield", ref="plains-b")
        blocker_b = _add_card(engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="isa-b")

        # Before attacking: B controls no Island -> Flood of Mars CAN be blocked.
        verdict_before = engine_combat_evasion_verdict(engine, flood, blocker_b, "B")
        self.assertTrue(verdict_before.allowed)

        engine._dispatch_semantic_event("creature.attacks", {"card": flood.ref, "controller": "A"})

        def _choose_plains(dec, principal, schema):
            self.assertEqual(principal, "pilot:A")
            self.assertEqual("semantic.target", dec.kind)
            return {"action_id": "choose", "targets": [plains_b.ref]}

        _resolve_stack_with_choices(session, _choose_plains)

        self.assertEqual(plains_b.counters.get("flood"), 1)
        eff = engine._effective_card_data(plains_b)
        self.assertIn("plains", _eff_subtypes(eff))
        self.assertIn("island", _eff_subtypes(eff))
        self.assertTrue(
            any(
                e.effect_id == f"{FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX}{plains_b.logical_object_id}"
                for e in engine.state.continuous_effects
            )
        )

        # Now B controls an Island -> Islandwalk prevents blocking!
        verdict_after = engine_combat_evasion_verdict(engine, flood, blocker_b, "B")
        self.assertFalse(verdict_after.allowed)

        # Unlike Xolatoyac, The Flood of Mars has NO "for as long as it has a flood counter" clause:
        # stays an Island even if the flood counter is removed AND The Flood of Mars leaves.
        plains_b.counters.pop("flood", None)
        ZoneTransitionOwner(engine).move_card(
            flood.object_id,
            "graveyard",
            reason="remove flood of mars",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        eff_persist = engine._effective_card_data(plains_b)
        self.assertIn("island", _eff_subtypes(eff_persist))
        self.assertIn("plains", _eff_subtypes(eff_persist))

    def test_flood_of_mars_copies_creature_and_grants_attack_trigger_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4512)
        engine = session.engine
        flood = _add_card(engine, FLOOD_OF_MARS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="flood-a")
        bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")
        mountain_c = _add_card(engine, "Mountain", seat="C", zone="battlefield", ref="mtn-c")

        engine._dispatch_semantic_event("creature.attacks", {"card": flood.ref, "controller": "A"})
        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "targets": [bear.ref]},
        )

        self.assertEqual(bear.counters.get("flood"), 1)
        self.assertEqual(copiable_oracle_id(bear), FLOOD_OF_MARS_ORACLE_ID)
        eff_bear = engine._effective_card_data(bear)
        self.assertEqual(eff_bear.get("name"), "The Flood of Mars")
        self.assertEqual(str(eff_bear.get("power")), "3")
        self.assertEqual(str(eff_bear.get("toughness")), "3")
        self.assertIn("alien", _eff_subtypes(eff_bear))
        self.assertIn("islandwalk", {str(k).casefold() for k in (eff_bear.get("keywords") or ())})

        # Copied creature now has Water Always Wins attack trigger too!
        engine._dispatch_semantic_event("creature.attacks", {"card": bear.ref, "controller": "B"})
        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "targets": [mountain_c.ref]},
        )
        self.assertEqual(mountain_c.counters.get("flood"), 1)
        self.assertIn("island", _eff_subtypes(engine._effective_card_data(mountain_c)))

    def test_flood_of_mars_excludes_self_and_respects_hexproof_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4513)
        engine = session.engine
        flood = _add_card(engine, FLOOD_OF_MARS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="flood-a")
        hex_b = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="hex-b")
        _grant_keyword(engine, hex_b, "Hexproof")
        legal_c = _add_card(engine, "Forest", seat="C", zone="battlefield", ref="forest-c")

        engine._dispatch_semantic_event("creature.attacks", {"card": flood.ref, "controller": "A"})

        def _check_targets(dec, principal, schema):
            refs = json.dumps(dec.payload_by_actor["A"]["target_schema"])
            self.assertNotIn(flood.ref, refs)
            self.assertNotIn(hex_b.ref, refs)
            self.assertIn(legal_c.ref, refs)
            return {"action_id": "choose", "targets": [legal_c.ref]}

        _resolve_stack_with_choices(session, _check_targets)
        self.assertEqual(flood.counters.get("flood", 0), 0)
        self.assertEqual(hex_b.counters.get("flood", 0), 0)
        self.assertEqual(legal_c.counters.get("flood"), 1)

    def test_flood_of_mars_creature_land_becomes_copy_not_island_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4514)
        engine = session.engine
        flood = _add_card(engine, FLOOD_OF_MARS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="flood-a")
        arbor = _add_card(engine, "Dryad Arbor", seat="B", zone="battlefield", ref="arbor-b")

        engine._dispatch_semantic_event("creature.attacks", {"card": flood.ref, "controller": "A"})
        _resolve_stack_with_choices(
            session,
            lambda dec, p, s: {"action_id": "choose", "targets": [arbor.ref]},
        )

        # Scryfall 2023-10-13: becomes a copy of The Flood of Mars (not a land),
        # so it does NOT also become an Island.
        self.assertEqual(arbor.counters.get("flood"), 1)
        eff = engine._effective_card_data(arbor)
        self.assertEqual(eff.get("name"), "The Flood of Mars")
        self.assertIn("creature", _eff_types(eff))
        self.assertNotIn("land", _eff_types(eff))
        self.assertNotIn("island", _eff_subtypes(eff))
        self.assertFalse(
            any(
                e.effect_id == f"{FLOOD_OF_MARS_ISLAND_EFFECT_PREFIX}{arbor.logical_object_id}"
                for e in engine.state.continuous_effects
            )
        )

    def test_flood_of_mars_projection_hides_opponent_hand_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4515)
        engine = session.engine
        secret = _add_card(engine, "Dryad Arbor", seat="B", zone="hand", ref="secret-b")
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("state", pkt)
        self.assertNotIn(secret.ref, json.dumps(pkt))

    def test_flood_of_mars_deterministic_replay_hash_p2_sb_45(self) -> None:
        session, _ = _build_session(self.db, 4516)
        engine = session.engine
        flood = _add_card(engine, FLOOD_OF_MARS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="flood-a")
        plains_b = _add_card(engine, "Plains", seat="B", zone="battlefield", ref="plains-b")
        snap = copy.deepcopy(engine.state)

        hashes: list[str] = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions = CapabilityManager(engine.state)
            engine._dispatch_semantic_event("creature.attacks", {"card": flood.ref, "controller": "A"})
            _resolve_stack_with_choices(
                session,
                lambda dec, p, s: {"action_id": "choose", "targets": [plains_b.ref]},
            )
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(len(hashes[0]), 64)
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
