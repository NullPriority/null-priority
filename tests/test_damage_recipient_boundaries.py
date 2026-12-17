"""Pinned CR 120.1, 120.2 and 120.4 transaction boundaries."""

from itertools import combinations, product
import unittest

from damage_replacement_support import DamageReplacementPipelineBase

from quorune.creature_power_damage_model import split_trample_bite_damage
from quorune.damage import (
    DamageError, apply_damage_results_to_permanent, commit_prepared_damage_batch,
    prepare_damage_batch,
)
from quorune.damage_recipient_types import damageable_types
from quorune.record import authoritative_state_hash
from quorune.replacement_effects import ReplacementChoiceRequired
from quorune.rules.damage_snapshots import recipient_snapshot


class DamageThresholdTests(unittest.TestCase):
    def test_every_recipient_subset_preserves_all_results(self):
        # CR 120.1a excludes other permanent types even when they have counters.
        types = ("battle", "planeswalker", "creature", "artifact", "land", "enchantment")
        for size in range(len(types) + 1):
            for subset in combinations(types, size):
                with self.subTest(types=subset):
                    expected = {kind for kind in types[:3] if kind in subset}
                    self.assertEqual(expected, damageable_types(iter(subset)))
                    self.assertEqual(expected, damageable_types(reversed(subset)))

    def test_compiler_fixed_set_and_public_target_type_parity(self):
        from quorune.compiler.damage_templates import _direct_damage_target_is_damageable
        from quorune.compiler.direct_target import DirectPermanentTargetSpec
        from quorune.fixed_damage_set_model import FixedDamageSetError, PermanentDamageGroup
        from quorune.object_query import ObjectQuerySpec
        from quorune.target_predicates import target_predicate_matches
        from quorune.targets import TargetGroup

        target = TargetGroup(predicate="damageable")

        def accepted(category, types):
            return target_predicate_matches(
                None, target, {"category": category}, types=set(types),
                supertypes=set(), colors=set(), derived={},
            )

        self.assertTrue(accepted("player", ()))
        self.assertFalse(accepted("permanent", ()))
        # A query with a required artifact and creature can only select a
        # creature. A disjunction with artifact can select a plain artifact.
        for types, conjunction, disjunction in (
            (("creature",), True, True),
            (("battle",), True, True),
            (("planeswalker",), True, True),
            (("creature", "planeswalker"), True, True),
            (("artifact", "creature"), True, False),
            (("land", "battle"), True, False),
            (("artifact", "enchantment"), False, False),
        ):
            self.assertEqual(conjunction, accepted("permanent", types))
            for field, expected in (("types_all", conjunction), ("types_any", disjunction)):
                with self.subTest(types=types, field=field):
                    spec = DirectPermanentTargetSpec(**{field: types})
                    self.assertEqual(expected, _direct_damage_target_is_damageable(spec))
                    query = ObjectQuerySpec(zones=("battlefield",), **{field: types})
                    if expected:
                        self.assertEqual(query, PermanentDamageGroup(query).query)
                    else:
                        with self.assertRaises(FixedDamageSetError):
                            PermanentDamageGroup(query)

    def test_prevention_input_split_is_the_greatest_individual_excess(self):
        # Independent reference computes each domain's overflow, including
        # marked and zero-threshold permanents. Never sum those overflows.
        huge = 2**130 + 1
        for amount, toughness, marked, touch, loyalty, defense in product(
            (0, 1, 4, huge), (-1, 3, huge), (0, 2, 4), (False, True),
            (None, 0, 2, 5), (None, 0, 1, 6),
        ):
            creature = min(amount, max(0, marked + amount - toughness))
            if touch:
                creature = max(creature, amount - 1)
            expected = max(
                creature,
                0 if loyalty is None else amount - loyalty,
                0 if defense is None else amount - defense,
            )
            result = split_trample_bite_damage(
                amount, toughness=toughness, marked=marked, deathtouch=touch,
                loyalty=loyalty, defense=defense,
            )
            self.assertEqual(
                (amount - expected, expected), result,
                (amount, toughness, marked, touch, loyalty, defense),
            )

    def test_invalid_split_facts_cannot_reach_native_arithmetic(self):
        values = dict(amount=4, toughness=3, marked=0, deathtouch=False, loyalty=1, defense=5)
        for key, bad in (
            ("amount", True), ("amount", -1), ("toughness", 3.0),
            ("marked", False), ("marked", -1), ("deathtouch", 1),
            ("loyalty", -1), ("loyalty", True), ("defense", -1), ("defense", "1"),
        ):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                split_trample_bite_damage(**{**values, key: bad})


