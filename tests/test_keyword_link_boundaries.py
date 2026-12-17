"""Links are created by the resolving ability and bound to actual zone objects."""

from dataclasses import replace
import unittest

import test_champion_native as champion
import test_hideaway_linked_play as hideaway
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION, LinkedAbilityExile
from quorune.linked_ability_exile_state import card_has_current_exile_link, public_linked_exile_refs
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class KeywordLinkBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for fixture in (champion.ChampionNativeTests, hideaway.HideawayLinkedPlayTests):
            fixture.setUpClass()
            cls.addClassCleanup(fixture.tearDownClass)

    def test_direct_champion_link_is_not_restored_by_unrelated_reexile(self):
        fixture = champion.ChampionNativeTests()
        for blink in (False, True):
            with self.subTest(blink=blink):
                game, source, victim, response = fixture.fixture(70272091)
                fixture.cast(game, "A", source)
                self.assertEqual("semantic.choice", fixture.resolve(game).kind)
                before = authoritative_state_hash(game.state)
                for refused in (source, response):
                    command = {"action_id": "choose", "cards": [refused.ref]}
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": "choose", "cards": [victim.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(fixture.resolve(game))
                game = fixture.replay(game, load=True)
                exiled = game.state.cards[victim.object_id]
                live = game.state.cards[source.object_id]
                self.assertEqual("exile", exiled.zone)
                raw, = exiled.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
                link = LinkedAbilityExile.from_dict(raw)
                self.assertEqual(live.logical_object_id, link.source.logical_object_id)
                self.assertEqual(exiled.logical_object_id, link.exiled.logical_object_id)

                def linked(pair):
                    return card_has_current_exile_link(
                        exiled, source_incarnation=live.logical_object_id, ability_pair=pair
                    )

                self.assertTrue(linked(link.ability_pair))
                self.assertFalse(linked("different-pair"))
                if blink:
                    game.engine.move_card(exiled.object_id, "hand", log=False)
                    game.engine.move_card(exiled.object_id, "exile", log=False)
                    self.assertNotEqual(link.exiled.logical_object_id, exiled.logical_object_id)
                    fixture.checkpoint(game)
                self.assertEqual(not blink, linked(link.ability_pair))
                self.assertEqual(
                    [] if blink else [exiled.ref],
                    list(public_linked_exile_refs(live, game.state.cards, lambda _: True)),
                )
                fixture.cast(game, "A", game.state.cards[response.object_id], [live.ref])
                self.assertIsNone(fixture.resolve(game))
                self.assertEqual("hand", live.zone)
                self.assertEqual("exile" if blink else "battlefield", exiled.zone)
                if not blink:
                    self.assertEqual("B", exiled.controller)
                fixture.replay(game, load=True)

    def test_hideaway_does_not_create_public_champion_links(self):
        fixture = hideaway.HideawayLinkedPlayTests()
        game, bridge, selected, _ = fixture.setup(70275091)
        game = fixture.enter_and_choose(game, bridge, selected)
        for current in (game, fixture.replay(game, load=True)):
            card = current.state.cards[selected.object_id]
            live = current.state.cards[bridge.object_id]
            self.assertTrue(card.face_down)
            self.assertTrue(live.tapped)
            self.assertEqual({"A"}, hideaway.face_down_exile_viewers(current.state, card))
            self.assertEqual([], list(public_linked_exile_refs(live, current.state.cards, lambda _: True)))
            for seat in ("B", "C", "D"):
                fixture.assert_hidden_exile(current, seat, selected)

    def test_hideaway_errata_has_a_separate_tapped_clause(self):
        fixture = hideaway.HideawayLinkedPlayTests()
        record = fixture.db.lookup(hideaway.NAME)
        lines = record.oracle_text.splitlines()
        tapped, = [line for line in lines if "enters tapped" in line]
        self.assertFalse(tapped.startswith("Hideaway"))
        for keep in (False, True):
            with self.subTest(keep=keep):
                text = "\n".join(line for line in lines if keep or line != tapped)
                ir = compile_oracle_card(
                    replace(record, oracle_text=text), capability_registry=fixture.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                selections = [
                    node for node in ir.faces[0].nodes
                    if any(effect.get("schema_version") == hideaway.HIDEAWAY_SELECTION_VERSION
                           for effect in node.effects)
                ]
                self.assertEqual(1, len(selections))
                self.assertEqual("permanent.enter.self", selections[0].event)
                self.assertNotIn("enters tapped", selections[0].text)
                self.assertEqual(keep, any("enters tapped" in n.text for n in ir.faces[0].nodes))
