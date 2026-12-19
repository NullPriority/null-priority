from __future__ import annotations

"""Tests for isolated P2 shared-mechanic family ``p2-aura-flick``.

Covers:
- Flickerform
- Shifting Shadow
- Songbirds' Blessing
- Rite of the Raging Storm (#198)
- Mimic Vat (#200)

Includes positive, negative, ruling edge-case, multiplayer/privacy, and
deterministic replay-hash assertions.
"""

from dataclasses import dataclass, field
import os
import sqlite3
from typing import Any
import unittest

from quorune.rules.p2_aura_flicker import (
    FLICKERFORM_NAME,
    FLICKERFORM_ORACLE_ID,
    LIGHTNING_RAGER_TOKEN_NAME,
    MIMIC_VAT_NAME,
    MIMIC_VAT_ORACLE_ID,
    P2_AURA_FLICKER_ORACLE_IDS,
    RITE_OF_THE_RAGING_STORM_NAME,
    RITE_OF_THE_RAGING_STORM_ORACLE_ID,
    SHIFTING_SHADOW_NAME,
    SHIFTING_SHADOW_ORACLE_ID,
    SONGBIRDS_BLESSING_NAME,
    SONGBIRDS_BLESSING_ORACLE_ID,
    activate_flickerform,
    can_attack_defender_under_rite,
    compute_p2_aura_flicker_replay_digest,
    create_lightning_rager_token,
    p2_aura_flicker_hook_spec,
    public_view_for_seat,
    resolve_flickerform_delayed_return,
    resolve_mimic_vat_activate,
    resolve_mimic_vat_delayed_exile,
    resolve_mimic_vat_imprint,
    resolve_rite_end_step_sacrifices,
    resolve_shifting_shadow_upkeep,
    resolve_songbirds_blessing_attack,
    shifting_shadow_granted_keywords,
)


PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


@dataclass
class _Card:
    object_id: str
    ref: str
    logical_object_id: str
    owner: str
    controller: str
    zone: str
    oracle_id: str = ""
    name: str = ""
    type_line: str = "Creature — Human"
    mana_cost: str = "{1}{W}"
    oracle_text: str = ""
    power: int | None = 2
    toughness: int | None = 2
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    phased_out: bool = False
    is_token: bool = False
    is_card_object: bool = True
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Player:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "battlefield": [],
            "library": [],
            "exile": [],
            "hand": [],
            "graveyard": [],
        }
    )


@dataclass
class _State:
    players: dict[str, _Player]
    cards: dict[str, _Card]
    active_player: str = "p1"
    turn_sequence: int = 1
    phase: str = "main1"
    step: str = "main"
    token_sequence: int = 0


class _Host:
    def __init__(self, state: _State) -> None:
        self.state = state

    def _effective_card_data(self, card: _Card) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_cost": card.mana_cost,
            "colors": card.colors,
        }

    def card_record(self, card: _Card) -> None:
        return None


