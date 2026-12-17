import unittest
from copy import copy
from types import SimpleNamespace as Row
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, apply_attacking_entry_move, attacking_card_entry_choice_facts,
    commit_attacking_entry, existing_attacker_choice,
)
from quorune.semantic_choices.attacking_card_entry import prepare_attacking_card_entry_choice
from quorune.semantic_choices.attacking_tokens import MyriadTokenDestinationChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.token_destination_plans import prepare_attacking_destinations
from quorune.token_creation import TokenCreationError, _assign_expanded_attacking_destinations


class BattleTests(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def query(self):
        return Row(active_seats=tuple("ABCD"), seats=tuple("ABCD"),
                   team_groups=(("A", "C"), ("B", "D")), objects=lambda **kw: ())

    def test_repair282_battle_BattleTests_entry(self):
        card = self.token("A")
        query = self.query()
        effect = existing_attacker_choice(card, None, None)
        vars(query).update(attacking_card_entry_choice_facts(self.engine, "A", effect))
        choice = prepare_attacking_card_entry_choice(effect, Row(actor="A", query=query))
        self.assertEqual(["B", "D"], [opt["id"] for opt in choice["options"]])
        commit_attacking_entry(self.engine, copy(card), AttackingEntryRecipient("B", None))
        self.assertNotIn(card.object_id, self.combat.attackers)
        prior = self.combat.declared_player_attacks
        apply_attacking_entry_move(self.engine, choice["then_by_choice"]["D"][0], actor="A", reason="effect")
        self.assertEqual("D", card.attacking)
        self.assertEqual(prior, self.combat.declared_player_attacks)

    def test_repair282_battle_BattleTests_token(self):
        query = self.query()
        specs = ({"_attacking_group": "any", "quantity": 2, "attacking": "B"},)
        query.token_creation_preview = lambda: specs
        ctx = Row(actor="A", query=query, stack_ref="S", stack_label="test")
        result = prepare_attacking_destinations({"quantity": 1, "name": "X", "tapped": True},
            ctx, operation="test", label="X", prefix="x")
        self.assertIsNone(result.request)
        assignments = result.preparation_intents[0].attacking_assignments
        rows = _assign_expanded_attacking_destinations(specs, assignments)
        self.assertEqual(["B", "B"], [r["attacking"] for r in rows])
        with self.assertRaises(TokenCreationError):
            _assign_expanded_attacking_destinations(specs, ("B", "D"))
        self.assertEqual(2, specs[0]["quantity"])

    def test_repair282_battle_BattleTests_myriad(self):
        handler = MyriadTokenDestinationChoiceHandler()
        query = self.query()
        effect = dict(op=handler.operation, player="A", copy_of="x",
                      defending_player="B", copy_snapshot={})
        for ref in ("one", "two"):
            ctx = Row(actor="A", query=query, stack_ref=ref, stack_label="Myriad")
            saved = handler.prepare(effect, ctx).continuation_effect
            self.assertEqual(("D",), tuple(saved["_opponents"]))
            response = {"attacking": {"myriad:D": "create"}}
            result = handler.complete(Row(effect=saved, stack_ref=ref), response, query)
            self.assertEqual(ref, result.prepend_effects[0]["_myriad_trigger"])
            with self.assertRaises(SemanticChoiceError):
                handler.complete(Row(effect=saved, stack_ref="other"), response, query)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(effect, defending_player="C"), ctx)

    def test_block_batch(self):
        attack = self.token("A", attacking="B")
        blockers = [self.token("B") for _ in range(3)]
        with patch.object(self.engine, "_dispatch_semantic_event", return_value=[]) as events:
            self.put(attack, *blockers)
            self.assertFalse(any(c.args[0] == "creature.blocks" for c in events.call_args_list))
            for card in blockers[:2]:
                card.phased_out = True
            self.engine._remove_invalid_combat_objects()
            changes = [c.args[1] for c in events.call_args_list if c.args[0] == "creature.block_count_changed"]
            self.assertEqual([(3, 1)], [(r["previous_block_counterpart_count"],
                                        r["block_counterpart_count"]) for r in changes])
            self.state.phase = "ending"
            self.assertEqual((), self.put(attack, self.token("B")))

    def test_repair282_battle_BattleTests_enlist(self):
        import test_impl242_16 as links
        from quorune.model import read_enlist_offer_version
        from quorune.record_state_provenance import format_state_versions

        fixture = links.EnlistLinkTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        for version in (None, 1):
            game, source, left, right = fixture.setup_attack(154282)
            game.state.enlist_offer_version = version
            fixture.checkpoint(game)
            restored = fixture.replay(game, load=True)
            current = restored.state.cards[source.object_id]
            self.assertEqual(version, read_enlist_offer_version(format_state_versions(restored.state)))
            row = fixture.offer(restored, current)
            self.assertEqual(2, row["maximum"])
            if version is None:
                self.assertNotIn("instance_keys", row)
                selection = left.ref
            else:
                first, second = row["instance_keys"]
                self.assertNotEqual(first, second)
                selection = {second: right.ref}
            fixture.declare(restored, current, selection)
            replay = fixture.replay(restored, load=True)
            self.assertEqual(version is None, replay.state.cards[left.object_id].tapped)
            self.assertEqual(version == 1, replay.state.cards[right.object_id].tapped)
        for invalid in (None, False, True, 2, "1"):
            with self.assertRaises(ValueError):
                read_enlist_offer_version({"enlist_offer_version": invalid})
