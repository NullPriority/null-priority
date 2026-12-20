from __future__ import annotations

import os
import sqlite3
import unittest

from quorune.rules.p2_combat_decl import (
    CAPABILITY_DAXOS_HIT_EXILE,
    CAPABILITY_GOBLIN_SPYMASTER,
    CAPABILITY_JESKAI_MANIFEST_PILE,
    CAPABILITY_LOCKE_MUG,
    CAPABILITY_ODRIC_BLOCK_CHOICE,
    CAPABILITY_SABIN_BLITZ_GY,
    DAXOS_OF_MELETIS_ORACLE_ID,
    FAMILY_ID,
    FAMILY_ORACLE_IDS,
    GOBLIN_SPYMASTER_ORACLE_ID,
    JESKAI_INFILTRATOR_ORACLE_ID,
    LOCKE_TREASURE_HUNTER_ORACLE_ID,
    ODRIC_MASTER_TACTICIAN_ORACLE_ID,
    SABIN_MASTER_MONK_ORACLE_ID,
    CardSnapshot,
    activate_odric_block_control,
    can_block_pair,
    can_cast_sabin,
    can_cast_with_daxos_permission,
    can_turn_up_manifested,
    cast_sabin_with_blitz,
    cast_with_locke_mug,
    daxos_combat_damage_trigger,
    goblin_spymaster_attack_requirements,
    goblin_spymaster_end_step_trigger,
    jeskai_infiltrator_combat_damage_trigger,
    locke_mug_attack_trigger,
    make_copy_without_blitz,
    odric_should_trigger,
    plan_strike_steps,
    project_manifested_for_viewer,
    replay_digest,
    resolve_sabin_blitz,
    sabin_blitz_dies_trigger,
    sabin_blitz_end_step_sacrifice,
    turn_up_manifested,
    validate_forced_attack_declaration,
    validate_odric_block_proposal,
)


def _spymaster(obj_id: str = "spy", controller: str = "p1") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Goblin Spymaster",
        oracle_id=GOBLIN_SPYMASTER_ORACLE_ID,
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Creature — Goblin Rogue",
        mana_cost="{2}{R}",
        mana_value=3,
        power=2,
        toughness=1,
        keywords=("First strike",),
        colors=("R",),
        capabilities=frozenset({CAPABILITY_GOBLIN_SPYMASTER}),
    )


def _odric(obj_id: str = "odric", controller: str = "p1") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Odric, Master Tactician",
        oracle_id=ODRIC_MASTER_TACTICIAN_ORACLE_ID,
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Legendary Creature — Human Soldier",
        mana_cost="{2}{W}{W}",
        mana_value=4,
        power=3,
        toughness=4,
        keywords=("First strike",),
        colors=("W",),
        capabilities=frozenset({CAPABILITY_ODRIC_BLOCK_CHOICE}),
    )


def _sabin(obj_id: str = "sabin", controller: str = "p1", zone: str = "hand") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Sabin, Master Monk",
        oracle_id=SABIN_MASTER_MONK_ORACLE_ID,
        owner=controller,
        controller=controller,
        zone=zone,
        type_line="Legendary Creature — Human Noble Monk",
        mana_cost="{4}{R}",
        mana_value=5,
        power=4,
        toughness=3,
        keywords=("Double strike", "Blitz"),
        colors=("R",),
        capabilities=frozenset({CAPABILITY_SABIN_BLITZ_GY}),
    )


def _daxos(obj_id: str = "daxos", controller: str = "p1") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Daxos of Meletis",
        oracle_id=DAXOS_OF_MELETIS_ORACLE_ID,
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Legendary Creature — Human Soldier",
        mana_cost="{1}{W}{U}",
        mana_value=3,
        power=2,
        toughness=2,
        colors=("U", "W"),
        capabilities=frozenset({CAPABILITY_DAXOS_HIT_EXILE}),
    )


def _jeskai(obj_id: str = "jeskai", owner: str = "p1", controller: str = "p1") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Jeskai Infiltrator",
        oracle_id=JESKAI_INFILTRATOR_ORACLE_ID,
        owner=owner,
        controller=controller,
        zone="battlefield",
        type_line="Creature — Human Monk",
        mana_cost="{2}{U}",
        mana_value=3,
        power=2,
        toughness=3,
        colors=("U",),
        capabilities=frozenset({CAPABILITY_JESKAI_MANIFEST_PILE}),
    )


