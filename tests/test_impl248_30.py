"""CR 123.5a–c. Physical owner tests, independent of sticker instruction admission."""
import unittest
from unittest.mock import patch

import test_bound_effect_programs as programs
import test_meld_pair as meld
import test_permanent_composition as composition
from inherited_composition_fixture import InheritedNativeFixture
from quorune.composition_departure_commit import StickerSuccessor
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.meld_entry import commit_meld_entry, prepare_meld_entry
from quorune.model import GameState
from quorune.permanent_composition import MergePosition
from quorune.record import authoritative_state_hash
from quorune.rules.composition_merge import prepare_composition_merge
from quorune.rules.name_stickers import (
    ACCESS, Marker, MarkerKind, StickerInstruction, StickerMove, limited_registration, placements,
    resolve_sticker, unused_slots,
)
from quorune.zone_transitions import ZoneTransitionOwner


SHEET = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"
ART = Marker(SHEET, MarkerKind.ART, 0)
FLYING = Marker(SHEET, MarkerKind.ABILITY, 1)


def register(engine):
    player = engine.state.players["A"]
    player.stats[ACCESS] = limited_registration(opened=[SHEET], chosen=[SHEET])
    player.counters["ticket"] = 3


def place(engine, card, marker):
    return resolve_sticker(engine, StickerInstruction("A", card.object_id, card.logical_object_id, marker))


class MeldStickers(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(meld.MeldPairTests.setUpClass.__func__)

    def pair(self):
        game = self.session(123501)
        engine = game.engine
        first = self.add(engine, meld.SOURCE, zone="exile")
        second = self.add(engine, meld.PARTNER, zone="exile")
        register(engine)
        expected = (place(engine, second, FLYING), place(engine, first, ART))
        entry = prepare_meld_entry(engine, first, second, self.db.lookup(meld.RESULT, fuzzy=False), actor="A")
        owner = ZoneTransitionOwner(engine)
        commit_meld_entry(owner, entry, reason="CR 123.5a")
        root = engine.state.cards[first.object_id]
        self.assertEqual([row.sticker for row in expected], [row.sticker for row in placements(root)])
        self.assertEqual([root.zone_timestamp + 1, root.zone_timestamp + 2],
                         [row.timestamp for row in placements(root)])
        expected = placements(root)
        self.assertNotIn(second.object_id, engine.state.cards)
        self.assertIn("Flying", engine._effective_card_data(root)["keywords"])
        self.assertNotIn(FLYING, unused_slots(engine.state, "A"))
        return game, root, second, expected

    def test_duplicate_pool_rejected_before_mutating_carrier(self):
        from quorune.rules.composition_merge import combine_stickers
        from quorune.rules.name_stickers import MarkerPlacement, PLACEMENTS

        game = self.session(123503)
        root = self.add(game.engine, meld.SOURCE)
        partner = self.add(game.engine, meld.PARTNER, zone="exile")
        register(game.engine)
        existing = place(game.engine, root, ART)
        for invalid in (MarkerPlacement(ART, existing.timestamp + 1), MarkerPlacement(FLYING, existing.timestamp)):
            partner.annotations[PLACEMENTS] = [invalid.to_dict()]
            before = authoritative_state_hash(game.state)
            with self.assertRaises(ValueError):
                combine_stickers(root, partner)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_reverse_chronology_owner_choice_rollback_and_reload(self):
        game, root, partner, expected = self.pair()
        owner = ZoneTransitionOwner(game.engine)
        parent = root.logical_object_id
        def split(choice):
            return owner.depart_composition(
                root.object_id, "graveyard", physical_order=(root.object_id, partner.object_id),
                actor="B", chooser="A", reason="CR 123.5c", sticker_successor=choice,
            )
        for invalid in (None, StickerSuccessor("B", parent, partner.logical_object_id),
                        StickerSuccessor("A", parent, "expired@0"),
                        StickerSuccessor("A", "expired@0", partner.logical_object_id)):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                split(invalid)
            self.assertEqual(before, authoritative_state_hash(game.state))
        valid = StickerSuccessor("A", parent, partner.logical_object_id)
        before = authoritative_state_hash(game.state)
        with patch.object(ZoneTransitionOwner, "_commit_move", side_effect=RuntimeError("abort split")):
            with self.assertRaisesRegex(RuntimeError, "abort split"):
                split(valid)
        self.assertEqual(before, authoritative_state_hash(game.state))
        split(valid)
        for state in (game.state, GameState.from_dict(game.state.to_dict())):
            chosen = state.cards[partner.object_id]
            self.assertEqual("graveyard", chosen.zone)
            self.assertNotEqual(partner.logical_object_id, chosen.logical_object_id)
            self.assertEqual([row.sticker for row in expected], [row.sticker for row in placements(chosen)])
            self.assertEqual([chosen.zone_timestamp + 1, chosen.zone_timestamp + 2],
                             [row.timestamp for row in placements(chosen)])
            self.assertEqual((), placements(state.cards[root.object_id]))
            self.assertNotIn(ART, unused_slots(state, "A"))
        self.assertIn("Flying", game.engine._effective_card_data(game.state.cards[partner.object_id])["keywords"])

    def test_batch_rejects_duplicate_and_stale_choices(self):
        from quorune.composition_departure_batch import prepare_composition_departure_batch
        from quorune.composition_departure_commit import commit_prepared_composition_departures
        from quorune.rules.name_stickers import PLACEMENTS

        game, root, partner, expected = self.pair()
        owner = ZoneTransitionOwner(game.engine)
        choice = StickerSuccessor("A", root.logical_object_id, root.logical_object_id)

        def prepare():
            return prepare_composition_departure_batch(
                owner, ((root.object_id, "graveyard"),), actor="B", reason="CR 123.5c",
            ).with_orders(((partner.ref, root.ref),))

        batch = prepare()
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "Duplicate sticker"):
            commit_prepared_composition_departures(owner, batch, sticker_successors=(choice, choice))
        self.assertEqual(before, authoritative_state_hash(game.state))
        batch = prepare()
        game.state.cards[root.object_id].annotations[PLACEMENTS].pop()
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "ledger changed"):
            commit_prepared_composition_departures(owner, batch, sticker_successors=(choice,))
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.cards[root.object_id].annotations[PLACEMENTS] = [row.to_dict() for row in expected]
        commit_prepared_composition_departures(owner, prepare(), sticker_successors=(choice,))
        renewed = placements(game.state.cards[root.object_id])
        self.assertEqual([row.sticker for row in expected], [row.sticker for row in renewed])
        self.assertGreater(renewed[0].timestamp, expected[-1].timestamp)
        self.assertLess(renewed[0].timestamp, renewed[1].timestamp)
        self.assertEqual((), placements(game.state.cards[partner.object_id]))

    def test_hidden_split_releases_both_and_rejects_target(self):
        game, root, partner, _ = self.pair()
        owner = ZoneTransitionOwner(game.engine)
        kwargs = dict(physical_order=(partner.object_id, root.object_id), actor="A",
                      chooser="A", reason="hidden split")
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.depart_composition(root.object_id, "hand", **kwargs,
                sticker_successor=StickerSuccessor("A", root.logical_object_id, root.logical_object_id))
        self.assertEqual(before, authoritative_state_hash(game.state))
        owner.depart_composition(root.object_id, "hand", **kwargs)
        for oid in (root.object_id, partner.object_id):
            self.assertEqual("hand", game.state.cards[oid].zone)
            self.assertEqual((), placements(game.state.cards[oid]))
        self.assertTrue({ART, FLYING} <= set(unused_slots(game.state, "A")))


