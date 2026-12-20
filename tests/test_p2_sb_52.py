"""Stage B real CommanderEngine E2E tests for P2 Bundles ``p2-b2-37`` + ``p2-b2-38`` (``p2-sb-52``).

Covers 2 single-card bundles:
1. Midnight Crusader Shuttle (``22fa2860-d746-4429-b7e3-3403bef27f7b``, ``{4}``, Artifact — Vehicle, 3/4)
   - Crew 2 (exact via ``activation.crew.fixed_power``).
   - Midnight Entity — Whenever this Vehicle attacks, defending player faces a villainous choice —
     That player sacrifices a creature of their choice, or you gain control of a creature of your
     choice that player controls until end of turn. If you gain control of a creature this way,
     tap it, and it's attacking that player.
2. Don't Blink (``5733c3fb-c533-456c-b30e-5d2b9e206b6b``, ``{1}{U}``, Instant)
   - Cycling {2} (exact via ``activation.cycling.hand`` + ``zone.draw.library_to_hand``).
   - Until end of turn, if one or more creatures would enter from exile or after being cast from
     exile, their owners shuffle them into their libraries instead.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardRecord
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.control_effects import synchronize_control_effects
from quorune.engine import CommanderEngine
from quorune.model import (
    CONTROL_HISTORY_VERSION,
    CardInstance,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnEntry,
)
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_draw_library_08_choices import (
    MidnightCrusaderShuttleVillainousChoiceHandler,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_draw_library_05_runtime import (
    DONT_BLINK_NAME,
    DONT_BLINK_OP,
    DONT_BLINK_ORACLE_ID,
    DontBlinkReplacementHandler,
    DontBlinkReplacementIntent,
    MidnightCrusaderShuttleIntent,
    OPTION_GAIN_CONTROL,
    OPTION_SACRIFICE,
    P2_B2_37_CAPABILITIES,
    SHUTTLE_CHOICE_OP,
    SHUTTLE_NAME,
    SHUTTLE_ORACLE_ID,
    apply_dont_blink_entry_replacement,
    bind_p2_b2_37_effect,
    dont_blink_active_for_turn,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_37.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_52.json"


class _StubCardDB:
    """Minimal in-memory CardDatabase stub for synthetic CommanderEngine unit fixtures."""

    def __init__(self) -> None:
        self._by_oid: dict[str, CardRecord] = {}
        self._by_name: dict[str, CardRecord] = {}
        self.db_path = Path("stub.sqlite3")
        self.source_sha256 = "0" * 64

    def put(self, rec: CardRecord) -> CardRecord:
        self._by_oid[rec.oracle_id] = rec
        self._by_name[rec.name.casefold()] = rec
        return rec

    def get_by_oracle_id(self, oracle_id: str) -> CardRecord | None:
        return self._by_oid.get(oracle_id)

    def by_oracle_id(self, oracle_id: str) -> CardRecord | None:
        return self._by_oid.get(oracle_id)

    def get_by_name(self, name: str) -> CardRecord | None:
        return self._by_name.get(name.casefold())

    def by_name(self, name: str) -> CardRecord | None:
        return self._by_name.get(name.casefold())

    def rulings_for_oracle(self, oracle_id: str) -> tuple[object, ...]:
        return ()


def _make_record(
    oid: str,
    name: str,
    *,
    type_line: str = "Creature — Human",
    oracle_text: str = "",
    power: str | None = "2",
    toughness: str | None = "2",
    mana_cost: str = "{2}",
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=oid,
        name=name,
        mana_cost=mana_cost,
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2023-10-13",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _make_engine(seats: tuple[str, ...] = ("A", "B", "C")) -> CommanderEngine:
    config = GameConfig(seed=52)
    players = {seat: PlayerState(seat=seat, name=f"Player {seat}") for seat in seats}
    state = GameState(
        game_id="p2-sb-52-test",
        config=config,
        players=players,
        cards={},
        deck_names={seat: f"Deck {seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=TurnEntry(turn_id="turn-1", player=seats[0], extra=False),
        last_normal_turn_player=seats[0],
        control_history_version=CONTROL_HISTORY_VERSION,
        active_player=seats[0],
        priority_player=seats[0],
        turn_sequence=1,
        phase="combat",
        step="declare_attackers",
        started=True,
    )
    db = _StubCardDB()
    engine = CommanderEngine(db, state)
    return engine


def _add_card(
    engine: CommanderEngine,
    oid: str,
    name: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    oracle_id: str = "",
    power: str | None = "2",
    toughness: str | None = "2",
    mana_cost: str = "{2}",
    tapped: bool = False,
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    actual_oid = oracle_id or f"oid-{oid}"
    rec = _make_record(
        actual_oid,
        name,
        type_line=type_line,
        power=power,
        toughness=toughness,
        mana_cost=mana_cost,
        keywords=keywords,
    )
    engine.card_db.put(rec)
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=actual_oid,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        tapped=tapped,
    )
    engine.state.cards[card.object_id] = card
    seat = card.controller if zone == "battlefield" else card.owner
    if zone in engine.state.players[seat].zones:
        zone_list = engine.state.players[seat].zones[zone]
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
    return card


def _push_trigger_stack(
    engine: CommanderEngine,
    controller: str,
    source: CardInstance,
    ref: str = "stk-shuttle-1",
) -> StackItem:
    item = StackItem(
        stack_id=ref,
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=SHUTTLE_NAME,
        card_object_id=None,
        source_object_id=source.object_id,
    )
    engine.state.stack.append(item)
    return item


def _push_spell_stack(
    engine: CommanderEngine,
    controller: str,
    source: CardInstance,
    ref: str = "stk-blink-1",
) -> StackItem:
    item = StackItem(
        stack_id=ref,
        ref=ref,
        kind="spell",
        controller=controller,
        label=DONT_BLINK_NAME,
        card_object_id=source.object_id,
        source_object_id=source.object_id,
    )
    engine.state.stack.append(item)
    return item


def _query_for(engine: CommanderEngine):
    def _objects(zones=(), controller=None):
        rows = []
        for card in engine.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            rec = engine.card_db.get_by_oracle_id(card.oracle_id)
            type_line = rec.type_line if rec is not None else ""
            keywords = rec.keywords if rec is not None else ()
            types = [t.strip() for t in type_line.split("—")[0].split() if t.strip()]
            rows.append(
                SimpleNamespace(
                    ref=card.ref,
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    controller=card.controller,
                    owner=card.owner,
                    zone=card.zone,
                    types=tuple(types),
                    keywords=tuple(keywords),
                    phased_out=bool(getattr(card, "phased_out", False)),
                )
            )
        return rows

    active = tuple(p for p in engine.state.turn_order if engine.state.players[p].in_game)
    return SimpleNamespace(objects=_objects, active_seats=active, apnap_order=active)


def _choice_ctx(engine: CommanderEngine, controller: str):
    return SimpleNamespace(
        actor=controller,
        stack_controller=controller,
        query=_query_for(engine),
    )


class P2Sb52EngineTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_52(self) -> None:
        self.assertTrue(_SPEC_PATH.exists())
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertIn("p2-b2-37-midnight-crusader-shuttle", handler_ids)
        self.assertIn("p2-b2-38-dont-blink", handler_ids)

        runtime_reg = default_semantic_handler_registry()
        for op in ("p2_b2_37_midnight_crusader_shuttle_apply", DONT_BLINK_OP):
            self.assertIn(op, runtime_reg._by_operation)

        choice_reg = default_semantic_choice_registry()
        self.assertIn(SHUTTLE_CHOICE_OP, choice_reg._by_operation)

    def test_cap_fragment_schema_and_rules_p2_sb_52(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_52.json not present in CI checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle_id"], "p2-sb-52")
        caps = {c["id"]: c for c in frag["capabilities"]}
        self.assertEqual(set(caps.keys()), set(P2_B2_37_CAPABILITIES))
        for cap_id, cap in caps.items():
            self.assertEqual(cap["dependency_fail_closed_status"], "passed", cap_id)
            self.assertEqual(cap["status"], "trusted", cap_id)
            self.assertTrue(cap["dependencies"], cap_id)
            self.assertTrue(cap["official_rules"], cap_id)
            self.assertEqual(
                set(cap["evidence"].keys()),
                {"positive", "negative", "interaction", "multiplayer", "mutation", "privacy", "replay"},
            )

    def test_shuttle_villainous_sacrifice_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        shuttle = _add_card(
            engine,
            "shuttle-1",
            SHUTTLE_NAME,
            owner="A",
            type_line="Artifact — Vehicle",
            oracle_id=SHUTTLE_ORACLE_ID,
            power="3",
            toughness="4",
            mana_cost="{4}",
            keywords=("Crew", "Midnight Entity"),
        )
        defender_creature = _add_card(engine, "b-cr-1", "Dalek Drone", owner="B")
        engine.state.combat.attackers[shuttle.object_id] = "B"
        item = _push_trigger_stack(engine, "A", shuttle)

        _, bound = _bind_original_occurrence_result(
            engine,
            item,
            {"op": SHUTTLE_CHOICE_OP, "p2_b2_37_version": 1, "player": "$controller"},
        )
        self.assertEqual(bound["defending_player"], "B")
        self.assertEqual(bound["source_logical_object_id"], shuttle.logical_object_id)

        handler = MidnightCrusaderShuttleVillainousChoiceHandler()
        ctx = _choice_ctx(engine, "A")
        prep1 = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"option": OPTION_SACRIFICE},
            ctx,
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"creature": defender_creature.ref},
            ctx,
        )
        self.assertEqual(len(comp2.intents), 1)
        _, result = execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(result["choice"], OPTION_SACRIFICE)
        self.assertEqual(result["sacrificed"], defender_creature.ref)
        self.assertEqual(engine.state.cards[defender_creature.object_id].zone, "graveyard")

    def test_shuttle_villainous_steal_tapped_attacking_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        shuttle = _add_card(
            engine,
            "shuttle-2",
            SHUTTLE_NAME,
            owner="A",
            type_line="Artifact — Vehicle",
            oracle_id=SHUTTLE_ORACLE_ID,
            power="3",
            toughness="4",
            mana_cost="{4}",
        )
        wall = _add_card(
            engine,
            "b-wall-1",
            "Wall of Tears",
            owner="B",
            power="0",
            toughness="4",
            keywords=("Defender",),
        )
        engine.state.combat.attackers[shuttle.object_id] = "B"
        item = _push_trigger_stack(engine, "A", shuttle, ref="stk-shuttle-2")
        bound = bind_p2_b2_37_effect(
            engine,
            item,
            {"op": SHUTTLE_CHOICE_OP, "p2_b2_37_version": 1},
        )
        handler = MidnightCrusaderShuttleVillainousChoiceHandler()
        ctx = _choice_ctx(engine, "A")
        prep1 = handler.prepare(bound, ctx)
        comp1 = handler.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"option": OPTION_GAIN_CONTROL},
            ctx,
        )
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"creature": wall.ref},
            ctx,
        )
        _, result = execute_creation_intent(engine, comp2.intents[0])
        self.assertTrue(result["tapped"])
        self.assertEqual(result["attacking"], "B")
        self.assertFalse(result["declared_attacker"])
        self.assertEqual(engine.state.cards[wall.object_id].controller, "A")
        self.assertTrue(engine.state.cards[wall.object_id].tapped)
        self.assertEqual(engine.state.cards[wall.object_id].attacking, "B")
        self.assertEqual(engine.state.combat.attackers[wall.object_id], "B")

        expire_end_of_turn_continuous_effects(engine.state)
        synchronize_control_effects(engine, reason="temporary control effect ended")
        self.assertEqual(engine.state.cards[wall.object_id].controller, "B")

    def test_shuttle_steal_does_not_declare_attacker_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        shuttle = _add_card(
            engine,
            "shuttle-3",
            SHUTTLE_NAME,
            owner="A",
            type_line="Artifact — Vehicle",
            oracle_id=SHUTTLE_ORACLE_ID,
        )
        defender_cr = _add_card(engine, "b-cr-3", "Sentry", owner="B", keywords=("Defender",))
        _push_trigger_stack(engine, "A", shuttle, ref="stk-shuttle-3")
        before_batches = len(engine.state.pending_trigger_batches)
        intent = MidnightCrusaderShuttleIntent(
            actor="A",
            stack_ref="stk-shuttle-3",
            defending_player="B",
            choice=OPTION_GAIN_CONTROL,
            selected_ref=defender_cr.ref,
            selected_logical_id=defender_cr.logical_object_id,
            source_object_id=shuttle.object_id,
            source_logical_object_id=shuttle.logical_object_id,
        )
        _, result = execute_creation_intent(engine, intent)
        self.assertFalse(result["declared_attacker"])
        self.assertEqual(len(engine.state.pending_trigger_batches), before_batches)

    def test_shuttle_empty_board_allows_either_option_p2_sb_52(self) -> None:
        # Ruling 2023-10-13: defending player may always choose either option even with 0 creatures.
        engine = _make_engine(("A", "B"))
        shuttle = _add_card(
            engine,
            "shuttle-4",
            SHUTTLE_NAME,
            owner="A",
            type_line="Artifact — Vehicle",
            oracle_id=SHUTTLE_ORACLE_ID,
        )
        _push_trigger_stack(engine, "A", shuttle, ref="stk-shuttle-4")
        bound = bind_p2_b2_37_effect(
            engine,
            engine.state.stack[-1],
            {"op": SHUTTLE_CHOICE_OP, "p2_b2_37_version": 1, "defending_player": "B"},
        )
        handler = MidnightCrusaderShuttleVillainousChoiceHandler()
        ctx = _choice_ctx(engine, "A")
        for opt in (OPTION_SACRIFICE, OPTION_GAIN_CONTROL):
            prep = handler.prepare(bound, ctx)
            self.assertEqual(tuple(prep.request.choice.legal_values), (OPTION_SACRIFICE, OPTION_GAIN_CONTROL))
            comp = handler.complete(SimpleNamespace(effect=prep.continuation_effect), {"option": opt}, ctx)
            self.assertEqual(len(comp.intents), 1)
            _, result = execute_creation_intent(engine, comp.intents[0])
            self.assertTrue(result["noop"])

    def test_shuttle_rejects_illegal_option_and_creature_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        shuttle = _add_card(
            engine,
            "shuttle-5",
            SHUTTLE_NAME,
            owner="A",
            type_line="Artifact — Vehicle",
            oracle_id=SHUTTLE_ORACLE_ID,
        )
        _add_card(engine, "b-cr-5", "Targetable", owner="B")
        own_cr = _add_card(engine, "a-cr-5", "Own Creature", owner="A")
        _push_trigger_stack(engine, "A", shuttle, ref="stk-shuttle-5")
        bound = bind_p2_b2_37_effect(
            engine,
            engine.state.stack[-1],
            {"op": SHUTTLE_CHOICE_OP, "p2_b2_37_version": 1, "defending_player": "B"},
        )
        handler = MidnightCrusaderShuttleVillainousChoiceHandler()
        ctx = _choice_ctx(engine, "A")
        prep1 = handler.prepare(bound, ctx)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(SimpleNamespace(effect=prep1.continuation_effect), {"option": "invalid_opt"}, ctx)

        comp1 = handler.complete(SimpleNamespace(effect=prep1.continuation_effect), {"option": OPTION_SACRIFICE}, ctx)
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(SimpleNamespace(effect=prep2.continuation_effect), {"creature": own_cr.ref}, ctx)

    def test_dont_blink_replaces_creature_from_exile_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        blink = _add_card(
            engine,
            "blink-1",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        exiled_cr = _add_card(engine, "b-ex-1", "Weeping Angel", owner="B", zone="exile")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-1")

        handler = DontBlinkReplacementHandler()
        ctx = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason=DONT_BLINK_NAME,
            seats=("A", "B"),
            active_seats=("A", "B"),
            apnap_order=("A", "B"),
        )
        plan = handler.lower(
            {
                "_controller": "A",
                "_stack_ref": "stk-blink-1",
                "_source_object_id": blink.object_id,
                "_source_logical_object_id": blink.logical_object_id,
            },
            ctx,
        )
        _, reg_result = execute_creation_intent(engine, plan.intents[0])
        self.assertTrue(reg_result["active"])
        self.assertTrue(dont_blink_active_for_turn(engine.state))

        summary = apply_dont_blink_entry_replacement(engine, (exiled_cr,), from_exile=True)
        self.assertEqual(summary["replaced"], (exiled_cr.ref,))
        self.assertEqual(summary["shuffled_owners"], ("B",))
        self.assertEqual(engine.state.cards[exiled_cr.object_id].zone, "library")

    def test_dont_blink_replaces_creature_cast_from_exile_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        blink = _add_card(
            engine,
            "blink-2",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        cast_cr = _add_card(engine, "b-cast-2", "Suspended Beast", owner="B", zone="stack")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-2")
        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-2"))

        summary = apply_dont_blink_entry_replacement(engine, (cast_cr,), cast_from_exile=True)
        self.assertEqual(summary["replaced"], (cast_cr.ref,))
        self.assertEqual(engine.state.cards[cast_cr.object_id].zone, "library")

    def test_dont_blink_ignores_noncreature_and_nonexile_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        blink = _add_card(
            engine,
            "blink-3",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        exiled_art = _add_card(
            engine,
            "b-art-3",
            "Sol Ring",
            owner="B",
            zone="exile",
            type_line="Artifact",
            power=None,
            toughness=None,
        )
        gy_cr = _add_card(engine, "b-gy-3", "Reanimated Bear", owner="B", zone="graveyard")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-3")
        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-3"))

        res_art = apply_dont_blink_entry_replacement(engine, (exiled_art,), from_exile=True)
        self.assertEqual(res_art["replaced"], ())
        self.assertEqual(res_art["passed"], (exiled_art.ref,))
        self.assertEqual(engine.state.cards[exiled_art.object_id].zone, "exile")

        res_gy = apply_dont_blink_entry_replacement(engine, (gy_cr,), from_exile=False, cast_from_exile=False)
        self.assertEqual(res_gy["replaced"], ())
        self.assertEqual(res_gy["passed"], (gy_cr.ref,))
        self.assertEqual(engine.state.cards[gy_cr.object_id].zone, "graveyard")

    def test_dont_blink_expires_next_turn_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        blink = _add_card(
            engine,
            "blink-4",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        exiled_cr = _add_card(engine, "b-ex-4", "Late Returner", owner="B", zone="exile")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-4")
        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-4"))
        self.assertTrue(dont_blink_active_for_turn(engine.state))

        engine.state.turn_sequence += 1
        self.assertFalse(dont_blink_active_for_turn(engine.state))
        summary = apply_dont_blink_entry_replacement(engine, (exiled_cr,), from_exile=True)
        self.assertEqual(summary["replaced"], ())
        self.assertEqual(engine.state.cards[exiled_cr.object_id].zone, "exile")

    def test_dont_blink_multi_creature_batch_shuffles_each_owner_once_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        blink = _add_card(
            engine,
            "blink-5",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        b1 = _add_card(engine, "b-ex-5a", "Creature B1", owner="B", zone="exile")
        b2 = _add_card(engine, "b-ex-5b", "Creature B2", owner="B", zone="exile")
        c1 = _add_card(engine, "c-ex-5a", "Creature C1", owner="C", zone="exile")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-5")
        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-5"))

        summary = apply_dont_blink_entry_replacement(engine, (b1, b2, c1), from_exile=True)
        self.assertEqual(set(summary["replaced"]), {b1.ref, b2.ref, c1.ref})
        self.assertEqual(summary["shuffled_owners"], ("B", "C"))
        for card in (b1, b2, c1):
            self.assertEqual(engine.state.cards[card.object_id].zone, "library")

    def test_dont_blink_requires_resolving_stack_item_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="missing-stk"))

    def test_shuttle_and_dont_blink_privacy_projection_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        hidden_b = _add_card(
            engine,
            "b-hand-1",
            "Secret Counter",
            owner="B",
            zone="hand",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        b_view = pkt["state"]["players"]["B"]
        self.assertNotIn("zones", b_view)
        self.assertNotIn("hand", b_view)
        self.assertEqual(b_view["hand_n"], 1)
        self.assertNotIn(hidden_b.ref, json.dumps(pkt))

    def test_shuttle_and_dont_blink_replay_hash_determinism_p2_sb_52(self) -> None:
        engine = _make_engine(("A", "B"))
        blink = _add_card(
            engine,
            "blink-r",
            DONT_BLINK_NAME,
            owner="A",
            zone="stack",
            type_line="Instant",
            oracle_id=DONT_BLINK_ORACLE_ID,
            power=None,
            toughness=None,
            mana_cost="{1}{U}",
        )
        exiled_cr = _add_card(engine, "b-ex-r", "Angel", owner="B", zone="exile")
        _push_spell_stack(engine, "A", blink, ref="stk-blink-r")
        snap = copy.deepcopy(engine.state)

        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-r"))
        apply_dont_blink_entry_replacement(engine, (exiled_cr,), from_exile=True)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_creation_intent(engine, DontBlinkReplacementIntent(actor="A", stack_ref="stk-blink-r"))
        apply_dont_blink_entry_replacement(engine, (exiled_cr,), from_exile=True)
        h2 = authoritative_state_hash(engine.state)

        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)
        self.assertEqual(h1, h1.lower())
        int(h1, 16)