def _make_host(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> _Host:
    players = {s: _Player(s) for s in seats}
    return _Host(_State(players=players, cards={}))


def _add_card(host: _Host, card: _Card, *, zone_owner: str | None = None) -> _Card:
    host.state.cards[card.object_id] = card
    if card.zone != "ceased":
        seat = zone_owner or (card.controller if card.zone == "battlefield" else card.owner)
        host.state.players[seat].zones.setdefault(card.zone, []).append(card.object_id)
    return card


class TestP2AuraFlickerCatalog(unittest.TestCase):
    def test_all_five_cards_match_candidate287_db(self) -> None:
        if not os.path.exists(PINNED_DB):
            self.skipTest("candidate287 DB not present")
        conn = sqlite3.connect(PINNED_DB)
        try:
            for name, expected_oid in P2_AURA_FLICKER_ORACLE_IDS.items():
                row = conn.execute(
                    "SELECT oracle_id, name, type_line, oracle_text FROM cards WHERE name = ?",
                    (name,),
                ).fetchone()
                self.assertIsNotNone(row, f"Missing card in candidate287 DB: {name}")
                self.assertEqual(row[0], expected_oid, f"Oracle ID mismatch for {name}")
        finally:
            conn.close()

    def test_hook_spec_covers_all_five_cards(self) -> None:
        spec = p2_aura_flicker_hook_spec()
        self.assertEqual(set(spec.keys()), set(P2_AURA_FLICKER_ORACLE_IDS.keys()))


class TestFlickerform(unittest.TestCase):
    def _build_scenario(self, *, token_creature: bool = False) -> tuple[_Host, _Card, _Card, _Card, _Card]:
        host = _make_host(("p1", "p2", "p3"))
        creature = _add_card(
            host,
            _Card(
                object_id="obj-cr",
                ref="c-cr",
                logical_object_id="log-cr",
                owner="p2",
                controller="p1",
                zone="battlefield",
                name="Borrowed Bear",
                type_line="Creature — Bear",
                is_token=token_creature,
                is_card_object=not token_creature,
            ),
            zone_owner="p1",
        )
        flicker = _add_card(
            host,
            _Card(
                object_id="obj-ff",
                ref="c-ff",
                logical_object_id="log-ff",
                owner="p1",
                controller="p1",
                zone="battlefield",
                oracle_id=FLICKERFORM_ORACLE_ID,
                name=FLICKERFORM_NAME,
                type_line="Enchantment — Aura",
                mana_cost="{1}{W}",
                oracle_text="Enchant creature",
                colors=("W",),
                annotations={"attached_to": "obj-cr"},
            ),
            zone_owner="p1",
        )
        other_aura = _add_card(
            host,
            _Card(
                object_id="obj-aura",
                ref="c-aura",
                logical_object_id="log-aura",
                owner="p3",
                controller="p3",
                zone="battlefield",
                name="Pacifism",
                type_line="Enchantment — Aura",
                mana_cost="{1}{W}",
                oracle_text="Enchant creature",
                colors=("W",),
                annotations={"attached_to": "obj-cr"},
            ),
            zone_owner="p3",
        )
        equipment = _add_card(
            host,
            _Card(
                object_id="obj-eq",
                ref="c-eq",
                logical_object_id="log-eq",
                owner="p1",
                controller="p1",
                zone="battlefield",
                name="Bonesplitter",
                type_line="Artifact — Equipment",
                annotations={"attached_to": "obj-cr"},
            ),
            zone_owner="p1",
        )
        return host, creature, flicker, other_aura, equipment

    def test_flicker_and_return_under_owners_control_excludes_equipment(self) -> None:
        host, creature, flicker, other_aura, equipment = self._build_scenario()
        res = activate_flickerform(host, flicker)
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res.exiled_creature_id, creature.object_id)
        self.assertEqual(set(res.exiled_aura_ids), {flicker.object_id, other_aura.object_id})
        self.assertEqual(equipment.zone, "battlefield")  # Equipment NOT exiled

        ret = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertEqual(ret.returned_creature_id, creature.object_id)
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(creature.controller, "p2")  # Returns under OWNER's control!
        self.assertEqual(set(ret.returned_attached_aura_ids), {flicker.object_id, other_aura.object_id})
        self.assertEqual(flicker.controller, "p1")
        self.assertEqual(other_aura.controller, "p3")
        self.assertEqual(flicker.annotations["attached_to"], creature.object_id)
        self.assertEqual(other_aura.annotations["attached_to"], creature.object_id)

    def test_token_creature_leaves_all_auras_exiled(self) -> None:
        host, creature, flicker, other_aura, _ = self._build_scenario(token_creature=True)
        res = activate_flickerform(host, flicker)
        assert res is not None
        self.assertEqual(creature.zone, "ceased")
        ret = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertIsNone(ret.returned_creature_id)
        self.assertEqual(set(ret.remained_exiled_aura_ids), {flicker.object_id, other_aura.object_id})
        self.assertEqual(flicker.zone, "exile")
        self.assertEqual(other_aura.zone, "exile")

    def test_non_creature_returning_leaves_enchant_creature_auras_exiled(self) -> None:
        host, creature, flicker, other_aura, _ = self._build_scenario()
        res = activate_flickerform(host, flicker)
        assert res is not None
        creature.type_line = "Land — Forest"  # No longer a creature when returning
        ret = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertEqual(ret.returned_creature_id, creature.object_id)
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(set(ret.remained_exiled_aura_ids), {flicker.object_id, other_aura.object_id})
        self.assertEqual(flicker.zone, "exile")
        self.assertEqual(other_aura.zone, "exile")

    def test_bestow_aura_returns_unattached_as_creature(self) -> None:
        host, creature, flicker, other_aura, _ = self._build_scenario()
        other_aura.keywords = ("bestow",)
        other_aura.type_line = "Enchantment Creature — Spirit"
        res = activate_flickerform(host, flicker)
        assert res is not None
        ret = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertIn(other_aura.object_id, ret.returned_unattached_aura_ids)
        self.assertEqual(other_aura.zone, "battlefield")
        self.assertNotIn("attached_to", other_aura.annotations)

    def test_activated_during_end_step_waits_for_next_turn(self) -> None:
        host, creature, flicker, _, _ = self._build_scenario()
        host.state.phase = "ending"
        host.state.step = "end_step"
        res = activate_flickerform(host, flicker)
        assert res is not None
        # Same turn end step: does NOT return yet
        same_turn = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertIsNone(same_turn.returned_creature_id)
        # Following turn end step: returns
        host.state.turn_sequence += 1
        next_turn = resolve_flickerform_delayed_return(host, res.delayed_return)
        self.assertEqual(next_turn.returned_creature_id, creature.object_id)

    def test_p2_aura_flicker_1_replay_hash_deterministic(self) -> None:
        def run() -> str:
            host, _, flicker, _, _ = self._build_scenario()
            res = activate_flickerform(host, flicker)
            assert res is not None
            resolve_flickerform_delayed_return(host, res.delayed_return)
            return compute_p2_aura_flicker_replay_digest(host)

        self.assertEqual(run(), run())


