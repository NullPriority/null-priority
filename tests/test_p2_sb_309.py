"""Unit tests for P2 Stage B batch ``p2-sb-309`` (``p2-b7-09``).

Covers:
1. Demilich — {U} cost reduction per instant/sorcery cast this turn, attack
   trigger (optional exile + copy + optional cast from graveyard), and casting
   from graveyard by exiling four instant/sorcery cards.
2. Devouring Tendrils — bite damage equal to controlled creature's power to
   opponent's creature or planeswalker, plus CR 603.7 delayed trigger to gain
   2 life when that permanent dies this turn.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_05_runtime import (
    DEMILICH_ATTACK_CAPABILITY,
    DEMILICH_ATTACK_OP,
    DEMILICH_ATTACK_STATS_KEY,
    DEMILICH_COST_REDUCTION_CAPABILITY,
    DEMILICH_COST_REDUCTION_OP,
    DEMILICH_COST_REDUCTION_STATS_KEY,
    DEMILICH_GRAVEYARD_CAST_CAPABILITY,
    DEMILICH_GRAVEYARD_CAST_OP,
    DEMILICH_GRAVEYARD_CAST_STATS_KEY,
    DEVOURING_TENDRILS_CAPABILITY,
    DEVOURING_TENDRILS_DELAYED_KEY,
    DEVOURING_TENDRILS_OP,
    DEVOURING_TENDRILS_STATS_KEY,
    check_devouring_tendrils_death_trigger,
    demilich_blue_cost_reduction,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_09.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(*, turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test_p2_sb_309",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "Deck1", "p2": "Deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    printed_name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    power: str | None = None,
    toughness: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones[zone].append(object_id)
    return card


def _make_stack_item(op: str, controller: str, source_oid: str, *, kind: str = "trigger") -> StackItem:
    return make_effect_stack_item(
        ref=f"stack:{op}",
        stack_id=f"sid_{op}",
        label=op,
        kind=kind,
        controller=controller,
        source_object_id=source_oid,
        op=op,
        effect_fields={"controller": controller},
    )


class TestP2Sb309(unittest.TestCase):
    def test_wire_spec_registry_and_binding_p2_sb_309(self) -> None:
        data = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        db_path = resolve_pinned_card_db()
        db = CardDatabase(db_path)
        demilich = db.by_oracle_id("eeb50bfc-8443-482b-bfc1-ea96b37809cd")
        tendrils = db.by_oracle_id("c0112586-3826-452e-9e44-7e6edd197f78")
        self.assertIsNotNone(demilich)
        self.assertIsNotNone(tendrils)
        for node in data["handlers"][0]["nodes"]:
            self.assertIn(node["match"]["exact_material"], demilich.oracle_text)
        for node in data["handlers"][1]["nodes"]:
            self.assertIn(node["match"]["exact_material"], tendrils.oracle_text)

        registry = default_semantic_choice_registry()
        for op, cap in (
            (DEMILICH_COST_REDUCTION_OP, DEMILICH_COST_REDUCTION_CAPABILITY),
            (DEMILICH_ATTACK_OP, DEMILICH_ATTACK_CAPABILITY),
            (DEMILICH_GRAVEYARD_CAST_OP, DEMILICH_GRAVEYARD_CAST_CAPABILITY),
            (DEVOURING_TENDRILS_OP, DEVOURING_TENDRILS_CAPABILITY),
        ):
            h = registry.handler_for_operation(op)
            self.assertIsNotNone(h, f"Missing handler for {op}")
            self.assertEqual(h.capability, cap)
            self.assertEqual(h.schema_version, 1)
            self.assertTrue(h.rule_references)
            self.assertTrue(h.capability_dependencies)

        state = _make_state()
        sink = _FakeSink(state, db)
        item = _make_stack_item(DEVOURING_TENDRILS_OP, "p1", "oid_dt", kind="spell")
        bound_item, bound = _bind_original_occurrence_result(
            sink, item, {"op": DEVOURING_TENDRILS_OP, "player": "$controller"}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], item.ref)

    def test_demilich_cost_reduction_p2_sb_309(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEMILICH_COST_REDUCTION_OP)
        item = _make_stack_item(DEMILICH_COST_REDUCTION_OP, "p1", "demi1", kind="spell")

        # 0 casts -> full {U}{U}{U}{U}
        info0 = demilich_blue_cost_reduction(sink, "p1")
        self.assertEqual(info0["blue_reduction"], 0)
        self.assertEqual(info0["remaining_mana_cost"], "{U}{U}{U}{U}")

        # 2 casts -> {U}{U}
        state.players["p1"].stats["instant_sorcery_spells_cast_this_turn"] = 2
        prep = handler.prepare(sink, item, {"op": DEMILICH_COST_REDUCTION_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        rec = state.players["p1"].stats[DEMILICH_COST_REDUCTION_STATS_KEY][-1]
        self.assertEqual(rec["blue_reduction"], 2)
        self.assertEqual(rec["remaining_mana_cost"], "{U}{U}")

        # 6 casts -> clamped at 4 {U}
        state.players["p1"].stats["instant_sorcery_spells_cast_this_turn"] = 6
        info6 = demilich_blue_cost_reduction(sink, "p1")
        self.assertEqual(info6["blue_reduction"], 4)
        self.assertEqual(info6["remaining_mana_cost"], "{0}")

    def test_demilich_attack_exile_copy_and_optional_cast_p2_sb_309(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEMILICH_ATTACK_OP)
        _add_card(
            state,
            object_id="demi1",
            printed_name="Demilich",
            type_line="Creature — Skeleton Wizard",
            zone="battlefield",
            owner="p1",
            power="4",
            toughness="3",
        )
        item = _make_stack_item(DEMILICH_ATTACK_OP, "p1", "demi1")

        # Empty graveyard -> auto-continue
        prep_empty = handler.prepare(sink, item, {"op": DEMILICH_ATTACK_OP, "controller": "p1"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        spell = _add_card(
            state,
            object_id="opt1",
            printed_name="Opt",
            type_line="Instant",
            zone="graveyard",
            owner="p1",
        )
        _add_card(
            state,
            object_id="bear1",
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="graveyard",
            owner="p1",
        )

        # Optional skip
        prep = handler.prepare(sink, item, {"op": DEMILICH_ATTACK_OP, "controller": "p1"})
        self.assertEqual(prep.request.choice.legal_refs, (spell.ref,))
        self.assertEqual(prep.request.choice.minimum, 0)
        comp_skip = handler.complete(sink, item, {"op": DEMILICH_ATTACK_OP, "controller": "p1"}, prep.request, [])
        for intent in comp_skip.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(spell.zone, "graveyard")
        self.assertTrue(state.players["p1"].stats[DEMILICH_ATTACK_STATS_KEY][-1]["skipped"])

        # Exile, copy, and cast copy
        comp = handler.complete(
            sink,
            item,
            {"op": DEMILICH_ATTACK_OP, "controller": "p1"},
            prep.request,
            {"target_ref": spell.ref, "cast_copy": True},
        )
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(spell.zone, "exile")
        self.assertEqual(len(state.stack), 1)
        self.assertTrue(state.stack[0].context.get("is_copy"))
        self.assertEqual(state.players["p1"].stats["instant_sorcery_spells_cast_this_turn"], 1)

    def test_demilich_graveyard_cast_p2_sb_309(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEMILICH_GRAVEYARD_CAST_OP)
        demi = _add_card(
            state,
            object_id="demi1",
            printed_name="Demilich",
            type_line="Creature — Skeleton Wizard",
            zone="graveyard",
            owner="p1",
            power="4",
            toughness="3",
        )
        item = _make_stack_item(DEMILICH_GRAVEYARD_CAST_OP, "p1", "demi1", kind="spell")

        # Only 3 instant/sorcery cards -> auto-continue (cannot cast)
        gy_spells = []
        for idx in range(3):
            gy_spells.append(
                _add_card(
                    state,
                    object_id=f"sp{idx}",
                    printed_name=f"Spell {idx}",
                    type_line="Sorcery" if idx % 2 else "Instant",
                    zone="graveyard",
                    owner="p1",
                )
            )
        prep_short = handler.prepare(
            sink, item, {"op": DEMILICH_GRAVEYARD_CAST_OP, "controller": "p1", "source_object_id": "demi1"}
        )
        self.assertIsNone(prep_short.request)
        self.assertIsNotNone(prep_short.auto_continue)

        # Add 4th spell -> legal
        gy_spells.append(
            _add_card(
                state,
                object_id="sp3",
                printed_name="Spell 3",
                type_line="Instant",
                zone="graveyard",
                owner="p1",
            )
        )
        prep = handler.prepare(
            sink, item, {"op": DEMILICH_GRAVEYARD_CAST_OP, "controller": "p1", "source_object_id": "demi1"}
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 4)
        self.assertEqual(prep.request.choice.maximum, 4)

        # Duplicate ref rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                {"op": DEMILICH_GRAVEYARD_CAST_OP, "controller": "p1", "source_object_id": "demi1"},
                prep.request,
                [gy_spells[0].ref, gy_spells[0].ref, gy_spells[1].ref, gy_spells[2].ref],
            )

        # Valid 4 distinct cards -> exiles all 4 and moves Demilich to stack
        comp = handler.complete(
            sink,
            item,
            {"op": DEMILICH_GRAVEYARD_CAST_OP, "controller": "p1", "source_object_id": "demi1"},
            prep.request,
            [c.ref for c in gy_spells],
        )
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        for c in gy_spells:
            self.assertEqual(c.zone, "exile")
        self.assertEqual(demi.zone, "stack")
        rec = state.players["p1"].stats[DEMILICH_GRAVEYARD_CAST_STATS_KEY][-1]
        self.assertTrue(rec["cast_succeeded"])
        self.assertEqual(len(rec["exiled_refs"]), 4)

    def test_devouring_tendrils_creature_and_delayed_trigger_p2_sb_309(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEVOURING_TENDRILS_OP)
        attacker = _add_card(
            state,
            object_id="atk1",
            printed_name="Runeclaw Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
            power="2",
            toughness="2",
            counters={"+1/+1": 2},
        )
        victim = _add_card(
            state,
            object_id="vic1",
            printed_name="Hill Giant",
            type_line="Creature — Giant",
            zone="battlefield",
            owner="p2",
            power="3",
            toughness="3",
        )
        item = _make_stack_item(DEVOURING_TENDRILS_OP, "p1", "dt1", kind="spell")

        # Two-step flow
        prep1 = handler.prepare(sink, item, {"op": DEVOURING_TENDRILS_OP, "controller": "p1"})
        self.assertEqual(prep1.request.choice.legal_refs, (attacker.ref,))
        comp1 = handler.complete(sink, item, {"op": DEVOURING_TENDRILS_OP, "controller": "p1"}, prep1.request, attacker.ref)
        self.assertEqual(len(comp1.prepend_effects), 1)

        step2_effect = dict(comp1.prepend_effects[0])
        prep2 = handler.prepare(sink, item, step2_effect)
        self.assertEqual(prep2.request.choice.legal_refs, (victim.ref,))
        comp2 = handler.complete(sink, item, step2_effect, prep2.request, victim.ref)
        for intent in comp2.intents:
            execute_creation_intent(sink, intent)

        # 2 base + 2 (+1/+1 counters) = 4 damage
        self.assertEqual(victim.marked_damage, 4)
        self.assertEqual(len(state.players["p1"].stats[DEVOURING_TENDRILS_DELAYED_KEY]), 1)

        # Dies this turn -> gain 2 life once
        life_before = state.players["p1"].life
        fired = check_devouring_tendrils_death_trigger(sink, victim)
        self.assertEqual(len(fired), 1)
        self.assertEqual(state.players["p1"].life, life_before + 2)
        # Re-checking does not double-trigger
        self.assertEqual(check_devouring_tendrils_death_trigger(sink, victim), [])

    def test_devouring_tendrils_planeswalker_and_next_turn_expiry_p2_sb_309(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEVOURING_TENDRILS_OP)
        attacker = _add_card(
            state,
            object_id="atk1",
            printed_name="Beast",
            type_line="Creature — Beast",
            zone="battlefield",
            owner="p1",
            power="3",
            toughness="3",
        )
        pw = _add_card(
            state,
            object_id="pw1",
            printed_name="Jace",
            type_line="Legendary Planeswalker — Jace",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 4},
        )
        item = _make_stack_item(DEVOURING_TENDRILS_OP, "p1", "dt2", kind="spell")

        # Single-call completion
        prep = handler.prepare(sink, item, {"op": DEVOURING_TENDRILS_OP, "controller": "p1"})
        comp = handler.complete(
            sink,
            item,
            {"op": DEVOURING_TENDRILS_OP, "controller": "p1"},
            prep.request,
            {"attacker_ref": attacker.ref, "victim_ref": pw.ref},
        )
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(pw.counters["loyalty"], 1)

        # Next turn -> delayed trigger must NOT fire
        state.turn_sequence = 6
        life_before = state.players["p1"].life
        self.assertEqual(check_devouring_tendrils_death_trigger(sink, pw), [])
        self.assertEqual(state.players["p1"].life, life_before)

    def test_devouring_tendrils_illegal_target_on_resolution_p2_sb_309(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEVOURING_TENDRILS_OP)
        attacker = _add_card(
            state,
            object_id="atk1",
            printed_name="Wolf",
            type_line="Creature — Wolf",
            zone="battlefield",
            owner="p1",
            power="2",
            toughness="2",
        )
        victim = _add_card(
            state,
            object_id="vic1",
            printed_name="Goblin",
            type_line="Creature — Goblin",
            zone="battlefield",
            owner="p2",
            power="1",
            toughness="1",
        )
        item = _make_stack_item(DEVOURING_TENDRILS_OP, "p1", "dt3", kind="spell")
        prep = handler.prepare(sink, item, {"op": DEVOURING_TENDRILS_OP, "controller": "p1"})
        comp = handler.complete(
            sink,
            item,
            {"op": DEVOURING_TENDRILS_OP, "controller": "p1"},
            prep.request,
            {"attacker_ref": attacker.ref, "victim_ref": victim.ref},
        )
        # Attacker leaves battlefield before resolution (CR 608.2b)
        attacker.zone = "graveyard"
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(victim.marked_damage, 0)
        rec = state.players["p1"].stats[DEVOURING_TENDRILS_STATS_KEY][-1]
        self.assertFalse(rec["delayed_trigger_registered"])


if __name__ == "__main__":
    unittest.main()
