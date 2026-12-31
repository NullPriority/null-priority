"""Focused unit and live-cast E2E tests for ETB mill N, optional typed milled return to hand, else counters."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.etb_mill_return_type_or_counter_templates import (
    etb_mill_return_type_or_counter_body_template,
    etb_mill_return_type_or_counter_template,
    etb_mill_return_type_or_counter_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import etb_mill_return_type_or_counter as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceError

GIGAMOLE_ORACLE_ID = "68f4e3e5-2f0d-4d2d-84f6-d1e824a0dcf0"
GIGAMOLE_NAME = "Ravenous Gigamole"
GIGAMOLE_LINE = (
    "When this creature enters, mill three cards. "
    "You may put a creature card from among the cards milled this way into your hand. "
    "If you don't, put a +1/+1 counter on this creature. "
    "(To mill a card, put the top card of your library into your graveyard.)"
)
CREATURE_BODY = (
    "Mill three cards. "
    "You may put a creature card from among the cards milled this way into your hand. "
    "If you don't, put a +1/+1 counter on this creature."
)
ARTIFACT_LINE = (
    "When this creature enters, mill three cards. "
    "You may put an artifact card from among the cards milled this way into your hand. "
    "If you don't, put a +1/+1 counter on this creature. "
    "(To mill a card, put the top card of your library into your graveyard.)"
)


class EtbMillReturnTypeOrCounterUnitTests(unittest.TestCase):
    def test_etb_mill_return_type_or_counter_template_positive_and_generalization(self) -> None:
        gigamole = etb_mill_return_type_or_counter_template(GIGAMOLE_LINE, source_is_permanent=True)
        self.assertIsNotNone(gigamole)
        template_id, effects, target_schema, mechanics = gigamole
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, owner.CORE_MECHANICS)
        self.assertEqual(owner.CORE_MECHANICS, ("cr-122-counters", "cr-701-13-mill", owner.MECHANIC))
        expected_cre = owner.etb_mill_return_type_or_counter_effect(
            mill_count=3,
            card_type="creature",
            counter_name="+1/+1",
            counter_amount=1,
            controller="$controller",
        )
        self.assertEqual(effects, (expected_cre,))
        self.assertEqual(
            owner.etb_mill_return_type_or_counter_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )
        self.assertEqual(
            owner.DEPENDENCIES,
            (
                "zone.mill.fixed",
                "zone.mill.committed_public_cards",
                "zone.change.destination_replacement",
                "counter.producer.fixed_effect",
            ),
        )

        artifact = etb_mill_return_type_or_counter_template(ARTIFACT_LINE, source_is_permanent=True)
        self.assertIsNotNone(artifact)
        self.assertEqual(
            artifact[1],
            (
                owner.etb_mill_return_type_or_counter_effect(
                    mill_count=3,
                    card_type="artifact",
                    counter_name="+1/+1",
                    counter_amount=1,
                ),
            ),
        )

        self.assertEqual(etb_mill_return_type_or_counter_body_template(CREATURE_BODY), gigamole)
        self.assertEqual(etb_mill_return_type_or_counter_body_template(CREATURE_BODY.rstrip(".")), gigamole)
        self.assertEqual(
            etb_mill_return_type_or_counter_template(
                GIGAMOLE_LINE.replace("enters,", "enters the battlefield,"),
                source_is_permanent=True,
            ),
            gigamole,
        )

        for good_event in ("permanent.enter", "permanent.enter.self"):
            for good_variant in (None, "self", "source_enters"):
                binding = SimpleNamespace(
                    event=SimpleNamespace(value=good_event),
                    active_zone="battlefield",
                    variant=good_variant,
                )
                with self.subTest(event=good_event, variant=good_variant):
                    self.assertEqual(
                        etb_mill_return_type_or_counter_trigger_template(binding, CREATURE_BODY),
                        gigamole,
                    )

        generalized = etb_mill_return_type_or_counter_body_template(
            "Mill four cards. You may put an enchantment card from among the cards milled this way "
            "into your hand. If you don't, put two +1/+1 counters on this creature."
        )
        self.assertIsNotNone(generalized)
        self.assertEqual(
            generalized[1],
            (
                owner.etb_mill_return_type_or_counter_effect(
                    mill_count=4,
                    card_type="enchantment",
                    counter_name="+1/+1",
                    counter_amount=2,
                ),
            ),
        )

    def test_etb_mill_return_type_or_counter_template_negative_wordings(self) -> None:
        self.assertIsNone(etb_mill_return_type_or_counter_template(GIGAMOLE_LINE, source_is_permanent=False))
        self.assertIsNone(etb_mill_return_type_or_counter_template(GIGAMOLE_LINE, source_is_permanent=None))

        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="graveyard", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="battlefield", variant="other"),
            None,
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(etb_mill_return_type_or_counter_trigger_template(bad_binding, CREATURE_BODY))

        bad_clauses = (
            "",
            "When another creature enters, mill three cards. You may put a creature card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature.",
            "When this creature enters, mill X cards. You may put a creature card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature.",
            "When this creature enters, mill three cards. Put a creature card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature.",
            "When this creature enters, mill three cards. You may put a permanent card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature.",
            "When this creature enters, mill three cards. You may put a creature card from among the cards milled this way onto the battlefield. If you don't, put a +1/+1 counter on this creature.",
            "When this creature enters, mill three cards. You may put a creature card from among the cards milled this way into your hand.",
            "When this creature enters, mill three cards. You may put a creature card from among the cards milled this way into your hand. If you don't, put X +1/+1 counters on this creature.",
            "When this creature enters, mill three cards. You may put a creature card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature, then draw a card.",
            "When this creature dies, mill three cards. You may put a creature card from among the cards milled this way into your hand. If you don't, put a +1/+1 counter on this creature.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(etb_mill_return_type_or_counter_template(bad, source_is_permanent=True))

    def test_etb_mill_return_type_or_counter_program_and_spec_invariants(self) -> None:
        effect = owner.etb_mill_return_type_or_counter_effect(
            mill_count=3,
            card_type="creature",
            counter_name="+1/+1",
            counter_amount=1,
        )
        parsed = owner.parse_etb_mill_return_type_or_counter_effect(effect, expected_controller="$controller")
        self.assertEqual(parsed.card_type, "creature")

        for good_event in ("permanent.enter", "permanent.enter.self"):
            for cond in (None, {"field": "card", "op": "eq", "value": "$source.ref"}):
                program = SimpleNamespace(
                    event=good_event,
                    active_zone="battlefield",
                    variant="self",
                    event_condition=cond,
                    cost_schema=None,
                    target_schema=None,
                    trigger_limit=None,
                    handlers=(),
                    effects=(effect,),
                    capability_dependencies=owner.DEPENDENCIES,
                )
                with self.subTest(event=good_event, cond=cond):
                    self.assertEqual(
                        owner.etb_mill_return_type_or_counter_runtime_dependencies(program),
                        owner.DEPENDENCIES,
                    )
                    self.assertTrue(owner.is_closed_etb_mill_return_type_or_counter_program(program))

        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "variant": "self",
            "event_condition": {"field": "card", "op": "eq", "value": "$source.ref"},
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        for mutation in (
            {"event": "resolve", "active_zone": "stack", "variant": None},
            {"event": "step.begin"},
            {"active_zone": "graveyard"},
            {"variant": "other"},
            {"event_condition": {"field": "controller", "op": "eq", "value": "A"}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.etb_mill_return_type_or_counter_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                mutated = SimpleNamespace(**{**base_program, **mutation})
                self.assertFalse(owner.is_closed_etb_mill_return_type_or_counter_program(mutated))
                with self.assertRaises(ValueError):
                    owner.etb_mill_return_type_or_counter_runtime_dependencies(mutated)

        for bad_spec in (
            {"controller": ""},
            {"mill_count": 0},
            {"mill_count": True},
            {"card_type": "permanent"},
            {"counter_name": ""},
            {"counter_amount": 0},
            {"selected_destination": "battlefield"},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.EtbMillReturnTypeOrCounterSpec(**bad_spec)


class EtbMillReturnTypeOrCounterEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB mill return type or counter",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def _add_gigamole_mana(self, game, tag: str) -> None:
        for idx, land in enumerate(("Swamp", "Plains", "Plains", "Plains")):
            self.add(game.engine, land, seat="A", ref=f"land-{tag}-{idx}")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def _pass_priority_until_settled_or_choice(self, game, *, max_steps: int = 24):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return principal, decision
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def _assert_hidden_from_non_actors(self, game, secret_refs: tuple[str, ...]) -> None:
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for ref in secret_refs:
                self.assertNotIn(ref, pkt_text, f"Leaked {ref!r} to {principal}")

    def test_etb_mill_return_type_or_counter_catalog_record_matches_template(self) -> None:
        record = require_catalog_card(self, self.db, GIGAMOLE_NAME)
        self.assertEqual(record.oracle_id, GIGAMOLE_ORACLE_ID)
        self.assertEqual(record.oracle_text, GIGAMOLE_LINE)
        compiled = etb_mill_return_type_or_counter_template(record.oracle_text, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            compiled[1],
            (
                owner.etb_mill_return_type_or_counter_effect(
                    mill_count=3,
                    card_type="creature",
                    counter_name="+1/+1",
                    counter_amount=1,
                ),
            ),
        )

    def test_etb_mill_return_type_or_counter_ravenous_gigamole_live_cast_e2e(self) -> None:
        require_catalog_card(self, self.db, GIGAMOLE_NAME)
        game = self.session(80507021)
        self._add_gigamole_mana(game, "pick")
        opp_sentinel = make_unique_sentinel("ravenous-gigamole", "opp-hand")
        self.add(game.engine, "Plains", seat="B", zone="hand", ref=opp_sentinel)
        lib_sentinel = make_unique_sentinel("ravenous-gigamole", "lib-below")
        self.add(game.engine, "Plains", seat="A", zone="library", ref=lib_sentinel)
        self.add(game.engine, "Island", seat="A", zone="library", ref="mill-pick-3")
        milled_cre = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="mill-pick-2")
        self.add(game.engine, "Forest", seat="A", zone="library", ref="mill-pick-1")
        gigamole = self.add(game.engine, GIGAMOLE_NAME, seat="A", zone="hand", ref="cast-gigamole-pick")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", gigamole.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        principal, decision = self._pass_priority_until_settled_or_choice(game)
        self.assertEqual(principal, "pilot:A")
        self.assertIsNotNone(decision)
        self.assertEqual(decision["kind"], "semantic.choice")
        self.assertEqual(decision["ctx"]["operation"], owner.OPERATION)
        choice_schema = decision["legal_actions"][0]["choice_schema"]
        self.assertEqual(choice_schema["field"], "selected_ref")
        self.assertEqual(choice_schema["legal_refs"], [milled_cre.ref])
        self.assertTrue(choice_schema["optional"])
        self.assertEqual(choice_schema["minimum"], 0)
        self.assertEqual(choice_schema["maximum"], 1)

        # Privacy: opponent hand sentinel and hidden library card below top 3 never leak.
        assert_sentinel_hidden(self, game, opp_sentinel, ("pilot:A", "spectator"))
        self._assert_hidden_from_non_actors(game, (lib_sentinel,))

        # Negative rollback checks: wrong actor, unmilled ref, multiple refs preserve state hash.
        for bad_principal, bad_payload in (
            ("pilot:B", {"a": "choose", "selected_ref": [milled_cre.ref]}),
            ("pilot:A", {"a": "choose", "selected_ref": [lib_sentinel]}),
            ("pilot:A", {"a": "choose", "selected_ref": [milled_cre.ref, "mill-pick-1"]}),
        ):
            with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda bp=bad_principal, pl=bad_payload: game.act(bp, pl),
                )

        # Positive selection: puts milled creature into hand and adds 0 counters.
        choose_res = game.act("pilot:A", {"a": "choose", "selected_ref": [milled_cre.ref]})
        self.assertTrue(choose_res.ok, choose_res.summary)
        live_cre = game.state.cards[milled_cre.object_id]
        live_gm = game.state.cards[gigamole.object_id]
        self.assertEqual(live_cre.zone, "hand")
        self.assertEqual(live_gm.zone, "battlefield")
        self.assertEqual(live_gm.counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[next(c.object_id for c in game.state.cards.values() if c.ref == "mill-pick-1")].zone, "graveyard")
        self.assertEqual(game.state.cards[next(c.object_id for c in game.state.cards.values() if c.ref == "mill-pick-3")].zone, "graveyard")
        assert_sentinel_hidden(self, game, opp_sentinel, ("pilot:A", "spectator"))
        self._assert_hidden_from_non_actors(game, (lib_sentinel,))

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), expected_hash)

    def test_etb_mill_return_type_or_counter_ravenous_gigamole_decline_live_cast_e2e(self) -> None:
        require_catalog_card(self, self.db, GIGAMOLE_NAME)
        game = self.session(80507022)
        self._add_gigamole_mana(game, "dec")
        self.add(game.engine, "Plains", seat="A", zone="library", ref="mill-dec-3")
        milled_cre = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="mill-dec-2")
        self.add(game.engine, "Island", seat="A", zone="library", ref="mill-dec-1")
        gigamole = self.add(game.engine, GIGAMOLE_NAME, seat="A", zone="hand", ref="cast-gigamole-dec")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", gigamole.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        principal, decision = self._pass_priority_until_settled_or_choice(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(decision["kind"], "semantic.choice")

        decline_res = game.act("pilot:A", {"a": "choose", "selected_ref": []})
        self.assertTrue(decline_res.ok, decline_res.summary)
        self.assertEqual(game.state.cards[milled_cre.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[gigamole.object_id].counters.get("+1/+1", 0), 1)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), expected_hash)

    def test_etb_mill_return_type_or_counter_ravenous_gigamole_zero_match_and_empty_live_cast_e2e(self) -> None:
        require_catalog_card(self, self.db, GIGAMOLE_NAME)
        for case, seed, top_cards in (
            ("zero_match", 80507023, ("Plains", "Forest", "Island")),
            ("empty_library", 80507024, ()),
        ):
            with self.subTest(case=case):
                game = self.session(seed)
                self._add_gigamole_mana(game, case)
                self._clear_library(game, "A")
                for idx, land in enumerate(top_cards):
                    self.add(game.engine, land, seat="A", zone="library", ref=f"mill-{case}-{idx}")
                gigamole = self.add(game.engine, GIGAMOLE_NAME, seat="A", zone="hand", ref=f"cast-gm-{case}")
                self.prepare(game)

                cast_action = self._find_cast_action(game, "A", gigamole.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                _, decision = self._pass_priority_until_settled_or_choice(game)
                self.assertEqual(decision["kind"], "priority")
                self.assertFalse(game.state.stack)
                self.assertEqual(game.state.cards[gigamole.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[gigamole.object_id].counters.get("+1/+1", 0), 1)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                reloaded = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(reloaded.state), expected_hash)

    def test_etb_mill_return_type_or_counter_invalid_inputs_fail_closed(self) -> None:
        game = self.session(80507025)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="source-fail")
        effect = owner.etb_mill_return_type_or_counter_effect(
            mill_count=3,
            card_type="creature",
            counter_name="+1/+1",
            counter_amount=1,
        )
        self.checkpoint(game)

        for actor, stack_item, selected_ref, stage in (
            ("Z", None, None, None),
            ("A", SimpleNamespace(controller="B"), None, None),
            ("A", None, "", None),
            ("A", None, None, "bogus"),
            ("A", None, "bad-ref", "mill"),
        ):
            with self.subTest(actor=actor, stack_item=stack_item, selected_ref=selected_ref, stage=stage):
                payload = {**effect, "_stage": stage} if stage is not None else effect
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda p=payload, a=actor, si=stack_item, sr=selected_ref: owner.resolve_etb_mill_return_type_or_counter(
                        game.engine,
                        p,
                        actor=a,
                        source_ref=source.ref,
                        selected_ref=sr,
                        stack_item=si,
                    ),
                    expected_exception=GameRuleError,
                )

        # Missing/stale context.stack_ref fails closed in prepare_etb_mill_return_type_or_counter_choice.
        stale_ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="nonexistent-stack-ref",
            stack_controller="A",
            stack_label="ETB mill trigger",
            source_ref=source.ref,
            card_ref=source.ref,
            semantic_program_id="trigger:etb_mill_return_type_or_counter",
            semantic_program_version=1,
            query=SimpleNamespace(active_seats=("A", "B")),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: owner.prepare_etb_mill_return_type_or_counter_choice(game.engine, effect, stale_ctx),
            expected_exception=SemanticChoiceError,
        )


if __name__ == "__main__":
    unittest.main()
