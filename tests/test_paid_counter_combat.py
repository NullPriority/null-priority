"""Normal combat priority, repeated X, reflexive target allocation and replay."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.departing_x_reflexive import COUNTER_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

SOURCE = "Numa, Joraga Chieftain"


class PaidCounterCombatTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "paid-counter.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "priority23-cards.json",
                                fixtures / "targeted-opponent-library-top-exile-cards.json"], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paid counters", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                  DeckEntry("Plains", 30)], ["Isamaru, Hound of Konda"])

    def command(self, game, seat, command, *, reject=False):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(not reject, result.ok, result.summary)
        if reject:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def combat(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, SOURCE, zone="hand", ref="paid-source")
        foreign = self.add(game.engine, SOURCE, seat="B", ref="foreign-elf")
        bear = self.add(game.engine, "Grizzly Bears", seat="C", ref="non-elf")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="hidden-return")
        self.add(game.engine, "Island", seat="B", ref="blue-land")
        lands = [self.add(game.engine, "Forest", ref=f"forest-{index}") for index in range(6)]
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.until(game, lambda match: match.state.step == "beginning_combat" and bool(match.state.stack))
        parent, = game.state.stack
        self.assertEqual((source.object_id, "A", []), (parent.source_object_id, parent.controller, parent.targets))
        self.priority(game, "A")
        for land in lands:
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(row for row in actions if row["id"].startswith("activate:" + land.ref + ":"))
            self.command(game, "A", {"action_id": action["id"]})
        self.assertEqual(6, game.state.players["A"].mana_pool["G"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        return game, source, foreign, bear, bounce

    def test_paid_counter_combat_opponent_and_lost_share(self):
        game, source, foreign, bear, bounce = self.combat(931721)
        self.command(game, "A", {"action_id": "choose", "choice": "pay"})
        self.command(game, "A", {"action_id": "choose", "x": 4}, reject=True)
        game = self.replay(game, load=True)
        self.command(game, "A", {"action_id": "choose", "x": 3})
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        for seat, other, shares in (("B", foreign, [1, 2]), ("A", bear, [1, 2]),
                                    ("A", foreign, [3, 0]), ("A", foreign, [1, 1])):
            targets = [source.ref, other.ref]
            self.command(game, seat, {"action_id": "choose", "targets": targets,
                         "choices": {COUNTER_ALLOCATION_FIELD: dict(zip(targets, shares, strict=True))}}, reject=True)
        game = self.replay(game, load=True)
        self.command(game, "A", {"action_id": "choose", "targets": [source.ref, foreign.ref],
                     "choices": {COUNTER_ALLOCATION_FIELD: {source.ref: 1, foreign.ref: 2}}})
        child, = game.state.stack
        self.assertEqual("trigger.reflexive", child.context["event"])
        for seat in "ABCD":
            packet = game.packet("pilot:" + seat, full=True)
            visible, = packet["state"]["stack"]
            self.assertEqual(([source.ref, foreign.ref], [1, 2]), (visible["targets"], visible["counter_shares"]))
            if seat != "B":
                self.assertNotIn(bounce.ref, str(packet["state"]))
        self.cast_for(game, "B", game.state.cards[bounce.object_id], [foreign.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertEqual("hand", game.state.cards[foreign.object_id].zone)
        self.assertEqual(0, game.state.cards[foreign.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_paid_counter_decline_and_zero(self):
        for seed, choice in ((931722, "decline"), (931723, "pay")):
            game, source, *_ = self.combat(seed)
            self.command(game, "A", {"action_id": "choose", "choice": choice})
            if choice == "pay":
                self.command(game, "A", {"action_id": "choose", "x": 0})
                child, = game.state.stack
                self.assertEqual(("trigger.reflexive", []), (child.context["event"], child.targets))
                self.resolve_top(game)
            self.assertFalse(game.state.stack)
            self.assertEqual(6, game.state.players["A"].mana_pool["G"])
            self.assertFalse(game.state.cards[source.object_id].counters)
            self.replay(game, load=True)

    def test_paid_counter_withdrawal_and_wrong_text(self):
        card = self.db.lookup(SOURCE, fuzzy=False)
        profile = "commander_review"
        bound, semantics = register_card(self.db, self.registry, SOURCE)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        parent, = (row for row in semantics.programs_for_oracle(card.oracle_id) if row.event == "step.begin")
        self.assertIsNone(parent.target_schema)
        self.assertIn(COUNTER_CAPABILITY, parent.capability_dependencies)
        deps = tuple(value for value in parent.capability_dependencies if value != COUNTER_CAPABILITY)
        mutant = replace(parent, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        denied = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile=profile)
        self.assertIn("capability:undeclared_runtime_dependency:" + COUNTER_CAPABILITY, denied["blockers"])
        for old, new in (("{X}{X}", "{X}"), ("target Elves", "target Elves you control")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", ir.status)

    def test_paid_counter_single_x_mutation(self):
        from test_paid_counter_payment import PaidCounterPaymentTests

        with patch("_quorune_rules_native.native_paid_counter_price", side_effect=lambda x: x):
            self.assert_mutation_detected(PaidCounterPaymentTests(
                "test_payment_and_partial_resolution_reach_counter_intent"))
