"""Tests for Corpse Lunge and Gutter Grime semantic runtime, choices, and wire specs."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import json
from pathlib import Path
import unittest
from typing import Any

from quorune.semantic_choices.exile_gy_power_burn_and_death_slime_token import (
    EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS,
    CorpseLungeChoiceHandler,
    GutterGrimeChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.exile_gy_power_burn_and_death_slime_token import (
    CORPSE_LUNGE_CAPABILITY,
    CORPSE_LUNGE_EVENT,
    CORPSE_LUNGE_FIZZLE_EVENT,
    CORPSE_LUNGE_OP,
    CORPSE_LUNGE_STATS_KEY,
    EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_INTENT_TYPES,
    EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS,
    GUTTER_GRIME_CAPABILITY,
    GUTTER_GRIME_COUNTER_SKIPPED_EVENT,
    GUTTER_GRIME_EVENT,
    GUTTER_GRIME_OP,
    GUTTER_GRIME_STATS_KEY,
    CorpseLungeIntent,
    GutterGrimeIntent,
    bind_exile_gy_power_burn_and_death_slime_token_effect,
    can_cast_corpse_lunge,
    card_power_value,
    execute_exile_gy_power_burn_and_death_slime_token_intent,
    gutter_grime_sba_zero_toughness_refs,
    gutter_grime_token_pt,
    is_corpse_lunge_target_legal,
    legal_corpse_lunge_target_refs,
    legal_graveyard_creature_refs,
    linked_gutter_grime_source_ref,
    pay_corpse_lunge_additional_cost,
    should_trigger_gutter_grime,
    slime_counter_count,
    update_gutter_grime_ooze_tokens,
)


@dataclass
class FakeCardRecord:
    name: str
    type_line: str
    power: str | None = None
    toughness: str | None = None
    mana_cost: str = ""
    mana_value: int | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()


class FakeCardDB:
    def __init__(self, records: dict[str, FakeCardRecord] | None = None) -> None:
        self._records = dict(records or {})

    def lookup(self, name: str) -> FakeCardRecord | None:
        """Implement the card database interface used by the power query."""
        return self.fixture_record(name)

    def fixture_record(self, name: str) -> FakeCardRecord | None:
        return self._records.get(name)


@dataclass
class FakeCard:
    object_id: str
    ref: str
    name: str
    owner: str
    controller: str
    zone: str
    type_line: str = ""
    printed_name: str = ""
    power: int | str | None = None
    toughness: int | str | None = None
    is_token: bool = False
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    entered_battlefield_turn_sequence: int | None = None
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.printed_name:
            self.printed_name = self.name


@dataclass
class FakePlayer:
    seat: str
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
            "battlefield": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeState:
    players: dict[str, FakePlayer]
    cards: dict[str, FakeCard]
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class FakeStackItem:
    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str | None = None
    source_object_id: str | None = None
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class FakeHost:
    def __init__(
        self,
        players: dict[str, FakePlayer],
        cards: dict[str, FakeCard],
        *,
        card_db: FakeCardDB | None = None,
        turn_sequence: int = 1,
    ) -> None:
        self.state = FakeState(
            players=players,
            cards=cards,
            turn_sequence=turn_sequence,
        )
        self.card_db = card_db or FakeCardDB()
        self.logs: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )

    def _effective_card_data(self, card: FakeCard) -> FakeCardRecord | None:
        rec = self.card_db.fixture_record(card.name)
        if rec is not None:
            return rec
        if card.type_line:
            return FakeCardRecord(
                name=card.name,
                type_line=card.type_line,
                power=str(card.power) if card.power is not None else None,
                toughness=str(card.toughness) if card.toughness is not None else None,
            )
        return None

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition("\u2014")
        tokens = {t.casefold() for t in left.split() if t.strip()}
        subtypes = {t.casefold() for t in right.split() if t.strip()}
        supertypes = tokens & {"legendary", "basic", "snow", "world"}
        types = tokens - supertypes
        return types, subtypes, supertypes


def _make_base_players() -> dict[str, FakePlayer]:
    return {
        "p1": FakePlayer("p1"),
        "p2": FakePlayer("p2"),
        "p3": FakePlayer("p3"),
    }


def _place(players: dict[str, FakePlayer], cards: dict[str, FakeCard], card: FakeCard) -> FakeCard:
    cards[card.object_id] = card
    players[card.owner].zones.setdefault(card.zone, []).append(card.object_id)
    return card


def _wire_spec_path() -> Path:
    return (
        Path(__file__).resolve().parent.parent
        / "quorune"
        / "compiler"
        / "p2_wire_specs"
        / "exile_gy_power_burn_and_death_slime_token.json"
    )


class ExileGyPowerBurnAndDeathSlimeTokenTests(unittest.TestCase):
    def test_registry_and_exports_register_cleanly(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS:
            registry.register(handler)
        self.assertIsNotNone(registry.handler_for_operation(CORPSE_LUNGE_OP))
        self.assertIsNotNone(registry.handler_for_operation(GUTTER_GRIME_OP))
        self.assertEqual(
            EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS,
            frozenset({CORPSE_LUNGE_OP, GUTTER_GRIME_OP}),
        )
        self.assertEqual(
            EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_INTENT_TYPES,
            (CorpseLungeIntent, GutterGrimeIntent),
        )
        spec = json.loads(_wire_spec_path().read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        caps = {
            dep
            for h in spec["handlers"]
            for n in h["nodes"]
            for dep in n["capability_deps"]
        }
        self.assertEqual(caps, {CORPSE_LUNGE_CAPABILITY, GUTTER_GRIME_CAPABILITY})

    def test_corpse_lunge_exiles_exactly_one_gy_creature_and_deals_power_damage(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        gy_beast = _place(
            players,
            cards,
            FakeCard("gy-beast", "gy-beast", "Rumbling Baloth", "p1", "p1", "graveyard", "Creature \u2014 Beast", power=4, toughness=4),
        )
        _place(
            players,
            cards,
            FakeCard("gy-instant", "gy-instant", "Dispel", "p1", "p1", "graveyard", "Instant"),
        )
        target = _place(
            players,
            cards,
            FakeCard("opp-bear", "opp-bear", "Grizzly Bears", "p2", "p2", "battlefield", "Creature \u2014 Bear", power=2, toughness=2),
        )
        host = FakeHost(players, cards)
        self.assertTrue(can_cast_corpse_lunge(host, "p1"))
        self.assertEqual(legal_graveyard_creature_refs(host, "p1"), ("gy-beast",))
        self.assertEqual(legal_corpse_lunge_target_refs(host, "p1"), ("opp-bear",))

        handler = CorpseLungeChoiceHandler()
        item = FakeStackItem("s1", "s1", "spell", "p1", "Corpse Lunge", targets=("opp-bear",))
        bound = bind_exile_gy_power_burn_and_death_slime_token_effect(
            host, item, {"op": CORPSE_LUNGE_OP, "player": "$controller"}
        )
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.visibility, "public")
        self.assertEqual(prep.request.choice.legal_refs, ("gy-beast",))

        completion = handler.complete(host, item, prep.continuation_effect, {"exiled_card_ref": "gy-beast"})
        record = execute_exile_gy_power_burn_and_death_slime_token_intent(host, completion.intents[0])
        self.assertEqual(record["damage_dealt"], 4)
        self.assertFalse(record["fizzled"])
        self.assertEqual(gy_beast.zone, "exile")
        self.assertIn("gy-beast", players["p1"].zones["exile"])
        self.assertNotIn("gy-beast", players["p1"].zones["graveyard"])
        self.assertEqual(target.marked_damage, 4)
        self.assertEqual(players["p1"].stats[CORPSE_LUNGE_STATS_KEY][0]["damage_dealt"], 4)
        self.assertEqual(host.logs[-1]["code"], CORPSE_LUNGE_EVENT)

    def test_corpse_lunge_rejects_zero_multiple_or_noncreature_graveyard_choices(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("gy-a", "gy-a", "Bear A", "p1", "p1", "graveyard", "Creature \u2014 Bear", power=2))
        _place(players, cards, FakeCard("gy-b", "gy-b", "Bear B", "p1", "p1", "graveyard", "Creature \u2014 Bear", power=3))
        _place(players, cards, FakeCard("gy-land", "gy-land", "Swamp", "p1", "p1", "graveyard", "Basic Land \u2014 Swamp"))
        _place(players, cards, FakeCard("opp-c", "opp-c", "Wall", "p2", "p2", "battlefield", "Creature \u2014 Wall", power=0, toughness=4))
        host = FakeHost(players, cards)
        handler = CorpseLungeChoiceHandler()
        item = FakeStackItem("s2", "s2", "spell", "p1", "Corpse Lunge", targets=("opp-c",))
        prep = handler.prepare(host, item, {"op": CORPSE_LUNGE_OP, "controller": "p1", "source_ref": "s2"})

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, {"exiled_card_ref": []})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, {"exiled_card_ref": ["gy-a", "gy-b"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, {"exiled_card_ref": "gy-land"})

    def test_corpse_lunge_cannot_cast_without_gy_creature_and_uses_card_db_power(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("opp-c", "opp-c", "Target", "p2", "p2", "battlefield", "Creature", power=2, toughness=2))
        db = FakeCardDB({"Hill Giant": FakeCardRecord("Hill Giant", "Creature \u2014 Giant", power="3", toughness="3")})
        host = FakeHost(players, cards, card_db=db)
        self.assertFalse(can_cast_corpse_lunge(host, "p1"))

        handler = CorpseLungeChoiceHandler()
        item = FakeStackItem("s3", "s3", "spell", "p1", "Corpse Lunge", targets=("opp-c",))
        prep = handler.prepare(host, item, {"op": CORPSE_LUNGE_OP, "controller": "p1", "source_ref": "s3"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "no_graveyard_creature_to_exile")

        giant = _place(players, cards, FakeCard("gy-giant", "gy-giant", "Hill Giant", "p1", "p1", "graveyard"))
        self.assertEqual(card_power_value(host, giant), 3)
        self.assertTrue(can_cast_corpse_lunge(host, "p1"))
        paid_power = pay_corpse_lunge_additional_cost(host, "p1", "gy-giant")
        self.assertEqual(paid_power, 3)
        self.assertEqual(giant.zone, "exile")

    def test_corpse_lunge_fizzles_after_cost_paid_and_exiled_card_stays_exiled(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        gy_card = _place(players, cards, FakeCard("gy-1", "gy-1", "Wurm", "p1", "p1", "graveyard", "Creature \u2014 Wurm", power=6))
        target = _place(players, cards, FakeCard("t1", "t1", "Elf", "p2", "p2", "battlefield", "Creature \u2014 Elf", power=1, toughness=1))
        host = FakeHost(players, cards)

        paid_power = pay_corpse_lunge_additional_cost(host, "p1", "gy-1")
        self.assertEqual(gy_card.zone, "exile")
        # Target becomes illegal before resolution (e.g. removed from battlefield).
        target.zone = "graveyard"
        self.assertFalse(is_corpse_lunge_target_legal(host, "p1", "t1"))

        handler = CorpseLungeChoiceHandler()
        item = FakeStackItem("s4", "s4", "spell", "p1", "Corpse Lunge", targets=("t1",))
        prep = handler.prepare(
            host,
            item,
            {
                "op": CORPSE_LUNGE_OP,
                "controller": "p1",
                "source_ref": "s4",
                "target_ref": "t1",
                "exiled_card_ref": "gy-1",
                "exiled_power": paid_power,
                "cost_paid": True,
            },
        )
        self.assertIsNone(prep.request)
        record = execute_exile_gy_power_burn_and_death_slime_token_intent(host, prep.preparation_intents[0])
        self.assertTrue(record["fizzled"])
        self.assertEqual(record["damage_dealt"], 0)
        self.assertEqual(gy_card.zone, "exile")
        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(host.logs[-1]["code"], CORPSE_LUNGE_FIZZLE_EVENT)

    def test_corpse_lunge_multiplayer_ignores_other_players_graveyards_and_replays_cleanly(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("p2-gy", "p2-gy", "P2 Dragon", "p2", "p2", "graveyard", "Creature \u2014 Dragon", power=5))
        _place(players, cards, FakeCard("p3-gy", "p3-gy", "P3 Angel", "p3", "p3", "graveyard", "Creature \u2014 Angel", power=4))
        _place(players, cards, FakeCard("p1-gy", "p1-gy", "P1 Zombie", "p1", "p1", "graveyard", "Creature \u2014 Zombie", power=2))
        _place(players, cards, FakeCard("p3-tgt", "p3-tgt", "P3 Scout", "p3", "p3", "battlefield", "Creature \u2014 Scout", power=1, toughness=3))
        host_a = FakeHost(players, cards)
        host_b = copy.deepcopy(host_a)

        self.assertEqual(legal_graveyard_creature_refs(host_a, "p1"), ("p1-gy",))
        intent = CorpseLungeIntent(
            controller="p1",
            source_ref="s5",
            target_ref="p3-tgt",
            exiled_card_ref="p1-gy",
            exiled_power=2,
            cost_paid=False,
            target_legal=True,
            turn_sequence=1,
        )
        res_a = execute_exile_gy_power_burn_and_death_slime_token_intent(host_a, intent)
        res_b = execute_exile_gy_power_burn_and_death_slime_token_intent(host_b, intent)
        self.assertEqual(res_a, res_b)
        self.assertEqual(host_a.state.cards["p3-tgt"].marked_damage, 2)
        self.assertEqual(host_b.state.cards["p3-tgt"].marked_damage, 2)

    def test_gutter_grime_triggers_only_for_nontoken_creatures_you_control(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        gg = _place(players, cards, FakeCard("gg1", "gg1", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        own_nontoken = _place(players, cards, FakeCard("c1", "c1", "Strangleroot Geist", "p1", "p1", "battlefield", "Creature \u2014 Spirit"))
        own_token = _place(players, cards, FakeCard("t1", "t1", "Saproling", "p1", "p1", "battlefield", "Token Creature \u2014 Saproling", is_token=True))
        opp_nontoken = _place(players, cards, FakeCard("c2", "c2", "Bear", "p2", "p2", "battlefield", "Creature \u2014 Bear"))
        host = FakeHost(players, cards)

        self.assertTrue(should_trigger_gutter_grime(host, gg, own_nontoken))
        self.assertFalse(should_trigger_gutter_grime(host, gg, own_token))
        self.assertFalse(should_trigger_gutter_grime(host, gg, opp_nontoken))

        gg.phased_out = True
        self.assertFalse(should_trigger_gutter_grime(host, gg, own_nontoken))

    def test_gutter_grime_accumulates_slime_counters_and_updates_existing_tokens(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("gg1", "gg1", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        host = FakeHost(players, cards)
        handler = GutterGrimeChoiceHandler()
        item = FakeStackItem("st1", "st1", "trigger", "p1", "Gutter Grime", source_object_id="gg1")

        prep1 = handler.prepare(host, item, {"op": GUTTER_GRIME_OP, "controller": "p1", "source_ref": "gg1", "dying_creature_ref": "d1"})
        rec1 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, prep1.preparation_intents[0])
        tok1 = host.state.cards[rec1["token_ref"]]
        self.assertEqual(slime_counter_count(host, "gg1"), 1)
        self.assertEqual(gutter_grime_token_pt(host, tok1), (1, 1))
        self.assertEqual(linked_gutter_grime_source_ref(tok1), "gg1")
        self.assertEqual(host.logs[-1]["code"], GUTTER_GRIME_EVENT)

        prep2 = handler.prepare(host, item, {"op": GUTTER_GRIME_OP, "controller": "p1", "source_ref": "gg1", "dying_creature_ref": "d2"})
        rec2 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, prep2.preparation_intents[0])
        tok2 = host.state.cards[rec2["token_ref"]]
        self.assertEqual(slime_counter_count(host, "gg1"), 2)
        # Existing token's P/T dynamically updates alongside the new token (ruling 2011-09-22).
        self.assertEqual(gutter_grime_token_pt(host, tok1), (2, 2))
        self.assertEqual(gutter_grime_token_pt(host, tok2), (2, 2))
        self.assertEqual(len(players["p1"].stats[GUTTER_GRIME_STATS_KEY]), 2)

    def test_gutter_grime_multiple_instances_track_separate_slime_counters(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("gg1", "gg1", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        _place(players, cards, FakeCard("gg2", "gg2", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        host = FakeHost(players, cards)

        rec_a1 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg1", "d1"))
        rec_a2 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg1", "d2"))
        rec_b1 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg2", "d3"))

        tok_a1 = host.state.cards[rec_a1["token_ref"]]
        tok_a2 = host.state.cards[rec_a2["token_ref"]]
        tok_b1 = host.state.cards[rec_b1["token_ref"]]
        self.assertEqual(gutter_grime_token_pt(host, tok_a1), (2, 2))
        self.assertEqual(gutter_grime_token_pt(host, tok_a2), (2, 2))
        self.assertEqual(gutter_grime_token_pt(host, tok_b1), (1, 1))

    def test_gutter_grime_leaving_battlefield_sets_linked_oozes_to_zero_zero(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        gg1 = _place(players, cards, FakeCard("gg1", "gg1", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        _place(players, cards, FakeCard("gg2", "gg2", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        host = FakeHost(players, cards)

        rec1 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg1", "d1"))
        rec2 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg2", "d2"))
        tok1 = host.state.cards[rec1["token_ref"]]
        tok2 = host.state.cards[rec2["token_ref"]]

        # gg1 leaves the battlefield -> its token becomes 0/0; gg2's token stays 1/1.
        gg1.zone = "graveyard"
        update_gutter_grime_ooze_tokens(host, "gg1")
        self.assertEqual(gutter_grime_token_pt(host, tok1), (0, 0))
        self.assertEqual(gutter_grime_token_pt(host, tok2), (1, 1))
        self.assertEqual(gutter_grime_sba_zero_toughness_refs(host), (rec1["token_ref"],))
        # Anthem effect (+0/+1) keeps the token alive above 0 toughness.
        self.assertEqual(
            gutter_grime_sba_zero_toughness_refs(host, extra_toughness_by_ref={rec1["token_ref"]: 1}),
            (),
        )

        # Trigger resolving after gg1 left skips counter and still creates a 0/0 token.
        rec3 = execute_exile_gy_power_burn_and_death_slime_token_intent(host, GutterGrimeIntent("p1", "gg1", "d3"))
        self.assertEqual(rec3["counters_added"], 0)
        self.assertEqual(rec3["token_pt"], [0, 0])
        self.assertEqual(host.logs[-1]["code"], GUTTER_GRIME_COUNTER_SKIPPED_EVENT)

    def test_gutter_grime_complete_rejects_interaction_and_replays_deterministically(self) -> None:
        players = _make_base_players()
        cards: dict[str, FakeCard] = {}
        _place(players, cards, FakeCard("gg1", "gg1", "Gutter Grime", "p1", "p1", "battlefield", "Enchantment"))
        host_a = FakeHost(players, cards)
        host_b = copy.deepcopy(host_a)

        handler = GutterGrimeChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host_a, None, {}, {"choice": "x"})

        intent = GutterGrimeIntent("p1", "gg1", "d1", counters_added=1, create_token=True, turn_sequence=2)
        res_a = execute_exile_gy_power_burn_and_death_slime_token_intent(host_a, intent)
        res_b = execute_exile_gy_power_burn_and_death_slime_token_intent(host_b, intent)
        self.assertEqual(res_a, res_b)


if __name__ == "__main__":
    unittest.main()
