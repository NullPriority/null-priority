from __future__ import annotations

"""Isolated typed-helper and DB-verified tests for Share the Spoils (#73) and Fblthp, Lost on the Range (#108)."""

from dataclasses import dataclass, field
import os
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import FixedCastLifecycleKind
from quorune.linked_ability_exile_state import card_has_current_exile_link
from quorune.mana_restrictions import spell_mana_spend_context
from quorune.rules.fblthp_lost_on_the_range import (
    FBLTHP_CAPABILITY,
    FBLTHP_ORACLE_ID,
    FBLTHP_PLOT_AUTHORITY_PREFIX,
    can_look_at_top_of_library,
    fblthp_hook_spec,
    fblthp_plot_cost_requirements,
    fblthp_top_plot_origin,
    fblthp_top_plot_spec,
    find_active_fblthp_sources,
    is_top_nonland_library_card,
)
from quorune.rules.share_the_spoils import (
    SHARE_THE_SPOILS_ABILITY_PAIR,
    SHARE_THE_SPOILS_CAPABILITY,
    SHARE_THE_SPOILS_ORACLE_ID,
    exile_top_of_each_players_library,
    exile_top_of_player_library,
    find_active_share_the_spoils_sources,
    has_share_the_spoils_play_permission,
    share_the_spoils_hook_spec,
    share_the_spoils_play_grants,
    share_the_spoils_spend_context,
)
from common import resolve_pinned_card_db


PINNED_DB = resolve_pinned_card_db()


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    logical_object_id: str
    owner: str
    controller: str
    zone: str
    oracle_id: str = ""
    type_line: str = "Creature — Goblin"
    mana_cost: str = "{1}{R}"
    face_down: bool = False
    phased_out: bool = False
    is_card_object: bool = True
    is_token: bool = False
    is_spell_copy: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakePlayer:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(default_factory=lambda: {
        "battlefield": [],
        "library": [],
        "exile": [],
        "hand": [],
        "graveyard": [],
    })


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer]
    cards: dict[str, _FakeCard]
    active_player: str = "p1"
    turn_sequence: int = 3


class _FakeZoneOwnerHost:
    def __init__(self, state: _FakeState) -> None:
        self.state = state

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {"type_line": card.type_line, "mana_cost": card.mana_cost}

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        primary = type_line.split("—", 1)[0].split("-", 1)[0].casefold()
        types = set(primary.split())
        return types, set(), set()

    def card_record(self, card: _FakeCard) -> None:
        return None


def _make_state_two_players() -> tuple[_FakeZoneOwnerHost, _FakeCard, _FakeCard, _FakeCard]:
    p1 = _FakePlayer("p1")
    p2 = _FakePlayer("p2")
    cards: dict[str, _FakeCard] = {}

    spoils = _FakeCard(
        object_id="obj-spoils",
        ref="c-spoils",
        logical_object_id="log-spoils",
        owner="p1",
        controller="p1",
        zone="battlefield",
        oracle_id=SHARE_THE_SPOILS_ORACLE_ID,
        type_line="Enchantment",
        mana_cost="{1}{R}",
        annotations={"semantic_capabilities": (SHARE_THE_SPOILS_CAPABILITY,)},
    )
    p1_top = _FakeCard(
        object_id="obj-p1-top",
        ref="c-p1-top",
        logical_object_id="log-p1-top",
        owner="p1",
        controller="p1",
        zone="library",
        type_line="Instant",
        mana_cost="{U}",
    )
    p2_top = _FakeCard(
        object_id="obj-p2-top",
        ref="c-p2-top",
        logical_object_id="log-p2-top",
        owner="p2",
        controller="p2",
        zone="library",
        type_line="Land — Mountain",
        mana_cost="",
    )
    for c in (spoils, p1_top, p2_top):
        cards[c.object_id] = c
    p1.zones["battlefield"].append(spoils.object_id)
    p1.zones["library"].append(p1_top.object_id)
    p2.zones["library"].append(p2_top.object_id)

    host = _FakeZoneOwnerHost(_FakeState(players={"p1": p1, "p2": p2}, cards=cards))
    return host, spoils, p1_top, p2_top


