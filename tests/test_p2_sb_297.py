"""Stage B tests for P2 Batch 6 ``p2-sb-297`` (``p2-b6-57``):
- Voltage Surge (1779af8e-38fc-4043-b5fa-ee16a7ea840c)
- Banishing Slash (2800830c-73c6-4097-be7b-d698c6813c38)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_voltage_banishing_runtime import (
    BANISHING_SLASH_EVENT,
    BANISHING_SLASH_OP,
    BANISHING_SLASH_OPTION_DECLINE,
    BANISHING_SLASH_STATS_KEY,
    VOLTAGE_SURGE_EVENT,
    VOLTAGE_SURGE_OP,
    VOLTAGE_SURGE_OPTION_DECLINE,
    VOLTAGE_SURGE_SAC_OP,
    BanishingSlashIntent,
    VoltageSurgeIntent,
    legal_banishing_slash_targets,
    legal_voltage_surge_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

VOLTAGE_SURGE_OID = "1779af8e-38fc-4043-b5fa-ee16a7ea840c"
BANISHING_SLASH_OID = "2800830c-73c6-4097-be7b-d698c6813c38"
# Real DB oracle IDs for generic battlefield permanents used in unit fixtures
SPEC_PATH = pathlib.Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_57.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        for z in ("hand", "library", "graveyard", "exile", "battlefield", "command", "stack"):
            ps.zones.setdefault(z, [])
        players[seat] = ps
    state = GameState(
        game_id="test_p2_sb_297",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.phase = "main1"
    state.step = "main1"
    state.turn_sequence = 1
    return state


def _add_perm(
    state: GameState,
    object_id: str,
    controller: str,
    printed_name: str,
    type_line: str,
    oracle_id: str = VOLTAGE_SURGE_OID,
    *,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    keywords: list[str] | None = None,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if keywords:
        ann["keywords"] = list(keywords)
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone="battlefield",
        owner=controller,
        controller=controller,
        tapped=tapped,
        counters=dict(counters or {}),
    )
    state.cards[object_id] = card
    state.players[controller].zones["battlefield"].append(object_id)
    return card


def _make_stack_item(
    stack_id: str,
    label: str,
    controller: str,
    op: str,
    extra_context: dict | None = None,
) -> StackItem:
    effect = {"op": op, "controller": controller}
    if extra_context:
        effect.update(extra_context)
    ctx = {"effects": [effect]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=f"stack:{stack_id}",
        stack_id=str(stack_id),
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=f"src_{stack_id}",
        context=ctx,
    )


class TestP2Sb297(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_registry_and_wire_spec_match_db_p2_sb_297(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (VOLTAGE_SURGE_OP, VOLTAGE_SURGE_SAC_OP, BANISHING_SLASH_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        vs_rec = self.db.by_oracle_id(VOLTAGE_SURGE_OID)
        bs_rec = self.db.by_oracle_id(BANISHING_SLASH_OID)
        self.assertIsNotNone(vs_rec)
        self.assertIsNotNone(bs_rec)
        self.assertEqual(by_name["Voltage Surge"]["nodes"][0]["match"]["exact_material"], vs_rec.oracle_text)
        self.assertEqual(by_name["Banishing Slash"]["nodes"][0]["match"]["exact_material"], bs_rec.oracle_text)

    def test_voltage_surge_2_damage_decline_sac_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_perm(state, "art1", "p1", "Treasure", "Artifact")
        target = _add_perm(state, "cr1", "p2", "Bear", "Creature — Bear")
        item = _make_stack_item("1", "Voltage Surge", "p1", VOLTAGE_SURGE_OP)
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(VOLTAGE_SURGE_OP)
        prep1 = h1.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(legal_voltage_surge_targets(sink), ("ref:cr1",))

        comp1 = h1.complete(sink, item, bound, prep1.request, {"target_ref": "ref:cr1"})
        self.assertEqual(len(comp1.prepend_effects), 1)
        sac_effect = comp1.prepend_effects[0]
        self.assertEqual(sac_effect["op"], VOLTAGE_SURGE_SAC_OP)

        h2 = registry.handler_for_operation(VOLTAGE_SURGE_SAC_OP)
        prep2 = h2.prepare(sink, item, sac_effect)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(sink, item, sac_effect, prep2.request, {"artifact_ref": VOLTAGE_SURGE_OPTION_DECLINE})
        self.assertEqual(len(comp2.intents), 1)
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["additional_cost_paid"])
        self.assertEqual(details["damage_dealt"], 2)
        self.assertEqual(target.marked_damage, 2)
        self.assertEqual(state.cards["art1"].zone, "battlefield")
        self.assertTrue(any(e.code == VOLTAGE_SURGE_EVENT for e in state.events))

    def test_voltage_surge_4_damage_with_sac_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        art = _add_perm(state, "art1", "p1", "Sol Ring", "Artifact")
        target = _add_perm(state, "cr1", "p2", "Hill Giant", "Creature — Giant")
        item = _make_stack_item("2", "Voltage Surge", "p1", VOLTAGE_SURGE_OP)
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(VOLTAGE_SURGE_OP)
        prep1 = h1.prepare(sink, item, bound)
        comp1 = h1.complete(sink, item, bound, prep1.request, {"target_ref": "ref:cr1"})

        h2 = registry.handler_for_operation(VOLTAGE_SURGE_SAC_OP)
        sac_effect = comp1.prepend_effects[0]
        prep2 = h2.prepare(sink, item, sac_effect)
        comp2 = h2.complete(sink, item, sac_effect, prep2.request, {"artifact_ref": "ref:art1"})
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["additional_cost_paid"])
        self.assertTrue(details["sacrificed"])
        self.assertEqual(details["damage_dealt"], 4)
        self.assertEqual(target.marked_damage, 4)
        self.assertEqual(art.zone, "graveyard")

    def test_voltage_surge_planeswalker_and_dual_type_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        pw = _add_perm(state, "pw1", "p2", "Jace", "Legendary Planeswalker — Jace", counters={"loyalty": 3})
        dual = _add_perm(state, "dual1", "p2", "Gideon", "Legendary Creature Planeswalker — Gideon", counters={"loyalty": 5})

        _, d1 = execute_creation_intent(
            sink,
            VoltageSurgeIntent(controller="p1", source_ref="stack:3", target_ref=pw.ref, additional_cost_paid=True),
        )
        self.assertEqual(d1["damage_dealt"], 4)
        self.assertEqual(pw.counters["loyalty"], 0)
        self.assertEqual(d1["loyalty_after"], 0)

        _, d2 = execute_creation_intent(
            sink,
            VoltageSurgeIntent(controller="p1", source_ref="stack:4", target_ref=dual.ref, additional_cost_paid=False),
        )
        self.assertEqual(d2["damage_dealt"], 2)
        self.assertEqual(dual.marked_damage, 2)
        self.assertEqual(dual.counters["loyalty"], 3)

    def test_voltage_surge_explicit_paid_flag_and_fizzle_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        target = _add_perm(state, "cr1", "p2", "Bear", "Creature — Bear")
        item = _make_stack_item("5", "Voltage Surge", "p1", VOLTAGE_SURGE_OP, {"additional_cost_paid": True})
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(VOLTAGE_SURGE_OP)
        prep1 = h1.prepare(sink, item, bound)
        comp1 = h1.complete(sink, item, bound, prep1.request, {"target_ref": "ref:cr1"})
        self.assertEqual(len(comp1.intents), 1)
        self.assertTrue(comp1.intents[0].additional_cost_paid)

        # Target leaves battlefield before execution -> fizzle
        target.zone = "graveyard"
        _, details = execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["damage_dealt"], 0)

    def test_banishing_slash_legality_and_destroy_no_token_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_perm(state, "untapped_cr", "p2", "Untapped Bear", "Creature — Bear", tapped=False)
        tapped_cr = _add_perm(state, "tapped_cr", "p2", "Tapped Bear", "Creature — Bear", tapped=True)
        _add_perm(state, "ench", "p2", "Pacifism", "Enchantment")
        _add_perm(state, "art", "p2", "Relic", "Artifact")

        legal = legal_banishing_slash_targets(sink)
        self.assertEqual(legal, ("ref:art", "ref:ench", "ref:tapped_cr"))
        self.assertNotIn("ref:untapped_cr", legal)

        registry = default_semantic_choice_registry()
        h = registry.handler_for_operation(BANISHING_SLASH_OP)
        item = _make_stack_item("6", "Banishing Slash", "p1", BANISHING_SLASH_OP)
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        prep = h.prepare(sink, item, bound)
        comp = h.complete(sink, item, bound, prep.request, {"target_ref": "ref:tapped_cr"})
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["destroyed"])
        self.assertEqual(tapped_cr.zone, "graveyard")
        self.assertFalse(details["created_token"])
        self.assertTrue(any(e.code == BANISHING_SLASH_EVENT for e in state.events))

    def test_banishing_slash_declined_and_no_targets_creates_samurai_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_perm(state, "art_p1", "p1", "Clue", "Artifact")
        _add_perm(state, "ench_p1", "p1", "Seal", "Enchantment")

        registry = default_semantic_choice_registry()
        h = registry.handler_for_operation(BANISHING_SLASH_OP)
        item = _make_stack_item("7", "Banishing Slash", "p1", BANISHING_SLASH_OP)
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        prep = h.prepare(sink, item, bound)
        comp = h.complete(sink, item, bound, prep.request, {"target_ref": BANISHING_SLASH_OPTION_DECLINE})
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["declined"])
        self.assertFalse(details["destroyed"])
        self.assertTrue(details["created_token"])
        token = state.cards[details["token_object_id"]]
        self.assertTrue(token.is_token)
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.controller, "p1")
        self.assertEqual(token.annotations["power"], 2)
        self.assertEqual(token.annotations["toughness"], 2)
        self.assertIn("vigilance", token.annotations["keywords"])
        self.assertEqual(len(state.players["p1"].stats[BANISHING_SLASH_STATS_KEY]), 1)

    def test_banishing_slash_destroying_own_only_artifact_denies_token_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        own_art = _add_perm(state, "art_p1", "p1", "Only Artifact", "Artifact")
        _add_perm(state, "ench_p1", "p1", "Only Enchantment", "Enchantment")

        _, details = execute_creation_intent(
            sink,
            BanishingSlashIntent(controller="p1", source_ref="stack:8", target_ref=own_art.ref),
        )
        self.assertTrue(details["destroyed"])
        self.assertEqual(own_art.zone, "graveyard")
        self.assertFalse(details["has_artifact"])
        self.assertTrue(details["has_enchantment"])
        self.assertFalse(details["created_token"])

    def test_banishing_slash_artifact_enchantment_and_indestructible_p2_sb_297(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        dual = _add_perm(state, "ae_p1", "p1", "Bident", "Artifact Enchantment")
        ind = _add_perm(state, "ind_p2", "p2", "Darksteel Relic", "Artifact", keywords=["indestructible"])

        _, details = execute_creation_intent(
            sink,
            BanishingSlashIntent(controller="p1", source_ref="stack:9", target_ref=ind.ref),
        )
        self.assertFalse(details["destroyed"])
        self.assertTrue(details["indestructible"])
        self.assertEqual(ind.zone, "battlefield")
        self.assertTrue(details["has_artifact"])
        self.assertTrue(details["has_enchantment"])
        self.assertTrue(details["created_token"])
        self.assertEqual(dual.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
