"""Tests for P2 Batch 1 worker ``p2-w04`` (bundle ``p2-b1-10``)."""

from __future__ import annotations
import unittest

import json
from pathlib import Path

import pytest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_rad_sagas_counters import (
    FAMILY_CARDS,
    create_showdown_delayed_trigger,
    danny_pink_grants_ability,
    record_danny_pink_counter_event,
    resolve_danny_pink_draw_trigger,
    resolve_showdown_spell_cast_trigger,
    resolve_vault_12_chapter_2,
    resolve_vault_12_chapter_3,
    resolve_vault_13_chapter_1,
    resolve_vault_13_chapter_3,
    resolve_watchful_radstag_evolve_copy,
    showdown_chapters_triggered,
    total_rad_counters_among_players,
    validate_vault_13_chapter_1_targets,
    watchful_radstag_should_trigger,
)
from tests.common import resolve_pinned_card_db

CAP_FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "local" / "cap-fragments" / "p2_b1_w04.json"


def card_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


def capability_registry():
    return load_default_capability_registry()


# ---------------------------------------------------------------------------
# Wire spec & cap fragment honesty checks (Stage A draft, fail-closed)
# ---------------------------------------------------------------------------


EXPECTED_LAYOUT = {
    "Vault 12: The Necropolis": (
        3,
        {0: "ordinary-saga-chapter-1-v1", 2: "p2-b1-w04-vault-12-chapter-3-v1"},
        {1: ("p2-b1-w04-vault-12-chapter-2-v1", True)},
    ),
    "Vault 13: Dweller's Journey": (
        3,
        {1: "ordinary-saga-chapter-2-v1"},
        {0: "p2-b1-w04-vault-13-chapter-1-v1", 2: "p2-b1-w04-vault-13-chapter-3-v1"},
    ),
    "Watchful Radstag": (
        2,
        {0: "evolve-creature-enter-counter-v1", 1: "p2-b1-w04-watchful-radstag-evolve-copy-v1"},
        {},
    ),
    "Showdown of the Skalds": (
        3,
        {0: "ordinary-saga-chapter-1-v1"},
        {
            1: ("p2-b1-w04-showdown-of-the-skalds-ch2-v1", True),
            2: ("p2-b1-w04-showdown-of-the-skalds-ch3-v1", True),
        },
    ),
    "Danny Pink": (
        2,
        {0: "printed-keyword-list-v1"},
        {1: "p2-b1-w04-danny-pink-counter-draw-grant-v1"},
    ),
}


def _case_test_wire_spec_loads_all_five_handlers() -> None:
    expected = {name.casefold() for name in FAMILY_CARDS}
    handlers = [
        h for h in load_p2_wire_spec_handlers() if any(fn.casefold() in expected for fn in h.face_names)
    ]
    assert len(handlers) == 5
    found = {fn.casefold() for h in handlers for fn in h.face_names}
    assert found == expected


def _case_test_cap_fragment_uses_specified_status_only() -> None:
    if not CAP_FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {CAP_FRAGMENT_PATH}")
    data = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
    assert data["fragment_id"] == "p2_b1_w04"
    assert data["bundle_id"] == "p2-b1-10"
    assert len(data["capabilities"]) == 7
    for cap in data["capabilities"]:
        assert cap["status"] == "specified"
        assert cap["dependencies"]


