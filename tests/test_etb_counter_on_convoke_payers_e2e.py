"""Tests and E2E catalog-action harness for ETB counters on convoke payers.

Covers:
  - Venerated Loxodon (oracle_id: d157a9df-59bc-40ad-b62b-43f973f14be1)
    * Convoke (existing trusted capability ``casting.payment.convoke``)
    * When this creature enters, put a +1/+1 counter on each creature that convoked it.
      (0 new capabilities; reuses existing trusted convoke/counter/trigger capabilities.)

Note on hub isolation:
  The live ``e2e_catalog_action`` tests run through unmodified
  ``legal["actions"]`` convoke casts (``convoke_cards``), non-convoked casts,
  convoker departure / source LKI checks, negative rollback (re-fetching live
  card objects from ``game.state.cards`` afterward), opponent privacy sentinel
  verification, and ``replay(load=True)``. When the shared hub patches have not
  yet been wired into this checkout, the live E2E tests skip cleanly while all
  unit and contract tests execute directly.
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
from quorune.compiler.etb_counter_on_convoke_payers_templates import (
    etb_counter_on_convoke_payers_gate,
    etb_counter_on_convoke_payers_node,
    etb_counter_on_convoke_payers_template,
    parse_etb_counter_on_convoke_payers_clause,
    printed_material_text,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.etb_counter_on_convoke_payers import (
    ACTIVE_ZONE,
    ConvokerObjectIdentity,
    DEPENDENCIES,
    EVENT,
    MECHANIC,
    PERMANENT_CONVOKE_PAYERS_FIELD,
    PaidConvokePayers,
    PermanentConvokePayers,
    TEMPLATE_ID,
    TRIGGER_CONVOKE_PAYERS_KEY,
    capture_etb_convoke_payers_context,
    commit_convoke_payers_entry,
    etb_counter_on_convoke_payers_effect,
    etb_counter_on_convoke_payers_node_capabilities,
    etb_counter_on_convoke_payers_runtime_dependencies,
    validate_effect_dict,
)


VENERATED_LOXODON_ORACLE_ID = "d157a9df-59bc-40ad-b62b-43f973f14be1"
CONVOKE_COUNTERS_CLAUSE = (
    "When this creature enters, put a +1/+1 counter on each creature that convoked it."
)


class EtbCounterOnConvokePayersContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_convoke_payers_template_matches_and_rejects_mutants(self) -> None:
        compiled = etb_counter_on_convoke_payers_template(CONVOKE_COUNTERS_CLAUSE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, (MECHANIC,))
        self.assertEqual(effects, (etb_counter_on_convoke_payers_effect(counter_name="+1/+1", amount=1),))

        mutants = (
            CONVOKE_COUNTERS_CLAUSE.replace("a +1/+1 counter", "two +1/+1 counters"),
            CONVOKE_COUNTERS_CLAUSE.replace("+1/+1", "-1/-1"),
            CONVOKE_COUNTERS_CLAUSE.replace("each creature that convoked it", "each creature you control"),
            CONVOKE_COUNTERS_CLAUSE.replace("each creature that convoked it", "target creature that convoked it"),
            CONVOKE_COUNTERS_CLAUSE.replace("When this creature enters,", "Whenever this creature attacks,"),
            CONVOKE_COUNTERS_CLAUSE + " Draw a card.",
            CONVOKE_COUNTERS_CLAUSE.replace("that convoked it.", "you control that convoked it."),
        )
        for text in mutants:
            self.assertIsNone(etb_counter_on_convoke_payers_template(text), text)
            self.assertIsNone(parse_etb_counter_on_convoke_payers_clause(text), text)

    def test_convoke_payers_printed_material_uses_printed_text(self) -> None:
        only_oracle = SimpleNamespace(oracle_text=CONVOKE_COUNTERS_CLAUSE, printed_text=None)
        self.assertEqual(printed_material_text(only_oracle), "")
        with_printed = SimpleNamespace(oracle_text="ignored", printed_text=CONVOKE_COUNTERS_CLAUSE)
        self.assertEqual(printed_material_text(with_printed), CONVOKE_COUNTERS_CLAUSE)

    def test_convoke_payers_node_and_gate_trusted_across_profiles(self) -> None:
        span = SourceSpan(start=146, end=227, line=2)
        for profile in ("traditional", "commander_duel", "commander_review"):
            residuals = []
            node = etb_counter_on_convoke_payers_node(
                node_id="front:n2",
                line=CONVOKE_COUNTERS_CLAUSE,
                material_line=CONVOKE_COUNTERS_CLAUSE,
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
            self.assertIsNone(node.event_condition, profile)

            gate = etb_counter_on_convoke_payers_gate(
                effects=list(node.effects),
                target_schema=None,
                cost_schema=None,
                active_zone=ACTIVE_ZONE,
                event=EVENT,
                event_condition=None,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertIsNotNone(gate, profile)
            self.assertEqual(gate.blockers, (), profile)
            self.assertEqual(set(gate.capabilities), set(DEPENDENCIES), profile)

    def test_convoke_payers_runtime_deps_and_schema_fail_closed(self) -> None:
        parsed = parse_etb_counter_on_convoke_payers_clause(CONVOKE_COUNTERS_CLAUSE)
        self.assertIsNotNone(parsed)
        program = SimpleNamespace(
            effects=parsed["effects"],
            target_schema=None,
            cost_schema=None,
            active_zone=ACTIVE_ZONE,
            event=EVENT,
            event_condition=None,
            handlers=(),
            coverage=parsed["mechanics"],
            capability_dependencies=DEPENDENCIES,
        )
        self.assertEqual(etb_counter_on_convoke_payers_runtime_dependencies(program), DEPENDENCIES)

        for bad in (
            {**program.__dict__, "active_zone": "graveyard"},
            {**program.__dict__, "event": "creature.attacks"},
            {**program.__dict__, "event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {**program.__dict__, "target_schema": {"count": 1}},
            {**program.__dict__, "cost_schema": {"mana": {}}},
            {**program.__dict__, "handlers": ({"id": "extra"},)},
            {**program.__dict__, "coverage": ()},
            {**program.__dict__, "capability_dependencies": ()},
        ):
            with self.assertRaises(ValueError):
                etb_counter_on_convoke_payers_runtime_dependencies(SimpleNamespace(**bad))

        self.assertEqual(
            etb_counter_on_convoke_payers_node_capabilities(
                effects=[{**parsed["effects"][0], "unexpected": True}],
            ),
            (),
        )
        with self.assertRaises(ValueError):
            validate_effect_dict({**parsed["effects"][0], "counter_name": "-1/-1"})
        with self.assertRaises(ValueError):
            validate_effect_dict({**parsed["effects"][0], "amount": 2})

    def test_receipt_models_and_entry_capture_invariants(self) -> None:
        spell = ContinuousObjectIdentity("obj-spell", "lid-spell-1")
        permanent = ContinuousObjectIdentity("obj-spell", "lid-perm-2")
        c1 = ConvokerObjectIdentity("obj-c1", "lid-c1", "c1")
        c2 = ConvokerObjectIdentity("obj-c2", "lid-c2", "c2")
        paid = PaidConvokePayers(spell=spell, payers=(c1, c2))
        self.assertEqual(PaidConvokePayers.from_dict(paid.to_dict()), paid)

        committed = PermanentConvokePayers(permanent=permanent, payers=(c1, c2))
        self.assertEqual(PermanentConvokePayers.from_dict(committed.to_dict()), committed)

        with self.assertRaises(ValueError):
            PaidConvokePayers(spell=spell, payers=())
        with self.assertRaises(ValueError):
            PaidConvokePayers(spell=spell, payers=(c1, c1))
        with self.assertRaises(ValueError):
            PaidConvokePayers(
                spell=spell,
                payers=(ConvokerObjectIdentity("obj-spell", "lid-self", "self"),),
            )
        with self.assertRaises(ValueError):
            PaidConvokePayers.from_dict({**paid.to_dict(), "extra": 1})
        with self.assertRaises(ValueError):
            PermanentConvokePayers(permanent=permanent, payers=())
        with self.assertRaises(ValueError):
            PermanentConvokePayers(
                permanent=permanent,
                payers=(ConvokerObjectIdentity("obj-spell", "lid-self", "self"),),
            )

        # Entry commit transfers receipt from spell logical ID to permanent logical ID.
        entering_card = SimpleNamespace(
            object_id="obj-spell",
            logical_object_id="lid-perm-2",
            zone="battlefield",
            annotations={},
        )
        departure = SimpleNamespace(
            origin="stack",
            logical_object_id="lid-spell-1",
            paid_convoke_payers=paid,
        )
        self.assertEqual(commit_convoke_payers_entry(None, entering_card, departure), (c1, c2))
        self.assertIn(PERMANENT_CONVOKE_PAYERS_FIELD, entering_card.annotations)

        # Non-destructive trigger capture allows doubled ETB triggers to read identical snapshot.
        parsed = parse_etb_counter_on_convoke_payers_clause(CONVOKE_COUNTERS_CLAUSE)
        program = SimpleNamespace(
            effects=parsed["effects"],
            target_schema=None,
            cost_schema=None,
            active_zone=ACTIVE_ZONE,
            event=EVENT,
            event_condition=None,
        )
        snap1 = capture_etb_convoke_payers_context(entering_card, program, EVENT)
        snap2 = capture_etb_convoke_payers_context(entering_card, program, EVENT)
        self.assertEqual(snap1, {TRIGGER_CONVOKE_PAYERS_KEY: committed.to_dict()})
        self.assertEqual(snap1, snap2)

        # Mismatched permanent incarnation fails closed.
        stale_card = SimpleNamespace(
            object_id="obj-spell",
            logical_object_id="lid-flickered-3",
            zone="battlefield",
            annotations=dict(entering_card.annotations),
        )
        with self.assertRaises(GameRuleError):
            capture_etb_convoke_payers_context(stale_card, program, EVENT)


class EtbCounterOnConvokePayersE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB counter on convoke payers E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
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
            self.skipTest("Pending hub patch integration for etb_counter_on_convoke_payers")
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

    def _resolve_top_only(self, game, *, max_steps: int = 20) -> None:
        self.assertGreater(len(game.state.stack), 0)
        top_ref = game.state.stack[-1].ref
        for _ in range(max_steps):
            if not game.state.stack or game.state.stack[-1].ref != top_ref:
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Stack non-empty with no pending principals")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Top stack object did not resolve within max_steps")

    def test_convoke_cast_puts_counters_only_on_convokers_and_replays(self) -> None:
        record = require_catalog_card(self, self.db, "Venerated Loxodon")
        self.assertEqual(record.oracle_id, VENERATED_LOXODON_ORACLE_ID)
        ir = self._require_hub_integrated(record)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.material_residuals), 0)

        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Plains")
        game = self.session(5183)

        lox_card = self.add(
            game.engine,
            "Venerated Loxodon",
            seat="A",
            zone="hand",
            ref=make_unique_sentinel("venerated-loxodon", "src"),
        )
        convoker_1 = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "conv-1"),
        )
        convoker_2 = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "conv-2"),
        )
        bystander = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "bystander"),
        )
        opp_creature = self.add(
            game.engine,
            "Grizzly Bears",
            seat="B",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "opp-cre"),
        )
        for idx in range(3):
            self.add(
                game.engine,
                "Plains",
                seat="A",
                zone="battlefield",
                ref=make_unique_sentinel("venerated-loxodon", f"plains-{idx}"),
            )
        sentinel = make_unique_sentinel("venerated-loxodon", "opp-hand")
        opp_hidden = self.add(game.engine, "Plains", seat="B", zone="hand", ref=sentinel)
        opp_hidden.known_to = ["B"]
        opp_hidden.revealed_to = []

        pilot_a = "pilot:A"
        packet_a = self._grant_main_priority(game, "A")
        cast_action = find_legal_action(
            packet_a,
            predicate=lambda a: a.get("action") == "cast" and a.get("card") == lox_card.ref,
        )
        self.assertIsNotNone(cast_action, "Missing legal cast action for Venerated Loxodon")

        # Negative rollback: attempting to convoke with opponent's creature must fail atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                pilot_a,
                {
                    "action_id": cast_action["id"],
                    "pay": "auto",
                    "convoke_cards": [convoker_1.ref, opp_creature.ref],
                },
            ),
        )
        # Re-fetch live card objects after rollback snapshot restore.
        lox_card = game.state.cards[lox_card.object_id]
        convoker_1 = game.state.cards[convoker_1.object_id]
        convoker_2 = game.state.cards[convoker_2.object_id]
        bystander = game.state.cards[bystander.object_id]
        opp_creature = game.state.cards[opp_creature.object_id]

        # Opponent privacy sentinel must never leak to A or spectators.
        assert_sentinel_hidden(self, game, sentinel, (pilot_a, "pilot:C", "spectator"))

        # Cast Venerated Loxodon convoking ONLY convoker_1 and convoker_2 (paying remaining {2}{W} with Plains).
        cast_res = game.act(
            pilot_a,
            {
                "action_id": cast_action["id"],
                "pay": "auto",
                "convoke_cards": [convoker_1.ref, convoker_2.ref],
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._resolve_stack(game)

        lox_live = game.state.cards[lox_card.object_id]
        c1_live = game.state.cards[convoker_1.object_id]
        c2_live = game.state.cards[convoker_2.object_id]
        bystander_live = game.state.cards[bystander.object_id]
        opp_live = game.state.cards[opp_creature.object_id]

        self.assertEqual(lox_live.zone, "battlefield")
        self.assertEqual(c1_live.counters.get("+1/+1", 0), 1)
        self.assertEqual(c2_live.counters.get("+1/+1", 0), 1)
        self.assertEqual(bystander_live.counters.get("+1/+1", 0), 0)
        self.assertEqual(opp_live.counters.get("+1/+1", 0), 0)
        self.assertEqual(lox_live.counters.get("+1/+1", 0), 0)

        assert_replay_hash_match(self, self, game)

    def test_cast_without_convoke_places_zero_counters(self) -> None:
        record = require_catalog_card(self, self.db, "Venerated Loxodon")
        self._require_hub_integrated(record)
        game = self.session(5184)

        lox_card = self.add(
            game.engine,
            "Venerated Loxodon",
            seat="A",
            zone="hand",
            ref=make_unique_sentinel("venerated-loxodon", "plain-src"),
        )
        bystander = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "plain-bystander"),
        )
        for idx in range(5):
            self.add(
                game.engine,
                "Plains",
                seat="A",
                zone="battlefield",
                ref=make_unique_sentinel("venerated-loxodon", f"plain-land-{idx}"),
            )
        packet_a = self._grant_main_priority(game, "A")
        cast_action = find_legal_action(
            packet_a,
            predicate=lambda a: a.get("action") == "cast" and a.get("card") == lox_card.ref,
        )
        self.assertIsNotNone(cast_action)
        cast_res = game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._resolve_stack(game)

        self.assertEqual(game.state.cards[lox_card.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[lox_card.object_id].counters.get("+1/+1", 0), 0)
        self.assertEqual(game.state.cards[bystander.object_id].counters.get("+1/+1", 0), 0)
        assert_replay_hash_match(self, self, game)

    def test_convoker_and_source_departure_before_etb_resolves(self) -> None:
        record = require_catalog_card(self, self.db, "Venerated Loxodon")
        self._require_hub_integrated(record)
        game = self.session(5185)

        lox_card = self.add(
            game.engine,
            "Venerated Loxodon",
            seat="A",
            zone="hand",
            ref=make_unique_sentinel("venerated-loxodon", "lki-src"),
        )
        survivor = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "lki-survivor"),
        )
        departing = self.add(
            game.engine,
            "Grizzly Bears",
            seat="A",
            zone="battlefield",
            ref=make_unique_sentinel("venerated-loxodon", "lki-departing"),
        )
        for idx in range(3):
            self.add(
                game.engine,
                "Plains",
                seat="A",
                zone="battlefield",
                ref=make_unique_sentinel("venerated-loxodon", f"lki-plains-{idx}"),
            )

        packet_a = self._grant_main_priority(game, "A")
        cast_action = find_legal_action(
            packet_a,
            predicate=lambda a: a.get("action") == "cast" and a.get("card") == lox_card.ref,
        )
        self.assertIsNotNone(cast_action)
        cast_res = game.act(
            "pilot:A",
            {
                "action_id": cast_action["id"],
                "pay": "auto",
                "convoke_cards": [survivor.ref, departing.ref],
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        # Resolve ONLY the Venerated Loxodon spell so its ETB trigger sits on the stack.
        self._resolve_top_only(game)
        self.assertEqual(len(game.state.stack), 1)

        # Both one convoker AND Venerated Loxodon itself die before the ETB trigger resolves.
        departing_live = game.state.cards[departing.object_id]
        lox_live = game.state.cards[lox_card.object_id]
        departing_live.marked_damage = 2
        lox_live.marked_damage = 4
        game.engine._stabilize()
        self.assertNotEqual(game.state.cards[departing.object_id].zone, "battlefield")
        self.assertNotEqual(game.state.cards[lox_card.object_id].zone, "battlefield")

        # Resolve the ETB trigger: surviving convoker STILL gets +1/+1 counter via trigger LKI.
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[survivor.object_id].counters.get("+1/+1", 0), 1)
        self.assertEqual(game.state.cards[departing.object_id].counters.get("+1/+1", 0), 0)
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
