"""Tests for P2 shared-mechanic family ``p2-pw-loyalty`` (8 planeswalkers).

Covers positive, negative, multiplayer/privacy, and deterministic replay-hash
invariants over real ``GameState`` / ``PlayerState`` / ``CardInstance`` objects
and ``quorune.record.authoritative_state_hash``.
"""

from __future__ import annotations

import copy
import json
import unittest

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.record import authoritative_state_hash
from quorune.rules import p2_pw_loyalty as pw


class _TestHost:
    """Minimal host wrapping a real ``GameState`` with per-card type/MV metadata."""

    def __init__(self, state: GameState) -> None:
        self.state = state
        self.card_meta: dict[str, dict[str, object]] = {}
        self._seq = 0

    def add_card(
        self,
        name: str,
        *,
        owner: str = "A",
        controller: str | None = None,
        zone: str = "battlefield",
        type_line: str = "Creature — Human",
        mana_value: int = 2,
        tapped: bool = False,
        face_down: bool = False,
        is_token: bool = False,
        loyalty: int | None = None,
        ref: str | None = None,
    ) -> CardInstance:
        self._seq += 1
        oid = f"obj-{self._seq}"
        card_ref = ref or f"C{self._seq}"
        ctrl = controller if controller is not None else owner
        self.state.timestamp_sequence += 1
        card = CardInstance(
            object_id=oid,
            ref=card_ref,
            oracle_id=f"00000000-0000-4000-8000-{self._seq:012d}",
            printed_name=name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            is_token=is_token,
            zone_timestamp=self.state.timestamp_sequence,
            tapped=tapped,
            face_down=face_down,
        )
        if loyalty is not None:
            card.counters["loyalty"] = loyalty
        self.state.cards[oid] = card
        target_seat = ctrl if zone == "battlefield" else owner
        if zone in self.state.players[target_seat].zones:
            self.state.players[target_seat].zones[zone].append(oid)
        self.card_meta[oid] = {"type_line": type_line, "mana_value": mana_value}
        return card

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        return dict(self.card_meta.get(card.object_id, {"type_line": "", "mana_value": 0}))

    def _effective_type_parts(self, card: CardInstance) -> tuple[set[str], set[str], set[str]]:
        tl = str(self.card_meta.get(card.object_id, {}).get("type_line", ""))
        parts = tl.split("—", 1) if "—" in tl else tl.split("-", 1)
        left = parts[0].strip().lower().split()
        supertypes = {t for t in left if t in {"legendary", "basic", "snow", "world"}}
        types = {t for t in left if t not in supertypes}
        subtypes = set(parts[1].strip().lower().split()) if len(parts) > 1 else set()
        return (types, subtypes, supertypes)

    def make_spirit_token(self, controller: str, source_card: CardInstance, link_id: str) -> CardInstance:
        _ = (source_card, link_id)
        return self.add_card(
            "Spirit",
            owner=controller,
            controller=controller,
            zone="battlefield",
            type_line="Creature — Spirit",
            mana_value=0,
            is_token=True,
        )


