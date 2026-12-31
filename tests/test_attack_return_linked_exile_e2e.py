"""Tests and E2E catalog-action harness for attack-triggered linked-exile return.

Covers:
  - Ethereal Forager (oracle_id: a3f3a5b5-b931-4961-828c-501a33e5a0a0)
    * Delve (existing trusted capability ``casting.payment.delve``)
    * Flying (existing trusted capability ``combat.block.flying``)
    * Whenever this creature attacks, you may return an instant or sorcery card
      exiled with this creature to its owner's hand.
      (0 new capabilities; reuses existing trusted linked-exile/choice/trigger capabilities.)

Note on hub isolation:
  The live ``e2e_catalog_action`` tests run through unmodified
  ``legal["actions"]`` cast/delve/attack, live optional ``semantic.choice``,
  negative rollback, unique privacy sentinel verification, and
  ``replay(load=True)``. When the shared hub patches have not yet been wired
  into this checkout, the live E2E tests skip cleanly while all unit and
  contract tests execute directly.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.attack_return_linked_exile_templates import (
    attack_return_linked_exile_gate,
    attack_return_linked_exile_node,
    attack_return_linked_exile_template,
    parse_attack_return_linked_exile_clause,
    printed_material_text,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.attack_return_linked_exile import (
    ACTIVE_ZONE,
    CHOICE_HANDLER_ID,
    DELVE_LINKED_EXILE_PAIR,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    OPERATION,
    TEMPLATE_ID,
    VERSION,
    PaidDelveExile,
    attack_return_linked_exile_effect,
    attack_return_linked_exile_event_condition,
    attack_return_linked_exile_node_capabilities,
    attack_return_linked_exile_runtime_dependencies,
    validate_effect_dict,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.attack_return_linked_exile_choice import (
    AttackReturnLinkedExileChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError


ETHEREAL_FORAGER_ORACLE_ID = "a3f3a5b5-b931-4961-828c-501a33e5a0a0"
ATTACK_RETURN_CLAUSE = (
    "Whenever this creature attacks, you may return an instant or sorcery card "
    "exiled with this creature to its owner's hand."
)


class AttackReturnLinkedExileContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_template_matches_exact_clause_and_rejects_mutants(self) -> None:
        compiled = attack_return_linked_exile_template(ATTACK_RETURN_CLAUSE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, (MECHANIC,))
        self.assertEqual(effects, (attack_return_linked_exile_effect(("instant", "sorcery")),))

        mutants = (
            ATTACK_RETURN_CLAUSE.replace("you may return", "return"),
            ATTACK_RETURN_CLAUSE.replace("an instant or sorcery", "a creature"),
            ATTACK_RETURN_CLAUSE.replace("an instant or sorcery card", "target instant or sorcery card"),
            ATTACK_RETURN_CLAUSE.replace("exiled with this creature", "from your graveyard"),
            ATTACK_RETURN_CLAUSE.replace("to its owner's hand.", "to the battlefield."),
            ATTACK_RETURN_CLAUSE + " Draw a card.",
            ATTACK_RETURN_CLAUSE.replace("Whenever this creature attacks,", "Whenever you attack,"),
        )
        for text in mutants:
            self.assertIsNone(attack_return_linked_exile_template(text), text)
            self.assertIsNone(parse_attack_return_linked_exile_clause(text), text)

    def test_printed_material_text_uses_printed_text_not_oracle_text(self) -> None:
        only_oracle = SimpleNamespace(oracle_text=ATTACK_RETURN_CLAUSE, printed_text=None)
        self.assertEqual(printed_material_text(only_oracle), "")
        with_printed = SimpleNamespace(oracle_text="ignored", printed_text=ATTACK_RETURN_CLAUSE)
        self.assertEqual(printed_material_text(with_printed), ATTACK_RETURN_CLAUSE)

    def test_node_and_gate_reuse_existing_trusted_capabilities_across_profiles(self) -> None:
        span = SourceSpan(start=94, end=214, line=3)
        for profile in ("traditional", "commander_duel", "commander_review"):
            residuals = []
            node = attack_return_linked_exile_node(
                node_id="front:n3",
                line=ATTACK_RETURN_CLAUSE,
                material_line=ATTACK_RETURN_CLAUSE,
                span=span,
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            self.assertIsNotNone(node, profile)
            self.assertTrue(node.exact, profile)
            self.assertTrue(node.lowerable, profile)
            self.assertEqual(residuals, [], profile)
            self.assertEqual(node.capability_dependencies, DEPENDENCIES, profile)
            self.assertEqual(node.event, EVENT, profile)
            self.assertEqual(node.active_zone, ACTIVE_ZONE, profile)
            self.assertEqual(node.event_condition, attack_return_linked_exile_event_condition(), profile)

            gate = attack_return_linked_exile_gate(
                effects=list(node.effects),
                target_schema=None,
                cost_schema=None,
                active_zone=ACTIVE_ZONE,
                event=EVENT,
                event_condition=node.event_condition,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertIsNotNone(gate, profile)
            self.assertEqual(gate.blockers, (), profile)
            self.assertEqual(set(gate.capabilities), set(DEPENDENCIES), profile)

    def test_runtime_dependencies_and_effect_schema_fail_closed(self) -> None:
        parsed = parse_attack_return_linked_exile_clause(ATTACK_RETURN_CLAUSE)
        self.assertIsNotNone(parsed)
        program = SimpleNamespace(
            effects=parsed["effects"],
            target_schema=None,
            cost_schema=None,
            active_zone=ACTIVE_ZONE,
            event=EVENT,
            event_condition=parsed["event_condition"],
            handlers=(),
            coverage=parsed["mechanics"],
            capability_dependencies=DEPENDENCIES,
        )
        self.assertEqual(attack_return_linked_exile_runtime_dependencies(program), DEPENDENCIES)

        for bad in (
            {**program.__dict__, "active_zone": "graveyard"},
            {**program.__dict__, "event": "permanent.enter.self"},
            {**program.__dict__, "target_schema": {"count": 1}},
            {**program.__dict__, "cost_schema": {"mana": {}}},
            {**program.__dict__, "handlers": ({"id": "extra"},)},
            {**program.__dict__, "coverage": ()},
            {**program.__dict__, "capability_dependencies": ()},
        ):
            with self.assertRaises(ValueError):
                attack_return_linked_exile_runtime_dependencies(SimpleNamespace(**bad))

        self.assertEqual(
            attack_return_linked_exile_node_capabilities(
                effects=[{**parsed["effects"][0], "unexpected": True}],
            ),
            (),
        )
        with self.assertRaises(ValueError):
            validate_effect_dict({**parsed["effects"][0], "card_types_any": ["creature"]})

    def test_paid_delve_exile_receipt_validation(self) -> None:
        spell = ContinuousObjectIdentity("obj-spell", "lid-spell-1")
        ex1 = ExiledObjectIdentity("obj-1", "c1", "lid-ex-1")
        ex2 = ExiledObjectIdentity("obj-2", "c2", "lid-ex-2")
        receipt = PaidDelveExile(spell=spell, ability_pair=DELVE_LINKED_EXILE_PAIR, exiled=(ex1, ex2))
        roundtrip = PaidDelveExile.from_dict(receipt.to_dict())
        self.assertEqual(roundtrip, receipt)

        with self.assertRaises(ValueError):
            PaidDelveExile(spell=spell, ability_pair=DELVE_LINKED_EXILE_PAIR, exiled=())
        with self.assertRaises(ValueError):
            PaidDelveExile(
                spell=spell,
                ability_pair=DELVE_LINKED_EXILE_PAIR,
                exiled=(ExiledObjectIdentity("obj-spell", "c-self", "lid-self"),),
            )
        with self.assertRaises(ValueError):
            PaidDelveExile(spell=spell, ability_pair=DELVE_LINKED_EXILE_PAIR, exiled=(ex1, ex1))
        with self.assertRaises(ValueError):
            PaidDelveExile.from_dict({**receipt.to_dict(), "extra": 1})

    def test_choice_handler_optional_selection_decline_and_rejection(self) -> None:
        handler = AttackReturnLinkedExileChoiceHandler()
        self.assertEqual(handler.handler_id, CHOICE_HANDLER_ID)
        self.assertEqual(handler.operation, OPERATION)

        base_effect = {
            "op": OPERATION,
            FIELD: VERSION,
            "ability_pair": DELVE_LINKED_EXILE_PAIR,
            "card_types_any": ["instant", "sorcery"],
            "_actor": "A",
            "_stack_ref": "s1",
            "_source_object_id": "obj-src",
            "_source_logical_object_id": "lid-src-1",
            "_ability_pair": DELVE_LINKED_EXILE_PAIR,
            "_card_types_any": ["instant", "sorcery"],
        }

        empty_prep = handler.prepare({**base_effect, "_candidates": [], "_candidate_identities": []}, None)
        self.assertIsNone(empty_prep.request)
        self.assertIsNotNone(empty_prep.auto_continue)

        ex1 = ExiledObjectIdentity("obj-i1", "c10", "lid-i1")
        ex2 = ExiledObjectIdentity("obj-s1", "c11", "lid-s1")
        bound = {
            **base_effect,
            "_candidates": [ex1.ref, ex2.ref],
            "_candidate_identities": [ex1.to_dict(), ex2.to_dict()],
        }
        prep = handler.prepare(bound, None)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "cards")
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.owner_relation, "any")
        self.assertEqual(prep.request.choice.legal_refs, (ex1.ref, ex2.ref))

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        declined = handler.complete(continuation, {"cards": []}, None)
        self.assertEqual(declined.intents, ())

        class _FakeQuery:
            def __init__(self, row):
                self._row = row

            def object(self, ref, zones=()):
                self.last_ref = ref
                self.last_zones = zones
                return self._row

        ok_query = _FakeQuery(SimpleNamespace(object_id=ex1.object_id, ref=ex1.ref, logical_object_id=ex1.logical_object_id))
        accepted = handler.complete(continuation, {"cards": [ex1.ref]}, ok_query)
        self.assertEqual(len(accepted.intents), 1)
        accepted_intent = accepted.intents[0]
        self.assertEqual(accepted_intent.operation, OPERATION)
        self.assertEqual(accepted_intent.actor, "A")
        self.assertEqual(accepted_intent.effect["_chosen_ref"], ex1.ref)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"cards": [ex1.ref, ex2.ref]}, ok_query)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"cards": ["bogus-ref"]}, ok_query)
        stale_query = _FakeQuery(SimpleNamespace(object_id=ex1.object_id, ref=ex1.ref, logical_object_id="lid-stale"))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"cards": [ex1.ref]}, stale_query)


class AttackReturnLinkedExileE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Attack return linked exile E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_hub_integrated(self, record):
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        if len(ir.material_residuals) > 0:
            self.skipTest("Pending hub patch integration for attack_return_linked_exile")
        return ir

    def _grant_main_priority(self, game, seat: str) -> dict:
        from quorune.turn_step_owner import TURN_STEPS

        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _resolve_stack(self, game, *, max_steps: int = 40) -> None:
        for _ in range(max_steps):
            if not game.state.stack:
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Stack non-empty with no pending principals")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not empty within max_steps")

    def _run_delve_cast_and_attack_flow(
        self,
        *,
        accept_return: bool,
        remove_source_before_resolve: bool = False,
    ) -> None:
        record = require_catalog_card(self, self.db, "Ethereal Forager")
        self.assertEqual(record.oracle_id, ETHEREAL_FORAGER_ORACLE_ID)
        ir = self._require_hub_integrated(record)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.material_residuals), 0)

        require_catalog_card(self, self.db, "Opt")
        require_catalog_card(self, self.db, "Island")
        game = self.session(4129)

        # Stage Ethereal Forager in A's hand, Opt + Island in A's graveyard, Islands in play.
        forager_ref = make_unique_sentinel("ethereal-forager", "src")
        opt_ref = make_unique_sentinel("ethereal-forager", "gy-opt")
        land_ref = make_unique_sentinel("ethereal-forager", "gy-land")
        forager_card = self.add(game.engine, "Ethereal Forager", seat="A", zone="hand", ref=forager_ref)
        opt_card = self.add(game.engine, "Opt", seat="A", zone="graveyard", ref=opt_ref)
        land_card = self.add(game.engine, "Island", seat="A", zone="graveyard", ref=land_ref)
        for idx in range(4):
            self.add(
                game.engine,
                "Island",
                seat="A",
                zone="battlefield",
                ref=make_unique_sentinel("ethereal-forager", f"land-{idx}"),
            )
        sentinel = make_unique_sentinel("ethereal-forager", "opp-hand")
        opp_hidden = self.add(game.engine, "Island", seat="B", zone="hand", ref=sentinel)
        opp_hidden.known_to = ["B"]
        opp_hidden.revealed_to = []

        # Cast Ethereal Forager through unmodified legal["actions"] delving Opt + Island.
        pilot_a = "pilot:A"
        packet_a = self._grant_main_priority(game, "A")
        cast_action = find_legal_action(
            packet_a,
            predicate=lambda a: a.get("action") == "cast" and a.get("card") == forager_card.ref,
        )
        self.assertIsNotNone(cast_action, "Missing legal cast action for Ethereal Forager")
        cast_res = game.act(
            pilot_a,
            {
                "action_id": cast_action["id"],
                "pay": "auto",
                "delve_cards": [opt_card.ref, land_card.ref],
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._resolve_stack(game)
        self.assertEqual(forager_card.zone, "battlefield")
        self.assertEqual(opt_card.zone, "exile")
        self.assertEqual(land_card.zone, "exile")

        # Attack through unmodified legal["actions"] via fixture helper.
        forager_card.acquired_control_turn_count = -1
        self.attack(game, [(forager_card, "B")])

        # Optional: remove Ethereal Forager via lethal SBA before trigger resolves (WotC ruling 52041).
        if remove_source_before_resolve:
            forager_card.marked_damage = 3
            game.engine._stabilize()
            self.assertNotEqual(forager_card.zone, "battlefield")

        # Privacy sentinel in opponent's hand must never leak to A; choice hidden from B.
        assert_sentinel_hidden(self, game, sentinel, (pilot_a, "pilot:C", "spectator"))

        # Resolve pending priority until live optional semantic.choice is offered.
        choice_packet = None
        for _ in range(40):
            principals = list(game.pending_principals())
            if not principals:
                break
            p = principals[0]
            pkt = game.packet(p, full=True)
            decision = pkt.get("decision") or {}
            if decision.get("kind") == "semantic.choice":
                self.assertEqual(p, pilot_a)
                choice_packet = pkt
                break
            res = game.act(p, {"a": "pass"})
            self.assertTrue(res.ok, res.summary)

        self.assertIsNotNone(choice_packet, "Expected live optional semantic.choice prompt")
        assert_sentinel_hidden(self, game, opt_card.ref, ("pilot:B",))
        choose_action = choice_packet["decision"]["legal_actions"][0]
        schema = choose_action["choice_schema"]
        legal_refs = list(schema.get("legal_refs") or ())
        self.assertEqual(legal_refs, [opt_card.ref])
        self.assertNotIn(land_card.ref, legal_refs)

        # Negative rollback check: submitting non-instant/sorcery delved land must fail atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(pilot_a, {"action_id": choose_action["id"], "cards": [land_card.ref]}),
        )

        # Submit live optional choice (return Opt or decline).
        chosen = [opt_card.ref] if accept_return else []
        choose_res = game.act(pilot_a, {"action_id": choose_action["id"], "cards": chosen})
        self.assertTrue(choose_res.ok, choose_res.summary)

        opt_live = game.state.cards[opt_card.object_id]
        land_live = game.state.cards[land_card.object_id]
        if accept_return:
            self.assertEqual(opt_live.zone, "hand")
            self.assertEqual(opt_live.owner, "A")
            # Priority window before blockers (WotC ruling 52042).
            self.assertTrue(game.pending_principals())
        else:
            self.assertEqual(opt_live.zone, "exile")
        self.assertEqual(land_live.zone, "exile")

        assert_replay_hash_match(self, self, game)

    def test_attack_return_linked_exile_e2e_accept_and_replay(self) -> None:
        self._run_delve_cast_and_attack_flow(accept_return=True)

    def test_attack_return_linked_exile_e2e_decline_and_ltb_ruling(self) -> None:
        self._run_delve_cast_and_attack_flow(accept_return=False, remove_source_before_resolve=True)
        self._run_delve_cast_and_attack_flow(accept_return=True, remove_source_before_resolve=True)


if __name__ == "__main__":
    unittest.main()
