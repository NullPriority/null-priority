"""Resolution constraints and damage-source identities survive a choice round trip."""
from dataclasses import replace
import json
import unittest

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery
from quorune.semantic_choices.damage_prevention import ChooseDamageSourceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError
from quorune.semantic_choices.scalar import ChooseCardNameHandler


def resume(handler, effect):
    from test_damage_prevention_creation import DamageSourceChoiceHandlerTests

    continuation = replace(
        DamageSourceChoiceHandlerTests._continuation(effect), handler_id=handler.handler_id,
    )
    return SemanticChoiceContinuation.from_dict(json.loads(json.dumps(continuation.to_dict())))


def context(query):
    from test_damage_prevention_creation import DamageSourceChoiceHandlerTests

    return DamageSourceChoiceHandlerTests._context(query)


class ResolvingNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_entry_card_name_static_restrictions import EntryCardNameStaticRestrictionsTests

        class Catalog(EntryCardNameStaticRestrictionsTests):
            pass

        Catalog.setUpClass()
        cls.addClassCleanup(Catalog.tearDownClass)
        cls.fixture = Catalog()

    def test_resolution_uses_own_traits_after_round_trip(self):
        game = self.fixture.session(2472101)
        before = authoritative_state_hash(game.state)
        handler = ChooseCardNameHandler()
        query = SnapshotSemanticChoiceQuery(tuple("ABCD"), tuple("ABCD"))
        for allowed, denied, traits in (
            ("Stabwhisker the Odious", "Nezumi Shortfang", ["Legendary", "Creature"]),
            ("Discovery", "Dispersal", ["Sorcery"]),
            ("Chittering Host", "Island", ["Creature"]),
            ("Zoological Study", "Monster Manual", ["Sorcery"]),
            ("Charring Bite", "Twinmaw Stormbrood", ["Sorcery"]),
            ("Pest Friend", "Lluwen, Exchange Student", ["Sorcery"]),
            ("Bala Ged Recovery", "Bala Ged Sanctuary", []),
        ):
            with self.subTest(name=allowed):
                effect = {"op": "choose_card_name", "nonland": True}
                if traits:
                    effect["required_types"] = traits
                prepared = handler.prepare(effect, context(query))
                pending = resume(handler, prepared.continuation_effect)
                for value in (denied, "Fire // Ice", "Human", allowed.lower()):
                    answer = {"card_name": value, "required_types": [], "nonland": False}
                    names = game.engine._semantic_choice_canonical_names(answer, effect=pending.effect)
                    snapshot = replace(query, canonical_names=FrozenMap(names))
                    if value == allowed.lower():
                        result = handler.complete(pending, answer, snapshot)
                        self.assertEqual(allowed, result.intents[0].value)
                    else:
                        with self.assertRaises(SemanticChoiceError):
                            handler.complete(pending, answer, snapshot)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_malformed_restrictions_fail_at_offer_and_resume(self):
        game = self.fixture.session(2472102)
        query = SnapshotSemanticChoiceQuery(tuple("ABCD"), tuple("ABCD"))
        for fields in (
            {"required_types": "land"}, {"required_types": []}, {"required_types": [1]},
            {"required_types": ["land", "Land"]}, {"nonland": 1}, {"required_types": ["wizard"]},
            {"nonland": True, "required_types": ["land"]},
        ):
            effect = {"op": "choose_card_name", **fields}
            with self.assertRaises(SemanticChoiceError):
                ChooseCardNameHandler().prepare(effect, context(query))
            self.assertEqual({}, game.engine._semantic_choice_canonical_names(
                {"card_name": "Island"}, effect=effect,
            ))

    def test_meld_name_is_available_at_resolution_without_a_card_in_hand(self):
        fixture = self.fixture
        game = fixture.session(2472103)
        fixture.register_fixture_cards_on_add = False
        try:
            source = fixture.add(game.engine, "Pithing Needle", zone="hand")
        finally:
            fixture.register_fixture_cards_on_add = True
        fixture.prepare(game, mana={"C": 1})
        fixture.checkpoint(game)
        fixture.cast_for(game, "A", source)
        self.assertEqual("semantic.choice", fixture.resolve(game).kind)
        game = fixture.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        for name in ("Chittering Hosts", "Fire // Ice", "Chittering Host // Graf Rats"):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "card_name": name}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "card_name": "chittering host"})
        self.assertTrue(result.ok, result.summary)
        restored = fixture.replay(game, load=True)
        self.assertEqual("Chittering Host", restored.state.cards[source.object_id].annotations["chosen_name"])