class TestShiftingShadow(unittest.TestCase):
    def _build_scenario(
        self,
        *,
        indestructible: bool = False,
        target_prot_red: bool = False,
        include_creature: bool = True,
    ) -> tuple[_Host, _Card, _Card]:
        host = _make_host(("p1", "p2"))
        creature = _add_card(
            host,
            _Card(
                object_id="obj-p2-cr",
                ref="c-p2-cr",
                logical_object_id="log-p2-cr",
                owner="p2",
                controller="p2",
                zone="battlefield",
                name="Goblin Guide",
                type_line="Creature — Goblin",
                keywords=("indestructible",) if indestructible else (),
            ),
            zone_owner="p2",
        )
        shadow = _add_card(
            host,
            _Card(
                object_id="obj-ss",
                ref="c-ss",
                logical_object_id="log-ss",
                owner="p1",
                controller="p1",
                zone="battlefield",
                oracle_id=SHIFTING_SHADOW_ORACLE_ID,
                name=SHIFTING_SHADOW_NAME,
                type_line="Enchantment — Aura",
                mana_cost="{2}{R}",
                oracle_text="Enchant creature",
                colors=("R",),
                annotations={"attached_to": creature.object_id},
            ),
            zone_owner="p1",
        )
        # Library bottom -> top (library[-1] is top)
        if include_creature:
            _add_card(
                host,
                _Card(
                    object_id="obj-lib-cr",
                    ref="c-lib-cr",
                    logical_object_id="log-lib-cr",
                    owner="p2",
                    controller="p2",
                    zone="library",
                    name="Big Dragon",
                    type_line="Creature — Dragon",
                    keywords=("protection from red",) if target_prot_red else (),
                ),
                zone_owner="p2",
            )
        _add_card(
            host,
            _Card(
                object_id="obj-lib-l1",
                ref="c-lib-l1",
                logical_object_id="log-lib-l1",
                owner="p2",
                controller="p2",
                zone="library",
                name="Mountain",
                type_line="Basic Land — Mountain",
            ),
            zone_owner="p2",
        )
        _add_card(
            host,
            _Card(
                object_id="obj-lib-s1",
                ref="c-lib-s1",
                logical_object_id="log-lib-s1",
                owner="p2",
                controller="p2",
                zone="library",
                name="Lightning Bolt",
                type_line="Instant",
            ),
            zone_owner="p2",
        )
        return host, creature, shadow

    def test_grants_haste_and_replaces_creature_using_creature_controllers_library(self) -> None:
        host, creature, shadow = self._build_scenario()
        self.assertIn("haste", shifting_shadow_granted_keywords(host, creature))
        res = resolve_shifting_shadow_upkeep(
            host, shadow.object_id, shadow.logical_object_id, creature.object_id, "p2"
        )
        self.assertEqual(res.destroyed_creature_id, creature.object_id)
        self.assertEqual(creature.zone, "graveyard")
        self.assertEqual(res.put_onto_battlefield_id, "obj-lib-cr")
        self.assertTrue(res.attached_shifting_shadow)
        self.assertFalse(res.shifting_shadow_pending_sba_graveyard)
        self.assertEqual(shadow.annotations["attached_to"], "obj-lib-cr")
        self.assertEqual(len(res.bottomed_card_ids), 2)
        # Privacy check: library ordering is hidden from both seats
        v1 = public_view_for_seat(host, "p1")
        v2 = public_view_for_seat(host, "p2")
        self.assertEqual(v1["players"]["p2"]["library_count"], 2)
        self.assertEqual(v2["players"]["p2"]["library_count"], 2)
        self.assertNotIn("library", v1["players"]["p2"])

    def test_indestructible_creature_still_reveals_and_reattaches(self) -> None:
        host, creature, shadow = self._build_scenario(indestructible=True)
        res = resolve_shifting_shadow_upkeep(
            host, shadow.object_id, shadow.logical_object_id, creature.object_id, "p2"
        )
        self.assertIsNone(res.destroyed_creature_id)
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(res.put_onto_battlefield_id, "obj-lib-cr")
        self.assertTrue(res.attached_shifting_shadow)

    def test_protection_from_red_unattaches_and_flags_sba(self) -> None:
        host, creature, shadow = self._build_scenario(target_prot_red=True)
        res = resolve_shifting_shadow_upkeep(
            host, shadow.object_id, shadow.logical_object_id, creature.object_id, "p2"
        )
        self.assertEqual(res.put_onto_battlefield_id, "obj-lib-cr")
        self.assertFalse(res.attached_shifting_shadow)
        self.assertTrue(res.shifting_shadow_pending_sba_graveyard)
        self.assertNotIn("attached_to", shadow.annotations)

    def test_no_creature_in_library_randomizes_and_flags_sba(self) -> None:
        host, creature, shadow = self._build_scenario(include_creature=False)
        res = resolve_shifting_shadow_upkeep(
            host, shadow.object_id, shadow.logical_object_id, creature.object_id, "p2"
        )
        self.assertIsNone(res.put_onto_battlefield_id)
        self.assertTrue(res.shifting_shadow_pending_sba_graveyard)
        self.assertEqual(len(res.bottomed_card_ids), 2)

    def test_p2_aura_flicker_2_replay_hash_deterministic(self) -> None:
        def run() -> str:
            host, creature, shadow = self._build_scenario()
            resolve_shifting_shadow_upkeep(
                host, shadow.object_id, shadow.logical_object_id, creature.object_id, "p2"
            )
            return compute_p2_aura_flicker_replay_digest(host)

        self.assertEqual(run(), run())


