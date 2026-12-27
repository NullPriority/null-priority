"""Source incarnation witnesses for the controller's return choice."""

import scenario_protocol_fixture as scenario
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.record import authoritative_state_hash


SOURCE = "Rescue, Pepper Potts"


def entry_game(case, seed, *, target="Sol Ring", owner="A", commander=False):
    """Use the selected real catalog without changing the Quickling fixture."""
    from common import resolve_pinned_card_db
    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    native = EntryReturnSourceIncarnationTests()
    native.db = CardDatabase(resolve_pinned_card_db())
    case.addCleanup(native.db.close)
    native.registry = load_default_capability_registry()
    leader = "Isamaru, Hound of Konda"
    native.deck = DeckDefinition("Entry return", [DeckEntry(leader, 1, "commander"),
                                                 DeckEntry("Plains", 30)], [leader])
    game = native.session(seed)
    source = native.add(game.engine, SOURCE, zone="hand", ref="entry-source")
    if commander:
        object_id, = game.state.players[owner].zones["command"]
        game.engine.move_card(object_id, "battlefield", reason="Commander witness")
        other = game.state.cards[object_id]
        modify_entry_object(game, other, "add_types", ["artifact"])
    else:
        other = native.add(game.engine, target, seat=owner, ref="entry-other") if target else None
    if owner != "A" and other:
        game.engine.change_control(other.object_id, "A", reason="Borrowed permanent")
    return native, game, source, other


def modify_entry_object(game, card, op, value=None, *, next_entry=False):
    from quorune.continuous_effect_state import commit_continuous_effect
    from quorune.continuous_effects import (
        ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
        ContinuousObjectIdentity, ContinuousOperation, Layer,
    )
    from quorune.object_predicate import ObjectQuerySpec

    layer, sublayer = {
        "copy_values": (Layer.COPY, "1a"),
        "add_ability": (Layer.ABILITY, "6"),
        "add_ability_fragment": (Layer.ABILITY, "6"),
        "remove_all_abilities": (Layer.ABILITY, "6"),
    }.get(op, (Layer.TYPE, "4"))
    identity = f"{card.object_id}@{card.zone_change_counter + 1}" if next_entry else card.logical_object_id
    stamp = game.engine._next_zone_timestamp()
    commit_continuous_effect(game.state, ContinuousEffect(
        effect_id=f"entry:{stamp}", source_id="entry:modifier", layer=layer, sublayer=sublayer,
        timestamp=stamp, operations=(ContinuousOperation(op, value),),
        origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(object_id=card.object_id, logical_object_id=identity),),
    ))


def enter(native, game, source, *, reserve=None):
    mana = {"C": 1, **(reserve or {}), "U": 1 + (reserve or {}).get("U", 0)}
    scenario.prepare_checkpoint(native, game, source, mana=mana)
    native.cast_for(game, "A", source, reserve=reserve)
    native.resolve_top(game)
    native.assertEqual("battlefield", game.state.cards[source.object_id].zone)
    native.assertEqual("semantic.target", game.state.pending_decision.kind)
    native.assertEqual(["pilot:A"], game.pending_principals())


def announce(native, game, target):
    refs = [target.ref] if target else []
    scenario.accepted_action(native, game.act, "pilot:A", {"action_id": "choose", "targets": refs})
    native.assertEqual("priority", game.state.pending_decision.kind)
    native.assertEqual(refs, list(game.state.stack[-1].targets))


class EntryReturnSourceIncarnationTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="entry-return-incarnation.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "combat-defending-player-cards.json",
            "entry-return-source-incarnation-cards.json",
        ),
        deck_name="Entry return incarnation",
        land="Generic Bound Plains",
    )

    def choose_return(self, session, expected):
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "return"})
        decision = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual("choice.apnap", decision["kind"])
        self.assertEqual([expected.ref], decision["ctx"]["options"])

    def test_actual_quickling_can_return_the_new_incarnation_for_its_earlier_trigger(self):
        session = self.session(400711807)
        source = self.add(session.engine, "Quickling", zone="hand")
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        bear = self.add(session.engine, "Grizzly Bears")
        scenario.prepare_checkpoint(self, session, source, blink, mana={"C": 1, "U": 1, "W": 1})
        self.cast_for(session, "A", source, reserve={"W": 1})
        self.resolve_top(session)
        original = session.state.stack[-1]
        original_incarnation = original.context["source_logical_object_id"]

        self.cast(session, "A", blink, [source.ref])
        self.resolve_top(session)
        new = session.state.stack[-1]
        current = session.state.cards[source.object_id]
        self.assertEqual(current.logical_object_id, new.context["source_logical_object_id"])
        self.assertNotEqual(original_incarnation, current.logical_object_id)

        self.choose_return(session, bear)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertEqual("hand", session.state.cards[bear.object_id].zone)
        self.assertEqual(original.ref, session.state.stack[-1].ref)
        self.choose_return(session, source)
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        for seat, target in (("B", source), ("A", bear)):
            result = session.act(f"pilot:{seat}", {"action_id": "choose", "cards": [target.ref]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [source.ref]})
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_actual_quickling_resolves_the_sacrifice_when_return_is_unavailable(self):
        session = self.session(118124001)
        source = self.add(session.engine, "Quickling", zone="hand")
        foreign = self.add(session.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, session, source, mana={"C": 1, "U": 1})
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[foreign.object_id].zone)
        before = authoritative_state_hash(session.state)
        rejected = scenario.rejected_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "return"})
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session, load=True)

    def test_bounceartifact_source_blink(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                native, game, source, target = entry_game(self, 422011 + blink)
                spell = native.add(game.engine, "Cloudshift" if blink else "Unsummon", zone="hand")
                enter(native, game, source, reserve={"W": 1} if blink else {"U": 1})
                announce(native, game, target)
                original = game.state.stack[-1]
                old_id = original.context["source_logical_object_id"]
                native.cast(game, "A", spell, [game.state.cards[source.object_id].ref])
                native.resolve_top(game)
                if blink:
                    self.assertNotEqual(old_id, game.state.cards[source.object_id].logical_object_id)
                    announce(native, game, None)
                    native.resolve_top(game)
                self.assertEqual(original.ref, game.state.stack[-1].ref)
                self.assertIsNone(native.resolve(game))
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield" if blink else "hand", game.state.cards[source.object_id].zone)
                self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
                native.replay(game)

    def test_bounceartifact_source_changes(self):
        native, game, source, target = entry_game(self, 422013)
        enter(native, game, source)
        announce(native, game, target)
        source = game.state.cards[source.object_id]
        modify_entry_object(game, source, "copy_values", {"name": "Changed", "card_types": ["artifact"]})
        current = game.engine._effective_card_data(source)
        self.assertEqual("Changed", current["name"])
        self.assertNotIn("creature", current["type_line"].casefold())
        self.assertIsNone(native.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
