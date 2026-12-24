from __future__ import annotations

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.abilities import parse_activated_abilities
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import SimpleEnchantSpec
from quorune.block_capacity_model import BlockCapacitySpec
from quorune.declaration_costs import DeclarationCost, lock_declaration_payment
from quorune.declaration_fragments import DeclarationRestrictionTemplate
from quorune.declaration_restriction_evaluation import (
    _option_uses_constraint,
    evaluate_declaration_restrictions,
)
from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect
from quorune.model import CombatState
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.temporary_declaration_restrictions import (
    CurrentDeclarationRestriction,
    temporary_declaration_restriction,
)
from quorune.rules.block_prohibitions import block_prohibition_verdict
from unittest.mock import patch
from native_database_fixture import native_database_teardown


def _tap_colorless_ability() -> dict:
    ability = parse_activated_abilities(
        card_name="Fixture colorless source",
        oracle_text="{T}: Add {C}.",
    )[0]
    modes = fixed_mana_modes_from_effect(ability.effect_text)
    assert modes is not None
    return replace(ability, fixed_mana_outputs=modes).to_dict()


_TAP_COLORLESS = _tap_colorless_ability()


class RulesRW509BlockerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_combat_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 6
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        keywords: tuple[str, ...] = (),
        extra_fragments: tuple = (),
        power: str = "2",
        toughness: str = "2",
    ):
        fragments = [
            *compiled_declaration_fragments(name, oracle_text),
            *(ability_fragment_to_dict(f) for f in extra_fragments),
        ]
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": fragments,
                "power": power,
                "toughness": toughness,
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def colorless_land(engine, seat: str):
        ref = engine.create_token(
            seat,
            name="Ghost Town",
            characteristics={
                "type_line": "Token Land",
                "oracle_text": "{T}: Add {C}.",
                "activated_abilities": [_TAP_COLORLESS],
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_rw509_1b_block_opponents_of_matches_domain_and_direct_pair_legality(self):
        session = self.make_combat_session(5090101, players=3)
        engine = session.engine
        attacker = self.creature(engine, "A", "Protected Attacker")
        own_blocker = self.creature(engine, "B", "Controller Own Blocker")
        opp_blocker = self.creature(engine, "C", "Opponent Blocker")

        template = temporary_declaration_restriction("unblockable")
        participant = CurrentDeclarationRestriction(
            participant_id="test:block-opponents-of",
            source=attacker,
            template=template,
            block_opponents_of="B",
        )
        with patch(
            "quorune.declaration_restriction_evaluation.current_declaration_restrictions",
            return_value=(participant,),
        ), patch(
            "quorune.rules.block_prohibitions.current_declaration_restrictions",
            return_value=(participant,),
        ):
            # Direct pair check matches domain evaluation.
            self.assertIsNone(block_prohibition_verdict(engine, attacker, own_blocker))
            self.assertIsNotNone(block_prohibition_verdict(engine, attacker, opp_blocker))

            domains, _, _ = evaluate_declaration_restrictions(
                engine,
                "block",
                {
                    own_blocker.ref: (attacker.ref,),
                    opp_blocker.ref: (attacker.ref,),
                },
            )
            self.assertEqual((attacker.ref,), domains.get(own_blocker.ref))
            self.assertNotIn(opp_blocker.ref, domains)

    def test_rw509_1b_attached_option_uses_constraint_targets_enchanted_creature(self):
        session = self.make_combat_session(5090102, players=2)
        engine = session.engine
        attacker = self.creature(engine, "A", "Enchanted Attacker")
        aura_ref = engine.create_token(
            "A",
            name="Evasion Aura",
            characteristics={
                "type_line": "Token Enchantment — Aura",
                "ability_fragments": [ability_fragment_to_dict(SimpleEnchantSpec("creature"))],
            },
            aura_target_ref=attacker.ref,
        )[0]
        aura = engine._resolve_object("A", aura_ref, zones={"battlefield"})
        loose_source = self.creature(engine, "A", "Unattached Source")

        template = DeclarationRestrictionTemplate(
            template_id="attached-maximum-blockers-v1",
            declarations=("block",),
            scope="attached_option",
            mode="maximum_option_uses",
            count=1,
        )
        constraint = _option_uses_constraint(
            engine, "block", "aura:0", aura, template
        )
        self.assertIsNotNone(constraint)
        self.assertEqual(attacker.ref, constraint.option)
        self.assertNotEqual(aura.ref, constraint.option)
        self.assertIn("Enchanted Attacker", constraint.label)

        self.assertIsNone(
            _option_uses_constraint(engine, "block", "aura:1", loose_source, template)
        )

    def test_rw509_1d_lock_declaration_payment_deduplicates_per_blocker_only(self):
        # Multi-blocker paying global / self / attached block tax pays once per blocker.
        global_a1 = DeclarationCost("block-cost:global:T1:0:B1:A1", "B1", "A1", "B", (("GENERIC", 1),), "T1")
        global_a2 = DeclarationCost("block-cost:global:T1:0:B1:A2", "B1", "A2", "B", (("GENERIC", 1),), "T1")
        global_other_src = DeclarationCost("block-cost:global:T2:0:B1:A1", "B1", "A1", "B", (("GENERIC", 1),), "T2")
        global_b2 = DeclarationCost("block-cost:global:T1:0:B2:A1", "B2", "A1", "B", (("GENERIC", 1),), "T1")
        self_a1 = DeclarationCost("block-cost:self:B1:0:B1:A1", "B1", "A1", "B", (("GENERIC", 2),), "B1")
        self_a2 = DeclarationCost("block-cost:self:B1:0:B1:A2", "B1", "A2", "B", (("GENERIC", 2),), "B1")
        att_a1 = DeclarationCost("block-cost:attached:AU1:0:B1:A1", "B1", "A1", "B", (("GENERIC", 1),), "AU1")
        att_a2 = DeclarationCost("block-cost:attached:AU1:0:B1:A2", "B1", "A2", "B", (("GENERIC", 1),), "AU1")
        # Future per-attacker block cost must NOT be deduplicated.
        per_atk_a1 = DeclarationCost("block-cost:source_option:A1:0:B1:A1", "B1", "A1", "B", (("GENERIC", 1),), "A1")
        per_atk_a2 = DeclarationCost("block-cost:source_option:A2:0:B1:A2", "B1", "A2", "B", (("GENERIC", 1),), "A2")

        req, selected, life, methods = lock_declaration_payment(
            (global_a1, global_a2, global_other_src, global_b2, self_a1, self_a2, att_a1, att_a2, per_atk_a1, per_atk_a2),
            {"B1": ("A1", "A2"), "B2": "A1"},
            payer="B",
        )
        # B1: global T1 (1) + global T2 (1) + self (2) + attached (1) + per_atk A1 (1) + per_atk A2 (1) = 7
        # B2: global T1 (1) = 1
        # Total = 8 (would have been 12 if double-charged per attacker edge).
        self.assertEqual(8, req["GENERIC"])
        self.assertEqual(0, life)
        self.assertEqual({}, methods)
        self.assertEqual(
            (
                global_a1,
                global_other_src,
                global_b2,
                self_a1,
                att_a1,
                per_atk_a1,
                per_atk_a2,
            ),
            selected,
        )

    def test_rw509_1d_multi_blocker_live_pays_block_tax_once_per_creature(self):
        session = self.make_combat_session(5090104, players=2)
        engine = session.engine
        angel = self.creature(
            engine,
            "A",
            "Attacking Tithe Angel",
            oracle_text=(
                "As long as this creature is attacking, creatures can't "
                "block unless their controller pays {1} for each of those "
                "creatures."
            ),
            keywords=("Haste",),
        )
        second_attacker = self.creature(engine, "A", "Second Attacker", keywords=("Haste",))
        multi_blocker = self.creature(
            engine,
            "B",
            "Double Blocker",
            extra_fragments=(BlockCapacitySpec(additional=1),),
        )
        land1 = self.colorless_land(engine, "B")
        land2 = self.colorless_land(engine, "B")

        engine.state.combat = CombatState(
            attackers={angel.object_id: "B", second_attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
            blocker_cursor=0,
        )
        angel.attacking = "B"
        second_attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        result = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "a": "block",
                "blocks": {multi_blocker.ref: [angel.ref, second_attacker.ref]},
                "pay": "auto",
            },
        )
        self.assertEqual(1, sum(1 for land in (land1, land2) if land.tapped))
        event = next(e for e in reversed(engine.state.events) if e.code == "combat.block")
        self.assertEqual({"GENERIC": 1}, event.details["requirements"])

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "multi-block-tax"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)

    def test_rw509_1b_evasion_gained_after_declaration_does_not_undo_block(self):
        session = self.make_combat_session(5090105, players=2)
        engine = session.engine
        attacker = self.creature(engine, "A", "Grounded Attacker")
        blocker = self.creature(engine, "B", "Ground Blocker")
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
            blocker_cursor=0,
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        result = scenario.accepted_action(self, session.act,
            "pilot:B", {"a": "block", "blocks": {blocker.ref: attacker.ref}}
        )
        attacker.temporary_keywords.append("Flying")
        self.assertEqual([blocker.object_id], engine.state.combat.blockers[attacker.object_id])
        self.assertEqual(attacker.object_id, blocker.blocking)

    def test_rw509_1c_costed_mandatory_blocker_not_forced_while_free_requirement_is(self):
        session = self.make_combat_session(5090106, players=2)
        engine = session.engine
        free_attacker = self.creature(
            engine,
            "A",
            "Must Be Blocked Attacker",
            oracle_text="Must Be Blocked Attacker must be blocked if able.",
        )
        other_attacker = self.creature(engine, "A", "Other Attacker")
        costed_blocker = self.creature(
            engine,
            "B",
            "Costed Mandatory Blocker",
            oracle_text=(
                "Costed Mandatory Blocker blocks each combat if able.\n"
                "Costed Mandatory Blocker can't block unless its controller pays {1}."
            ),
        )
        free_blocker = self.creature(engine, "B", "Free Blocker")
        self.colorless_land(engine, "B")

        engine.state.combat = CombatState(
            attackers={free_attacker.object_id: "B", other_attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
            blocker_cursor=0,
        )
        free_attacker.attacking = "B"
        other_attacker.attacking = "B"
        engine._issue_next_blocker()

        # Omitting the free requirement must be rejected.
        rejected = scenario.rejected_action_without_message(self, session.act, "pilot:B", {"a": "block", "blocks": {}})

        # Satisfying only the free requirement without paying for costed_blocker succeeds.
        accepted = scenario.accepted_action(self, session.act,
            "pilot:B",
            {"a": "block", "blocks": {free_blocker.ref: free_attacker.ref}},
        )
        # Read live state cards after the earlier rejected command rolled back state.
        self.assertIsNone(engine.state.cards[costed_blocker.object_id].blocking)
        self.assertEqual(
            free_attacker.object_id,
            engine.state.cards[free_blocker.object_id].blocking,
        )