class _FakeMoveOwner:
    def __init__(self, host: _FakeZoneOwnerHost) -> None:
        self.host = host

    def move_cards_simultaneously(self, changes: list[tuple[str, str]], *, reason: str = "") -> list[_FakeCard]:
        moved: list[_FakeCard] = []
        for oid, dest in changes:
            card = self.host.state.cards[oid]
            src_zone = self.host.state.players[card.owner].zones[card.zone]
            if oid in src_zone:
                src_zone.remove(oid)
            card.zone = dest
            card.logical_object_id = f"{card.logical_object_id}:{dest}"
            self.host.state.players[card.owner].zones[dest].append(oid)
            moved.append(card)
        return moved


class TestP1W2ShareTheSpoilsAndFblthp(unittest.TestCase):
    def test_p1_w2_spoils_finds_active_battlefield_sources_and_skips_phased_out(self) -> None:
        host, spoils, _, _ = _make_state_two_players()
        sources = find_active_share_the_spoils_sources(host)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].source_object_id, spoils.object_id)

        spoils.phased_out = True
        self.assertEqual(find_active_share_the_spoils_sources(host), ())

    def test_p1_w2_spoils_exiles_top_of_each_in_game_player_library_and_links(self) -> None:
        from unittest.mock import patch

        host, _, p1_top, p2_top = _make_state_two_players()
        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            exiled = exile_top_of_each_players_library(host, source=source)

        self.assertEqual({c.object_id for c in exiled}, {p1_top.object_id, p2_top.object_id})
        self.assertEqual(p1_top.zone, "exile")
        self.assertEqual(p2_top.zone, "exile")
        self.assertTrue(
            card_has_current_exile_link(
                p1_top,
                source_incarnation=source.source_logical_object_id,
                ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
            )
        )
        self.assertTrue(
            card_has_current_exile_link(
                p2_top,
                source_incarnation=source.source_logical_object_id,
                ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
            )
        )

    def test_p1_w2_spoils_skips_eliminated_player_and_empty_library(self) -> None:
        from unittest.mock import patch

        host, _, p1_top, _ = _make_state_two_players()
        host.state.players["p2"].in_game = False
        host.state.players["p1"].zones["library"].clear()
        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            exiled = exile_top_of_each_players_library(host, source=source)
        self.assertEqual(exiled, ())
        self.assertEqual(p1_top.zone, "library")

    def test_p1_w2_spoils_grants_play_only_on_active_players_turn(self) -> None:
        from unittest.mock import patch

        host, _, p1_top, p2_top = _make_state_two_players()
        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            exile_top_of_each_players_library(host, source=source)

        host.state.active_player = "p1"
        self.assertTrue(has_share_the_spoils_play_permission(host, "p1", p2_top))
        self.assertFalse(has_share_the_spoils_play_permission(host, "p2", p1_top))
        grants = share_the_spoils_play_grants(host, "p1", p2_top)
        self.assertEqual(len(grants), 1)
        self.assertTrue(grants[0].color_only_mana_waiver)

        host.state.active_player = "p2"
        self.assertTrue(has_share_the_spoils_play_permission(host, "p2", p1_top))
        self.assertFalse(has_share_the_spoils_play_permission(host, "p1", p2_top))

    def test_p1_w2_spoils_refill_exiles_single_players_top_card_and_links(self) -> None:
        from unittest.mock import patch

        host, _, _, p2_top = _make_state_two_players()
        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            refilled = exile_top_of_player_library(host, source=source, seat="p2")

        self.assertIs(refilled, p2_top)
        self.assertEqual(p2_top.zone, "exile")
        self.assertTrue(
            card_has_current_exile_link(
                p2_top,
                source_incarnation=source.source_logical_object_id,
                ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
            )
        )

    def test_p1_w2_spoils_spend_context_applies_color_only_waiver(self) -> None:
        from unittest.mock import patch

        host, _, p1_top, _ = _make_state_two_players()
        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            exile_top_of_each_players_library(host, source=source)

        base_ctx = spell_mana_spend_context("Instant")
        host.state.active_player = "p1"
        updated = share_the_spoils_spend_context(host, "p1", p1_top, base_ctx)
        self.assertIn(";exile-play-color-caster=", updated)

        # Inactive seat receives unchanged spend context.
        unchanged = share_the_spoils_spend_context(host, "p2", p1_top, base_ctx)
        self.assertEqual(unchanged, base_ctx)

    def test_p1_w2_spoils_rejects_unlinked_or_face_down_exiled_card(self) -> None:
        from unittest.mock import patch

        host, _, p1_top, _ = _make_state_two_players()
        unlinked = _FakeCard(
            object_id="obj-unlinked",
            ref="c-unlinked",
            logical_object_id="log-unlinked",
            owner="p1",
            controller="p1",
            zone="exile",
        )
        host.state.cards[unlinked.object_id] = unlinked
        host.state.players["p1"].zones["exile"].append(unlinked.object_id)
        self.assertFalse(has_share_the_spoils_play_permission(host, "p1", unlinked))

        source = find_active_share_the_spoils_sources(host)[0]
        with patch("quorune.rules.share_the_spoils.ZoneTransitionOwner", _FakeMoveOwner):
            exile_top_of_each_players_library(host, source=source)
        p1_top.face_down = True
        self.assertFalse(has_share_the_spoils_play_permission(host, "p1", p1_top))

    def test_p1_w2_spoils_hook_spec_documents_required_files(self) -> None:
        hooks = share_the_spoils_hook_spec()
        self.assertIn("quorune/rules/zone_action_permissions.py", hooks)
        self.assertIn("quorune/rules/casting/spell_mana_payments.py", hooks)
        self.assertIn("quorune/rules/casting/commit.py", hooks)
        self.assertIn("quorune/permissions.py", hooks)

    def test_p1_w2_spoils_live_db_oracle_id_matches_constant(self) -> None:
        db = CardDatabase(PINNED_DB)
        rec = db.lookup("Share the Spoils", fuzzy=False)
        self.assertEqual(rec.oracle_id, SHARE_THE_SPOILS_ORACLE_ID)

    def _make_fblthp_host(self) -> tuple[_FakeZoneOwnerHost, _FakeCard, _FakeCard, _FakeCard, _FakeCard]:
        p1 = _FakePlayer("p1")
        p2 = _FakePlayer("p2")
        fblthp = _FakeCard(
            object_id="obj-fblthp",
            ref="c-fblthp",
            logical_object_id="log-fblthp",
            owner="p1",
            controller="p1",
            zone="battlefield",
            oracle_id=FBLTHP_ORACLE_ID,
            type_line="Legendary Creature — Homunculus",
            mana_cost="{1}{U}{U}",
            annotations={"semantic_capabilities": (FBLTHP_CAPABILITY,)},
        )
        lower_card = _FakeCard(
            object_id="obj-lower",
            ref="c-lower",
            logical_object_id="log-lower",
            owner="p1",
            controller="p1",
            zone="library",
            type_line="Sorcery",
            mana_cost="{1}{U}",
        )
        top_spell = _FakeCard(
            object_id="obj-top-spell",
            ref="c-top-spell",
            logical_object_id="log-top-spell",
            owner="p1",
            controller="p1",
            zone="library",
            type_line="Creature — Wizard",
            mana_cost="{2}{U}",
        )
        opp_top = _FakeCard(
            object_id="obj-opp-top",
            ref="c-opp-top",
            logical_object_id="log-opp-top",
            owner="p2",
            controller="p2",
            zone="library",
            type_line="Instant",
            mana_cost="{R}",
        )
        cards = {c.object_id: c for c in (fblthp, lower_card, top_spell, opp_top)}
        p1.zones["battlefield"].append(fblthp.object_id)
        p1.zones["library"].extend([lower_card.object_id, top_spell.object_id])
        p2.zones["library"].append(opp_top.object_id)
        host = _FakeZoneOwnerHost(_FakeState(players={"p1": p1, "p2": p2}, cards=cards))
        return host, fblthp, lower_card, top_spell, opp_top

    def test_p1_w2_fblthp_look_at_top_requires_active_controlled_source(self) -> None:
        host, fblthp, _, _, _ = self._make_fblthp_host()
        self.assertTrue(can_look_at_top_of_library(host, "p1"))
        self.assertFalse(can_look_at_top_of_library(host, "p2"))
        fblthp.phased_out = True
        self.assertFalse(can_look_at_top_of_library(host, "p1"))

    def test_p1_w2_fblthp_top_nonland_gets_plot_origin_with_mana_cost_spec(self) -> None:
        host, fblthp, _, top_spell, _ = self._make_fblthp_host()
        self.assertTrue(is_top_nonland_library_card(host, "p1", top_spell))
        origin = fblthp_top_plot_origin(host, "p1", top_spell)
        self.assertIsNotNone(origin)
        assert origin is not None
        self.assertEqual(origin.actor, "p1")
        self.assertEqual(origin.zone, "library")
        self.assertEqual(origin.authority, f"{FBLTHP_PLOT_AUTHORITY_PREFIX}{fblthp.logical_object_id}")

        reqs = fblthp_plot_cost_requirements(host, "p1", top_spell)
        self.assertIsNotNone(reqs)
        assert reqs is not None
        self.assertEqual(reqs["GENERIC"], 2)
        self.assertEqual(reqs["U"], 1)

        spec = fblthp_top_plot_spec(host, "p1", top_spell)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIs(spec.kind, FixedCastLifecycleKind.PLOT)
        self.assertEqual(spec.cost_text, "{2}{U}")

    def test_p1_w2_fblthp_rejects_land_on_top_of_library(self) -> None:
        host, _, _, top_spell, _ = self._make_fblthp_host()
        top_spell.type_line = "Basic Land — Island"
        top_spell.mana_cost = ""
        self.assertFalse(is_top_nonland_library_card(host, "p1", top_spell))
        self.assertIsNone(fblthp_top_plot_origin(host, "p1", top_spell))
        self.assertIsNone(fblthp_top_plot_spec(host, "p1", top_spell))

    def test_p1_w2_fblthp_rejects_non_top_library_card(self) -> None:
        host, _, lower_card, _, _ = self._make_fblthp_host()
        self.assertFalse(is_top_nonland_library_card(host, "p1", lower_card))
        self.assertIsNone(fblthp_top_plot_origin(host, "p1", lower_card))

    def test_p1_w2_fblthp_rejects_opponents_library_card(self) -> None:
        host, _, _, _, opp_top = self._make_fblthp_host()
        self.assertFalse(is_top_nonland_library_card(host, "p1", opp_top))
        self.assertIsNone(fblthp_top_plot_origin(host, "p1", opp_top))

    def test_p1_w2_fblthp_rejects_card_without_mana_cost(self) -> None:
        host, _, _, top_spell, _ = self._make_fblthp_host()
        top_spell.mana_cost = ""
        self.assertIsNone(fblthp_plot_cost_requirements(host, "p1", top_spell))
        self.assertIsNone(fblthp_top_plot_spec(host, "p1", top_spell))

    def test_p1_w2_fblthp_phased_out_or_absent_denies_plot_and_visibility(self) -> None:
        host, fblthp, _, top_spell, _ = self._make_fblthp_host()
        self.assertEqual(len(find_active_fblthp_sources(host, "p1")), 1)
        fblthp.phased_out = True
        self.assertEqual(find_active_fblthp_sources(host, "p1"), ())
        self.assertIsNone(fblthp_top_plot_origin(host, "p1", top_spell))

    def test_p1_w2_fblthp_hook_spec_documents_required_files(self) -> None:
        hooks = fblthp_hook_spec()
        self.assertIn("quorune/rules/staged_cast_lifecycles.py", hooks)
        self.assertIn("quorune/compiled_cast_lifecycles.py", hooks)
        self.assertIn("quorune/semantic_runtime/action_permissions.py", hooks)
        self.assertIn("quorune/permissions.py", hooks)
        self.assertIn("quorune/rules/casting/commit.py", hooks)

    def test_p1_w2_fblthp_live_db_oracle_id_matches_constant(self) -> None:
        db = CardDatabase(PINNED_DB)
        rec = db.lookup("Fblthp, Lost on the Range", fuzzy=False)
        self.assertEqual(rec.oracle_id, FBLTHP_ORACLE_ID)


if __name__ == "__main__":
    unittest.main()
