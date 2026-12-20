"""Unit tests for P2 Stage B batch ``p2-sb-327`` (``p2-b7-27``).

Covers:
1. Keral Keep Disciples (0a865453-ddc8-4403-8f1e-5752e3582458)
2. Liliana's Scrounger (595f1dee-8c3b-44a6-9e71-a4bb4334b309)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_keral_liliana_runtime import (
    KERAL_KEEP_DISCIPLES_CAPABILITY,
    KERAL_KEEP_DISCIPLES_EVENT,
    KERAL_KEEP_DISCIPLES_NAME,
    KERAL_KEEP_DISCIPLES_OP,
    KERAL_KEEP_DISCIPLES_STATS_KEY,
    LILIANAS_SCROUNGER_CAPABILITY,
    LILIANAS_SCROUNGER_EVENT,
    LILIANAS_SCROUNGER_NAME,
    LILIANAS_SCROUNGER_OP,
    LILIANAS_SCROUNGER_STATS_KEY,
    KeralKeepDisciplesDamageIntent,
    LilianasScroungerCounterIntent,
    is_chandra_planeswalker,
    is_liliana_planeswalker,
    should_trigger_keral_keep_disciples,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db

KERAL_OID = "0a865453-ddc8-4403-8f1e-5752e3582458"
SCROUNGER_OID = "595f1dee-8c3b-44a6-9e71-a4bb4334b309"
CHANDRA_OID = "12cc800c-c7be-4811-8207-fd01a99cc892"  # Chandra, Torch of Defiance
LILIANA_VEIL_OID = "0ba134d8-ee7d-48ec-8dc6-57942b8e9261"  # Liliana of the Veil
LILIANA_DREAD_OID = "5e958212-6a5b-4288-8d31-f1572619d7dc"  # Liliana, Dreadhorde General
JACE_OID = "2274c7ae-5a40-4fd4-a4ac-6f56b23034e4"  # Jace, Architect of Thought
GRIZZLY_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"  # Grizzly Bears


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(
        self, actor: str, code: str, summary: str, details: dict[str, Any]
    ) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    life: int = 40,
    turn_sequence: int = 1,
) -> GameState:
    players: dict[str, PlayerState] = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.life = life
        ps.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
            "stack": [],
        }
        players[seat] = ps
    state = GameState(
        game_id="test-p2-sb-327",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
        counters=dict(counters or {}),
    )
    state.cards[card.object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(card.object_id)
    return card


def _make_trigger_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_context: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {
        "effects": [
            {
                "op": op,
                "p2_b7_27_version": 1,
                "player": "$controller",
            }
        ]
    }
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=str(stack_id),
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=str(source_object_id),
        card_object_id=None,
        context=ctx,
    )


class TestP2SB327(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()
        cls.spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b7_27.json"
        )
        cls.spec = json.loads(cls.spec_path.read_text(encoding="utf-8"))

    def test_wire_spec_matches_pinned_db_oracle_text_p2_sb_327(self) -> None:
        handlers = {h["card_name"]: h for h in self.spec["handlers"]}
        self.assertEqual(
            set(handlers.keys()),
            {KERAL_KEEP_DISCIPLES_NAME, LILIANAS_SCROUNGER_NAME},
        )
        keral_db = self.db.by_oracle_id(KERAL_OID)
        scrounger_db = self.db.by_oracle_id(SCROUNGER_OID)
        self.assertIsNotNone(keral_db)
        self.assertIsNotNone(scrounger_db)
        self.assertEqual(
            handlers[KERAL_KEEP_DISCIPLES_NAME]["nodes"][0]["match"]["exact_material"],
            keral_db.oracle_text,
        )
        self.assertEqual(
            handlers[LILIANAS_SCROUNGER_NAME]["nodes"][0]["match"]["exact_material"],
            scrounger_db.oracle_text,
        )
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

    def test_registry_handlers_registered_p2_sb_327(self) -> None:
        keral_h = self.registry.handler_for_operation(KERAL_KEEP_DISCIPLES_OP)
        scrounger_h = self.registry.handler_for_operation(LILIANAS_SCROUNGER_OP)
        self.assertIsNotNone(keral_h)
        self.assertIsNotNone(scrounger_h)
        self.assertEqual(keral_h.capability, KERAL_KEEP_DISCIPLES_CAPABILITY)
        self.assertEqual(scrounger_h.capability, LILIANAS_SCROUNGER_CAPABILITY)
        self.assertEqual(keral_h.schema_version, 1)
        self.assertEqual(scrounger_h.schema_version, 1)
        self.assertTrue(keral_h.rule_references)
        self.assertTrue(scrounger_h.rule_references)
        self.assertTrue(keral_h.capability_dependencies)
        self.assertTrue(scrounger_h.capability_dependencies)

    def test_keral_keep_disciples_deals_1_to_each_opponent_p2_sb_327(self) -> None:
        state = _make_state(("p1", "p2", "p3"), life=40)
        keral = _add_card(
            state,
            object_id="1",
            ref="obj:keral",
            oracle_id=KERAL_OID,
            printed_name=KERAL_KEEP_DISCIPLES_NAME,
            zone="battlefield",
            owner="p1",
        )
        chandra = _add_card(
            state,
            object_id="2",
            ref="obj:chandra",
            oracle_id=CHANDRA_OID,
            printed_name="Chandra, Torch of Defiance",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 4},
        )
        sink = _FakeSink(state, self.db)
        self.assertTrue(is_chandra_planeswalker(sink, chandra))
        self.assertTrue(
            should_trigger_keral_keep_disciples(
                sink,
                controller="p1",
                activator="p1",
                activated_card=chandra,
                is_loyalty_ability=True,
            )
        )

        item = _make_trigger_item(
            stack_id="10",
            ref="stk:10",
            label=KERAL_KEEP_DISCIPLES_NAME,
            controller="p1",
            source_object_id=keral.object_id,
            op=KERAL_KEEP_DISCIPLES_OP,
            extra_context={
                "activator": "p1",
                "planeswalker_ref": chandra.ref,
                "is_loyalty_ability": True,
            },
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, item.context["effects"][0]
        )
        handler = self.registry.handler_for_operation(KERAL_KEEP_DISCIPLES_OP)
        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, bound_item, prep.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], KeralKeepDisciplesDamageIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 39)
        self.assertEqual(state.players["p3"].life, 39)
        self.assertEqual(details["opponents_damaged"], ["p2", "p3"])
        self.assertEqual(details["damage"], 1)
        self.assertEqual(
            len(state.players["p1"].stats[KERAL_KEEP_DISCIPLES_STATS_KEY]), 1
        )
        self.assertEqual(sink.logs[-1][1], KERAL_KEEP_DISCIPLES_EVENT)

    def test_keral_keep_disciples_skips_non_chandra_or_opponent_p2_sb_327(self) -> None:
        state = _make_state(("p1", "p2"), life=40)
        keral = _add_card(
            state,
            object_id="1",
            ref="obj:keral",
            oracle_id=KERAL_OID,
            printed_name=KERAL_KEEP_DISCIPLES_NAME,
            zone="battlefield",
            owner="p1",
        )
        jace = _add_card(
            state,
            object_id="2",
            ref="obj:jace",
            oracle_id=JACE_OID,
            printed_name="Jace, Architect of Thought",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 4},
        )
        chandra = _add_card(
            state,
            object_id="3",
            ref="obj:chandra",
            oracle_id=CHANDRA_OID,
            printed_name="Chandra, Torch of Defiance",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 4},
        )
        sink = _FakeSink(state, self.db)
        handler = self.registry.handler_for_operation(KERAL_KEEP_DISCIPLES_OP)

        # Non-Chandra planeswalker
        item_jace = _make_trigger_item(
            stack_id="11",
            ref="stk:11",
            label=KERAL_KEEP_DISCIPLES_NAME,
            controller="p1",
            source_object_id=keral.object_id,
            op=KERAL_KEEP_DISCIPLES_OP,
            extra_context={"activator": "p1", "planeswalker_ref": jace.ref},
        )
        prep_jace = handler.prepare(sink, item_jace, item_jace.context["effects"][0])
        self.assertIsNone(prep_jace.request)
        self.assertEqual(prep_jace.auto_continue.reason, "not_chandra_planeswalker")
        comp_jace = handler.complete(
            sink, item_jace, prep_jace.continuation_effect, None, None
        )
        execute_creation_intent(sink, comp_jace.intents[0])
        self.assertEqual(state.players["p2"].life, 40)

        # Opponent activates a Chandra
        item_opp = _make_trigger_item(
            stack_id="12",
            ref="stk:12",
            label=KERAL_KEEP_DISCIPLES_NAME,
            controller="p1",
            source_object_id=keral.object_id,
            op=KERAL_KEEP_DISCIPLES_OP,
            extra_context={"activator": "p2", "planeswalker_ref": chandra.ref},
        )
        prep_opp = handler.prepare(sink, item_opp, item_opp.context["effects"][0])
        self.assertEqual(prep_opp.auto_continue.reason, "not_controller_activation")
        comp_opp = handler.complete(
            sink, item_opp, prep_opp.continuation_effect, None, None
        )
        execute_creation_intent(sink, comp_opp.intents[0])
        self.assertEqual(state.players["p2"].life, 40)

        # Non-loyalty ability
        item_non_loy = _make_trigger_item(
            stack_id="13",
            ref="stk:13",
            label=KERAL_KEEP_DISCIPLES_NAME,
            controller="p1",
            source_object_id=keral.object_id,
            op=KERAL_KEEP_DISCIPLES_OP,
            extra_context={
                "activator": "p1",
                "planeswalker_ref": chandra.ref,
                "is_loyalty_ability": False,
            },
        )
        prep_nl = handler.prepare(sink, item_non_loy, item_non_loy.context["effects"][0])
        self.assertEqual(prep_nl.auto_continue.reason, "not_loyalty_ability")

    def test_lilianas_scrounger_adds_loyalty_counter_p2_sb_327(self) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=3)
        scrounger = _add_card(
            state,
            object_id="1",
            ref="obj:scrounger",
            oracle_id=SCROUNGER_OID,
            printed_name=LILIANAS_SCROUNGER_NAME,
            zone="battlefield",
            owner="p1",
        )
        lili1 = _add_card(
            state,
            object_id="2",
            ref="obj:lili1",
            oracle_id=LILIANA_VEIL_OID,
            printed_name="Liliana of the Veil",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 3},
        )
        lili2 = _add_card(
            state,
            object_id="3",
            ref="obj:lili2",
            oracle_id=LILIANA_DREAD_OID,
            printed_name="Liliana, Dreadhorde General",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 6},
        )
        opp_lili = _add_card(
            state,
            object_id="4",
            ref="obj:opp_lili",
            oracle_id=LILIANA_VEIL_OID,
            printed_name="Liliana of the Veil",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 3},
        )
        _add_card(
            state,
            object_id="5",
            ref="obj:jace",
            oracle_id=JACE_OID,
            printed_name="Jace, Architect of Thought",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 4},
        )
        state.events.append(
            Event(
                event_id=1,
                revision=1,
                turn_sequence=3,
                active_player="p1",
                phase="main1",
                step="main1",
                actor="p2",
                code="creature.died",
                summary="Grizzly Bears died",
                details={"type_line": "Creature — Bear", "oracle_id": GRIZZLY_OID},
                visibility=[],
            )
        )
        sink = _FakeSink(state, self.db)
        self.assertTrue(is_liliana_planeswalker(sink, lili1))
        item = _make_trigger_item(
            stack_id="20",
            ref="stk:20",
            label=LILIANAS_SCROUNGER_NAME,
            controller="p1",
            source_object_id=scrounger.object_id,
            op=LILIANAS_SCROUNGER_OP,
        )
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, item.context["effects"][0]
        )
        self.assertTrue(bound_effect["creature_died_this_turn"])
        handler = self.registry.handler_for_operation(LILIANAS_SCROUNGER_OP)
        prep = handler.prepare(sink, bound_item, bound_effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:lili1", "obj:lili2"))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Reject opponent's Liliana
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink, bound_item, prep.continuation_effect, prep.request, opp_lili.ref
            )

        # Accept controlled Liliana
        comp = handler.complete(
            sink, bound_item, prep.continuation_effect, prep.request, [lili1.ref]
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], LilianasScroungerCounterIntent)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["applied"])
        self.assertEqual(lili1.counters["loyalty"], 4)
        self.assertEqual(lili2.counters["loyalty"], 6)
        self.assertEqual(opp_lili.counters["loyalty"], 3)
        self.assertEqual(
            len(state.players["p1"].stats[LILIANAS_SCROUNGER_STATS_KEY]), 1
        )
        self.assertEqual(sink.logs[-1][1], LILIANAS_SCROUNGER_EVENT)

    def test_lilianas_scrounger_intervening_if_and_decline_p2_sb_327(self) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=2)
        scrounger = _add_card(
            state,
            object_id="1",
            ref="obj:scrounger",
            oracle_id=SCROUNGER_OID,
            printed_name=LILIANAS_SCROUNGER_NAME,
            zone="battlefield",
            owner="p1",
        )
        lili = _add_card(
            state,
            object_id="2",
            ref="obj:lili",
            oracle_id=LILIANA_VEIL_OID,
            printed_name="Liliana of the Veil",
            zone="battlefield",
            owner="p1",
            counters={"loyalty": 3},
        )
        sink = _FakeSink(state, self.db)
        handler = self.registry.handler_for_operation(LILIANAS_SCROUNGER_OP)

        # No creature died this turn -> auto-continue without choice
        item_no_death = _make_trigger_item(
            stack_id="21",
            ref="stk:21",
            label=LILIANAS_SCROUNGER_NAME,
            controller="p1",
            source_object_id=scrounger.object_id,
            op=LILIANAS_SCROUNGER_OP,
        )
        prep_nd = handler.prepare(
            sink, item_no_death, item_no_death.context["effects"][0]
        )
        self.assertIsNone(prep_nd.request)
        self.assertEqual(prep_nd.auto_continue.reason, "no_creature_died_this_turn")
        comp_nd = handler.complete(
            sink, item_no_death, prep_nd.continuation_effect, None, None
        )
        execute_creation_intent(sink, comp_nd.intents[0])
        self.assertEqual(lili.counters["loyalty"], 3)

        # Creature died, controller declines optional "may"
        state.players["p1"].stats["creatures_died_this_turn"] = 1
        prep_yes = handler.prepare(
            sink, item_no_death, item_no_death.context["effects"][0]
        )
        self.assertIsNotNone(prep_yes.request)
        comp_dec = handler.complete(
            sink, item_no_death, prep_yes.continuation_effect, prep_yes.request, []
        )
        _, details = execute_creation_intent(sink, comp_dec.intents[0])
        self.assertFalse(details["applied"])
        self.assertEqual(details["reason"], "declined")
        self.assertEqual(lili.counters["loyalty"], 3)

        # Target leaves battlefield before resolution -> no counter placed
        comp_gone = handler.complete(
            sink,
            item_no_death,
            prep_yes.continuation_effect,
            prep_yes.request,
            lili.ref,
        )
        lili.zone = "graveyard"
        _, details_gone = execute_creation_intent(sink, comp_gone.intents[0])
        self.assertFalse(details_gone["applied"])
        self.assertEqual(details_gone["reason"], "target_not_on_battlefield")
        self.assertEqual(lili.counters["loyalty"], 3)


if __name__ == "__main__":
    unittest.main()