class MergeStickers(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(composition.CompositionCaptureNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(composition.CompositionCaptureNativeTests.tearDownClass.__func__)

    def test_incoming_slots_follow_merge_timestamp(self):
        self._merge_slots(incoming=True)

    def test_buried_sticker_on_live_carrier_once(self):
        self._merge_slots(incoming=False)

    def _merge_slots(self, *, incoming):
        helper = programs.BoundEffectProgramRuntimeTests
        session = helper.session(self, 123502)
        engine = session.engine
        root = helper.add(self, engine, "Ornithopter", ref="retained")
        spell = helper.add(self, engine, "Ornithopter", zone="hand", ref="top")
        action = helper.ready(self, session, spell, {})
        helper.checkpoint(self, session)
        self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        root = engine.state.cards[root.object_id]
        spell = engine.state.cards[spell.object_id]
        register(engine)
        on_spell = place(engine, spell, ART)
        stack_ref = next(item.ref for item in engine.state.stack if item.card_object_id == spell.object_id)
        def prepare():
            return prepare_composition_merge(
                engine, target=ContinuousObjectIdentity(root.object_id, root.logical_object_id),
                source=ContinuousObjectIdentity(spell.object_id, spell.logical_object_id),
                stack_ref=stack_ref, position=MergePosition.TOP,
            )

        before = authoritative_state_hash(engine.state)
        self.assertEqual(prepare(), prepare())
        self.assertEqual(before, authoritative_state_hash(engine.state))
        if incoming:
            place(engine, root, FLYING)
            plan = prepare()
            storage = ZoneTransitionOwner(engine).commit_composition_merge(plan)
            carrier = engine.state.cards[root.object_id]
            self.assertEqual([(ART, plan.timestamp + 1), (FLYING, plan.timestamp + 2)],
                             [(row.sticker, row.timestamp) for row in placements(carrier)])
            self.assertTrue(all(not placements(part.detached_card()) for part in storage.parts))
            restored = GameState.from_dict(engine.state.to_dict())
            self.assertEqual(placements(carrier), placements(restored.cards[root.object_id]))
            return
        marker = resolve_sticker(engine, StickerInstruction(
            "A", root.object_id, root.logical_object_id, ART,
            StickerMove(spell.object_id, spell.logical_object_id, on_spell.timestamp),
        ))
        # A controller change does not change the owner of the occupied slot.
        engine.state.players["A"].zones["battlefield"].remove(root.object_id)
        engine.state.players["B"].zones["battlefield"].append(root.object_id)
        root.controller = "B"
        plan = prepare()
        owner = ZoneTransitionOwner(engine)
        owner.commit_composition_merge(plan)
        carrier = engine.state.cards[root.object_id]
        self.assertEqual(("A", "B"), (carrier.owner, carrier.controller))
        renewed, = placements(carrier)
        self.assertEqual(marker.sticker, renewed.sticker)
        self.assertEqual(plan.timestamp + 1, renewed.timestamp)
        self.assertEqual((), placements(carrier.permanent_composition.parts[0].detached_card()))
        self.assertNotIn(ART, unused_slots(engine.state, "A"))
        owner.depart_composition(
            root.object_id, "graveyard", physical_order=(root.object_id, spell.object_id),
            chooser="A", actor="A", reason="CR 123.5b",
            sticker_successor=StickerSuccessor("A", carrier.logical_object_id, spell.logical_object_id),
        )
        successor, = placements(engine.state.cards[spell.object_id])
        self.assertEqual(marker.sticker, successor.sticker)
        self.assertGreater(successor.timestamp, renewed.timestamp)
        self.assertEqual((), placements(engine.state.cards[root.object_id]))
