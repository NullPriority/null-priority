"""Unit tests for P2 Stage B batch ``p2-sb-208`` (bundle ``p2-b5-28``).

Covers:
1. Grim Reaper, Lethal Legionnaire (``edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3``)
2. Hulk's Thunderclap (``e377059d-a918-462f-920a-6b062bd5fcfd``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, Event, PlayerState
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_reanimate_graveyard_02_choices import (
    GrimReaperAttacksChoiceHandler,
    HulksThunderclapBeholdChoiceHandler,
    HulksThunderclapChoiceHandler,
)
from quorune.semantic_runtime.p2_reanimate_graveyard_01_runtime import (
    GRIM_REAPER_EVENT_CANNOT_PAY,
    GRIM_REAPER_EVENT_DECLINED,
    GRIM_REAPER_EVENT_RESOLVED,
    GRIM_REAPER_OP,
    GRIM_REAPER_ORACLE_ID,
    HULKS_THUNDERCLAP_BEHOLD_OP,
    HULKS_THUNDERCLAP_BEHOLD_STATS_KEY,
    HULKS_THUNDERCLAP_EVENT_BEHOLD,
    HULKS_THUNDERCLAP_EVENT_DAMAGE,
    HULKS_THUNDERCLAP_EVENT_DESTROYED,
    HULKS_THUNDERCLAP_OP,
    HULKS_THUNDERCLAP_ORACLE_ID,
    P2_B5_28_OPS,
    GrimReaperReanimateIntent,
    HulksThunderclapBeholdIntent,
    HulksThunderclapResolveIntent,
    bind_p2_b5_28_effect,
    build_hulks_thunderclap_behold_cost,
    execute_p2_b5_28_intent,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_28.json"


class _FakeCardDB:
    def __init__(self) -> None:
        self._by_oid: dict[str, SimpleNamespace] = {}
        self._by_name: dict[str, SimpleNamespace] = {}

    def register(
        self,
        oracle_id: str,
        name: str,
        type_line: str,
        power: str | None = None,
        toughness: str | None = None,
    ) -> None:
        rec = SimpleNamespace(
            oracle_id=oracle_id,
            name=name,
            type_line=type_line,
            power=power,
            toughness=toughness,
        )
        self._by_oid[oracle_id] = rec
        self._by_name[name] = rec

    def get_by_oracle_id(self, oracle_id: str) -> SimpleNamespace | None:
        return self._by_oid.get(oracle_id)

    def lookup(self, name: str) -> SimpleNamespace | None:
        return self._by_name.get(name)


class _FakeSink:
    def __init__(self, state: SimpleNamespace) -> None:
        self.state = state
        self.card_db = getattr(state, "_fake_card_db", _FakeCardDB())
        self.moved: list[object] = []

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str] | None = None
    ) -> CardInstance | None:
        for card in self.state.cards.values():
            if card.ref == ref:
                if zones is not None and card.zone not in zones:
                    return None
                return card
        return None

    def move_object_intent(self, intent: object) -> None:
        self.moved.append(intent)
        ref = getattr(intent, "object_ref")
        dst = getattr(intent, "destination")
        new_controller = getattr(intent, "new_controller", None)
        tapped_policy = getattr(intent, "tapped_policy", None)
        entry_counters = getattr(intent, "effect_entry_counters", ()) or ()
        card = self._resolve_object(getattr(intent, "actor"), ref)
        if card is None:
            return
        old_zone = card.zone
        owner = self.state.players[card.owner]
        if old_zone in owner.zones and card.object_id in owner.zones[old_zone]:
            owner.zones[old_zone].remove(card.object_id)
        for p in self.state.players.values():
            if old_zone in p.zones and card.object_id in p.zones[old_zone]:
                p.zones[old_zone].remove(card.object_id)
        ctrl_seat = new_controller or card.controller or card.owner
        ctrl_player = self.state.players[ctrl_seat]
        ctrl_player.zones.setdefault(dst, []).append(card.object_id)
        card.zone = dst
        if dst == "battlefield":
            card.controller = ctrl_seat
        card.zone_change_counter = int(getattr(card, "zone_change_counter", 0)) + 1
        if tapped_policy == "tapped":
            card.tapped = True
        elif tapped_policy == "untapped":
            card.tapped = False
        for ec in entry_counters:
            name = getattr(ec, "counter_name", None) or getattr(ec, "kind", None)
            amount = int(getattr(ec, "amount", 1))
            if name:
                card.counters[name] = int(card.counters.get(name, 0)) + amount

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase="combat",
            step="declare_attackers",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    power: str | None = None,
    toughness: str | None = None,
) -> tuple[CardInstance, tuple[str, str, str, str | None, str | None]]:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )
    if getattr(card, "counters", None) is None:
        card.counters = {}
    return card, (oracle_id, name, type_line, power, toughness)


def _make_state() -> tuple[SimpleNamespace, PlayerState, PlayerState]:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for z in ("battlefield", "graveyard", "hand", "library", "exile", "stack"):
            p.zones.setdefault(z, [])
        if not isinstance(getattr(p, "mana_pool", None), dict):
            p.mana_pool = {}
        if not isinstance(getattr(p, "stats", None), dict):
            p.stats = {}
    combat = SimpleNamespace(
        attackers=[],
        attacker_defenders={},
        defending_player="p2",
    )
    state = SimpleNamespace(
        players={"p1": p1, "p2": p2},
        cards={},
        events=[],
        annotations=[],
        turn_order=("p1", "p2"),
        active_player="p1",
        turn_sequence=1,
        turn_history={"schema_version": 1},
        combat=combat,
        _fake_card_db=_FakeCardDB(),
    )
    return state, p1, p2


def _add_card(
    state: SimpleNamespace,
    entry: tuple[CardInstance, tuple[str, str, str, str | None, str | None]],
) -> CardInstance:
    card, meta = entry
    state._fake_card_db.register(*meta)
    state.cards[card.object_id] = card
    seat = card.controller if card.zone == "battlefield" else card.owner
    state.players[seat].zones.setdefault(card.zone, []).append(card.object_id)
    return card


class TestP2Sb208(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_208(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        for op in P2_B5_28_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_lazy_behold_cost_helper_p2_sb_208(self) -> None:
        cost = build_hulks_thunderclap_behold_cost()
        self.assertEqual(cost.kind, "behold")
        self.assertEqual(cost.subtype, "gamma")

    def test_grim_reaper_pay_reanimates_tapped_attacking_finality_p2_sb_208(
        self,
    ) -> None:
        state, p1, _p2 = _make_state()
        p1.mana_pool = {"B": 1, "C": 3}
        reaper = _add_card(
            state,
            _make_card(
                "101",
                "obj_reaper",
                GRIM_REAPER_ORACLE_ID,
                "Grim Reaper, Lethal Legionnaire",
                "Legendary Creature — Human Villain",
                "battlefield",
                "p1",
                power="3",
                toughness="4",
            ),
        )
        gy_creature = _add_card(
            state,
            _make_card(
                "102",
                "obj_gy_minion",
                "00000000-0000-0000-0000-000000000102",
                "Risen Raider",
                "Creature — Human",
                "graveyard",
                "p1",
                power="2",
                toughness="2",
            ),
        )
        _add_card(
            state,
            _make_card(
                "103",
                "obj_gy_spell",
                "00000000-0000-0000-0000-000000000103",
                "Dark Ritual",
                "Instant",
                "graveyard",
                "p1",
            ),
        )

        sink = _FakeSink(state)
        handler = GrimReaperAttacksChoiceHandler()
        ctx = SimpleNamespace(actor="p1", stack_ref="stk_1", query=sink)
        effect = {"op": GRIM_REAPER_OP, "player": "p1", "source_ref": reaper.ref}

        prep = handler.prepare(ctx, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(list(prep.request.choice.legal_refs), [gy_creature.ref])

        comp = handler.complete(
            ctx, effect, prep.request, {"pay_mana": True, "card_ref": gy_creature.ref}
        )
        self.assertEqual(len(comp.intents), 1)
        actor, result = execute_p2_b5_28_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(result, gy_creature.ref)
        self.assertEqual(gy_creature.zone, "battlefield")
        self.assertTrue(gy_creature.tapped)
        self.assertEqual(gy_creature.counters.get("finality"), 1)
        self.assertIn(gy_creature.object_id, state.combat.attackers)
        self.assertEqual(state.combat.attacker_defenders.get(gy_creature.object_id), "p2")
        self.assertEqual(sum(p1.mana_pool.values()), 0)
        self.assertEqual(state.events[-1].code, GRIM_REAPER_EVENT_RESOLVED)

    def test_grim_reaper_decline_and_cannot_pay_p2_sb_208(self) -> None:
        state, p1, _p2 = _make_state()
        reaper = _add_card(
            state,
            _make_card(
                "201",
                "obj_reaper2",
                GRIM_REAPER_ORACLE_ID,
                "Grim Reaper, Lethal Legionnaire",
                "Legendary Creature — Human Villain",
                "battlefield",
                "p1",
            ),
        )
        gy_creature = _add_card(
            state,
            _make_card(
                "202",
                "obj_gy_minion2",
                "00000000-0000-0000-0000-000000000202",
                "Bone Guard",
                "Creature — Skeleton",
                "graveyard",
                "p1",
            ),
        )
        sink = _FakeSink(state)

        decline_intent = GrimReaperReanimateIntent(
            actor="p1",
            stack_ref="stk_dec",
            source_ref=reaper.ref,
            card_ref=None,
            expected_logical_object_id=None,
            pay_mana=False,
        )
        execute_p2_b5_28_intent(sink, decline_intent)
        self.assertEqual(gy_creature.zone, "graveyard")
        self.assertEqual(state.events[-1].code, GRIM_REAPER_EVENT_DECLINED)

        p1.mana_pool = {"B": 1, "C": 2}
        cannot_pay_intent = GrimReaperReanimateIntent(
            actor="p1",
            stack_ref="stk_cp",
            source_ref=reaper.ref,
            card_ref=gy_creature.ref,
            expected_logical_object_id=getattr(gy_creature, "logical_object_id", None),
            pay_mana=True,
        )
        execute_p2_b5_28_intent(sink, cannot_pay_intent)
        self.assertEqual(gy_creature.zone, "graveyard")
        self.assertEqual(state.events[-1].code, GRIM_REAPER_EVENT_CANNOT_PAY)

    def test_hulks_thunderclap_behold_hand_and_destroy_p2_sb_208(self) -> None:
        state, p1, _p2 = _make_state()
        gamma_hand = _add_card(
            state,
            _make_card(
                "301",
                "obj_gamma_hand",
                "00000000-0000-0000-0000-000000000301",
                "Rampaging Gamma",
                "Creature — Gamma",
                "hand",
                "p1",
                power="6",
                toughness="6",
            ),
        )
        attacker = _add_card(
            state,
            _make_card(
                "302",
                "obj_biter",
                "00000000-0000-0000-0000-000000000302",
                "Green Brute",
                "Creature — Gamma Beast",
                "battlefield",
                "p1",
                power="5",
                toughness="5",
            ),
        )
        enemy = _add_card(
            state,
            _make_card(
                "303",
                "obj_enemy",
                "00000000-0000-0000-0000-000000000303",
                "Enemy Bear",
                "Creature — Bear",
                "battlefield",
                "p2",
                power="2",
                toughness="2",
            ),
        )
        artifact = _add_card(
            state,
            _make_card(
                "304",
                "obj_ring",
                "00000000-0000-0000-0000-000000000304",
                "Sol Ring",
                "Artifact",
                "battlefield",
                "p2",
            ),
        )
        art_creature = _add_card(
            state,
            _make_card(
                "305",
                "obj_golem",
                "00000000-0000-0000-0000-000000000305",
                "Iron Golem",
                "Artifact Creature — Golem",
                "battlefield",
                "p2",
                power="3",
                toughness="3",
            ),
        )

        sink = _FakeSink(state)
        ctx = SimpleNamespace(actor="p1", stack_ref="stk_ht1", query=sink)

        # Behold Gamma card from hand
        behold_handler = HulksThunderclapBeholdChoiceHandler()
        behold_effect = {"op": HULKS_THUNDERCLAP_BEHOLD_OP, "player": "p1"}
        b_prep = behold_handler.prepare(ctx, behold_effect)
        self.assertIsNotNone(b_prep.request)
        b_refs = set(b_prep.request.choice.legal_refs)
        self.assertEqual(b_refs, {gamma_hand.ref, attacker.ref})

        b_comp = behold_handler.complete(
            ctx, behold_effect, b_prep.request, {"beheld_ref": gamma_hand.ref}
        )
        _actor, record = execute_p2_b5_28_intent(sink, b_comp.intents[0])
        self.assertTrue(record["paid"])
        self.assertTrue(record["revealed"])
        self.assertEqual(record["beheld_zone"], "hand")
        self.assertEqual(state.events[-1].code, HULKS_THUNDERCLAP_EVENT_BEHOLD)

        # Resolve Thunderclap with behold paid
        item = SimpleNamespace(
            controller="p1",
            ref="stk_ht1",
            source_object_id=None,
        )
        bound = bind_p2_b5_28_effect(
            sink, item, {"op": HULKS_THUNDERCLAP_OP, "player": "p1"}
        )
        self.assertTrue(bound["behold_paid"])

        resolve_handler = HulksThunderclapChoiceHandler()
        r_prep = resolve_handler.prepare(ctx, bound)
        self.assertIsNotNone(r_prep.request)
        self.assertEqual(
            r_prep.request.public_context["destroy_targets"], (artifact.ref,)
        )
        self.assertNotIn(
            art_creature.ref, r_prep.request.public_context["destroy_targets"]
        )

        with self.assertRaises(SemanticChoiceError):
            resolve_handler.complete(
                ctx,
                bound,
                r_prep.request,
                {
                    "source_creature_ref": attacker.ref,
                    "target_creature_ref": enemy.ref,
                    "destroy_target_ref": art_creature.ref,
                },
            )

        r_comp = resolve_handler.complete(
            ctx,
            bound,
            r_prep.request,
            {
                "source_creature_ref": attacker.ref,
                "target_creature_ref": enemy.ref,
                "destroy_target_ref": artifact.ref,
            },
        )
        _actor, out = execute_p2_b5_28_intent(sink, r_comp.intents[0])
        self.assertEqual(out["damage_dealt"], 5)
        self.assertEqual(enemy.marked_damage, 5)
        self.assertEqual(out["destroyed_ref"], artifact.ref)
        self.assertEqual(artifact.zone, "graveyard")
        self.assertNotIn(
            "stk_ht1", p1.stats.get(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY, {})
        )
        codes = [e.code for e in state.events]
        self.assertIn(HULKS_THUNDERCLAP_EVENT_DAMAGE, codes)
        self.assertIn(HULKS_THUNDERCLAP_EVENT_DESTROYED, codes)

    def test_hulks_thunderclap_without_behold_only_bites_p2_sb_208(self) -> None:
        state, _p1, _p2 = _make_state()
        attacker = _add_card(
            state,
            _make_card(
                "401",
                "obj_biter2",
                "00000000-0000-0000-0000-000000000401",
                "Forest Elf",
                "Creature — Elf",
                "battlefield",
                "p1",
                power="3",
                toughness="2",
            ),
        )
        enemy = _add_card(
            state,
            _make_card(
                "402",
                "obj_enemy2",
                "00000000-0000-0000-0000-000000000402",
                "Hill Giant",
                "Creature — Giant",
                "battlefield",
                "p2",
                power="3",
                toughness="3",
            ),
        )
        enchantment = _add_card(
            state,
            _make_card(
                "403",
                "obj_ench",
                "00000000-0000-0000-0000-000000000403",
                "Pacifism",
                "Enchantment — Aura",
                "battlefield",
                "p2",
            ),
        )
        sink = _FakeSink(state)
        intent = HulksThunderclapResolveIntent(
            actor="p1",
            stack_ref="stk_ht2",
            source_creature_ref=attacker.ref,
            target_creature_ref=enemy.ref,
            behold_paid=False,
            destroy_target_ref=enchantment.ref,
        )
        _actor, out = execute_p2_b5_28_intent(sink, intent)
        self.assertEqual(out["damage_dealt"], 3)
        self.assertEqual(enemy.marked_damage, 3)
        self.assertIsNone(out["destroyed_ref"])
        self.assertEqual(enchantment.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
