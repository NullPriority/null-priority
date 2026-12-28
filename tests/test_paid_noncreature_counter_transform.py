"""Actual paid spell occurrences and ordered original-source transformation."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.haste import is_summoning_sick, summoning_sickness_prohibits_attack
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.paid_noncreature_counter_transform import (
    CAPABILITY, TREASURE_DEPENDENCIES, paid_cast_transform_runtime_dependencies, recheck_committed_payment,
)
from scripts.compact_ci_dependencies import read_card_fixture
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

FRONT = "The Emperor of Palamecia"
BACK = "The Lord Master of Hell"
CARD = FRONT + " // " + BACK
SCOUT = "Prompto Argentum"
FIXTURES = ROOT / "tests" / "fixtures"


class PaidNoncreatureCounterTransformTests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {"Inspiration", "Goblin Electromancer", "Hardened Scales", "Cloudshift",
                   "Grizzly Bears", "Plains", "Island", "Sol Ring", "Twiddle", "Generic Bound Growth",
                   "Generic Bound Commander", "Generic Bound Plains"}
        pieces = [FIXTURES / "mv-trigger-mana-transform-cards.json"]
        for name in ("bound-effect-program-cards", "increment-cards", "activation-restriction-material-cards",
                     "granted-static-characteristic-cards"):
            document = read_card_fixture(FIXTURES / (name + ".json"))
            cards = [row for row in document["cards"] if row["name"] in support]
            support.difference_update(row["name"] for row in cards)
            if cards:
                piece = folder / (name + ".json")
                piece.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
                pieces.append(piece)
        assert not support, support
        path = folder / "paid-counter-transform.sqlite3"
        build_fixture_database(pieces, path)
        finish_bound_native_database(cls, path, deck_name="Paid counter transform")

    def compile_original(self, registry=None):
        return compile_oracle_card(self.db.lookup(CARD), capability_registry=registry or self.registry,
                                   capability_profile="commander_review")

    def source(self, game, count=0):
        source = self.add(game.engine, CARD)
        source.active_face = FRONT
        source.acquired_control_turn_count = -1
        if count:
            source.counters["+1/+1"] = count
        self.assert_closed(game, source)
        return source

    def activate_mana(self, game, source, color):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": offer["id"], "mana_output": {color: 1}, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, game.state.players["A"].mana_pool[color])

    def test_original_wire_payment_and_transform_authorities_are_closed(self):
        actual = self.compile_original()
        self.assertEqual("exact", actual.status, actual.material_residuals)
        self.assertEqual([2, 1], [len(face.nodes) for face in actual.faces])
        game = self.session(8021440)
        source = self.source(game)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if CAPABILITY in p.capability_dependencies)
        self.assertIn(CAPABILITY, paid_cast_transform_runtime_dependencies(program))
        for changed in (replace(program, effects=tuple(reversed(program.effects))),
                        replace(program, event_condition={"field": "mana_value", "op": "gte", "value": 4}),
                        replace(program, effects=(program.effects[0], {**program.effects[1], "card": "$target.0"}))):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    paid_cast_transform_runtime_dependencies(changed)
        for capability in (CAPABILITY, "counter.producer.fixed_effect", "permanent.transform.face_change"):
            with self.subTest(capability=capability):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                entry = next(row for row in raw["capabilities"] if row["id"] == capability)
                entry.update(status="blocked", blockers=["Scoped original"])
                self.assertNotEqual("exact", self.compile_original(CapabilityRegistry(raw)).status)

    def test_actual_exact_payment_places_then_transforms_and_back_attacks_after_replay(self):
        game = self.session(8021441)
        source = self.source(game, 2)
        spell = self.add(game.engine, "Inspiration", zone="hand")
        untap = self.add(game.engine, "Twiddle", zone="hand")
        self.add(game.engine, "Island")
        for name in ("Sol Ring", "Grizzly Bears", "Plains"):
            self.add(game.engine, name, zone="graveyard")
        hidden = self.add(game.engine, "Generic Bound Growth", zone="hand", seat="C", ref="emperor-private")
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        self.activate_mana(game, source, "U")
        self.cast(game, "A", spell, ["A"])
        trigger, = [item for item in game.state.stack if item.kind == "triggered_ability"]
        self.assertEqual((4, 0), (trigger.context["mana_spent_total"], trigger.context["source_transform_count"]))
        self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[source.object_id]
        self.assertEqual((BACK, 3, 1), (live.active_face, live.counters["+1/+1"], live.transform_count))
        self.assertEqual(source.logical_object_id, live.logical_object_id)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        game = self.replay(game, load=True)
        self.cast(game, "A", untap, [game.state.cards[source.object_id].ref])
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "untap"})
        self.settle(game)
        self.attack(game, [(game.state.cards[source.object_id], "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 37, 37, 37], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_three_paid_mana_and_a_foreign_four_paid_spell_do_not_trigger(self):
        for actor in ("A", "B"):
            with self.subTest(actor=actor):
                game = self.session(8021442 + (actor == "B"))
                source = self.source(game, 2)
                spell = self.add(game.engine, "Inspiration", seat=actor, zone="hand")
                if actor == "A":
                    self.add(game.engine, "Goblin Electromancer")
                    self.prepare(game, mana={"U": 1, "C": 2})
                else:
                    game.state.players[actor].mana_pool.update({"U": 1, "C": 3})
                    self.prepare(game)
                self.checkpoint(game)
                self.cast(game, actor, spell, [actor])
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual(3 if actor == "A" else 4, game.state.stack[-1].context["mana_spent_total"])
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[source.object_id]
                self.assertEqual((FRONT, 2, 0), (live.active_face, live.counters["+1/+1"], live.transform_count))
                self.replay(game, load=True)

    def test_actual_counter_replacement_and_source_departure_use_the_original_incarnation(self):
        for departure in (False, True):
            with self.subTest(departure=departure):
                game = self.session(8021445 + departure)
                source = self.source(game, 1)
                spell = self.add(game.engine, "Inspiration", zone="hand")
                self.add(game.engine, "Hardened Scales")
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 3, "W": 1})
                self.cast_for(game, "A", spell, ["A"], reserve={"W": 1})
                self.assertEqual(1, self.trigger_count(game, source))
                if departure:
                    original_identity = game.state.cards[source.object_id].logical_object_id
                    self.cast(game, "A", blink, [source.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original_identity, game.state.cards[source.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[source.object_id]
                self.assertEqual((FRONT, 0, 0) if departure else (BACK, 3, 1),
                                 (live.active_face or FRONT, live.counters.get("+1/+1", 0), live.transform_count))
                self.replay(game, load=True)

    def test_actual_red_mana_cannot_pay_a_creature_spell(self):
        game = self.session(8021447)
        source = self.source(game)
        creature = self.add(game.engine, "Grizzly Bears", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"G": 1})
        self.activate_mana(game, source, "R")
        self.priority(game, "A")
        self.assertFalse(any(row["id"] == "cast:" + creature.ref
                            for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "cast:" + creature.ref, "pay": "auto"})
        self.replay(game, load=True)

    def test_dropping_the_original_paid_transform_is_killed(self):
        def witness():
            self.assertEqual("exact", self.compile_original().status)
        witness()
        with patch("quorune.compiler.controlled_spell_counter_nodes.paid_noncreature_counter_transform_node", return_value=None):
            with self.assertRaises(AssertionError):
                witness()

    def test_paid_treasure_closes_only_the_exact_source_and_result(self):
        self.use_selected_catalog()
        record = self.db.lookup(SCOUT, fuzzy=False)
        self.assertEqual("e13d7600-0924-42eb-9d65-aa18548624a7", record.oracle_id)
        ruling, = self.db.rulings(record)
        self.assertEqual("Prompto's last ability resolves before the spell that caused it to trigger. "
                         "It resolves even if that spell is countered or otherwise leaves the stack.", ruling.comment)
        text = ("Haste\nSelfie Shot — Whenever you cast a noncreature spell, "
                "if at least four mana was spent to cast it, create a Treasure token.")
        self.assertEqual(text, record.oracle_text)

        def compile_text(oracle):
            return compile_oracle_card(replace(record, oracle_text=oracle), capability_registry=self.registry,
                                       capability_profile="commander_review")

        ir = compile_text(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        haste, trigger = ir.faces[0].nodes
        self.assertEqual(text.splitlines(), [text[n.span.start:n.span.end] for n in (haste, trigger)])
        self.assertTrue(haste.lowerable and trigger.lowerable)
        self.assertEqual(("spell.cast", "battlefield", None),
                         (trigger.event, trigger.active_zone, trigger.target_schema))
        creation, = trigger.effects
        self.assertEqual(("create_token", "$controller", "Treasure Token", 1),
                         (creation["op"], creation["controller"], creation["name"], creation["quantity"]))
        self.assertEqual("Token Artifact — Treasure", creation["characteristics"]["type_line"])
        self.assertEqual("tap_sac_any_color_mana_v1", creation["characteristics"]["activated_ability_profile"])
        for changed in ("four mana|five mana", "a Treasure token|two Treasure tokens",
                        "you cast|an opponent casts", "noncreature spell|creature spell"):
            with self.subTest(change=changed):
                self.assertNotEqual("exact", compile_text(text.replace(*changed.split("|"))).status)
        game = self.session(8021450)
        source = self.add(game.engine, SCOUT)
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast")
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound["blockers"])
        self.assertEqual(TREASURE_DEPENDENCIES, paid_cast_transform_runtime_dependencies(program))
        self.assertTrue(set(TREASURE_DEPENDENCIES).issubset(program.capability_dependencies))
        self.assertNotIn(CAPABILITY, program.capability_dependencies)
        self.assert_shared_capability_required(source.oracle_id, "token.creation.fixed_definition")
        for mutation in (replace(program, effects=({**program.effects[0], "quantity": 2},)),
                         replace(program, event_condition={"field": "mana_value", "op": "gte", "value": 4})):
            with self.assertRaises(ValueError):
                paid_cast_transform_runtime_dependencies(mutation)

    @staticmethod
    def _tokens(game):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]

    def test_cast_scout_attacks_immediately_and_treasure_precedes_paid_spell(self):
        self.use_selected_catalog()
        game = self.session(8021451)
        source = self.add(game.engine, SCOUT, zone="hand")
        bears = self.add(game.engine, "Grizzly Bears", zone="hand")
        spell = self.add(game.engine, "Inspiration", zone="hand")
        hidden = self.add(game.engine, "Sol Ring", zone="hand", seat="C", ref="private-ring")
        scenario.prepare_checkpoint(self, game, source, mana={"R": 1, "G": 1, "U": 1, "C": 5})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.cast(game, "A", bears)
        self.resolve_top(game)
        for card, prohibited in ((source, False), (bears, True)):
            live = game.state.cards[card.object_id]
            self.assertTrue(is_summoning_sick(game.engine, live))
            self.assertEqual(prohibited, summoning_sickness_prohibits_attack(game.engine, live))
        self.cast(game, "A", spell, ["A"])
        original, trigger = game.state.stack
        self.assertEqual((source.object_id, 4, original.ref),
                         (trigger.source_object_id, trigger.context["mana_spent_total"], trigger.context["stack"]))
        self.assertTrue(recheck_committed_payment(trigger.context))
        for invalid in ({"mana_spent_total": 3}, {"mana_spent_total": True}, {"event": "spell.copy"}, {"stack": ""}):
            self.assertFalse(recheck_committed_payment({**trigger.context, **invalid}))
        self.assertFalse(self._tokens(game))
        before = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        token, = self._tokens(game)
        data = game.engine._effective_card_data(token)
        self.assertIs(token.is_token, True)
        self.assertEqual(("A", "A", False, "Treasure Token", "Artifact — Treasure"),
                         (token.controller, token.owner, token.tapped, data["name"], data["type_line"]))
        self.assertFalse(data.get("colors"))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith("activate:" + token.ref + ":")]
        command = {"action_id": offer["id"], "mana_output": {"B": 1}, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, game.state.players["A"].mana_pool["B"])
        self.assertFalse(self._tokens(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.resolve_top(game)
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        self.attack(game, [(game.state.cards[source.object_id], "B")])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        game = self.replay(game, load=True)
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))

    def test_paid_treasure_survives_countering_the_triggering_spell(self):
        self.use_selected_catalog()
        game = self.session(8021452)
        source = self.add(game.engine, SCOUT)
        spell = self.add(game.engine, "Inspiration", zone="hand")
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1, "C": 3})
        self.cast(game, "A", spell, ["A"])
        self.cast(game, "B", counter, [game.state.stack[0].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(self._tokens(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = self._tokens(game)
        self.assertEqual(("A", "Treasure Token"), (token.controller, game.engine._effective_card_data(token)["name"]))
        self.replay(game, load=True)

    def test_paid_treasure_rejects_discount_foreign_cast_creature_and_wrong_zone(self):
        self.use_selected_catalog()
        for index, case in enumerate(("discount", "opponent", "creature", "graveyard")):
            with self.subTest(case=case):
                game = self.session(8021453 + index)
                source = self.add(game.engine, SCOUT, zone="graveyard" if case == "graveyard" else "battlefield")
                actor = "B" if case == "opponent" else "A"
                creature = case == "creature"
                spell = self.add(game.engine, "Air Elemental" if creature else "Inspiration", zone="hand", seat=actor)
                if case == "discount":
                    self.add(game.engine, "Goblin Electromancer")
                expected = 5 if creature else 3 if case == "discount" else 4
                scenario.prepare_checkpoint(self, game, source, actor=actor,
                                            mana={"U": 2 if creature else 1, "C": 2 if case == "discount" else 3})
                self.cast(game, actor, spell, [] if creature else [actor])
                original, = game.state.stack
                self.assertEqual(expected, original.context["mana_spent_total"])
                self.assertEqual(0, self.trigger_count(game, source))
                self.resolve_top(game)
                self.assertFalse(self._tokens(game))
                self.replay(game, load=True)

    def test_five_paid_mana_triggers_once_and_copy_does_not_cast_again(self):
        self.use_selected_catalog()
        game = self.session(8021457)
        source = self.add(game.engine, SCOUT)
        spell = self.add(game.engine, "Tidings", zone="hand")
        copy = self.add(game.engine, "Twincast", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"U": 4, "C": 3})
        self.cast(game, "A", spell)
        original, trigger = game.state.stack
        self.assertEqual(5, trigger.context["mana_spent_total"])
        self.cast(game, "A", copy, [original.ref])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(self._tokens(game))
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self._tokens(game)))
        self.replay(game, load=True)
