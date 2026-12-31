"""Focused tests for neutral end-step counter placement with counter-bound death reward grants."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.bounty_counter_death_reward_templates import (
    counter_bound_death_reward_body_template,
    counter_bound_death_reward_template,
    counter_bound_death_reward_trigger_template,
)
from quorune.continuous_effect_values import ContinuousEffectDuration, ContinuousObjectIdentity
from quorune.counter_permission import (
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_placement import place_counters_on_refs
from quorune.counter_removal import (
    CounterRemoval,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement_effects import ReplacementClass, ReplacementEffect
from quorune.rules import bounty_counter_death_reward as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.trigger_processing import begin_pending_trigger_batch

TARGET_ORACLE_ID = "1e8d9d0c-185b-4149-9ec9-74a2f2fe8764"
EXACT_END_STEP_LINE = (
    "At the beginning of your end step, put a bounty counter on target creature an opponent controls. "
    'For as long as that creature has a bounty counter on it, it has "When this creature dies, '
    'each opponent draws a card and gains 2 life."'
)
EXACT_BODY = (
    "put a bounty counter on target creature an opponent controls. "
    'For as long as that creature has a bounty counter on it, it has "When this creature dies, '
    'each opponent draws a card and gains 2 life."'
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class BountyCounterDeathRewardUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings_bounty_counter_death_reward(self) -> None:
        compiled = counter_bound_death_reward_template(EXACT_END_STEP_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(target_schema, owner.opponent_creature_target_schema())
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.counter_bound_death_reward_effect(
                    controller="$controller",
                    counter_name="bounty",
                    draw_count=1,
                    life_gain=2,
                ),
            ),
        )
        self.assertEqual(
            owner.counter_bound_death_reward_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Curly quotes normalize identically.
        curly = EXACT_END_STEP_LINE.replace('"', "\u201c", 1).replace('"', "\u201d", 1)
        self.assertEqual(
            counter_bound_death_reward_template(curly, source_is_permanent=True),
            compiled,
        )

        # Generalized counter name, draw count, and life gain.
        generalized = counter_bound_death_reward_template(
            "At the beginning of your end step, put a prey counter on target creature an opponent controls. "
            'For as long as that creature has a prey counter on it, it has "When this creature dies, '
            'each opponent draws two cards and gains 3 life."',
            source_is_permanent=True,
        )
        self.assertIsNotNone(generalized)
        self.assertEqual(
            generalized[1],
            (
                owner.counter_bound_death_reward_effect(
                    controller="$controller",
                    counter_name="prey",
                    draw_count=2,
                    life_gain=3,
                ),
            ),
        )

        # Binding wrapper accepts only the exact battlefield controller end-step trigger.
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant=owner.VARIANT,
            event_condition=owner.end_step_condition(),
        )
        self.assertEqual(counter_bound_death_reward_trigger_template(good_binding, EXACT_BODY), compiled)
        self.assertEqual(counter_bound_death_reward_body_template(EXACT_BODY, source_is_permanent=True), compiled)

        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone=owner.ACTIVE_ZONE,
                variant=owner.VARIANT,
                event_condition=owner.end_step_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=owner.EVENT),
                active_zone="graveyard",
                variant=owner.VARIANT,
                event_condition=owner.end_step_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=owner.EVENT),
                active_zone=owner.ACTIVE_ZONE,
                variant="each end step",
                event_condition=owner.end_step_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value=owner.EVENT),
                active_zone=owner.ACTIVE_ZONE,
                variant=owner.VARIANT,
                event_condition={"all": [{"field": "step", "op": "eq", "value": "end_step"}]},
            ),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(counter_bound_death_reward_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent or unknown source_is_permanent fails closed.
        self.assertIsNone(counter_bound_death_reward_template(EXACT_END_STEP_LINE, source_is_permanent=False))
        self.assertIsNone(counter_bound_death_reward_template(EXACT_END_STEP_LINE, source_is_permanent=None))
        self.assertIsNone(counter_bound_death_reward_body_template(EXACT_BODY, source_is_permanent=False))

        # Nearby altered wordings fail closed.
        bad_clauses = (
            "",
            EXACT_END_STEP_LINE.replace("your end step", "each end step"),
            EXACT_END_STEP_LINE.replace("your end step", "your upkeep"),
            EXACT_END_STEP_LINE.replace("target creature an opponent controls", "target creature"),
            EXACT_END_STEP_LINE.replace("target creature an opponent controls", "target permanent an opponent controls"),
            EXACT_END_STEP_LINE.replace("has a bounty counter", "has a +1/+1 counter"),
            EXACT_END_STEP_LINE.replace("each opponent draws", "each of its controller's opponents draws"),
            EXACT_END_STEP_LINE.replace("draws a card", "may draw a card"),
            EXACT_END_STEP_LINE.replace("draws a card", "draws a cards"),
            EXACT_END_STEP_LINE.replace("draws a card", "draws two card"),
            EXACT_END_STEP_LINE.replace("gains 2 life", "loses 2 life"),
            EXACT_END_STEP_LINE.replace("gains 2 life", "gains X life"),
            EXACT_END_STEP_LINE + " Proliferate.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(counter_bound_death_reward_template(bad, source_is_permanent=True))

    def test_oracle_db_record_matches_neutral_template_bounty_counter_death_reward(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Oracle {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, ["Menace", EXACT_END_STEP_LINE])
        compiled = counter_bound_death_reward_template(lines[1], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.counter_bound_death_reward_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_spec_and_grant_record_mutation_invariants(self) -> None:
        effect = owner.counter_bound_death_reward_effect()
        target_schema = owner.opponent_creature_target_schema()
        base_program = {
            "event": owner.EVENT,
            "active_zone": owner.ACTIVE_ZONE,
            "ability_id": "test:end-step-counter-bound-death-reward",
            "event_condition": owner.end_step_condition(),
            "target_schema": target_schema,
            "cost_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.counter_bound_death_reward_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )

        # Every structural mutation on the program raises ValueError.
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "step", "op": "eq", "value": "end_step"}},
            {"target_schema": None},
            {"target_schema": {**target_schema, "controller_relation": "you"}},
            {"target_schema": {**target_schema, "count": 2}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.counter_bound_death_reward_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.counter_bound_death_reward_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Spec validation rejects malformed/non-normalized inputs.
        for bad_kwargs in (
            {"controller": ""},
            {"counter_name": ""},
            {"counter_name": " Bounty "},
            {"counter_name": "$counter"},
            {"draw_count": 0},
            {"draw_count": True},
            {"life_gain": 0},
            {"life_gain": False},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.counter_bound_death_reward_effect(**bad_kwargs)

        # Granted record round-trips cleanly and rejects mutated dicts.
        grant = owner.GrantedCounterDeathReward(
            effect_id="CE-1",
            source_id="src-1",
            timestamp=5,
            subject=ContinuousObjectIdentity("obj-1", "log-1"),
            counter_name="bounty",
            draw_count=1,
            life_gain=2,
        )
        self.assertIs(grant.duration, ContinuousEffectDuration.UNTIL_END_OF_GAME)
        encoded = grant.to_dict()
        self.assertEqual(owner.GrantedCounterDeathReward.from_dict(encoded), grant)
        for bad_grant in (
            {**encoded, "schema_version": 2},
            {**encoded, "schema_version": True},
            {**encoded, "effect_kind": "other"},
            {**encoded, "draw_count": 0},
            {**encoded, "life_gain": True},
            {**encoded, "extra": 1},
            {**encoded, "source_id": "$source"},
        ):
            with self.subTest(bad_grant=bad_grant):
                with self.assertRaises(ValueError):
                    owner.GrantedCounterDeathReward.from_dict(bad_grant)

        # Canonical child effects preserve ordered private draw then public opponent life gain.
        draw_eff, life_eff = owner.granted_death_reward_child_effects(draw_count=1, life_gain=2)
        self.assertEqual(draw_eff, {"op": "draw_each_player", "scope": "controller_opponents", "count": 1, "private": True})
        self.assertEqual(life_eff, {
            "op": "life", "public_life_gain_version": 1, "scope": "controller_opponents", "delta": 2,
        })

        # Unrelated capability programs return empty dependencies cleanly.
        self.assertEqual(
            owner.counter_bound_death_reward_runtime_dependencies(
                SimpleNamespace(**{**base_program, "effects": (), "capability_dependencies": ()})
            ),
            (),
        )


class BountyCounterDeathRewardMultiplayerTests(InheritedNativeFixture, unittest.TestCase):
    def _stage_four_seat_board(self, seed: int):
        game = self.session(seed)
        source = self.add(game.engine, "Generic Bound Commander", seat="A", ref="source-permanent")
        own_creature = self.add(game.engine, "Generic Bound Body", seat="A", ref="own-creature")
        victim = self.add(game.engine, "Generic Bound Mentor", seat="B", ref="victim-creature")
        noncreature = self.add(game.engine, "Generic Bound Plains", seat="B", ref="victim-land")

        # Put distinct private sentinel cards on top of each seat's library so draw
        # privacy is strictly verifiable across every seat packet.
        sentinels = {}
        for seat, card_name in (
            ("A", "Generic Bound Growth"),
            ("B", "Generic Bound Draw Loss"),
            ("C", "Generic Bound Discard Loss"),
            ("D", "Generic Bound Counter Sequence"),
        ):
            top_card = self.add(
                game.engine,
                card_name,
                seat=seat,
                zone="library",
                ref=f"sentinel-top-{seat}",
            )
            sentinels[seat] = top_card
        self.checkpoint(game)
        return game, source, own_creature, victim, noncreature, sentinels

    def test_death_waits_for_priority_and_uses_last_controller(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941109)
        engine = game.engine
        owner.resolve_place_counter_grant_death_reward(
            engine, owner.counter_bound_death_reward_effect(), actor="A",
            target_ref=victim.ref, source_card=source,
        )
        before = {s: (len(p.zones["hand"]), p.life) for s, p in game.state.players.items()}
        old_id = victim.logical_object_id
        engine.move_card(victim.object_id, "graveyard", semantic_events=True, reason="destroy")
        self.assertEqual(before, {s: (len(p.zones["hand"]), p.life) for s, p in game.state.players.items()})
        self.assertEqual(sum(len(batch.items) for batch in game.state.pending_trigger_batches), 1)
        begin_pending_trigger_batch(engine)
        trigger, = game.state.stack
        self.assertEqual((trigger.kind, trigger.controller), ("triggered_ability", "B"))
        self.assertEqual(trigger.context["source_logical_object_id"], old_id)
        engine._grant_priority(game.state.active_player)
        engine.pump()
        self.assertEqual(game.state.pending_decision.kind, "priority")
        self.assertEqual(before, {s: (len(p.zones["hand"]), p.life) for s, p in game.state.players.items()})
        self.checkpoint(game)
        self.resolve_top(game)
        for seat, (cards, life) in before.items():
            player = game.state.players[seat]
            self.assertEqual(len(player.zones["hand"]), cards + (0 if seat == "B" else 1))
            self.assertEqual(player.life, life + (0 if seat == "B" else 2))
        self.replay(game)

    def test_four_player_death_reward_privacy_and_replay(self) -> None:
        game, source, _own, victim, _land, sentinels = self._stage_four_seat_board(941101)
        effect = owner.counter_bound_death_reward_effect()
        before_hands = {s: len(game.state.players[s].zones["hand"]) for s in "ABCD"}
        before_life = {s: game.state.players[s].life for s in "ABCD"}

        placement = owner.resolve_place_counter_grant_death_reward(
            game.engine,
            effect,
            actor="A",
            target_ref=victim.ref,
            source_card=source,
        )
        self.assertEqual(placement.counters_before, 0)
        self.assertEqual(placement.counters_placed, 1)
        self.assertEqual(placement.counters_after, 1)
        self.assertTrue(placement.grant_registered)
        self.assertIsNotNone(placement.grant_id)
        self.assertEqual(game.state.cards[victim.object_id].counters.get("bounty"), 1)
        self.assertEqual(len(owner.active_death_reward_grants(game.state.cards[victim.object_id])), 1)

        # Checkpoint reload must preserve both the bounty counter and grant record identically.
        self.checkpoint(game)
        pre_reload_hash = authoritative_state_hash(game.state)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), pre_reload_hash)
        reloaded_victim = reloaded.state.cards[victim.object_id]
        self.assertEqual(reloaded_victim.counters.get("bounty"), 1)
        self.assertEqual(len(owner.active_death_reward_grants(reloaded_victim)), 1)

        # Dying creature controlled by B rewards B's opponents (A, C, D) in APNAP order, NOT B.
        outcomes = owner.resolve_granted_death_rewards(
            reloaded.engine,
            reloaded_victim,
            last_known_controller="B",
            last_known_counters=dict(reloaded_victim.counters),
        )
        self.assertEqual(len(outcomes), 1)
        outcome = outcomes[0]
        self.assertEqual(outcome.dying_controller, "B")
        self.assertEqual(outcome.opponents, tuple(s for s in reloaded.engine.apnap_order() if s != "B"))
        self.assertNotIn("B", outcome.opponents)

        for seat in ("A", "C", "D"):
            self.assertEqual(len(reloaded.state.players[seat].zones["hand"]), before_hands[seat] + 1)
            self.assertEqual(reloaded.state.players[seat].life, before_life[seat] + 2)
            self.assertEqual(outcome.life_gained_by_player[seat], 2)
        self.assertEqual(len(reloaded.state.players["B"].zones["hand"]), before_hands["B"])
        self.assertEqual(reloaded.state.players["B"].life, before_life["B"])

        # Drawn cards remain private to their drawing seat.
        packet_b = str(reloaded.packet("pilot:B", full=True))
        self.assertNotIn(sentinels["A"].ref, packet_b)
        self.assertNotIn(sentinels["C"].ref, packet_b)
        self.assertNotIn(sentinels["D"].ref, packet_b)
        packet_a = str(reloaded.packet("pilot:A", full=True))
        self.assertIn(sentinels["A"].ref, packet_a)
        self.assertNotIn(sentinels["C"].ref, packet_a)
        self.assertNotIn(sentinels["D"].ref, packet_a)

        # Post-reward checkpoint reload preserves the drawn hands and life totals identically.
        self.checkpoint(reloaded)
        post_reward_hash = authoritative_state_hash(reloaded.state)
        final = self.replay(reloaded, load=True)
        self.assertEqual(authoritative_state_hash(final.state), post_reward_hash)
        for seat in ("A", "C", "D"):
            self.assertEqual(final.state.players[seat].life, before_life[seat] + 2)
        self.assertEqual(final.state.players["B"].life, before_life["B"])

    def test_control_change_rewards_opponents_of_dying_controller(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941102)
        owner.resolve_place_counter_grant_death_reward(
            game.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim.ref,
            source_card=source,
        )
        # Simulate control changing from B to C before death.
        before_hands = {s: len(game.state.players[s].zones["hand"]) for s in "ABCD"}
        before_life = {s: game.state.players[s].life for s in "ABCD"}

        outcomes = owner.resolve_granted_death_rewards(
            game.engine,
            game.state.cards[victim.object_id],
            last_known_controller="C",
            last_known_counters=dict(game.state.cards[victim.object_id].counters),
        )
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0].dying_controller, "C")
        self.assertNotIn("C", outcomes[0].opponents)
        for seat in ("A", "B", "D"):
            self.assertEqual(len(game.state.players[seat].zones["hand"]), before_hands[seat] + 1)
            self.assertEqual(game.state.players[seat].life, before_life[seat] + 2)
        self.assertEqual(len(game.state.players["C"].zones["hand"]), before_hands["C"])
        self.assertEqual(game.state.players["C"].life, before_life["C"])

    def test_source_left_battlefield_still_triggers_reward(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941103)
        owner.resolve_place_counter_grant_death_reward(
            game.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim.ref,
            source_card=source,
        )
        # Move the granting source off the battlefield to the graveyard.
        source_card = game.state.cards[source.object_id]
        source_card.zone = "graveyard"
        game.state.players["A"].zones["battlefield"].remove(source.object_id)
        game.state.players["A"].zones["graveyard"].append(source.object_id)

        before_life = {s: game.state.players[s].life for s in "ABCD"}
        outcomes = owner.resolve_granted_death_rewards(
            game.engine,
            game.state.cards[victim.object_id],
            last_known_controller="B",
            last_known_counters=dict(game.state.cards[victim.object_id].counters),
        )
        self.assertEqual(len(outcomes), 1)
        for seat in ("A", "C", "D"):
            self.assertEqual(game.state.players[seat].life, before_life[seat] + 2)
        self.assertEqual(game.state.players["B"].life, before_life["B"])

    def test_counter_removed_suppresses_and_expiry_prevents_resurrection(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941104)
        owner.resolve_place_counter_grant_death_reward(
            game.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim.ref,
            source_card=source,
        )
        victim_card = game.state.cards[victim.object_id]
        self.assertEqual(len(owner.active_death_reward_grants(victim_card)), 1)

        # Remove the bounty counter via the canonical counter removal owner.
        commit_counter_removal_effect(
            game.engine,
            plan_counter_removal_effect(
                game.engine,
                CounterRemoval(
                    object_id=victim_card.object_id,
                    counter_name="bounty",
                    amount=1,
                    expected_zone="battlefield",
                    expected_logical_object_id=victim_card.logical_object_id,
                ),
            ),
        )
        self.assertEqual(victim_card.counters.get("bounty", 0), 0)
        self.assertEqual(owner.active_death_reward_grants(victim_card), ())

        before_life = {s: game.state.players[s].life for s in "ABCD"}
        self.assertEqual(
            owner.resolve_granted_death_rewards(
                game.engine,
                victim_card,
                last_known_controller="B",
                last_known_counters=dict(victim_card.counters),
            ),
            (),
        )
        self.assertEqual({s: game.state.players[s].life for s in "ABCD"}, before_life)

        # The canonical removal already ended the grant, even with no continuous effects.
        self.assertNotIn(owner.ANNOTATION_KEY, victim_card.annotations)
        self.assertEqual(owner.expire_card_death_reward_grants(victim_card, counter_name="bounty"), 0)
        place_counters_on_refs(
            game.engine,
            actor="A",
            object_refs=(victim_card.ref,),
            counter_name="bounty",
            amount=1,
            reason="unrelated-counter-source",
            source_ref=source.ref,
        )
        self.assertEqual(victim_card.counters.get("bounty"), 1)
        self.assertEqual(owner.active_death_reward_grants(victim_card), ())

    def test_two_resolutions_stack_but_doubled_single_resolution_grants_once(self) -> None:
        # Part 1: One resolution with a counter-doubling replacement effect places 2 counters
        # but grants only ONE instance of the death reward ability.
        game1, source1, _own1, victim1, _land1, _s1 = self._stage_four_seat_board(941105)
        doubler = ReplacementEffect(
            effect_id="test-double-bounty",
            source_id="test-doubler-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            conditions={},
            operations=({"op": "multiply", "field": "amount", "factor": 2},),
        )
        with patch(
            "quorune.counter_placement.collect_counter_placement_replacement_effects",
            return_value=(doubler,),
        ):
            placement = owner.resolve_place_counter_grant_death_reward(
                game1.engine,
                owner.counter_bound_death_reward_effect(),
                actor="A",
                target_ref=victim1.ref,
                source_card=source1,
            )
        self.assertEqual(placement.counters_placed, 2)
        self.assertEqual(placement.counters_after, 2)
        self.assertTrue(placement.grant_registered)
        victim1_card = game1.state.cards[victim1.object_id]
        self.assertEqual(len(owner.active_death_reward_grants(victim1_card)), 1)

        before_life_1 = {s: game1.state.players[s].life for s in "ABCD"}
        outcomes_1 = owner.resolve_granted_death_rewards(
            game1.engine,
            victim1_card,
            last_known_controller="B",
            last_known_counters=dict(victim1_card.counters),
        )
        self.assertEqual(len(outcomes_1), 1)
        for seat in ("A", "C", "D"):
            self.assertEqual(game1.state.players[seat].life, before_life_1[seat] + 2)

        # Part 2: Two separate resolutions on the same creature grant TWO separate instances.
        game2, source2, _own2, victim2, _land2, _s2 = self._stage_four_seat_board(941106)
        first = owner.resolve_place_counter_grant_death_reward(
            game2.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim2.ref,
            source_card=source2,
        )
        second = owner.resolve_place_counter_grant_death_reward(
            game2.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim2.ref,
            source_card=source2,
        )
        self.assertNotEqual(first.grant_id, second.grant_id)
        victim2_card = game2.state.cards[victim2.object_id]
        self.assertEqual(victim2_card.counters.get("bounty"), 2)
        self.assertEqual(len(owner.active_death_reward_grants(victim2_card)), 2)

        before_life_2 = {s: game2.state.players[s].life for s in "ABCD"}
        outcomes_2 = owner.resolve_granted_death_rewards(
            game2.engine,
            victim2_card,
            last_known_controller="B",
            last_known_counters=dict(victim2_card.counters),
        )
        self.assertEqual(len(outcomes_2), 2)
        for seat in ("A", "C", "D"):
            self.assertEqual(game2.state.players[seat].life, before_life_2[seat] + 4)

    def test_prevented_counter_placement_registers_no_grant(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941107)
        prohibition = CounterPermissionSnapshot(
            (
                CounterProhibitionRule(
                    FixedCounterProhibitionSpec("permanent", "any", "bounty", ("creature",)),
                    "prohibition-source",
                    "D",
                ),
            )
        )
        with patch(
            "quorune.semantic_runtime.counter_permissions.collect_counter_permissions",
            return_value=prohibition,
        ):
            placement = owner.resolve_place_counter_grant_death_reward(
                game.engine,
                owner.counter_bound_death_reward_effect(),
                actor="A",
                target_ref=victim.ref,
                source_card=source,
            )
        self.assertEqual(placement.counters_placed, 0)
        self.assertEqual(placement.counters_after, 0)
        self.assertFalse(placement.grant_registered)
        self.assertIsNone(placement.grant_id)
        self.assertEqual(owner.active_death_reward_grants(game.state.cards[victim.object_id]), ())

    def test_invalid_calls_fail_closed_with_unchanged_state_hash(self) -> None:
        game, source, own_creature, victim, noncreature, _sentinels = self._stage_four_seat_board(941108)
        effect = owner.counter_bound_death_reward_effect()
        baseline_hash = authoritative_state_hash(game.state)

        for bad_call in (
            dict(effect=effect, actor="Z", target_ref=victim.ref, source_card=source),
            dict(effect={**effect, "extra": True}, actor="A", target_ref=victim.ref, source_card=source),
            dict(effect=owner.counter_bound_death_reward_effect(controller="B"), actor="A", target_ref=victim.ref, source_card=source),
            dict(effect=effect, actor="A", target_ref=own_creature.ref, source_card=source),
            dict(effect=effect, actor="A", target_ref=noncreature.ref, source_card=source),
            dict(effect=effect, actor="A", target_ref="", source_card=source),
        ):
            with self.subTest(bad_call=bad_call):
                with self.assertRaises(GameRuleError):
                    owner.resolve_place_counter_grant_death_reward(game.engine, **bad_call)
                self.assertEqual(authoritative_state_hash(game.state), baseline_hash)

    def test_incarnation_change_invalidates_old_grant(self) -> None:
        game, source, _own, victim, _land, _sentinels = self._stage_four_seat_board(941109)
        owner.resolve_place_counter_grant_death_reward(
            game.engine,
            owner.counter_bound_death_reward_effect(),
            actor="A",
            target_ref=victim.ref,
            source_card=source,
        )
        victim_card = game.state.cards[victim.object_id]
        self.assertEqual(len(owner.active_death_reward_grants(victim_card)), 1)

        # Simulate leaving and re-entering as a new logical object (CR 400.7).
        victim_card.zone_change_counter += 1
        self.assertEqual(owner.active_death_reward_grants(victim_card), ())
        self.assertEqual(
            owner.resolve_granted_death_rewards(
                game.engine,
                victim_card,
                last_known_controller="B",
                last_known_counters={"bounty": 1},
            ),
            (),
        )


if __name__ == "__main__":
    unittest.main()