class TestSongbirdsBlessing(unittest.TestCase):
    def _build_scenario(self, *, opp_hexproof: bool = False, opp_prot_white: bool = False) -> tuple[_Host, _Card, _Card]:
        host = _make_host(("p1", "p2"))
        opp_creature = _add_card(
            host,
            _Card(
                object_id="obj-opp-cr",
                ref="c-opp-cr",
                logical_object_id="log-opp-cr",
                owner="p2",
                controller="p2",
                zone="battlefield",
                name="Slippery Bogle",
                type_line="Creature — Beast",
                keywords=("hexproof",) if opp_hexproof else (("protection from white",) if opp_prot_white else ()),
            ),
            zone_owner="p2",
        )
        blessing = _add_card(
            host,
            _Card(
                object_id="obj-sb",
                ref="c-sb",
                logical_object_id="log-sb",
                owner="p1",
                controller="p1",
                zone="battlefield",
                oracle_id=SONGBIRDS_BLESSING_ORACLE_ID,
                name=SONGBIRDS_BLESSING_NAME,
                type_line="Enchantment — Aura",
                mana_cost="{3}{W}",
                oracle_text="Enchant creature",
                colors=("W",),
                annotations={"attached_to": opp_creature.object_id},
            ),
            zone_owner="p1",
        )
        # Library bottom -> top
        _add_card(
            host,
            _Card(
                object_id="obj-lib-aura",
                ref="c-lib-aura",
                logical_object_id="log-lib-aura",
                owner="p1",
                controller="p1",
                zone="library",
                name="All That Glitters",
                type_line="Enchantment — Aura",
                mana_cost="{1}{W}",
                oracle_text="Enchant creature",
                colors=("W",),
            ),
            zone_owner="p1",
        )
        _add_card(
            host,
            _Card(
                object_id="obj-lib-plains",
                ref="c-lib-plains",
                logical_object_id="log-lib-plains",
                owner="p1",
                controller="p1",
                zone="library",
                name="Plains",
                type_line="Basic Land — Plains",
            ),
            zone_owner="p1",
        )
        return host, opp_creature, blessing

    def test_attaches_aura_ignoring_hexproof(self) -> None:
        host, opp_creature, blessing = self._build_scenario(opp_hexproof=True)
        res = resolve_songbirds_blessing_attack(
            host, blessing, put_on_battlefield=True, attach_target_id=opp_creature.object_id
        )
        assert res is not None
        self.assertEqual(res.destination, "battlefield")
        self.assertEqual(res.attached_to_id, opp_creature.object_id)
        self.assertEqual(host.state.cards["obj-lib-aura"].annotations["attached_to"], opp_creature.object_id)

    def test_decline_or_illegal_attachment_puts_aura_into_hand_with_privacy(self) -> None:
        host, _, blessing = self._build_scenario(opp_prot_white=True)
        res = resolve_songbirds_blessing_attack(host, blessing, put_on_battlefield=True)
        assert res is not None
        self.assertEqual(res.destination, "hand")
        self.assertEqual(host.state.cards["obj-lib-aura"].zone, "hand")
        # Privacy: p1 sees hand; p2 only sees hand_count
        self.assertEqual(public_view_for_seat(host, "p1")["players"]["p1"]["hand"], ["obj-lib-aura"])
        self.assertIsNone(public_view_for_seat(host, "p2")["players"]["p1"]["hand"])
        self.assertEqual(public_view_for_seat(host, "p2")["players"]["p1"]["hand_count"], 1)

    def test_p2_aura_flicker_3_replay_hash_deterministic(self) -> None:
        def run() -> str:
            host, opp_creature, blessing = self._build_scenario()
            resolve_songbirds_blessing_attack(host, blessing, put_on_battlefield=False)
            return compute_p2_aura_flicker_replay_digest(host)

        self.assertEqual(run(), run())


