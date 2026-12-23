import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.unpaid_creature_entry import CAPABILITY, GROUP_FIELD, condition, condition_actual
from scripts.build_test_database import build_fixture_database


SOURCE = "Satoru, the Infiltrator"


class UnpaidCreatureEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "unpaid-creature-entries.sqlite3"
        fixtures = (
            "bound-effect-program-cards", "unpaid-creature-entry-group-cards",
            "plural-reanimation-cards", "activation-public-state-cards", "turn-cast-grant-cards",
        )
        build_fixture_database([ROOT / f"tests/fixtures/{name}.json" for name in fixtures], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Unpaid creature entries", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_actual_paid_and_zero_cast_tokens_and_simultaneous_returns_use_one_draw_and_replay(self):
        game = self.session(603427)
        source = self.add(game.engine, SOURCE, zone="hand")
        free = self.add(game.engine, "Ornithopter", zone="hand", ref="zero-mana-thopter")
        paid = self.add(game.engine, "Grizzly Bears", zone="hand")
        token_spell = self.add(game.engine, "Raise the Alarm", zone="hand")
        return_spell = self.add(game.engine, "Proclamation of Rebirth", zone="hand")
        returned_thopter = self.add(game.engine, "Ornithopter", zone="graveyard", ref="returned-thopter")
        returned_myr = self.add(game.engine, "Memnite", zone="graveyard")
        for card in (source, free, paid, token_spell, return_spell):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"U":1, "B":1, "C":4, "W":2, "G":1})
        for card, targets in ((source, ()), (paid, ()), (token_spell, ())):
            self.cast(game, "A", card, targets)
            self.resolve_top(game)
            self.assertFalse(game.state.stack)
        self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))

        self.cast(game, "A", free)
        self.resolve_top(game)
        (pending,) = game.state.stack
        self.assertEqual(source.object_id, pending.source_object_id)
        self.assertEqual(0, pending.context[GROUP_FIELD][0]["mana"])
        self.assertTrue(pending.context[GROUP_FIELD][0]["cast"])
        hand = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(hand+1, len(game.state.players["A"].zones["hand"]))

        self.cast(game, "A", return_spell, [returned_thopter.ref, returned_myr.ref])
        self.resolve_top(game)
        self.assertEqual({"battlefield"}, {game.state.cards[card.object_id].zone
                                         for card in (returned_thopter, returned_myr)})
        (pending,) = game.state.stack
        self.assertEqual(source.object_id, pending.source_object_id)
        self.assertEqual({game.state.cards[card.object_id].logical_object_id for card in (returned_thopter, returned_myr)},
                         {member["identity"] for member in pending.context[GROUP_FIELD]})
        self.assertTrue(all(not member["cast"] for member in pending.context[GROUP_FIELD]))
        hand = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        drawn = game.state.cards[game.state.players["A"].zones["hand"][-1]]
        self.assertNotIn(drawn.ref, json.dumps(game.packet("pilot:B", full=True)["state"]))
        self.replay(game, load=True)

    def test_group_rejects_one_paid_arrival_and_ignores_other_controllers_and_tokens(self):
        def member(identity, *, controller="A", token=False, cast=False, mana=None):
            return {"identity":identity, "controller":controller, "creature":True,
                    "token":token, "cast":cast, "mana":mana}
        source = SimpleNamespace(controller="A", logical_object_id="source@2")
        free = member("free@1", cast=True, mana=0)
        paid = member("paid@1", cast=True, mana=1)
        context = {"card_object_identity":"free@1", GROUP_FIELD:[free, paid]}
        self.assertFalse(condition_actual(condition(), context, source))
        context[GROUP_FIELD] = [free, member("foreign@1", controller="B", cast=True, mana=2), member("token@1", token=True)]
        self.assertTrue(condition_actual(condition(), context, source))
        self.assertFalse(condition_actual(condition(), {**context,"card_object_identity":"token@1"}, source))
        context[GROUP_FIELD] = [free, member("unknown@1", cast=True)]
        self.assertFalse(condition_actual(condition(), context, source))

    def test_complete_original_binds_the_exact_group_and_rejects_scope_changes(self):
        record = self.db.lookup(SOURCE, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for face in ir.faces for node in face.nodes if CAPABILITY in node.capability_dependencies)
        self.assertEqual(condition(), node.event_condition)
        for before,after in (("other nontoken creatures", "other creatures"), ("none of them were cast", "some of them were cast")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before,after))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry,
                                                            capability_profile="commander_review").status)

    def test_omitting_the_exact_entry_group_is_killed(self):
        with patch("quorune.compiler.public_trigger_conditions._unpaid_creature_entry_binding", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_complete_original_binds_the_exact_group_and_rejects_scope_changes()

class GraveyardCreatureCopyTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(UnpaidCreatureEntryTests.setUpClass.__func__)

    def original(self, game, *, zone="battlefield"):
        source = self.add(game.engine, "Twilight Diviner", zone=zone)
        self.assert_closed(game, source)
        return source

    def copy_choice(self, game, chosen, eligible):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(set(eligible), {row["id"] for row in options})
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "choice": chosen}
        rejected = game.act("pilot:B", command)
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choice": "not-an-original-model"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        previous = set(game.state.cards)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        new, = [card for oid, card in game.state.cards.items() if oid not in previous and card.is_token]
        return game, new

    def test_diviner_uses_one_group_filters_ordinary_arrival_and_copies_intrinsic_values(self):
        game = self.session(603429)
        source = self.original(game)
        other_entry = self.add(game.engine, "Grizzly Bears", zone="hand")
        first = self.add(game.engine, "Ornithopter", zone="graveyard", ref="group-thopter")
        model = self.add(game.engine, "Memnite", zone="graveyard", ref="group-memnite")
        later = self.add(game.engine, "Ornithopter", zone="graveyard", ref="same-turn-thopter")
        first_return = self.add(game.engine, "Proclamation of Rebirth", zone="hand", ref="first-return")
        second_return = self.add(game.engine, "Proclamation of Rebirth", zone="hand", ref="second-return")
        boost = self.add(game.engine, "Generic Bound Growth", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "G": 2, "W": 3})

        self.cast(game, "A", other_entry)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.cast(game, "A", first_return, [first.ref, model.ref])
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertFalse(trigger.targets)

        current_model = game.state.cards[model.object_id]
        self.priority(game, "A")
        self.cast(game, "A", boost, [current_model.ref])
        self.resolve_top(game)
        self.assertGreater(game.engine._numeric_stat(model.object_id, "power"), 1)
        game = self.replay(game, load=True)
        models = [game.state.cards[card.object_id].ref for card in (first, model)]
        game, token = self.copy_choice(game, models[1], models)
        self.assertEqual("A", token.controller)
        self.assertEqual("Memnite", token.printed_name)
        self.assertEqual(1, game.engine._numeric_stat(token.object_id, "power"))
        self.assertFalse(token.counters)
        self.assertFalse(token.tapped)
        self.assertNotIn("trample", game.engine._combat_keywords(token))

        self.cast(game, "A", second_return, [later.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_diviner_uses_graveyard_cast_and_excludes_its_own_cast(self):
        game = self.session(603430)
        self.add(game.engine, "Muldrotha, the Gravetide")
        source = self.original(game, zone="graveyard")
        model = self.add(game.engine, "Ornithopter", zone="graveyard", ref="cast-from-graveyard")
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})

        def grave_cast(card, kind):
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = [row for row in actions if row["id"] == "cast:" + card.ref]
            option, = [row for row in action["cost_options"] if f" for {kind}:" in row["label"]]
            result = game.act("pilot:A", {"action_id": action["id"], "cost_option": option["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)

        grave_cast(source, "creature")
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        self.assertEqual("surveil", program.effects[0]["op"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        ordering = ctx["legal_actions"][0]["choice_schema"]
        result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": ordering["legal_refs"], "graveyard": []}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)

        grave_cast(model, "artifact")
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        current = game.state.cards[model.object_id].ref
        game, token = self.copy_choice(game, current, [current])
        self.assertEqual("Ornithopter", token.printed_name)
        self.assertIn("flying", game.engine._combat_keywords(token))
        self.replay(game, load=True)

    def test_diviner_uses_its_next_turn_and_rejects_changed_grammar(self):
        from quorune.rules.unpaid_creature_entry import GRAVEYARD_COPY_CAPABILITY
        record = self.db.lookup("Twilight Diviner", fuzzy=False)
        compiler = lambda row: compile_oracle_card(row, capability_registry=self.registry,
                                                   capability_profile="commander_review")
        exact = compiler(record)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = [node for node in exact.faces[0].nodes if GRAVEYARD_COPY_CAPABILITY in node.capability_dependencies]
        self.assertEqual({"schema_version": 1, "kind": "once_per_turn"}, node.trigger_limit)
        self.assertIsNone(node.target_schema)
        for source, changed in (("other creatures", "creatures"), ("a graveyard", "an exile zone"),
            ("one of them", "target creature"), (" This ability triggers only once each turn.", "")):
            self.assertTrue(compiler(replace(record, oracle_text=record.oracle_text.replace(source, changed))).material_residuals)
        with patch("quorune.compiler.trigger_limit_nodes._graveyard_entry_copy_trigger", return_value=None):
            self.assertTrue(compiler(record).material_residuals)

        game = self.session(603431)
        source = self.original(game)
        first = self.add(game.engine, "Ornithopter", zone="graveyard", ref="earlier-turn-model")
        second = self.add(game.engine, "Memnite", zone="graveyard", ref="new-turn-model")
        self.prepare(game)
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.move_card(first.object_id, "battlefield", semantic_events=True)
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        first_pending = game.state.stack[-1]
        self.assertEqual(source.object_id, first_pending.source_object_id)
        game, _ = self.copy_choice(game, game.state.cards[first.object_id].ref, [game.state.cards[first.object_id].ref])
        earlier_turn = game.state.turn_sequence
        game.engine._begin_turn(game.engine._select_next_turn())
        self.assertGreater(game.state.turn_sequence, earlier_turn)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.engine.move_card(second.object_id, "battlefield", semantic_events=True)
        game.engine._grant_priority(game.state.active_player)
        game.engine.pump()
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        self.checkpoint(game)
        latest = game.state.cards[second.object_id].ref
        game, token = self.copy_choice(game, latest, [latest])
        self.assertEqual("Memnite", token.printed_name)
        self.replay(game, load=True)


    def test_diviner_retains_a_departed_original_copy_model(self):
        game = self.session(603432)
        self.original(game)
        model = self.add(game.engine, "Memnite", zone="graveyard", ref="departing-model")
        returns = self.add(game.engine, "Proclamation of Rebirth", zone="hand")
        removal = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 1})
        self.cast(game, "A", returns, [model.ref])
        self.resolve_top(game)
        original_ref = game.state.cards[model.object_id].ref
        self.until(game, lambda active: active.state.pending_decision.kind == "priority"
                   and "pilot:B" in active.pending_principals())
        self.cast(game, "B", removal, [original_ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        game = self.replay(game, load=True)
        game, token = self.copy_choice(game, original_ref, [original_ref])
        self.assertEqual("Memnite", token.printed_name)
        self.assertEqual(1, game.engine._numeric_stat(token.object_id, "power"))
        self.replay(game, load=True)