def _case_test_compile_wire_spec_preserves_exact_siblings_and_fails_closed(
    card_db: CardDatabase,
    capability_registry,
    card_name: str,
) -> None:
    rec = card_db.lookup(card_name)
    ir = compile_oracle_card(
        rec,
        capability_registry=capability_registry,
        capability_profile="commander_review",
    )
    data = ir.to_dict()
    assert len(data["faces"]) == 1
    nodes = data["faces"][0]["nodes"]

    expected_count, exact_siblings, drafted_nodes = EXPECTED_LAYOUT[card_name]
    assert len(nodes) == expected_count

    for idx, tpl in exact_siblings.items():
        assert nodes[idx]["exact"] is True
        assert nodes[idx]["lowerable"] is True
        assert nodes[idx]["template_id"] == tpl
        assert nodes[idx]["residual_ids"] == []

    if card_name == "Showdown of the Skalds":
        from wire_assertion_support import dispatch_unclaimed_nodes

        assert ir.status == "exact", ir.material_residuals
        for idx in drafted_nodes:
            assert nodes[idx]["template_id"] == f"ordinary-saga-chapter-{idx + 1}-v1"
            assert nodes[idx]["exact"] and nodes[idx]["lowerable"]
            assert "saga.chapter.multi_delayed_cast_plus1_counter_target" in nodes[idx]["capability_dependencies"]
        fallback = dispatch_unclaimed_nodes(
            ir.faces[0], drafted_nodes, registry=capability_registry, profile="commander_review",
        )
        assert fallback.nodes[0] == ir.faces[0].nodes[0]
        nodes = fallback.to_dict()["nodes"]

    for idx, spec in drafted_nodes.items():
        if isinstance(spec, tuple):
            tpl, expected_lowerable = spec
        else:
            tpl, expected_lowerable = spec, False
        target = nodes[idx]
        assert target["template_id"] == tpl
        if target["exact"] is False:
            assert target["lowerable"] is expected_lowerable
            assert len(target["residual_ids"]) >= 1
        else:
            assert target["residual_ids"] == []
    # Always verify fail-closed when capability_registry is omitted.
    ir_none = compile_oracle_card(rec, capability_registry=None, capability_profile="commander_review")
    nodes_none = ir_none.to_dict()["faces"][0]["nodes"]
    for idx, spec in drafted_nodes.items():
        target_none = nodes_none[idx]
        assert target_none["exact"] is False
        assert len(target_none["residual_ids"]) >= 1


# ---------------------------------------------------------------------------
# 1. Vault 12: The Necropolis
# ---------------------------------------------------------------------------


def _case_test_vault_12_chapter_2_counts_only_active_players_rad_and_replays() -> None:
    players = [
        {"id": "p1", "in_game": True, "counters": {"rad": 3}},
        {"id": "p2", "in_game": True, "counters": {"rad": 2}},
        {"id": "p3", "in_game": False, "counters": {"rad": 9}},
        {"id": "p4", "in_game": True, "eliminated": True, "counters": {"rad": 4}},
        {"id": "p5", "in_game": True, "rad_counters": 1},
    ]
    assert total_rad_counters_among_players(players) == 6
    res1 = resolve_vault_12_chapter_2(controller="p1", players=players)
    res2 = resolve_vault_12_chapter_2(controller="p1", players=players)
    assert res1["x_total_rad"] == 6
    assert res1["tokens_created"] == 6
    assert len(res1["tokens"]) == 6
    assert res1["tokens"][0]["colors"] == ("B",)
    assert res1["tokens"][0]["subtypes"] == ("Zombie", "Mutant")
    assert (res1["tokens"][0]["power"], res1["tokens"][0]["toughness"]) == (2, 2)
    assert res1["replay_hash"] == res2["replay_hash"]

    zero = resolve_vault_12_chapter_2(
        controller="p1", players=[{"id": "p1", "in_game": True, "counters": {"rad": 0}}]
    )
    assert zero["tokens_created"] == 0
    assert zero["tokens"] == ()


def _case_test_vault_12_chapter_3_zombie_or_mutant_gets_only_two_counters() -> None:
    perms = [
        {"id": "c_both", "controller": "p1", "type_line": "Creature — Zombie Mutant"},
        {"id": "c_zombie", "controller": "p1", "type_line": "Creature — Zombie"},
        {"id": "c_mutant", "controller": "p1", "type_line": "Creature — Elk Mutant"},
        {"id": "c_human", "controller": "p1", "type_line": "Creature — Human"},
        {"id": "e_zombie", "controller": "p1", "type_line": "Kindred Enchantment — Zombie"},
        {"id": "opp_zombie", "controller": "p2", "type_line": "Creature — Zombie"},
        {"id": "gy_mutant", "controller": "p1", "type_line": "Creature — Mutant", "on_battlefield": False},
    ]
    res = resolve_vault_12_chapter_3(controller="p1", permanents=perms)
    assert res["buffed_ids"] == ("c_both", "c_zombie", "c_mutant")
    assert res["counters_per_creature"] == 2
    assert res["counter_type"] == "+1/+1"


