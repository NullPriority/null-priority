import scenario_protocol_fixture as scenario
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
import test_vanishing_rules as upkeep_witness
import test_discard_effect_origin as discard_witness
from quorune.record import authoritative_state_hash

from quorune.compiler.draw_templates import static_draw_result_handler

from quorune.drawing import DrawEventRequest, QueuedDraw, prepare_draw_event, validate_prepared_draw

from quorune.replacement import (
    DiscardInsteadOfDraw,
    ReplacementClass,
    ReplacementEffect,
    operation_from_dict,
    operation_to_dict,
)
from quorune.replacement.operations import ReplacementOperationError
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

CHEKOV = "Pavel Chekov, First Posting"
RANDOM_BOTTOM = "replacement.draw.optional_choose_land_or_nonland_reveal_bottom_random"


class DrawDiscardReplacementModelTests(unittest.TestCase):
    def test_random_remainder_and_chosen_order_are_distinct_closed_draw_descriptors(self):
        from dataclasses import replace
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.drawing.continuation import DrawResume
        from quorune.drawing.library_choice_coordination import LibraryChoiceDrawContinuation
        from quorune.drawing.model import DrawError, DrawLibraryChoiceOccurrence
        from quorune.oracle_ir import compile_oracle_card
        from quorune.replacement.operations import ReplaceDrawWithLibraryChoice
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.draw_replacements import DrawReplacementSourceContext, default_draw_replacement_registry

        with CardDatabase(resolve_pinned_card_db()) as db:
            source = db.lookup(CHEKOV, fuzzy=False)
            self.assertEqual("473aba5a-5c87-4294-a556-f8aca0e5fe39", source.oracle_id)
            self.assertEqual(3, len(db.rulings(source)))
            chosen_text = db.lookup("Abundance", fuzzy=False).oracle_text
        registry = default_draw_replacement_registry()
        capabilities = load_default_capability_registry()
        context = DrawReplacementSourceContext("A-source", "physical", 3, "B", "A")
        results = {}
        for text, policy, version in ((chosen_text, "chosen", 1), (source.oracle_text, "random", 2)):
            with self.subTest(policy=policy):
                _, descriptor, dependencies = static_draw_result_handler(text)
                self.assertEqual(version, descriptor["schema_version"])
                self.assertEqual(policy == "random", RANDOM_BOTTOM in dependencies)
                self.assertNotIn("replacement.draw.opponent_multidraw_split", dependencies)
                actual = registry.replacement_effect(descriptor, context)
                self.assertTrue(actual.optional)
                operation, = actual.operations
                self.assertIsInstance(operation, ReplaceDrawWithLibraryChoice)
                self.assertEqual(policy, operation.remainder_order)
                wire = {"op": "replace_draw_with_library_choice"}
                if policy == "random":
                    wire["remainder_order"] = "random"
                self.assertEqual(wire, operation_to_dict(operation))
                self.assertEqual(operation, operation_from_dict(wire))
                self.assertEqual(actual, ReplacementEffect.from_dict(actual.to_dict()))
                prepared = prepare_draw_event(
                    DrawEventRequest("draw:choice", "A", 5, reason="choice", private=True),
                    apnap_order=("A", "B"), effects=(actual,), selections=(actual.effect_id,),
                )
                validate_prepared_draw(prepared, apnap_order=("A", "B"))
                self.assertEqual("library_choice", prepared.resolution.kind)
                self.assertEqual(actual.effect_id, prepared.resolution.library_choice_effect_id)
                occurrence = DrawLibraryChoiceOccurrence("A", "draw:choice", actual.effect_id, 5, 2, policy)
                step = LibraryChoiceDrawContinuation(occurrence, DrawResume.none(), 4)
                record = step.to_dict()
                self.assertEqual(version, record["schema_version"])
                self.assertEqual(policy == "random", "remainder_order" in record["occurrence"])
                self.assertEqual(step, LibraryChoiceDrawContinuation.from_dict(record))
                with self.assertRaises(DrawError):
                    LibraryChoiceDrawContinuation.from_dict({**record, "schema_version": 3-version})
                results[policy] = descriptor
        self.assertEqual({"chosen", "random"}, set(results))
        for key, other in (("random", "chosen"), ("chosen", "random")):
            for change in ({"modification": results[other]["modification"]},
                           {"condition": {"affected_player_relation": "any"}},
                           {"schema_version": True}, {"requires_complete_card_program": False}):
                with self.subTest(policy=key, change=change), self.assertRaises(SemanticNodeError):
                    registry.validate({**results[key], **change})
        for order in ("chosen", "shuffle", True, None):
            with self.assertRaises(ReplacementOperationError):
                operation_from_dict({"op": "replace_draw_with_library_choice", "remainder_order": order})
        for old, new in (("a random order", "the chosen order"), ("you may instead", "you instead"),
                         ("your hand", "your graveyard"), ("land or nonland", "creature or noncreature")):
            with self.subTest(changed=new):
                self.assertIn(old, source.oracle_text)
                changed = replace(source, oracle_text=source.oracle_text.replace(old, new))
                self.assertIsNone(static_draw_result_handler(changed.oracle_text))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=capabilities, capability_profile="commander_review",
                ).status)

    def test_library_choice_draw_requires_exact_optional_controller_definition(self):
        from quorune.replacement import application
        from quorune.replacement.operations import ReplaceDrawWithLibraryChoice
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.draw_replacements import (
            DrawReplacementSourceContext, LibraryChoiceDrawReplacementHandler,
        )

        text = (
            "If you would draw a card, you may instead choose land or nonland and reveal cards "
            "from the top of your library until you reveal a card of the chosen kind. "
            "Put that card into your hand and put all other cards revealed this way on the bottom "
            "of your library in any order."
        )
        _, descriptor, _ = static_draw_result_handler(text)
        handler = LibraryChoiceDrawReplacementHandler()
        source = DrawReplacementSourceContext("A-abundance", "source-1", 1, "A", "A")
        effect = handler.replacement_effect(descriptor, source)
        self.assertTrue(effect.optional)
        self.assertEqual((ReplaceDrawWithLibraryChoice(),), effect.operations)
        self.assertEqual(effect, ReplacementEffect.from_dict(effect.to_dict()))
        self.assertIsNone(static_draw_result_handler(text.replace("your library", "an opponent's library")))
        with self.assertRaises(SemanticNodeError):
            handler.validate({**descriptor, "condition": {"affected_player_relation": "any"}})
        with self.assertRaises(ReplacementOperationError):
            operation_from_dict({"op": "replace_draw_with_library_choice", "category": "land"})

        def witness():
            request = DrawEventRequest("draw:replacement-fixture", "A", 0, reason="fixture", private=True)
            prepared = prepare_draw_event(
                request, apnap_order=("A", "B"), effects=(effect,), selections=(effect.effect_id,),
            )
            self.assertEqual("library_choice", prepared.resolution.kind)
            self.assertFalse(prepared.event.payload["is_draw"])
            self.assertEqual(effect.effect_id, prepared.resolution.library_choice_effect_id)
            validate_prepared_draw(prepared, apnap_order=("A", "B"))

        witness()
        original = application._apply_draw_operation

        def drop_library_replacement(event, payload, children, operation, *, effect_id):
            if isinstance(operation, ReplaceDrawWithLibraryChoice):
                return
            return original(event, payload, children, operation, effect_id=effect_id)

        with patch.object(application, "_apply_draw_operation", side_effect=drop_library_replacement):
            with self.assertRaises(AssertionError):
                witness()

    def test_typed_discard_replacement_round_trips_as_one_closed_operation(self):
        operation = DiscardInsteadOfDraw()
        self.assertEqual({"op": "discard_instead_of_draw"}, operation_to_dict(operation))
        self.assertEqual(operation, operation_from_dict(operation_to_dict(operation)))
        source = ReplacementEffect(
            effect_id="discard:printed@3",
            source_id="printed@3",
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=(operation,),
        )
        self.assertEqual(source, ReplacementEffect.from_dict(source.to_dict()))

    def test_replacement_operation_rejects_extra_choices_or_outcomes(self):
        for field, value in (("count", 2), ("chooser", "source_controller"), ("discarded", True)):
            with self.subTest(field=field), self.assertRaises(ReplacementOperationError):
                operation_from_dict({"op": "discard_instead_of_draw", field: value})

    def test_replacement_seals_the_result_draw_until_discard_is_committed(self):
        effect = ReplacementEffect(
            effect_id="discard:printed@3",
            source_id="printed@3",
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=(DiscardInsteadOfDraw(),),
        )
        request = DrawEventRequest(
            "draw:conditional", "A", 3, reason="fixture", private=True,
            excluded_effect_ids=("ancestor",),
        )
        prepared = prepare_draw_event(request, apnap_order=("A", "B"), effects=(effect,))
        self.assertEqual("discard_or_mill", prepared.resolution.kind)
        self.assertFalse(prepared.event.payload["is_draw"])
        self.assertEqual((), prepared.resolution.result_draws)
        self.assertEqual(
            QueuedDraw("A", 1, "fixture", True, ("ancestor", effect.effect_id)),
            prepared.resolution.discard_followup,
        )
        validate_prepared_draw(prepared, apnap_order=("A", "B"))

    def test_compiler_accepts_only_the_sealed_discard_draw_or_mill_shape(self):
        text = (
            "If a player would draw a card except the first one they draw in each of their draw steps, "
            "that player discards a card instead. If the player discards a card this way, they draw a card. "
            "If the player doesn't discard a card this way, they mill a card."
        )
        _, descriptor, requirements = static_draw_result_handler(text)
        self.assertEqual("replacement.draw.discard_or_mill_after_first.v1", descriptor["handler_id"])
        self.assertEqual({"affected_player_relation": "any"}, descriptor["condition"])
        self.assertEqual({"operation": "discard_instead_of_draw"}, descriptor["modification"])
        self.assertEqual(
            ("zone.draw.discard_replacement_after_first", "zone.draw.result_generated_ordering",
             "zone.discard.typed_cause", "zone.mill.fixed"),
            requirements,
        )
        self.assertIsNone(static_draw_result_handler(text.replace("they mill a card", "they mill two cards")))
        self.assertIsNone(static_draw_result_handler(text.replace("If a player would", "If an opponent would")))


class DrawDiscardReplacementNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="discard-draw.sqlite3",
        sources=("draw-discard-replacement-cards.json",),
        deck_name="Draw discard test",
    )

    def _library_prefix(self, game, names, *, seat="A"):
        for object_id in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(object_id, "exile", semantic_events=False, reason="Fixture library")
        return tuple(
            self.add(game.engine, name, seat=seat, zone="library", ref=f"{seat}-public-prefix-{index}")
            for index, name in enumerate(reversed(names))
        )[::-1]

    def _abundance_offer(self, game, seat="A"):
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
        choice, = [option["id"] for option in options if option["id"] != "draw"]
        response = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": choice})
        self.assertEqual("draw.library_kind", game.state.pending_decision.kind)
        self.assertEqual(["pilot:" + seat], game.pending_principals())

    def test_abundance_reveals_one_prefix_and_orders_before_the_next_draw(self):
        game = self.session(121072016)
        source = self.add(game.engine, "Abundance")
        spell = self.add(game.engine, "Divination", zone="hand")
        first, second, match, tail = self._library_prefix(
            game, ("Reach Through Mists", "Divination", "Island", "Plains"),
        )
        scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 2, "U": 1})
        self.cast_for(game, "A", spell)
        self.assertIsNotNone(self.resolve(game))
        self._abundance_offer(game)

        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {"action_id": "choose", "category": "land"})
        self.assertNotIn(tail.ref, json.dumps(game.packet("pilot:A", full=True)["decision"]))
        game = self.replay(game, load=True)
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "category": "land"})
        self.assertEqual("draw.library_bottom", game.state.pending_decision.kind)
        self.assertEqual(0, self._draws(game))
        self.assertEqual("hand", game.state.cards[match.object_id].zone)
        reveal = next(event for event in reversed(game.state.events) if event.code == "library.reveal")
        self.assertEqual([first.ref, second.ref, match.ref], [row["ref"] for row in reveal.details["cards"]])

        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "order", "order": [tail.ref, first.ref]})
        game = self.replay(game, load=True)
        response = game.act("pilot:A", {"action_id": "order", "order": [second.ref, first.ref]})
        self.assertTrue(response.ok, response.summary)
        self.assertEqual([second.object_id, first.object_id], game.state.players["A"].zones["library"][:2])
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self.assertEqual("hand", game.state.cards[tail.object_id].zone)
        self.assertEqual(1, self._draws(game))
        self.replay(game, load=True)

    def test_abundance_can_order_every_card_and_replace_an_empty_turn_draw(self):
        game = self.session(121072017)
        source = self.add(game.engine, "Abundance")
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        first, second = self._library_prefix(game, ("Island", "Plains"))
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1})
        self.cast_for(game, "A", spell)
        self.assertIsNotNone(self.resolve(game))
        self._abundance_offer(game)
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "category": "nonland"})
        self.assertEqual("draw.library_bottom", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        response = game.act("pilot:A", {"action_id": "order", "order": [first.ref, second.ref]})
        self.assertTrue(response.ok, response.summary)
        self.assertEqual([first.object_id, second.object_id], game.state.players["A"].zones["library"])
        self.assertEqual(0, self._draws(game))
        self.replay(game, load=True)

        game = self.session(121072018)
        source = self.add(game.engine, "Abundance")
        self.assert_closed(game, source)
        self._library_prefix(game, ())
        self.prepare(game)
        upkeep_witness.VanishingRuntimeTests.upkeep(self, game, seat="A")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "draw.replacement")
        self.assertFalse(game.state.stack)
        self._abundance_offer(game)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "category": "land"})
        self.assertTrue(game.state.players["A"].in_game)
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.assertEqual(0, self._draws(game))
        self.assertFalse(any(event.code == "library.reveal" for event in game.state.events))
        self.replay(game, load=True)

    def test_abundance_replays_one_redirected_hand_move_before_bottom_order(self):
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game = self.session(121072019)
        source = self.add(game.engine, "Abundance")
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        first, second, match = self._library_prefix(game, ("Divination", "Reach Through Mists", "Island"))
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1})

        collect = zone_replacements.collect_zone_change_replacement_effects
        alternatives = tuple(
            ReplacementEffect(
                effect_id=f"fixture:library-choice-move-{zone}",
                source_id="fixture:library-choice-move",
                event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                conditions={"origin": {"eq": "library"}, "destination": {"eq": "hand"}},
                operations=(SetField("destination", zone),),
            )
            for zone in ("exile", "graveyard")
        )

        def with_redirects(host, **kwargs):
            return (*collect(host, **kwargs), *alternatives)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=with_redirects):
            self.cast_for(game, "A", spell)
            self.assertIsNotNone(self.resolve(game))
            self._abundance_offer(game)
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "category": "land"})
            self.assertEqual("replacement.order", game.state.pending_decision.kind)
            self.assertEqual("library", game.state.cards[match.object_id].zone)
            self.assertEqual(0, self._draws(game))
            game = self.replay(game, load=True)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            exile, = [row["id"] for row in options if "library-choice-move-exile" in row["id"]]
            command = {"action_id": "choose", "replacement": exile}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            self.assertTrue(game.act("pilot:A", command).ok)
            self.assertEqual("exile", game.state.cards[match.object_id].zone)
            self.assertEqual("draw.library_bottom", game.state.pending_decision.kind)
            self.assertEqual(1, sum(event.code == "library.reveal" for event in game.state.events))
            self.assertTrue(game.act("pilot:A", {"action_id": "order", "order": [second.ref, first.ref]}).ok)
            self.assertEqual([second.object_id, first.object_id], game.state.players["A"].zones["library"])
            self.assertEqual(0, self._draws(game))
            self.replay(game, load=True)

    def _chekov_scene(self, seed, names, *, seat="A", via_hand=False):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase

        if "db" not in vars(self):
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
        game = self.session(seed)
        source = self.add(game.engine, CHEKOV, ref="library-pilot", seat=seat,
                          zone="hand" if via_hand else "battlefield")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        prefix = self._library_prefix(game, names)
        for card in prefix:
            card.known_to = []
            card.revealed_to = []
        return game, source, prefix

    def _category(self, game, category):
        self.assertEqual("draw.library_kind", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "category": category})

    def _reveal_rows(self, game):
        return [[row["ref"] for row in event.details["cards"]]
                for event in game.state.events if event.code == "library.reveal"]

    def test_replaced_draws_choose_each_category_separately_and_resume_the_draw_sequence(self):
        game, source, (first, second, third, tail) = self._chekov_scene(
            121073100, ("Island", "Plains", "Divination", "Forest"), via_hand=True,
        )
        spell = self.add(game.engine, "Concentrate", zone="hand", ref="three-draws")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 4, "U": 3, "G": 1})
        self.cast_for(game, "A", source, reserve={"C": 2, "U": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(4, sum(game.state.players["A"].mana_pool.values()))
        self.cast_for(game, "A", spell)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertTrue(all(item.kind == "spell" for item in game.state.stack))
        self.assertEqual([], self._reveal_rows(game))
        self._abundance_offer(game)
        for bad in ({"category": "artifact"}, {"category": ["land", "land"]},
                    {"category": "land", "order": [second.ref]}, {"category": "land", "card": third.ref}):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", **bad})
        self._category(game, "land")
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.assertEqual(0, self._draws(game))
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "category": "land"})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self.assertEqual(1, self._draws(game))
        self.assertEqual("hand", game.state.cards[second.object_id].zone)
        self._abundance_offer(game)
        game = self.replay(game, load=True)
        self._category(game, "nonland")
        self.assertEqual(1, self._draws(game))
        self.assertEqual("hand", game.state.cards[third.object_id].zone)
        self.assertEqual([tail.object_id], game.state.players["A"].zones["library"])
        self.assertEqual([[first.ref], [third.ref]], self._reveal_rows(game))
        ids = [event.details["draw_event_id"] for event in game.state.events
               if event.code == "card.draw.replaced.library_choice"]
        self.assertEqual((2, 2), (len(ids), len(set(ids))))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        # CR 121.6c. A rider on the specifically drawn card cannot discard
        # the nonland put into hand by a replacement of that draw.
        from quorune.drawing.model import DiscardDrawnCardUnlessType, RevealDrawnCard
        game, _, (substitute,) = self._chekov_scene(121073101, ("Grizzly Bears",))
        game.engine._begin_draw_sequence(
            "A", 1, reason="Specifically drawn card", private=True,
            post_draw_actions=(RevealDrawnCard(), DiscardDrawnCardUnlessType(card_type="land")),
        )
        self.checkpoint(game)
        self._abundance_offer(game)
        self._category(game, "nonland")
        self.assertEqual(("hand", 0), (game.state.cards[substitute.object_id].zone, self._draws(game)))
        self.replay(game, load=True)

    def test_chekov_omitting_random_bottom_changes_the_next_card_and_restores(self):
        from quorune.drawing import library_choice_coordination

        game, source, cards = self._chekov_scene(
            121073190, ("Divination", "Grizzly Bears", "Island", "Forest", "Plains"), via_hand=True,
        )
        first, second, match, next_card, tail = cards
        spell = self.add(game.engine, "Reach Through Mists", zone="hand", ref="replacement-draw")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 2, "U": 2, "G": 1})
        self.cast_for(game, "A", source, reserve={"U": 1})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", spell)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self._abundance_offer(game)
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def finish(session):
            self._category(session, "land")
            self.assertFalse(session.state.stack)
            self.assertEqual([[first.ref, second.ref, match.ref]], self._reveal_rows(session))
            self.assertEqual("hand", session.state.cards[match.object_id].zone)
            self.assertEqual(0, self._draws(session))
            return tuple(session.state.players["A"].zones["library"])

        expected = finish(game)
        self.assertCountEqual([first.object_id, second.object_id], expected[:2])
        self.assertEqual((tail.object_id, next_card.object_id), expected[2:])
        # Omit only the committed bottom move after Chekov's normal optional replacement.
        with patch.object(library_choice_coordination, "commit_random_library_bottom_order",
                          return_value=None) as missing_bottom:
            broken = finish(omitted)
            missing_bottom.assert_called_once()
            self.assertEqual([first.object_id, second.object_id],
                             [card.object_id for card in missing_bottom.call_args.args[3]])
        self.assertEqual((tail.object_id, next_card.object_id, second.object_id, first.object_id), broken)
        self.assertNotEqual(next_card.object_id, broken[-1])
        self.assertEqual(expected, finish(restored))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def test_chekov_random_replacement_requires_each_verified_supplier(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT, resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.lookup(CHEKOV, fuzzy=False)
            chosen = db.lookup("Abundance", fuzzy=False)
        suppliers = {"library.select.reveal_until_controller", "zone.change.destination_replacement",
                     "zone.draw.result_generated_ordering"}
        self.assertEqual(suppliers, set(self.registry.capability(RANDOM_BOTTOM)["dependencies"]))
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        tests = set(discover_tests(ROOT).values())

        def compile_with(registry, record=card):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        original = compile_with(self.registry)
        self.assertEqual("exact", original.status, original.material_residuals)
        for dependency in sorted({RANDOM_BOTTOM, *suppliers}):
            with self.subTest(withdrawn=dependency):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == dependency)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withhold one random-bottom authority"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=tests,
                )
                ir = compile_with(denied)
                self.assertNotEqual("exact", ir.status)
                blockers = {b for residual in ir.material_residuals for b in residual.blockers}
                self.assertTrue(any(f"status:{dependency}:blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                if dependency == RANDOM_BOTTOM:
                    self.assertEqual("exact", compile_with(denied, chosen).status)
        self.assertEqual(original.semantic_hash, compile_with(self.registry).semantic_hash)

    def test_revealed_prefix_puts_first_match_in_hand_and_randomizes_only_the_remainder(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        cases = (
            ("land", ("Bala Ged Recovery // Bala Ged Sanctuary", "Divination", "Dryad Arbor"), 2),
            ("nonland", ("Dryad Arbor", "Island", "Plains", "Bala Ged Recovery // Bala Ged Sanctuary"), 3),
            ("land", ("Divination", "Island"), 1),
        )
        seen = set()
        for n, (category, names, match_index) in enumerate(cases):
            with self.subTest(category=category, prefix=names):
                game, source, cards = self._chekov_scene(121073110+n, (*names, "Grizzly Bears", "Plains"))
                revealed, hidden = cards[:match_index+1], cards[match_index+1:]
                spell = self.add(game.engine, "Reach Through Mists", zone="hand", ref="prefix-spell")
                scenario.prepare_checkpoint(self, game, source, spell, mana={"U": 1})
                self.cast_for(game, "A", spell)
                self.assertEqual("draw.replacement", self.resolve(game).kind)
                self._abundance_offer(game)
                for who in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(who, full=True))
                    for card in cards:
                        self.assertNotIn(card.ref, packet)
                game = self.replay(game, load=True)
                shuffle = ZoneTransitionOwner._shuffle_private_pile
                calls = []

                def observe(owner, ordered, stream):
                    calls.append(tuple(ordered))
                    return shuffle(owner, ordered, stream)

                with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", observe):
                    self._category(game, category)
                self.assertEqual([tuple(c.object_id for c in revealed[:-1])], calls)
                self.assertEqual([[card.ref for card in revealed]], self._reveal_rows(game))
                self.assertEqual(0, self._draws(game))
                self.assertEqual("hand", game.state.cards[revealed[-1].object_id].zone)
                library = game.state.players["A"].zones["library"]
                self.assertCountEqual([card.object_id for card in revealed[:-1]], library[:match_index])
                self.assertEqual([card.object_id for card in reversed(hidden)], library[match_index:])
                self.assertFalse(any(ev.code == "library.shuffle" for ev in game.state.events))
                self.assertFalse(game.state.stack)
                if match_index > 1:
                    for original in revealed[:-1]:
                        current = game.state.cards[original.object_id]
                        self.assertFalse(current.known_to)
                        self.assertFalse(current.revealed_to)
                for who in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(who, full=True)
                    self.assertTrue(any(e.get("c") == "library.reveal" for e in packet["events"]))
                    for card in hidden:
                        self.assertNotIn(card.ref, json.dumps(packet))
                bottom, = [e for e in game.state.events if e.code == "library.revealed_remainder_bottom"]
                self.assertEqual({"count", "draw_event_id"}, set(bottom.details))
                self.assertEqual(match_index, bottom.details["count"])
                self.replay(game, load=True)
                seen.add(match_index)
        self.assertEqual({1, 2, 3}, seen)

    def test_empty_and_no_match_replacements_do_not_attempt_a_draw(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, cards = self._chekov_scene(121073120, ("Forest", "Island", "Dryad Arbor"))
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"U": 1})
        self.cast_for(game, "A", spell)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self._abundance_offer(game)
        before = tuple(game.state.players["A"].zones["hand"])
        shuffle = ZoneTransitionOwner._shuffle_private_pile
        original = []

        def record(owner, ordered, stream):
            original.append(tuple(ordered))
            return shuffle(owner, ordered, stream)

        with patch.object(ZoneTransitionOwner, "_shuffle_private_pile", record):
            self._category(game, "nonland")
        self.assertEqual([tuple(c.object_id for c in cards)], original)
        self.assertEqual([[card.ref for card in cards]], self._reveal_rows(game))
        self.assertEqual(before, tuple(game.state.players["A"].zones["hand"]))
        self.assertCountEqual(original[0], game.state.players["A"].zones["library"])
        self.assertEqual(0, self._draws(game))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)
        outcomes = {}
        for n, answer in enumerate(("land", "nonland", "draw")):
            with self.subTest(empty_library=answer):
                game, source, _ = self._chekov_scene(121073121+n, ())
                self.prepare(game)
                upkeep_witness.VanishingRuntimeTests.upkeep(self, game, seat="A")
                self.checkpoint(game)
                self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "draw.replacement")
                self.assertFalse(game.state.stack)
                if answer == "draw":
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
                else:
                    self._abundance_offer(game)
                    game = self.replay(game, load=True)
                    self._category(game, answer)
                player = game.state.players["A"]
                outcomes[answer] = (player.in_game, player.attempted_empty_draw)
                self.assertEqual(0, self._draws(game))
                self.assertEqual([], self._reveal_rows(game))
                self.replay(game, load=True)
        self.assertEqual({"land": (True, False), "nonland": (True, False), "draw": (False, True)}, outcomes)

    def test_random_bottom_resumes_redirected_hand_moves_with_private_replay_and_rollback(self):
        from quorune.drawing.library_choice_coordination import LibraryChoiceDrawContinuation
        from quorune.drawing.model import DrawError
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, source, (a, b, match, tail) = self._chekov_scene(
            121073130, ("Grizzly Bears", "Divination", "Island", "Plains"),
        )
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        scenario.prepare_checkpoint(self, game, source, spell, mana={"U": 1})
        collect = zone_replacements.collect_zone_change_replacement_effects
        # Supply competing destination replacements only. The existing choice and
        # ordinary move owners must still run the complete printed instruction.
        redirects = tuple(
            ReplacementEffect(
                effect_id=f"fixture:category-move-{dest}", source_id="fixture:category-move",
                event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                conditions={"origin": {"eq": "library"}, "destination": {"eq": "hand"}},
                operations=(SetField("destination", dest),),
            ) for dest in ("exile", "graveyard")
        )

        def with_redirects(host, **kwargs):
            return (*collect(host, **kwargs), *redirects)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=with_redirects):
            self.cast_for(game, "A", spell)
            self.assertEqual("draw.replacement", self.resolve(game).kind)
            self._abundance_offer(game)
            self.assertNotIn(tail.ref, json.dumps(game.packet("pilot:A", full=True)))
            category = {"action_id": "choose", "category": "land"}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", category)
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**category, "remainder_order": "chosen"})
            game = self.replay(game, load=True)
            self._category(game, "land")
            self.assertEqual("replacement.order", game.state.pending_decision.kind)
            self.assertEqual("library", game.state.cards[match.object_id].zone)
            self.assertEqual([[a.ref, b.ref, match.ref]], self._reveal_rows(game))
            step = game.state.pending_decision.continuation["draw_library_choice"]
            self.assertEqual("random", step["occurrence"]["remainder_order"])
            with self.assertRaises(DrawError):
                LibraryChoiceDrawContinuation.from_dict({**step, "schema_version": 1})
            game = self.replay(game, load=True)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            exile, = [row["id"] for row in options if "category-move-exile" in row["id"]]
            command = {"action_id": "choose", "replacement": exile}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", category)
            counter = game.state.cards[match.object_id].zone_change_counter
            game.state.cards[match.object_id].zone_change_counter += 1
            try:
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            finally:
                game.state.cards[match.object_id].zone_change_counter = counter
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertFalse(game.state.stack)
            self.assertEqual("exile", game.state.cards[match.object_id].zone)
            self.assertEqual([[a.ref, b.ref, match.ref]], self._reveal_rows(game))
            library = game.state.players["A"].zones["library"]
            self.assertEqual(tail.object_id, library[-1])
            self.assertCountEqual([a.object_id, b.object_id], library[:-1])
            self.assertEqual(0, self._draws(game))
            for who in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertNotIn(tail.ref, json.dumps(game.packet(who, full=True)))
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            self.replay(game, load=True)

    def test_competing_draw_sources_follow_current_controller_and_do_not_repeat(self):
        witnessed = set()
        for n, selected in enumerate(("library-pilot", "ordinary-order")):
            with self.subTest(replacement=selected):
                game, source, (a, b, match) = self._chekov_scene(121073140+n, ("Divination", "Opt", "Island"))
                ordered = self.add(game.engine, "Abundance", ref="ordinary-order")
                spell = self.add(game.engine, "Reach Through Mists", zone="hand")
                scenario.prepare_checkpoint(self, game, source, ordered, spell, mana={"U": 1})
                self.cast_for(game, "A", spell)
                self.assertEqual("draw.replacement", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(3, len(options))
                choice, = [r["id"] for r in options if r["label"].startswith(selected + ":")]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice})
                self._category(game, "land")
                if selected == "ordinary-order":
                    self.assertEqual("draw.library_bottom", game.state.pending_decision.kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "order": [b.ref, a.ref]})
                    self.assertEqual([b.object_id, a.object_id], game.state.players["A"].zones["library"])
                self.assertEqual(1, sum(ev.code == "card.draw.replaced.library_choice" for ev in game.state.events))
                self.assertEqual("hand", game.state.cards[match.object_id].zone)
                self.assertEqual(0, self._draws(game))
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)
                witnessed.add(selected)

        cases = (
            ("opponent", "B", None, {}, False),
            ("control", "B", "Act of Treason", {"C": 2, "R": 1}, True),
            ("copy", "B", "Clone", {"C": 3, "U": 1}, True),
            ("loss", "A", "Turn to Frog", {"C": 1, "U": 1}, False),
            ("phased", "A", "Slip Out the Back", {"U": 1}, False),
            ("departure", "A", "Unsummon", {"U": 1}, False),
        )
        for i, (kind, owner, modifier, mana, active) in enumerate(cases):
            with self.subTest(current_source=kind):
                game, source, (top, _) = self._chekov_scene(121073150+i, ("Island", "Forest"), seat=owner)
                spell = self.add(game.engine, "Reach Through Mists", zone="hand", ref="check-source-draw")
                change = self.add(game.engine, modifier, zone="hand") if modifier else None
                scenario.prepare_checkpoint(self, game, source, spell, mana={**mana, "U": mana.get("U", 0)+1})
                if change is not None:
                    targets = [] if kind == "copy" else [source.ref]
                    self.cast_for(game, "A", change, targets, reserve={"U": 1})
                    if kind == "copy":
                        self.assertEqual("replacement.order", self.resolve(game).kind)
                        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                        model, = [r["id"] for r in offered if source.ref in r["id"] and not r["id"].startswith("decline:")]
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": model})
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", spell)
                pending = self.resolve(game)
                if active:
                    self.assertEqual("draw.replacement", pending.kind)
                    self._abundance_offer(game)
                    self._category(game, "land")
                else:
                    self.assertIsNone(pending)
                self.assertEqual("hand", game.state.cards[top.object_id].zone)
                self.assertEqual(0 if active else 1, self._draws(game))
                self.assertEqual([[top.ref]] if active else [], self._reveal_rows(game))
                self.replay(game, load=True)
                witnessed.add(kind)
        self.assertEqual({"library-pilot", "ordinary-order", "opponent", "control", "copy", "loss",
                          "phased", "departure"}, witnessed)

        game, source, (first, second) = self._chekov_scene(121073160, ("Island", "Plains"))
        self.assert_requires_capability(source.oracle_id, RANDOM_BOTTOM)
        limiter = self.add(game.engine, "Narset, Parter of Veils", seat="B")
        limiter.counters["loyalty"] = 5
        spell = self.add(game.engine, "Divination", zone="hand")
        scenario.prepare_checkpoint(self, game, source, spell, limiter, mana={"C": 2, "U": 1})
        self.cast_for(game, "A", spell)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self._draws(game))
        self.assertEqual(("hand", "library"), tuple(game.state.cards[c.object_id].zone for c in (first, second)))
        self.assertTrue(any(event.code == "card.draw.prohibited" for event in game.state.events))
        self.replay(game, load=True)

    def _chain(self, session, seat="B", ref=None):
        card = self.add(session.engine, "Chains of Mephistopheles", seat=seat, ref=ref)
        self.assert_closed(session, card)
        return card

    def _draws(self, session, seat="A", field="cards_drawn_by_turn"):
        return session.state.players[seat].stats.get(field, {}).get(str(session.state.turn_sequence), 0)

    def _hand_only(self, session, seat, *cards):
        keep={card.object_id for card in cards}
        for oid in tuple(session.state.players[seat].zones["hand"]):
            if oid not in keep:
                session.engine.move_card(oid, "graveyard", semantic_events=False, reason="Fixture hand")

    def _choose(self, session, seat, card_ref):
        decision=session.packet("pilot:"+seat, full=True)["decision"]
        self.assertEqual("draw.discard", decision["kind"])
        command={"action_id":"choose","card":card_ref}
        result = scenario.accepted_action(self, session.act, "pilot:"+seat, command)

    def _mists(self, session, seat="A", ref="mists"):
        self.add(session.engine, "Island", seat=seat, ref=f"{ref}-mana")
        return self.add(session.engine, "Reach Through Mists", seat=seat, zone="hand", ref=ref)

    def test_actual_rolls_back_unoffered_discards_and_resumes_the_original_sequence(self):
        game=self.session(121072001)
        self._chain(game)
        spell=self.add(game.engine,"Divination",zone="hand",ref="draw-two")
        original=self.add(game.engine,"Plains",zone="hand",ref="secret-discard")
        foreign=self.add(game.engine,"Island",seat="C",zone="hand",ref="foreign-card")
        for n in range(3):
            self.add(game.engine,"Island",ref=f"divination-mana-{n}")
        self._hand_only(game,"A",spell,original)
        scenario.prepare_checkpoint(self, game)
        first,second=reversed(game.state.players["A"].zones["library"][-2:])
        self.cast_for(game,"A",spell)
        self.assertIsNotNone(self.resolve(game))
        actor=game.packet("pilot:A",full=True)["decision"]
        self.assertEqual("draw.discard",actor["kind"])
        self.assertIn(original.ref,json.dumps(actor))
        self.assertIsNone(game.packet("pilot:C",full=True)["decision"])
        self.assertNotIn(original.ref,json.dumps(game.packet("pilot:C",full=True)))
        snapshot=authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A",{"action_id":"choose","card":foreign.ref}).ok)
        self.assertFalse(game.act("pilot:C",{"action_id":"choose","card":original.ref}).ok)
        self.assertEqual(snapshot,authoritative_state_hash(game.state))
        game=self.replay(game,load=True)
        self._choose(game,"A",original.ref)
        self.assertEqual(1,self._draws(game))
        self._choose(game,"A",game.state.cards[first].ref)
        self.assertEqual(2,self._draws(game))
        self.assertEqual("graveyard",game.state.cards[original.object_id].zone)
        self.assertEqual("graveyard",game.state.cards[first].zone)
        self.assertEqual("hand",game.state.cards[second].zone)
        self.assertFalse(game.state.stack)
        self.replay(game,load=True)

    def test_actual_empty_hand_mills_one_and_an_empty_library_does_not_attempt_a_draw(self):
        for seed, empty_library in ((121072002,False),(121072003,True)):
            with self.subTest(empty_library=empty_library):
                game=self.session(seed)
                self._chain(game)
                spell=self._mists(game)
                self._hand_only(game,"A",spell)
                if empty_library:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid,"graveyard",semantic_events=False,reason="Fixture library")
                scenario.prepare_checkpoint(self, game)
                library=tuple(game.state.players["A"].zones["library"])
                self.cast_for(game,"A",spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0,self._draws(game))
                self.assertTrue(game.state.players["A"].in_game)
                self.assertEqual(library[:-1],tuple(game.state.players["A"].zones["library"]))
                if library:
                    self.assertEqual("graveyard",game.state.cards[library[-1]].zone)
                self.replay(game,load=True)

    def test_actual_two_sources_apply_once_each_to_one_draw(self):
        game=self.session(121072004)
        self._chain(game,seat="A",ref="own-chain")
        other=self._chain(game,seat="C",ref="other-chain")
        spell=self._mists(game)
        offered=self.add(game.engine,"Plains",zone="hand",ref="lone-discard")
        self._hand_only(game,"A",spell,offered)
        scenario.prepare_checkpoint(self, game)
        top=game.state.players["A"].zones["library"][-1]
        self.cast_for(game,"A",spell)
        self.assertIsNotNone(self.resolve(game))
        decision=game.packet("pilot:A",full=True)["decision"]
        self.assertEqual("draw.replacement",decision["kind"])
        self.assertEqual(2,len(decision["ctx"]["options"]))
        option,=(row["id"] for row in decision["ctx"]["options"] if row["label"].startswith(other.ref+":"))
        result = scenario.accepted_action(self, game.act, "pilot:A",{"action_id":"choose","choice":option})
        self._choose(game,"A",offered.ref)
        self.assertEqual(0,self._draws(game))
        self.assertEqual("graveyard",game.state.cards[offered.object_id].zone)
        self.assertEqual("graveyard",game.state.cards[top].zone)
        self.assertFalse(game.state.stack)
        self.replay(game,load=True)

    def _reach_first_draw(self, game):
        self.until(game, lambda current: current.state.phase == "beginning" and current.state.step == "draw"
                   and current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "priority")
        self.assertEqual(1,self._draws(game,field="cards_drawn_in_draw_step_by_turn"))

    def test_actual_first_draw_in_step_is_exempt_and_a_later_draw_is_replaced(self):
        game=self.session(121072005)
        self._chain(game)
        spell=self._mists(game)
        self.prepare(game)
        upkeep_witness.VanishingRuntimeTests.upkeep(self,game,seat="A")
        self.checkpoint(game)
        self._reach_first_draw(game)
        self.cast_for(game,"A",spell)
        self.assertIsNotNone(self.resolve(game))
        self.assertEqual("draw.discard",game.state.pending_decision.kind)
        card=game.state.cards[game.state.players["A"].zones["hand"][0]]
        self._choose(game,"A",card.ref)
        self.assertEqual(2,self._draws(game,field="cards_drawn_in_draw_step_by_turn"))
        self.replay(game,load=True)

    def test_actual_nested_zone_order_keeps_one_discard_and_replays(self):
        game=self.session(121072006)
        self._chain(game)
        spell=self._mists(game)
        card=self.add(game.engine,"Plains",zone="hand",ref="private-discard")
        self._hand_only(game,"A",spell,card)
        self.assert_closed(game,self.add(game.engine,"Rest in Peace",seat="D",ref="rest-first"))
        self.assert_closed(game,self.add(game.engine,"Rest in Peace",seat="B",ref="rest-second"))
        scenario.prepare_checkpoint(self, game)
        prior=card.logical_object_id
        top=game.state.players["A"].zones["library"][-1]
        self.cast_for(game,"A",spell)
        self.assertIsNotNone(self.resolve(game))
        self._choose(game,"A",card.ref)
        self.assertEqual("replacement.order",game.state.pending_decision.kind)
        self.assertEqual(0,self._draws(game))
        self.assertEqual("hand",game.state.cards[card.object_id].zone)
        game=self.replay(game,load=True)
        decision=game.packet("pilot:A",full=True)["decision"]
        options=decision["ctx"]["options"]
        self.assertEqual(2,len(options))
        replace_id=options[0]["id"]
        result = scenario.accepted_action(self, game.act, "pilot:A",{"action_id":"choose","replacement":replace_id})
        self.assertEqual("exile",game.state.cards[card.object_id].zone)
        self.assertEqual("hand",game.state.cards[top].zone)
        self.assertEqual(1,self._draws(game))
        entries=game.engine._current_turn_history("card_discarded")
        self.assertEqual(1,sum(entry.object_incarnation==prior for entry in entries))
        self.replay(game,load=True)

    def test_native_exemption_mutant_exposes_a_replacement_on_the_first_draw(self):
        game=self.session(121072007)
        self._chain(game)
        self.prepare(game)
        upkeep_witness.VanishingRuntimeTests.upkeep(self,game,seat="A")
        self.checkpoint(game)
        with patch("quorune.semantic_runtime.draw_replacements.is_first_draw_in_own_draw_step",return_value=False):
            self.until(game,lambda current: current.state.pending_decision is not None
                       and current.state.pending_decision.kind=="draw.discard")
        self.assertEqual(0,self._draws(game,field="cards_drawn_in_draw_step_by_turn"))

    def test_actual_opponent_draw_retains_the_original_spell_as_the_discard_cause(self):
        game=self.session(121072008)
        self._chain(game,seat="C")
        spell=self.add(game.engine,"Inspiration",seat="B",zone="hand",ref="opponent-draw")
        offered=self.add(game.engine,"Plains",zone="hand",ref="provenance-discard")
        self._hand_only(game,"A",offered)
        for n in range(4):
            self.add(game.engine,"Island",seat="B",ref=f"inspiration-mana-{n}")
        scenario.prepare_checkpoint(self, game, spell)
        self.priority(game,"B")
        action=self.action(game,"B",spell)
        result=game.act("pilot:B",{"action_id":action["id"],"targets":["A"],"pay":"auto"})
        self.assertTrue(result.ok,result.summary)
        source=game.state.stack[-1].ref
        self.assertIsNotNone(self.resolve(game))
        events=[]
        with discard_witness.DiscardEffectOriginTests.collect_discards(
            self,game.engine,events,discard_witness.OPPONENT_SOURCE_DISCARD_EVENT,
        ):
            self._choose(game,"A",offered.ref)
            card=game.state.cards[game.state.players["A"].zones["hand"][0]]
            self._choose(game,"A",card.ref)
        self.assertEqual(2,len(events))
        for event in events:
            self.assertEqual(("A","B"),(event["previous_controller"],event["causing_player"]))
            self.assertEqual(source,event["discard_effect_origin"]["stack_ref"])
        self.assertEqual(2,self._draws(game))
        self.replay(game,load=True)

    def test_actual_madness_discard_to_exile_still_produces_one_draw(self):
        game=self.session(121072009)
        self._chain(game)
        spell=self._mists(game)
        offered=self.add(game.engine,"Fiery Temper",zone="hand",ref="madness-exile")
        self.assert_closed(game,offered)
        self._hand_only(game,"A",spell,offered)
        scenario.prepare_checkpoint(self, game)
        top=game.state.players["A"].zones["library"][-1]
        self.cast_for(game,"A",spell)
        self.assertIsNotNone(self.resolve(game))
        self._choose(game,"A",offered.ref)
        self.assertEqual("exile",game.state.cards[offered.object_id].zone)
        self.assertEqual("hand",game.state.cards[top].zone)
        self.assertEqual(1,self._draws(game))
        self.replay(game,load=True)
