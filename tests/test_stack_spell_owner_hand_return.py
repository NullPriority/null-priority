"""A revalidated spell leaves the stack ordinarily before one private draw."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_spell_or_permanent_return import (
    SPELL_CAPABILITY, spell_return_effect, spell_return_target_schema,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, _state_projector
from scripts.build_test_database import build_fixture_database


CARD = "Reprieve"
PROFILE = "commander_review"


class StackSpellOwnerHandReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "stack-spell-owner-hand-return.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "mixed-stack-counter-cards.json",
            fixtures / "stack-spell-owner-hand-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Stack spell owner-hand return", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def start(self, game, source, *, b_mana):
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="B", active="B", mana=b_mana)
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)

    @staticmethod
    def recent_drawers(game, sequence):
        return [event.actor for event in game.state.events
                if event.event_id > sequence and event.code == "card.draw"]

    def test_actual_uncounterable_spell_returns_without_counter_and_draw_stays_private(self):
        game = self.session(11201001)
        source = self.add(game.engine, CARD, zone="hand")
        protected = self.add(game.engine, "Carnage Tyrant", seat="B", zone="hand")
        wrong = self.add(game.engine, "Grizzly Bears", seat="B")
        self.assert_closed(game, protected)
        self.start(game, source, b_mana={"C": 4, "G": 2})
        self.cast(game, "B", protected)
        target, = game.state.stack
        previous_incarnation = game.state.cards[protected.object_id].logical_object_id
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(wrong.ref, offer["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        invalid = {"action_id": offer["id"], "targets": [wrong.ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertFalse(game.act("pilot:D", {**invalid, "targets": [target.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", source, [target.ref])
        sequence = game.state.event_sequence
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))

        returned = game.state.cards[protected.object_id]
        self.assertEqual(("hand", "B"), (returned.zone, returned.owner))
        self.assertNotEqual(previous_incarnation, returned.logical_object_id)
        self.assertFalse(game.state.stack)
        self.assertEqual(["A"], self.recent_drawers(game, sequence))
        self.assertFalse(any(event.code == "stack.counter" and event.event_id > sequence for event in game.state.events))
        drawn = game.state.cards[game.state.players["A"].zones["hand"][-1]].ref
        self.assertIn(drawn, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(drawn, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_departed_sole_target_fizzles_the_draw(self):
        game = self.session(11201002)
        source = self.add(game.engine, CARD, zone="hand")
        target_spell = self.add(game.engine, "Opt", seat="B", zone="hand")
        response = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.start(game, source, b_mana={"U": 3})
        self.cast_for(game, "B", target_spell, reserve={"U": 2})
        target, = game.state.stack
        self.cast(game, "A", source, [target.ref])
        self.cast(game, "B", response, [target.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[target_spell.object_id].zone)
        game = self.replay(game, load=True)
        sequence = game.state.event_sequence
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self.recent_drawers(game, sequence))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_copied_spell_returns_without_leaving_a_card_in_hand(self):
        game = self.session(11201003)
        source = self.add(game.engine, CARD, zone="hand")
        original_card = self.add(game.engine, "Opt", seat="B", zone="hand")
        self.start(game, source, b_mana={"U": 1})
        self.cast(game, "B", original_card)
        original, = game.state.stack
        copy = game.engine._copy_stack_item(controller="A", target=original, targets=(), target_groups={},
                                            reason="Any-controller spell-copy return proof")
        copy_id = copy.card_object_id
        self.checkpoint(game)
        self.cast(game, "A", source, [copy.ref])
        sequence = game.state.event_sequence
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertEqual(["A"], self.recent_drawers(game, sequence))
        self.assertTrue(all(copy_id not in player.zones["hand"] for player in game.state.players.values()))
        self.replay(game, load=True)

    def test_commander_destination_replacement_suspends_then_keeps_the_draw(self):
        game = self.session(11201004)
        source = self.add(game.engine, CARD, zone="hand")
        commander_id, = game.state.players["B"].zones["command"]
        commander = game.state.cards[commander_id]
        self.start(game, source, b_mana={"W": 1})
        self.cast(game, "B", commander)
        target, = game.state.stack
        self.cast(game, "A", source, [target.ref])
        sequence = game.state.event_sequence
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual([], self.recent_drawers(game, sequence))
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        command, = (option["id"] for option in options if not option.get("decline"))
        result = game.act("pilot:B", {"action_id": "choose", "replacement": command})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", game.state.cards[commander_id].zone)
        self.assertEqual(["A"], self.recent_drawers(game, sequence))
        self.replay(game, load=True)

    def test_complete_return_and_draw_bind_independent_dependencies_and_reject_neighbors(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        move, draw = ir.faces[0].nodes
        self.assertIn(SPELL_CAPABILITY, move.capability_dependencies)
        self.assertIn("zone.draw.library_to_hand", draw.capability_dependencies)
        self.assertEqual(spell_return_target_schema(), move.target_schema)
        self.assertEqual((spell_return_effect(),), tuple(move.effects))
        self.assertEqual((0, len(card.oracle_text)), (move.span.start, draw.span.end))
        report, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(report["strict_capability_ready"], report)
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(["move", "draw"], [effect["op"] for effect in program.effects])
        for capability in (SPELL_CAPABILITY, "zone.draw.library_to_hand"):
            deps = tuple(cap for cap in program.capability_dependencies if cap != capability)
            absent = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            result = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, result["blockers"])
        for old, new in (
            ("target spell", "target activated ability"), ("its owner's hand", "your hand"),
            ("target spell", "up to two target spells"),
        ):
            self.assertNotEqual("exact", compile_card(replace(card, oracle_text=card.oracle_text.replace(old, new))).status)
        broken = replace(program, target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1})
        self.assertFalse(bind_semantic_program_runtime(broken, capability_registry=self.registry, profile=PROFILE)["strict"])
        with patch("quorune.compiler.fixed_owner_zone_move_templates.spell_return_target_schema",
                   return_value={"zones": ["stack"], "categories": ["ability"], "count": 1}):
            self.assertNotEqual("exact", compile_card(card).status)


_FRONT = "Thread the Shoal"
_BACK = "Quiet the Brine"
_SPLIT = _FRONT + " // " + _BACK
_MIXED = "Place target spell or nonland permanent second from the top of its owner's library."
_PROTECTED = "Mistral Archive Warden"
_ORIGINAL = "Slip of the Tideline"
_COPY = "Mirror the Tide Chart"
_COUNTER = "Reject the Tally"
_PERMANENT = "Dovetail Carriage"
_LAND = "Moss-Covered Turntable"
_PROFILE = "commander_review"


class OriginalMixedOrdinalLibraryReturnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.root = Path(directory.__enter__())
        cls.addClassCleanup(directory.__exit__, None, None, None)
        cls.root.mkdir(parents=True, exist_ok=True)
        fixtures = [
            {"name": _SPLIT, "layout": "split", "type_line": "Instant // Sorcery", "mana_cost": "{1}{U} // {2}{G}",
             "cmc": 5, "keywords": ["Aftermath"], "card_faces": [
                 {"name": _FRONT, "type_line": "Instant", "mana_cost": "{1}{U}", "colors": ["U"],
                  "oracle_text": _MIXED},
                 {"name": _BACK, "type_line": "Sorcery", "mana_cost": "{2}{G}", "colors": ["G"],
                  "oracle_text": "Aftermath\nYou gain 4 life."},
             ]},
            {"name": _PROTECTED, "type_line": "Creature — Artificer", "oracle_text": "This spell can't be countered.",
             "power": "2", "toughness": "5"},
            {"name": _ORIGINAL, "type_line": "Instant", "oracle_text": "You gain 2 life."},
            {"name": _COPY, "type_line": "Instant",
             "oracle_text": "Copy target instant or sorcery spell. You may choose new targets for the copy."},
            {"name": _COUNTER, "type_line": "Instant", "oracle_text": "Counter target spell."},
            {"name": _PERMANENT, "type_line": "Artifact", "oracle_text": ""},
            {"name": _LAND, "type_line": "Land — Forest", "oracle_text": "", "mana_cost": ""},
        ]
        cards = [{"oracle_id": f"a4f8d0c3-fbad-4590-b6c2-c802ffce{number:04d}",
                  "layout": "normal", "mana_cost": "{0}", "cmc": 0,
                  "legalities": {"commander": "legal"}, **row}
                 for number, row in enumerate(fixtures, 1)]
        fixture = cls.root / "original-mixed-ordinal-fixture.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        path = cls.root / "original-mixed-ordinal.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        records = tuple(cls.db.lookup(name, fuzzy=False) for name in (_SPLIT, _PROTECTED, _ORIGINAL, _COPY, _COUNTER))
        for card in records:
            ir = compile_oracle_card(card, capability_registry=cls.registry, capability_profile=_PROFILE)
            if ir.status != "exact":
                raise AssertionError((card.name, "not exact", tuple(row.kind for row in ir.material_residuals)))
            program = compile_card_program(cls.db, card, capability_registry=cls.registry,
                                           capability_profile=_PROFILE, trust_level="trusted")
            bound = bind_card_program_runtime(program, capability_registry=cls.registry, profile=_PROFILE)
            if not bound["strict_capability_ready"]:
                raise AssertionError((card.name, bound["blockers"]))
            if card.name == _SPLIT:
                cls.split_ir = ir
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            cls.db, cls.semantics, records, trust_level="provisional", capability_registry=cls.registry,
            capability_profile=_PROFILE, promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )

    def _make_game(self, label, active, *, library_size=3, aftermath=False):
        players = ["A", "B"]
        state = GameState(
            game_id="original-mixed-ordinal-" + label, config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in players}, cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=players, turn_sequence=9, last_normal_turn_player=active, active_player=active,
            current_turn=TurnEntry("ordinal-nine", active, False), started=True, phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, self.semantics)

        def add(name, ref, owner, zone, controller=None):
            printed = self.db.lookup(name, fuzzy=False)
            card = CardInstance(
                object_id=ref + ":physical", ref=ref, oracle_id=printed.oracle_id, printed_name=printed.name,
                owner=owner, controller=controller or owner, zone=zone, zone_timestamp=engine._next_zone_timestamp(),
                known_to=players[:] if zone in {"battlefield", "graveyard"} else [owner] if zone == "hand" else [],
                revealed_to=players[:] if zone in {"battlefield", "graveyard"} else [],
            )
            state.cards[card.object_id] = card
            state.players[card.controller if zone == "battlefield" else owner].zones[zone].append(card.object_id)
            return card

        cards = {
            "source": add(_SPLIT, "ordinal-carrier", "A", "graveyard" if aftermath else "hand"),
            "protected": add(_PROTECTED, "protected-physical", "B", "hand"),
            "original": add(_ORIGINAL, "plain-physical", "B", "hand"),
            "copy": add(_COPY, "copy-action", "A", "hand"),
            "counter_a": add(_COUNTER, "counter-a", "A", "hand"),
            "counter_b": add(_COUNTER, "counter-b", "B", "hand"),
            "permanent": add(_PERMANENT, "foreign-owned-permanent", "B", "battlefield", "A"),
            "land": add(_LAND, "illegal-land", "B", "battlefield"),
        }
        b_order = [add(_PERMANENT, f"b-library-{number}", "B", "library").object_id for number in range(library_size)]
        a_order = [add(_PERMANENT, "a-library-original", "A", "library").object_id]
        state.players["A"].mana_pool.update({"C": 2, "G": 1} if aftermath else {"C": 1, "U": 1})
        engine._grant_priority(active)
        engine.pump()
        session = CommanderSession(self.db, engine, _state_projector(self.db, engine),
                                   initial_checkpoint=checkpoint_envelope(engine.state))
        return session, cards, a_order, b_order

    def _act(self, session, seat, command):
        result = session.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def _until(self, session, predicate):
        for _ in range(34):
            if predicate():
                return
            self.assertEqual("priority", session.engine.state.pending_decision.kind)
            self._act(session, session.pending_principals()[0].removeprefix("pilot:"), {"action_id": "pass"})
        self.fail("Native scenario missed its intended priority boundary")

    def _offers(self, session, seat, card):
        self._until(session, lambda: session.pending_principals() == ["pilot:" + seat])
        rows = session.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in rows if row.get("card") == card.ref]

    def _cast(self, session, seat, card, targets=(), *, face=None):
        rows = self._offers(session, seat, card)
        offer, = (row for row in rows if face is None or row.get("face") == face)
        command = {"action_id": offer["id"], "pay": "auto"}
        if targets:
            command["targets"] = list(targets)
        self._act(session, seat, command)
        state = session.engine.state
        return state.stack[-1]

    def _assert_signed_replay(self, session, label):
        record = self.root / ("signed-original-" + label)
        session.save(record, include_review=False)
        verdict = replay_record(record, self.db, verify=True)
        self.assertTrue(verdict["ok"])
        self.assertEqual(authoritative_state_hash(session.engine.state), verdict["final_state_hash"])
        self.assertFalse(json.loads((record / "semantics.json").read_bytes())["include_builtin_packs"])

    def _assert_exact_ordinal(self, session, moved, a_order, b_order):
        state = session.engine.state
        expected = b_order[:-1] + [moved.object_id] + b_order[-1:]
        self.assertEqual(expected, state.players["B"].zones["library"],
                         "ordinary committed movement must insert at literal position two from top")
        self.assertEqual(a_order, state.players["A"].zones["library"])
        committed = state.cards[moved.object_id]
        self.assertEqual(("B", "library"), (committed.owner, committed.zone))
        self.assertFalse(any(row.code == "stack.counter" for row in state.events))

    def test_mixed_ordinals_keep_owner_return_and_counter_guards(self):
        front = next(face for face in self.split_ir.faces if face.face_name == _FRONT)
        node, = (node for node in front.nodes if node.effects)
        effects = thaw_value(node.effects)
        self.assertEqual(1, len(effects))
        self.assertIs(type(effects[0]["position"]), int)
        self.assertEqual(2, effects[0]["position"])
        session, cards, a_order, b_order = self._make_game("full", "B")
        target = self._cast(session, "B", cards["protected"])
        self._cast(session, "A", cards["counter_a"], [target.ref])
        self._until(session, lambda: len(session.engine.state.stack) == 1)
        self.assertEqual(target.ref, session.engine.state.stack[0].ref)
        offer, = self._offers(session, "A", cards["source"])
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(cards["land"].ref, offer["target_schema"]["legal_refs"])
        before = authoritative_state_hash(session.engine.state)
        bad = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": [cards["land"].ref]})
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(session.engine.state))
        self._cast(session, "A", cards["source"], [target.ref], face=_FRONT)
        self._until(session, lambda: not session.engine.state.stack)
        self._assert_exact_ordinal(session, cards["protected"], a_order, b_order)
        self._assert_signed_replay(session, "full")

        for count in (0, 1):
            with self.subTest(library_size=count):
                label = "empty" if count == 0 else "short"
                session, cards, a_order, b_order = self._make_game(label, "A", library_size=count)
                permanent = cards["permanent"]
                self.assertEqual(("B", "A"), (permanent.owner, permanent.controller))
                self._cast(session, "A", cards["source"], [permanent.ref], face=_FRONT)
                self._until(session, lambda: not session.engine.state.stack)
                self._assert_exact_ordinal(session, permanent, a_order, b_order)
                self._assert_signed_replay(session, label)

    def test_copy_and_stale_targets_leave_no_library_residue(self):
        session, cards, a_order, b_order = self._make_game("copy", "B")
        original = self._cast(session, "B", cards["original"])
        self._cast(session, "A", cards["copy"], [original.ref])
        self._until(session, lambda: any(row.kind == "spell_copy" for row in session.engine.state.stack))
        copy, = [row for row in session.engine.state.stack if row.kind == "spell_copy"]
        copy_object_id = copy.card_object_id
        self._cast(session, "A", cards["source"], [copy.ref], face=_FRONT)
        self._until(session, lambda: len(session.engine.state.stack) == 1)
        self.assertEqual(original.ref, session.engine.state.stack[0].ref)
        self.assertFalse(any(copy_object_id in player.zones["library"] for player in session.engine.state.players.values()))
        self.assertEqual(a_order, session.engine.state.players["A"].zones["library"])
        self.assertEqual(b_order, session.engine.state.players["B"].zones["library"])
        self._until(session, lambda: not session.engine.state.stack)
        self._assert_signed_replay(session, "copy")

        session, cards, a_order, b_order = self._make_game("stale", "B")
        first = self._cast(session, "B", cards["original"])
        self._cast(session, "A", cards["source"], [first.ref], face=_FRONT)
        self._cast(session, "B", cards["counter_b"], [first.ref])
        self._until(session, lambda: not session.engine.state.stack)
        state = session.engine.state
        self.assertEqual("graveyard", state.cards[cards["original"].object_id].zone)
        self.assertEqual(a_order, state.players["A"].zones["library"])
        self.assertEqual(b_order, state.players["B"].zones["library"])
        self._assert_signed_replay(session, "stale")

    def test_aftermath_sibling_preserves_its_independent_graveyard_route(self):
        session, cards, a_order, b_order = self._make_game("aftermath", "A", aftermath=True)
        source = cards["source"]
        offers = self._offers(session, "A", source)
        self.assertEqual({_BACK}, {row["face"] for row in offers})
        before = session.engine.state.players["A"].life
        selected = self._cast(session, "A", source, face=_BACK)
        self.assertEqual("aftermath", selected.context["fixed_cast_lifecycle"]["kind"])
        self._until(session, lambda: not session.engine.state.stack)
        state = session.engine.state
        self.assertEqual(before + 4, state.players["A"].life)
        self.assertEqual("exile", state.cards[source.object_id].zone)
        self.assertEqual(a_order, state.players["A"].zones["library"])
        self.assertEqual(b_order, state.players["B"].zones["library"])
        self._assert_signed_replay(session, "aftermath")
