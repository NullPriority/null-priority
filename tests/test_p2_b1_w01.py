"""Tests for P2 Batch 1 worker ``p2-w01`` (bundle ``p2-b1-07``)."""

from __future__ import annotations

import unittest

import pytest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_b1_w01 import (
    FAMILY_CARDS,
    can_activate_granted_scavenge,
    can_cast_or_play_from_surveilled_graveyard,
    can_feather_trigger,
    can_pay_ruthless_radrat_squad,
    erdwal_illuminator_triggers,
    pay_ruthless_radrat_squad,
    resolve_erdwal_illuminator_trigger,
    resolve_eye_of_duskmantle_cast_cost,
    resolve_feather_copy_trigger,
    resolve_granted_scavenge,
    resolve_ruthless_radrat_squad_etb,
    resolve_vexing_radgull_trigger,
    vexing_radgull_triggers,
)
from tests.common import resolve_pinned_card_db


def card_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


def capability_registry():
    return load_default_capability_registry()


# ---------------------------------------------------------------------------
# Compiler wire-spec verification (fail-closed, no faked exact/lowerable)
# ---------------------------------------------------------------------------


EXPECTED_TEMPLATES = {
    "Ruthless Radrat": ("paid-entry-copy-cost-v1", 0, 3, (2,), True),
    "Vexing Radgull": ("p2-b1-w01-vexing-radgull-rad-or-proliferate-v1", 1, 2, (0,), True),
    "Young Deathclaws": ("p2-b1-w01-young-deathclaws-grant-scavenge-v1", 1, 2, (0,), False),
    "Erdwal Illuminator": ("p2-b1-w01-erdwal-illuminator-investigate-v1", 1, 2, (0,), True),
    "Eye of Duskmantle": ("p2-b1-w01-eye-of-duskmantle-surveil-gy-v1", 1, 2, (0,), False),
    "Feather, Radiant Arbiter": ("p2-b1-w01-feather-radiant-arbiter-copy-v1", 1, 2, (0,), False),
}


def _case_test_wire_spec_loads_all_six_handlers() -> None:
    expected = {name.casefold() for name in FAMILY_CARDS}
    handlers = [
        h for h in load_p2_wire_spec_handlers() if any(fn.casefold() in expected for fn in h.face_names)
    ]
    assert len(handlers) == 6
    found = {fn.casefold() for h in handlers for fn in h.face_names}
    assert found == expected


