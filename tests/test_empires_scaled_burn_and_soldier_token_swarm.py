"""Tests for Scepter of Empires and Throne of Empires.

Covers:
- Scepter of Empires ({T}: 1 damage to target player or planeswalker; 3 instead
  if you control artifacts named Crown of Empires and Throne of Empires).
- Throne of Empires ({1}, {T}: Create a 1/1 white Soldier creature token; 5
  instead if you control artifacts named Crown of Empires and Scepter of
  Empires).
- 2011-09-22 Scryfall rulings on both cards:
  1. Control of the required named artifacts is determined on resolution.
  2. If any named card stops being an artifact, it is not counted.
- Target legality (player or unphased planeswalker; rejects creatures/missing).
- Exact wire-spec compilation and handler registration.
- Multiplayer control isolation, privacy/no-hidden-info-leak, and replay parity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import unittest
from typing import Any

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.empires_scaled_burn_and_soldier_token_swarm import (
    EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS,
    ScepterOfEmpiresBurnChoiceHandler,
    ThroneOfEmpiresTokenSwarmChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.empires_scaled_burn_and_soldier_token_swarm import (
    CROWN_OF_EMPIRES_NAME,
    SCEPTER_OF_EMPIRES_CAPABILITY,
    SCEPTER_OF_EMPIRES_EVENT,
    SCEPTER_OF_EMPIRES_FIZZLE_EVENT,
    SCEPTER_OF_EMPIRES_NAME,
    SCEPTER_OF_EMPIRES_OP,
    SCEPTER_OF_EMPIRES_ORACLE_ID,
    SCEPTER_OF_EMPIRES_STATS_KEY,
    SOLDIER_TOKEN_COLORS,
    SOLDIER_TOKEN_NAME,
    SOLDIER_TOKEN_POWER,
    SOLDIER_TOKEN_TOUGHNESS,
    SOLDIER_TOKEN_TYPE_LINE,
    THRONE_OF_EMPIRES_CAPABILITY,
    THRONE_OF_EMPIRES_EVENT,
    THRONE_OF_EMPIRES_NAME,
    THRONE_OF_EMPIRES_OP,
    THRONE_OF_EMPIRES_ORACLE_ID,
    THRONE_OF_EMPIRES_STATS_KEY,
    ScepterOfEmpiresBurnIntent,
    ThroneOfEmpiresTokenSwarmIntent,
    bind_empires_scaled_burn_and_soldier_token_swarm_effect,
    classify_scepter_target,
    controls_named_artifact,
    execute_empires_scaled_burn_and_soldier_token_swarm_intent,
    legal_scepter_targets,
)
from stack_item_support import make_stack_item


@dataclass
class FakeCardRecord:
    name: str
    type_line: str
    oracle_text: str = ""
    mana_cost: str = ""
    mana_value: float | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()


class FakeCardDB:
    def __init__(self, records: dict[str, FakeCardRecord] | None = None) -> None:
        self._records: dict[str, FakeCardRecord] = dict(records or {})

    def register(self, record: FakeCardRecord) -> None:
        self._records[record.name] = record

    def lookup(self, name: str) -> FakeCardRecord | None:
        return self._records.get(name)


@dataclass
class FakePlayerState:
    seat: str
    life: int = 20
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "battlefield": [],
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeGameState:
    players: dict[str, FakePlayerState]
    cards: dict[str, CardInstance] = field(default_factory=dict)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    turn_order: tuple[str, ...] = ("p1", "p2")
    turn_sequence: int = 1


class FakeHost:
    def __init__(
        self,
        state: FakeGameState,
        card_db: FakeCardDB | None = None,
        type_overrides: dict[str, str] | None = None,
        name_overrides: dict[str, str] | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db or FakeCardDB()
        self.type_overrides: dict[str, str] = dict(type_overrides or {})
        self.name_overrides: dict[str, str] = dict(name_overrides or {})
        self.logs: list[dict[str, Any]] = []
        self.active_seats = tuple(state.turn_order)

    def _effective_card_data(self, card: CardInstance) -> dict[str, Any]:
        rec = self.card_db.lookup(card.printed_name)
        name = self.name_overrides.get(card.ref, rec.name if rec else card.printed_name)
        type_line = self.type_overrides.get(
            card.ref,
            rec.type_line if rec else str(card.annotations.get("token_definition", {}).get("type_line", "")),
        )
        return {
            "name": name,
            "type_line": type_line,
            "oracle_text": rec.oracle_text if rec else "",
            "keywords": rec.keywords if rec else (),
            "colors": rec.colors if rec else (),
        }

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details),
            }
        )


def _make_card(
    ref: str,
    name: str,
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    *,
    phased_out: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        phased_out=phased_out,
        counters=dict(counters or {}),
    )


def _make_stack_item(
    stack_id: str,
    controller: str,
    source_ref: str,
    targets: tuple[str, ...] = (),
) -> StackItem:
    return make_stack_item(
        stack_id=stack_id,
        ref=stack_id,
        kind="ability",
        controller=controller,
        label=source_ref,
        card_object_id=source_ref,
        source_object_id=source_ref,
        targets=targets,
        context={},
        mana_spent_counts=None,
    )


def _build_env(
    seats: tuple[str, ...] = ("p1", "p2"),
) -> tuple[FakeHost, FakeGameState, FakeCardDB]:
    db = FakeCardDB(
        {
            SCEPTER_OF_EMPIRES_NAME: FakeCardRecord(
                name=SCEPTER_OF_EMPIRES_NAME,
                type_line="Artifact",
                oracle_text="{T}: This artifact deals 1 damage to target player or planeswalker. It deals 3 damage instead if you control artifacts named Crown of Empires and Throne of Empires.",
                mana_cost="{3}",
                mana_value=3.0,
            ),
            THRONE_OF_EMPIRES_NAME: FakeCardRecord(
                name=THRONE_OF_EMPIRES_NAME,
                type_line="Artifact",
                oracle_text="{1}, {T}: Create a 1/1 white Soldier creature token. Create five of those tokens instead if you control artifacts named Crown of Empires and Scepter of Empires.",
                mana_cost="{4}",
                mana_value=4.0,
            ),
            CROWN_OF_EMPIRES_NAME: FakeCardRecord(
                name=CROWN_OF_EMPIRES_NAME,
                type_line="Artifact",
                oracle_text="{3}, {T}: Tap target creature. Gain control of that creature instead if you control artifacts named Scepter of Empires and Throne of Empires.",
                mana_cost="{2}",
                mana_value=2.0,
            ),
            "Jace Beleren": FakeCardRecord(
                name="Jace Beleren",
                type_line="Legendary Planeswalker — Jace",
                mana_cost="{1}{U}{U}",
                mana_value=3.0,
            ),
            "Grizzly Bears": FakeCardRecord(
                name="Grizzly Bears",
                type_line="Creature — Bear",
                mana_cost="{1}{G}",
                mana_value=2.0,
            ),
        }
    )
    players = {seat: FakePlayerState(seat=seat, life=20) for seat in seats}
    state = FakeGameState(players=players, turn_order=seats, turn_sequence=3)
    host = FakeHost(state, card_db=db)
    return host, state, db


class EmpiresScaledBurnAndSoldierTokenSwarmTests(unittest.TestCase):
    def test_empires_wire_specs_and_choice_registry_register(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        face_names = {
            name
            for handler in handlers
            for name in handler.face_names
        }
        self.assertIn(SCEPTER_OF_EMPIRES_NAME, face_names)
        self.assertIn(THRONE_OF_EMPIRES_NAME, face_names)

        registry = SemanticChoiceRegistry(())
        for choice_handler in EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS:
            registry.register(choice_handler)

        self.assertIsInstance(
            registry.handler_for_operation(SCEPTER_OF_EMPIRES_OP),
            ScepterOfEmpiresBurnChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(THRONE_OF_EMPIRES_OP),
            ThroneOfEmpiresTokenSwarmChoiceHandler,
        )

    def test_scepter_deals_one_damage_without_empire_artifacts(self) -> None:
        host, state, _ = _build_env()
        scepter = _make_card(
            "scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1", oracle_id=SCEPTER_OF_EMPIRES_ORACLE_ID
        )
        state.cards[scepter.ref] = scepter
        state.players["p1"].zones["battlefield"].append(scepter.ref)

        item = _make_stack_item("stk_1", "p1", scepter.ref, targets=("p2",))
        handler = ScepterOfEmpiresBurnChoiceHandler()
        prep = handler.prepare(host, item, {"op": SCEPTER_OF_EMPIRES_OP})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        record = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep.preparation_intents[0]
        )

        self.assertFalse(record["fizzled"])
        self.assertFalse(record["empires_complete"])
        self.assertEqual(record["damage_dealt"], 1)
        self.assertEqual(state.players["p2"].life, 19)
        self.assertEqual(host.logs[-1]["code"], SCEPTER_OF_EMPIRES_EVENT)

    def test_scepter_deals_three_damage_with_crown_and_throne_to_player_and_planeswalker(self) -> None:
        host, state, _ = _build_env()
        scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1", oracle_id=SCEPTER_OF_EMPIRES_ORACLE_ID)
        crown = _make_card("crown_1", CROWN_OF_EMPIRES_NAME, owner="p1")
        throne = _make_card("throne_1", THRONE_OF_EMPIRES_NAME, owner="p1", oracle_id=THRONE_OF_EMPIRES_ORACLE_ID)
        jace = _make_card("jace_1", "Jace Beleren", owner="p2", counters={"loyalty": 3})
        for card in (scepter, crown, throne, jace):
            state.cards[card.ref] = card
            state.players[card.controller].zones["battlefield"].append(card.ref)

        handler = ScepterOfEmpiresBurnChoiceHandler()

        # Target player
        item_p = _make_stack_item("stk_p", "p1", scepter.ref, targets=("p2",))
        prep_p = handler.prepare(host, item_p, {"op": SCEPTER_OF_EMPIRES_OP})
        rec_p = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep_p.preparation_intents[0]
        )
        self.assertTrue(rec_p["empires_complete"])
        self.assertEqual(rec_p["damage_dealt"], 3)
        self.assertEqual(state.players["p2"].life, 17)

        # Target planeswalker (drops loyalty to 0 -> SBA CR 704.5i flag)
        item_pw = _make_stack_item("stk_pw", "p1", scepter.ref, targets=("jace_1",))
        prep_pw = handler.prepare(host, item_pw, {"op": SCEPTER_OF_EMPIRES_OP})
        rec_pw = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep_pw.preparation_intents[0]
        )
        self.assertEqual(rec_pw["target_kind"], "planeswalker")
        self.assertEqual(rec_pw["damage_dealt"], 3)
        self.assertEqual(jace.counters["loyalty"], 0)
        self.assertTrue(rec_pw["planeswalker_hits_zero_loyalty"])

    def test_scepter_checks_control_at_resolution_and_ignores_non_artifact_named_permanent(self) -> None:
        host, state, _ = _build_env()
        scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1", oracle_id=SCEPTER_OF_EMPIRES_ORACLE_ID)
        crown = _make_card("crown_1", CROWN_OF_EMPIRES_NAME, owner="p1")
        throne = _make_card("throne_1", THRONE_OF_EMPIRES_NAME, owner="p1", oracle_id=THRONE_OF_EMPIRES_ORACLE_ID)
        for card in (scepter, crown, throne):
            state.cards[card.ref] = card
            state.players["p1"].zones["battlefield"].append(card.ref)

        # At activation/prepare time all 3 are artifacts, so prepared intent has empires_complete=True.
        item = _make_stack_item("stk_1", "p1", scepter.ref, targets=("p2",))
        bound = bind_empires_scaled_burn_and_soldier_token_swarm_effect(
            host, item, {"op": SCEPTER_OF_EMPIRES_OP}
        )
        assert bound is not None
        self.assertEqual(bound["damage_amount"], 3)

        intent = ScepterOfEmpiresBurnIntent(
            controller="p1",
            source_ref=scepter.ref,
            target_ref="p2",
            target_kind="player",
            target_legal=True,
            damage_amount=3,
            empires_complete=True,
            turn_sequence=3,
        )

        # Before resolution, Crown stops being an artifact (e.g. turned into an Enchantment).
        host.type_overrides["crown_1"] = "Enchantment"
        self.assertFalse(controls_named_artifact(host, "p1", CROWN_OF_EMPIRES_NAME))

        record = execute_empires_scaled_burn_and_soldier_token_swarm_intent(host, intent)
        self.assertFalse(record["empires_complete"])
        self.assertEqual(record["damage_dealt"], 1)
        self.assertEqual(state.players["p2"].life, 19)

    def test_scepter_rejects_illegal_targets_and_fizzles(self) -> None:
        host, state, _ = _build_env()
        scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1")
        bear = _make_card("bear_1", "Grizzly Bears", owner="p2")
        phased_pw = _make_card("pw_phased", "Jace Beleren", owner="p2", phased_out=True, counters={"loyalty": 3})
        for card in (scepter, bear, phased_pw):
            state.cards[card.ref] = card
            state.players[card.controller].zones["battlefield"].append(card.ref)

        self.assertEqual(classify_scepter_target(host, "bear_1"), ("", False))
        self.assertEqual(classify_scepter_target(host, "pw_phased"), ("", False))
        self.assertNotIn("bear_1", legal_scepter_targets(host))
        self.assertNotIn("pw_phased", legal_scepter_targets(host))

        item = _make_stack_item("stk_bad", "p1", scepter.ref, targets=("bear_1",))
        handler = ScepterOfEmpiresBurnChoiceHandler()
        prep = handler.prepare(host, item, {"op": SCEPTER_OF_EMPIRES_OP})
        rec = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep.preparation_intents[0]
        )
        self.assertTrue(rec["fizzled"])
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(host.logs[-1]["code"], SCEPTER_OF_EMPIRES_FIZZLE_EVENT)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, {})

    def test_throne_creates_one_soldier_without_empire_and_five_with_empire(self) -> None:
        host, state, _ = _build_env()
        throne = _make_card("throne_1", THRONE_OF_EMPIRES_NAME, owner="p1", oracle_id=THRONE_OF_EMPIRES_ORACLE_ID)
        state.cards[throne.ref] = throne
        state.players["p1"].zones["battlefield"].append(throne.ref)

        handler = ThroneOfEmpiresTokenSwarmChoiceHandler()
        item = _make_stack_item("stk_t1", "p1", throne.ref)

        # Without Crown & Scepter -> 1 token
        prep1 = handler.prepare(host, item, {"op": THRONE_OF_EMPIRES_OP})
        rec1 = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep1.preparation_intents[0]
        )
        self.assertFalse(rec1["empires_complete"])
        self.assertEqual(rec1["token_count"], 1)
        self.assertEqual(len(rec1["created_token_refs"]), 1)
        tok = state.cards[rec1["created_token_refs"][0]]
        self.assertTrue(tok.is_token)
        self.assertEqual(tok.printed_name, SOLDIER_TOKEN_NAME)
        self.assertEqual(tok.annotations["token_definition"]["type_line"], SOLDIER_TOKEN_TYPE_LINE)
        self.assertEqual(tok.annotations["token_definition"]["colors"], list(SOLDIER_TOKEN_COLORS))
        self.assertEqual(tok.annotations["token_definition"]["power"], SOLDIER_TOKEN_POWER)
        self.assertEqual(tok.annotations["token_definition"]["toughness"], SOLDIER_TOKEN_TOUGHNESS)
        self.assertEqual(host.logs[-1]["code"], THRONE_OF_EMPIRES_EVENT)

        # Add Crown & Scepter -> 5 tokens
        crown = _make_card("crown_1", CROWN_OF_EMPIRES_NAME, owner="p1")
        scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1")
        for c in (crown, scepter):
            state.cards[c.ref] = c
            state.players["p1"].zones["battlefield"].append(c.ref)

        prep5 = handler.prepare(host, item, {"op": THRONE_OF_EMPIRES_OP})
        rec5 = execute_empires_scaled_burn_and_soldier_token_swarm_intent(
            host, prep5.preparation_intents[0]
        )
        self.assertTrue(rec5["empires_complete"])
        self.assertEqual(rec5["token_count"], 5)
        self.assertEqual(len(rec5["created_token_refs"]), 5)
        self.assertEqual(len(set(rec5["created_token_refs"])), 5)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep5.continuation_effect, {})

    def test_throne_checks_control_at_resolution_and_ignores_non_artifact_or_phased_out(self) -> None:
        host, state, _ = _build_env()
        throne = _make_card("throne_1", THRONE_OF_EMPIRES_NAME, owner="p1")
        crown = _make_card("crown_1", CROWN_OF_EMPIRES_NAME, owner="p1")
        scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1")
        for c in (throne, crown, scepter):
            state.cards[c.ref] = c
            state.players["p1"].zones["battlefield"].append(c.ref)

        intent = ThroneOfEmpiresTokenSwarmIntent(
            controller="p1",
            source_ref=throne.ref,
            token_count=5,
            empires_complete=True,
            turn_sequence=3,
        )

        # Before resolution, Scepter stops being an artifact.
        host.type_overrides["scepter_1"] = "Creature — Construct"
        rec_a = execute_empires_scaled_burn_and_soldier_token_swarm_intent(host, intent)
        self.assertFalse(rec_a["empires_complete"])
        self.assertEqual(rec_a["token_count"], 1)

        # Restore artifact type, then phase out Crown.
        del host.type_overrides["scepter_1"]
        crown.phased_out = True
        rec_b = execute_empires_scaled_burn_and_soldier_token_swarm_intent(host, intent)
        self.assertFalse(rec_b["empires_complete"])
        self.assertEqual(rec_b["token_count"], 1)

    def test_multiplayer_control_isolation_stats_and_replay_determinism(self) -> None:
        def run_scenario() -> tuple[list[dict[str, Any]], int]:
            host, state, _ = _build_env(seats=("p1", "p2", "p3"))
            scepter = _make_card("scepter_1", SCEPTER_OF_EMPIRES_NAME, owner="p1")
            crown_p2 = _make_card("crown_p2", CROWN_OF_EMPIRES_NAME, owner="p2")
            throne_p3 = _make_card("throne_p3", THRONE_OF_EMPIRES_NAME, owner="p3")
            for c in (scepter, crown_p2, throne_p3):
                state.cards[c.ref] = c
                state.players[c.controller].zones["battlefield"].append(c.ref)

            # Opponents controlling Crown and Throne do NOT grant p1 the bonus.
            item = _make_stack_item("stk_mp", "p1", scepter.ref, targets=("p3",))
            handler = ScepterOfEmpiresBurnChoiceHandler()
            prep = handler.prepare(host, item, {"op": SCEPTER_OF_EMPIRES_OP})
            execute_empires_scaled_burn_and_soldier_token_swarm_intent(
                host, prep.preparation_intents[0]
            )
            self.assertIn(SCEPTER_OF_EMPIRES_STATS_KEY, state.players["p1"].stats)
            self.assertNotIn(SCEPTER_OF_EMPIRES_STATS_KEY, state.players["p2"].stats)
            self.assertNotIn(THRONE_OF_EMPIRES_STATS_KEY, state.players["p1"].stats)
            return list(host.logs), state.players["p3"].life

        logs_a, life_a = run_scenario()
        logs_b, life_b = run_scenario()
        self.assertEqual(life_a, 19)
        self.assertEqual(logs_a, logs_b)
        self.assertEqual(life_a, life_b)
        self.assertEqual(SCEPTER_OF_EMPIRES_CAPABILITY, "activated.scepter_of_empires.scaled_burn_target_player_or_planeswalker")
        self.assertEqual(THRONE_OF_EMPIRES_CAPABILITY, "activated.throne_of_empires.soldier_token_swarm")


if __name__ == "__main__":
    unittest.main()