class TestRiteOfTheRagingStorm(unittest.TestCase):
    def _build_scenario(self) -> tuple[_Host, _Card, _Card]:
        host = _make_host(("p1", "p2", "p3"))
        host.state.players["p3"].in_game = False
        rite = _add_card(
            host,
            _Card(
                object_id="obj-rite",
                ref="c-rite",
                logical_object_id="log-rite",
                owner="p1",
                controller="p1",
                zone="battlefield",
                oracle_id=RITE_OF_THE_RAGING_STORM_ORACLE_ID,
                name=RITE_OF_THE_RAGING_STORM_NAME,
                type_line="Enchantment",
                mana_cost="{3}{R}{R}",
                colors=("R",),
            ),
            zone_owner="p1",
        )
        p1_pw = _add_card(
            host,
            _Card(
                object_id="obj-pw",
                ref="c-pw",
                logical_object_id="log-pw",
                owner="p1",
                controller="p1",
                zone="battlefield",
                name="Jace",
                type_line="Legendary Planeswalker — Jace",
            ),
            zone_owner="p1",
        )
        return host, rite, p1_pw

    def test_token_properties_and_attack_restriction_and_removal(self) -> None:
        host, rite, p1_pw = self._build_scenario()
        tok = create_lightning_rager_token(host, "p2", _Card)
        assert tok is not None
        self.assertEqual(tok.name, LIGHTNING_RAGER_TOKEN_NAME)
        self.assertEqual((tok.power, tok.toughness), (5, 1))
        self.assertEqual(tok.colors, ("R",))
        self.assertEqual(set(tok.keywords), {"trample", "haste"})
        self.assertTrue(tok.is_token)
        # Eliminated player gets no token
        self.assertIsNone(create_lightning_rager_token(host, "p3", _Card))

        # Cannot attack p1 or p1's planeswalker, CAN attack p2
        self.assertFalse(can_attack_defender_under_rite(host, tok, "p1"))
        self.assertFalse(can_attack_defender_under_rite(host, tok, "p1", p1_pw))
        self.assertTrue(can_attack_defender_under_rite(host, tok, "p2"))

        # Rite leaves battlefield -> restriction lifts immediately!
        rite.zone = "graveyard"
        host.state.players["p1"].zones["battlefield"].remove(rite.object_id)
        self.assertTrue(can_attack_defender_under_rite(host, tok, "p1"))
        self.assertTrue(can_attack_defender_under_rite(host, tok, "p1", p1_pw))

        # End-step sacrifice still removes token even after Rite left
        sacs = resolve_rite_end_step_sacrifices(host)
        self.assertEqual(sacs, (tok.object_id,))
        self.assertEqual(tok.zone, "ceased")

    def test_p2_aura_flicker_4_replay_hash_deterministic(self) -> None:
        def run() -> str:
            host, _, _ = self._build_scenario()
            create_lightning_rager_token(host, "p2", _Card)
            return compute_p2_aura_flicker_replay_digest(host)

        self.assertEqual(run(), run())


