"""Native optional attacks, ordinary mana, and immediate extra-combat untap."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
import test_damage_triggered_extra_combat as retained

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.extra_combat_model import (
    ATTACKING_CREATURES_VERSION, EXTRA_COMBAT_FOLLOWUP_FIELD, ExtraCombatUntap,
    decode_extra_combat_effect, extra_combat_effect,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.rules.paid_attacking_extra_combat import ATTACK_TRIGGER_DEPENDENCIES
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


RUNNER = "Lightning Runner"
CARD = "Hellkite Charger"


class PaidAttackingExtraCombatTests(InheritedNativeFixture, unittest.TestCase):
    next_attack = retained.DamageTriggeredExtraCombatTests._next_attack
    started_combats = staticmethod(retained.DamageTriggeredExtraCombatTests._started_combats)

    setUpClass = native_fixture.native_database_setup(
        filename='paid-attack-extra-combat.sqlite3',
        sources=(
            'pinned-ci-backfill-part-01-cards.json',
            'attacking-card-entry-cards.json',
            'counter-replacement-cards.json',
            'paid-attacking-extra-combat-cards.json',
            'activation-restriction-material-cards.json',
            'source-attack-alone-cards.json',
            'static-step-skip-cards.json',
        ),
        deck_name='Paid attack extra combat',
    )

    def start(self, game, *cards):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)

    def payment(self, game, pay):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertIsNone(StateProjector(self.db, game.state)._decision("pilot:B"))
        command = {"action_id": "choose", "pay": pay}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_exact_paid_self_attack_shape_rejects_other_triggers_and_malformed_scope(self):
        card = self.db.lookup(CARD, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        _, node = ir.faces[0].nodes
        self.assertEqual(("creature.attacks", "battlefield", None), (node.event, node.active_zone, node.target_schema))
        self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[node.span.start:node.span.end])
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, node.event_condition)
        wrapper, = node.effects
        self.assertEqual(5, wrapper["cost"]["GENERIC"])
        self.assertEqual(2, wrapper["cost"]["R"])
        result, = wrapper["effects"]
        self.assertEqual(extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES), result)
        self.assertTrue(set(ATTACK_TRIGGER_DEPENDENCIES) <= set(node.capability_dependencies))
        for old, new in (
            ("this creature attacks", "this creature blocks"), ("all attacking creatures", "all creatures you control"),
            ("{5}{R}{R}", "{X}{R}{R}"), ("after this phase", "after this turn"),
        ):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        with self.assertRaises(ValueError):
            decode_extra_combat_effect({**result, EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": ATTACKING_CREATURES_VERSION, "attacking_creatures": 1}})
        game = self.session(50804001)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        program, = (item for item in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if item.event == "creature.attacks")
        broken = replace(program, event_condition=None)
        binding = bind_semantic_program_runtime(broken, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])

    def test_two_actual_paid_attack_triggers_untap_now_and_add_combat_only(self):
        game = self.session(50080508)
        first = self.add(game.engine, CARD, ref="first-charger")
        second = self.add(game.engine, CARD, ref="second-charger")
        companion = self.add(game.engine, "Grizzly Bears", ref="attacking-companion")
        companion.acquired_control_turn_count = -1
        outsider = self.add(game.engine, "Grizzly Bears", ref="nonattacking-tapped")
        outsider.tapped = True
        island = self.add(game.engine, "Island", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        lands = [self.add(game.engine, "Mountain", ref=f"mountain-payment-{index}") for index in range(14)]
        self.start(game, first, second, bounce)

        self.attack(game, [(first, "B"), (second, "B"), (companion, "B")])
        current = game.state.combat.damage_sequence_id
        turn = game.state.turn_sequence
        self.assertEqual(1, len(self.started_combats(game, turn)))
        self.assertEqual(1, self.trigger_count(game, first))
        self.assertEqual(1, self.trigger_count(game, second))
        self.assertTrue(game.state.cards[first.object_id].tapped)
        self.assertTrue(game.state.cards[companion.object_id].tapped)
        self.cast_for(game, "B", bounce, [second.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[second.object_id].zone)
        self.assertTrue(game.state.cards[island.object_id].tapped)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(0, game.state.extra_combat_phases)
        game = self.replay(game, load=True)
        self.payment(game, True)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertEqual(7, sum(game.state.cards[m.object_id].tapped for m in lands))
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.assertFalse(game.state.cards[companion.object_id].tapped)
        self.assertTrue(game.state.cards[outsider.object_id].tapped)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.payment(game, True)
        self.assertEqual(2, game.state.extra_combat_phases)
        self.assertTrue(all(game.state.cards[m.object_id].tapped for m in lands))
        self.assertFalse(game.state.delayed_triggers)
        game = self.replay(game, load=True)

        added_cutoff = game.state.event_sequence
        additional = self.next_attack(game, current)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.attack(game, [(companion, "B")])
        last = self.next_attack(game, additional)
        self.assertEqual(3, len({current, additional, last}))
        self.assertEqual(0, game.state.extra_combat_phases)
        self.assertTrue(game.state.cards[companion.object_id].tapped)
        self.assertTrue(game.state.cards[outsider.object_id].tapped)
        added = [event for event in self.started_combats(game, turn) if event.event_id > added_cutoff]
        self.assertEqual(2, len(added))
        self.assertFalse(any(event.code == "step.begin" and event.turn_sequence == turn
                             and event.phase == "postcombat_main" for event in game.state.events))
        self.attack(game, [])
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.replay(game, load=True)

    def test_declined_attack_trigger_leaves_tap_and_schedule_unchanged(self):
        game = self.session(60802001)
        source = self.add(game.engine, CARD)
        lands = [self.add(game.engine, "Mountain", ref=f"declined-payment-{index}") for index in range(7)]
        self.start(game, source)
        self.attack(game, [(source, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self.payment(game, False)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertTrue(all(not game.state.cards[m.object_id].tapped for m in lands))
        self.assertEqual(0, game.state.extra_combat_phases)
        self.assertFalse(game.state.delayed_triggers)
        self.replay(game, load=True)

    def _runner(self, seed, *, energy=6, zone="battlefield"):
        game = self.session(seed)
        source = self.add(game.engine, RUNNER, zone=zone)
        self.assertEqual("2f82b232-21ff-44cc-bc35-0999a1d1c52f", source.oracle_id)
        game.state.players["A"].energy = energy
        return game, source

    def test_runner_haste_and_both_strikes(self):
        game, runner = self._runner(7312001, energy=0, zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, runner, mana={"R": 2, "C": 3})
        self.cast_for(game, "A", runner)
        self.resolve_top(game)
        life = game.state.players["B"].life
        self.attack(game, [(game.state.cards[runner.object_id], "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.payment(game, False)
        self.until(game, lambda g: g.state.players["B"].life == life - 2)
        self.assertEqual(2, game.state.players["A"].energy)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(life - 4, game.state.players["B"].life)
        self.assertEqual(2, game.state.players["A"].energy)
        self.replay(game, load=True)

    def test_runner_gain_once_per_declared_attack(self):
        game, runner = self._runner(7312002)
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        self.add(game.engine, "Island", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.start(game, runner, bounce)
        self.attack(game, [(runner, "B"), (other, "C")])
        self.assertEqual(1, self.trigger_count(game, runner))
        self.assertEqual(6, game.state.players["A"].energy)
        self.cast_for(game, "B", bounce, [runner.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[runner.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(8, game.state.players["A"].energy)
        self.payment(game, True)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertFalse(game.state.cards[other.object_id].tapped)
        self.replay(game, load=True)

        game, runner = self._runner(7312003, zone="hand")
        boar = self.add(game.engine, "Ilharg, the Raze-Boar")
        boar.acquired_control_turn_count = -1
        self.start(game, boar, runner)
        self.attack(game, [(boar, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for answer in ({"card": runner.ref}, {"choice": "C"}):
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", **answer})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("C", game.state.combat.attackers[runner.object_id])
        self.assertEqual(0, self.trigger_count(game, runner))
        self.assertEqual(6, game.state.players["A"].energy)
        self.replay(game, load=True)

    def test_runner_gain_pay_or_decline(self):
        for index, (start, gain, pay) in enumerate(((6, 2, True), (5, 2, False), (14, 2, False), (4, 4, True))):
            with self.subTest(start=start, gain=gain, pay=pay):
                game, runner = self._runner(7312010 + index, energy=start)
                if gain == 4:
                    self.add(game.engine, "Vorinclex, Monstrous Raider")
                self.start(game, runner)
                self.attack(game, [(runner, "B")])
                self.assertEqual(start, game.state.players["A"].energy)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(start + gain, game.state.players["A"].energy)
                self.assertEqual(0, game.state.extra_combat_phases)
                if start + gain < 8:
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "pay": True},
                    )
                self.payment(game, pay)
                self.assertEqual(start + gain - (8 if pay else 0), game.state.players["A"].energy)
                self.assertEqual(int(pay), sum(e.code == "energy.pay" for e in game.state.events))
                self.assertEqual(int(pay), game.state.extra_combat_phases)
                self.assertEqual(not pay, game.state.cards[runner.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_runner_untaps_controlled_then_extra_combat(self):
        game, runner = self._runner(7312020, energy=12)
        other = self.add(game.engine, "Grizzly Bears", ref="runner-nonattacker")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="runner-opponent")
        other.tapped = enemy.tapped = True
        self.start(game, runner)
        turn = game.state.turn_sequence
        for before, after in ((12, 6), (6, 0)):
            self.attack(game, [(game.state.cards[runner.object_id], "B")])
            combat = game.state.combat.damage_sequence_id
            self.assertEqual(1, self.trigger_count(game, runner))
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(before + 2, game.state.players["A"].energy)
            self.assertTrue(game.state.cards[runner.object_id].tapped)
            self.payment(game, True)
            self.assertFalse(game.state.stack)
            self.assertFalse(game.state.delayed_triggers)
            self.assertEqual(after, game.state.players["A"].energy)
            self.assertEqual(1, game.state.extra_combat_phases)
            self.assertFalse(game.state.cards[runner.object_id].tapped)
            self.assertFalse(game.state.cards[other.object_id].tapped)
            self.assertTrue(game.state.cards[enemy.object_id].tapped)
            self.assertNotEqual(combat, self.next_attack(game, combat))
            self.assertEqual(0, game.state.extra_combat_phases)
        self.assertEqual(3, len(self.started_combats(game, turn)))
        self.assertFalse(any(e.code == "step.begin" and e.phase == "postcombat_main"
                             and e.turn_sequence == turn for e in game.state.events))
        self.attack(game, [])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.replay(game, load=True)

    def test_runner_invalid_controller_stale_balance_and_replay(self):
        game, runner = self._runner(7312030)
        self.start(game, runner)
        self.attack(game, [(runner, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        command = {"action_id": "choose", "pay": True}
        for actor, answer in (("pilot:C", command), ("pilot:A", dict(command, pay=1))):
            assert_rejected_action_preserves_state_hash(self, game, actor, answer)
        stale = self.replay(game, load=True)
        stale.state.players["A"].energy = 7
        assert_rejected_action_preserves_state_hash(self, stale, "pilot:A", command)
        self.assertTrue(stale.state.cards[runner.object_id].tapped)
        self.assertEqual(0, stale.state.extra_combat_phases)
        self.payment(game, True)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.replay(game, load=True)

    def test_runner_closed_cost_and_producers(self):
        from unittest.mock import patch
        from quorune.rules.paid_attacking_extra_combat import ENERGY_COMBAT
        from quorune.replacement.immutable import thaw_value

        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        record = self.db.lookup(RUNNER, fuzzy=False)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for required in (ENERGY_COMBAT, "counter.producer.fixed_player_effect",
                         "cost.energy.fixed_resolution_payment", "turn.phase.extra_combat_after_current"):
            with self.subTest(required=required):
                altered = deepcopy(raw)
                next(r for r in altered["capabilities"] if r["id"] == required).update(
                    status="blocked", blockers=["Withdrawn paid combat producer"],
                )
                withheld = build_verified_capability_registry(
                    altered, declaration_source=declarations, discovered_test_ids=discovered,
                )
                rejected = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
                self.assertFalse(rejected.faces[0].nodes[-1].exact)
                blockers = {b for r in rejected.material_residuals for b in r.blockers}
                self.assertIn("capability:status:" + required + ":blocked", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                if required == ENERGY_COMBAT:
                    self.assertEqual("exact", compile_oracle_card(
                        self.db.lookup(CARD), capability_registry=withheld, capability_profile="commander_review",
                    ).status)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        keywords, attack = ir.faces[0].nodes
        self.assertTrue(keywords.exact and keywords.lowerable and attack.exact and attack.lowerable)
        self.assertEqual(record.oracle_text.splitlines()[1], record.oracle_text[attack.span.start:attack.span.end])
        self.assertEqual("fixed-counter-source-attacks-trigger-v1", attack.template_id)
        gain, payment = attack.effects
        self.assertEqual({"op": "place_player_counters", "counter": "energy", "subjects": "controller",
                          "source": "$source", "amount": 2}, gain)
        self.assertEqual("energy", payment["payment"]["kind"])
        self.assertEqual(8, payment["payment"]["amount"])
        self.assertEqual(extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES), payment["effects"][0])
        for old, new in (("creature attacks,", "creature attacks alone,"), ("eight", "seven"),
                         ("If you pay", "When you do"), ("all creatures you control", "all attacking creatures"),
                         ("after this phase", "after this turn"), ("{E}{E}", "{E}{E}{E}")):
            with self.subTest(new=new):
                adjacent = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    adjacent, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        game, runner = self._runner(7312040)
        self.start(game, runner)
        program, = (p for p in game.engine.semantics.programs_for_oracle(runner.oracle_id)
                    if p.event == "creature.attacks")

        def strict(candidate):
            return bind_semantic_program_runtime(
                candidate, capability_registry=self.registry, profile="commander_review",
            )["strict"]

        gain, payment = thaw_value(program.effects)
        self.assertTrue(strict(program))
        for effects in ((gain,), (payment,), (payment, gain), (dict(gain, amount=1), payment),
                        (gain, dict(payment, payment=dict(payment["payment"], amount=7))),
                        (gain, dict(payment, player="$opponent")),
                        (gain, dict(payment, effects=[extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES)]))):
            with self.subTest(effects=effects):
                self.assertFalse(strict(replace(program, effects=effects)))
        self.assertFalse(strict(replace(program, event_condition=None)))
        self.assertFalse(strict(replace(program, event="step.begin")))
        self.attack(game, [(runner, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        skipped = self.replay(game, load=True)
        with patch("quorune.semantic_runtime.extra_combat.execute_extra_combat_intent", return_value=None) as omitted:
            self.payment(skipped, True)
            omitted.assert_called_once()
        self.assertEqual(0, skipped.state.players["A"].energy)
        self.assertTrue(skipped.state.cards[runner.object_id].tapped)
        self.assertEqual(0, skipped.state.extra_combat_phases)
        self.payment(game, True)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(game.state.cards[runner.object_id].tapped)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.replay(game, load=True)