def _case_test_compile_wire_spec_matches_and_fails_closed(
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

    expected_tpl, target_idx, expected_count, exact_indices, expected_lowerable = EXPECTED_TEMPLATES[card_name]
    assert len(nodes) == expected_count

    for sibling_idx in exact_indices:
        assert nodes[sibling_idx]["exact"] is True
        assert nodes[sibling_idx]["template_id"] == "printed-keyword-list-v1"

    target = nodes[target_idx]
    assert target["template_id"] == expected_tpl
    if target["exact"] is False:
        assert target["lowerable"] is expected_lowerable
        assert len(target["residual_ids"]) >= 1
    else:
        assert target["residual_ids"] == []
    # Always verify fail-closed when capability_registry is omitted.
    ir_none = compile_oracle_card(rec, capability_registry=None, capability_profile="commander_review")
    target_none = ir_none.to_dict()["faces"][0]["nodes"][target_idx]
    assert target_none["exact"] is False
    assert len(target_none["residual_ids"]) >= 1


# ---------------------------------------------------------------------------
# 1. Ruthless Radrat (Squad—Exile four cards from your graveyard)
# ---------------------------------------------------------------------------


def _case_test_ruthless_radrat_squad_positive_and_replay() -> None:
    gy = [{"id": f"c{i}"} for i in range(9)]
    assert can_pay_ruthless_radrat_squad(gy, times=0) is True
    assert can_pay_ruthless_radrat_squad(gy, times=2) is True
    assert can_pay_ruthless_radrat_squad(gy, times=3) is False

    pay1 = pay_ruthless_radrat_squad(gy, times=2, chosen_ids=[f"c{i}" for i in range(8)])
    pay2 = pay_ruthless_radrat_squad(gy, times=2, chosen_ids=[f"c{i}" for i in range(8)])
    assert pay1["atomic_during_cast"] is True
    assert len(pay1["exiled_cards"]) == 8
    assert len(pay1["remaining_graveyard"]) == 1
    assert pay1["replay_hash"] == pay2["replay_hash"]

    etb = resolve_ruthless_radrat_squad_etb(
        times_paid=2,
        controller="p1",
        source_left_battlefield=True,
    )
    assert etb["triggered"] is True
    assert len(etb["tokens_created"]) == 2
    assert etb["simultaneous_entry"] is True
    assert etb["were_cast"] is False
    assert all(tok["is_token"] and tok["is_copy"] and not tok["was_cast"] for tok in etb["tokens_created"])


def _case_test_ruthless_radrat_squad_negative_rulings() -> None:
    gy = [{"id": f"c{i}"} for i in range(4)]
    with pytest.raises(ValueError):
        pay_ruthless_radrat_squad(gy, times=1, chosen_ids=["c0", "c0", "c1", "c2"])
    with pytest.raises(ValueError):
        pay_ruthless_radrat_squad(gy, times=2, chosen_ids=["c0", "c1", "c2", "c3"])

    # Countered spell does not trigger squad.
    countered = resolve_ruthless_radrat_squad_etb(
        times_paid=1, spell_countered=True, controller="p1"
    )
    assert countered["triggered"] is False
    assert countered["tokens_created"] == ()

    # Losing squad on battlefield prevents trigger even if paid.
    lost_kw = resolve_ruthless_radrat_squad_etb(
        times_paid=1, had_squad_on_battlefield=False, controller="p1"
    )
    assert lost_kw["triggered"] is False
    assert lost_kw["tokens_created"] == ()


# ---------------------------------------------------------------------------
# 2. Vexing Radgull (combat damage -> 2 rad or proliferate)
# ---------------------------------------------------------------------------


def _case_test_vexing_radgull_add_rad_and_proliferate() -> None:
    assert vexing_radgull_triggers(
        {"source_id": "rg1", "combat": True, "target_kind": "player", "amount": 1}, "rg1"
    )
    assert not vexing_radgull_triggers(
        {"source_id": "rg1", "combat": False, "target_kind": "player", "amount": 1}, "rg1"
    )
    assert not vexing_radgull_triggers(
        {"source_id": "rg1", "combat": True, "target_kind": "creature", "amount": 1}, "rg1"
    )

    first_hit = resolve_vexing_radgull_trigger(
        damaged_player="p2",
        player_counters={"p2": {}},
    )
    assert first_hit["branch"] == "add_rad"
    assert first_hit["player_counters"]["p2"]["rad"] == 2

    second_hit = resolve_vexing_radgull_trigger(
        damaged_player="p2",
        player_counters={"p2": {"rad": 2, "poison": 1}},
        permanent_counters={"perm1": {"+1/+1": 3}},
        chosen_players=("p2", "p2"),
        chosen_permanents=("perm1",),
    )
    assert second_hit["branch"] == "proliferate"
    assert second_hit["player_counters"]["p2"] == {"rad": 3, "poison": 2}
    assert second_hit["permanent_counters"]["perm1"] == {"+1/+1": 4}

    # Proliferate allows choosing zero targets.
    zero_choice = resolve_vexing_radgull_trigger(
        damaged_player="p2",
        player_counters={"p2": {"rad": 1}},
    )
    assert zero_choice["branch"] == "proliferate"
    assert zero_choice["player_counters"]["p2"]["rad"] == 1


# ---------------------------------------------------------------------------
# 3. Young Deathclaws (grant scavenge to creature cards in graveyard)
# ---------------------------------------------------------------------------


def _case_test_young_deathclaws_scavenge_rulings() -> None:
    hydra = {"id": "h1", "type_line": "Creature — Hydra", "mana_cost": "{X}{G}{G}", "power": 3}
    res = resolve_granted_scavenge(
        hydra,
        target_id="t1",
        young_deathclaws_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        is_sorcery_timing=True,
        target_is_creature_on_battlefield=True,
    )
    assert res["exile_as_cost"] is True
    assert res["scavenge_mana_cost"] == "{X}{G}{G}"
    assert res["x_forced_zero"] is True
    assert res["mana_value_x_zero"] == 2
    assert res["plus_one_counters"] == 3

    # Negative: Young Deathclaws not on battlefield / instant speed / opponent GY / noncreature.
    assert not can_activate_granted_scavenge(
        hydra,
        young_deathclaws_on_battlefield=False,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        is_sorcery_timing=True,
        target_is_creature_on_battlefield=True,
    )
    assert not can_activate_granted_scavenge(
        hydra,
        young_deathclaws_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        is_sorcery_timing=False,
        target_is_creature_on_battlefield=True,
    )
    assert not can_activate_granted_scavenge(
        {"id": "s1", "type_line": "Sorcery", "mana_cost": "{B}"},
        young_deathclaws_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        is_sorcery_timing=True,
        target_is_creature_on_battlefield=True,
    )


# ---------------------------------------------------------------------------
# 4. Erdwal Illuminator (first investigate each turn -> investigate again)
# ---------------------------------------------------------------------------


def _case_test_erdwal_illuminator_once_per_turn() -> None:
    ev = {"kind": "investigate", "player": "p1"}
    assert erdwal_illuminator_triggers(
        ev, controller="p1", investigated_count_this_turn_before=0, already_triggered_this_turn=False
    )
    res = resolve_erdwal_illuminator_trigger(controller="p1", clue_token_count=1)
    assert res["additional_investigate"] == 1
    assert res["clue_token_count_after"] == 2

    # Second investigate (including the additional one) must not re-trigger.
    assert not erdwal_illuminator_triggers(
        ev, controller="p1", investigated_count_this_turn_before=1, already_triggered_this_turn=True
    )
    # Opponent investigating does not trigger.
    assert not erdwal_illuminator_triggers(
        {"kind": "investigate", "player": "p2"},
        controller="p1",
        investigated_count_this_turn_before=0,
        already_triggered_this_turn=False,
    )


# ---------------------------------------------------------------------------
# 5. Eye of Duskmantle (play/cast surveilled graveyard cards, pay life = MV)
# ---------------------------------------------------------------------------


def _case_test_eye_of_duskmantle_surveilled_gy_and_life_cost() -> None:
    land = {"id": "l1", "type_line": "Land", "mana_cost": ""}
    spell = {"id": "sp1", "type_line": "Sorcery", "mana_cost": "{X}{2}{B}"}

    assert can_cast_or_play_from_surveilled_graveyard(
        land,
        eye_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        surveilled_into_gy_this_turn_ids={"l1", "sp1"},
        turn_number=4,
        card_surveilled_turn=4,
        land_plays_remaining=1,
    )
    # No land plays remaining blocks playing the land.
    assert not can_cast_or_play_from_surveilled_graveyard(
        land,
        eye_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        surveilled_into_gy_this_turn_ids={"l1"},
        turn_number=4,
        card_surveilled_turn=4,
        land_plays_remaining=0,
    )
    # Card surveilled on a previous turn is not eligible.
    assert not can_cast_or_play_from_surveilled_graveyard(
        spell,
        eye_on_battlefield=True,
        zone="graveyard",
        controller="p1",
        card_owner="p1",
        surveilled_into_gy_this_turn_ids={"sp1"},
        turn_number=4,
        card_surveilled_turn=3,
    )

    cost = resolve_eye_of_duskmantle_cast_cost(spell, life_total=10, additional_costs=("kicker",))
    assert cost["life_paid"] == 3
    assert cost["life_after"] == 7
    assert cost["x_forced_zero"] is True
    assert cost["additional_costs"] == ("kicker",)

    with pytest.raises(ValueError):
        resolve_eye_of_duskmantle_cast_cost(spell, life_total=10, chosen_alternative_cost="flashback")
    with pytest.raises(ValueError):
        resolve_eye_of_duskmantle_cast_cost(spell, life_total=2)


# ---------------------------------------------------------------------------
# 6. Feather, Radiant Arbiter (noncreature targeting only Feather -> copy)
# ---------------------------------------------------------------------------


def _case_test_feather_radiant_arbiter_trigger_and_copies() -> None:
    aura = {
        "id": "a1",
        "type_line": "Enchantment — Aura",
        "modes": ("mode_a",),
        "x_value": 2,
    }
    creature_spell = {"id": "cr1", "type_line": "Creature — Elf"}

    # Positive: single target Feather, or multiple targets all Feather.
    assert can_feather_trigger(
        aura, caster="p1", feather_controller="p1", feather_id="f1", target_ids=("f1",)
    )
    assert can_feather_trigger(
        aura, caster="p1", feather_controller="p1", feather_id="f1", target_ids=("f1", "f1")
    )
    # Negative: copy, creature spell, untargeted, or extra target.
    assert not can_feather_trigger(
        aura, caster="p1", feather_controller="p1", feather_id="f1", target_ids=("f1",), is_copy=True
    )
    assert not can_feather_trigger(
        creature_spell, caster="p1", feather_controller="p1", feather_id="f1", target_ids=("f1",)
    )
    assert not can_feather_trigger(
        aura, caster="p1", feather_controller="p1", feather_id="f1", target_ids=("f1", "c2")
    )
    assert not can_feather_trigger(
        aura, caster="p1", feather_controller="p1", feather_id="f1", target_ids=()
    )

    res = resolve_feather_copy_trigger(
        aura,
        feather_id="f1",
        controller="p1",
        chosen_creatures=("c2", "c3"),
        legal_target_ids={"c2", "c3", "c4"},
        generic_mana_available=5,
        seats=("p1", "p2", "p3"),
        active_seat="p1",
    )
    assert res["copy_count"] == 2
    assert res["mana_paid"] == 4
    assert res["generic_mana_remaining"] == 1
    assert res["original_resolves_last"] is True
    assert all(c["is_copy"] and not c["was_cast"] for c in res["copies"])
    assert all(c["becomes_token_on_resolve"] and not c["counts_as_token_created"] for c in res["copies"])
    assert [c["targets"] for c in res["copies"]] == [("c2",), ("c3",)]

    with pytest.raises(ValueError):
        resolve_feather_copy_trigger(
            aura,
            feather_id="f1",
            controller="p1",
            chosen_creatures=("f1",),
            legal_target_ids={"f1", "c2"},
            generic_mana_available=2,
        )
    with pytest.raises(ValueError):
        resolve_feather_copy_trigger(
            aura,
            feather_id="f1",
            controller="p1",
            chosen_creatures=("c2", "c3"),
            legal_target_ids={"c2", "c3"},
            generic_mana_available=3,
        )


class TestP2B1W01Tests(unittest.TestCase):
    def test_wire_spec_loads_all_six_handlers(self) -> None:
        _case_test_wire_spec_loads_all_six_handlers()
    def test_compile_wire_spec_matches_and_fails_closed(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card_name=card_name):
                _case_test_compile_wire_spec_matches_and_fails_closed(card_db(), capability_registry(), card_name)
    def test_ruthless_radrat_squad_positive_and_replay(self) -> None:
        _case_test_ruthless_radrat_squad_positive_and_replay()
    def test_ruthless_radrat_squad_negative_rulings(self) -> None:
        _case_test_ruthless_radrat_squad_negative_rulings()
    def test_vexing_radgull_add_rad_and_proliferate(self) -> None:
        _case_test_vexing_radgull_add_rad_and_proliferate()
    def test_young_deathclaws_scavenge_rulings(self) -> None:
        _case_test_young_deathclaws_scavenge_rulings()
    def test_erdwal_illuminator_once_per_turn(self) -> None:
        _case_test_erdwal_illuminator_once_per_turn()
    def test_eye_of_duskmantle_surveilled_gy_and_life_cost(self) -> None:
        _case_test_eye_of_duskmantle_surveilled_gy_and_life_cost()
    def test_feather_radiant_arbiter_trigger_and_copies(self) -> None:
        _case_test_feather_radiant_arbiter_trigger_and_copies()