def _locke(obj_id: str = "locke", controller: str = "p1", power: int = 2) -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name="Locke, Treasure Hunter",
        oracle_id=LOCKE_TREASURE_HUNTER_ORACLE_ID,
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Legendary Creature — Human Rogue",
        mana_cost="{1}{B}{R}",
        mana_value=3,
        power=power,
        toughness=3,
        colors=("B", "R"),
        capabilities=frozenset({CAPABILITY_LOCKE_MUG}),
    )


def _creature(
    obj_id: str,
    controller: str,
    *,
    power: int = 2,
    toughness: int = 2,
    keywords: tuple[str, ...] = (),
    tapped: bool = False,
    summoning_sick: bool = False,
    cant_attack: bool = False,
    cant_block: bool = False,
    has_defender: bool = False,
    attack_cost_required: bool = False,
    block_cost_required: bool = False,
    max_block_capacity: int = 1,
    zone: str = "battlefield",
    name: str | None = None,
    mana_cost: str = "{1}{G}",
    mana_value: int = 2,
) -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name=name or f"Bear-{obj_id}",
        oracle_id=f"test-{obj_id}",
        owner=controller,
        controller=controller,
        zone=zone,
        type_line="Creature — Bear",
        mana_cost=mana_cost,
        mana_value=mana_value,
        power=power,
        toughness=toughness,
        keywords=keywords,
        tapped=tapped,
        summoning_sick=summoning_sick,
        cant_attack=cant_attack,
        cant_block=cant_block,
        has_defender=has_defender,
        attack_cost_required=attack_cost_required,
        block_cost_required=block_cost_required,
        max_block_capacity=max_block_capacity,
    )


def _land(obj_id: str, owner: str, name: str = "Mountain") -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name=name,
        oracle_id=f"land-{obj_id}",
        owner=owner,
        controller=owner,
        zone="library",
        type_line="Basic Land — Mountain",
        mana_cost="",
        mana_value=0,
    )


def _sorcery(obj_id: str, owner: str, name: str = "Divination", mv: int = 3) -> CardSnapshot:
    return CardSnapshot(
        object_id=obj_id,
        logical_object_id=f"{obj_id}@1",
        name=name,
        oracle_id=f"sorc-{obj_id}",
        owner=owner,
        controller=owner,
        zone="library",
        type_line="Sorcery",
        mana_cost="{2}{U}",
        mana_value=mv,
    )


