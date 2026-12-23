"""Mana domains, paid stack objects, and the owner of a permitted card copy."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_named_card_copy as named
import test_controller_player_and_permanent_hexproof as protected
from quorune.mana import extract_mana_modes
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.util import normalize_mana_bundle, pay_mana_from_pool


class CopyAndManaTests(InheritedNativeFixture, TestCase):
    setUpClass = classmethod(named.NamedCardCopyTests.setUpClass.__func__)
    scene = named.NamedCardCopyTests.scene
    choose = named.NamedCardCopyTests.choose
    reject = named.NamedCardCopyTests.reject
    activate = named.NamedCardCopyTests.activate
    names = named.NamedCardCopyTests.names
    decision = named.NamedCardCopyTests.decision
    offered_copy = named.NamedCardCopyTests.offered_copy

    def test_any_color_vs_any_type_through_payment(self):
        ring = self.db.lookup("Sol Ring")
        for noun, keys in (("color", "WUBRG"), ("type", "WUBRGC")):
            with self.subTest(noun=noun):
                template = replace(ring, produced_mana=(),
                                   oracle_text=f"{{T}}: Add one mana of any {noun}.")
                modes = extract_mana_modes(template)
                self.assertCountEqual(
                    [{k: int(k == c) for k in "WUBRGC"} for c in keys],
                    [mode.bundle for mode in modes],
                )
                for mode in modes:
                    symbol, = [key for key, n in mode.bundle.items() if n]
                    remainder, spent = pay_mana_from_pool(mode.bundle, {symbol: 1})
                    self.assertEqual(0, sum(remainder.values()))
                    self.assertEqual(mode.bundle, spent)
        for invalid in ("GENERIC", "S", "X"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_mana_bundle({invalid: 1})

    def test_cardless_copy_can_be_countered_as_spell_only(self):
        from quorune.model import StackItem
        from quorune.stack_counter import counter_stack_item
        from quorune.targets import TargetGroup

        game = self.session(2641503)
        engine = game.engine
        self.assertFalse(game.state.stack)
        copy = StackItem("copy-no-card", "S-cardless", "spell_copy", "B", "Copy without a card")
        game.state.stack.append(copy)
        spells = TargetGroup(zones=("stack",), categories=("spell",))
        abilities = TargetGroup(zones=("stack",), categories=("ability",),
                                predicate="activated_or_triggered_ability")
        self.assertIsNone(copy.card_object_id)
        self.assertEqual([copy.ref], engine._target_candidates("C", spells))
        self.assertEqual([], engine._target_candidates("C", abilities))
        cards = set(game.state.cards)
        counter_stack_item(engine, copy.ref, countered_by="C")
        self.assertFalse(game.state.stack)
        self.assertEqual(cards, set(game.state.cards))
        self.assertEqual([], engine._target_candidates("C", spells))

    def test_donated_garth_copy_belongs_to_recipient_before_cast(self):
        game, source = self.scene(2641501)
        transfer = self.add(game.engine, "Donate", zone="hand")
        self.add(game.engine, "Fervor", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        self.cast(game, "A", transfer, ["B", source.ref])
        self.resolve_top(game)
        self.activate(game, source, actor="B")
        self.assertIn("Black Lotus", self.names(game, "B"))
        self.choose(game, "B", card_name="Black Lotus")
        game = self.replay(game, load=True)
        original = game.state.cards[source.object_id]
        self.assertEqual(("A", "B"), (original.owner, original.controller))
        card, response = self.offered_copy(game, "B", "Black Lotus")
        self.assertEqual(("B", "B"), (card.owner, card.controller))
        self.assertFalse(any(item.card_object_id == card.object_id for item in game.state.stack))
        command = {"action_id": "choose", "choice": "cast", "cast": response}
        self.reject(game, "A", command)
        before = len(game.engine._current_turn_history("spell_cast"))
        self.choose(game, "B", choice="cast", cast=response)
        for current in (game, self.replay(game, load=True)):
            copy = current.state.cards[card.object_id]
            spell = current.state.stack[-1]
            self.assertEqual(("B", "stack", "B", "spell", card.object_id),
                             (copy.owner, copy.zone, spell.controller, spell.kind, spell.card_object_id))
            self.assertEqual(before + 1, len(current.engine._current_turn_history("spell_cast")))


class PaidStackTests(InheritedNativeFixture, TestCase):
    setUpClass = classmethod(protected.ControllerPlayerAndPermanentHexproofTests.setUpClass.__func__)
    activation = protected.ControllerPlayerAndPermanentHexproofTests.activation

    def test_announcement_then_paid_activation_and_priority_rejection(self):
        game = self.session(2641502)
        source = self.add(game.engine, protected.SHALAI, zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 7, "W": 1, "G": 2})
        observe = commit.observe_cast_source_placement
        seen = []

        def record(host, item):
            if item.card_object_id == source.object_id:
                seen.append((host.state.stack[-1].ref == item.ref, item.kind,
                             host.state.cards[source.object_id].zone,
                             source.object_id in host.state.players["A"].zones["hand"],
                             sum(host.state.players["A"].mana_pool.values())))
            return observe(host, item)

        with patch.object(commit, "observe_cast_source_placement", record):
            self.cast_for(game, "A", source, reserve={"C": 4, "G": 2})
        self.assertTrue(seen)
        self.assertEqual({(True, "spell", "stack", False, 10)}, set(seen))
        self.assertEqual(6, sum(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        command = self.activation(game, source)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        ability, = game.state.stack
        self.assertEqual(("activated_ability", "A", source.object_id),
                         (ability.kind, ability.controller, ability.source_object_id))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(game.state.cards[source.object_id].counters.get("+1/+1"))
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.replay(game, load=True)