class TestMimicVat(unittest.TestCase):
    def _build_scenario(self) -> tuple[_Host, _Card, _Card, _Card]:
        host = _make_host(("p1", "p2"))
        vat = _add_card(
            host,
            _Card(
                object_id="obj-vat",
                ref="c-vat",
                logical_object_id="log-vat",
                owner="p1",
                controller="p1",
                zone="battlefield",
                oracle_id=MIMIC_VAT_ORACLE_ID,
                name=MIMIC_VAT_NAME,
                type_line="Artifact",
                mana_cost="{3}",
            ),
            zone_owner="p1",
        )
        c1 = _add_card(
            host,
            _Card(
                object_id="obj-c1",
                ref="c-c1",
                logical_object_id="log-c1",
                owner="p2",
                controller="p2",
                zone="graveyard",
                name="Protean Hydra",
                type_line="Creature — Hydra",
                mana_cost="{X}{G}",
                colors=("G",),
                power=0,
                toughness=0,
            ),
            zone_owner="p2",
        )
        c2 = _add_card(
            host,
            _Card(
                object_id="obj-c2",
                ref="c-c2",
                logical_object_id="log-c2",
                owner="p1",
                controller="p1",
                zone="graveyard",
                name="Mulldrifter",
                type_line="Creature — Elemental",
                mana_cost="{4}{U}",
                colors=("U",),
                keywords=("flying",),
                power=2,
                toughness=2,
            ),
            zone_owner="p1",
        )
        return host, vat, c1, c2

    def test_imprint_swap_returns_old_card_to_owners_graveyard(self) -> None:
        host, vat, c1, c2 = self._build_scenario()
        # Activate empty vat -> no-op
        empty = resolve_mimic_vat_activate(host, vat)
        self.assertIsNone(empty.token_id)

        r1 = resolve_mimic_vat_imprint(host, vat, c1, exile_card=True)
        self.assertEqual(r1.imprinted_card_id, c1.object_id)
        self.assertEqual(c1.zone, "exile")

        # Declining second imprint leaves c1 exiled
        declined = resolve_mimic_vat_imprint(host, vat, c2, exile_card=False)
        self.assertIsNone(declined.imprinted_card_id)
        self.assertEqual(c1.zone, "exile")

        # Accepting second imprint returns c1 to p2's graveyard
        r2 = resolve_mimic_vat_imprint(host, vat, c2, exile_card=True)
        self.assertEqual(r2.imprinted_card_id, c2.object_id)
        self.assertEqual(r2.returned_to_graveyard_ids, (c1.object_id,))
        self.assertEqual(c1.zone, "graveyard")
        self.assertIn(c1.object_id, host.state.players["p2"].zones["graveyard"])

    def test_activate_creates_haste_copy_and_delayed_exile_and_stifle(self) -> None:
        host, vat, _, c2 = self._build_scenario()
        resolve_mimic_vat_imprint(host, vat, c2, exile_card=True)
        act = resolve_mimic_vat_activate(host, vat, activator="p1")
        assert act.token_id is not None and act.delayed_exile is not None
        tok = host.state.cards[act.token_id]
        self.assertEqual(tok.name, "Mulldrifter")
        self.assertIn("haste", tok.keywords)
        self.assertIn("flying", tok.keywords)
        self.assertTrue(tok.is_token)

        # Mimic Vat leaves battlefield; delayed exile still fires!
        vat.zone = "graveyard"
        # Countered (Stifle) leaves token on battlefield
        self.assertFalse(resolve_mimic_vat_delayed_exile(host, act.delayed_exile, countered=True))
        self.assertEqual(tok.zone, "battlefield")
        # Uncountered exiles token
        self.assertTrue(resolve_mimic_vat_delayed_exile(host, act.delayed_exile, countered=False))
        self.assertEqual(tok.zone, "exile")

    def test_manifested_nonpermanent_imprint_creates_no_token(self) -> None:
        host, vat, _, _ = self._build_scenario()
        bolt = _add_card(
            host,
            _Card(
                object_id="obj-bolt",
                ref="c-bolt",
                logical_object_id="log-bolt",
                owner="p2",
                controller="p2",
                zone="graveyard",
                name="Lightning Bolt",
                type_line="Instant",
                mana_cost="{R}",
                colors=("R",),
            ),
            zone_owner="p2",
        )
        resolve_mimic_vat_imprint(host, vat, bolt, exile_card=True)
        act = resolve_mimic_vat_activate(host, vat, activator="p1")
        self.assertIsNone(act.token_id)
        self.assertEqual(act.copied_card_id, bolt.object_id)

    def test_token_death_cannot_be_imprinted(self) -> None:
        host, vat, _, _ = self._build_scenario()
        tok = _add_card(
            host,
            _Card(
                object_id="obj-tok",
                ref="c-tok",
                logical_object_id="log-tok",
                owner="p1",
                controller="p1",
                zone="graveyard",
                name="Soldier",
                type_line="Creature — Soldier",
                is_token=True,
                is_card_object=False,
            ),
            zone_owner="p1",
        )
        r = resolve_mimic_vat_imprint(host, vat, tok, exile_card=True)
        self.assertIsNone(r.imprinted_card_id)

    def test_p2_aura_flicker_5_replay_hash_deterministic(self) -> None:
        def run() -> str:
            host, vat, _, c2 = self._build_scenario()
            resolve_mimic_vat_imprint(host, vat, c2, exile_card=True)
            act = resolve_mimic_vat_activate(host, vat, activator="p1")
            assert act.delayed_exile is not None
            resolve_mimic_vat_delayed_exile(host, act.delayed_exile)
            return compute_p2_aura_flicker_replay_digest(host)

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
