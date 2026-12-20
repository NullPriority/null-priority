"""Tests for Blightning and Torrent of Souls semantic runtime, choice handlers,
and wire specs.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    read_capability_registry_document,
)
from quorune.spell_mana_counts import MANA_TYPES, SpellManaSpentCounts
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.player_burn_discard_and_reanimate_mana_anthem import (
    BlightningChoiceHandler,
    PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS,
    TorrentOfSoulsChoiceHandler,
    register_player_burn_discard_and_reanimate_mana_anthem_choices,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.player_burn_discard_and_reanimate_mana_anthem import (
    BLIGHTNING_CAPABILITY,
    BLIGHTNING_EVENT,
    BLIGHTNING_NAME,
    BLIGHTNING_OP,
    BLIGHTNING_ORACLE_ID,
    BLIGHTNING_STATS_KEY,
    PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_INTENT_TYPES,
    PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS,
    TORRENT_OF_SOULS_CAPABILITY,
    TORRENT_OF_SOULS_EVENT,
    TORRENT_OF_SOULS_NAME,
    TORRENT_OF_SOULS_OP,
    TORRENT_OF_SOULS_ORACLE_ID,
    TORRENT_OF_SOULS_POWER_BONUS,
    TORRENT_OF_SOULS_STATS_KEY,
    BlightningIntent,
    TorrentOfSoulsIntent,
    bind_player_burn_discard_and_reanimate_mana_anthem_effect,
    evaluate_torrent_mana_spent,
    execute_player_burn_discard_and_reanimate_mana_anthem_intent,
    has_torrent_of_souls_haste,
    torrent_of_souls_power_bonus_for_turn,
)
from tests.common import resolve_pinned_card_db


class _FakeHost:
    def __init__(
        self,
        state: GameState,
        active_seats: tuple[str, ...] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = (
            active_seats if active_seats is not None else tuple(state.turn_order)
        )
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    life: int = 20,
    turn_sequence: int = 1,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-burn-discard-mass-reanimate",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    type_line: str,
    owner: str,
    controller: str | None = None,
    zone: str = "hand",
    counters: dict[str, int] | None = None,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    ann.setdefault("name", name)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=f"oid-{ref}",
        printed_name=name,
        marked_damage=0,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=False,
        phased_out=False,
        counters=dict(counters or {}),
        annotations=ann,
    )
    state.cards[ref] = card
    if hasattr(state, "oracle_cache") and isinstance(state.oracle_cache, dict):
        state.oracle_cache[ref] = {"name": name, "type_line": type_line}
    pstate = state.players[owner if zone != "battlefield" else ctrl]
    pstate.zones.setdefault(zone, []).append(ref)
    return card


def _stack_item(
    ref: str,
    *,
    controller: str = "p1",
    name: str = BLIGHTNING_NAME,
    mana_spent_counts: dict[str, int] | None = None,
    is_copy: bool = False,
) -> StackItem:
    normalized_mana: SpellManaSpentCounts | None = None
    if isinstance(mana_spent_counts, dict):
        normalized_mana = SpellManaSpentCounts(
            object_id=ref,
            logical_object_id=ref,
            amounts=tuple(int(mana_spent_counts.get(c, 0)) for c in MANA_TYPES),
        )
    elif isinstance(mana_spent_counts, SpellManaSpentCounts):
        normalized_mana = mana_spent_counts
    item = StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="spell",
        controller=controller,
        label=name,
        card_object_id=ref,
        source_object_id=ref,
        targets=(),
        context={"is_copy": True} if is_copy else {},
        mana_spent_counts=normalized_mana,
    )
    return item


class PlayerBurnDiscardAndReanimateManaAnthemTests(unittest.TestCase):
    def test_choice_registry_and_exports_registered(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_player_burn_discard_and_reanimate_mana_anthem_choices(reg)
        self.assertEqual(
            len(PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS), 2
        )
        self.assertIn(BLIGHTNING_OP, PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS)
        self.assertIn(
            TORRENT_OF_SOULS_OP, PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS
        )
        self.assertEqual(
            len(PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_INTENT_TYPES), 2
        )

    def test_wire_spec_compiles_both_cards_against_pinned_db(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "player_burn_discard_and_reanimate_mana_anthem.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["handlers"]), 2)
        db = CardDatabase(resolve_pinned_card_db())
        reg = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        for name, oid, cap in (
            (BLIGHTNING_NAME, BLIGHTNING_ORACLE_ID, BLIGHTNING_CAPABILITY),
            (
                TORRENT_OF_SOULS_NAME,
                TORRENT_OF_SOULS_ORACLE_ID,
                TORRENT_OF_SOULS_CAPABILITY,
            ),
        ):
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, oid)
            ir = compile_oracle_card(rec, capability_registry=reg)
            self.assertEqual(len(ir.faces[0].nodes), 1)
            self.assertIn(cap, ir.faces[0].nodes[0].capability_dependencies)

    def test_blightning_deals_three_to_player_and_discards_two(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(state, "h1", name="Card 1", type_line="Instant", owner="p2", zone="hand")
        _add_card(state, "h2", name="Card 2", type_line="Land", owner="p2", zone="hand")
        _add_card(state, "h3", name="Card 3", type_line="Creature", owner="p2", zone="hand")
        host = _FakeHost(state)
        handler = BlightningChoiceHandler()
        item = _stack_item("s-bl", controller="p1", name=BLIGHTNING_NAME)

        prep = handler.prepare(host, item, {"target_ref": "p2"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"chosen_discard_refs": ["h1", "h3"]},
        )
        self.assertEqual(len(comp.intents), 1)
        rec = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, comp.intents[0]
        )
        self.assertEqual(state.players["p2"].life, 17)
        self.assertEqual(state.players["p2"].zones["hand"], ["h2"])
        self.assertEqual(set(state.players["p2"].zones["graveyard"]), {"h1", "h3"})
        self.assertEqual(rec["damage_applied"], 3)
        self.assertEqual(set(rec["discarded_refs"]), {"h1", "h3"})
        self.assertEqual(host.events[-1]["code"], BLIGHTNING_EVENT)

    def test_blightning_planeswalker_target_discards_controller_hand(self) -> None:
        state = _make_state(("p1", "p2"))
        pw = _add_card(
            state,
            "pw1",
            name="Test Planeswalker",
            type_line="Legendary Planeswalker — Test",
            owner="p2",
            controller="p2",
            zone="battlefield",
            counters={"loyalty": 4},
        )
        _add_card(state, "h1", name="Card 1", type_line="Sorcery", owner="p2", zone="hand")
        _add_card(state, "h2", name="Card 2", type_line="Instant", owner="p2", zone="hand")
        host = _FakeHost(state)
        handler = BlightningChoiceHandler()
        item = _stack_item("s-bl-pw", controller="p1", name=BLIGHTNING_NAME)

        prep = handler.prepare(host, item, {"target_ref": "pw1"})
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(pw.counters["loyalty"], 1)
        self.assertEqual(state.players["p2"].life, 20)
        self.assertEqual(state.players["p2"].zones["hand"], [])
        self.assertEqual(set(state.players["p2"].zones["graveyard"]), {"h1", "h2"})

    def test_blightning_discard_still_happens_when_damage_prevented_or_redirected(
        self,
    ) -> None:
        state = _make_state(("p1", "p2", "p3"))
        _add_card(state, "h1", name="A", type_line="Land", owner="p2", zone="hand")
        _add_card(state, "h2", name="B", type_line="Land", owner="p2", zone="hand")
        host = _FakeHost(state)
        intent_prev = BlightningIntent(
            controller="p1",
            source_ref="s1",
            target_ref="p2",
            target_kind="player",
            discard_player="p2",
            chosen_discard_refs=("h1", "h2"),
            prevented_damage=3,
        )
        rec_prev = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, intent_prev
        )
        self.assertEqual(state.players["p2"].life, 20)
        self.assertEqual(rec_prev["damage_prevented"], 3)
        self.assertEqual(set(rec_prev["discarded_refs"]), {"h1", "h2"})

        _add_card(state, "h3", name="C", type_line="Land", owner="p2", zone="hand")
        _add_card(state, "h4", name="D", type_line="Land", owner="p2", zone="hand")
        intent_redir = BlightningIntent(
            controller="p1",
            source_ref="s2",
            target_ref="p2",
            target_kind="player",
            discard_player="p2",
            chosen_discard_refs=("h3", "h4"),
            redirected_to="p3",
        )
        rec_redir = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, intent_redir
        )
        self.assertEqual(state.players["p2"].life, 20)
        self.assertEqual(state.players["p3"].life, 17)
        self.assertEqual(set(rec_redir["discarded_refs"]), {"h3", "h4"})

    def test_blightning_rejects_illegal_discard_and_fizzles_illegal_target(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(state, "h1", name="A", type_line="Land", owner="p2", zone="hand")
        _add_card(state, "h2", name="B", type_line="Land", owner="p2", zone="hand")
        _add_card(state, "h3", name="C", type_line="Land", owner="p2", zone="hand")
        host = _FakeHost(state)
        handler = BlightningChoiceHandler()
        item = _stack_item("s-neg", controller="p1", name=BLIGHTNING_NAME)

        prep = handler.prepare(host, item, {"target_ref": "p2"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                prep.request,
                prep.continuation_effect,
                {"chosen_discard_refs": ["h1"]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                prep.request,
                prep.continuation_effect,
                {"chosen_discard_refs": ["h1", "not-in-hand"]},
            )

        state.players["p2"].in_game = False
        prep_illegal = handler.prepare(host, item, {"target_ref": "p2"})
        self.assertIsNone(prep_illegal.request)
        rec = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, prep_illegal.preparation_intents[0]
        )
        self.assertTrue(rec["target_illegal"])
        self.assertEqual(state.players["p2"].life, 20)
        self.assertEqual(len(state.players["p2"].zones["hand"]), 3)

    def test_blightning_replay_determinism(self) -> None:
        def run_once() -> str:
            st = _make_state(("p1", "p2"))
            _add_card(st, "h1", name="A", type_line="Land", owner="p2", zone="hand")
            _add_card(st, "h2", name="B", type_line="Land", owner="p2", zone="hand")
            h = _FakeHost(st)
            execute_player_burn_discard_and_reanimate_mana_anthem_intent(
                h,
                BlightningIntent(
                    controller="p1",
                    source_ref="s1",
                    target_ref="p2",
                    target_kind="player",
                    discard_player="p2",
                    chosen_discard_refs=("h1", "h2"),
                ),
            )
            return authoritative_state_hash(st)

        self.assertEqual(run_once(), run_once())

    def test_torrent_black_only_reanimates_without_anthem(self) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=2)
        gy_c = _add_card(
            state,
            "gy1",
            name="Grave Bear",
            type_line="Creature — Bear",
            owner="p1",
            zone="graveyard",
        )
        host = _FakeHost(state)
        item = _stack_item(
            "s-tos-b",
            controller="p1",
            name=TORRENT_OF_SOULS_NAME,
            mana_spent_counts={"B": 2, "C": 3},
        )
        bound = bind_player_burn_discard_and_reanimate_mana_anthem_effect(
            host,
            item,
            {
                "op": TORRENT_OF_SOULS_OP,
                "reanimate_target_ref": "gy1",
                "target_player": "p1",
            },
        )
        handler = TorrentOfSoulsChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        rec = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(gy_c.zone, "battlefield")
        self.assertEqual(rec["returned_ref"], "gy1")
        self.assertFalse(rec["spent_red"])
        self.assertEqual(torrent_of_souls_power_bonus_for_turn(host, "gy1", 2), 0)
        self.assertFalse(has_torrent_of_souls_haste(host, "gy1", 2))
        self.assertEqual(host.events[-1]["code"], TORRENT_OF_SOULS_EVENT)

    def test_torrent_both_colors_reanimates_and_buffs_returned_creature_once(
        self,
    ) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=3)
        _add_card(
            state,
            "bf1",
            name="Existing Goblin",
            type_line="Creature — Goblin",
            owner="p1",
            zone="battlefield",
        )
        gy_c = _add_card(
            state,
            "gy1",
            name="Returned Zombie",
            type_line="Creature — Zombie",
            owner="p1",
            zone="graveyard",
        )
        host = _FakeHost(state)
        item = _stack_item(
            "s-tos-br",
            controller="p1",
            name=TORRENT_OF_SOULS_NAME,
            mana_spent_counts={"B": 2, "R": 3},
        )
        handler = TorrentOfSoulsChoiceHandler()
        prep = handler.prepare(
            host,
            item,
            {
                "reanimate_target_ref": "gy1",
                "target_player": "p1",
                "turn_sequence": 3,
            },
        )
        rec = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(gy_c.zone, "battlefield")
        self.assertEqual(set(rec["affected_refs"]), {"bf1", "gy1"})
        # Ruling 2016-06-08 #3: multiple B/R do not multiply the +2/+0 bonus.
        self.assertEqual(
            torrent_of_souls_power_bonus_for_turn(host, "bf1", 3),
            TORRENT_OF_SOULS_POWER_BONUS,
        )
        self.assertEqual(
            torrent_of_souls_power_bonus_for_turn(host, "gy1", 3),
            TORRENT_OF_SOULS_POWER_BONUS,
        )
        self.assertTrue(has_torrent_of_souls_haste(host, "gy1", 3))
        # Expires on next turn (CR 514.2).
        self.assertEqual(torrent_of_souls_power_bonus_for_turn(host, "gy1", 4), 0)
        self.assertFalse(has_torrent_of_souls_haste(host, "gy1", 4))

    def test_torrent_copy_has_no_mana_spent(self) -> None:
        spent_b, spent_r, counts = evaluate_torrent_mana_spent(
            {"B": 1, "R": 1}, is_copy=True
        )
        self.assertFalse(spent_b)
        self.assertFalse(spent_r)
        self.assertEqual(counts, ())

        state = _make_state(("p1", "p2"), turn_sequence=1)
        gy_c = _add_card(
            state,
            "gy1",
            name="Copy Test Creature",
            type_line="Creature — Elf",
            owner="p1",
            zone="graveyard",
        )
        _add_card(
            state,
            "bf1",
            name="Board Elf",
            type_line="Creature — Elf",
            owner="p1",
            zone="battlefield",
        )
        host = _FakeHost(state)
        rec = execute_player_burn_discard_and_reanimate_mana_anthem_intent(
            host,
            TorrentOfSoulsIntent(
                controller="p1",
                source_ref="s-copy",
                reanimate_target_ref="gy1",
                target_player="p1",
                spent_black=True,
                spent_red=True,
                is_copy=True,
                turn_sequence=1,
            ),
        )
        self.assertEqual(gy_c.zone, "graveyard")
        self.assertEqual(rec["returned_ref"], "")
        self.assertEqual(rec["affected_refs"], ())
        self.assertEqual(torrent_of_souls_power_bonus_for_turn(host, "bf1", 1), 0)

    def test_torrent_choice_flow_and_replay_determinism(self) -> None:
        def run_once() -> str:
            st = _make_state(("p1", "p2"), turn_sequence=5)
            _add_card(
                st,
                "gy1",
                name="Tomb Bear",
                type_line="Creature — Bear",
                owner="p1",
                zone="graveyard",
            )
            h = _FakeHost(st)
            item = _stack_item(
                "s-tos",
                controller="p1",
                name=TORRENT_OF_SOULS_NAME,
                mana_spent_counts={"R": 1, "C": 4},
            )
            handler = TorrentOfSoulsChoiceHandler()
            p1 = handler.prepare(h, item, {"turn_sequence": 5})
            self.assertIsNotNone(p1.request)
            c1 = handler.complete(
                h, p1.request, p1.continuation_effect, {"reanimate_target_ref": "gy1"}
            )
            p2 = handler.prepare(h, item, c1.prepend_effects[0])
            self.assertIsNotNone(p2.request)
            c2 = handler.complete(
                h, p2.request, p2.continuation_effect, {"target_player": "p2"}
            )
            execute_player_burn_discard_and_reanimate_mana_anthem_intent(h, c2.intents[0])
            return authoritative_state_hash(st)

        self.assertEqual(run_once(), run_once())


if __name__ == "__main__":
    unittest.main()
