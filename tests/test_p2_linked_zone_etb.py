"""Tests for P2 shared-mechanic family ``p2-fly-etb``.

Exercises Angel of Serenity (#195), Day of the Dragons, Demanding Dragon,
Malfegor, and Opportunistic Dragon against real ``candidate287`` card data and
canonical engine owners (ZoneTransitionOwner, linked_ability_exile_state,
ContinuousEffect, DamageBatch, token_creation).
"""

from __future__ import annotations

import os
from pathlib import Path
import unittest

from common import ROOT, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import active_resolution_effects, commit_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_linked_zone_etb import (
    ANGEL_OF_SERENITY_PAIR,
    DAY_OF_THE_DRAGONS_PAIR,
    DEMANDING_DRAGON_DAMAGE,
    P2_FLY_ETB_SPEC_TABLE,
    active_opportunistic_locks,
    angel_of_serenity_target_schema,
    announce_angel_of_serenity_targets,
    build_demanding_dragon_choice_packet,
    build_malfegor_choice_packets,
    demanding_dragon_target_schema,
    is_legal_opportunistic_target,
    is_opportunistic_lock_active,
    malfegor_apnap_opponents,
    opportunistic_blocks_attack_or_block,
    opportunistic_dragon_target_schema,
    resolve_angel_of_serenity_etb,
    resolve_angel_of_serenity_ltb,
    resolve_day_of_the_dragons_etb,
    resolve_day_of_the_dragons_ltb,
    resolve_demanding_dragon_etb,
    resolve_malfegor_etb,
    resolve_opportunistic_dragon_etb,
)
from quorune.token_creation import create_tokens
from quorune.zone_transitions import ZoneTransitionOwner


CANDIDATE_DB_PATH = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