class TestP2CombatDecl(unittest.TestCase):
    # ------------------------------------------------------------------
    # Metadata / candidate287 DB alignment
    # ------------------------------------------------------------------
    def test_family_metadata_and_db_oracle_ids(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-combat-decl")
        self.assertEqual(len(FAMILY_ORACLE_IDS), 6)
        db_path = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if db_path and os.path.exists(db_path):
            con = sqlite3.connect(db_path)
            try:
                for name, expected_oid in FAMILY_ORACLE_IDS.items():
                    row = con.execute(
                        "SELECT oracle_id FROM cards WHERE name = ?", (name,)
                    ).fetchone()
                    self.assertIsNotNone(row, f"Missing card {name} in pinned DB")
                    self.assertEqual(row[0], expected_oid)
            finally:
                con.close()

    # ------------------------------------------------------------------
    # Shared Strike-Step Resolution (CR 510.4)
    # ------------------------------------------------------------------
    def test_strike_steps_first_double_and_ordinary(self) -> None:
        spy = _spymaster("spy", "p1")
        odric = _odric("odric", "p1")
        sabin = _sabin("sabin", "p1", zone="battlefield")
        daxos = _daxos("daxos", "p1")
        plan = plan_strike_steps([spy, odric, sabin, daxos])
        self.assertTrue(plan.first_strike_step_needed)
        self.assertEqual(plan.first_step_attackers, ("odric", "sabin", "spy"))
        self.assertEqual(plan.second_step_attackers, ("daxos", "sabin"))

        # If Sabin loses double strike between damage steps, it skips step 2.
        mid_kws = {
            "spy": frozenset({"first strike"}),
            "odric": frozenset({"first strike"}),
            "sabin": frozenset(),
            "daxos": frozenset(),
        }
        plan2 = plan_strike_steps([spy, odric, sabin, daxos], mid_combat_keywords=mid_kws)
        self.assertEqual(plan2.second_step_attackers, ("daxos",))

        # No first/double strike -> single ordinary damage step.
        plain = plan_strike_steps([daxos, _locke("locke", "p1")])
        self.assertFalse(plain.first_strike_step_needed)
        self.assertEqual(plain.first_step_attackers, ("daxos", "locke"))
        self.assertEqual(plain.second_step_attackers, ())

    # ------------------------------------------------------------------
    # 1. Goblin Spymaster
    # ------------------------------------------------------------------
    def test_goblin_spymaster_positive_negative_and_teams(self) -> None:
        spy = _spymaster("spy", "p1")
        # Controller's own end step -> does NOT trigger.
        self.assertIsNone(
            goblin_spymaster_end_step_trigger(spy, end_step_player="p1", token_object_id="tok1")
        )
        # 2HG teammate's end step -> does NOT trigger.
        teams = {"p1": "A", "p2": "A", "p3": "B", "p4": "B"}
        self.assertIsNone(
            goblin_spymaster_end_step_trigger(
                spy, end_step_player="p2", token_object_id="tok1", teams=teams
            )
        )
        # Eliminated opponent -> does NOT trigger.
        self.assertIsNone(
            goblin_spymaster_end_step_trigger(
                spy, end_step_player="p3", token_object_id="tok1", eliminated=("p3",), teams=teams
            )
        )
        # Active opponent -> creates 1/1 red Goblin token under opponent's control.
        tok = goblin_spymaster_end_step_trigger(
            spy, end_step_player="p3", token_object_id="tok1", teams=teams
        )
        self.assertIsNotNone(tok)
        assert tok is not None
        self.assertEqual(tok.controller, "p3")
        self.assertEqual((tok.power, tok.toughness, tok.colors), (1, 1, ("R",)))
        self.assertTrue(tok.is_token)
        self.assertTrue(tok.summoning_sick)

        # Next turn on p3's declare attackers: only able creatures are required.
        able = _creature("able", "p3")
        hasty = _creature("hasty", "p3", summoning_sick=True, keywords=("Haste",))
        tapped = _creature("tapped", "p3", tapped=True)
        sick = _creature("sick", "p3", summoning_sick=True)
        cant = _creature("cant", "p3", cant_attack=True)
        wall = _creature("wall", "p3", has_defender=True)
        taxed = _creature("taxed", "p3", attack_cost_required=True)
        bf = [spy, tok, able, hasty, tapped, sick, cant, wall, taxed]

        reqs = goblin_spymaster_attack_requirements("p3", bf)
        self.assertEqual([r.variable for r in reqs], ["able", "hasty"])
        ok, missing = validate_forced_attack_declaration("p3", ["able"], bf)
        self.assertFalse(ok)
        self.assertEqual(missing, ("hasty",))
        ok2, missing2 = validate_forced_attack_declaration("p3", ["able", "hasty"], bf)
        self.assertTrue(ok2)
        self.assertEqual(missing2, ())

    # ------------------------------------------------------------------
    # 2. Odric, Master Tactician
    # ------------------------------------------------------------------
    def test_odric_trigger_and_block_control(self) -> None:
        odric = _odric("odric", "p1")
        a1 = _creature("a1", "p1", keywords=("Flying",))
        a2 = _creature("a2", "p1", keywords=("Menace",))
        a3 = _creature("a3", "p1")
        daxos = _daxos("daxos", "p1")

        # Negative: only 2 other creatures attacking.
        self.assertFalse(odric_should_trigger(odric, [odric, a1, a2]))
        # Negative: Odric not attacking.
        self.assertFalse(odric_should_trigger(odric, [a1, a2, a3, daxos]))
        # Negative: 3rd other creature entered attacking after declaration.
        self.assertFalse(
            odric_should_trigger(
                odric, [odric, a1, a2, a3], entered_attacking_after_declaration=("a3",)
            )
        )

        # Positive: Odric + 3 other declared attackers.
        ctrl = activate_odric_block_control(odric, [odric, a1, a2, daxos], combat_id="c1")
        self.assertIsNotNone(ctrl)
        assert ctrl is not None
        self.assertFalse(ctrl.requires_all_block)

        b1 = _creature("b1", "p2", power=2)
        b2 = _creature("b2", "p2", power=3)
        b_other_seat = _creature("b3", "p3", power=2)
        b_taxed = _creature("btax", "p2", power=1, block_cost_required=True)
        bf = [odric, a1, a2, daxos, b1, b2, b_other_seat, b_taxed]
        attackers = {"odric": odric, "a1": a1, "a2": a2, "daxos": daxos}
        defenders = {"odric": "p2", "a1": "p2", "a2": "p2", "daxos": "p2"}

        # Choosing NO blockers at all is legal (ruling 2012-07-01).
        self.assertTrue(
            validate_odric_block_proposal(
                ctrl,
                combat_id="c1",
                proposer="p1",
                proposal={},
                attackers_by_id=attackers,
                attack_defender_by_attacker=defenders,
                battlefield_cards=bf,
            ).accepted
        )
        # Wrong proposer or expired combat rejected.
        self.assertEqual(
            validate_odric_block_proposal(
                ctrl, combat_id="c1", proposer="p2", proposal={},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
            "not_authorized_chooser",
        )
        self.assertEqual(
            validate_odric_block_proposal(
                ctrl, combat_id="c2", proposer="p1", proposal={},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
            "odric_expired_combat",
        )
        # Illegal blocks rejected: flying, Daxos power>=3, menace solo, wrong defending player.
        self.assertIn(
            "flying",
            validate_odric_block_proposal(
                ctrl, combat_id="c1", proposer="p1", proposal={"b1": ["a1"]},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
        )
        self.assertIn(
            "daxos_power_3_or_greater",
            validate_odric_block_proposal(
                ctrl, combat_id="c1", proposer="p1", proposal={"b2": ["daxos"]},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
        )
        self.assertIn(
            "menace_requires_two_blockers",
            validate_odric_block_proposal(
                ctrl, combat_id="c1", proposer="p1", proposal={"b1": ["a2"]},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
        )
        self.assertIn(
            "wrong_defending_player",
            validate_odric_block_proposal(
                ctrl, combat_id="c1", proposer="p1", proposal={"b3": ["odric"]},
                attackers_by_id=attackers, attack_defender_by_attacker=defenders, battlefield_cards=bf,
            ).reason,
        )
        # Declining optional block cost triggers reproposal_required (ruling 2012-07-01).
        refused = validate_odric_block_proposal(
            ctrl,
            combat_id="c1",
            proposer="p1",
            proposal={"btax": ["odric"]},
            attackers_by_id=attackers,
            attack_defender_by_attacker=defenders,
            battlefield_cards=bf,
            declined_block_cost_ids=("btax",),
        )
        self.assertFalse(refused.accepted)
        self.assertTrue(refused.reproposal_required)
        self.assertEqual(refused.declined_blockers, ("btax",))

        # Legal block: 2/2 blocks Daxos, 3/2 blocks Odric.
        ok = validate_odric_block_proposal(
            ctrl,
            combat_id="c1",
            proposer="p1",
            proposal={"b1": ["daxos"], "b2": ["odric"]},
            attackers_by_id=attackers,
            attack_defender_by_attacker=defenders,
            battlefield_cards=bf,
        )
        self.assertTrue(ok.accepted)

    # ------------------------------------------------------------------
    # 3. Sabin, Master Monk
    # ------------------------------------------------------------------
    def test_sabin_blitz_from_graveyard_and_copies(self) -> None:
        sabin = _sabin("sabin", "p1", zone="graveyard")
        fodder = _creature("fodder", "p1", zone="hand")
        drawn_card = _creature("top", "p1", zone="library")

        # Cannot cast Sabin from graveyard for regular cost.
        ok, reason = can_cast_sabin(
            sabin, seat="p1", use_blitz=False, is_main_phase_empty_stack=True, hand_card_ids=["fodder"]
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "graveyard_requires_blitz")

        # Cannot blitz without a discardable card in hand.
        ok, reason = can_cast_sabin(
            sabin, seat="p1", use_blitz=True, is_main_phase_empty_stack=True, hand_card_ids=[]
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "blitz_requires_discard_card")

        # Cast from graveyard via Blitz -> discard fodder, move to stack, resolve with haste.
        hand = [fodder]
        gy = [sabin]
        stack: list[CardSnapshot] = []
        bf: list[CardSnapshot] = []
        lib = [drawn_card]

        receipt = cast_sabin_with_blitz(
            sabin,
            seat="p1",
            turn_number=3,
            is_main_phase_empty_stack=True,
            hand=hand,
            discard_choice_id="fodder",
            graveyard=gy,
            stack=stack,
        )
        self.assertEqual(receipt.origin_zone, "graveyard")
        self.assertEqual(hand, [])
        self.assertIn(fodder, gy)
        self.assertIn(sabin, stack)

        resolve_sabin_blitz(sabin, receipt, stack=stack, battlefield=bf)
        self.assertIn(sabin, bf)
        self.assertTrue(sabin.has_keyword("haste"))
        self.assertFalse(sabin.summoning_sick)

        # Copy of blitzed Sabin does NOT inherit haste, death draw, or end-step sacrifice.
        copy_card = make_copy_without_blitz(sabin, new_object_id="sabin_copy", controller="p1")
        self.assertFalse(copy_card.has_keyword("haste"))
        copy_card.zone = "graveyard"
        self.assertIsNone(sabin_blitz_dies_trigger(copy_card, receipt, library=lib, hand=hand))

        # End-step sacrifice triggers dying draw privately for controller.
        self.assertTrue(sabin_blitz_end_step_sacrifice(receipt, battlefield=bf, graveyard=gy))
        self.assertIn(sabin, gy)
        drawn = sabin_blitz_dies_trigger(sabin, receipt, library=lib, hand=hand)
        self.assertIs(drawn, drawn_card)
        self.assertIn(drawn_card, hand)
        # Dying draw cannot fire twice.
        self.assertIsNone(sabin_blitz_dies_trigger(sabin, receipt, library=lib, hand=hand))
        # Second end-step sacrifice call is a no-op.
        self.assertFalse(sabin_blitz_end_step_sacrifice(receipt, battlefield=bf, graveyard=gy))

    # ------------------------------------------------------------------
    # 4. Daxos of Meletis
    # ------------------------------------------------------------------
    def test_daxos_evasion_and_combat_damage_exile_cast(self) -> None:
        daxos = _daxos("daxos", "p1")
        small = _creature("s2", "p2", power=2)
        big = _creature("b3", "p2", power=3)
        self.assertTrue(can_block_pair(daxos, small, battlefield_cards=[daxos, small])[0])
        self.assertEqual(
            can_block_pair(daxos, big, battlefield_cards=[daxos, big]),
            (False, "daxos_power_3_or_greater"),
        )

        # Noncombat / planeswalker / 0 damage do not trigger.
        lib = [_sorcery("spell1", "p2", mv=4), _land("land1", "p2")]
        exile: list[CardSnapshot] = []
        life = {"p1": 40, "p2": 40}
        self.assertFalse(
            daxos_combat_damage_trigger(
                daxos, target_kind="player", damaged_player="p2", damage_amount=2,
                is_combat=False, damaged_player_library=lib, exile=exile, life_totals=life, turn_number=2,
            ).triggered
        )
        self.assertFalse(
            daxos_combat_damage_trigger(
                daxos, target_kind="planeswalker", damaged_player="p2", damage_amount=2,
                is_combat=True, damaged_player_library=lib, exile=exile, life_totals=life, turn_number=2,
            ).triggered
        )

        # Hit 1: exiles MV 4 sorcery, gains 4 life, grants cast permission with any color.
        res1 = daxos_combat_damage_trigger(
            daxos, target_kind="player", damaged_player="p2", damage_amount=2,
            is_combat=True, damaged_player_library=lib, exile=exile, life_totals=life, turn_number=2,
        )
        self.assertTrue(res1.triggered)
        self.assertEqual(res1.life_gained, 4)
        self.assertEqual(life["p1"], 44)
        assert res1.permission is not None
        self.assertTrue(res1.permission.any_color_mana)
        self.assertEqual(
            can_cast_with_daxos_permission(
                res1.permission, actor="p1", current_turn=2, exile=exile, is_normal_timing_legal=True
            ),
            (True, "ok_any_color_mana"),
        )
        # Wrong caster / expired turn / illegal timing rejected.
        self.assertEqual(
            can_cast_with_daxos_permission(
                res1.permission, actor="p2", current_turn=2, exile=exile, is_normal_timing_legal=True
            )[1],
            "wrong_caster",
        )
        self.assertEqual(
            can_cast_with_daxos_permission(
                res1.permission, actor="p1", current_turn=3, exile=exile, is_normal_timing_legal=True
            )[1],
            "permission_expired",
        )
        self.assertEqual(
            can_cast_with_daxos_permission(
                res1.permission, actor="p1", current_turn=2, exile=exile, is_normal_timing_legal=False
            )[1],
            "illegal_timing",
        )

        # Hit 2: exiles a land -> 0 life gained, cannot be played (ruling 2013-09-15).
        res2 = daxos_combat_damage_trigger(
            daxos, target_kind="player", damaged_player="p2", damage_amount=2,
            is_combat=True, damaged_player_library=lib, exile=exile, life_totals=life, turn_number=2,
        )
        self.assertEqual(res2.life_gained, 0)
        assert res2.permission is not None
        self.assertEqual(
            can_cast_with_daxos_permission(
                res2.permission, actor="p1", current_turn=2, exile=exile, is_normal_timing_legal=True
            )[1],
            "cannot_play_land_with_daxos",
        )

        # Hit 3: empty library -> no exile, 0 life, no permission.
        res3 = daxos_combat_damage_trigger(
            daxos, target_kind="player", damaged_player="p2", damage_amount=2,
            is_combat=True, damaged_player_library=lib, exile=exile, life_totals=life, turn_number=2,
        )
        self.assertTrue(res3.triggered)
        self.assertIsNone(res3.exiled_card_id)
        self.assertIsNone(res3.permission)

    # ------------------------------------------------------------------
    # 5. Jeskai Infiltrator (Manifest Pile & Strict Privacy)
    # ------------------------------------------------------------------
    def test_jeskai_infiltrator_evasion_manifest_and_privacy(self) -> None:
        jeskai = _jeskai("jeskai", owner="p1", controller="p1")
        ally = _creature("ally", "p1")
        blocker = _creature("blk", "p2")

        # Solo -> unblockable; with another creature -> blockable.
        self.assertEqual(
            can_block_pair(jeskai, blocker, battlefield_cards=[jeskai, blocker]),
            (False, "jeskai_infiltrator_solo"),
        )
        self.assertTrue(
            can_block_pair(jeskai, blocker, battlefield_cards=[jeskai, ally, blocker])[0]
        )

        # Manifest both same-owner cards.
        top_spell = _sorcery("top_s", "p1", name="Secret Sorcery")
        bf = [jeskai]
        lib = [top_spell]
        exile: list[CardSnapshot] = []
        res = jeskai_infiltrator_combat_damage_trigger(
            jeskai,
            target_kind="player",
            damage_amount=2,
            is_combat=True,
            battlefield=bf,
            controller_library=lib,
            exile=exile,
            shuffle_seed="seed-42",
        )
        self.assertTrue(res.triggered)
        self.assertEqual(len(res.manifested_ids), 2)
        self.assertEqual(len(bf), 2)

        # Privacy: opponent sees NO card identity on either face-down permanent.
        for card in bf:
            opp_view = project_manifested_for_viewer(card, viewer="p2")
            self.assertNotIn("visible_identity", opp_view)
            self.assertEqual(opp_view["name"], "")
            self.assertEqual(opp_view["power"], 2)
            self.assertEqual(opp_view["toughness"], 2)
            self.assertEqual(opp_view["owner"], "p1")
            ctrl_view = project_manifested_for_viewer(card, viewer="p1")
            self.assertIn("visible_identity", ctrl_view)

        # Turning face up: creature card succeeds (even tapped), sorcery fails.
        jeskai.tapped = True
        self.assertTrue(can_turn_up_manifested(jeskai, actor="p1")[0])
        self.assertFalse(can_turn_up_manifested(top_spell, actor="p1")[0])
        self.assertTrue(turn_up_manifested(jeskai, actor="p1")[0])
        self.assertFalse(jeskai.face_down)
        self.assertTrue(jeskai.tapped)  # Tapped state preserved!

        # Ruling 18411: stolen Jeskai Infiltrator (owner=p2, controller=p1) exposes
        # ownership so p2 knows which manifested permanent is theirs, while NOT
        # seeing the identity of p1's library card.
        stolen = _jeskai("stolen", owner="p2", controller="p1")
        p1_top = _creature("p1_top", "p1", zone="library", name="Hidden Dragon")
        bf2 = [stolen]
        lib2 = [p1_top]
        exile2: list[CardSnapshot] = []
        jeskai_infiltrator_combat_damage_trigger(
            stolen, target_kind="player", damage_amount=2, is_combat=True,
            battlefield=bf2, controller_library=lib2, exile=exile2, shuffle_seed="seed-99",
        )
        p2_stolen_view = project_manifested_for_viewer(stolen, viewer="p2")
        p2_other_view = project_manifested_for_viewer(p1_top, viewer="p2")
        self.assertIn("visible_identity", p2_stolen_view)
        self.assertNotIn("visible_identity", p2_other_view)
        # p3 (neither owner nor controller) sees neither identity.
        self.assertNotIn("visible_identity", project_manifested_for_viewer(stolen, viewer="p3"))
        self.assertNotIn("visible_identity", project_manifested_for_viewer(p1_top, viewer="p3"))

        # Negative: left battlefield before resolution manifests only top library card.
        gone = _jeskai("gone", owner="p1", controller="p1")
        top2 = _creature("top2", "p1", zone="library")
        bf3: list[CardSnapshot] = []
        res_gone = jeskai_infiltrator_combat_damage_trigger(
            gone, target_kind="player", damage_amount=2, is_combat=True,
            battlefield=bf3, controller_library=[top2], exile=[], shuffle_seed="s",
        )
        self.assertEqual(res_gone.manifested_ids, ("top2",))

        # Negative: token copy of Jeskai ceases to exist in exile (CR 704.5d) and is not manifested.
        tok_jeskai = _jeskai("tok_j", owner="p1", controller="p1")
        tok_jeskai.is_token = True
        top3 = _creature("top3", "p1", zone="library")
        bf4: list[CardSnapshot] = [tok_jeskai]
        res_tok = jeskai_infiltrator_combat_damage_trigger(
            tok_jeskai, target_kind="player", damage_amount=2, is_combat=True,
            battlefield=bf4, controller_library=[top3], exile=[], shuffle_seed="s",
        )
        self.assertEqual(res_tok.manifested_ids, ("top3",))

    # ------------------------------------------------------------------
    # 6. Locke, Treasure Hunter (Evasion + Mug)
    # ------------------------------------------------------------------
    def test_locke_evasion_and_mug_multiplayer(self) -> None:
        locke = _locke("locke", "p1", power=2)
        equal_blk = _creature("eq", "p2", power=2)
        bigger_blk = _creature("big", "p2", power=3)
        self.assertTrue(can_block_pair(locke, equal_blk, battlefield_cards=[locke, equal_blk])[0])
        self.assertEqual(
            can_block_pair(locke, bigger_blk, battlefield_cards=[locke, bigger_blk]),
            (False, "locke_greater_power"),
        )
        # Pumping Locke allows blocking by power 3.
        locke_pumped = _locke("locke", "p1", power=3)
        self.assertTrue(
            can_block_pair(locke_pumped, bigger_blk, battlefield_cards=[locke_pumped, bigger_blk])[0]
        )

        # Mug in 4-player with p4 eliminated, 2 lands milled -> EXACTLY 1 Treasure!
        c1 = _land("l1", "p1")
        c2 = _creature("c2", "p2", zone="library")
        c3 = _land("l3", "p3")
        libs = {"p1": [c1], "p2": [c2], "p3": [c3], "p4": [_sorcery("dead", "p4")]}
        gys: dict[str, list[CardSnapshot]] = {"p1": [], "p2": [], "p3": [], "p4": []}
        bf = [locke]

        # Negative: not declared attacker.
        self.assertFalse(
            locke_mug_attack_trigger(
                locke, is_declared_attacker=False, active_seats=("p1", "p2", "p3", "p4"),
                active_player="p1", libraries=libs, graveyards=gys, battlefield=bf,
                turn_number=4, treasure_object_id="tr1", eliminated=("p4",),
            ).triggered
        )

        mug = locke_mug_attack_trigger(
            locke, is_declared_attacker=True, active_seats=("p1", "p2", "p3", "p4"),
            active_player="p1", libraries=libs, graveyards=gys, battlefield=bf,
            turn_number=4, treasure_object_id="tr1", eliminated=("p4",),
        )
        self.assertTrue(mug.triggered)
        self.assertEqual(mug.milled_by_player, (("p1", "l1"), ("p2", "c2"), ("p3", "l3")))
        self.assertEqual(mug.lands_milled_count, 2)
        self.assertTrue(mug.treasure_created)
        treasures = [c for c in bf if "Treasure" in c.type_line]
        self.assertEqual(len(treasures), 1)

        assert mug.permission is not None
        # Losing control of Locke does not revoke permission.
        locke.controller = "p2"
        # Cannot play a milled land.
        self.assertEqual(
            cast_with_locke_mug(
                mug.permission, actor="p1", card_object_id="l1",
                current_turn=4, graveyards=gys, is_normal_timing_legal=True,
            )[1],
            "cannot_play_land_with_locke",
        )
        # External permission does NOT consume Locke's cast.
        self.assertEqual(
            cast_with_locke_mug(
                mug.permission, actor="p1", card_object_id="c2",
                current_turn=4, graveyards=gys, is_normal_timing_legal=True,
                use_locke_permission=False,
            )[1],
            "ok_external_permission_unconsumed",
        )
        self.assertEqual(mug.permission.remaining_casts, 1)
        # Casting via Locke consumes the single cast.
        self.assertTrue(
            cast_with_locke_mug(
                mug.permission, actor="p1", card_object_id="c2",
                current_turn=4, graveyards=gys, is_normal_timing_legal=True,
            )[0]
        )
        self.assertEqual(
            cast_with_locke_mug(
                mug.permission, actor="p1", card_object_id="c2",
                current_turn=4, graveyards=gys, is_normal_timing_legal=True,
            )[1],
            "permission_already_consumed",
        )

    # ------------------------------------------------------------------
    # Replay Hash Determinism
    # ------------------------------------------------------------------
    def test_p2_combat_decl_replay_digest_determinism(self) -> None:
        def run_sequence(seed: str, *, include_land: bool = True) -> tuple[str, tuple[str, ...]]:
            jeskai = _jeskai("jeskai", owner="p1", controller="p1")
            top = _creature("top", "p1", zone="library", name="Top Creature")
            bf = [jeskai]
            lib = [top]
            exile: list[CardSnapshot] = []
            res = jeskai_infiltrator_combat_damage_trigger(
                jeskai, target_kind="player", damage_amount=2, is_combat=True,
                battlefield=bf, controller_library=lib, exile=exile, shuffle_seed=seed,
            )
            locke = _locke("locke", "p1")
            l1 = _land("l1", "p1") if include_land else _creature("l1", "p1", zone="library")
            l2 = _creature("c2", "p2", zone="library")
            libs = {"p1": [l1], "p2": [l2]}
            gys: dict[str, list[CardSnapshot]] = {"p1": [], "p2": []}
            mug = locke_mug_attack_trigger(
                locke, is_declared_attacker=True, active_seats=("p1", "p2"),
                active_player="p1", libraries=libs, graveyards=gys, battlefield=bf,
                turn_number=1, treasure_object_id="tr1",
            )
            events = [
                {"op": "jeskai_manifest", "ids": list(res.manifested_ids)},
                {"op": "locke_mug", "milled": list(mug.milled_by_player), "treasure": mug.treasure_created},
            ]
            snapshot = {
                "public_bf": [c.public_summary() for c in sorted(bf, key=lambda x: x.object_id)],
                "capabilities": [
                    CAPABILITY_GOBLIN_SPYMASTER,
                    CAPABILITY_ODRIC_BLOCK_CHOICE,
                    CAPABILITY_SABIN_BLITZ_GY,
                    CAPABILITY_DAXOS_HIT_EXILE,
                    CAPABILITY_JESKAI_MANIFEST_PILE,
                    CAPABILITY_LOCKE_MUG,
                ],
            }
            return replay_digest(events, snapshot), res.manifested_ids

        h1, ids1 = run_sequence("deterministic-seed-1")
        h2, ids2 = run_sequence("deterministic-seed-1")
        self.assertEqual(h1, h2)
        self.assertEqual(ids1, ids2)
        self.assertEqual(len(h1), 64)

        # Changing a material game outcome (land vs nonland milled) changes the replay digest.
        h_alt, _ = run_sequence("deterministic-seed-1", include_land=False)
        self.assertNotEqual(h1, h_alt)

        # Distinct shuffle seeds produce both valid permutations.
        seen_orders = {run_sequence(f"seed-{i}")[1] for i in range(16)}
        self.assertEqual(seen_orders, {("jeskai", "top"), ("top", "jeskai")})


if __name__ == "__main__":
    unittest.main()
