"""Focused tests for neutral ETB each-opponent sacrifice-unless-pay triggers.

Note: ``tests/mechanic_suite_support.py`` is not present in this worktree, so
this suite uses ``InheritedNativeFixture`` from ``tests/inherited_composition_fixture.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.compiler.etb_opponent_sacrifice_unless_pay_templates import (
    etb_opponent_sacrifice_unless_pay_body_template,
    etb_opponent_sacrifice_unless_pay_template,
    etb_opponent_sacrifice_unless_pay_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import etb_opponent_sacrifice_unless_pay as owner
from quorune.semantic_choices.model import SemanticChoiceError


PRIVATE_SENTINEL_REF = "sentinel-hidden-hand-7f3a92"
EXACT_BODY_1 = "each opponent sacrifices a permanent unless they pay {1}."
EXACT_LINE_1 = "When this creature enters, each opponent sacrifices a permanent unless they pay {1}."
EXACT_LINE_2 = "When this creature enters, each opponent sacrifices a permanent unless they pay {2}."
EXACT_LINE_3 = "When this creature enters, each opponent sacrifices a permanent unless they pay {3}."


def _fake_query(active_seats: tuple[str, ...], rows: list[SimpleNamespace]) -> SimpleNamespace:
    def _objects(*, zones=(), controller=None):
        return [
            row
            for row in rows
            if (not zones or row.zone in zones) and (controller is None or row.controller == controller)
        ]

    return SimpleNamespace(active_seats=active_seats, objects=_objects)


class EtbOpponentSacrificeUnlessPayUnitTests(unittest.TestCase):
    def test_template_positive_parameterization_etb_opponent_sacrifice_unless_pay(self) -> None:
        for cost, line in ((1, EXACT_LINE_1), (2, EXACT_LINE_2), (3, EXACT_LINE_3)):
            with self.subTest(cost=cost):
                compiled = etb_opponent_sacrifice_unless_pay_template(line, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertIsNone(target_schema)
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(
                    effects,
                    (
                        owner.etb_opponent_sacrifice_unless_pay_effect(
                            controller="$controller",
                            generic_mana_cost=cost,
                            permanent_type="permanent",
                        ),
                    ),
                )
                self.assertEqual(
                    owner.etb_opponent_sacrifice_unless_pay_node_capabilities(effects, target_schema),
                    owner.DEPENDENCIES,
                )

        # Accepts "enters the battlefield", "of their choice", "that player pays", and permanent types
        variants = (
            ("When this creature enters the battlefield, each opponent sacrifices a permanent of their choice unless that player pays {2}.", 2, "permanent"),
            ("When ~ enters, each opponent sacrifices an artifact unless they pay {3}.", 3, "artifact"),
            ("When this permanent enters, each opponent sacrifices an enchantment unless they pay {1}.", 1, "enchantment"),
            ("When this creature enters, each opponent sacrifices a creature unless they pay {4}.", 4, "creature"),
            ("When this creature enters, each opponent sacrifices a land unless they pay {1}.", 1, "land"),
            ("When this creature enters, each opponent sacrifices a planeswalker unless they pay {2}.", 2, "planeswalker"),
        )
        for text, cost, ptype in variants:
            with self.subTest(text=text):
                result = etb_opponent_sacrifice_unless_pay_template(text, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(
                    result[1],
                    (owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=cost, permanent_type=ptype),),
                )

        # Trigger binding adapter accepts both full binding and minimal _SelfEntryBinding (no variant/body)
        binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant=owner.VARIANT,
            body=EXACT_BODY_1,
        )
        self.assertEqual(
            etb_opponent_sacrifice_unless_pay_trigger_template(binding, EXACT_BODY_1),
            etb_opponent_sacrifice_unless_pay_body_template(EXACT_BODY_1, source_is_permanent=True),
        )
        self_entry_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
        )
        self.assertEqual(
            etb_opponent_sacrifice_unless_pay_trigger_template(self_entry_binding, EXACT_BODY_1),
            etb_opponent_sacrifice_unless_pay_body_template(EXACT_BODY_1, source_is_permanent=True),
        )

    def test_template_negative_wordings_and_bindings_etb_opponent_sacrifice_unless_pay(self) -> None:
        self.assertIsNone(etb_opponent_sacrifice_unless_pay_template(EXACT_LINE_1, source_is_permanent=False))
        self.assertIsNone(etb_opponent_sacrifice_unless_pay_template(EXACT_LINE_1, source_is_permanent=None))
        self.assertIsNone(etb_opponent_sacrifice_unless_pay_body_template(EXACT_BODY_1, source_is_permanent=False))

        bad_lines = (
            "When this creature enters, each player sacrifices a permanent unless they pay {1}.",
            "When this creature enters, target opponent sacrifices a permanent unless they pay {1}.",
            "When this creature enters, each opponent sacrifices a permanent unless they pay {0}.",
            "When this creature enters, each opponent sacrifices a permanent unless they pay {X}.",
            "When this creature enters, each opponent sacrifices a permanent unless they pay {1}{B}.",
            "When this creature enters, each opponent sacrifices two permanents unless they pay {1}.",
            "When this creature enters, each opponent sacrifices a nonland permanent unless they pay {1}.",
            "When this creature enters, each opponent sacrifices an permanent unless they pay {1}.",
            "When this creature enters, each opponent sacrifices a artifact unless they pay {1}.",
            "When this creature enters, each opponent sacrifices a permanent unless they pay 2 life.",
            "When this creature enters, each opponent sacrifices a permanent unless they pay {1}. If they do, draw a card.",
            "When this creature enters, each opponent exiles a permanent instead unless they pay {1}.",
            "Whenever a creature enters, each opponent sacrifices a permanent unless they pay {1}.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(etb_opponent_sacrifice_unless_pay_template(bad, source_is_permanent=True))

        for bad_binding in (
            None,
            SimpleNamespace(event=SimpleNamespace(value="permanent.leave"), active_zone="battlefield", variant=owner.VARIANT, body=EXACT_BODY_1),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="graveyard", variant=owner.VARIANT, body=EXACT_BODY_1),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant="other", body=EXACT_BODY_1),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant=owner.VARIANT, body="other."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(etb_opponent_sacrifice_unless_pay_trigger_template(bad_binding, EXACT_BODY_1))

    def test_program_invariants_and_zero_new_capabilities_etb_opponent_sacrifice_unless_pay(self) -> None:
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=2)
        program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=(effect,),
            coverage=(owner.MECHANIC,),
        )
        self.assertEqual(
            owner.etb_opponent_sacrifice_unless_pay_runtime_dependencies(program),
            owner.DEPENDENCIES,
        )
        for bad in (
            {"op": owner.OPERATION, owner.FIELD: 99, owner.SPEC_FIELD: effect[owner.SPEC_FIELD]},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "generic_mana_cost": 0, "permanent_type": "permanent"}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "generic_mana_cost": 1, "permanent_type": "battle"}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: effect[owner.SPEC_FIELD], "extra": True},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(owner.etb_opponent_sacrifice_unless_pay_node_capabilities((bad,), None), ())
                with self.assertRaises(ValueError):
                    owner.parse_etb_opponent_sacrifice_unless_pay_effect(bad)

    def test_prepare_complete_choice_and_privacy_sentinel_etb_opponent_sacrifice_unless_pay(self) -> None:
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=2)
        rows = [
            SimpleNamespace(ref="perm-b1", logical_object_id="lid-b1", zone="battlefield", controller="p2", types=("artifact",), phased_out=False, sacrifice_prohibited=False),
            SimpleNamespace(ref=PRIVATE_SENTINEL_REF, logical_object_id="lid-sec", zone="hand", controller="p2", types=("instant",), phased_out=False, sacrifice_prohibited=False),
        ]
        query = _fake_query(("p1", "p2", "p3"), rows)
        ctx = SimpleNamespace(
            query=query,
            stack_ref="stack-1",
            stack_label="etb-tax",
            affected_player="p2",
        )
        prep = owner.prepare_etb_opponent_sacrifice_unless_pay({**effect, "_payable": True}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["affected_player"], "p2")
        self.assertEqual(prep.request.public_context["generic_mana_cost"], 2)
        self.assertTrue(prep.request.public_context["payable"])
        self.assertNotIn(PRIVATE_SENTINEL_REF, repr(prep.request.public_context))
        self.assertEqual(prep.request.choice.legal_refs, ("perm-b1",))

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        pay_done = owner.complete_etb_opponent_sacrifice_unless_pay(continuation, {"actor": "p2", "pay": True, "objects": ()}, query)
        self.assertTrue(pay_done.intents[0].effect["decisions"]["p2"]["pay"])

        sac_done = owner.complete_etb_opponent_sacrifice_unless_pay(continuation, {"actor": "p2", "pay": False, "objects": ("perm-b1",)}, query)
        self.assertEqual(sac_done.intents[0].effect["affected_player"], "p2")
        self.assertEqual(sac_done.intents[0].effect["decisions"]["p2"]["selected_ref"], "perm-b1")

        # Wrong actor and invalid selection fail closed without leaking sentinel
        with self.assertRaises(SemanticChoiceError) as err:
            owner.complete_etb_opponent_sacrifice_unless_pay(continuation, {"actor": "p1", "pay": True, "objects": ()}, query)
        self.assertNotIn(PRIVATE_SENTINEL_REF, str(err.exception))
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_opponent_sacrifice_unless_pay(continuation, {"actor": "p2", "pay": False, "objects": (PRIVATE_SENTINEL_REF,)}, query)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_opponent_sacrifice_unless_pay(continuation, {"actor": "p2", "pay": True, "objects": ("perm-b1",)}, query)

    def test_apnap_queue_auto_advance_and_omitted_pay_etb_opponent_sacrifice_unless_pay(self) -> None:
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=2)
        rows = [
            SimpleNamespace(ref="perm-b1", logical_object_id="lid-b1", zone="battlefield", controller="B", types=("creature",), phased_out=False, sacrifice_prohibited=False),
            SimpleNamespace(ref="perm-c1", logical_object_id="lid-c1", zone="battlefield", controller="C", types=("creature",), phased_out=False, sacrifice_prohibited=False),
            # Seat D intentionally has 0 eligible permanents (auto-advanced).
        ]

        def _objects(*, zones=(), controller=None):
            return [r for r in rows if (not zones or r.zone in zones) and (controller is None or r.controller == controller)]

        query = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            apnap_order=("C", "D", "A", "B"),
            objects=_objects,
            cost_is_affordable=lambda seat, _req: seat == "B",
            mana_pool=lambda seat: {"U": 2} if seat == "B" else {},
        )
        # Initial call as controller A (no _affected_player) dispatches to C first in APNAP order.
        ctx_a = SimpleNamespace(actor="A", stack_controller="A", query=query, stack_ref="s1", stack_label="cutpurse")
        prep0 = owner.prepare_etb_opponent_sacrifice_unless_pay(effect, ctx_a)
        self.assertIsNone(prep0.request)
        self.assertEqual(len(prep0.auto_continue.prepend_effects), 1)
        round_c = prep0.auto_continue.prepend_effects[0]
        self.assertEqual(round_c["player"], "C")
        self.assertEqual(tuple(round_c["_opponent_queue"]), ("C", "D", "B"))

        # C has payable=False and perm-c1 -> requested choice.
        ctx_c = SimpleNamespace(actor="C", stack_controller="A", query=query, stack_ref="s1", stack_label="cutpurse")
        prep_c = owner.prepare_etb_opponent_sacrifice_unless_pay(round_c, ctx_c)
        self.assertIsNotNone(prep_c.request)
        self.assertFalse(prep_c.request.public_context["payable"])
        cont_c = SimpleNamespace(effect=prep_c.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_opponent_sacrifice_unless_pay(cont_c, {"objects": ()}, query)
        done_c = owner.complete_etb_opponent_sacrifice_unless_pay(cont_c, {"objects": ("perm-c1",)}, query)
        # D (0 eligible permanents) is auto-advanced directly to B!
        self.assertEqual(len(done_c.prepend_effects), 1)
        round_b = done_c.prepend_effects[0]
        self.assertEqual(round_b["player"], "B")
        self.assertEqual(round_b["_decisions_acc"]["D"], {"pay": False, "selected_ref": None})
        self.assertEqual(round_b["_decisions_acc"]["C"], {"pay": False, "selected_ref": "perm-c1"})

        # B has payable=True -> omitting "pay" with objects=() means pay {2}.
        ctx_b = SimpleNamespace(actor="B", stack_controller="A", query=query, stack_ref="s1", stack_label="cutpurse")
        prep_b = owner.prepare_etb_opponent_sacrifice_unless_pay(round_b, ctx_b)
        self.assertTrue(prep_b.request.public_context["payable"])
        cont_b = SimpleNamespace(effect=prep_b.continuation_effect)
        done_b = owner.complete_etb_opponent_sacrifice_unless_pay(cont_b, {"objects": ()}, query)
        self.assertEqual(len(done_b.intents), 1)
        intent = done_b.intents[0]
        self.assertEqual(intent.actor, "A")
        self.assertNotIn("affected_player", intent.effect)
        self.assertEqual(intent.effect["decisions"]["B"], {"pay": True, "selected_ref": None})
        self.assertEqual(intent.effect["decisions"]["C"], {"pay": False, "selected_ref": "perm-c1"})
        self.assertEqual(intent.effect["decisions"]["D"], {"pay": False, "selected_ref": None})


class EtbOpponentSacrificeUnlessPayEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os
        from common import resolve_pinned_card_db
        from native_database_fixture import native_database_teardown
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB opponent sacrifice unless pay",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_pinned_oracle_lines_compile_etb_opponent_sacrifice_unless_pay(self) -> None:
        expected = {
            "Rishadan Cutpurse": 1,
            "Rishadan Footpad": 2,
            "Rishadan Brigand": 3,
        }
        for name, cost in expected.items():
            with self.subTest(card=name):
                try:
                    rec = self.db.lookup(name)
                except KeyError:
                    self.skipTest(f"{name} is not present in compact fixture database")
                etb_line = next(
                    line.strip()
                    for line in rec.oracle_text.splitlines()
                    if line.strip().startswith("When this creature enters,")
                )
                compiled = etb_opponent_sacrifice_unless_pay_template(etb_line, source_is_permanent=True)
                self.assertIsNotNone(compiled, f"Failed to compile exact pinned line: {etb_line!r}")
                self.assertEqual(
                    compiled[1],
                    (owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=cost, permanent_type="permanent"),),
                )

    def test_apnap_order_pay_decline_unpayable_and_zero_permanents_etb_opponent_sacrifice_unless_pay(self) -> None:
        game = self.session(80507001)
        engine = game.engine
        self.add(engine, "Island", seat="B", zone="battlefield", ref="b-island-1")
        self.add(engine, "Island", seat="B", zone="battlefield", ref="b-island-2")
        self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-perm-1")
        self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="c-perm-1")
        # D intentionally has 0 permanents and 0 mana (clean no-op)
        game.state.active_player = "C"
        self.checkpoint(game)

        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=2)
        result = owner.resolve_etb_opponent_sacrifice_unless_pay(
            engine,
            effect,
            actor="A",
            decisions={
                "B": {"pay": True},
                "C": {"pay": False, "selected_ref": "c-perm-1"},
                "D": {"pay": False},
            },
        )
        # APNAP starting from active player C -> C, D, B (skipping controller A)
        self.assertEqual(result.apnap_order, ("C", "D", "B"))
        by_seat = {row.opponent: row for row in result.outcomes}
        self.assertTrue(by_seat["B"].paid)
        self.assertEqual(by_seat["B"].mana_paid, 2)
        self.assertFalse(by_seat["B"].sacrificed)
        self.assertFalse(by_seat["C"].paid)
        self.assertTrue(by_seat["C"].sacrificed)
        self.assertTrue(by_seat["C"].unpayable)
        self.assertEqual(by_seat["C"].sacrificed_ref, "c-perm-1")
        self.assertFalse(by_seat["D"].paid)
        self.assertFalse(by_seat["D"].sacrificed)
        self.assertTrue(by_seat["D"].no_eligible_permanent)
        self.assertTrue(by_seat["D"].unpayable)

    def test_destination_replacement_still_counts_as_sacrifice_etb_opponent_sacrifice_unless_pay(self) -> None:
        game = self.session(80507002)
        engine = game.engine
        self.add(engine, "Rest in Peace", seat="D", zone="battlefield", ref="d-rip")
        perm = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-replaced-perm")
        self.checkpoint(game)
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=1)

        result = owner.resolve_etb_opponent_sacrifice_unless_pay(
            engine,
            effect,
            actor="A",
            decisions={
                "B": {"pay": False, "selected_ref": "b-replaced-perm"},
                "C": {"pay": False},
                "D": {"pay": False, "selected_ref": "d-rip"},
            },
        )
        by_seat = {row.opponent: row for row in result.outcomes}
        outcome = by_seat["B"]
        self.assertTrue(outcome.sacrificed)
        self.assertTrue(outcome.redirected_by_replacement)
        self.assertEqual(game.state.cards[perm.object_id].zone, "exile")

    def test_single_opponent_choice_intent_executes_etb_opponent_sacrifice_unless_pay(self) -> None:
        game = self.session(80507004)
        engine = game.engine
        perm = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-choice-perm")
        self.checkpoint(game)
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=2)
        result = owner.resolve_etb_opponent_sacrifice_unless_pay(
            engine,
            effect,
            actor="B",
            affected_player="B",
            decisions={"B": {"pay": False, "selected_ref": "b-choice-perm"}},
        )
        self.assertEqual(result.apnap_order, ("B",))
        self.assertTrue(result.outcomes[0].sacrificed)
        self.assertEqual(game.state.cards[perm.object_id].zone, "graveyard")
        self.checkpoint(game)
        self.assertTrue(self.replay(game, load=True))

    def test_rollback_hash_and_replay_load_etb_opponent_sacrifice_unless_pay(self) -> None:
        game = self.session(80507003)
        engine = game.engine
        self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-perm-1")
        self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="c-perm-1")
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        effect = owner.etb_opponent_sacrifice_unless_pay_effect(generic_mana_cost=3)

        # Wrong actor, unpayable pay=True, unknown seat, and missing sacrifice selection all roll back
        bad_calls = (
            {"actor": "B", "decisions": {}},
            {"actor": "A", "decisions": {"B": {"pay": True}, "C": {"pay": False, "selected_ref": "c-perm-1"}, "D": {"pay": False}}},
            {"actor": "A", "decisions": {"Z": {"pay": False}}},
            {"actor": "A", "decisions": {"B": {"pay": False}, "C": {"pay": False, "selected_ref": "c-perm-1"}, "D": {"pay": False}}},
            {"actor": "A", "decisions": {"B": {"pay": False, "selected_ref": "c-perm-1"}, "C": {"pay": False, "selected_ref": "c-perm-1"}, "D": {"pay": False}}},
        )
        for kwargs in bad_calls:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_etb_opponent_sacrifice_unless_pay(engine, effect, **kwargs)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Committed resolution replays cleanly via replay(load=True)
        owner.resolve_etb_opponent_sacrifice_unless_pay(
            engine,
            effect,
            actor="A",
            decisions={
                "B": {"pay": False, "selected_ref": "b-perm-1"},
                "C": {"pay": False, "selected_ref": "c-perm-1"},
                "D": {"pay": False},
            },
        )
        self.checkpoint(game)
        self.assertTrue(self.replay(game, load=True))

    def test_e2e_catalog_action_and_privacy_etb_opponent_sacrifice_unless_pay(self) -> None:
        try:
            self.db.lookup("Rishadan Cutpurse")
        except KeyError:
            self.skipTest("Rishadan Cutpurse is not present in compact fixture database")

        game = self.session(80507005)
        engine = game.engine
        self.add(engine, "Island", seat="A", zone="battlefield", ref="a-i1")
        self.add(engine, "Island", seat="A", zone="battlefield", ref="a-i2")
        self.add(engine, "Island", seat="A", zone="battlefield", ref="a-i3")
        cutpurse = self.add(engine, "Rishadan Cutpurse", seat="A", zone="hand", ref="a-cutpurse")
        b_island = self.add(engine, "Island", seat="B", zone="battlefield", ref="b-island-e2e")
        b_bear = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-bear-e2e")
        c_bear = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="c-bear-e2e")
        c_sentinel = self.add(engine, "Sol Ring", seat="C", zone="hand", ref=PRIVATE_SENTINEL_REF)
        c_sentinel.known_to = ["C"]
        # Seat D intentionally controls 0 permanents (auto-advanced).
        self.prepare(game, actor="A")
        self.priority(game, "A")

        # Real catalog cast action from packet()["decision"]["ctx"]["legal"]["actions"] -> game.act(...)
        pkt_a = game.packet("pilot:A", full=True)["decision"]
        cast_act = next(
            act for act in pkt_a["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{cutpurse.ref}"
        )
        cast_res = game.act("pilot:A", {"action_id": cast_act["id"], "card": cast_act["card"], "auto_pay": True})
        self.assertTrue(cast_res.ok, cast_res)

        for _ in range(20):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(res.ok, res)

        # B is first opponent in APNAP order (A active -> B, C, D) and has unfloated Island -> payable=True.
        dec_b = game.state.pending_decision
        self.assertIsNotNone(dec_b)
        self.assertEqual(dec_b.kind, "semantic.choice")
        self.assertEqual(tuple(dec_b.actors), ("B",))
        pkt_b = game.packet("pilot:B", full=True)
        self.assertTrue(pkt_b["decision"]["ctx"]["payable"])
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(pkt_b))
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:D", full=True)))
        self.assertIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:C", full=True)))

        # B pays {1} via unfloated Island by omitting sacrifice (objects=[]).
        pay_res = game.act("pilot:B", {"action": "choose", "objects": []})
        self.assertTrue(pay_res.ok, pay_res)

        # C has no mana and controls c-bear-e2e -> payable=False.
        dec_c = game.state.pending_decision
        self.assertIsNotNone(dec_c)
        self.assertEqual(dec_c.kind, "semantic.choice")
        self.assertEqual(tuple(dec_c.actors), ("C",))
        pkt_c = game.packet("pilot:C", full=True)
        self.assertFalse(pkt_c["decision"]["ctx"]["payable"])

        # Negative rollback hash check on rejected illegal choices (wrong actor / empty / sentinel).
        before_hash = authoritative_state_hash(game.state)
        for bad_seat, bad_payload in (
            ("A", {"action": "choose", "objects": ["c-bear-e2e"]}),
            ("C", {"action": "choose", "objects": []}),
            ("C", {"action": "choose", "objects": [PRIVATE_SENTINEL_REF]}),
        ):
            with self.subTest(bad_seat=bad_seat, bad_payload=bad_payload):
                rejected = game.act(f"pilot:{bad_seat}", bad_payload)
                self.assertFalse(rejected.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # C chooses c-bear-e2e; D (0 permanents) auto-advances and effect commits atomically.
        sac_res = game.act("pilot:C", {"action": "choose", "objects": ["c-bear-e2e"]})
        self.assertTrue(sac_res.ok, sac_res)
        self.assertTrue(game.state.cards[b_island.object_id].tapped)
        self.assertEqual(game.state.cards[b_bear.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[c_bear.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[c_sentinel.object_id].known_to, ["C"])
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(PRIVATE_SENTINEL_REF, json.dumps(game.packet("pilot:D", full=True)))

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)


if __name__ == "__main__":
    unittest.main()