# ---------------------------------------------------------------------------
# 2. Vault 13: Dweller's Journey
# ---------------------------------------------------------------------------


def _case_test_vault_13_chapter_1_validation_and_source_left_ruling() -> None:
    players = [{"id": "p1", "in_game": True}, {"id": "p2", "in_game": True}]
    perms = [
        {"id": "vault13", "controller": "p1", "type_line": "Enchantment — Saga"},
        {"id": "ench1", "controller": "p1", "type_line": "Enchantment"},
        {"id": "creat2", "controller": "p2", "type_line": "Creature — Bear"},
        {"id": "art2", "controller": "p2", "type_line": "Artifact"},
    ]
    val_bad = validate_vault_13_chapter_1_targets(
        source_id="vault13",
        players=players,
        permanents=perms,
        targets_by_player={"p1": "vault13", "p2": "art2"},
    )
    assert val_bad["accepted"] == {}
    assert val_bad["rejected"] == {"p1": "cannot_target_self", "p2": "not_enchantment_or_creature"}

    # Ruling 2024-03-08: if Vault 13 left the battlefield before resolution, nothing is exiled.
    left = resolve_vault_13_chapter_1(
        source_id="vault13",
        source_on_battlefield=False,
        players=players,
        permanents=perms,
        targets_by_player={"p1": "ench1", "p2": "creat2"},
    )
    assert left["exiled_ids"] == ()
    assert left["skipped_reason"] == "source_left_battlefield"

    ok = resolve_vault_13_chapter_1(
        source_id="vault13",
        source_on_battlefield=True,
        players=players,
        permanents=perms,
        targets_by_player={"p1": "ench1", "p2": "creat2"},
    )
    assert ok["exiled_ids"] == ("ench1", "creat2")
    assert ok["rejected"] == {}


def _case_test_vault_13_chapter_3_owner_bottom_order_and_short_pool() -> None:
    exiled = [
        {"id": "a", "owner": "p1"},
        {"id": "b", "owner": "p2"},
        {"id": "c", "owner": "p2"},
        {"id": "d", "owner": "p2"},
    ]
    res = resolve_vault_13_chapter_3(
        exiled_cards=exiled,
        chosen_return_ids=("a", "b"),
        owner_bottom_orders={"p2": ("d", "c")},
        active_player_ids=("p1", "p2"),
    )
    assert res["returned_to_battlefield"] == (
        {"id": "a", "owner": "p1"},
        {"id": "b", "owner": "p2"},
    )
    assert res["bottomed_by_owner"] == {"p2": ("d", "c")}

    # Fewer than two exiled cards: returns all remaining, bottoms none.
    short = resolve_vault_13_chapter_3(
        exiled_cards=[{"id": "only", "owner": "p1"}],
        chosen_return_ids=("only",),
    )
    assert short["returned_to_battlefield"] == ({"id": "only", "owner": "p1"},)
    assert short["bottomed_by_owner"] == {}

    with pytest.raises(ValueError, match="must return 2"):
        resolve_vault_13_chapter_3(exiled_cards=exiled, chosen_return_ids=("a",))

    with pytest.raises(ValueError, match="permutation"):
        resolve_vault_13_chapter_3(
            exiled_cards=exiled,
            chosen_return_ids=("a", "b"),
            owner_bottom_orders={"p2": ("c",)},
        )


# ---------------------------------------------------------------------------
# 3. Watchful Radstag
# ---------------------------------------------------------------------------