class DamageSourceIdentityTests(unittest.TestCase):
    def test_reused_ref_cannot_replace_offered_incarnation(self):
        handler = ChooseDamageSourceHandler()
        row = ObjectQueryResult(
            "private-physical", "public-source", "?", "A", "A", "battlefield",
            logical_object_id="private-logical",
        )
        hidden = replace(row, object_id="secret", ref="hidden", zone="hand", known_to_actor=False)
        query = SnapshotSemanticChoiceQuery(
            tuple("ABCD"), tuple("ABCD"), object_rows=(row, hidden),
            materialized_damage_source_candidates=(row.ref,),
        )
        effect = {"op": "choose_damage_source", "shield": {
            "op": "create_damage_prevention_shield", "source": "shield-spell", "subject": "B",
            "mode": "next_instance", "duration": "until_end_of_turn",
        }}
        prepared = handler.prepare(effect, context(query))
        self.assertEqual((row.ref,), prepared.request.choice.legal_refs)
        for secret in ("private-physical", "private-logical", "secret", "hidden", "_source_identities"):
            self.assertNotIn(secret, str(prepared.request.payload()))
        pending = resume(handler, prepared.continuation_effect)
        before = pending.to_dict()
        answer = {"source": row.ref}
        for rows in (
            (replace(row, logical_object_id="new"),), (replace(row, object_id="new"),),
            (replace(row, zone="command"),), (row, row), (),
        ):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(pending, answer, replace(query, object_rows=rows))
            self.assertEqual(before, pending.to_dict())
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(effect, context(replace(query, object_rows=(row, row))))
        unsealed = dict(pending.effect)
        del unsealed["_source_identities"]
        with self.assertRaises(SemanticChoiceError):
            handler.complete(replace(pending, effect=FrozenMap(unsealed)), answer, query)
        success = handler.complete(pending, answer, query)
        self.assertEqual(row.ref, success.prepend_effects[0]["chosen_source"])
        self.assertNotIn("_source_identities", success.prepend_effects[0])


class LiveSourceTests(DamageReplacementPipelineBase):
    def test_same_public_ref_after_reentry_is_rejected_atomically(self):
        from test_prevention_immediate_sequencing import PreventionImmediateSequencingTests

        session = self.session(2472104)
        engine = session.engine
        fixture = PreventionImmediateSequencingTests()
        fixture.db = self.db
        source = self.add_permanent(engine, seat="B", name="Furnace of Rath", ref="public-247")
        _, item, program = fixture._stack_program(engine, "A")
        engine._begin_resolve_item(item, program.effects, program.destination, note="source identity")
        decision = session.packet("pilot:A", full=True)["decision"]
        self.assertIn(source.ref, {row["id"] for row in decision["ctx"]["objects"]})
        self.assertNotIn("_source_identities", str(decision))
        original = source.logical_object_id
        source.zone_change_counter += 1
        before = authoritative_state_hash(engine.state)
        self.assertFalse(fixture._choose_source(session, source.ref).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.cards[source.object_id].zone_change_counter -= 1
        result = fixture._choose_source(session, source.ref)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(original, engine.state.damage_prevention_shields[0].chosen_source.logical_object_id)

    def test_delayed_reference_expires_before_trigger_cleanup_for_every_seat(self):
        from quorune.damage_prevention_creation import (
            DamagePreventionCreationError, pin_chosen_damage_source,
        )
        from quorune.model import DelayedTrigger

        session = self.session(2472105, players=4)
        engine = session.engine
        state = engine.state
        source = self.add_permanent(engine, seat="B", name="Furnace of Rath", ref="public-248")
        engine._remove_from_zone(source)
        engine._reset_zone_change(source, "graveyard")
        source.zone = "graveyard"
        state.players["B"].zones["graveyard"].append(source.object_id)
        secret = next(card for card in state.cards.values() if card.owner == "D" and card.zone == "hand")
        trigger = DelayedTrigger(
            trigger_id="test-delay", ref="waiting-248", controller="A", label="Waiting reference",
            source_object_id=None, event_kind="end_step", condition={}, stack_template={},
            expires_turn_sequence=state.turn_sequence, referred_object_ids=[source.object_id, secret.object_id],
        )
        state.delayed_triggers.append(trigger)

        def candidates(actor):
            rows = engine._semantic_choice_object_rows(actor, {"op": "choose_damage_source"})
            return engine._semantic_choice_damage_source_candidates(actor, rows)

        for actor in "ABCD":
            offered = candidates(actor)
            self.assertIn(source.ref, offered)
            self.assertNotIn(secret.ref, offered)
        from quorune.object_query import ObjectQuerySpec

        predicate = ObjectQuerySpec(zones=("graveyard",), known_to_actor=True)
        pin = pin_chosen_damage_source(engine, source_ref=source.ref, controller="A", predicate=predicate)
        self.assertEqual(source.logical_object_id, pin.logical_object_id)
        effect = {"op": "choose_damage_source", "source_predicate": predicate.to_dict(),
                  "shield": {"op": "create_damage_prevention_shield"}}
        handler = ChooseDamageSourceHandler()
        query = engine._semantic_choice_query("B", effect=effect)
        prepared = handler.prepare(effect, context(query))
        self.assertIn(source.ref, prepared.request.choice.legal_refs)
        pending = resume(handler, prepared.continuation_effect)
        trigger.expires_turn_sequence = state.turn_sequence - 1
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, {"source": source.ref},
                             engine._semantic_choice_query("B", effect=pending.effect))
        for actor in "ABCD":
            self.assertNotIn(source.ref, candidates(actor))
        with self.assertRaises(DamagePreventionCreationError):
            pin_chosen_damage_source(engine, source_ref=source.ref, controller="A", predicate=predicate)
        self.assertTrue(trigger.active)
        trigger.expires_turn_sequence = None
        self.assertIn(source.ref, candidates("B"))
        trigger.active = False
        self.assertNotIn(source.ref, candidates("B"))