class DamageTransactionTests(DamageReplacementPipelineBase):
    def test_enchantment_can_deal_damage_but_cannot_receive_it(self):
        engine = self.session(12018009).engine
        dealer = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="dealer")
        target = self.add_permanent(engine, seat="B", name="Mishra, Eminent One", ref="target")
        before = authoritative_state_hash(engine.state)
        for denial in (
            lambda: recipient_snapshot(engine, dealer.ref, actor="A"),
            lambda: self.proposal(engine, source=target, target=dealer, amount=1),
            lambda: apply_damage_results_to_permanent(engine, dealer, 1),
        ):
            with self.assertRaises(DamageError):
                denial()
            self.assertEqual(before, authoritative_state_hash(engine.state))

        proposals = (
            self.proposal(engine, source=dealer, target=target, amount=1, event_id="damage:creature"),
            self.proposal(engine, source=dealer, target="B", amount=2, event_id="damage:player"),
        )
        prepared = prepare_damage_batch(engine, proposals)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        committed = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(
            [(target.ref, 1, 2), ("B", 2, 4)],
            [(e.target, e.assigned_amount, e.dealt_amount) for e in committed.events],
        )
        for event in committed.events:
            self.assertEqual(
                (dealer.ref, dealer.object_id, dealer.logical_object_id, "A"),
                (event.source, event.source_object_id, event.source_logical_object_id, event.source_controller),
            )
            self.assertIn("enchantment", event.source_types)
            self.assertFalse(event.combat)
        self.assertEqual(2, target.marked_damage)
        self.assertEqual(36, engine.state.players["B"].life)
        self.assertEqual(40, engine.state.players["A"].life)

    def test_rotated_active_player_chooses_first_without_early_damage(self):
        engine = self.session(12018010, players=4).engine
        engine.state.active_player = "C"
        self.assertEqual(["C", "D", "A", "B"], engine.apnap_order())
        for seat in ("A", "D"):
            self.add_permanent(engine, seat=seat, name="Furnace of Rath", ref=f"double-{seat}")
        source = self.add_permanent(engine, seat="B", name="Mishra, Eminent One", ref="dealer")
        # Make proposal order disagree with both alphabetical and turn order.
        proposals = tuple(
            self.proposal(engine, source=source, target=seat, amount=1, event_id=f"damage:{seat}")
            for seat in ("B", "D", "C", "A")
        )
        before = authoritative_state_hash(engine.state)
        selections = []
        for seat in ("C", "D", "A", "B"):
            with self.assertRaises(ReplacementChoiceRequired) as raised:
                prepare_damage_batch(engine, proposals, selections=selections)
            choice = raised.exception.pending.choice
            self.assertEqual(seat, choice.chooser)
            self.assertEqual(2, len(set(choice.options)))
            self.assertEqual(before, authoritative_state_hash(engine.state))
            selections.append(choice.options[0])
        prepared = prepare_damage_batch(engine, proposals, selections=selections)
        repeated = prepare_damage_batch(engine, proposals, selections=tuple(selections))
        self.assertEqual(prepared.journal, repeated.journal)
        self.assertEqual(list("CCDDAABB"), [step.chooser for step in prepared.journal])
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(4, len(result.events))
        self.assertEqual({seat: 4 for seat in "ABCD"}, {e.target: e.dealt_amount for e in result.events})
        self.assertEqual([36] * 4, [engine.state.players[seat].life for seat in "ABCD"])

    def test_prevention_prohibition_is_local_to_one_proposal(self):
        engine = self.session(12018011).engine
        defender = self.add_permanent(engine, seat="B", name="Daunting Defender", ref="defender")
        source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="source")
        defender.counters["+1/+1"] = 5
        before = authoritative_state_hash(engine.state)
        proposals = tuple(
            self.proposal(
                engine, source=source, target=defender, amount=2,
                event_id=f"damage:permission:{index}", unpreventable=denied,
            )
            for index, denied in enumerate((False, True, False))
        )
        prepared = prepare_damage_batch(engine, proposals)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(
            [(False, 1, 1), (True, 2, 0), (False, 1, 1)],
            [(e.unpreventable, e.dealt_amount, e.prevented_amount) for e in result.events],
        )
        self.assertEqual(4, defender.marked_damage)

    def test_single_blocker_and_attacker_deal_current_power_only(self):
        from quorune.model import CombatState

        for attacker_power, blocker_power in ((5, 2), (0, 3), (3, -1)):
            with self.subTest(attacker=attacker_power, blocker=blocker_power):
                engine = self.session(12018012).engine
                engine.state.phase = "combat"
                engine.state.step = "combat_damage"

                def combatant(seat, power):
                    ref, = engine.create_token(
                        seat, name=f"Test combatant {seat}",
                        characteristics={
                            "type_line": "Token Creature — Soldier",
                            "power": str(power), "toughness": "10",
                        },
                    )
                    return engine._resolve_object(seat, ref, zones={"battlefield"})

                attacker = combatant("A", attacker_power)
                blocker = combatant("B", blocker_power)
                spectator = combatant("B", 9)
                attacker.attacking = "B"
                blocker.blocking = attacker.object_id
                engine.state.combat = CombatState(
                    attackers_declared=True, blockers_declared=True,
                    attackers={attacker.object_id: "B"}, defending_players=["B"],
                    blockers={attacker.object_id: [blocker.object_id]},
                )
                engine._begin_combat_damage()
                self.assertEqual(max(0, blocker_power), attacker.marked_damage)
                self.assertEqual(max(0, attacker_power), blocker.marked_damage)
                self.assertEqual(0, spectator.marked_damage)
                self.assertEqual(40, engine.state.players["B"].life)

    def test_new_earlier_chooser_restarts_order_before_outstanding_seat(self):
        from quorune.damage_prevention import DamageModifierDuration, DamageRedirectionEffect, DamageSubject

        engine = self.session(12018014, players=4).engine
        for seat in ("A", "D"):
            self.add_permanent(engine, seat=seat, name="Furnace of Rath", ref=f"furnace-{seat}")
        dealer = self.add_permanent(engine, seat="D", name="Mishra, Eminent One", ref="dealer")
        redirect = DamageRedirectionEffect(
            redirection_id="redirect-to-active", source_id="fixture:redirect", controller="B",
            subject=DamageSubject("B", "player", "B"), destination=DamageSubject("A", "player", "A"),
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence, label="Test redirection",
        )
        engine.state.damage_redirections.append(redirect)
        proposals = tuple(
            self.proposal(engine, source=dealer, target=seat, amount=1, event_id=f"damage:{seat}")
            for seat in ("C", "B")
        )
        before = authoritative_state_hash(engine.state)
        selections = []
        for expected in ("B", "A", "C"):
            with self.assertRaises(ReplacementChoiceRequired) as required:
                prepare_damage_batch(engine, proposals, selections=selections)
            choice = required.exception.pending.choice
            self.assertEqual(expected, choice.chooser)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            if expected == "B":
                self.assertIn(redirect.effect_id, choice.options)
                selections.append(redirect.effect_id)
            else:
                self.assertNotIn(redirect.effect_id, choice.options)
                selections.append(choice.options[0])
        prepared = prepare_damage_batch(engine, proposals, selections=selections)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual([36, 40, 36, 40], [engine.state.players[seat].life for seat in "ABCD"])
        self.assertEqual([], engine.state.damage_redirections)

    def test_impossible_redirection_preserves_other_replacements_and_original_recipient(self):
        from quorune.damage_prevention import DamageModifierDuration, DamageRedirectionEffect, DamageSubject

        engine = self.session(12018015, players=4).engine
        dealer = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="dealer")
        redirect = DamageRedirectionEffect(
            redirection_id="redirect-to-departed", source_id="fixture:redirect", controller="B",
            subject=DamageSubject("B", "player", "B"), destination=DamageSubject("C", "player", "C"),
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence, label="Test redirection",
        )
        engine.state.damage_redirections.append(redirect)
        engine.state.players["C"].in_game = False
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(DamageError):
            self.proposal(engine, source=dealer, target="C")
        proposals = tuple(
            self.proposal(engine, source=dealer, target=seat, amount=i, event_id=f"damage:{seat}")
            for i, seat in enumerate(("B", "D"), start=1)
        )
        prepared = prepare_damage_batch(engine, proposals)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual({"B": 2, "D": 4}, {event.target: event.dealt_amount for event in result.events})
        self.assertEqual([40, 38, 40, 36], [engine.state.players[seat].life for seat in "ABCD"])
        self.assertEqual([redirect], engine.state.damage_redirections)

    def test_same_seat_may_choose_either_simultaneous_event_for_next_shield(self):
        from quorune.damage_modifier_state import (
            DamageModifierDuration, DamagePreventionShield, DamageSubject, PreventionMode,
        )

        for selected, expected_life in (("A", 35), ("C", 38)):
            with self.subTest(selected=selected):
                engine = self.session(12018016, players=4).engine
                shield = DamagePreventionShield(
                    shield_id="one-event", source_id="fixture:shield", controller="B",
                    subject=DamageSubject("B", "player", "B"), mode=PreventionMode.NEXT_INSTANCE,
                    remaining=None, duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                    created_turn_sequence=engine.state.turn_sequence,
                )
                engine.state.damage_prevention_shields.append(shield)
                proposals = tuple(
                    self.proposal(
                        engine,
                        source=self.add_permanent(
                            engine, seat=seat, name="Mishra, Eminent One", ref=f"source-{seat}",
                        ),
                        target="B", amount=amount, event_id=f"damage:{seat}",
                    )
                    for seat, amount in (("C", 5), ("A", 2))
                )
                before = authoritative_state_hash(engine.state)
                with self.assertRaises(ReplacementChoiceRequired) as raised:
                    prepare_damage_batch(engine, proposals)
                pending = raised.exception.pending
                self.assertEqual("B", pending.choice.chooser)
                self.assertEqual(("damage:A", "damage:C"), pending.event_order_options)
                with self.assertRaises(ValueError):
                    prepare_damage_batch(
                        engine, proposals, selections=({"event_id": "damage:D", "effect_id": shield.effect_id},),
                    )
                prepared = prepare_damage_batch(
                    engine, proposals,
                    selections=({"event_id": f"damage:{selected}", "effect_id": shield.effect_id},),
                )
                self.assertEqual(before, authoritative_state_hash(engine.state))
                result = commit_prepared_damage_batch(engine, prepared)
                self.assertEqual(expected_life, engine.state.players["B"].life)
                self.assertEqual([], engine.state.damage_prevention_shields)
                prevented, = (event for event in result.events if event.prevented_amount)
                self.assertEqual(f"source-{selected}", prevented.source)
                self.assertEqual(0, prevented.dealt_amount)

    def test_opponent_is_other_seat_for_both_players(self):
        engine = self.session(12018017).engine
        for seat, opponent in (("A", "B"), ("B", "A")):
            source = self.add_permanent(engine, seat=seat, name="Mishra, Eminent One", ref=f"source-{seat}")
            own = engine.state.players[seat].life
            other = engine.state.players[opponent].life
            dealt = engine.apply_effect(
                {"op": "damage_each_opponent", "source": source.ref, "amount": 1, "reason": "duel"},
                actor=seat,
            )
            self.assertEqual(1, dealt)
            self.assertEqual(own, engine.state.players[seat].life)
            self.assertEqual(other - 1, engine.state.players[opponent].life)

    def test_starting_seat_anchors_declarations_and_redraws_wait_for_last_player(self):
        from quorune.model import GameConfig
        from quorune.session import CommanderSession

        game = CommanderSession.create(
            self.db, {"A": self.mishra, "B": self.zimone, "C": self.mishra, "D": self.zimone},
            first_player="C", seed=12018018, config=GameConfig(seed=12018018, auto_pass_empty_priority=False),
        )
        self.assertEqual(list("CDAB"), game.state.turn_order)
        hands = {s: tuple(game.state.players[s].zones["hand"]) for s in "ABCD"}
        for seat, action in (("C", "mulligan"), ("D", "keep"), ("A", "mulligan"), ("B", "keep")):
            self.assertEqual(["pilot:" + seat], game.pending_principals())
            self.assertFalse(game.state.started)
            self.assertEqual(hands, {s: tuple(game.state.players[s].zones["hand"]) for s in "ABCD"})
            result = game.act("pilot:" + seat, {"a": action})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual([1, 0, 1, 0], [game.state.players[s].mulligans_taken for s in "ABCD"])
        for seat in "DB":
            self.assertEqual(hands[seat], tuple(game.state.players[seat].zones["hand"]))
        for seat in "CA":
            self.assertEqual(["pilot:" + seat], game.pending_principals())
            result = game.act("pilot:" + seat, {"a": "keep"})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.started)
        self.assertEqual("C", game.state.active_player)
        self.assertEqual(list("CDAB"), game.engine.apnap_order())

    def test_stale_recipient_invalidates_whole_prepared_batch_before_commit(self):
        from unittest.mock import patch

        engine = self.session(12018019).engine
        dealer = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="dealer")
        target = self.add_permanent(engine, seat="B", name="Mishra, Eminent One", ref="recipient")
        proposals = (
            self.proposal(engine, source=dealer, target="B", amount=1, event_id="damage:first"),
            self.proposal(engine, source=dealer, target=target, amount=1, event_id="damage:second"),
        )
        prepared = prepare_damage_batch(engine, proposals)
        original = engine._effective_card_data

        def no_longer_creature(card, *args, **kwargs):
            data = original(card, *args, **kwargs)
            if card.object_id == target.object_id:
                return {**data, "type_line": "Artifact"}
            return data

        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_effective_card_data", side_effect=no_longer_creature):
            with self.assertRaisesRegex(DamageError, "not damageable"):
                commit_prepared_damage_batch(engine, prepared)
            with self.assertRaises(DamageError):
                recipient_snapshot(engine, target.ref, actor="A")
            with self.assertRaises(DamageError):
                apply_damage_results_to_permanent(engine, target, 1)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(40, engine.state.players["B"].life)
        self.assertEqual(0, target.marked_damage)
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual(2, target.marked_damage)

    def test_bound_and_committed_recipients_keep_narrower_role_restrictions(self):
        from quorune.damage_modifier_state import (
            CHOSEN_REDIRECTION_DESTINATION, CONTROLLER_REDIRECTION_DESTINATION_TYPES,
            ENCHANTED_REDIRECTION_DESTINATION, TARGETED_CREATURE_REDIRECTION_DESTINATION,
        )
        from quorune.model import StackItem
        from quorune.rules.committed_sacrifice_damage import (
            committed_sacrifice_damage_followup, committed_sacrifice_damage_recipe,
            committed_sacrifice_damage_target,
        )
        from quorune.rules.damage_capability_shapes import source_self_damage_effect
        from quorune.rules.stack_damage_sources import bind_source_relative_damage

        engine = self.session(12018025).engine
        actor = "A"
        narrow = committed_sacrifice_damage_recipe("mountains")
        ordinary = committed_sacrifice_damage_recipe("creatures")
        for label, line, expected, planeswalker in (
            ("art", "Token Artifact", False, False),
            ("unit", "Token Artifact Creature", True, False),
            ("walker", "Token Planeswalker", True, True),
            ("battle", "Token Battle — Siege", True, False),
        ):
            with self.subTest(type_line=line):
                characteristics = {"type_line": line}
                if label == "unit":
                    characteristics.update(power="2", toughness="4")
                if label == "walker":
                    characteristics["loyalty"] = "5"
                if label == "battle":
                    characteristics["defense"] = "6"
                ref, = engine.create_token(
                    actor, name="Recipient " + label, characteristics=characteristics,
                    **({"battle_protector": "B"} if label == "battle" else {}),
                )
                card = engine._resolve_object(actor, ref, zones={"battlefield"})
                target = committed_sacrifice_damage_target({
                    "kind": "permanent", "ref": ref, "object_id": card.object_id,
                    "logical_object_id": card.logical_object_id,
                })
                item = StackItem(
                    stack_id="bound-" + label, ref="stack-" + label, kind="triggered_ability",
                    label="Source damage", controller=actor, source_object_id=card.object_id,
                )
                before = authoritative_state_hash(engine.state)
                bound = bind_source_relative_damage(
                    engine, source_self_damage_effect(), item, resolve=lambda _: ref,
                )
                self.assertEqual((ref, 1) if expected else (None, 0), (bound["target"], bound["amount"]))
                for recipe, permitted in ((ordinary, expected), (narrow, planeswalker)):
                    result = committed_sacrifice_damage_followup(engine, recipe, target, 3)
                    self.assertEqual([3] if permitted else [], [step["amount"] for step in result.effects])
                    self.assertFalse(committed_sacrifice_damage_followup(engine, recipe, target, 0).effects)
                types = engine._type_parts(line)[0]
                for role, allowed in (
                    (TARGETED_CREATURE_REDIRECTION_DESTINATION, expected),
                    (CHOSEN_REDIRECTION_DESTINATION, label in {"unit", "walker"}),
                    (ENCHANTED_REDIRECTION_DESTINATION, label == "unit"),
                ):
                    self.assertEqual(allowed, not CONTROLLER_REDIRECTION_DESTINATION_TYPES[role].isdisjoint(types))
                self.assertEqual(before, authoritative_state_hash(engine.state))
                engine.move_card(card.object_id, "graveyard", reason="departed recipient", log=False)
                self.assertFalse(committed_sacrifice_damage_followup(engine, ordinary, target, 3).effects)
                vanished = bind_source_relative_damage(
                    engine, source_self_damage_effect(), item, resolve=lambda _: None,
                )
                self.assertEqual((None, 0), (vanished["target"], vanished["amount"]))