def _case_test_watchful_radstag_trigger_and_copiable_values_lki() -> None:
    assert watchful_radstag_should_trigger(evolved_from_ability=True, counters_placed=1) is True
    # Replacement effect puts 2 counters -> still triggers (caller emits once per resolution)
    assert watchful_radstag_should_trigger(evolved_from_ability=True, counters_placed=2) is True
    # Left battlefield before evolve resolved -> 0 counters -> does not trigger
    assert watchful_radstag_should_trigger(evolved_from_ability=True, counters_placed=0) is False
    # Non-evolve +1/+1 counter -> does not trigger
    assert watchful_radstag_should_trigger(evolved_from_ability=False, counters_placed=1) is False

    snapshot = {
        "name": "Watchful Radstag",
        "mana_cost": "{2}{G}",
        "colors": ("G",),
        "types": ("Creature",),
        "subtypes": ("Elk", "Mutant"),
        "power": 2,
        "toughness": 2,
        "abilities": ("Evolve", "Whenever this creature evolves, create a token that's a copy of it."),
        "counters": {"+1/+1": 3},
        "damage": 1,
        "temp_buff": "+4/+4",
    }
    copy = resolve_watchful_radstag_evolve_copy(
        controller="p1",
        source_snapshot=snapshot,
        used_lki=True,
    )
    assert copy["used_lki"] is True
    tok = copy["token"]
    assert tok["is_token"] is True
    assert (tok["power"], tok["toughness"]) == (2, 2)
    assert tok["counters"] == {}
    assert tok["damage"] == 0
    assert "temp_buff" not in tok
    assert tok["abilities"] == snapshot["abilities"]


# ---------------------------------------------------------------------------
# 4. Showdown of the Skalds
# ---------------------------------------------------------------------------


def _case_test_showdown_multi_chapter_and_delayed_trigger_stacking_and_expiry() -> None:
    assert showdown_chapters_triggered(previous_lore=0, new_lore=1) == ()
    assert showdown_chapters_triggered(previous_lore=1, new_lore=2) == (2,)
    assert showdown_chapters_triggered(previous_lore=2, new_lore=3) == (3,)
    # Jumping 1 -> 3 triggers both II and III
    assert showdown_chapters_triggered(previous_lore=1, new_lore=3) == (2, 3)
    # Removing lore and re-adding triggers again
    assert showdown_chapters_triggered(previous_lore=1, new_lore=2) == (2,)

    dt2 = create_showdown_delayed_trigger(controller="p1", turn_number=4, chapter=2)
    dt3 = create_showdown_delayed_trigger(controller="p1", turn_number=4, chapter=3)

    target = {"id": "bear", "controller": "p1", "type_line": "Creature — Bear"}
    stacked = resolve_showdown_spell_cast_trigger(
        delayed_triggers=(dt2, dt3),
        caster="p1",
        turn_number=4,
        target_creature=target,
    )
    assert stacked["triggered_count"] == 2
    assert stacked["resolved"] is True
    assert stacked["counters_added"] == 2
    assert stacked["target_id"] == "bear"

    # Expired next turn
    expired = resolve_showdown_spell_cast_trigger(
        delayed_triggers=(dt2, dt3),
        caster="p1",
        turn_number=5,
        target_creature=target,
    )
    assert expired["triggered_count"] == 0
    assert expired["counters_added"] == 0

    # Illegal target fizzles
    fizzle = resolve_showdown_spell_cast_trigger(
        delayed_triggers=(dt2,),
        caster="p1",
        turn_number=4,
        target_creature={"id": "opp", "controller": "p2", "type_line": "Creature — Bear"},
    )
    assert fizzle["triggered_count"] == 1
    assert fizzle["resolved"] is False
    assert fizzle["counters_added"] == 0


# ---------------------------------------------------------------------------
# 5. Danny Pink
# ---------------------------------------------------------------------------