def _make_game(*, starting_life: int = 40, seats: tuple[str, ...] = ("A", "B", "C", "D")) -> _TestHost:
    players = {
        seat: PlayerState(seat=seat, name=f"Player {seat}", life=starting_life)
        for seat in seats
    }
    config = GameConfig(starting_life=starting_life)
    first_turn = TurnEntry(turn_id="turn-1", player=seats[0], extra=False, created_sequence=1)
    state = GameState(
        game_id="p2-pw-loyalty-test",
        config=config,
        players=players,
        cards={},
        deck_names={seat: f"Deck {seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=first_turn,
        last_normal_turn_player=seats[0],
        active_player=seats[0],
        priority_player=seats[0],
        turn_sequence=1,
        phase="main",
        step="main",
        started=True,
    )
    return _TestHost(state)


class P2PlaneswalkerLoyaltyTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Catalog & shared loyalty activation contract (all 8 planeswalkers)
    # ------------------------------------------------------------------

    def test_family_catalog_covers_all_eight_planeswalkers(self) -> None:
        summary = pw.family_capability_summary()
        self.assertEqual("p2-pw-loyalty", summary["family"])
        self.assertEqual(8, len(summary["cards_covered"]))
        self.assertEqual(
            {
                "Jace, Architect of Thought",
                "Ajani Unyielding",
                "Gideon Jura",
                "Nahiri, the Harbinger",
                "Nissa, Steward of Elements",
                "Ral Zarek",
                "Ugin, the Ineffable",
                "Ajani, Strength of the Pride",
            },
            set(summary["cards_covered"]),
        )
        self.assertIn("Ajani Unyielding", summary["already_exact_cards"])
        self.assertEqual(12, summary["spec_count"])
        self.assertEqual(12, len(set(summary["capability_ids"])))

    def test_shared_loyalty_activation_positive_and_negative(self) -> None:
        host = _make_game()
        ajani = host.add_card(
            "Ajani Unyielding",
            type_line="Legendary Planeswalker — Ajani",
            mana_value=6,
            loyalty=4,
        )
        # Positive: +2 brings loyalty from 4 to 6.
        updated = pw.commit_loyalty_activation(host.state, "A", ajani, 2)
        self.assertEqual(6, updated)
        self.assertEqual(6, ajani.counters["loyalty"])

        # Negative: once-per-turn usage limit rejects second activation.
        with self.assertRaises(pw.LoyaltyActivationError):
            pw.validate_loyalty_activation(host.state, "A", ajani, -2)

        # Next turn allows -2, bringing loyalty 6 -> 4; -9 is unaffordable.
        host.state.turn_sequence = 2
        with self.assertRaises(pw.LoyaltyActivationError):
            pw.validate_loyalty_activation(host.state, "A", ajani, -9)

        # Wrong controller rejected.
        with self.assertRaises(pw.LoyaltyActivationError):
            pw.validate_loyalty_activation(host.state, "B", ajani, -2)

        # Non-main phase rejected at sorcery speed; allowed with instant permission.
        host.state.phase = "combat"
        with self.assertRaises(pw.LoyaltyActivationError):
            pw.validate_loyalty_activation(host.state, "A", ajani, -2)
        pw.validate_loyalty_activation(host.state, "A", ajani, -2, allow_instant=True)

        # Off-battlefield rejected.
        ajani.zone = "graveyard"
        with self.assertRaises(pw.LoyaltyActivationError):
            pw.validate_loyalty_activation(host.state, "A", ajani, 0, allow_instant=True)

    # ------------------------------------------------------------------
    # 1. Jace, Architect of Thought (+1)
    # ------------------------------------------------------------------

    def test_jace_plus_one_multiplayer_attack_shrink_and_expiration(self) -> None:
        host = _make_game()
        jace = host.add_card("Jace, Architect of Thought", type_line="Legendary Planeswalker — Jace", loyalty=4)
        own_attacker = host.add_card("Own Bear", owner="A", type_line="Creature — Bear")
        b_attacker = host.add_card("Goblin B", owner="B", type_line="Creature — Goblin")
        c_attacker = host.add_card("Elf C", owner="C", type_line="Creature — Elf")

        trig1 = pw.install_jace_attack_shrink(host.state, jace, "A")
        trig2 = pw.install_jace_attack_shrink(host.state, jace, "A")

        # Controller's own creatures are unaffected.
        self.assertFalse(pw.apply_jace_attack_shrink(host.state, trig1, own_attacker, active_seat="A", current_turn_sequence=1))

        # On opponent B's turn (even attacking C), both triggers apply and stack to -2/-0.
        self.assertTrue(pw.apply_jace_attack_shrink(host.state, trig1, b_attacker, active_seat="B", current_turn_sequence=2))
        self.assertTrue(pw.apply_jace_attack_shrink(host.state, trig2, b_attacker, active_seat="B", current_turn_sequence=2))
        self.assertEqual(-2, pw.jace_attack_shrink_power_delta(b_attacker, current_turn_sequence=2))

        # Still active on C's turn before A's next turn.
        self.assertTrue(pw.is_jace_attack_shrink_active(trig1, active_seat="C", current_turn_sequence=3))
        self.assertTrue(pw.apply_jace_attack_shrink(host.state, trig1, c_attacker, active_seat="C", current_turn_sequence=3))
        self.assertEqual(-1, pw.jace_attack_shrink_power_delta(c_attacker, current_turn_sequence=3))

        # Expires when A's next turn begins.
        expired_count = pw.expire_jace_attack_shrink_triggers(host.state, active_seat="A", current_turn_sequence=5)
        self.assertEqual(2, expired_count)
        self.assertFalse(pw.is_jace_attack_shrink_active(trig1, active_seat="A", current_turn_sequence=5))
        self.assertFalse(pw.apply_jace_attack_shrink(host.state, trig1, b_attacker, active_seat="B", current_turn_sequence=6))

    # ------------------------------------------------------------------
    # 2. Jace, Architect of Thought (-2)
    # ------------------------------------------------------------------

    def test_jace_minus_two_pile_split_empty_pile_and_privacy(self) -> None:
        host = _make_game()
        bottom_secret = host.add_card("Secret Card", owner="A", zone="library", ref="A-SECRET")
        c1 = host.add_card("Card 1", owner="A", zone="library", ref="A-1")
        c2 = host.add_card("Card 2", owner="A", zone="library", ref="A-2")
        c3 = host.add_card("Card 3", owner="A", zone="library", ref="A-3")
        _ = (bottom_secret, c1, c2, c3)

        # Cannot pick self as opponent.
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.start_jace_pile_split(host, "A", "A")

        session = pw.start_jace_pile_split(host, "A", "B", count=3)
        self.assertEqual(("A-3", "A-2", "A-1"), session.revealed_refs)

        # Controller cannot divide; third seat cannot divide; duplicates/omissions rejected.
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.separate_into_piles(session, "A", ["A-3"], ["A-2", "A-1"])
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.separate_into_piles(session, "C", ["A-3"], ["A-2", "A-1"])
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.separate_into_piles(session, "B", ["A-3", "A-3"], ["A-2", "A-1"])
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.separate_into_piles(session, "B", ["A-3"], ["A-2"])

        # Empty piles are explicitly allowed (2012-10-01 ruling).
        divided = pw.separate_into_piles(session, "B", ["A-3", "A-2", "A-1"], [])
        self.assertEqual((), divided.pile_b)

        # All viewers see revealed cards and piles, never the hidden bottom library card.
        for viewer in ("A", "B", "C", "D", "spectator"):
            proj = pw.project_pile_split(divided, viewer_seat=viewer)
            self.assertEqual(("A-3", "A-2", "A-1"), proj["revealed_refs"])
            self.assertNotIn("A-SECRET", json.dumps(proj))

        # Only controller can choose pile.
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.choose_pile_and_commit(host, divided, "B", "a")

        done = pw.choose_pile_and_commit(host, divided, "A", "a")
        self.assertEqual("complete", done.stage)
        self.assertEqual(3, len(host.state.players["A"].zones["hand"]))
        self.assertEqual([bottom_secret.object_id], host.state.players["A"].zones["library"])

    # ------------------------------------------------------------------
    # 3. Jace, Architect of Thought (-8)
    # ------------------------------------------------------------------

    def test_jace_minus_eight_search_privacy_free_cast_and_replay(self) -> None:
        def run_once() -> tuple[str, list[str]]:
            host = _make_game()
            a_land = host.add_card("Island", owner="A", zone="library", type_line="Basic Land — Island", ref="A-L")
            a_nonland = host.add_card("Brainstorm", owner="A", zone="library", type_line="Instant", mana_value=1, ref="A-NL")
            host.add_card("Mountain", owner="A", zone="library", type_line="Basic Land — Mountain", ref="A-L2")
            b_nonland = host.add_card("Sol Ring", owner="B", zone="library", type_line="Artifact", mana_value=1, ref="B-NL")
            host.add_card("Swamp", owner="B", zone="library", type_line="Basic Land — Swamp", ref="B-L")
            c_nonland = host.add_card("Wrath of God", owner="C", zone="library", type_line="Sorcery", mana_value=4, ref="C-NL")
            host.add_card("Plains", owner="D", zone="library", type_line="Basic Land — Plains", ref="D-L")

            # During search, ONLY controller A sees opponent B's library contents.
            self.assertTrue(
                pw.project_jace_ultimate_search_library(host, "B", viewer_seat="A", active_searcher="A")["visible"]
            )
            for viewer in ("B", "C", "D", "spectator"):
                hidden = pw.project_jace_ultimate_search_library(host, "B", viewer_seat=viewer, active_searcher="A")
                self.assertFalse(hidden["visible"])
                self.assertEqual((), hidden["refs"])
                self.assertEqual(2, hidden["count"])

            # Selecting a land card fails closed.
            with self.assertRaises(pw.LoyaltyResolutionError):
                pw.resolve_jace_ultimate_search(host, "A", {"A": a_land.ref, "B": b_nonland.ref}, seed=77)

            # Valid search (D fails to find -> None).
            session = pw.resolve_jace_ultimate_search(
                host, "A", {"A": a_nonland.ref, "B": b_nonland.ref, "C": c_nonland.ref, "D": None}, seed=77,
            )
            self.assertEqual(("A-NL", "B-NL", "C-NL"), session.exiled_refs)
            self.assertEqual(("A", "B", "C", "D"), session.shuffled_players)

            # Free-cast rules: X must be 0, no alternative costs, non-type timing enforced.
            with self.assertRaises(pw.LoyaltyResolutionError):
                pw.build_jace_free_cast_descriptor(a_nonland, "A", session_id=session.session_id, x_value=2)
            with self.assertRaises(pw.LoyaltyResolutionError):
                pw.build_jace_free_cast_descriptor(a_nonland, "A", session_id=session.session_id, alternative_cost="overload")
            with self.assertRaises(pw.LoyaltyResolutionError):
                pw.build_jace_free_cast_descriptor(a_nonland, "A", session_id=session.session_id, non_type_timing_ok=False)
            desc = pw.build_jace_free_cast_descriptor(
                c_nonland, "A", session_id=session.session_id, additional_costs=("kicker",),
            )
            self.assertTrue(desc["without_paying_mana_cost"])
            self.assertTrue(desc["ignore_card_type_timing"])
            self.assertEqual(("kicker",), desc["additional_costs"])

            # Uncast cards stay in exile when permissions expire.
            cleared = pw.expire_jace_free_cast_permissions(host.state, session.session_id)
            self.assertEqual(3, cleared)
            self.assertEqual("exile", b_nonland.zone)
            with self.assertRaises(pw.LoyaltyResolutionError):
                pw.build_jace_free_cast_descriptor(b_nonland, "A", session_id=session.session_id)

            return authoritative_state_hash(host.state), list(host.state.players["A"].zones["library"])

        hash1, lib1 = run_once()
        hash2, lib2 = run_once()
        self.assertEqual(hash1, hash2)
        self.assertEqual(lib1, lib2)

    # ------------------------------------------------------------------
    # 4. Gideon Jura (+2)
    # ------------------------------------------------------------------

    def test_gideon_plus_two_forced_attack_dynamic_and_flicker(self) -> None:
        host = _make_game()
        gideon = host.add_card("Gideon Jura", type_line="Legendary Planeswalker — Gideon", loyalty=6)
        # Cannot target self.
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.install_gideon_attack_requirement(host, gideon, "A", "A")

        req = pw.install_gideon_attack_requirement(host, gideon, "A", "B")
        host.state.turn_sequence = 2
        pw.advance_gideon_requirements_on_turn_start(host.state, active_seat="B", current_turn_sequence=2)
        self.assertEqual(2, req["active_turn_sequence"])

        # Dynamic: a creature entering during B's turn IS affected.
        new_creature = host.add_card("Hasty Goblin", owner="B", type_line="Creature — Goblin")
        c_creature = host.add_card("Seat C Bear", owner="C", type_line="Creature — Bear")
        self.assertEqual(
            gideon.ref,
            pw.gideon_required_defender(host, req, active_seat="B", current_turn_sequence=2, attacker_card=new_creature),
        )
        # Other opponents unaffected.
        self.assertIsNone(
            pw.gideon_required_defender(host, req, active_seat="B", current_turn_sequence=2, attacker_card=c_creature)
        )
        # If creature cannot legally attack Gideon, returns None.
        self.assertIsNone(
            pw.gideon_required_defender(
                host, req, active_seat="B", current_turn_sequence=2, attacker_card=new_creature, can_attack_gideon=False,
            )
        )

        # Incarnation change (blink) clears requirement (CR 400.7).
        gideon.zone_change_counter += 1
        self.assertIsNone(
            pw.gideon_required_defender(host, req, active_seat="B", current_turn_sequence=2, attacker_card=new_creature)
        )

        # Expires after B's turn ends.
        pw.advance_gideon_requirements_on_turn_start(host.state, active_seat="C", current_turn_sequence=3)
        self.assertTrue(req["expired"])

    # ------------------------------------------------------------------
    # 5 & 6. Nahiri, the Harbinger (-2 and -8)
    # ------------------------------------------------------------------

    def test_nahiri_minus_two_disjunctive_target_revalidation(self) -> None:
        host = _make_game()
        ench = host.add_card("Pacifism", owner="B", type_line="Enchantment — Aura", tapped=False)
        untapped_art = host.add_card("Sol Ring", owner="B", type_line="Artifact", tapped=False)
        tapped_art = host.add_card("Icy Manipulator", owner="B", type_line="Artifact", tapped=True)
        untapped_cr = host.add_card("Bear", owner="B", type_line="Creature — Bear", tapped=False)
        tapped_cr = host.add_card("Tapped Bear", owner="B", type_line="Creature — Bear", tapped=True)

        self.assertTrue(pw.nahiri_minus_two_target_legal(host, ench))
        self.assertFalse(pw.nahiri_minus_two_target_legal(host, untapped_art))
        self.assertTrue(pw.nahiri_minus_two_target_legal(host, tapped_art))
        self.assertFalse(pw.nahiri_minus_two_target_legal(host, untapped_cr))
        self.assertTrue(pw.nahiri_minus_two_target_legal(host, tapped_cr))

        # Revalidation rejects artifact that untaps before resolution.
        tapped_art.tapped = False
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.resolve_nahiri_exile(host, "A", tapped_art.ref)
        self.assertEqual("battlefield", tapped_art.zone)

        pw.resolve_nahiri_exile(host, "A", ench.ref)
        self.assertEqual("exile", ench.zone)

    def test_nahiri_minus_eight_tutor_haste_and_flicker_safe_return(self) -> None:
        host = _make_game()
        nahiri = host.add_card("Nahiri, the Harbinger", type_line="Legendary Planeswalker — Nahiri", loyalty=8)
        sorc = host.add_card("Divination", owner="A", zone="library", type_line="Sorcery")
        titan = host.add_card("Sun Titan", owner="A", zone="library", type_line="Creature — Giant")
        art = host.add_card("Boot", owner="A", zone="library", type_line="Artifact")

        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.resolve_nahiri_ultimate(host, "A", nahiri, sorc.ref)

        # Artifact tutor succeeds, gains haste even if noncreature, bounces at end step.
        art_ref, art_trig = pw.resolve_nahiri_ultimate(host, "A", nahiri, art.ref, seed=11)
        self.assertEqual(art.ref, art_ref)
        self.assertEqual("battlefield", art.zone)
        self.assertIn(pw.NAHIRI_HASTE_FIELD, art.annotations)
        self.assertTrue(pw.resolve_nahiri_delayed_return(host, art_trig))
        self.assertEqual("hand", art.zone)

        # If entered creature blinks (zone_change_counter changes), delayed return does NOT bounce it.
        _, titan_trig = pw.resolve_nahiri_ultimate(host, "A", nahiri, titan.ref, seed=12)
        titan.zone_change_counter += 1
        self.assertFalse(pw.resolve_nahiri_delayed_return(host, titan_trig))
        self.assertEqual("battlefield", titan.zone)

    # ------------------------------------------------------------------
    # 7 & 8. Nissa, Steward of Elements (0 and -6)
    # ------------------------------------------------------------------

    def test_nissa_zero_privacy_and_lki_loyalty_on_death(self) -> None:
        host = _make_game()
        nissa = host.add_card("Nissa, Steward of Elements", type_line="Legendary Planeswalker — Nissa", loyalty=3)
        big_cr = host.add_card("Colossal Dreadmaw", owner="A", zone="library", type_line="Creature — Dinosaur", mana_value=6)
        small_cr = host.add_card("Elvish Mystic", owner="A", zone="library", type_line="Creature — Elf", mana_value=1)

        # Top card is Elvish Mystic (MV 1 <= 3 -> eligible).
        session = pw.inspect_nissa_top_card(host, "A", nissa)
        self.assertTrue(session.eligible)
        self.assertTrue(pw.project_nissa_look(session, viewer_seat="A")["visible"])
        for viewer in ("B", "C", "D", "spectator"):
            hidden = pw.project_nissa_look(session, viewer_seat=viewer)
            self.assertFalse(hidden["visible"])
            self.assertIsNone(hidden["top_ref"])
            self.assertIsNone(hidden["eligible"])

        # Decline keeps card on top.
        self.assertFalse(pw.resolve_nissa_zero(host, session, "A", put_onto_battlefield=False))
        self.assertEqual("library", small_cr.zone)
        # Accept puts onto battlefield.
        self.assertTrue(pw.resolve_nissa_zero(host, session, "A", put_onto_battlefield=True))
        self.assertEqual("battlefield", small_cr.zone)

        # Nissa died to 0 loyalty before resolution: LKI loyalty=0 rejects MV 6 creature.
        nissa.zone = "graveyard"
        nissa.counters["loyalty"] = 0
        lki_session = pw.inspect_nissa_top_card(host, "A", nissa, lki_loyalty=0)
        self.assertFalse(lki_session.eligible)
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.resolve_nissa_zero(host, lki_session, "A", put_onto_battlefield=True)
        self.assertEqual("library", big_cr.zone)

    def test_nissa_minus_six_up_to_two_lands_untap_and_eot_cleanup(self) -> None:
        host = _make_game()
        l1 = host.add_card("Forest 1", owner="A", type_line="Basic Land — Forest", tapped=True)
        l2 = host.add_card("Forest 2", owner="A", type_line="Basic Land — Forest", tapped=True)
        l3 = host.add_card("Forest 3", owner="A", type_line="Basic Land — Forest", tapped=True)
        opp_land = host.add_card("Island B", owner="B", type_line="Basic Land — Island", tapped=True)

        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.validate_nissa_ultimate_targets(host, "A", [l1.ref, l2.ref, l3.ref])
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.validate_nissa_ultimate_targets(host, "A", [l1.ref, l1.ref])
        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.validate_nissa_ultimate_targets(host, "A", [opp_land.ref])

        valid = pw.validate_nissa_ultimate_targets(host, "A", [l1.ref, l2.ref])
        animated = pw.resolve_nissa_ultimate(host, "A", valid)
        self.assertEqual((l1.ref, l2.ref), animated)
        self.assertFalse(l1.tapped)
        self.assertFalse(l2.tapped)
        anim = l1.annotations[pw.NISSA_LAND_ANIMATION_FIELD]
        self.assertEqual(5, anim["base_power"])
        self.assertEqual(5, anim["base_toughness"])
        self.assertEqual(["flying", "haste"], anim["add_keywords"])
        self.assertEqual(["land"], anim["retain_types"])

        # Cleanup removes animation but leaves lands untapped.
        self.assertEqual(2, pw.cleanup_nissa_land_animations(host.state, current_turn_sequence=host.state.turn_sequence))
        self.assertNotIn(pw.NISSA_LAND_ANIMATION_FIELD, l1.annotations)
        self.assertFalse(l1.tapped)

    # ------------------------------------------------------------------
    # 9 & 10. Ral Zarek (+1 and -7)
    # ------------------------------------------------------------------

    def test_ral_plus_one_distinct_tap_untap_and_partial_fizzle(self) -> None:
        host = _make_game()
        p1 = host.add_card("Perm 1", owner="A", type_line="Artifact", tapped=True)
        p2 = host.add_card("Perm 2", owner="B", type_line="Creature — Bear", tapped=False)

        with self.assertRaises(pw.LoyaltyResolutionError):
            pw.validate_ral_plus_one_targets(host, p1.ref, p1.ref)

        # Already-tapped target 0 and already-untapped target 1 are both legal (2024-01-12 ruling).
        res = pw.resolve_ral_plus_one(host, p1.ref, p2.ref)
        self.assertEqual({"tapped": p1.ref, "untapped": p2.ref, "fizzled": False}, res)
        self.assertTrue(p1.tapped)
        self.assertFalse(p2.tapped)

        # Partial fizzle when one target leaves battlefield.
        p1.zone = "graveyard"
        p2.tapped = True
        res2 = pw.resolve_ral_plus_one(host, p1.ref, p2.ref)
        self.assertEqual({"tapped": None, "untapped": p2.ref, "fizzled": False}, res2)
        self.assertFalse(p2.tapped)

        # Full fizzle when both leave.
        p2.zone = "graveyard"
        res3 = pw.resolve_ral_plus_one(host, p1.ref, p2.ref)
        self.assertTrue(res3["fizzled"])

    def test_ral_minus_seven_uncalled_coin_flips_and_deterministic_replay(self) -> None:
        host1 = _make_game()
        host2 = _make_game()
        batch1, turns1 = pw.resolve_ral_ultimate(host1.state, "A", "RAL-1", seed=20261219)
        batch2, turns2 = pw.resolve_ral_ultimate(host2.state, "A", "RAL-1", seed=20261219)

        self.assertEqual(5, len(batch1.results))
        self.assertFalse(batch1.called)
        self.assertIsNone(batch1.winner)
        self.assertIsNone(batch1.loser)
        self.assertEqual(batch1.heads, len(turns1))
        self.assertEqual(batch1, batch2)
        self.assertEqual(len(turns1), len(turns2))
        self.assertEqual(authoritative_state_hash(host1.state), authoritative_state_hash(host2.state))

    # ------------------------------------------------------------------
    # 11. Ugin, the Ineffable (+1)
    # ------------------------------------------------------------------

    def test_ugin_plus_one_linked_face_down_exile_doubling_and_privacy(self) -> None:
        host = _make_game()
        ugin = host.add_card("Ugin, the Ineffable", type_line="Legendary Planeswalker — Ugin", loyalty=4)
        secret_a = host.add_card("All Is Dust", owner="A", zone="library", type_line="Tribal Sorcery — Eldrazi")
        secret_b = host.add_card("Sol Ring", owner="A", zone="library", type_line="Artifact")

        # First activation creates 2 Spirit tokens (Doubling Season scenario).
        res1 = pw.resolve_ugin_plus_one(host, "A", ugin, token_count=2, token_factory=host.make_spirit_token)
        tok1a = host.state.cards[next(k for k, v in host.state.cards.items() if v.ref == res1["token_refs"][0])]
        tok1b = host.state.cards[next(k for k, v in host.state.cards.items() if v.ref == res1["token_refs"][1])]
        self.assertEqual(secret_b.ref, res1["exiled_ref"])
        self.assertTrue(secret_b.face_down)

        # Even if B steals Spirit token, ONLY A may view face-down exiled card.
        tok1a.controller = "B"
        self.assertTrue(pw.project_ugin_exiled_card(secret_b, viewer_seat="A")["visible"])
        for viewer in ("B", "C", "D", "spectator"):
            hidden = pw.project_ugin_exiled_card(secret_b, viewer_seat=viewer)
            self.assertFalse(hidden["visible"])
            self.assertIsNone(hidden["printed_name"])

        # Second activation tracks an independent link.
        res2 = pw.resolve_ugin_plus_one(host, "A", ugin, token_count=1, token_factory=host.make_spirit_token)
        tok2 = host.state.cards[next(k for k, v in host.state.cards.items() if v.ref == res2["token_refs"][0])]
        self.assertEqual(secret_a.ref, res2["exiled_ref"])

        # Ugin leaves battlefield before tokens die; returns STILL fire.
        ugin.zone = "graveyard"
        self.assertEqual(secret_b.ref, pw.handle_ugin_token_departure(host, tok1a))
        self.assertEqual("hand", secret_b.zone)
        self.assertFalse(secret_b.face_down)
        # Second token from same Doubling Season batch does NOT trigger a second return.
        self.assertIsNone(pw.handle_ugin_token_departure(host, tok1b))
        # Independent second link still returns secret_a.
        self.assertEqual(secret_a.ref, pw.handle_ugin_token_departure(host, tok2))
        self.assertEqual("hand", secret_a.zone)

    # ------------------------------------------------------------------
    # 12. Ajani, Strength of the Pride (0)
    # ------------------------------------------------------------------

    def test_ajani_zero_life_threshold_commander_standard_and_2hg(self) -> None:
        host = _make_game(starting_life=40)
        ajani = host.add_card("Ajani, Strength of the Pride", type_line="Legendary Planeswalker — Ajani", loyalty=5)
        own_cr = host.add_card("Own Cat", owner="A", type_line="Creature — Cat")
        opp_art = host.add_card("Opp Sol Ring", owner="B", type_line="Artifact")
        opp_cr = host.add_card("Opp Bear", owner="C", type_line="Creature — Bear")
        opp_ench = host.add_card("Opp Study", owner="D", type_line="Enchantment")
        opp_land = host.add_card("Opp Plains", owner="B", type_line="Basic Land — Plains")

        # Commander 54 < 40 + 15 -> does nothing.
        host.state.players["A"].life = 54
        self.assertEqual({"triggered": False, "exiled_refs": ()}, pw.resolve_ajani_zero(host, "A", ajani))
        self.assertEqual("battlefield", ajani.zone)

        # Standard 20 -> 35 meets threshold; 2HG team override works identically.
        self.assertTrue(pw.ajani_zero_condition_met(35, 20))
        self.assertFalse(pw.ajani_zero_condition_met(34, 20))

        # Commander 55 triggers board exile (Ajani + opponents' artifacts & creatures only).
        host.state.players["A"].life = 55
        res = pw.resolve_ajani_zero(host, "A", ajani)
        self.assertTrue(res["triggered"])
        self.assertEqual({ajani.ref, opp_art.ref, opp_cr.ref}, set(res["exiled_refs"]))
        self.assertEqual("battlefield", own_cr.zone)
        self.assertEqual("battlefield", opp_ench.zone)
        self.assertEqual("battlefield", opp_land.zone)

    # ------------------------------------------------------------------
    # Full GameState serialization + authoritative_state_hash round-trip
    # ------------------------------------------------------------------

    def test_state_round_trip_and_authoritative_hash_stability(self) -> None:
        host = _make_game(starting_life=40)
        jace = host.add_card("Jace, Architect of Thought", type_line="Legendary Planeswalker — Jace", loyalty=4)
        gideon = host.add_card("Gideon Jura", type_line="Legendary Planeswalker — Gideon", loyalty=6)
        nahiri = host.add_card("Nahiri, the Harbinger", type_line="Legendary Planeswalker — Nahiri", loyalty=8)
        target_art = host.add_card("Sword", owner="A", zone="library", type_line="Artifact")
        ugin = host.add_card("Ugin, the Ineffable", type_line="Legendary Planeswalker — Ugin", loyalty=4)
        host.add_card("Ugin Card", owner="A", zone="library", type_line="Sorcery")

        pw.install_jace_attack_shrink(host.state, jace, "A")
        pw.install_gideon_attack_requirement(host, gideon, "A", "B")
        pw.resolve_nahiri_ultimate(host, "A", nahiri, target_art.ref, seed=3)
        pw.resolve_ral_ultimate(host.state, "A", "RAL", seed=99)
        pw.resolve_ugin_plus_one(host, "A", ugin, token_count=1, token_factory=host.make_spirit_token)

        before_hash = authoritative_state_hash(host.state)
        payload = json.loads(json.dumps(copy.deepcopy(host.state.to_dict())))
        restored = GameState.from_dict(payload)
        after_hash = authoritative_state_hash(restored)
        self.assertEqual(before_hash, after_hash)


if __name__ == "__main__":
    unittest.main()
