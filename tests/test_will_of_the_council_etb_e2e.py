"""Neutral tests for ETB Will of the council voting abilities (CR 701.38).

Covers two pinned-catalog residual cards with zero new capabilities:
- Magister of Worth (oracle_id: 0429d146-332f-4fb0-8273-c73679ca6d47)
- Custodi Squire (oracle_id: 07c7193e-f591-4aee-a3cc-3a2c52a38f9b)

Exercises:
- exact compiler template matching + fail-closed negative mutations
- capability dependency validation against default registry on all 3 profiles
- live engine resolution via canonical ZoneTransitionOwner and destruction owners
- grace wins, condemnation wins, tie goes to condemnation, CR 400.7 self-exclusion
- graveyard vote winner, multi-way tie, zero eligible candidates, mid-resolution disappearance
- extra vote_counts atomic multi-slot ballots
- continuation JSON round-trip, continuation.effect unwrap, privacy sentinels,
  negative rollback state-hash invariance, and replay(load=True) hash match
"""

from __future__ import annotations

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.draw_templates import trigger_ability_word_material_line
from quorune.compiler.will_of_the_council_etb_templates import (
    will_of_the_council_etb_body_result,
    will_of_the_council_etb_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.will_of_the_council_etb import (
    MECHANIC,
    GRACE_OR_CONDEMN_DEPS,
    GRACE_OR_CONDEMN_EVENT_CODE,
    GRACE_OR_CONDEMN_HANDLER_ID,
    GRACE_OR_CONDEMN_OP,
    GRACE_OR_CONDEMN_TEMPLATE_ID,
    GY_VOTE_RETURN_DEPS,
    GY_VOTE_RETURN_EVENT_CODE,
    GY_VOTE_RETURN_HANDLER_ID,
    GY_VOTE_RETURN_OP,
    GY_VOTE_RETURN_TEMPLATE_ID,
    SCHEMA_VERSION,
    VERSION_FIELD,
    WillOfTheCouncilGraceOrCondemnationChoiceHandler,
    WillOfTheCouncilGraveyardVoteReturnChoiceHandler,
    bind_will_of_the_council_etb_effect,
    build_grace_or_condemnation_effect,
    build_graveyard_vote_return_effect,
    execute_will_of_the_council_etb_intent,
    validate_will_of_the_council_etb_effect,
    will_of_the_council_etb_node_capabilities,
    will_of_the_council_etb_runtime_dependencies,
)
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.intents import RecordChoiceIntent


_MAGISTER_NAME = "Magister of Worth"
_MAGISTER_OID = "0429d146-332f-4fb0-8273-c73679ca6d47"
_SQUIRE_NAME = "Custodi Squire"
_SQUIRE_OID = "07c7193e-f591-4aee-a3cc-3a2c52a38f9b"


def _make_query(game, *, seats=("A", "B"), apnap=None):
    rows = []
    for card in game.state.cards.values():
        if getattr(card, "phased_out", False):
            continue
        pub = game.engine._public_object_query_result(card, _maximum_layer=None)
        if pub is not None:
            rows.append(pub)
    return SnapshotSemanticChoiceQuery(
        tuple(seats),
        tuple(seats),
        apnap_order=tuple(apnap or seats),
        object_rows=tuple(rows),
    )


def _run_vote_loop(
    testcase: unittest.TestCase,
    game,
    handler,
    registry: SemanticChoiceRegistry,
    effect: dict,
    *,
    controller: str,
    stack_ref: str,
    votes_by_seat: dict[str, dict[str, str]],
    seats=("A", "B"),
    apnap=None,
    round_trip_wire: bool = False,
):
    current_effect = effect
    events = []
    final_intents = ()
    for step in range(len(seats)):
        query = _make_query(game, seats=seats, apnap=apnap)
        ctx = SemanticChoiceContext(
            controller,
            stack_ref,
            controller,
            "Will of the council",
            None,
            None,
            "test.will_of_the_council",
            1,
            query,
        )
        prepared = handler.prepare(current_effect, ctx)
        if prepared.auto_continue is not None:
            final_intents = prepared.preparation_intents
            return events, final_intents, prepared
        testcase.assertIsNotNone(prepared.request)
        voter = prepared.continuation_effect["player"]
        testcase.assertEqual(prepared.request.companion_schema["voter"] if hasattr(prepared.request, "companion_schema") else prepared.request.public_context["voter"], voter)
        # Ensure incarnation bindings are never leaked into projected public context.
        testcase.assertNotIn("_bindings", prepared.request.public_context)
        testcase.assertNotIn("vote_counts", prepared.request.public_context)

        frame = SemanticChoiceFrame("test.will_of_the_council", 1, stack_ref, 0, controller)
        cont = SemanticChoiceContinuation(
            handler.handler_id,
            1,
            stack_ref,
            prepared.continuation_effect,
            (),
            None,
            "",
            frame,
        )
        if round_trip_wire:
            wire = json.loads(json.dumps(cont.to_dict()))
            handler, cont = registry.decode_continuation(wire)

        answer = {"votes": dict(votes_by_seat[voter])}
        result = handler.complete(cont, answer, query)
        for intent in result.intents:
            if isinstance(intent, RecordChoiceIntent):
                events.append(intent)
        if not result.prepend_effects:
            final_intents = result.intents
            return events, final_intents, prepared
        testcase.assertEqual(len(result.prepend_effects), 1)
        current_effect = result.prepend_effects[0]
    testcase.fail("Vote loop did not terminate after all voters acted")


def _apply_intents(game, intents):
    from quorune.semantic_runtime.event_logging import log_minimal_event

    results = []
    for intent in intents:
        if isinstance(intent, RecordChoiceIntent):
            log_minimal_event(game.engine, intent.actor, intent.event_code, intent.message, dict(intent.details))
        else:
            results.append(execute_will_of_the_council_etb_intent(game.engine, intent))
    return results


class WillOfTheCouncilEtbTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_exact_catalog_lines_compile_and_reuse_trusted_capabilities(self) -> None:
        magister = require_catalog_card(self, self.db, _MAGISTER_NAME)
        self.assertEqual(magister.oracle_id, _MAGISTER_OID)
        mag_line = magister.oracle_text.splitlines()[1]
        compiled_mag = will_of_the_council_etb_template(mag_line)
        self.assertIsNotNone(compiled_mag)
        tmpl, effects, schema, mechanics = compiled_mag
        self.assertEqual(tmpl, GRACE_OR_CONDEMN_TEMPLATE_ID)
        self.assertIsNone(schema)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0]["op"], GRACE_OR_CONDEMN_OP)
        self.assertIn("cr-603-handling-triggered-abilities", mechanics)
        self.assertIn(MECHANIC, mechanics)
        # Also matches stripped body path used by source_self_effect_templates.
        mag_body = trigger_ability_word_material_line(mag_line).split(", ", 1)[1]
        body_res = will_of_the_council_etb_body_result(mag_body, event_phrase="enters")
        self.assertIsNotNone(body_res)
        self.assertEqual(body_res[0], GRACE_OR_CONDEMN_TEMPLATE_ID)
        self.assertIsNone(will_of_the_council_etb_body_result(mag_body, event_phrase="dies"))

        squire = require_catalog_card(self, self.db, _SQUIRE_NAME)
        self.assertEqual(squire.oracle_id, _SQUIRE_OID)
        sq_line = squire.oracle_text.splitlines()[1]
        compiled_sq = will_of_the_council_etb_template(sq_line)
        self.assertIsNotNone(compiled_sq)
        tmpl_sq, effects_sq, schema_sq, mechanics_sq = compiled_sq
        self.assertEqual(tmpl_sq, GY_VOTE_RETURN_TEMPLATE_ID)
        self.assertIsNone(schema_sq)
        self.assertEqual(len(effects_sq), 1)
        self.assertEqual(effects_sq[0]["op"], GY_VOTE_RETURN_OP)
        self.assertIn("cr-603-handling-triggered-abilities", mechanics_sq)
        self.assertIn(MECHANIC, mechanics_sq)
        sq_body = trigger_ability_word_material_line(sq_line).split(", ", 1)[1]
        sq_body_res = will_of_the_council_etb_body_result(sq_body, event_phrase="enters")
        self.assertIsNotNone(sq_body_res)
        self.assertEqual(sq_body_res[0], GY_VOTE_RETURN_TEMPLATE_ID)

        # Verify every reused capability is trusted on all 3 profiles.
        mag_caps = will_of_the_council_etb_node_capabilities(effects=effects, target_schema=None)
        sq_caps = will_of_the_council_etb_node_capabilities(effects=effects_sq, target_schema=None)
        self.assertEqual(mag_caps, GRACE_OR_CONDEMN_DEPS)
        self.assertEqual(sq_caps, GY_VOTE_RETURN_DEPS)
        self.assertEqual(
            will_of_the_council_etb_runtime_dependencies(SimpleNamespace(effects=effects, target_schema=None)),
            GRACE_OR_CONDEMN_DEPS,
        )
        self.assertEqual(
            will_of_the_council_etb_runtime_dependencies(SimpleNamespace(effects=effects_sq, target_schema=None)),
            GY_VOTE_RETURN_DEPS,
        )
        for profile in ("traditional", "commander_duel", "commander_review"):
            mag_closure = self.registry.closure(mag_caps, profile=profile)
            sq_closure = self.registry.closure(sq_caps, profile=profile)
            self.assertTrue(mag_closure.trusted, mag_closure.blockers)
            self.assertEqual(mag_closure.blockers, ())
            self.assertTrue(sq_closure.trusted, sq_closure.blockers)
            self.assertEqual(sq_closure.blockers, ())

    def test_fail_closed_template_and_effect_validation(self) -> None:
        mag = require_catalog_card(self, self.db, _MAGISTER_NAME).oracle_text.splitlines()[1]
        sq = require_catalog_card(self, self.db, _SQUIRE_NAME).oracle_text.splitlines()[1]
        bad_lines = (
            mag.replace("grace", "mercy"),
            mag.replace("or the vote is tied", "and the vote is tied"),
            mag.replace("other than this creature", "including this creature"),
            mag.replace("each player votes", "you may vote"),
            mag + " Draw a card.",
            mag.replace("enters,", "dies,"),
            mag + " (Reminder.)",
            sq.replace("artifact, creature, or enchantment", "artifact or creature"),
            sq.replace("in your graveyard", "in a graveyard"),
            sq.replace("or tied for most votes", "and no others"),
            sq.replace("to your hand", "to the battlefield"),
            sq.replace("enters,", "leaves the battlefield,"),
            sq + " Draw a card.",
        )
        for line in bad_lines:
            with self.subTest(line=line):
                self.assertIsNone(will_of_the_council_etb_template(line))

        # Effect validators reject bad version, extra keys, wrong card types, bad vote counts.
        self.assertEqual(validate_will_of_the_council_etb_effect(build_grace_or_condemnation_effect()), GRACE_OR_CONDEMN_OP)
        self.assertEqual(validate_will_of_the_council_etb_effect(build_graveyard_vote_return_effect()), GY_VOTE_RETURN_OP)
        for bad in (
            {"op": GRACE_OR_CONDEMN_OP, VERSION_FIELD: 2},
            {"op": GRACE_OR_CONDEMN_OP, VERSION_FIELD: SCHEMA_VERSION, "extra": True},
            {"op": GRACE_OR_CONDEMN_OP, VERSION_FIELD: SCHEMA_VERSION, "vote_counts": {"A": 0}},
            {"op": GY_VOTE_RETURN_OP, VERSION_FIELD: SCHEMA_VERSION, "card_types": ["creature"]},
            {"op": "unknown_vote_op", VERSION_FIELD: SCHEMA_VERSION},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_will_of_the_council_etb_effect(bad)
                self.assertEqual(will_of_the_council_etb_node_capabilities(effects=(bad,)), ())


class WillOfTheCouncilEtbLiveEngineTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.grace_handler = WillOfTheCouncilGraceOrCondemnationChoiceHandler()
        cls.gy_handler = WillOfTheCouncilGraveyardVoteReturnChoiceHandler()
        cls.choice_registry = SemanticChoiceRegistry(
            (cls.grace_handler, cls.gy_handler)
        ).freeze()
        cls.deck = DeckDefinition(
            "Will of the Council ETB E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_handler_contracts_and_lazy_attributes(self) -> None:
        for handler in (self.grace_handler, self.gy_handler):
            self.assertTrue(handler.requires_round_responder)
            self.assertEqual(handler.schema_version, SCHEMA_VERSION)
        self.assertEqual(self.grace_handler.handler_id, GRACE_OR_CONDEMN_HANDLER_ID)
        self.assertEqual(self.gy_handler.handler_id, GY_VOTE_RETURN_HANDLER_ID)

    def test_magister_grace_wins_returns_all_players_graveyard_creatures(self) -> None:
        require_catalog_card(self, self.db, _MAGISTER_NAME)
        game = self.session(74100101)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("wotc-grace", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        magister = self.add(game.engine, _MAGISTER_NAME, seat=p1, zone="battlefield", ref="wotc-mag")
        p1_gy_cre = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="wotc-p1-bear")
        p2_gy_cre = self.add(game.engine, "Llanowar Elves", seat=p2, zone="graveyard", ref="wotc-p2-elf")
        p1_gy_inst = self.add(game.engine, "Lightning Bolt", seat=p1, zone="graveyard", ref="wotc-p1-bolt")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        item = SimpleNamespace(
            controller=p1,
            ref="stack-mag-1",
            source_ref=magister.ref,
            source_object_id=magister.object_id,
            source_logical_object_id=magister.logical_object_id,
        )
        bound = bind_will_of_the_council_etb_effect(
            game.engine,
            item,
            build_grace_or_condemnation_effect(vote_counts={"A": 2}),
        )
        # Validate partial ballot rejection does not mutate game state.
        query = _make_query(game, seats=("A", "B"), apnap=("A", "B"))
        ctx = SemanticChoiceContext(p1, "stack-mag-1", p1, "Magister", None, None, "test.will_of_the_council", 1, query)
        prep = self.grace_handler.prepare(bound, ctx)
        cont = SemanticChoiceContinuation(
            self.grace_handler.handler_id, 1, "stack-mag-1", prep.continuation_effect, (), None, "",
            SemanticChoiceFrame("test.will_of_the_council", 1, "stack-mag-1", 0, p1),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: self.grace_handler.complete(cont, {"votes": {"vote:0": "grace"}}, query),
            expected_exception=SemanticChoiceError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: self.grace_handler.complete(cont, {"votes": {"vote:0": "grace", "vote:1": "invalid"}}, query),
            expected_exception=SemanticChoiceError,
        )
        # Wrong voter cannot prepare vote.
        bad_ctx = replace(ctx, actor="C")
        assert_rollback_unchanged(
            self,
            game,
            lambda: self.grace_handler.prepare(bound, bad_ctx),
            expected_exception=SemanticChoiceError,
        )

        # A votes grace twice (2 votes), B votes condemnation (1 vote) -> grace wins 2-1.
        events, final_intents, _ = _run_vote_loop(
            self,
            game,
            self.grace_handler,
            self.choice_registry,
            bound,
            controller=p1,
            stack_ref="stack-mag-1",
            votes_by_seat={"A": {"vote:0": "grace", "vote:1": "grace"}, "B": {"vote:0": "condemnation"}},
            round_trip_wire=True,
        )
        self.assertEqual([e.actor for e in events], ["A", "B"])
        _apply_intents(game, events)
        results = _apply_intents(game, final_intents)
        outcome = results[-1][1]
        self.assertEqual(outcome["outcome"], "grace")
        self.assertEqual(outcome["totals"], {"grace": 2, "condemnation": 1})

        # Verify moved cards via live object ids / logical ids (not stale refs).
        bf_p1 = {c.logical_object_id: c for c in game.state.cards.values() if c.zone == "battlefield" and c.controller == p1}
        bf_p2 = {c.logical_object_id: c for c in game.state.cards.values() if c.zone == "battlefield" and c.controller == p2}
        self.assertIn(p1_gy_cre.logical_object_id, bf_p1)
        self.assertIn(p2_gy_cre.logical_object_id, bf_p2)
        self.assertIn(magister.logical_object_id, bf_p1)
        self.assertEqual(game.state.cards[p1_gy_inst.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_magister_condemnation_and_tie_destroy_others_only_cr_400_7(self) -> None:
        require_catalog_card(self, self.db, _MAGISTER_NAME)
        for case, p1_vote, p2_vote, expected_outcome in (
            ("tie", "grace", "condemnation", "tie_condemnation"),
            ("condemnation", "condemnation", "condemnation", "condemnation"),
        ):
            with self.subTest(case=case):
                game = self.session(74100110 if case == "tie" else 74100111)
                p1, p2 = "A", "B"
                magister = self.add(game.engine, _MAGISTER_NAME, seat=p1, zone="battlefield", ref="wotc-mag")
                bear = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="wotc-bear")
                elf = self.add(game.engine, "Llanowar Elves", seat=p2, zone="battlefield", ref="wotc-elf")
                ring = self.add(game.engine, "Sol Ring", seat=p2, zone="battlefield", ref="wotc-ring")
                phased = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="wotc-phased")
                phased.phased_out = True
                self.prepare(game, actor=p1, active=p1, mana={})

                item = SimpleNamespace(
                    controller=p1,
                    ref="stack-mag-2",
                    source_ref=magister.ref,
                    source_object_id=magister.object_id,
                    source_logical_object_id=magister.logical_object_id,
                )
                bound = bind_will_of_the_council_etb_effect(
                    game.engine, item, build_grace_or_condemnation_effect()
                )
                events, final_intents, _ = _run_vote_loop(
                    self, game, self.grace_handler, self.choice_registry, bound,
                    controller=p1, stack_ref="stack-mag-2",
                    votes_by_seat={"A": {"vote:0": p1_vote}, "B": {"vote:0": p2_vote}},
                )
                _apply_intents(game, events)
                outcome = _apply_intents(game, final_intents)[-1][1]
                self.assertEqual(outcome["outcome"], expected_outcome)
                self.assertEqual(game.state.cards[magister.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[bear.object_id].zone, "graveyard")
                self.assertEqual(game.state.cards[elf.object_id].zone, "graveyard")
                self.assertEqual(game.state.cards[ring.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[phased.object_id].zone, "battlefield")

    def test_magister_cr_400_7_new_incarnation_is_destroyed(self) -> None:
        require_catalog_card(self, self.db, _MAGISTER_NAME)
        game = self.session(74100115)
        p1 = "A"
        new_mag = self.add(game.engine, _MAGISTER_NAME, seat=p1, zone="battlefield", ref="wotc-mag-new")
        self.prepare(game, actor=p1, active=p1, mana={})
        # Simulate original incarnation having already left the battlefield before resolution.
        item = SimpleNamespace(
            controller=p1,
            ref="stack-mag-3",
            source_ref="old-mag-ref",
            source_object_id="old-oid-999",
            source_logical_object_id="old-lid-999",
        )
        bound = bind_will_of_the_council_etb_effect(
            game.engine, item, build_grace_or_condemnation_effect()
        )
        events, final_intents, _ = _run_vote_loop(
            self, game, self.grace_handler, self.choice_registry, bound,
            controller=p1, stack_ref="stack-mag-3",
            votes_by_seat={"A": {"vote:0": "condemnation"}, "B": {"vote:0": "condemnation"}},
        )
        _apply_intents(game, events)
        _apply_intents(game, final_intents)
        self.assertEqual(game.state.cards[new_mag.object_id].zone, "graveyard")

    def test_custodi_squire_winner_and_tie_and_type_filtering(self) -> None:
        require_catalog_card(self, self.db, _SQUIRE_NAME)
        # 1) Clear winner (2-0) returns only voted card; instants & opponent GY excluded.
        game = self.session(74100201)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("wotc-sq", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        squire = self.add(game.engine, _SQUIRE_NAME, seat=p1, zone="battlefield", ref="wotc-sq")
        gy_art = self.add(game.engine, "Sol Ring", seat=p1, zone="graveyard", ref="wotc-gy-art")
        gy_cre = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="wotc-gy-cre")
        gy_bolt = self.add(game.engine, "Lightning Bolt", seat=p1, zone="graveyard", ref="wotc-gy-bolt")
        opp_cre = self.add(game.engine, "Llanowar Elves", seat=p2, zone="graveyard", ref="wotc-opp-cre")
        self.prepare(game, actor=p1, active=p1, mana={})
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        item = SimpleNamespace(
            controller=p1,
            ref="stack-sq-1",
            source_ref=squire.ref,
            source_object_id=squire.object_id,
            source_logical_object_id=squire.logical_object_id,
        )
        bound = bind_will_of_the_council_etb_effect(
            game.engine, item, build_graveyard_vote_return_effect()
        )
        query = _make_query(game, seats=("A", "B"), apnap=("A", "B"))
        ctx = SemanticChoiceContext(p1, "stack-sq-1", p1, "Squire", None, None, "test.will_of_the_council", 1, query)
        prep = self.gy_handler.prepare(bound, ctx)
        self.assertEqual(set(prep.request.choice.legal_values), {gy_art.ref, gy_cre.ref})
        self.assertNotIn(gy_bolt.ref, prep.request.choice.legal_values)
        self.assertNotIn(opp_cre.ref, prep.request.choice.legal_values)
        cont = SemanticChoiceContinuation(
            self.gy_handler.handler_id, 1, "stack-sq-1", prep.continuation_effect, (), None, "",
            SemanticChoiceFrame("test.will_of_the_council", 1, "stack-sq-1", 0, p1),
        )
        # Illegal votes rejected with unchanged authoritative hash.
        for bad_ref in (gy_bolt.ref, opp_cre.ref, "nonexistent-ref"):
            assert_rollback_unchanged(
                self,
                game,
                lambda r=bad_ref: self.gy_handler.complete(cont, {"votes": {"vote:0": r}}, query),
                expected_exception=SemanticChoiceError,
            )

        # Both vote for artifact -> only Sol Ring returns to A's hand.
        events, final_intents, _ = _run_vote_loop(
            self, game, self.gy_handler, self.choice_registry, bound,
            controller=p1, stack_ref="stack-sq-1",
            votes_by_seat={"A": {"vote:0": gy_art.ref}, "B": {"vote:0": gy_art.ref}},
            round_trip_wire=True,
        )
        _apply_intents(game, events)
        outcome = _apply_intents(game, final_intents)[-1][1]
        self.assertEqual(outcome["outcome"], "returned")
        self.assertEqual(outcome["returned_refs"], [gy_art.ref])
        hand_lids = {c.logical_object_id for c in game.state.cards.values() if c.zone == "hand" and c.owner == p1}
        self.assertIn(gy_art.logical_object_id, hand_lids)
        self.assertEqual(game.state.cards[gy_cre.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # 2) Tie (1-1) returns BOTH tied cards simultaneously to controller's hand.
        game2 = self.session(74100202)
        squire2 = self.add(game2.engine, _SQUIRE_NAME, seat=p1, zone="battlefield", ref="wotc-sq-2")
        gy_art2 = self.add(game2.engine, "Sol Ring", seat=p1, zone="graveyard", ref="wotc-gy-art-2")
        gy_cre2 = self.add(game2.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="wotc-gy-cre-2")
        self.prepare(game2, actor=p1, active=p1, mana={})
        item2 = SimpleNamespace(
            controller=p1,
            ref="stack-sq-2",
            source_ref=squire2.ref,
            source_object_id=squire2.object_id,
            source_logical_object_id=squire2.logical_object_id,
        )
        bound2 = bind_will_of_the_council_etb_effect(
            game2.engine, item2, build_graveyard_vote_return_effect()
        )
        events2, final2, _ = _run_vote_loop(
            self, game2, self.gy_handler, self.choice_registry, bound2,
            controller=p1, stack_ref="stack-sq-2",
            votes_by_seat={"A": {"vote:0": gy_art2.ref}, "B": {"vote:0": gy_cre2.ref}},
        )
        _apply_intents(game2, events2)
        outcome2 = _apply_intents(game2, final2)[-1][1]
        self.assertEqual(sorted(outcome2["returned_refs"]), sorted([gy_art2.ref, gy_cre2.ref]))
        hand2_lids = {c.logical_object_id for c in game2.state.cards.values() if c.zone == "hand" and c.owner == p1}
        self.assertIn(gy_art2.logical_object_id, hand2_lids)
        self.assertIn(gy_cre2.logical_object_id, hand2_lids)

    def test_custodi_squire_zero_candidates_auto_noop_and_replay_hash(self) -> None:
        require_catalog_card(self, self.db, _SQUIRE_NAME)
        game = self.session(74100203)
        p1, p2 = "A", "B"
        squire = self.add(game.engine, _SQUIRE_NAME, seat=p1, zone="battlefield", ref="wotc-sq-empty")
        # Only instant in controller's graveyard, creature in opponent's graveyard.
        self.add(game.engine, "Lightning Bolt", seat=p1, zone="graveyard", ref="wotc-gy-inst")
        self.add(game.engine, "Grizzly Bears", seat=p2, zone="graveyard", ref="wotc-opp-bear")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)

        item = SimpleNamespace(
            controller=p1,
            ref="stack-sq-empty",
            source_ref=squire.ref,
            source_object_id=squire.object_id,
            source_logical_object_id=squire.logical_object_id,
        )
        bound = bind_will_of_the_council_etb_effect(
            game.engine, item, build_graveyard_vote_return_effect()
        )
        events, final_intents, prepared = _run_vote_loop(
            self, game, self.gy_handler, self.choice_registry, bound,
            controller=p1, stack_ref="stack-sq-empty",
            votes_by_seat={},
        )
        self.assertEqual(events, [])
        self.assertIsNotNone(prepared.auto_continue)
        outcome = _apply_intents(game, final_intents)[-1][1]
        self.assertEqual(outcome["outcome"], "noop")
        assert_replay_hash_match(self, self, game)

    def _drive_to_prompt(self, game, max_steps: int = 80):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            return principal, dec
        self.fail("Exceeded max_steps waiting for decision")

    def test_e2e_catalog_action_magister_of_worth(self) -> None:
        magister_card = require_catalog_card(self, self.db, _MAGISTER_NAME)
        self.assertEqual(magister_card.oracle_id, _MAGISTER_OID)
        game = self.session(74100301)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("wotc-mag-e2e", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        mag = self.add(game.engine, _MAGISTER_NAME, seat=p1, zone="hand", ref="wotc-mag-cast")
        p1_gy = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="wotc-e2e-p1-bear")
        p2_gy = self.add(game.engine, "Llanowar Elves", seat=p2, zone="graveyard", ref="wotc-e2e-p2-elf")
        self.prepare(game, actor=p1, active=p1, mana={"W": 1, "B": 1, "C": 4})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        cast_res = game.act(f"pilot:{p1}", {"a": "cast", "card": mag.ref})
        self.assertTrue(cast_res.ok, cast_res.summary)

        voters = []
        for _ in range(40):
            principal, dec = self._drive_to_prompt(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                voters.append(principal)
                res = game.act(principal, {"action_id": "choose", "votes": {"vote:0": "grace"}})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            if (
                game.state.cards[p1_gy.object_id].zone == "battlefield"
                and game.state.cards[p2_gy.object_id].zone == "battlefield"
                and not game.state.stack
            ):
                break

        self.assertEqual(voters, [f"pilot:{s}" for s in game.engine.seats])
        self.assertEqual(game.state.cards[p1_gy.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[p2_gy.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[mag.object_id].zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_custodi_squire(self) -> None:
        squire_card = require_catalog_card(self, self.db, _SQUIRE_NAME)
        self.assertEqual(squire_card.oracle_id, _SQUIRE_OID)
        game = self.session(74100302)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("wotc-sq-e2e", "p2-hand")
        hidden = self.add(game.engine, "Mountain", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        sq = self.add(game.engine, _SQUIRE_NAME, seat=p1, zone="hand", ref="wotc-sq-cast")
        gy_art = self.add(game.engine, "Sol Ring", seat=p1, zone="graveyard", ref="wotc-e2e-art")
        gy_cre = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="wotc-e2e-cre")
        self.prepare(game, actor=p1, active=p1, mana={"W": 1, "C": 4})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )
        cast_res = game.act(f"pilot:{p1}", {"a": "cast", "card": sq.ref})
        self.assertTrue(cast_res.ok, cast_res.summary)

        voters = []
        for _ in range(40):
            principal, dec = self._drive_to_prompt(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                voters.append(principal)
                pick = gy_art.ref if principal in (f"pilot:{p1}", "pilot:C") else gy_cre.ref
                res = game.act(principal, {"action_id": "choose", "votes": {"vote:0": pick}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "cleanup.discard":
                hand_items = (dec.get("ctx") or {}).get("hand") or []
                pick = next(h["id"] for h in hand_items if h["id"] not in (gy_art.ref, gy_cre.ref, sentinel))
                res = game.act(principal, {"action_id": "discard", "cards": [pick]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            if (
                game.state.cards[gy_art.object_id].zone == "hand"
                and game.state.cards[gy_cre.object_id].zone == "hand"
                and not game.state.stack
            ):
                break

        self.assertEqual(voters, [f"pilot:{s}" for s in game.engine.seats])
        self.assertEqual(game.state.cards[gy_art.object_id].zone, "hand")
        self.assertEqual(game.state.cards[gy_cre.object_id].zone, "hand")
        self.assertEqual(game.state.cards[sq.object_id].zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