def _case_test_danny_pink_per_creature_per_turn_and_post_trigger_departure() -> None:
    danny = {"id": "danny", "controller": "p1", "type_line": "Legendary Creature — Human"}
    bear = {"id": "bear", "controller": "p1", "type_line": "Creature — Bear"}
    opp = {"id": "opp", "controller": "p2", "type_line": "Creature — Goblin"}

    assert danny_pink_grants_ability(danny_on_battlefield=True, danny_controller="p1", creature=danny) is True
    assert danny_pink_grants_ability(danny_on_battlefield=True, danny_controller="p1", creature=bear) is True
    assert danny_pink_grants_ability(danny_on_battlefield=True, danny_controller="p1", creature=opp) is False
    assert danny_pink_grants_ability(danny_on_battlefield=False, danny_controller="p1", creature=bear) is False

    # First batch (3 counters at once) on bear -> triggers once
    s1 = record_danny_pink_counter_event(
        danny_on_battlefield=True,
        danny_controller="p1",
        creature=bear,
        counters_added=3,
        turn_number=2,
        triggered_by_creature_turn={},
    )
    assert s1["triggered"] is True
    assert s1["cards_to_draw"] == 1

    # Second counter event on bear same turn -> does not trigger again
    s2 = record_danny_pink_counter_event(
        danny_on_battlefield=True,
        danny_controller="p1",
        creature=bear,
        counters_added=1,
        turn_number=2,
        triggered_by_creature_turn=s1["updated_turn_state"],
    )
    assert s2["triggered"] is False
    assert s2["cards_to_draw"] == 0

    # Different creature (Danny himself) same turn -> triggers independently
    s3 = record_danny_pink_counter_event(
        danny_on_battlefield=True,
        danny_controller="p1",
        creature=danny,
        counters_added=1,
        turn_number=2,
        triggered_by_creature_turn=s2["updated_turn_state"],
    )
    assert s3["triggered"] is True
    assert s3["cards_to_draw"] == 1

    # Next turn -> bear triggers again
    s4 = record_danny_pink_counter_event(
        danny_on_battlefield=True,
        danny_controller="p1",
        creature=bear,
        counters_added=1,
        turn_number=3,
        triggered_by_creature_turn=s3["updated_turn_state"],
    )
    assert s4["triggered"] is True
    assert s4["cards_to_draw"] == 1

    # Already-triggered ability still draws even after Danny Pink leaves
    assert resolve_danny_pink_draw_trigger(controller="p1") == {"controller": "p1", "cards_drawn": 1}


class TestP2B1W04Tests(unittest.TestCase):
    def test_wire_spec_loads_all_five_handlers(self) -> None:
        _case_test_wire_spec_loads_all_five_handlers()
    def test_cap_fragment_uses_specified_status_only(self) -> None:
        _case_test_cap_fragment_uses_specified_status_only()
    def test_compile_wire_spec_preserves_exact_siblings_and_fails_closed(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card_name=card_name):
                _case_test_compile_wire_spec_preserves_exact_siblings_and_fails_closed(card_db(), capability_registry(), card_name)
    def test_vault_12_chapter_2_counts_only_active_players_rad_and_replays(self) -> None:
        _case_test_vault_12_chapter_2_counts_only_active_players_rad_and_replays()
    def test_vault_12_chapter_3_zombie_or_mutant_gets_only_two_counters(self) -> None:
        _case_test_vault_12_chapter_3_zombie_or_mutant_gets_only_two_counters()
    def test_vault_13_chapter_1_validation_and_source_left_ruling(self) -> None:
        _case_test_vault_13_chapter_1_validation_and_source_left_ruling()
    def test_vault_13_chapter_3_owner_bottom_order_and_short_pool(self) -> None:
        _case_test_vault_13_chapter_3_owner_bottom_order_and_short_pool()
    def test_watchful_radstag_trigger_and_copiable_values_lki(self) -> None:
        _case_test_watchful_radstag_trigger_and_copiable_values_lki()
    def test_showdown_multi_chapter_and_delayed_trigger_stacking_and_expiry(self) -> None:
        _case_test_showdown_multi_chapter_and_delayed_trigger_stacking_and_expiry()
    def test_danny_pink_per_creature_per_turn_and_post_trigger_departure(self) -> None:
        _case_test_danny_pink_per_creature_per_turn_and_post_trigger_departure()
