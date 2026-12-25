from __future__ import annotations

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import keep_all, load_assets
from quorune import CommanderSession, GameConfig
from quorune.engine import GameRuleError
from quorune.model import StackItem
from quorune.record import checkpoint_envelope, replay_record
from quorune.semantics import SemanticProgram
from quorune.targets import TargetGroup
from engine_advance_support import reset_session_checkpoint_and_logs
from session_fixture_support import teardown_prepared_rules_cls


class ExactTargetingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def make_session(self, seed: int = 701) -> CommanderSession:
        decks = {"A": self.zimone, "B": self.mishra}
        config = GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        )
        if 2 not in self._prepared_rules_by_players:
            self._prepared_rules_by_players[2] = CommanderSession.prepare_rules(
                self.db,
                decks,
                review_profile=config.review_profile,
            )
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=config,
            prepared_rules=self._prepared_rules_by_players[2],
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        return session

    @staticmethod
    def card(engine, seat: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == name
        )

    def put_spell_on_stack(
        self,
        engine,
        seat: str,
        name: str,
        *,
        ref: str,
    ) -> StackItem:
        card = self.card(engine, seat, name)
        engine._remove_from_zone(card)
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=f"test-{ref}",
            ref=ref,
            kind="spell",
            controller=seat,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield"
                if self.db.lookup(name).is_permanent_spell
                else "graveyard"
            ),
            visibility=["A", "B"],
        )
        engine.state.stack.append(item)
        return item

    def test_single_opponent_resolution_query_keeps_protection_and_candidate_count(self):
        from unittest.mock import patch

        from quorune.selection import targeting
        from quorune.target_protection import TargetProtectionVerdict
        from quorune.targets import TargetPlan

        engine = self.make_session().engine
        group = TargetGroup(zones=("player",), categories=("player",), player_relation="opponent")
        plan = TargetPlan(groups=(group,))
        before = engine._optimization_stats("A")["target_candidates_generated"]
        with patch.object(engine, "_target_candidate_map", side_effect=AssertionError("Enumerated a closed domain")):
            legal = engine._resolution_target_candidates("A", plan, None, None)
            self.assertEqual({group.group_id: {"B"}}, legal)
            with patch.object(targeting, "target_protection_verdict_for_row",
                              return_value=TargetProtectionVerdict.SOURCE_PROHIBITION) as protection:
                legal = engine._resolution_target_candidates("A", plan, None, None)
                self.assertEqual({group.group_id: set()}, legal)
                self.assertEqual("B", protection.call_args.kwargs["row"]["ref"])
        self.assertEqual(before + 1, engine._optimization_stats("A")["target_candidates_generated"])

    def test_an_offer_empty_stack_and_treasure_resolution(self):
        session = self.make_session()
        engine = session.engine
        offer = self.card(engine, "A", "An Offer You Can't Refuse")
        birds = self.card(engine, "A", "Birds of Paradise")
        bloom = self.card(engine, "A", "Bloom Tender")
        for card in (birds, bloom):
            engine.move_card(card.object_id, "battlefield", controller="A")
        engine.move_card(offer.object_id, "hand")
        engine.state.players["A"].mana_pool["U"] = 1
        engine.state.priority_player = "A"

        empty_hints = engine._priority_action_hints("A")
        self.assertNotIn(offer.ref, empty_hints["cast"])
        self.assertTrue(
            any(
                item.get("card") == offer.ref
                and item.get("reason") == "mandatory_target_unavailable"
                for item in empty_hints["diagnostic"]["unpayable"]
            )
        )

        target = self.put_spell_on_stack(
            engine, "B", "Sol Ring", ref="S-target"
        )
        hints = engine._priority_action_hints("A")
        self.assertIn(offer.ref, hints["cast"])
        action = next(
            item
            for item in hints["actions"]
            if item.get("card") == offer.ref
        )
        self.assertEqual(
            [target.ref],
            action["target_schema"]["legal_refs"],
        )

        engine._issue_priority("A", hints)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"U": 1},
                "plan": "HOLD_INTERACTION",
                "reason": "Counter the exposed noncreature spell.",
            },
        )
        self.assertEqual(target.ref, session.commands[-1]["payload"]["targets"][0])
        offer_stack_ref = engine.state.stack[-1].ref
        for _ in range(8):
            if not any(
                item.ref == offer_stack_ref for item in engine.state.stack
            ):
                break
            principal = session.pending_principals()[0]
            passed = scenario.accepted_action(self, session.act,
                principal,
                {
                    "action_id": "pass",
                    "plan": "HOLD_INTERACTION",
                    "reason": "Pass priority for deterministic resolution.",
                },
            )

        self.assertFalse(
            any(item.ref == target.ref for item in engine.state.stack)
        )
        treasures = [
            card
            for card in engine.state.cards.values()
            if card.controller == "B"
            and card.zone == "battlefield"
            and card.printed_name == "Treasure Token"
        ]
        self.assertEqual(2, len(treasures))
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "record"
            session.save(output)
            self.assertTrue(replay_record(output, self.db, verify=True)["ok"])

    def test_nonqualifying_creature_spell_does_not_enable_offer(self):
        session = self.make_session(seed=702)
        engine = session.engine
        offer = self.card(engine, "A", "An Offer You Can't Refuse")
        engine.move_card(offer.object_id, "hand")
        engine.state.players["A"].mana_pool["U"] = 1
        self.put_spell_on_stack(
            engine, "B", "Goblin Engineer", ref="S-creature"
        )
        engine.state.priority_player = "A"
        self.assertNotIn(offer.ref, engine._priority_action_hints("A")["cast"])

    def test_modes_reb_and_pyroblast_use_actual_target_rules(self):
        session = self.make_session(seed=703)
        engine = session.engine
        reb = self.card(engine, "B", "Red Elemental Blast")
        pyro = self.card(engine, "B", "Pyroblast")
        blue = self.card(engine, "A", "Zimone and Dina")
        nonblue = self.card(engine, "B", "Sol Ring")
        engine.move_card(reb.object_id, "hand")
        engine.move_card(pyro.object_id, "hand")
        engine.move_card(blue.object_id, "battlefield", controller="A")
        engine.move_card(nonblue.object_id, "battlefield", controller="B")
        engine.state.players["B"].mana_pool["R"] = 2
        engine.state.priority_player = "B"
        hints = engine._priority_action_hints("B")
        reb_action = next(
            action for action in hints["actions"] if action.get("card") == reb.ref
        )
        pyro_action = next(
            action
            for action in hints["actions"]
            if action.get("card") == pyro.ref
        )
        self.assertEqual(
            [blue.ref],
            reb_action["target_schema"]["mode_schemas"]["mode_2"]["groups"][0][
                "legal_refs"
            ],
        )
        self.assertIn(
            nonblue.ref,
            pyro_action["target_schema"]["mode_schemas"]["mode_2"]["groups"][0][
                "legal_refs"
            ],
        )

    def test_count_distinct_and_partial_resolution(self):
        session = self.make_session(seed=704)
        engine = session.engine
        first = self.card(engine, "B", "Sol Ring")
        second = self.card(engine, "B", "Panharmonicon")
        source = self.card(engine, "A", "Force of Vigor")
        for card in (first, second):
            engine.move_card(card.object_id, "battlefield", controller="B")
        engine._remove_from_zone(source)
        source.zone = "stack"
        source.controller = "A"
        program = SemanticProgram(
            key="test:up-to-two",
            label="Test up to two",
            oracle_id=source.oracle_id,
            ability_id="test:up-to-two-targets",
            effects=[
                {"op": "destroy", "card": "$target.0"},
                {"op": "destroy", "card": "$target.1"},
            ],
            destination="graveyard",
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "artifact": True,
                "up_to": 2,
                "distinct": True,
            },
            trust_level="provisional",
        )
        engine.semantics.put(program)
        selected, grouped = engine._validate_semantic_targets(
            "A",
            program,
            [first.ref, second.ref],
            source_ref=source.ref,
        )
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets(
                "A",
                program,
                [first.ref, first.ref],
                source_ref=source.ref,
            )
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets(
                "A",
                program,
                [first.ref, second.ref, first.ref],
                source_ref=source.ref,
            )
        item = StackItem(
            stack_id="partial-target-test",
            ref="S-partial",
            kind="spell",
            controller="A",
            label=program.label,
            card_object_id=source.object_id,
            semantic_key=program.key,
            targets=selected,
            default_destination="graveyard",
            visibility=["A", "B"],
            context={
                "target_groups": grouped,
                "target_snapshots": {
                    ref: engine._target_snapshot(ref) for ref in selected
                },
                "targets_revalidated": False,
            },
        )
        engine.state.stack.append(item)
        engine.move_card(first.object_id, "graveyard", reason="response")
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("graveyard", second.zone)
        self.assertTrue(
            any(event.code == "target.illegal" for event in engine.state.events)
        )
        telemetry = engine.state.players["A"].stats["decision_optimization"]
        self.assertEqual(1, telemetry["targets_became_illegal_on_resolution"])

    def test_stack_self_reference_is_rejected_at_offer_commit_and_resolution(self):
        engine = self.make_session(seed=712).engine
        other = self.put_spell_on_stack(engine, "B", "Sol Ring", ref="S-other")
        item = self.put_spell_on_stack(engine, "A", "An Offer You Can't Refuse", ref="S-self")
        source = engine.state.cards[item.card_object_id]
        item.semantic_key = f"{source.oracle_id}:spell:front"
        program = engine.semantics.get(item.semantic_key)
        group = TargetGroup.from_mapping({"zones": ["stack"], "categories": ["spell"]})
        self.assertEqual([other.ref], engine._target_candidates("A", group, source_ref=item.ref))
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets("A", program, [item.ref], source_ref=item.ref)
        self.assertEqual([other, item], engine.state.stack)
        selected, grouped = engine._validate_semantic_targets(
            "A", program, [other.ref], source_ref=item.ref,
        )
        self.assertEqual([other.ref], selected)
        from quorune.selection.copy_targets import materialize_optional_stack_target_change
        item.targets = selected
        item.context.update(
            target_groups=grouped,
            target_snapshots={other.ref: engine._target_snapshot(other.ref)},
        )
        alternate = self.put_spell_on_stack(engine, "B", "Panharmonicon", ref="S-alternate")
        effect = {"stack": item.ref}
        key = f"A:{item.ref}"
        public, _ = materialize_optional_stack_target_change(engine, effect, None)
        offered = public[key]["public"]["legal_refs"]
        self.assertIn(alternate.ref, offered)
        self.assertNotIn(item.ref, offered)
        with self.assertRaises(GameRuleError):
            materialize_optional_stack_target_change(engine, effect, {"targets": [item.ref]})
        _, changed = materialize_optional_stack_target_change(
            engine, effect, {"targets": [alternate.ref]},
        )
        self.assertEqual([alternate.ref], changed[key]["targets"])
        self.assertEqual([other.ref], item.targets)
        engine._counter_stack_item(alternate.ref, as_rule=True, countered_by="B", reason="response")
        item.targets = [item.ref]
        item.context.update(
            target_groups={key: [item.ref] for key in grouped},
            target_snapshots={item.ref: engine._target_snapshot(item.ref)},
        )
        self.assertFalse(engine._revalidate_resolution_targets(item))
        self.assertEqual("graveyard", source.zone)
        self.assertEqual([other], engine.state.stack)

    def test_creature_target_zone_and_damage_recipient_limits(self):
        engine = self.make_session(seed=713).engine
        creature = next(card for card in engine.state.cards.values()
                        if card.owner == "B" and card.zone == "library"
                        and "creature" in engine._type_parts(
                            engine._effective_card_data(card)["type_line"])[0])
        ring = self.card(engine, "B", "Sol Ring")
        engine.move_card(ring.object_id, "battlefield", controller="B")
        engine.move_card(creature.object_id, "graveyard")
        plain = TargetGroup.from_mapping({"creature": True})
        dead = TargetGroup.from_mapping({"creature": True, "zones": ["graveyard"],
                                         "categories": ["card"]})
        self.assertNotIn(creature.ref, engine._target_candidates("A", plain))
        self.assertIn(creature.ref, engine._target_candidates("A", dead))
        engine.move_card(creature.object_id, "battlefield", controller="B")
        self.assertIn(creature.ref, engine._target_candidates("A", plain))
        spell = self.put_spell_on_stack(engine, "B", "Panharmonicon", ref="S-other")
        damage = TargetGroup.from_mapping({"zones": ["player", "battlefield"],
                                           "categories": ["player", "permanent"],
                                           "predicate": "damageable"})
        refs = engine._target_candidates("A", damage)
        self.assertTrue({"A", "B", creature.ref}.issubset(refs))
        self.assertNotIn(ring.ref, refs)
        self.assertNotIn(spell.ref, refs)

    def test_bestow_label_alone_cannot_save_an_ordinary_spell(self):
        engine = self.make_session(seed=714).engine
        target = self.put_spell_on_stack(engine, "B", "Sol Ring", ref="S-target")
        item = self.put_spell_on_stack(engine, "A", "An Offer You Can't Refuse", ref="S-offer")
        card = engine.state.cards[item.card_object_id]
        item.semantic_key = f"{card.oracle_id}:spell:front"
        item.targets, groups = engine._validate_semantic_targets(
            "A", engine.semantics.get(item.semantic_key), [target.ref], source_ref=item.ref,
        )
        item.context.update(cost_option="bestow", target_groups=groups,
                            target_snapshots={target.ref: engine._target_snapshot(target.ref)})
        engine._counter_stack_item(target.ref, as_rule=True, countered_by="B", reason="response")
        self.assertFalse(engine._revalidate_resolution_targets(item))
        self.assertEqual("graveyard", card.zone)

    def test_all_targets_illegal_counters_by_rules(self):
        session = self.make_session(seed=705)
        engine = session.engine
        offer = self.card(engine, "A", "An Offer You Can't Refuse")
        target = self.put_spell_on_stack(
            engine, "B", "Sol Ring", ref="S-doomed"
        )
        engine._remove_from_zone(offer)
        offer.zone = "stack"
        offer.controller = "A"
        program = engine.semantics.get(
            f"{offer.oracle_id}:spell:front"
        )
        selected, grouped = engine._validate_semantic_targets(
            "A", program, [target.ref], source_ref="S-offer"
        )
        item = StackItem(
            stack_id="offer-test",
            ref="S-offer",
            kind="spell",
            controller="A",
            label=offer.printed_name,
            card_object_id=offer.object_id,
            semantic_key=program.key,
            targets=selected,
            default_destination="graveyard",
            visibility=["A", "B"],
            context={
                "target_groups": grouped,
                "target_snapshots": {
                    target.ref: engine._target_snapshot(target.ref)
                },
                "targets_revalidated": False,
            },
        )
        engine.state.stack.append(item)
        engine._counter_stack_item(
            target.ref,
            as_rule=True,
            countered_by="B",
            reason="test response",
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("graveyard", offer.zone)
        self.assertTrue(
            any(
                event.code == "stack.counter"
                and event.details.get("stack") == item.ref
                and event.details.get("counter_kind") == "rules"
                for event in engine.state.events
            )
        )

        rows = session.projector.event_page("spectator", newest=True)["events"]
        self.assertTrue(any(row["code"] == "stack.counter"
                            and "An Offer You Can't Refuse did not resolve because all of its targets became illegal." == row["summary"]
                            for row in rows))

    def test_hidden_zones_are_rejected_by_target_schema(self):
        with self.assertRaises(ValueError):
            TargetGroup.from_mapping(
                {
                    "zones": ["hand"],
                    "categories": ["card"],
                    "count": 1,
                }
            )


if __name__ == "__main__":
    unittest.main()
