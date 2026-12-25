"""Unit tests for greatest-toughness upkeep draw (Abzan Beastmaster) and
creature regrowth with toughness-scaled -X/-X (Foul Renewal).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import unittest
from dataclasses import asdict, dataclass, field
from typing import Any

from quorune import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantic_choices.greatest_toughness_draw_and_regrow_shrink import (
    AbzanBeastmasterChoiceHandler,
    FoulRenewalChoiceHandler,
    GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS,
    register_greatest_toughness_draw_and_regrow_shrink_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.greatest_toughness_draw_and_regrow_shrink import (
    ABZAN_BEASTMASTER_CAPABILITY,
    ABZAN_BEASTMASTER_EVENT,
    ABZAN_BEASTMASTER_NAME,
    ABZAN_BEASTMASTER_OP,
    ABZAN_BEASTMASTER_ORACLE_ID,
    ABZAN_BEASTMASTER_STATS_KEY,
    ABZAN_BEASTMASTER_TEMPLATE_ID,
    AbzanBeastmasterUpkeepDrawIntent,
    FOUL_RENEWAL_CAPABILITY,
    FOUL_RENEWAL_EVENT,
    FOUL_RENEWAL_NAME,
    FOUL_RENEWAL_OP,
    FOUL_RENEWAL_ORACLE_ID,
    FOUL_RENEWAL_STATS_KEY,
    FOUL_RENEWAL_TEMPLATE_ID,
    FoulRenewalRegrowShrinkIntent,
    TEMPORARY_PT_MODIFIERS_KEY,
    bind_greatest_toughness_draw_and_regrow_shrink_effect,
    controls_greatest_toughness,
    creature_toughness,
    execute_greatest_toughness_draw_and_regrow_shrink_intent,
)
import atexit
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database
from fake_runtime_support import FakeEventSink

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None
_RECOVERY_DB_CACHE: CardDatabase | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH, _RECOVERY_DB_CACHE
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional02-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    if _RECOVERY_DB_CACHE is None:
        _RECOVERY_DB_CACHE = CardDatabase(_RECOVERY_DB_PATH)
        atexit.register(_RECOVERY_DB_CACHE.close)
    return _RECOVERY_DB_CACHE

_CAP_FRAGMENT_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "greatest_toughness_draw_and_regrow_shrink.json"
)


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    printed_name: str
    zone: str
    owner: str
    controller: str
    oracle_id: str = ""
    annotations: dict[str, Any] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    marked_damage: int = 0


@dataclass
class _FakePlayer:
    seat: str
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "graveyard": [],
            "battlefield": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def library(self) -> list[str]:
        return self.zones["library"]

    @property
    def hand(self) -> list[str]:
        return self.zones["hand"]

    @property
    def graveyard(self) -> list[str]:
        return self.zones["graveyard"]

    @property
    def battlefield(self) -> list[str]:
        return self.zones["battlefield"]

    @property
    def exile(self) -> list[str]:
        return self.zones["exile"]


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    battlefield: list[str] = field(default_factory=list)
    graveyard: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    exile: list[str] = field(default_factory=list)
    turn_sequence: int = 1
    events: list[dict[str, Any]] = field(default_factory=list)


class _FakeSink(FakeEventSink):
    def __init__(self, state: _FakeState) -> None:
        super().__init__(state)
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        event_type: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        entry = {"actor": actor, "event_type": event_type, "summary": summary, "details": dict(details or {})}
        self.events.append(entry)
        self.state.events.append(entry)


@dataclass
class _FakeStackItem:
    ref: str
    controller: str
    context: dict[str, Any] = field(default_factory=dict)


def _add_card(
    state: _FakeState,
    *,
    oid: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Beast",
    power: int = 2,
    toughness: int = 2,
    counters: dict[str, int] | None = None,
) -> _FakeCard:
    ctrl = controller if controller is not None else owner
    card = _FakeCard(
        object_id=oid,
        ref=oid,
        printed_name=name,
        zone=zone,
        owner=owner,
        controller=ctrl,
        annotations={
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
            "printed_power": str(power),
            "printed_toughness": str(toughness),
        },
        counters=dict(counters or {}),
    )
    state.cards[oid] = card
    if zone == "battlefield":
        state.players[ctrl].zones["battlefield"].append(oid)
        state.battlefield.append(oid)
    else:
        state.players[owner].zones.setdefault(zone, []).append(oid)
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list):
            global_list.append(oid)
    return card


def _make_state(*seats: str) -> _FakeState:
    return _FakeState(players={seat: _FakePlayer(seat=seat) for seat in seats})


def _fake_state_hash(state: _FakeState) -> str:
    payload = json.dumps(asdict(state), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _capability_registry_with_fragment():
    return load_default_capability_registry()


class GreatestToughnessDrawAndRegrowShrinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_recovery_db()
        cls.cap_registry = _capability_registry_with_fragment()
        cls.wire_handlers = load_p2_wire_spec_handlers()

    def test_choice_handlers_register_cleanly(self) -> None:
        registry = SemanticChoiceRegistry(())
        register_greatest_toughness_draw_and_regrow_shrink_choices(registry)
        self.assertEqual(len(GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS), 2)
        self.assertIsNotNone(registry.handler_for_operation(ABZAN_BEASTMASTER_OP))
        self.assertIsNotNone(registry.handler_for_operation(FOUL_RENEWAL_OP))

    def test_abzan_beastmaster_compiles_with_capability(self) -> None:
        card = self.db.lookup(ABZAN_BEASTMASTER_NAME)
        self.assertIsNotNone(card)
        assert card is not None
        self.assertEqual(card.oracle_id, ABZAN_BEASTMASTER_ORACLE_ID)
        compiled = compile_oracle_card(card)
        node = compiled.faces[0].nodes[0]
        self.assertEqual(node.template_id, ABZAN_BEASTMASTER_TEMPLATE_ID)
        self.assertEqual(node.kind, "triggered_ability")
        self.assertEqual(node.active_zone, "battlefield")
        self.assertEqual(node.event, "step.begin")
        self.assertEqual(node.effects[0]["op"], ABZAN_BEASTMASTER_OP)
        self.assertIn(ABZAN_BEASTMASTER_CAPABILITY, node.capability_dependencies)

    def test_foul_renewal_compiles_with_capability(self) -> None:
        card = self.db.lookup(FOUL_RENEWAL_NAME)
        self.assertIsNotNone(card)
        assert card is not None
        self.assertEqual(card.oracle_id, FOUL_RENEWAL_ORACLE_ID)
        compiled = compile_oracle_card(card)
        node = compiled.faces[0].nodes[0]
        self.assertEqual(node.template_id, FOUL_RENEWAL_TEMPLATE_ID)
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.active_zone, "stack")
        self.assertEqual(node.event, "resolve")
        self.assertEqual(node.effects[0]["op"], FOUL_RENEWAL_OP)
        self.assertIn(FOUL_RENEWAL_CAPABILITY, node.capability_dependencies)

    def test_abzan_beastmaster_draws_when_controlling_greatest_toughness(self) -> None:
        state = _make_state("p1", "p2")
        _add_card(state, oid="bm", name=ABZAN_BEASTMASTER_NAME, zone="battlefield", owner="p1", power=2, toughness=1)
        _add_card(state, oid="wall", name="Wall", zone="battlefield", owner="p1", power=0, toughness=5)
        _add_card(state, oid="opp", name="Bear", zone="battlefield", owner="p2", power=2, toughness=2)
        _add_card(state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Sorcery")
        sink = _FakeSink(state)

        handler = AbzanBeastmasterChoiceHandler()
        prep = handler.prepare(sink, _FakeStackItem("bm-trig", "p1"), {"op": ABZAN_BEASTMASTER_OP})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(details["qualifies"])
        self.assertEqual(details["max_toughness"], 5)
        self.assertEqual(details["drew_count"], 1)
        self.assertEqual(state.players["p1"].zones["hand"], ["lib1"])
        self.assertEqual(sink.events[-1]["event_type"], ABZAN_BEASTMASTER_EVENT)
        self.assertEqual(len(state.players["p1"].stats[ABZAN_BEASTMASTER_STATS_KEY]), 1)

    def test_abzan_beastmaster_draws_at_most_one_card_on_tie(self) -> None:
        state = _make_state("p1", "p2", "p3")
        _add_card(state, oid="p1-a", name="A", zone="battlefield", owner="p1", toughness=4)
        _add_card(state, oid="p1-b", name="B", zone="battlefield", owner="p1", toughness=4)
        _add_card(state, oid="p2-a", name="C", zone="battlefield", owner="p2", toughness=4)
        _add_card(state, oid="p3-a", name="D", zone="battlefield", owner="p3", toughness=3)
        _add_card(state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Instant")
        _add_card(state, oid="lib2", name="Card 2", zone="library", owner="p1", type_line="Instant")
        sink = _FakeSink(state)

        qualifies, max_t, tied = controls_greatest_toughness(sink, "p1")
        self.assertTrue(qualifies)
        self.assertEqual(max_t, 4)
        self.assertEqual(tied, ("p1-a", "p1-b"))

        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink, AbzanBeastmasterUpkeepDrawIntent(controller="p1", source_ref="bm")
        )
        self.assertEqual(details["drew_count"], 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 1)
        self.assertEqual(len(state.players["p1"].zones["library"]), 1)

    def test_abzan_beastmaster_does_not_draw_when_out_toughnessed_or_empty(self) -> None:
        empty_state = _make_state("p1", "p2")
        _add_card(empty_state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Instant")
        empty_sink = _FakeSink(empty_state)
        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            empty_sink, AbzanBeastmasterUpkeepDrawIntent(controller="p1")
        )
        self.assertFalse(details["qualifies"])
        self.assertIsNone(details["max_toughness"])
        self.assertEqual(details["drew_count"], 0)
        self.assertEqual(empty_state.players["p1"].zones["hand"], [])

        state = _make_state("p1", "p2")
        _add_card(state, oid="bm", name=ABZAN_BEASTMASTER_NAME, zone="battlefield", owner="p1", toughness=1)
        _add_card(state, oid="big", name="Titan", zone="battlefield", owner="p2", toughness=6)
        _add_card(state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Instant")
        sink = _FakeSink(state)
        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink, AbzanBeastmasterUpkeepDrawIntent(controller="p1", source_ref="bm")
        )
        self.assertFalse(details["qualifies"])
        self.assertEqual(details["max_toughness"], 6)
        self.assertEqual(details["drew_count"], 0)
        self.assertEqual(state.players["p1"].zones["hand"], [])

    def test_abzan_beastmaster_evaluates_on_resolution_and_handles_negative_toughness(self) -> None:
        state = _make_state("p1", "p2")
        c1 = _add_card(state, oid="c1", name="Weak", zone="battlefield", owner="p1", toughness=0)
        _add_card(state, oid="c2", name="Weaker", zone="battlefield", owner="p2", toughness=-1)
        _add_card(state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Instant")
        sink = _FakeSink(state)
        self.assertEqual(creature_toughness(sink, c1), 0)

        qualifies, max_t, tied = controls_greatest_toughness(sink, "p1")
        self.assertTrue(qualifies)
        self.assertEqual(max_t, 0)
        self.assertEqual(tied, ("c1",))

        # Counters change toughness at resolution time
        state.cards["c2"].counters["+1/+1"] = 3
        qualifies_after, max_after, _tied_after = controls_greatest_toughness(sink, "p1")
        self.assertFalse(qualifies_after)
        self.assertEqual(max_after, 2)

    def test_abzan_beastmaster_state_hash_and_replay_deterministic(self) -> None:
        def _run() -> str:
            state = _make_state("p1", "p2")
            _add_card(state, oid="bm", name=ABZAN_BEASTMASTER_NAME, zone="battlefield", owner="p1", toughness=1)
            _add_card(state, oid="lib1", name="Card 1", zone="library", owner="p1", type_line="Instant")
            execute_greatest_toughness_draw_and_regrow_shrink_intent(
                _FakeSink(state), AbzanBeastmasterUpkeepDrawIntent(controller="p1", source_ref="bm")
            )
            return _fake_state_hash(state)

        self.assertEqual(_run(), _run())

    def test_foul_renewal_returns_card_and_applies_minus_x_minus_x(self) -> None:
        state = _make_state("p1", "p2")
        gy_card = _add_card(state, oid="gy1", name="Giant", zone="graveyard", owner="p1", power=4, toughness=5)
        bf_card = _add_card(state, oid="bf1", name="Target", zone="battlefield", owner="p2", power=6, toughness=6)
        sink = _FakeSink(state)

        handler = FoulRenewalChoiceHandler()
        item = _FakeStackItem("fr-1", "p1")
        bound = bind_greatest_toughness_draw_and_regrow_shrink_effect(
            sink, item, {"op": FOUL_RENEWAL_OP}
        )
        assert bound is not None

        prep1 = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(
            sink, prep1.request, prep1.continuation_effect, {"graveyard_creature_ref": "gy1"}
        )
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        comp2 = handler.complete(
            sink, prep2.request, prep2.continuation_effect, {"battlefield_creature_ref": "bf1"}
        )
        self.assertEqual(len(comp2.intents), 1)

        actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink, comp2.intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["returned_ref"], "gy1")
        self.assertEqual(details["returned_toughness"], 5)
        self.assertTrue(details["shrink_applied"])
        self.assertEqual(details["shrink_delta"], -5)
        self.assertEqual(gy_card.zone, "hand")
        self.assertIn("gy1", state.players["p1"].zones["hand"])
        self.assertNotIn("gy1", state.players["p1"].zones["graveyard"])
        mods = bf_card.annotations[TEMPORARY_PT_MODIFIERS_KEY]
        self.assertEqual(len(mods), 1)
        self.assertEqual(mods[0]["power_delta"], -5)
        self.assertEqual(mods[0]["toughness_delta"], -5)
        self.assertEqual(mods[0]["duration"], "until_end_of_turn")
        self.assertEqual(creature_toughness(sink, bf_card), 1)
        self.assertEqual(sink.events[-1]["event_type"], FOUL_RENEWAL_EVENT)
        self.assertEqual(len(state.players["p1"].stats[FOUL_RENEWAL_STATS_KEY]), 1)

    def test_foul_renewal_illegal_battlefield_target_still_returns_card(self) -> None:
        state = _make_state("p1", "p2")
        gy_card = _add_card(state, oid="gy1", name="Giant", zone="graveyard", owner="p1", toughness=4)
        bf_card = _add_card(state, oid="bf1", name="Gone", zone="exile", owner="p2", toughness=3)
        sink = _FakeSink(state)

        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink,
            FoulRenewalRegrowShrinkIntent(
                controller="p1",
                source_ref="fr-1",
                graveyard_creature_ref="gy1",
                battlefield_creature_ref="bf1",
                had_targets=True,
            ),
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["returned_ref"], "gy1")
        self.assertFalse(details["shrink_applied"])
        self.assertEqual(gy_card.zone, "hand")
        self.assertNotIn(TEMPORARY_PT_MODIFIERS_KEY, bf_card.annotations)

    def test_foul_renewal_illegal_graveyard_target_leaves_creature_unaffected(self) -> None:
        state = _make_state("p1", "p2")
        gy_card = _add_card(state, oid="gy1", name="Exiled", zone="exile", owner="p1", toughness=4)
        bf_card = _add_card(state, oid="bf1", name="Safe", zone="battlefield", owner="p2", toughness=3)
        sink = _FakeSink(state)

        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink,
            FoulRenewalRegrowShrinkIntent(
                controller="p1",
                source_ref="fr-1",
                graveyard_creature_ref="gy1",
                battlefield_creature_ref="bf1",
                had_targets=True,
            ),
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["returned_ref"], "")
        self.assertFalse(details["shrink_applied"])
        self.assertEqual(gy_card.zone, "exile")
        self.assertNotIn(TEMPORARY_PT_MODIFIERS_KEY, bf_card.annotations)
        self.assertEqual(creature_toughness(sink, bf_card), 3)

    def test_foul_renewal_targets_opponent_creature_and_returns_own_graveyard_card(self) -> None:
        state = _make_state("p1", "p2", "p3")
        _add_card(state, oid="gy-p1", name="Own", zone="graveyard", owner="p1", toughness=3)
        _add_card(state, oid="gy-p2", name="Other", zone="graveyard", owner="p2", toughness=7)
        _add_card(state, oid="bf-p3", name="Opp", zone="battlefield", owner="p3", toughness=3)
        sink = _FakeSink(state)

        handler = FoulRenewalChoiceHandler()
        prep = handler.prepare(sink, _FakeStackItem("fr", "p1"), {"op": FOUL_RENEWAL_OP})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("gy-p1",))

    def test_foul_renewal_fizzles_when_all_targets_illegal_and_rejects_bad_choice(self) -> None:
        state = _make_state("p1", "p2")
        _add_card(state, oid="gy1", name="Own", zone="graveyard", owner="p1", toughness=3)
        _add_card(state, oid="bf1", name="Opp", zone="battlefield", owner="p2", toughness=3)
        sink = _FakeSink(state)

        handler = FoulRenewalChoiceHandler()
        prep = handler.prepare(sink, _FakeStackItem("fr", "p1"), {"op": FOUL_RENEWAL_OP})
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink, prep.request, prep.continuation_effect, {"graveyard_creature_ref": "bad-ref"}
            )

        _actor, details = execute_greatest_toughness_draw_and_regrow_shrink_intent(
            sink,
            FoulRenewalRegrowShrinkIntent(
                controller="p1",
                source_ref="fr",
                graveyard_creature_ref="missing-gy",
                battlefield_creature_ref="missing-bf",
                had_targets=True,
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["returned_ref"], "")
        self.assertFalse(details["shrink_applied"])

    def test_foul_renewal_state_hash_and_replay_deterministic(self) -> None:
        def _run() -> str:
            state = _make_state("p1", "p2")
            _add_card(state, oid="gy1", name="Giant", zone="graveyard", owner="p1", toughness=3)
            _add_card(state, oid="bf1", name="Target", zone="battlefield", owner="p2", toughness=4)
            execute_greatest_toughness_draw_and_regrow_shrink_intent(
                _FakeSink(state),
                FoulRenewalRegrowShrinkIntent(
                    controller="p1",
                    source_ref="fr",
                    graveyard_creature_ref="gy1",
                    battlefield_creature_ref="bf1",
                    had_targets=True,
                ),
            )
            return _fake_state_hash(state)

        self.assertEqual(_run(), _run())


if __name__ == "__main__":
    unittest.main()
