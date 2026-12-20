from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import quorune.maximum_hand_size as maximum_hand_size
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.damage_prevention_permission import (
    DamagePreventionPermissionSnapshot,
    ResolvedDamagePreventionProhibition,
)
from quorune.life_gain_permission import ResolvedLifeGainProhibition
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules import source_block_pairs, untap_permissions
from quorune.sacrifice_prohibition_model import (
    ResolvedSacrificeProhibition,
    sacrifice_is_prohibited,
)
from quorune.semantic_runtime import damage_permissions, life_prohibitions
from quorune.source_block_pair_model import ResolvedSourceBlockPair
from quorune.source_continuity import SourceContinuitySnapshot
from quorune.source_untap_rule_model import ResolvedSourceUntapRestraint


def _cost_reduction(timestamp: int = 1) -> ResolvedNextSpellCostReduction:
    return ResolvedNextSpellCostReduction(
        effect_id=f"e:cost-{timestamp}",
        source_id="src:medallion",
        timestamp=timestamp,
        controller="A",
        spell_query=ObjectQuerySpec(types_any=("instant",)),
        amount=1,
    )


class TestB3w7Cr61311Readers(unittest.TestCase):
    def test_b3w7_613_11_reader_sacrifice_prohibition_uses_queue(self) -> None:
        subject = ContinuousObjectIdentity("obj:perm", "obj:perm@1")
        other = ContinuousObjectIdentity("obj:perm", "obj:perm@2")
        prohibition = ResolvedSacrificeProhibition(
            effect_id="e:sac-1",
            timestamp=12,
            subject=subject,
        )
        replayed = ResolvedSacrificeProhibition.from_dict(prohibition.to_dict())
        self.assertEqual(prohibition, replayed)

        state = SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed])
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(sacrifice_is_prohibited(state, subject))
            self.assertFalse(sacrifice_is_prohibited(state, other))
            self.assertFalse(sacrifice_is_prohibited(SimpleNamespace(continuous_effects=()), subject))
        self.assertEqual(3, spy.call_count)

    def test_b3w7_613_11_reader_life_prohibitions_uses_queue(self) -> None:
        gain_rule = ResolvedLifeGainProhibition(
            effect_id="e:lg-gain",
            source_id="src:stigma",
            timestamp=10,
            controller="A",
            denied_players=("B",),
        )
        loss_rule = ResolvedLifeGainProhibition(
            effect_id="e:lg-loss",
            source_id="src:grace",
            timestamp=14,
            controller="A",
            denied_players=("A",),
            affected_player_relation="controller",
        )
        gain_replayed = ResolvedLifeGainProhibition.from_dict(gain_rule.to_dict())
        loss_replayed = ResolvedLifeGainProhibition.from_dict(loss_rule.to_dict())
        self.assertEqual(gain_rule, gain_replayed)
        self.assertEqual(loss_rule, loss_replayed)

        state = SimpleNamespace(
            continuous_effects=[loss_replayed, _cost_reduction(), object(), gain_replayed],
            players={},
        )
        host = SimpleNamespace(
            state=state,
            active_seats=("A", "B"),
            _semantic_event_sources=lambda *, zones: (),
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            snapshot = life_prohibitions.collect_life_gain_permissions(host)
        self.assertEqual(1, spy.call_count)
        self.assertEqual(("A", "B"), snapshot.denied_players)
        self.assertEqual(("A",), snapshot.denied_loss_players)
        self.assertFalse(snapshot.allows_gain("B"))
        self.assertFalse(snapshot.allows_gain("A"))
        self.assertFalse(snapshot.allows_loss("A"))
        self.assertTrue(snapshot.allows_loss("B"))

        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            denials = life_prohibitions._temporary_life_total_denials(host)
        self.assertEqual(1, spy.call_count)
        self.assertEqual({"A"}, denials)

    def test_b3w7_613_11_reader_damage_prevention_uses_queue(self) -> None:
        rule = ResolvedDamagePreventionProhibition(
            effect_id="e:dp-1",
            source_id="src:skullcrack",
            timestamp=18,
        )
        replayed = ResolvedDamagePreventionProhibition.from_dict(rule.to_dict())
        self.assertEqual(rule, replayed)

        host_on = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[_cost_reduction(), object(), replayed]),
            active_seats=("A", "B"),
            _semantic_event_sources=lambda *, zones: (),
        )
        host_off = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[_cost_reduction(), object()]),
            active_seats=("A", "B"),
            _semantic_event_sources=lambda *, zones: (),
        )
        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            snap_on = damage_permissions.collect_damage_prevention_permissions(host_on)
            snap_off = damage_permissions.collect_damage_prevention_permissions(host_off)
        self.assertEqual(2, spy.call_count)
        self.assertEqual(DamagePreventionPermissionSnapshot(all_damage=True), snap_on)
        self.assertEqual(DamagePreventionPermissionSnapshot(all_damage=False), snap_off)

    def test_b3w7_613_11_reader_untap_restraint_uses_queue_in_timestamp_order(self) -> None:
        src_a = ContinuousObjectIdentity("src:a", "src:a@1")
        src_b = ContinuousObjectIdentity("src:b", "src:b@1")
        tgt_a = ContinuousObjectIdentity("tgt:a", "tgt:a@1")
        tgt_b = ContinuousObjectIdentity("tgt:b", "tgt:b@1")
        tgt_gone = ContinuousObjectIdentity("tgt:gone", "tgt:gone@1")
        snap = SourceContinuitySnapshot(control_epoch=0, untap_epoch=0, phase_epoch=0)

        early = ResolvedSourceUntapRestraint(
            effect_id="e:untap-early",
            timestamp=5,
            duration_source=src_a,
            duration_history=snap,
            locked_objects=(tgt_a,),
        )
        late = ResolvedSourceUntapRestraint(
            effect_id="e:untap-late",
            timestamp=25,
            duration_source=src_b,
            duration_history=snap,
            locked_objects=(tgt_b,),
        )
        stale = ResolvedSourceUntapRestraint(
            effect_id="e:untap-stale",
            timestamp=15,
            duration_source=src_a,
            duration_history=snap,
            locked_objects=(tgt_gone,),
        )
        early_replayed = ResolvedSourceUntapRestraint.from_dict(early.to_dict())
        late_replayed = ResolvedSourceUntapRestraint.from_dict(late.to_dict())
        self.assertEqual(early, early_replayed)
        self.assertEqual(late, late_replayed)

        cards = {
            "src:a": SimpleNamespace(object_id="src:a", ref="ra", controller="A"),
            "src:b": SimpleNamespace(object_id="src:b", ref="rb", controller="B"),
            "tgt:a": SimpleNamespace(object_id="tgt:a", logical_object_id="tgt:a@1", zone="battlefield", phased_out=False),
            "tgt:b": SimpleNamespace(object_id="tgt:b", logical_object_id="tgt:b@1", zone="battlefield", phased_out=False),
            "tgt:gone": SimpleNamespace(object_id="tgt:gone", logical_object_id="tgt:gone@1", zone="graveyard", phased_out=False),
        }
        # Deliberately reverse journal order: late before early.
        state = SimpleNamespace(
            cards=cards,
            continuous_effects=[late_replayed, _cost_reduction(), stale, object(), early_replayed],
        )
        host = SimpleNamespace(state=state)

        with patch(
            "quorune.control_effects.source_untap_restraint_is_current",
            side_effect=lambda _state, eff: eff.effect_id != "e:untap-stale",
        ), patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            participations = list(untap_permissions.resolved_restraint_step_participations(host))

        self.assertEqual(1, spy.call_count)
        self.assertEqual(
            ["e:untap-early:tgt:a", "e:untap-late:tgt:b"],
            [p.participation_id for p in participations],
        )

    def test_b3w7_613_11_reader_source_block_pairs_uses_queue_in_timestamp_order(self) -> None:
        atk_1 = SimpleNamespace(object_id="atk:1", logical_object_id="atk:1@1", ref="a1", zone="battlefield", phased_out=False)
        atk_2 = SimpleNamespace(object_id="atk:2", logical_object_id="atk:2@1", ref="a2", zone="battlefield", phased_out=False)
        blk_1 = SimpleNamespace(object_id="blk:1", logical_object_id="blk:1@1", ref="b1", zone="battlefield", phased_out=False)
        blk_2 = SimpleNamespace(object_id="blk:2", logical_object_id="blk:2@1", ref="b2", zone="battlefield", phased_out=False)
        blk_other_incarnation = SimpleNamespace(object_id="blk:1", logical_object_id="blk:1@2", ref="b1", zone="battlefield", phased_out=False)
        blk_phased = SimpleNamespace(object_id="blk:1", logical_object_id="blk:1@1", ref="b1", zone="battlefield", phased_out=True)

        prohibit = ResolvedSourceBlockPair(
            effect_id="e:bp-prohibit",
            source_id="atk:1",
            timestamp=8,
            attacker=ContinuousObjectIdentity("atk:1", "atk:1@1"),
            blocker=ContinuousObjectIdentity("blk:1", "blk:1@1"),
            required=False,
        )
        req_early = ResolvedSourceBlockPair(
            effect_id="e:bp-req-early",
            source_id="atk:1",
            timestamp=9,
            attacker=ContinuousObjectIdentity("atk:1", "atk:1@1"),
            blocker=ContinuousObjectIdentity("blk:2", "blk:2@1"),
            required=True,
        )
        req_late = ResolvedSourceBlockPair(
            effect_id="e:bp-req-late",
            source_id="atk:2",
            timestamp=30,
            attacker=ContinuousObjectIdentity("atk:2", "atk:2@1"),
            blocker=ContinuousObjectIdentity("blk:1", "blk:1@1"),
            required=True,
        )
        prohibit_replayed = ResolvedSourceBlockPair.from_dict(prohibit.to_dict())
        req_early_replayed = ResolvedSourceBlockPair.from_dict(req_early.to_dict())
        req_late_replayed = ResolvedSourceBlockPair.from_dict(req_late.to_dict())
        self.assertEqual(prohibit, prohibit_replayed)
        self.assertEqual(req_early, req_early_replayed)
        self.assertEqual(req_late, req_late_replayed)

        state = SimpleNamespace(
            cards={"atk:1": atk_1, "atk:2": atk_2, "blk:1": blk_1, "blk:2": blk_2},
            combat=SimpleNamespace(attackers={"atk:1", "atk:2"}),
            continuous_effects=[req_late_replayed, _cost_reduction(), prohibit_replayed, object(), req_early_replayed],
        )

        with patch.object(
            maximum_hand_size,
            "collect_game_rule_effects",
            wraps=maximum_hand_size.collect_game_rule_effects,
        ) as spy:
            self.assertTrue(source_block_pairs.source_block_pair_prohibits(state, atk_1, blk_1))
            self.assertFalse(source_block_pairs.source_block_pair_prohibits(state, atk_1, blk_2))
            self.assertFalse(source_block_pairs.source_block_pair_prohibits(state, atk_1, blk_other_incarnation))
            self.assertFalse(source_block_pairs.source_block_pair_prohibits(state, atk_1, blk_phased))
            required = list(source_block_pairs.active_required_block_pairs(state))

        # Phased-out check short-circuits before calling the queue.
        self.assertEqual(4, spy.call_count)
        self.assertEqual(
            [("e:bp-req-early", "a1", "b2"), ("e:bp-req-late", "a2", "b1")],
            required,
        )


if __name__ == "__main__":
    unittest.main()