class P2LinkedZoneEtbTests(unittest.TestCase):
    db: CardDatabase
    registry = None
    deck_a: DeckDefinition
    deck_b: DeckDefinition
    prepared_rules: dict[int, object]

    @classmethod
    def setUpClass(cls) -> None:
        if not CANDIDATE_DB_PATH.exists():
            raise unittest.SkipTest(f"Pinned candidate DB not found: {CANDIDATE_DB_PATH}")
        cls.db = CardDatabase(CANDIDATE_DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck_a = DeckDefinition(
            "P2 Fly ETB A",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
            ["Isamaru, Hound of Konda"],
        )
        cls.deck_b = DeckDefinition(
            "P2 Fly ETB B",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 40)],
            ["Isamaru, Hound of Konda"],
        )
        cls.prepared_rules = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int = 20261219, *, players: int = 4):
        return make_rules_fixture_session(
            self.db,
            self.deck_a,
            self.deck_b,
            seed=seed,
            players=players,
            prepared_rules_by_players=self.prepared_rules,
        )

    def _add_card(
        self,
        engine,
        name: str,
        *,
        owner: str = "A",
        controller: str | None = None,
        zone: str = "battlefield",
        ref: str | None = None,
    ) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        oid = engine._next_ref("OBJ")
        card_ref = ref or engine._next_ref("REF")
        ctrl = controller or owner
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            ref=card_ref,
            zone_timestamp=engine._next_zone_timestamp(),
        )
        engine.state.cards[oid] = card
        engine.state.players[owner].zones.setdefault(zone, [])
        if zone in ("hand", "graveyard", "library"):
            engine.state.players[owner].zones[zone].append(oid)
        else:
            engine.state.players[ctrl].zones.setdefault(zone, [])
            engine.state.players[ctrl].zones[zone].append(oid)
        return card

    def _identity(self, card: CardInstance) -> ContinuousObjectIdentity:
        return ContinuousObjectIdentity(card.object_id, card.logical_object_id)

    def _clear_hands(self, engine, seats=("A", "B", "C", "D")):
        for seat in seats:
            if seat in engine.state.players:
                for oid in list(engine.state.players[seat].zones.get("hand", [])):
                    engine.state.players[seat].zones["hand"].remove(oid)
                    engine.state.cards.pop(oid, None)

    def _effective_controller(self, engine, card: CardInstance) -> str:
        effects = active_resolution_effects(engine.state, card)
        ctrl = card.controller
        for eff in sorted(effects, key=lambda e: (e.layer.value, e.timestamp)):
            if eff.layer is Layer.CONTROL:
                for op in eff.operations:
                    if op.op == "set_controller":
                        ctrl = op.value
        return ctrl

    def _has_remove_all_abilities(self, engine, card: CardInstance) -> bool:
        effects = active_resolution_effects(engine.state, card)
        return any(
            eff.layer is Layer.ABILITY
            and any(op.op == "remove_all_abilities" for op in eff.operations)
            for eff in effects
        )

    # ------------------------------------------------------------------
    # Spec table & real candidate287 residual verification
    # ------------------------------------------------------------------

    def test_p2_fly_etb_spec_table_and_real_candidate287_residuals(self):
        expected_cards = {
            "Angel of Serenity",
            "Day of the Dragons",
            "Demanding Dragon",
            "Malfegor",
            "Opportunistic Dragon",
        }
        self.assertEqual(expected_cards, set(P2_FLY_ETB_SPEC_TABLE))
        for name in sorted(expected_cards):
            record = self.db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            if name == "Angel of Serenity":
                self.assertEqual(ir.status, "exact", name)
            else:
                self.assertIn(ir.status, ("partial", "unresolved"), name)
                self.assertTrue(ir.material_residuals, name)
        self.assertEqual(angel_of_serenity_target_schema()["up_to"], 3)
        self.assertEqual(demanding_dragon_target_schema()["player_relation"], "opponent")
        self.assertEqual(opportunistic_dragon_target_schema()["controller_relation"], "opponent")

    # ------------------------------------------------------------------
    # 1. Angel of Serenity (#195)
    # ------------------------------------------------------------------

    def test_angel_of_serenity_positive_mixed_zones_returns_to_owners_hands(self):
        session = self._session(101)
        engine = session.engine
        self._clear_hands(engine)

        angel = self._add_card(engine, "Angel of Serenity", owner="A", zone="battlefield", ref="ANGEL-1")
        angel_id = self._identity(angel)
        # B's creature controlled by C on battlefield
        b_creature = self._add_card(engine, "Grizzly Bears", owner="B", controller="C", zone="battlefield", ref="B-BEAR")
        # D's creature card in graveyard
        d_grave = self._add_card(engine, "Runeclaw Bear", owner="D", zone="graveyard", ref="D-GRAVE")
        # A's creature card in graveyard
        a_grave = self._add_card(engine, "Savannah Lions", owner="A", zone="graveyard", ref="A-GRAVE")

        bindings = announce_angel_of_serenity_targets(
            engine,
            source_identity=angel_id,
            target_refs=[b_creature.ref, d_grave.ref, a_grave.ref],
            actor="A",
        )
        etb = resolve_angel_of_serenity_etb(
            engine,
            source_identity=angel_id,
            controller="A",
            target_bindings=bindings,
            exile_choice=True,
        )
        self.assertEqual(3, len(etb.exiled_refs))
        self.assertEqual(3, len(etb.linked_identities))
        self.assertEqual((), etb.illegal_target_refs)
        for c in (b_creature, d_grave, a_grave):
            self.assertEqual("exile", engine.state.cards[c.object_id].zone)

        # Angel leaves battlefield -> LTB returns exiled cards to OWNERS' hands (not C!)
        ZoneTransitionOwner(engine).move_cards_simultaneously(((angel.object_id, "graveyard"),), reason="removed")
        returned = resolve_angel_of_serenity_ltb(engine, source_identity=angel_id, controller="A")
        self.assertEqual({b_creature.ref, d_grave.ref, a_grave.ref}, set(returned))
        self.assertEqual("hand", engine.state.cards[b_creature.object_id].zone)
        self.assertEqual("B", engine.state.cards[b_creature.object_id].owner)
        self.assertEqual("B", engine.state.cards[b_creature.object_id].controller)
        self.assertEqual("hand", engine.state.cards[d_grave.object_id].zone)
        self.assertEqual("D", engine.state.cards[d_grave.object_id].owner)
        self.assertEqual("hand", engine.state.cards[a_grave.object_id].zone)
        self.assertEqual("A", engine.state.cards[a_grave.object_id].owner)
        self.assertNotIn(b_creature.object_id, engine.state.players["C"].zones["hand"])

    def test_angel_of_serenity_optional_decline_and_zero_targets(self):
        session = self._session(102)
        engine = session.engine
        angel = self._add_card(engine, "Angel of Serenity", owner="A", zone="battlefield", ref="ANGEL-OPT")
        angel_id = self._identity(angel)
        bear = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="OPT-BEAR")

        # Zero targets legal
        empty = announce_angel_of_serenity_targets(engine, source_identity=angel_id, target_refs=[], actor="A")
        res0 = resolve_angel_of_serenity_etb(
            engine, source_identity=angel_id, controller="A", target_bindings=empty, exile_choice=True
        )
        self.assertEqual((), res0.exiled_refs)

        # Decline "you may" at resolution
        bindings = announce_angel_of_serenity_targets(
            engine, source_identity=angel_id, target_refs=[bear.ref], actor="A"
        )
        res_decline = resolve_angel_of_serenity_etb(
            engine, source_identity=angel_id, controller="A", target_bindings=bindings, exile_choice=False
        )
        self.assertEqual((), res_decline.exiled_refs)
        self.assertEqual("battlefield", engine.state.cards[bear.object_id].zone)

    def test_angel_of_serenity_negative_self_exclusion_max_three_and_duplicates(self):
        session = self._session(103)
        engine = session.engine
        angel = self._add_card(engine, "Angel of Serenity", owner="A", zone="battlefield", ref="ANGEL-NEG")
        angel_id = self._identity(angel)
        b1 = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="B1")
        b2 = self._add_card(engine, "Runeclaw Bear", owner="B", zone="battlefield", ref="B2")
        b3 = self._add_card(engine, "Savannah Lions", owner="B", zone="battlefield", ref="B3")
        b4 = self._add_card(engine, "Elite Vanguard", owner="B", zone="battlefield", ref="B4")
        land = self._add_card(engine, "Plains", owner="B", zone="battlefield", ref="L1")

        # Self exclusion
        with self.assertRaises(GameRuleError):
            announce_angel_of_serenity_targets(engine, source_identity=angel_id, target_refs=[angel.ref], actor="A")
        # Max three
        with self.assertRaises(GameRuleError):
            announce_angel_of_serenity_targets(
                engine, source_identity=angel_id, target_refs=[b1.ref, b2.ref, b3.ref, b4.ref], actor="A"
            )
        # Duplicate
        with self.assertRaises(GameRuleError):
            announce_angel_of_serenity_targets(
                engine, source_identity=angel_id, target_refs=[b1.ref, b1.ref], actor="A"
            )
        # Non-creature
        with self.assertRaises(GameRuleError):
            announce_angel_of_serenity_targets(engine, source_identity=angel_id, target_refs=[land.ref], actor="A")

    def test_angel_of_serenity_leaves_before_etb_exiles_indefinitely_and_died_target_illegal(self):
        session = self._session(104)
        engine = session.engine
        angel = self._add_card(engine, "Angel of Serenity", owner="A", zone="battlefield", ref="ANGEL-EARLY")
        angel_id = self._identity(angel)
        survives = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="SURV")
        dies = self._add_card(engine, "Savannah Lions", owner="C", zone="battlefield", ref="DIES")

        bindings = announce_angel_of_serenity_targets(
            engine, source_identity=angel_id, target_refs=[survives.ref, dies.ref], actor="A"
        )
        # Angel leaves battlefield before ETB resolves -> LTB fires first and returns nothing
        ZoneTransitionOwner(engine).move_cards_simultaneously(((angel.object_id, "graveyard"),), reason="bounce")
        early_ltb = resolve_angel_of_serenity_ltb(engine, source_identity=angel_id, controller="A")
        self.assertEqual((), early_ltb)

        # Target `dies` dies before ETB resolves -> new graveyard incarnation is illegal (2013-01-24)
        ZoneTransitionOwner(engine).move_cards_simultaneously(((dies.object_id, "graveyard"),), reason="killed")

        etb = resolve_angel_of_serenity_etb(
            engine, source_identity=angel_id, controller="A", target_bindings=bindings, exile_choice=True
        )
        self.assertEqual((survives.ref,), etb.exiled_refs)
        self.assertEqual((dies.ref,), etb.illegal_target_refs)
        self.assertEqual("exile", engine.state.cards[survives.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[dies.object_id].zone)

    def test_angel_of_serenity_ltb_ignores_card_that_left_and_reentered_exile(self):
        session = self._session(105)
        engine = session.engine
        angel = self._add_card(engine, "Angel of Serenity", owner="A", zone="battlefield", ref="ANGEL-INC")
        angel_id = self._identity(angel)
        stay = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="STAY")
        reexiled = self._add_card(engine, "Runeclaw Bear", owner="C", zone="battlefield", ref="REEX")

        bindings = announce_angel_of_serenity_targets(
            engine, source_identity=angel_id, target_refs=[stay.ref, reexiled.ref], actor="A"
        )
        resolve_angel_of_serenity_etb(
            engine, source_identity=angel_id, controller="A", target_bindings=bindings, exile_choice=True
        )
        # Reexiled leaves exile (to graveyard) then re-enters exile as a NEW incarnation
        ZoneTransitionOwner(engine).move_cards_simultaneously(((reexiled.object_id, "graveyard"),), reason="processed")
        ZoneTransitionOwner(engine).move_cards_simultaneously(((reexiled.object_id, "exile"),), reason="re-exiled")

        returned = resolve_angel_of_serenity_ltb(engine, source_identity=angel_id, controller="A")
        self.assertEqual((stay.ref,), returned)
        self.assertEqual("hand", engine.state.cards[stay.object_id].zone)
        self.assertEqual("exile", engine.state.cards[reexiled.object_id].zone)

    # ------------------------------------------------------------------
    # 2. Day of the Dragons
    # ------------------------------------------------------------------

    def test_day_of_the_dragons_positive_counts_tokens_and_returns_under_controller(self):
        session = self._session(201)
        engine = session.engine
        day = self._add_card(engine, "Day of the Dragons", owner="A", zone="battlefield", ref="DAY-1")
        day_id = self._identity(day)
        own = self._add_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="OWN-BEAR")
        # Stolen opponent creature controlled by A
        stolen = self._add_card(engine, "Savannah Lions", owner="B", controller="A", zone="battlefield", ref="STOLEN")
        # Opponent creature NOT controlled by A
        opp_bear = self._add_card(engine, "Runeclaw Bear", owner="B", zone="battlefield", ref="OPP-BEAR")
        # Token creature controlled by A
        tok_ids = create_tokens(
            engine,
            "A",
            name="Soldier",
            quantity=1,
            characteristics={"type_line": "Token Creature — Soldier", "colors": ["W"], "power": "1", "toughness": "1"},
            reason="setup token",
        )
        self.assertEqual(1, len(tok_ids))

        etb = resolve_day_of_the_dragons_etb(engine, source_identity=day_id, controller="A")
        self.assertEqual(3, etb.exiled_count)  # own + stolen + token
        self.assertEqual(3, len(etb.created_dragon_refs))
        self.assertEqual(2, len(etb.linked_identities))  # only nontoken cards linked!
        self.assertEqual("battlefield", engine.state.cards[opp_bear.object_id].zone)

        # Destroy one Dragon token before LTB -> all nontoken exiled cards STILL return (2017-11-17)
        one_dragon_oid = next(
            oid for oid, c in engine.state.cards.items() if c.ref == etb.created_dragon_refs[0]
        )
        ZoneTransitionOwner(engine).move_cards_simultaneously(((one_dragon_oid, "graveyard"),), reason="removed")

        # Add an opponent's Dragon -> must NOT be sacrificed by A's Day LTB
        opp_dragon = self._add_card(engine, "Demanding Dragon", owner="B", zone="battlefield", ref="OPP-DRAGON")

        ZoneTransitionOwner(engine).move_cards_simultaneously(((day.object_id, "graveyard"),), reason="disenchant")
        ltb = resolve_day_of_the_dragons_ltb(engine, source_identity=day_id, controller="A")
        self.assertEqual(2, len(ltb.sacrificed_dragon_refs))
        self.assertEqual({own.ref, stolen.ref}, set(ltb.returned_refs))
        self.assertEqual("battlefield", engine.state.cards[own.object_id].zone)
        self.assertEqual("battlefield", engine.state.cards[stolen.object_id].zone)
        # Returned under YOUR (A's) control, not B's!
        self.assertEqual("A", engine.state.cards[stolen.object_id].controller)
        self.assertEqual("B", engine.state.cards[stolen.object_id].owner)
        self.assertEqual("battlefield", engine.state.cards[opp_dragon.object_id].zone)

    def test_day_of_the_dragons_leaves_before_etb_sacrifices_existing_then_exiles_forever(self):
        session = self._session(202)
        engine = session.engine
        day = self._add_card(engine, "Day of the Dragons", owner="A", zone="battlefield", ref="DAY-EARLY")
        day_id = self._identity(day)
        old_dragon = self._add_card(engine, "Demanding Dragon", owner="A", zone="battlefield", ref="OLD-DRAGON")
        bear = self._add_card(engine, "Grizzly Bears", owner="A", zone="battlefield", ref="A-BEAR")

        # Day leaves before ETB resolves -> LTB fires first, sacrifices old Dragon, returns nothing
        ZoneTransitionOwner(engine).move_cards_simultaneously(((day.object_id, "graveyard"),), reason="disenchant")
        ltb = resolve_day_of_the_dragons_ltb(engine, source_identity=day_id, controller="A")
        self.assertEqual((old_dragon.ref,), ltb.sacrificed_dragon_refs)
        self.assertEqual((), ltb.returned_refs)

        # Then ETB resolves -> exiles bear forever, creates 1 Dragon token
        etb = resolve_day_of_the_dragons_etb(engine, source_identity=day_id, controller="A")
        self.assertEqual(1, etb.exiled_count)
        self.assertEqual(1, len(etb.created_dragon_refs))
        self.assertEqual("exile", engine.state.cards[bear.object_id].zone)

    def test_day_of_the_dragons_negative_empty_board(self):
        session = self._session(203)
        engine = session.engine
        day = self._add_card(engine, "Day of the Dragons", owner="A", zone="battlefield", ref="DAY-EMPTY")
        etb = resolve_day_of_the_dragons_etb(engine, source_identity=self._identity(day), controller="A")
        self.assertEqual(0, etb.exiled_count)
        self.assertEqual((), etb.created_dragon_refs)

    # ------------------------------------------------------------------
    # 3. Demanding Dragon
    # ------------------------------------------------------------------

    def test_demanding_dragon_positive_sacrifice_vs_damage(self):
        session = self._session(301)
        engine = session.engine
        dragon = self._add_card(engine, "Demanding Dragon", owner="A", zone="battlefield", ref="DEM-1")
        dragon_id = self._identity(dragon)
        b_bear = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="B-SAC")
        b_life_before = engine.state.players["B"].life

        # B chooses to sacrifice b_bear -> 0 damage
        res_sac = resolve_demanding_dragon_etb(
            engine,
            source_identity=dragon_id,
            controller="A",
            target_opponent="B",
            sacrifice_ref=b_bear.ref,
        )
        self.assertEqual(b_bear.ref, res_sac.sacrificed_ref)
        self.assertEqual(0, res_sac.damage_dealt)
        self.assertEqual("graveyard", engine.state.cards[b_bear.object_id].zone)
        self.assertEqual(b_life_before, engine.state.players["B"].life)

        # C has no creatures (or declines) -> takes 5 damage
        c_life_before = engine.state.players["C"].life
        res_dmg = resolve_demanding_dragon_etb(
            engine,
            source_identity=dragon_id,
            controller="A",
            target_opponent="C",
            sacrifice_ref=None,
        )
        self.assertIsNone(res_dmg.sacrificed_ref)
        self.assertEqual(DEMANDING_DRAGON_DAMAGE, res_dmg.damage_dealt)
        self.assertEqual(c_life_before - 5, engine.state.players["C"].life)

    def test_demanding_dragon_privacy_lki_and_negative_choices(self):
        session = self._session(302)
        engine = session.engine
        dragon = self._add_card(engine, "Demanding Dragon", owner="A", zone="battlefield", ref="DEM-2")
        dragon_id = self._identity(dragon)
        b_bear = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="B-ONLY")
        c_bear = self._add_card(engine, "Runeclaw Bear", owner="C", zone="battlefield", ref="C-ONLY")
        b_land = self._add_card(engine, "Mountain", owner="B", zone="battlefield", ref="B-LAND")

        packet = build_demanding_dragon_choice_packet(engine, controller="A", target_opponent="B")
        self.assertEqual(("B",), packet["visible_to"])
        self.assertEqual((b_bear.ref,), packet["legal_refs"])
        self.assertEqual(5, packet["damage_if_declined"])

        # Cannot sacrifice another player's creature or a non-creature
        with self.assertRaises(GameRuleError):
            resolve_demanding_dragon_etb(
                engine, source_identity=dragon_id, controller="A", target_opponent="B", sacrifice_ref=c_bear.ref
            )
        with self.assertRaises(GameRuleError):
            resolve_demanding_dragon_etb(
                engine, source_identity=dragon_id, controller="A", target_opponent="B", sacrifice_ref=b_land.ref
            )
        # Cannot target self for choice packet
        with self.assertRaises(GameRuleError):
            build_demanding_dragon_choice_packet(engine, controller="A", target_opponent="A")

        # Dragon leaves battlefield before resolution -> still deals 5 damage using LKI
        ZoneTransitionOwner(engine).move_cards_simultaneously(((dragon.object_id, "graveyard"),), reason="killed")
        b_life_before = engine.state.players["B"].life
        res = resolve_demanding_dragon_etb(
            engine, source_identity=dragon_id, controller="A", target_opponent="B", sacrifice_ref=None
        )
        self.assertEqual(5, res.damage_dealt)
        self.assertEqual(b_life_before - 5, engine.state.players["B"].life)

    # ------------------------------------------------------------------
    # 4. Malfegor
    # ------------------------------------------------------------------

    def test_malfegor_positive_apnap_order_and_simultaneous_sacrifice(self):
        session = self._session(401)
        engine = session.engine
        self._clear_hands(engine)
        # Active player is C (so APNAP opponent order for controller A is C, D, B!)
        engine.state.active_player = "C"

        self._add_card(engine, "Malfegor", owner="A", zone="battlefield", ref="MAL-1")
        self._add_card(engine, "Plains", owner="A", zone="hand", ref="H1")
        self._add_card(engine, "Mountain", owner="A", zone="hand", ref="H2")

        b1 = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="B-1")
        c1 = self._add_card(engine, "Grizzly Bears", owner="C", zone="battlefield", ref="C-1")
        c2 = self._add_card(engine, "Runeclaw Bear", owner="C", zone="battlefield", ref="C-2")
        c3 = self._add_card(engine, "Savannah Lions", owner="C", zone="battlefield", ref="C-3")
        # D has 0 creatures

        self.assertEqual(("C", "D", "B"), malfegor_apnap_opponents(engine, "A"))
        packets = build_malfegor_choice_packets(engine, controller="A", discarded_count=2)
        self.assertEqual(["C", "D", "B"], [p["recipient"] for p in packets])
        for p in packets:
            self.assertEqual((p["recipient"],), p["visible_to"])
        self.assertEqual([2, 0, 1], [p["required_count"] for p in packets])

        res = resolve_malfegor_etb(
            engine,
            controller="A",
            opponent_sacrifice_choices={
                "C": [c1.ref, c2.ref],
                "D": [],
                "B": [b1.ref],
            },
        )
        self.assertEqual(2, res.discarded_count)
        self.assertEqual(("C", "D", "B"), res.opponent_order)
        self.assertEqual("graveyard", engine.state.cards[b1.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[c1.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[c2.object_id].zone)
        self.assertEqual("battlefield", engine.state.cards[c3.object_id].zone)
        self.assertEqual([], engine.state.players["A"].zones["hand"])

    def test_malfegor_negative_empty_hand_and_invalid_choices(self):
        session = self._session(402)
        engine = session.engine
        self._clear_hands(engine)

        b1 = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="MB1")
        # Empty hand -> 0 discarded, 0 sacrificed
        res0 = resolve_malfegor_etb(engine, controller="A", opponent_sacrifice_choices={})
        self.assertEqual(0, res0.discarded_count)
        self.assertEqual("battlefield", engine.state.cards[b1.object_id].zone)

        # Wrong count or wrong controller rejected
        self._add_card(engine, "Plains", owner="A", zone="hand", ref="MH1")
        c1 = self._add_card(engine, "Runeclaw Bear", owner="C", zone="battlefield", ref="MC1")
        with self.assertRaises(GameRuleError):
            resolve_malfegor_etb(engine, controller="A", opponent_sacrifice_choices={"B": [], "C": [c1.ref]})
        # Reload hand because discard already committed
        self._add_card(engine, "Plains", owner="A", zone="hand", ref="MH2")
        with self.assertRaises(GameRuleError):
            resolve_malfegor_etb(engine, controller="A", opponent_sacrifice_choices={"B": [c1.ref], "C": [c1.ref]})

    # ------------------------------------------------------------------
    # 5. Opportunistic Dragon
    # ------------------------------------------------------------------

    def test_opportunistic_dragon_positive_human_and_artifact_lock(self):
        session = self._session(501)
        engine = session.engine
        dragon = self._add_card(engine, "Opportunistic Dragon", owner="A", zone="battlefield", ref="OPP-D1")
        dragon_id = self._identity(dragon)
        human = self._add_card(engine, "Elite Vanguard", owner="B", zone="battlefield", ref="B-HUMAN")
        artifact = self._add_card(engine, "Sol Ring", owner="C", zone="battlefield", ref="C-RING")
        bear = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield", ref="B-BEAR")
        own_human = self._add_card(engine, "Savannah Lions", owner="A", zone="battlefield", ref="A-CAT")

        self.assertTrue(is_legal_opportunistic_target(engine, human, controller="A"))
        self.assertTrue(is_legal_opportunistic_target(engine, artifact, controller="A"))
        self.assertFalse(is_legal_opportunistic_target(engine, bear, controller="A"))
        self.assertFalse(is_legal_opportunistic_target(engine, own_human, controller="A"))

        lock = resolve_opportunistic_dragon_etb(
            engine, source_identity=dragon_id, controller="A", target_ref=human.ref
        )
        self.assertIsNotNone(lock)
        assert lock is not None
        self.assertTrue(is_opportunistic_lock_active(engine, lock))
        self.assertEqual("A", self._effective_controller(engine, human))
        self.assertTrue(self._has_remove_all_abilities(engine, human))
        self.assertTrue(opportunistic_blocks_attack_or_block(engine, human))

        # Artifact lock also works
        lock_art = resolve_opportunistic_dragon_etb(
            engine, source_identity=dragon_id, controller="A", target_ref=artifact.ref
        )
        self.assertIsNotNone(lock_art)
        self.assertEqual("A", self._effective_controller(engine, artifact))
        self.assertTrue(self._has_remove_all_abilities(engine, artifact))

    def test_opportunistic_dragon_leaves_before_etb_does_nothing(self):
        session = self._session(502)
        engine = session.engine
        dragon = self._add_card(engine, "Opportunistic Dragon", owner="A", zone="battlefield", ref="OPP-EARLY")
        dragon_id = self._identity(dragon)
        human = self._add_card(engine, "Elite Vanguard", owner="B", zone="battlefield", ref="EARLY-H")

        ZoneTransitionOwner(engine).move_cards_simultaneously(((dragon.object_id, "graveyard"),), reason="killed")
        lock = resolve_opportunistic_dragon_etb(
            engine, source_identity=dragon_id, controller="A", target_ref=human.ref
        )
        self.assertIsNone(lock)
        self.assertEqual("B", self._effective_controller(engine, human))
        self.assertFalse(self._has_remove_all_abilities(engine, human))
        self.assertFalse(opportunistic_blocks_attack_or_block(engine, human))

    def test_opportunistic_dragon_persists_through_controller_change_ability_loss_and_expires_on_leave(self):
        session = self._session(503)
        engine = session.engine
        dragon = self._add_card(engine, "Opportunistic Dragon", owner="A", zone="battlefield", ref="OPP-PERSIST")
        dragon_id = self._identity(dragon)
        human = self._add_card(engine, "Elite Vanguard", owner="B", zone="battlefield", ref="PERSIST-H")

        lock = resolve_opportunistic_dragon_etb(
            engine, source_identity=dragon_id, controller="A", target_ref=human.ref
        )
        assert lock is not None

        # Another player gains control of Opportunistic Dragon AND strips its abilities (2019-10-04)
        engine.change_control(dragon.object_id, "C", reason="stolen dragon")
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=engine._next_ref("CE"),
                source_id=dragon.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation(op="remove_all_abilities", value=None),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(dragon_id,),
            ),
        )
        # Lock MUST remain active!
        self.assertTrue(is_opportunistic_lock_active(engine, lock))
        self.assertEqual("A", self._effective_controller(engine, human))
        self.assertTrue(self._has_remove_all_abilities(engine, human))
        self.assertTrue(opportunistic_blocks_attack_or_block(engine, human))

        # Another player gains control of the kidnapped Human -> still loses abilities & can't attack/block!
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=engine._next_ref("CE"),
                source_id="other-theft",
                layer=Layer.CONTROL,
                sublayer="2",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation(op="set_controller", value="D"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(self._identity(human),),
            ),
        )
        self.assertEqual("D", self._effective_controller(engine, human))
        self.assertTrue(self._has_remove_all_abilities(engine, human))
        self.assertTrue(opportunistic_blocks_attack_or_block(engine, human))

        # Opportunistic Dragon leaves battlefield -> ALL three parts expire immediately!
        ZoneTransitionOwner(engine).move_cards_simultaneously(((dragon.object_id, "exile"),), reason="left")
        self.assertFalse(is_opportunistic_lock_active(engine, lock))
        self.assertEqual((), active_opportunistic_locks(engine, human))
        self.assertFalse(self._has_remove_all_abilities(engine, human))
        self.assertFalse(opportunistic_blocks_attack_or_block(engine, human))

    # ------------------------------------------------------------------
    # Replay hash determinism
    # ------------------------------------------------------------------

    def test_replay_hash_determinism_across_independent_sessions(self):
        from copy import deepcopy
        from quorune.model import GameState

        base = self._session(777)
        base.engine.state.game_id = "p2-fly-etb-replay-check"
        self._clear_hands(base.engine)
        angel = self._add_card(base.engine, "Angel of Serenity", owner="A", zone="battlefield", ref="R-ANGEL")
        day = self._add_card(base.engine, "Day of the Dragons", owner="A", zone="battlefield", ref="R-DAY")
        dem = self._add_card(base.engine, "Demanding Dragon", owner="A", zone="battlefield", ref="R-DEM")
        opp_d = self._add_card(base.engine, "Opportunistic Dragon", owner="A", zone="battlefield", ref="R-OPPD")
        self._add_card(base.engine, "Plains", owner="A", zone="hand", ref="R-H1")
        b_bear = self._add_card(base.engine, "Grizzly Bears", owner="B", zone="battlefield", ref="R-BB")
        c_human = self._add_card(base.engine, "Elite Vanguard", owner="C", zone="battlefield", ref="R-CH")
        c_bear = self._add_card(base.engine, "Runeclaw Bear", owner="C", zone="battlefield", ref="R-CB")
        d_grave = self._add_card(base.engine, "Savannah Lions", owner="D", zone="graveyard", ref="R-DG")
        snapshot = base.engine.state.to_dict(include_ephemeral=False)
        before_hash = authoritative_state_hash(base.engine.state)

        def run_sequence():
            session = self._session(777)
            session.engine.state = GameState.from_dict(deepcopy(snapshot))
            engine = session.engine

            bindings = announce_angel_of_serenity_targets(
                engine, source_identity=self._identity(angel), target_refs=[d_grave.ref], actor="A"
            )
            resolve_angel_of_serenity_etb(
                engine, source_identity=self._identity(angel), controller="A", target_bindings=bindings
            )
            resolve_opportunistic_dragon_etb(
                engine, source_identity=self._identity(opp_d), controller="A", target_ref=c_human.ref
            )
            resolve_demanding_dragon_etb(
                engine, source_identity=self._identity(dem), controller="A", target_opponent="B", sacrifice_ref=None
            )
            # c_human is now controlled by A (Layer 2), so C must sacrifice c_bear instead!
            resolve_malfegor_etb(
                engine,
                controller="A",
                opponent_sacrifice_choices={"B": [b_bear.ref], "C": [c_bear.ref]},
            )
            resolve_day_of_the_dragons_etb(engine, source_identity=self._identity(day), controller="A")
            resolve_angel_of_serenity_ltb(engine, source_identity=self._identity(angel), controller="A")

            after_hash = authoritative_state_hash(engine.state)
            self.assertNotEqual(before_hash, after_hash)
            reloaded = GameState.from_dict(engine.state.to_dict(include_ephemeral=False))
            self.assertEqual(after_hash, authoritative_state_hash(reloaded))
            return after_hash

        self.assertEqual(run_sequence(), run_sequence())


if __name__ == "__main__":
    unittest.main()
