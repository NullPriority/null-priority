"""Owner allocation, group redirects and object versus card count consumers."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

import test_impl248_30 as stickers
import test_meld_pair as meld
from inherited_composition_fixture import InheritedNativeFixture
from quorune.composition_departure_batch import prepare_composition_departure_batch
from quorune.composition_departure_commit import commit_prepared_composition_departures
from quorune.composition_order_model import CompositionOrderChoiceRequired, CompositionOrderRequest
from quorune.composition_ordering import (
    composition_resolution_actor, resolve_composition_departure, selected_composition_order,
)
from quorune.errors import GameRuleError
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.rules.name_stickers import placements
from quorune.zone_transitions import ZoneTransitionOwner


class DepartureTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(meld.MeldPairTests.setUpClass.__func__)
    pair = stickers.MeldStickers.pair

    def test_owner_pick_after_foreign_exile_order(self):
        game, root, other, markers = self.pair()
        owner = ZoneTransitionOwner(game.engine)

        def resume():
            return resolve_composition_departure(owner, root.object_id, "exile", reason="split")

        before = authoritative_state_hash(game.state)
        with composition_resolution_actor("B"):
            with self.assertRaises(CompositionOrderChoiceRequired) as initial:
                resume()
            order = initial.exception.request
            self.assertEqual("B", order.chooser)
            with selected_composition_order(order, (other.ref, root.ref)):
                with self.assertRaises(CompositionOrderChoiceRequired) as pending:
                    resume()
            pick = CompositionOrderRequest.from_dict(pending.exception.request.to_dict())
            self.assertEqual(("A", "stickers"), (pick.chooser, pick.current_destination))
            for refs in ((), ("unknown",), (root.ref, other.ref)):
                with self.assertRaises(ValueError):
                    pick.validate_order(refs)
            with self.assertRaises(ValueError):
                replace(pick, chooser="B", ordering_actor="B")
            self.assertEqual(before, authoritative_state_hash(game.state))
            with selected_composition_order(pick, (root.ref,)):
                moved = resume()
        self.assertEqual((other.ref, root.ref), tuple(card.ref for card in moved))
        restored = GameState.from_dict(game.state.to_dict())
        chosen = restored.cards[root.object_id]
        self.assertEqual([row.sticker for row in markers], [row.sticker for row in placements(chosen)])
        self.assertEqual([chosen.zone_timestamp + 1, chosen.zone_timestamp + 2],
                         [row.timestamp for row in placements(chosen)])
        self.assertEqual((), placements(restored.cards[other.object_id]))

    def test_group_redirect_before_optional_command(self):
        from quorune.commander_zones import commander_hand_library_replacement_effects
        from quorune.composition_commander_replacement_model import (
            CommanderZoneComponent, commander_component_destinations,
        )
        from quorune.composition_replacements import validate_composition_replacements
        from quorune.meld_model import _MELD_PAIRS
        from quorune.replacement.applicability import replacement_choice
        from quorune.replacement.application import apply_replacement
        from quorune.replacement_effects import (
            AffectedObject, ReplaceableEvent, ReplacementClass, ReplacementEffect,
        )

        fronts = next(names for names, result in _MELD_PAIRS if result == "Brisela, Voice of Nightmares")
        for index, name in enumerate(fronts):
            oid = str(index)
            component = CommanderZoneComponent(oid, oid+"@1", "front"+oid, "commander:A:1", "A", name)
            subject = SimpleNamespace(commander_components=(component,), object_ref="pair", logical_object_id="0@1")
            commands = commander_hand_library_replacement_effects(subject, maximum_destination_changes=1)
            redirects = tuple(ReplacementEffect(zone, "model:"+zone, "zone.change", ReplacementClass.OTHER,
                conditions={"destination": {"eq": "graveyard"}},
                operations=({"op": "set", "field": "destination", "value": zone},))
                for zone in ("library", "exile"))
            effects = (*commands, *redirects)
            event = ReplaceableEvent("pair:event", "zone.change", None, affected_object=AffectedObject("0", "A", "A"),
                payload={"object_ref": "pair", "logical_object_id": "0@1", "origin": "battlefield",
                         "destination": "graveyard", "commander_components": [component.to_dict()],
                         "commander_component_returns": [], "commander_destination_epoch": 0})
            choice = replacement_choice(event, effects)
            self.assertEqual({"library", "exile"}, set(choice.options))
            self.assertIsNone(replacement_choice(apply_replacement(choice, effects, "exile"), effects))
            library = apply_replacement(choice, effects, "library")
            pending = replacement_choice(library, effects)
            command, = pending.optional_options
            for decline in (False, True):
                result = apply_replacement(pending, effects, ("decline:" if decline else "") + command)
                replay = ReplaceableEvent.from_dict(result.to_dict())
                prepared = SimpleNamespace(event=replay, effects=effects, counter_events=(),
                                           keyword_grants=(), devour_sacrifices=(), destination="library")
                validate_composition_replacements(prepared)
                redirects_by_id = commander_component_destinations(replay.payload)
                self.assertEqual("library", replay.payload["destination"])
                self.assertEqual({} if decline else {oid: "command"}, redirects_by_id)
                self.assertNotIn(str(1-index), redirects_by_id)
                if not decline:
                    prepared.event = replace(replay, applied_effects=library.applied_effects)
                    with self.assertRaisesRegex(GameRuleError, "lacks an applied"):
                        validate_composition_replacements(prepared)

    def test_history_queries_count_objects_and_cards(self):
        from quorune.public_history_query_model import PublicHistoryQuerySpec, public_history_query_value

        game, root, other, markers = self.pair()
        ordinary = self.add(game.engine, "Plains", ref="third")
        owner = ZoneTransitionOwner(game.engine)
        history = game.state.turn_history
        history.arrival_history_version = history.graveyard_type_history_version = history.departure_history_version = 1

        def counts(state):
            return tuple(public_history_query_value(state, "A", PublicHistoryQuerySpec(event))
                         for event in ("permanent_left", "card_arrived_graveyard"))

        before = counts(game.state)
        batch = prepare_composition_departure_batch(owner, ((root.object_id, "graveyard"),
            (ordinary.object_id, "graveyard")), actor="C", reason="mixed departure")
        order = (other.ref, ordinary.ref, root.ref)
        with self.assertRaises(ValueError):
            batch.with_responses((order, (ordinary.ref,)))
        selected = batch.with_responses((order, (other.ref,)))
        self.assertEqual(before, counts(game.state))
        moved = commit_prepared_composition_departures(owner, selected)
        self.assertEqual(order, tuple(card.ref for card in moved))
        chosen = game.state.cards[other.object_id]
        self.assertEqual([row.sticker for row in markers], [row.sticker for row in placements(chosen)])
        self.assertEqual([chosen.zone_timestamp + 1, chosen.zone_timestamp + 2],
                         [row.timestamp for row in placements(chosen)])
        for state in (game.state, GameState.from_dict(game.state.to_dict())):
            self.assertEqual((2, 3), tuple(after - prior for after, prior in zip(counts(state), before)))
