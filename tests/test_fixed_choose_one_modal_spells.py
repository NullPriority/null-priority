from __future__ import annotations

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import copy
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, reset_rules_fixture_session
from common import keep_all, make_session, pass_current, load_fixture_decks
from common import assert_fixture_replays
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.carddb import CardDatabase
from quorune.compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_CAPABILITY,
    FIXED_CHOOSE_ONE_MODAL_MECHANIC,
    fixed_choose_one_modal_spell_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from fixture_db_support import build_fixture_card_database, write_fixture_card_subset
from native_database_fixture import native_database_teardown
from engine_advance_support import reset_session_checkpoint_and_logs, start_precombat_main
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


REAL_MODAL_CARDS = {
    "Abrade": (
        "Choose one —\n"
        "• Abrade deals 3 damage to target creature.\n"
        "• Destroy target artifact."
    ),
    "Light of Hope": (
        "Choose one —\n"
        "• You gain 4 life.\n"
        "• Destroy target enchantment.\n"
        "• Put a +1/+1 counter on target creature."
    ),
    "Cleansing Nova": (
        "Choose one —\n"
        "• Destroy all creatures.\n"
        "• Destroy all artifacts and enchantments."
    ),
    "Grixis Charm": (
        "Choose one —\n"
        "• Return target permanent to its owner's hand.\n"
        "• Target creature gets -4/-4 until end of turn.\n"
        "• Creatures you control get +2/+0 until end of turn."
    ),
    "School Daze": (
        "Choose one —\n"
        "• Do Homework — Draw three cards.\n"
        "• Fight Crime — Counter target spell. Draw a card."
    ),
    "Megaton's Fate": (
        "Choose one —\n"
        "• Disarm — Destroy target artifact. Create four Treasure tokens.\n"
        "• Detonate — Megaton's Fate deals 8 damage to each creature. "
        "Each player gets four rad counters."
    ),
    "Unforgiving Aim": (
        "Choose one —\n"
        "• Destroy target creature with flying.\n"
        "• Destroy target enchantment.\n"
        "• Create a 2/2 black and green Elf creature token."
    ),
    "You See a Pair of Goblins": (
        "Choose one —\n"
        "• Charge Them — Creatures you control get +2/+0 until end of turn.\n"
        "• Befriend Them — Create two 1/1 red Goblin creature tokens."
    ),
}


def fatehold_record():
    return minimal_card_record(
        oracle_id="313aee0e-4090-4589-b323-a4edbda21c68", name="Fatehold Charm",
        mana_cost="{W}{U}", mana_value=2.0, colors=("U", "W"), color_identity=("U", "W"),
        type_line="Instant", keywords=("Empower Jace",),
        oracle_text=("Choose one —\n• Draw a card. Empower Jace 2.\n"
                     "• Return target spell or creature to its owner's hand.\n"
                     "• Creatures you control get +1/+2 until end of turn."),
    )


def focused_card_database(directory: str) -> CardDatabase:
    fixtures = ROOT / "tests" / "fixtures"
    return build_fixture_card_database(directory, "fixed-choose-one-modal.sqlite3", (
        "scryfall-exact-lists.json", "fixed-choose-one-modal-cards.json",
        write_fixture_card_subset(fixtures, directory, "shared-card-records.json",
                                  {"Doubling Season", "Twincast"}, by_sorted_key=True),
        write_fixture_card_subset(fixtures, directory, "pinned-ci-backfill-part-01-cards.json", {"Fatehold Charm"}),
        write_fixture_card_subset(fixtures, directory, "ability-source-counter-cards.json", {"Supreme Verdict"}),
        write_fixture_card_subset(fixtures, directory, "bound-effect-program-cards.json",
                                  {"Generic Bound Commander", "Generic Bound Plains", "Grizzly Bears"}),
    ))


class FixedChooseOneModalCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def compile(self, name: str, oracle_text: str, *, type_line: str = "Instant"):
        return compile_oracle_card(
            minimal_card_record(
                oracle_id="00000000-0000-4000-8000-000000000700",
                name=name,
                mana_cost="{1}{R}",
                mana_value=2.0,
                oracle_text=oracle_text,
                type_line=type_line,
                colors=("R",),
                color_identity=("R",),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fatehold_closed_modal_and_children(self):
        from quorune.rules.token_creation_reflexive import (
            DRAW_EMPOWER_MODAL_CAPABILITY, EMPOWER_JACE_CAPABILITY, empower_jace_instruction,
        )

        card = fatehold_record()
        result = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        face, = result.faces
        parent, surveil, draw = face.nodes
        self.assertEqual(("spell_ability", "stack", "resolve"), (parent.kind, parent.active_zone, parent.event))
        self.assertFalse(parent.effects)
        self.assertEqual(card.oracle_text, card.oracle_text[parent.span.start:parent.span.end])
        self.assertTrue({EMPOWER_JACE_CAPABILITY, DRAW_EMPOWER_MODAL_CAPABILITY,
                         "choice.modal.fixed_nonrepeating", "zone.move.stack_spell_owner_hand",
                         "token.creation.typed_ability_definition", "zone.draw.library_to_hand",
                         "library.surveil.fixed_controller", "counter.placement.quantity_replacement"}
                        <= set(parent.capability_closure))
        schema = parent.target_schema
        self.assertEqual([1, 1, 1], [schema[k] for k in ("min_modes", "max_modes", "mode_count")])
        self.assertEqual(["mode_1", "mode_2", "mode_3"], list(schema["modes"]))
        first, second, third = schema["modes"].values()
        self.assertEqual([0, 1, 0], [len(branch["groups"]) for branch in (first, second, third)])
        self.assertEqual("spell_or_battlefield_creature", second["groups"][0]["predicate"])
        self.assertEqual((1, 2), tuple(third["effects"][0][key] for key in ("power", "toughness")))
        private, empower = first["effects"]
        self.assertEqual({"op": "draw", "count": 1, "player": "$controller", "private": True}, private)
        instruction = empower_jace_instruction(empower)
        self.assertEqual(2, instruction.amount)
        self.assertEqual({card.oracle_id + ":" + spec.ability_id for spec in instruction.abilities},
                         {spec.semantic_key for spec in instruction.abilities})
        for node, price, operation in ((surveil, -1, "surveil"), (draw, -3, "draw")):
            self.assertEqual(("granted_activated_ability", "activate", 2), (node.kind, node.event, node.span.line))
            self.assertEqual(price, node.cost["loyalty_delta"])
            self.assertEqual(operation, node.effects[0]["op"])
            self.assertEqual(1, node.effects[0]["count"])

    def test_fatehold_malformed_and_withdrawn_dependencies(self):
        card = fatehold_record()
        options = dict(capability_registry=self.capabilities, capability_profile="commander_review")
        header, draw, bounce, pump = card.oracle_text.splitlines()
        for text in (card.oracle_text + " Scry 1.", card.oracle_text.replace("Jace 2", "Jace 3"),
                     "\n".join((header, bounce, draw, pump)), card.oracle_text.replace("Draw a card. ", ""),
                     card.oracle_text.replace("+1/+2", "+2/+1"), card.oracle_text.replace("one", "two")):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=text), **options).status)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=None).status)
        with patch("quorune.compiler.modal_token_branches.empower_jace_children", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
        self.assertEqual("exact", self.compile("Grixis Charm", REAL_MODAL_CARDS["Grixis Charm"]).status)

    def test_actual_fixed_choose_one_corpus_is_capability_closed(self):
        for name, oracle_text in REAL_MODAL_CARDS.items():
            with self.subTest(name=name):
                ir = self.compile(name, oracle_text)
                self.assertEqual("exact", ir.status)
                self.assertEqual(1, len(ir.faces[0].nodes))
                node = ir.faces[0].nodes[0]
                self.assertTrue(
                    str(node.template_id).startswith(
                        "fixed-choose-one-modal-"
                    )
                )
                self.assertEqual((), node.effects)
                self.assertEqual(
                    FIXED_CHOOSE_ONE_MODAL_MECHANIC,
                    node.mechanics[0],
                )
                self.assertIn(
                    FIXED_CHOOSE_ONE_MODAL_CAPABILITY,
                    node.capability_dependencies,
                )
                self.assertEqual(
                    oracle_text,
                    oracle_text[node.span.start : node.span.end],
                )
                modes = node.target_schema["modes"]
                self.assertIn(len(modes), {2, 3})
                self.assertTrue(
                    all(
                        definition["effects"]
                        and definition["mechanics"]
                        for definition in modes.values()
                    )
                )

    def test_unsupported_modal_grammars_remain_material_residuals(self):
        cases = (
            (
                "Choose one —\n"
                "• Destroy target artifact.\n"
                "• Search your library for a card."
            ),
            (
                "Choose one —\n"
                "• Destroy target artifact.\n"
                "This sentence is not a mode."
            ),
            (
                "Spree\n"
                "+ {1} — Destroy target artifact.\n"
                "+ {X} — You gain 4 life."
            ),
        )
        for oracle_text in cases:
            with self.subTest(oracle_text=oracle_text):
                ir = self.compile("Unsupported Modal", oracle_text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(
                    any(
                        str(node.template_id).startswith(
                            "fixed-choose-one-modal-"
                        )
                        for node in ir.faces[0].nodes
                    )
                )

    def test_modal_parser_and_capability_shape_fail_closed(self):
        ir = self.compile("Abrade", REAL_MODAL_CARDS["Abrade"])
        node = ir.faces[0].nodes[0]
        schema = copy.deepcopy(node.target_schema)
        mechanics = node.mechanics
        expected = set(node.capability_dependencies)
        self.assertIn(FIXED_CHOOSE_ONE_MODAL_CAPABILITY, expected)

        malformed = []
        value = copy.deepcopy(schema)
        value["mode_count"] = 2
        malformed.append((value, mechanics))
        value = copy.deepcopy(schema)
        value["modes"].pop("mode_2")
        malformed.append((value, mechanics))
        value = copy.deepcopy(schema)
        value["modes"]["destroy"] = value["modes"].pop("mode_2")
        malformed.append((value, mechanics))
        value = copy.deepcopy(schema)
        value["modes"]["mode_1"]["effects"] = []
        malformed.append((value, mechanics))
        value = copy.deepcopy(schema)
        value["modes"]["mode_1"]["mechanics"] = []
        malformed.append((value, mechanics))
        value = copy.deepcopy(schema)
        value["modes"]["mode_2"]["open_grammar"] = True
        malformed.append((value, mechanics))
        malformed.append((schema, (*mechanics, "unrepresented-mechanic")))
        malformed.append((schema, (*mechanics, mechanics[-1])))

        for target_schema, mechanic_ids in malformed:
            with self.subTest(target_schema=target_schema, mutation=(
                    "schema" if target_schema is not schema else
                    "extra_mechanic" if mechanic_ids[-1] == "unrepresented-mechanic" else "duplicate_mechanic")):
                self.assertEqual(
                    (),
                    capability_dependencies_for_node(
                        effects=(),
                        target_schema=target_schema,
                        mechanic_ids=mechanic_ids,
                    ),
                )

    def test_modal_compiler_mutation_is_killed(self):
        def assert_exact() -> None:
            ir = self.compile("Abrade", REAL_MODAL_CARDS["Abrade"])
            self.assertEqual("exact", ir.status)
            self.assertTrue(
                str(ir.faces[0].nodes[0].template_id).startswith(
                    "fixed-choose-one-modal-"
                )
            )

        assert_exact()
        with patch(
            "quorune.compiler.whole_modal_templates.fixed_choose_one_modal_spell_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class FixedChooseOneModalRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixed modal", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    tearDownClass = native_database_teardown()

    def session_with_modal_spell(self, *, seed: int):
        mishra = copy.deepcopy(self.mishra)
        next(
            entry
            for entry in mishra.entries
            if entry.board == "mainboard" and entry.name == "Abrade"
        ).name = "Ready to Rumble"
        session = make_session(
            self.db,
            mishra,
            copy.deepcopy(self.zimone),
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def card(engine, *, owner: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    @staticmethod
    def prepare_main(session, source):
        engine = session.engine
        engine.move_card(source.object_id, "hand", controller="A", log=False)
        start_precombat_main(engine)
        engine.state.players["A"].mana_pool.update({"C": 4, "R": 1})
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

    @staticmethod
    def cast_action(session, source):
        return next(
            action
            for action in session.packet("pilot:A", full=True)["decision"]["ctx"][
                "legal"
            ]["actions"]
            if action["id"] == f"cast:{source.ref}"
        )

    @staticmethod
    def pass_stack(session):
        while session.state.stack:
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Stack resolution stopped without priority")
            pass_current(session)

    def assert_replays(self, session, label: str):
        assert_fixture_replays(self, session, self.db, label)

    def _charm(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Fatehold Charm", zone="hand")
        self.assert_closed(game, spell)
        self.assertEqual(fatehold_record().oracle_text, self.db.by_oracle_id(spell.oracle_id).oracle_text)
        return game, spell

    def _announce(self, game, source, mode, *targets):
        self.priority(game, "A")
        command = {"action_id": self.cast_action(game, source)["id"], "pay": "auto",
                   "modes": [mode], "targets": list(targets)}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual([mode], game.state.stack[-1].modes)
        return command

    def _private_draw(self, game, top, actor="A"):
        self.assertIn(top, game.state.players[actor].zones["hand"])
        for seat in (*"ABCD", "spectator"):
            if seat == actor:
                continue
            packet = json.dumps(game.packet("spectator" if seat == "spectator" else "pilot:" + seat, full=True))
            self.assertNotIn(json.dumps(top), packet)
            self.assertNotIn(json.dumps(game.state.cards[top].ref), packet)

    def test_fatehold_cast_offers_and_payment(self):
        game, source = self._charm(814101)
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        schema = self.cast_action(game, source)["target_schema"]
        self.assertEqual(["mode_1", "mode_3"], schema["legal_modes"])
        self.assertNotIn("mode_2", schema["mode_schemas"])
        before = len(game.state.players["A"].zones["library"])
        self._announce(game, source, "mode_3")
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, len(game.state.players["A"].zones["library"]))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game)

    def test_fatehold_reject_bad_choices(self):
        game, source = self._charm(814102)
        body = self.add(game.engine, "Grizzly Bears", seat="B")
        land = self.add(game.engine, "Generic Bound Plains")
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        offer = self.cast_action(game, source)
        schema = offer["target_schema"]
        self.assertEqual(["mode_1", "mode_2", "mode_3"], schema["legal_modes"])
        self.assertEqual([body.ref], schema["mode_schemas"]["mode_2"]["groups"][0]["legal_refs"])
        for modes, targets in (([], []), (["mode_2"], []), (["mode_1"], [body.ref]),
                               (["mode_3"], [body.ref]), (["mode_2"], [body.ref, body.ref]),
                               (["mode_2"], [source.ref]), (["mode_2"], [land.ref]),
                               (["mode_4"], []), (["mode_1", "mode_3"], []), (["mode_2", "mode_2"], [body.ref])):
            with self.subTest(modes=modes, targets=targets):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                    {"action_id": offer["id"], "modes": modes, "targets": targets, "pay": "auto"})
        self.assertEqual(2, sum(game.state.players["A"].mana_pool.values()))

    def test_fatehold_authority_and_privacy(self):
        game, source = self._charm(814103)
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        action = self.cast_action(game, source)
        cmd = {"action_id": action["id"], "modes": ["mode_1"], "pay": "auto"}
        for other in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(source.ref, json.dumps(game.packet(other, full=True)))
            assert_rejected_action_preserves_state_hash(self, game, other, cmd)
        self._announce(game, source, "mode_1")
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", cmd)
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_fatehold_draw_order_and_privacy(self):
        from quorune.engine import CommanderEngine

        game, source = self._charm(814104)
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        self._announce(game, source, "mode_1")
        zones = game.state.players["A"].zones
        before = tuple(zones["library"])
        create = CommanderEngine.create_token
        observed = []

        def inspect(host, *args, **kwargs):
            observed.append(tuple(host.state.players["A"].zones["hand"]))
            return create(host, *args, **kwargs)

        with patch.object(CommanderEngine, "create_token", inspect):
            self.assertIsNone(self.resolve(game))
        hands, = observed
        self.assertIn(before[-1], hands)
        self.assertEqual(before[:-1], tuple(game.state.players["A"].zones["library"]))
        self._private_draw(game, before[-1])
        self.replay(game)

    def test_fatehold_replaced_draw_and_resumption(self):
        game, source = self._charm(814105)
        dredge = self.add(game.engine, "Life from the Loam", zone="graveyard")
        self.add(game.engine, "Doubling Season")
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        before = tuple(game.state.players["A"].zones["library"])
        self._announce(game, source, "mode_1")
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": dredge.ref})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        first, second = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertNotEqual(first["id"], second["id"])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [first["id"]]})
        self.assertFalse(game.state.stack)
        self.assertEqual(before[:-3], tuple(game.state.players["A"].zones["library"]))
        self.assertIn(dredge.object_id, game.state.players["A"].zones["hand"])
        self.assertTrue(set(before[-3:]) <= set(game.state.players["A"].zones["graveyard"]))
        self.replay(game)

    def test_fatehold_copied_mode(self):
        game, source = self._charm(814106)
        twin = self.add(game.engine, "Twincast", seat="B", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="C")
        second = self.add(game.engine, "Grizzly Bears", seat="D", ref="new-bear")
        self.prepare(game, mana={"W": 1, "U": 1})
        game.state.players["B"].mana_pool.update(U=2)
        self.checkpoint(game)
        self._announce(game, source, "mode_2", first.ref)
        self.cast_for(game, "B", twin, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "targets": [second.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {**command, "targets": ["A"]})
        scenario.accepted_action(self, game.act, "pilot:B", command)
        copied = game.state.stack[-1]
        self.assertEqual(("spell_copy", ["mode_2"], [second.ref]), (copied.kind, copied.modes, copied.targets))
        self.resolve_top(game)
        self.assertIn(second.object_id, game.state.players["D"].zones["hand"])
        self.assertEqual([first.ref], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))
        self.assertIn(first.object_id, game.state.players["C"].zones["hand"])
        self.replay(game)

    def test_fatehold_return_stack_and_permanent_to_owner(self):
        for stack in (False, True):
            with self.subTest(stack=stack):
                game, source = self._charm(814107 + stack)
                borrowed = self.add(game.engine, "Grizzly Bears", seat="D")
                game.engine.change_control(borrowed.object_id, "B", reason="Borrow before targeting")
                verdict = self.add(game.engine, "Supreme Verdict", seat="B", zone="hand")
                self.prepare(game, active="B", actor="B", mana={"C": 1, "W": 2, "U": 1})
                game.state.players["A"].mana_pool.update(W=1, U=1)
                self.checkpoint(game)
                if stack:
                    self.cast_for(game, "B", verdict)
                self._announce(game, source, "mode_2", game.state.stack[-1].ref if stack else borrowed.ref)
                self.assertIsNone(self.resolve(game))
                target = verdict if stack else borrowed
                self.assertIn(target.object_id, game.state.players[target.owner].zones["hand"])
                self.assertEqual("battlefield" if stack else "hand", game.state.cards[borrowed.object_id].zone)
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                self.replay(game)

    def test_fatehold_copies_and_tokens(self):
        game, source = self._charm(814109)
        token = PerplexingTestNativeTests.fixture_token(self, game, "D")
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        self._announce(game, source, "mode_2", token.ref)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(event.code == "state.objects_ceased" and token.object_id in event.changed_objects
                            for event in game.state.events))
        self.assertNotIn(token.object_id, game.state.players["D"].zones["hand"])
        self.replay(game)

        game, source = self._charm(814110)
        original = self.add(game.engine, "Fatehold Charm", zone="hand", seat="B", ref="other-charm")
        twin = self.add(game.engine, "Twincast", seat="C", zone="hand")
        self.prepare(game, mana={"W": 1, "U": 1})
        game.state.players["B"].mana_pool.update(W=1, U=1)
        game.state.players["C"].mana_pool.update(U=2)
        self.checkpoint(game)
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": self.action(game, "B", original)["id"], "modes": ["mode_3"], "pay": "auto"})
        self.cast_for(game, "C", twin, [game.state.stack[-1].ref])
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual("spell_copy", copied.kind)
        hand = tuple(game.state.players["C"].zones["hand"])
        self._announce(game, source, "mode_2", copied.ref)
        self.resolve_top(game)
        self.assertEqual(hand, tuple(game.state.players["C"].zones["hand"]))
        self.assertEqual([["mode_3"]], [item.modes for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_fatehold_illegal_or_stale_target(self):
        for reenter in (False, True):
            game, source = self._charm(814111 + reenter)
            bear = self.add(game.engine, "Grizzly Bears", seat="C")
            scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
            self._announce(game, source, "mode_2", bear.ref)
            before = tuple(game.state.players["A"].zones["library"])
            old = bear.logical_object_id
            game.engine.move_card(bear.object_id, "exile", controller="C")
            if reenter:
                game.engine.move_card(bear.object_id, "battlefield", controller="C")
                self.assertNotEqual(old, game.state.cards[bear.object_id].logical_object_id)
            self.checkpoint(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield" if reenter else "exile", game.state.cards[bear.object_id].zone)
            self.assertEqual(before, tuple(game.state.players["A"].zones["library"]))
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            self.replay(game)

    @staticmethod
    def _stats(game, body):
        return tuple(game.engine._numeric_stat(body.object_id, stat) for stat in ("power", "toughness"))

    def test_fatehold_lock_creatures_at_resolution(self):
        game, source = self._charm(814113)
        gained = self.add(game.engine, "Grizzly Bears", seat="B")
        excluded = self.add(game.engine, "Grizzly Bears", seat="D", ref="opponent")
        body = self.add(game.engine, "Grizzly Bears", ref="blink")
        token = PerplexingTestNativeTests.fixture_token(self, game, "A")
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        self._announce(game, source, "mode_3")
        game.engine.change_control(gained.object_id, "A", reason="Before resolution")
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        for creature in (gained, body, token):
            self.assertEqual((3, 4), self._stats(game, creature))
        self.assertEqual((2, 2), self._stats(game, excluded))
        self.replay(game)
        game.engine.change_control(gained.object_id, "D", reason="After resolution")
        late = self.add(game.engine, "Grizzly Bears", ref="late")
        game.engine.move_card(body.object_id, "exile", controller="A")
        game.engine.move_card(body.object_id, "battlefield", controller="A")
        self.assertEqual((3, 4), self._stats(game, gained))
        self.assertEqual((2, 2), self._stats(game, late))
        self.assertEqual((2, 2), self._stats(game, body))

    def test_fatehold_layer_and_cleanup(self):
        game, source = self._charm(814114)
        body = self.add(game.engine, "Grizzly Bears")
        body.counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        self._announce(game, source, "mode_3")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 5), self._stats(game, body))
        self.until(game, lambda session: session.state.active_player == "B")
        self.assertEqual((3, 3), self._stats(game, body))
        self.replay(game)

    def test_fatehold_rollback_and_replay(self):
        from quorune.engine import CommanderEngine
        from quorune.errors import GameRuleError

        game, source = self._charm(814115)
        self.add(game.engine, "Doubling Season")
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "U": 1})
        self._announce(game, source, "mode_1")
        top = game.state.players["A"].zones["library"][-1]
        create = CommanderEngine.create_token
        created = []

        def fail(host, *args, **kwargs):
            created.extend(create(host, *args, **kwargs))
            raise GameRuleError("Interrupt after the private draw and token creation")

        with patch.object(CommanderEngine, "create_token", fail):
            for _ in range(8):
                actor = game.pending_principals()[0]
                before = authoritative_state_hash(game.state)
                if not game.act(actor, {"action_id": "pass"}).ok:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    break
            else:
                self.fail("Creation did not reach rollback boundary")
        self.assertEqual(2, len(created))
        self.assertEqual(top, game.state.players["A"].zones["library"][-1])
        scenario.accepted_action(self, game.act, actor, {"action_id": "pass"})
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self._private_draw(game, top)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual(2, len(offered))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [offered[0]["id"]]})
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_fatehold_source_and_dependency_controls(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import FrozenMap, thaw_value
        from quorune.rules.token_creation_reflexive import (
            DRAW_EMPOWER_MODAL_CAPABILITY, EMPOWER_JACE_CAPABILITY,
            is_closed_empower_jace_program, validate_empower_jace_children,
        )
        from test_controller_creature_keyword_absence import register_card

        report, registry = register_card(self.db, self.registry, "Fatehold Charm")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = registry.programs_for_oracle(fatehold_record().oracle_id)
        outer, = [program for program in programs if program.event == "resolve"]
        self.assertTrue(is_closed_empower_jace_program(outer))
        self.assert_requires_capability(outer.oracle_id, DRAW_EMPOWER_MODAL_CAPABILITY)
        validate_empower_jace_children(outer, registry.get)
        with self.assertRaises(ValueError):
            validate_empower_jace_children(outer, lambda key: None)
        with self.assertRaises(ValueError):
            validate_empower_jace_children(outer, lambda key: replace(registry.get(key), oracle_id="foreign"))
        for removed in (EMPOWER_JACE_CAPABILITY, DRAW_EMPOWER_MODAL_CAPABILITY,
                        "zone.move.stack_spell_owner_hand", "library.surveil.fixed_controller"):
            with self.subTest(removed=removed):
                deps = tuple(cap for cap in outer.capability_dependencies if cap != removed)
                changed = replace(outer, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(is_closed_empower_jace_program(changed))
                self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                               profile="commander_review")["strict"])
        for mutation in ("swap", "missing", "quantity", "order", "draw", "power", "modes"):
            schema = thaw_value(FrozenMap(outer.target_schema))
            first, second, third = schema["modes"].values()
            effects = first["effects"]
            token = effects[1]["empower_jace"]
            slots = token["characteristics"]["ability_fragments"]
            if mutation == "swap":
                slots.reverse()
            elif mutation == "missing":
                slots.pop()
            elif mutation == "quantity":
                token.update(schema_version=2, amount=3)
            elif mutation == "order":
                effects.reverse()
            elif mutation == "draw":
                effects[0]["private"] = False
            elif mutation == "power":
                third["effects"][0]["power"] = 2
            else:
                schema["modes"].update(mode_1=third, mode_3=first)
            self.assertFalse(is_closed_empower_jace_program(replace(outer, target_schema=schema)), mutation)

    def test_unavailable_branch_is_excluded_before_payment(self):
        session = self.session_with_modal_spell(seed=811703)
        engine = session.engine
        source = self.card(engine, owner="A", name="Ready to Rumble")
        artifact = self.card(engine, owner="B", name="Sol Ring")
        engine.move_card(artifact.object_id, "battlefield", controller="B", log=False)
        self.prepare_main(session, source)
        action = self.cast_action(session, source)
        self.assertEqual(["mode_2"], action["target_schema"]["legal_modes"])
        self.assertNotIn("mode_1", action["target_schema"]["mode_schemas"])
        command = {"action_id": action["id"], "modes": ["mode_2"], "targets": [artifact.ref],
                   "pay": "manual", "payment": {"C": 4, "R": 1}}
        before = authoritative_state_hash(session.state)
        for invalid in ({"modes": ["mode_1"]}, {"targets": []}, {"modes": ["mode_2", "mode_2"]}):
            self.assertFalse(session.act("pilot:A", {**command, **invalid}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertEqual(["mode_2"], session.state.stack[-1].modes)
        self.pass_stack(session)
        self.assertEqual("graveyard", session.state.cards[artifact.object_id].zone)
        self.assert_replays(session, "modal-unavailable-branch")

    def test_compiled_modal_choice_resolves_only_selected_mode_and_replays(self):
        session = self.session_with_modal_spell(seed=811701)
        engine = session.engine
        source = self.card(engine, owner="A", name="Ready to Rumble")
        artifact = self.card(engine, owner="B", name="Sol Ring")
        creature = self.card(engine, owner="B", name="Birds of Paradise")
        for card in (artifact, creature):
            engine.move_card(card.object_id, "battlefield", controller="B", log=False)
        self.prepare_main(session, source)

        action = self.cast_action(session, source)
        schema = action["target_schema"]
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        self.assertIn(
            creature.ref,
            schema["mode_schemas"]["mode_1"]["groups"][0]["legal_refs"],
        )
        self.assertIn(
            artifact.ref,
            schema["mode_schemas"]["mode_2"]["groups"][0]["legal_refs"],
        )
        for seat in "BCD":
            self.assertNotIn(
                action["id"],
                str(session.packet(f"pilot:{seat}", full=True)),
            )

        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "modes": ["mode_2"],
                "targets": [creature.ref],
                "pay": "manual",
                "payment": {"C": 4, "R": 1},
            },
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        source = engine.state.cards[source.object_id]
        artifact = engine.state.cards[artifact.object_id]
        creature = engine.state.cards[creature.object_id]
        action = self.cast_action(session, source)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "modes": ["mode_2"],
                "targets": [artifact.ref],
                "pay": "manual",
                "payment": {"C": 4, "R": 1},
            },
        )
        self.assertEqual(["mode_2"], engine.state.stack[-1].modes)
        self.pass_stack(session)

        self.assertEqual("graveyard", artifact.zone)
        self.assertEqual("battlefield", creature.zone)
        self.assertEqual(0, creature.marked_damage)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "fixed-choose-one-destroy-mode")

    def test_modal_target_revalidation_fizzles_without_running_other_mode(self):
        session = self.session_with_modal_spell(seed=811702)
        engine = session.engine
        source = self.card(engine, owner="A", name="Ready to Rumble")
        artifact = self.card(engine, owner="B", name="Sol Ring")
        creature = self.card(engine, owner="B", name="Birds of Paradise")
        for card in (artifact, creature):
            engine.move_card(card.object_id, "battlefield", controller="B", log=False)
        self.prepare_main(session, source)

        action = self.cast_action(session, source)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "modes": ["mode_2"],
                "targets": [artifact.ref],
                "pay": "manual",
                "payment": {"C": 4, "R": 1},
            },
        )
        engine.move_card(artifact.object_id, "hand", controller="B")
        self.pass_stack(session)

        self.assertEqual("hand", artifact.zone)
        self.assertEqual("battlefield", creature.zone)
        self.assertEqual(0, creature.marked_damage)
        self.assertEqual("graveyard", source.zone)


class ControllerGraveyardManaTargetTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='controller-graveyard-threshold.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'fixed-choose-one-modal-cards.json',
            'event-spell-copy-cards.json',
            'revealed-top-card-mana-value-cards.json',
            'announced-destruction-controller-tokens-cards.json',
            'ability-label-composition-cards.json',
        ),
        deck_name='Controller graveyard threshold',
        land='Generic Bound Plains',
    )

    def _mode_targets(self, game, source, mode):
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        schema = offer["target_schema"]
        return offer["id"], schema["mode_schemas"][mode]["groups"][0]["legal_refs"]

    def _cast_mode(self, game, source, mode, target, *, forbidden=None):
        action, refs = self._mode_targets(game, source, mode)
        self.assertIn(target, refs)
        payload = {"action_id": action, "modes": [mode], "targets": [target], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", payload).ok)
        self.assertFalse(game.act("pilot:A", {**payload, "modes": ["mode_1", "mode_2"]}).ok)
        if forbidden is not None:
            self.assertNotIn(forbidden, refs)
            self.assertFalse(game.act("pilot:A", {**payload, "targets": [forbidden]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", payload)
        self.assertEqual([mode], game.state.stack[-1].modes)

    def _drown(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Drown in the Loch", zone="hand")
        self.assert_closed(game, source)
        return game, source

    def test_drown_counter_reads_live_stack_x_and_revalidates_after_graveyard_exile(self):
        for branch in ("valid", "stale", "over_threshold"):
            with self.subTest(branch=branch):
                game, source = self._drown(811771 + ("valid", "stale", "over_threshold").index(branch))
                fired = self.add(game.engine, "Blaze", seat="B", zone="hand")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="C") if branch == "stale" else None
                for i in range(3):
                    self.add(game.engine, "Island", seat="B", zone="graveyard", ref=f"drown-b-grave-{i}")
                self.prepare(game, actor="B", active="B", mana={"C": 3, "R": 1})
                game.state.players["A"].mana_pool.update({"U": 1, "B": 1})
                self.checkpoint(game)
                self.priority(game, "B")
                option = self.action(game, "B", fired)
                result = game.act("pilot:B", {"action_id": option["id"], "x": 3 if branch == "over_threshold" else 2, "targets": ["A"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                target = game.state.stack[-1].ref
                if branch == "over_threshold":
                    self.priority(game, "A")
                    offer = self.action(game, "A", source)
                    self.assertEqual(["mode_2"], offer["target_schema"]["legal_modes"])
                    before = authoritative_state_hash(game.state)
                    rejected = game.act("pilot:A", {"action_id": offer["id"], "modes": ["mode_1"],
                                                       "targets": [target], "pay": "auto"})
                    self.assertFalse(rejected.ok, rejected.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.replay(game, load=True)
                    continue
                self._cast_mode(game, source, "mode_1", target, forbidden=bear.ref)
                if crypt is not None:
                    self.priority(game, "C")
                    rows = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = (row for row in rows if row["id"].startswith(f"activate:{crypt.ref}:"))
                    result = game.act("pilot:C", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual([], game.state.players["B"].zones["graveyard"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(38 if branch == "stale" else 40, game.state.players["A"].life)
                self.assertEqual("graveyard", game.state.cards[fired.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
                self.replay(game, load=True)

    def test_drown_destroy_reads_the_current_controller_before_and_after_control_changes(self):
        game, source = self._drown(811775)
        bearer = self.add(game.engine, "Grizzly Bears", seat="C")
        game.engine.change_control(bearer.object_id, "B", reason="Seed a borrowed creature")
        self.add(game.engine, "Vedalken Orrery", seat="C")
        steal = self.add(game.engine, "Act of Treason", seat="C", zone="hand")
        for i in range(2):
            self.add(game.engine, "Island", seat="B", zone="graveyard", ref=f"drown-b-bear-threshold-{i}")
        self.prepare(game, mana={"U": 1, "B": 1})
        game.state.players["C"].mana_pool.update({"C": 2, "R": 1})
        self.checkpoint(game)
        self._cast_mode(game, source, "mode_2", bearer.ref)
        self.cast(game, "C", steal, [bearer.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[bearer.object_id].controller)
        self.assertEqual(1, len(game.state.players["C"].zones["graveyard"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bearer.object_id].zone)
        self.replay(game, load=True)

    def test_drown_destroy_uses_off_stack_x_and_reserves_the_cast_source_departure(self):
        from quorune.rules.controller_graveyard_mana_targets import controller_graveyard_mana_target_matches
        from quorune.target_source import spell_targeting_source

        game, source = self._drown(811776)
        hydra = self.add(game.engine, "Feral Hydra", seat="B")
        hydra.counters.update({"+1/+1": 5})
        grave = self.add(game.engine, "Island", seat="B", zone="graveyard")
        reserved = self.add(game.engine, "Drown in the Loch", seat="B", zone="graveyard", ref="drown-departing-source")
        row = {"controller":"B", "mana_value":2}
        self.assertTrue(controller_graveyard_mana_target_matches(game.engine, row))
        proposal = spell_targeting_source(game.engine, reserved, reserve_graveyard_departure=True)
        self.assertEqual(reserved.object_id, proposal.reserved_graveyard_source_id)
        self.assertFalse(controller_graveyard_mana_target_matches(
            game.engine, row, reserved_source_id=proposal.reserved_graveyard_source_id,
        ))
        game.engine.move_card(reserved.object_id, "exile", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "B": 1})
        self._cast_mode(game, source, "mode_2", hydra.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[hydra.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[grave.object_id].zone)
        self.replay(game, load=True)

    def test_drown_compile_and_runtime_keep_the_two_mode_thresholds_independent(self):
        from dataclasses import replace

        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.rules.controller_graveyard_mana_targets import (
            CONTROLLER_GRAVEYARD_MANA_CAPABILITY, CONTROLLER_GRAVEYARD_MANA_PREDICATE,
        )

        game, source = self._drown(811777)
        record = self.db.lookup(source.printed_name, fuzzy=False)
        def witness():
            ir = compile_oracle_card(record, capability_registry=self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node = ir.faces[0].nodes[0]
            self.assertIn(CONTROLLER_GRAVEYARD_MANA_CAPABILITY, node.capability_dependencies)
            self.assertEqual([CONTROLLER_GRAVEYARD_MANA_PREDICATE] * 2,
                             [mode["predicate"] for mode in node.target_schema["modes"].values()])
        witness()
        with patch("quorune.compiler.controller_graveyard_mana_templates.controller_graveyard_mana_target_template",
                   return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        program, = [p for p in game.engine.semantics.programs_for_oracle(record.oracle_id) if p.event == "resolve"]
        schema = copy.deepcopy(program.target_schema)
        del schema["modes"]["mode_2"]["predicate"]
        changed = replace(program, target_schema=schema)
        admitted = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(admitted["strict"], admitted)



class PerplexingTestNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='perplexing-test.sqlite3',
        sources=('perplexing-test-cards.json',),
        deck_name='Perplexing Test owner return witness',
        commander='Sliver Hivelord',
    )

    def live(self, game, card):
        return game.state.cards[card.object_id]

    def act(self, game, seat, **command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def reject(self, game, seat, **command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def private_replay(self, game, secret):
        import json

        for seat in game.engine.active_seats:
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            if seat == secret.owner:
                self.assertIn(secret.ref, packet)
            else:
                self.assertNotIn(secret.ref, packet)
                self.assertNotIn(secret.object_id, packet)
                self.assertNotIn(secret.printed_name, packet)
        return self.replay(game, load=True)

    def fixture_token(self, game, seat, *, treasure=False):
        from quorune.fixed_token_production import treasure_token_effect

        if treasure:
            stock = treasure_token_effect(1)
            name, data = stock["name"], stock["characteristics"]
        else:
            name = "Bear Token"
            data = {"type_line": "Token Creature — Bear", "power": "2", "toughness": "2"}
        ref, = game.engine.create_token(seat, name=name, characteristics=data)
        return game.engine._resolve_object(seat, ref, zones={"battlefield"})

    def cast_mode(self, game, card, choice, *, invalid_targets=()):
        self.priority(game, "A")
        option = self.action(game, "A", card)
        schema = option["target_schema"]
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        self.assertTrue(all(not row["groups"] for row in schema["mode_schemas"].values()))
        command = {"action_id": option["id"], "pay": "auto"}
        self.reject(game, "B", **command, modes=[choice])
        for modes in ([], ["mode_1", "mode_2"], [choice, choice], ["mode_3"]):
            self.reject(game, "A", **command, modes=modes)
        if invalid_targets:
            self.reject(game, "A", **command, modes=[choice], targets=list(invalid_targets))
        self.act(game, "A", **command, modes=[choice])
        cast = game.state.stack[-1]
        self.assertEqual(("spell", [choice], []), (cast.kind, cast.modes, cast.targets))
        return cast

    def public_move(self, game, expected):
        move, = [event for event in game.state.events if event.code == "effect.public_zone_move_set"]
        self.assertEqual((len(expected), "battlefield", "hand"),
                         (move.details["affected_count"], move.details["origin"], move.details["requested_destination"]))
        self.assertEqual({card.object_id for card in expected}, set(move.changed_objects))
        self.assertEqual({card.owner for card in expected}, set(move.changed_players))
        return move

    def test_actual_token_mode_bounces_copies_and_then_tokens_cease_in_owner_hands(self):
        game = self.session(70020481)
        test = self.add(game.engine, "Perplexing Test", zone="hand", ref="token-mode-spell")
        rite = self.add(game.engine, "Rite of Replication", zone="hand")
        original = self.add(game.engine, "Grizzly Bears", seat="B", ref="nontoken-copy-model")
        ripple = self.add(game.engine, "Reality Ripple", seat="B", zone="hand")
        secret = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-token-control")
        borrowed = self.fixture_token(game, "B")
        game.engine.change_control(borrowed.object_id, "D", reason="fixture separates token owner and controller")
        phased = self.fixture_token(game, "C")
        artifact = self.fixture_token(game, "C", treasure=True)
        for card in (test, rite, original, ripple):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 5, "U": 4})
        game.state.players["B"].mana_pool.update(C=1, U=1)
        self.checkpoint(game)
        self.cast(game, "A", rite, [original.ref])
        self.resolve_top(game)
        copied, = [card for card in game.state.cards.values() if card.controller == "A" and card.is_token]
        self.assertEqual("Grizzly Bears", game.engine.display_name(copied.object_id))
        self.assertFalse(self.live(game, original).is_token)

        self.cast_mode(game, test, "mode_1", invalid_targets=(original.ref,))
        self.cast(game, "B", ripple, [phased.ref])
        self.resolve_top(game)
        self.assertTrue(self.live(game, phased).phased_out)
        game = self.private_replay(game, secret)
        self.assertEqual(["mode_1"], game.state.stack[-1].modes)
        self.resolve_top(game)
        moved = self.public_move(game, (borrowed, copied))
        sba, = [event for event in game.state.events if event.code == "state.objects_ceased"
                and set(event.changed_objects) & {borrowed.object_id, copied.object_id}]
        self.assertGreater(sba.event_id, moved.event_id)
        self.assertEqual({(borrowed.ref, "token", "hand"), (copied.ref, "token", "hand")},
                         {(row["object"], row["kind"], row["zone"]) for row in sba.details["objects"]})
        for card in (borrowed, copied):
            self.assertEqual("outside", self.live(game, card).zone)
            self.assertTrue(all(card.object_id not in player.zones["hand"] for player in game.state.players.values()))
        for card in (original, artifact, phased):
            self.assertEqual("battlefield", self.live(game, card).zone)
        self.assertEqual("graveyard", self.live(game, test).zone)
        self.private_replay(game, secret)

    def test_actual_nontoken_mode_returns_the_animated_land_and_physical_copy_to_their_owners(self):
        game = self.session(70020482)
        test = self.add(game.engine, "Perplexing Test", zone="hand", ref="nontoken-mode-spell")
        clone = self.add(game.engine, "Clone", zone="hand")
        factory = self.add(game.engine, "Mishra's Factory", seat="B")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="C", ref="borrowed-physical-creature")
        game.engine.change_control(borrowed.object_id, "B", reason="fixture separates owner and controller")
        phased = self.add(game.engine, "Grizzly Bears", seat="D", ref="phased-physical-creature")
        land = self.add(game.engine, "Plains", seat="D", ref="unanimated-land")
        ripple = self.add(game.engine, "Reality Ripple", seat="B", zone="hand")
        secret = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-nontoken-control")
        model = self.fixture_token(game, "C")
        for card in (test, clone, factory, ripple):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 6, "U": 3})
        game.state.players["B"].mana_pool.update(C=2, U=1)
        self.checkpoint(game)
        self.cast(game, "A", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy_model, = [option for option in options if model.ref in option["id"] and not option["id"].startswith("decline:")]
        self.act(game, "A", action_id="choose", replacement=copy_model["id"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("Bear Token", False), (game.engine.display_name(clone.object_id), self.live(game, clone).is_token))

        self.cast_mode(game, test, "mode_2", invalid_targets=(model.ref,))
        self.priority(game, "B")
        ability, = (entry for entry in game.engine._activated_abilities(self.live(game, factory))
                    if "becomes" in entry.effect_text.casefold())
        animation, = [option for option in game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                      if option["id"] == f"activate:{factory.ref}:{ability.ability_id}"]
        self.act(game, "B", action_id=animation["id"])
        self.resolve_top(game)
        effective = game.engine._effective_card_data(self.live(game, factory))
        self.assertIn("creature", game.engine._type_parts(effective["type_line"])[0])
        self.cast(game, "B", ripple, [phased.ref])
        self.resolve_top(game)
        self.assertTrue(self.live(game, phased).phased_out)
        game = self.private_replay(game, secret)
        self.assertEqual(["mode_2"], game.state.stack[-1].modes)
        self.resolve_top(game)
        self.public_move(game, (clone, factory, borrowed))
        for card in (clone, factory, borrowed):
            self.assertIn(card.object_id, game.state.players[card.owner].zones["hand"])
            self.assertFalse(self.live(game, card).is_token)
        self.assertNotIn(borrowed.object_id, game.state.players["B"].zones["hand"])
        self.assertEqual("Clone", game.engine.display_name(clone.object_id))
        self.assertTrue(all(self.live(game, card).zone == "battlefield" for card in (model, phased, land)))
        self.private_replay(game, secret)

    def test_actual_empty_token_mode_can_be_cast_on_an_opponents_turn(self):
        from dataclasses import replace

        game = self.session(70020483)
        test = self.add(game.engine, "Perplexing Test", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        self.prepare(game, mana={"C": 3, "U": 2}, active="B", actor="A")
        game.state.current_turn = replace(game.state.current_turn, player="B")
        game.state.last_normal_turn_player = "B"
        self.checkpoint(game)
        self.cast_mode(game, test, "mode_1")
        self.assertEqual("B", game.state.active_player)
        self.resolve_top(game)
        self.public_move(game, ())
        self.assertEqual("battlefield", self.live(game, creature).zone)
        self.replay(game, load=True)

    def test_original_mode_shapes_use_the_same_public_move_and_opposite_token_filters(self):
        from quorune.compiler.public_zone_move_templates import public_zone_move_effect_template
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Perplexing Test", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, node.text)
        self.assertEqual(1, node.target_schema["mode_count"])
        token, nontoken = node.target_schema["modes"].values()
        for mode, expected in ((token, True), (nontoken, False)):
            self.assertEqual([], mode["groups"])
            effect, = mode["effects"]
            self.assertEqual("move_public_zone_set", effect["op"])
            self.assertEqual(("battlefield", "hand", "any"),
                             (effect["set"]["origin"], effect["set"]["destination"], effect["set"]["seat_relation"]))
            self.assertIs(expected, effect["set"]["query"]["token"])
            self.assertEqual(["creature"], effect["set"]["query"]["types_all"])
        admitted, _ = register_card(self.db, self.registry, card.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        self.assertIsNone(public_zone_move_effect_template("Exile all creature tokens."))
        canonical = public_zone_move_effect_template("Return all token creatures to their owners' hands.").compiled()
        self.assertEqual(list(canonical[1]), token["effects"])


if __name__ == "__main__":
    unittest.main()
