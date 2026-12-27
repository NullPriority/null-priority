"""Native opponent death and live Treasure upkeep threshold witnesses."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.model import TurnEntry
from quorune.rules.upkeep_game_win import UPKEEP_TREASURE_THRESHOLD_CAPABILITY, treasure_count_win_condition
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database


CARD = "Revel in Riches"
FIXTURE = "revel-treasure-upkeep-cards.json"
CONTROLS = {
    "ability-source-counter-cards.json": {"Sol Ring"},
    "activation-result-views-cards.json": {"Mountain"},
    "match-outcome-cards.json": {"Platinum Angel", "Shatter"},
}


def _advance_through_cleanup(case, game, reached):
    """Submit a required hand-size discard before advancing across the turn boundary."""
    case.until(game, lambda g: reached(g) or g.state.pending_decision.kind == "cleanup.discard")
    if not reached(game):
        principal, = game.pending_principals()
        choice = game.packet(principal, full=True)["decision"]["ctx"]
        scenario.accepted_action(case, game.act, principal, {"action_id": "discard",
            "cards": [row["id"] for row in choice["hand"][:choice["count"]]]})
        case.until(game, reached)


class RevelTreasureUpkeepTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        controls = []
        for filename, names in CONTROLS.items():
            data = json.loads((fixtures / filename).read_text(encoding="utf-8"))
            data["cards"] = [card for card in data["cards"] if card["name"] in names]
            assert names == {card["name"] for card in data["cards"]}
            ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [ruling for ruling in data.get("rulings", []) if ruling["oracle_id"] in ids]
            path = folder / filename
            path.write_text(json.dumps(data), encoding="utf-8")
            controls.append(path)
        database = folder / "revel.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", *controls, fixtures / FIXTURE], database)
        finish_bound_native_database(cls, database, deck_name="Treasure upkeep")

    def next_upkeep(self, game, seat):
        order = game.state.turn_order
        predecessor = order[order.index(seat) - 1]
        game.state.current_turn = TurnEntry("before-revel-upkeep", predecessor)
        game.state.last_normal_turn_player = predecessor
        scenario.prepare_checkpoint(self, game, active=predecessor, actor=predecessor)

        def is_upkeep(current):
            return current.state.active_player == seat and current.state.step == "upkeep"

        _advance_through_cleanup(self, game, is_upkeep)

    @staticmethod
    def create_treasures(game, owner, count):
        return game.engine.create_token(owner, name="Treasure", quantity=count,
                                        characteristics={"type_line": "Token Artifact — Treasure"})

    @staticmethod
    def controlled_treasures(game, actor):
        rows = []
        for card in game.state.cards.values():
            if card.zone == "battlefield" and card.controller == actor:
                kinds, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])
                if "artifact" in kinds and "treasure" in subtypes:
                    rows.append(card)
        return rows

    def test_revel_cast_and_opponent_death_keep_the_original_treasure_trigger(self):
        game = self.session(60304070)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, zone="hand")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="revel-opposing-bear")
        friendly = self.add(game.engine, "Grizzly Bears", ref="revel-own-bear")
        first = self.add(game.engine, "Murder", zone="hand", ref="revel-first-murder")
        second = self.add(game.engine, "Murder", zone="hand", ref="revel-second-murder")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 6, "B": 5})
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", first, [enemy.ref])
        self.assertIsNone(self.resolve(game))
        treasures = self.controlled_treasures(game, "A")
        self.assertEqual(1, len(treasures))
        self.assertTrue(treasures[0].is_token)
        game = self.replay(game, load=True)
        self.cast_for(game, "A", second, [friendly.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[friendly.object_id].zone)
        creations = [event for event in game.state.events if event.code == "token.create"
                     and event.details["reason"].startswith(CARD)]
        self.assertEqual(1, len(creations))
        self.assertEqual([treasures[0].ref], creations[0].details["objects"])
        self.replay(game, load=True)

    def test_revel_exact_ten_on_actual_controllers_upkeep_wins_and_replays(self):
        game = self.session(60304071)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, seat="B")
        self.assert_closed(game, source)
        self.create_treasures(game, "B", 9)
        borrowed = self.add(game.engine, "Glittering Stockpile")
        game.engine.change_control(borrowed.object_id, "B", reason="Prepared borrowed Treasure")
        self.assertEqual(("A", "B", False), (borrowed.owner, borrowed.controller, borrowed.is_token))
        self.assertEqual(10, len(self.controlled_treasures(game, "B")))
        self.next_upkeep(game, "B")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(game.state.game_over)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.winner)
        self.assertTrue(game.state.game_over)
        self.replay(game, load=True)

    def test_revel_rechecks_ten_and_honors_current_win_prohibition(self):
        for mode in ("removed", "prohibited"):
            with self.subTest(mode=mode):
                game = self.session(60304072 + len(mode))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, CARD, seat="B")
                treasures = self.create_treasures(game, "B", 10)
                if mode == "removed":
                    answer = self.add(game.engine, "Shatter", zone="hand")
                    self.add(game.engine, "Sol Ring")
                    self.add(game.engine, "Mountain")
                else:
                    self.add(game.engine, "Platinum Angel")
                self.next_upkeep(game, "B")
                self.assertEqual(1, self.trigger_count(game, source))
                if mode == "removed":
                    self.cast_for(game, "A", answer, [treasures[0]])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIsNone(game.state.winner)
                if mode == "removed":
                    self.assertEqual(9, sum(card.zone == "battlefield" and card.ref in treasures
                                            for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_revel_excludes_other_artifacts_other_seats_and_nine_threshold(self):
        game = self.session(60304084)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, seat="B")
        self.create_treasures(game, "B", 9)
        self.create_treasures(game, "A", 2)
        game.engine.create_token("B", name="Treasure", characteristics={"type_line": "Token Artifact — Food"})
        self.next_upkeep(game, "B")
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_revel_runtime_omission_of_treasure_authority_fails_closed(self):
        game = self.session(60304085)
        source = self.add(game.engine, CARD, seat="B")
        capability = UPKEEP_TREASURE_THRESHOLD_CAPABILITY
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        program, = (row for row in programs if capability in row.capability_dependencies)
        dependencies = tuple(row for row in program.capability_dependencies if row != capability)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        proof = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(proof["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + capability, proof["blockers"])

    def test_revel_nine_threshold_mutation_fails_original_no_trigger_witness(self):
        original = FixedPublicStateConditionSpec.matches
        exact = treasure_count_win_condition()

        def at_nine(condition, snapshot):
            return original(replace(condition, amount=9) if condition == exact else condition, snapshot)

        with patch.object(FixedPublicStateConditionSpec, "matches", at_nine), self.assertRaises(AssertionError):
            self.test_revel_excludes_other_artifacts_other_seats_and_nine_threshold()


def _monarch_fixture_sources(folder):
    from scripts.compact_ci_dependencies import read_card_fixture

    original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
    data = read_card_fixture(original)
    base = next(row for row in data["cards"] if row["name"] == "Generic Bound Body")
    cards = [
        {**base, "oracle_id": "00000000-0000-4000-8000-000000012242", "name": "Wharf Delegate",
         "oracle_text": "At the beginning of your upkeep, if an opponent is the monarch, create a 2/2 blue Scout creature token."},
        {**base, "oracle_id": "00000000-0000-4000-8000-000000012243", "name": "Sudden Proclamation",
         "type_line": "Instant", "power": None, "toughness": None, "mana_cost": "{0}", "cmc": 0,
         "oracle_text": "You become the monarch."},
    ]
    synthetic = folder / "opponent-monarch-original.json"
    synthetic.write_text(json.dumps({**data, "cards": cards, "rulings": []}), encoding="utf-8")
    return [original, synthetic]


class OpposingMonarchUpkeepTokenNativeTests(InheritedNativeFixture, unittest.TestCase):
    next_upkeep = RevelTreasureUpkeepTests.next_upkeep

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        database = folder / "opponent-monarch.sqlite3"
        build_fixture_database(_monarch_fixture_sources(folder), database)
        finish_bound_native_database(cls, database, deck_name="Original opposing monarchy")

    def _begin_upkeep(self, seed, holder):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Wharf Delegate")
        crown = self.add(game.engine, "Sudden Proclamation", zone="hand")
        game.state.monarch = holder
        self.assert_closed(game, source)
        self.assert_closed(game, crown)
        self.next_upkeep(game, "A")
        return game, source, crown

    def _original_monarch_requirement(self, holder, expected):
        game, source, _ = self._begin_upkeep(122421, holder)
        self.assertEqual(expected, self.trigger_count(game, source), "An opposing active holder must exist at the original upkeep")
        self.resolve(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(expected, len(tokens))
        if tokens:
            card, = tokens
            data = game.engine._effective_card_data(card)
            self.assertEqual(("A", "2", "2"), (card.controller, data["power"], data["toughness"]))
            self.assertEqual({"U"}, set(data["colors"]))
        self.replay(game, load=True)

    def test_upkeep_token_requires_opposing_holder_and_exact_controller(self):
        self._original_monarch_requirement(None, 0)
        self._original_monarch_requirement("A", 0)
        self._original_monarch_requirement("C", 1)

    def test_upkeep_token_rechecks_public_holder_after_response_and_replay(self):
        game, source, crown = self._begin_upkeep(122422, "C")
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "A", crown)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_treating_no_monarchy_as_opposing_holder_mutation_is_killed(self):
        from quorune.native_rules import native

        self._original_monarch_requirement(None, 0)
        original = native.opposing_active_monarch
        with patch.object(native, "opposing_active_monarch", side_effect=lambda controller, monarch, active:
                          monarch is None or original(controller, monarch, active)):
            with self.assertRaisesRegex(AssertionError, "An opposing active holder must exist"):
                self._original_monarch_requirement(None, 0)


class MonarchUpkeepTokenTests(InheritedNativeFixture, unittest.TestCase):
    """CR 111.11, 603.4 and the two sourceless abilities of the monarch."""

    queen = "Ginger, Queen of Sweets"
    parent_id = "5ea93956-085d-409b-bd95-dd669fa69eeb"
    child_id = "10b8d4c7-7553-4d76-b643-d98b80701e13"
    next_upkeep = RevelTreasureUpkeepTests.next_upkeep

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sources = _monarch_fixture_sources(folder)
        for filename, names in (
            ("pinned-ci-backfill-part-01-cards.json", {cls.queen}),
            ("temporary-blocker-restriction-cards.json", {"Gingerbrute", "Expedite"}),
            ("damage-result-cards.json", {"Boon Reflection"}),
            ("additional-token-definition-cards.json", {"Parallel Lives"}),
            ("ascend-city-blessing-cards.json", {"Dress Down"}),
            ("all-colors-cards.json", {"Lightning Bolt"}),
            ("printed-source-attachment-cards.json", {"Grafdigger's Cage"}),
        ):
            sources.append(write_fixture_card_subset(fixtures, folder, filename, names))
        database = folder / "monarch.sqlite3"
        build_fixture_database(sources, database)
        finish_bound_native_database(cls, database, deck_name="Monarch upkeep")

    def _game(self):
        from common import register_current_fixture_programs

        game = self.session(3010457)
        game.state.config.semantic_policy = "trusted_only"
        register_current_fixture_programs(self.db, game.engine.semantics,
                                          [self.db.by_oracle_id(self.child_id)], capability_registry=self.registry)
        return game

    def _upkeep(self, *, seat="A", holder="A", extra=None, zone="battlefield"):
        game = self._game()
        source = self.add(game.engine, self.queen, zone=zone, ref="queen")
        if extra:
            self.add(game.engine, extra)
        self.assert_closed(game, source)
        if holder:
            game.engine.become_monarch(holder, reason="prior turn")
        self.next_upkeep(game, seat)
        return game, source

    @staticmethod
    def _tokens(game):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]

    def _created(self, *, mana=3, extra=None):
        game, source = self._upkeep(extra=extra)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        token, = self._tokens(game)
        scenario.prepare_checkpoint(self, game, mana={"C": mana})
        return game, token

    def _compile(self, record):
        from quorune.oracle_ir import compile_oracle_card

        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def _program(self, game):
        program, = [p for p in game.engine.semantics.programs_for_oracle(self.parent_id)
                    if p.event == "step.begin"]
        return program

    def _offers(self, game, card):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{card.ref}:")]

    def _command(self, game, card, *, evasion=False):
        offer, = [r for r in self._offers(game, card) if ("can't be blocked" in r["label"]) == evasion]
        self.assertIsNone(offer.get("target_schema"))
        return {"action_id": offer["id"], "pay": "auto"}

    def _activate(self, game, card, *, evasion=False):
        command = self._command(game, card, evasion=evasion)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(card.object_id, game.state.stack[-1].source_object_id)
        return command

    def _deny(self, game, command, principal="pilot:A"):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, principal, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    @staticmethod
    def _counter(game):
        game.engine._counter_stack_item(game.state.stack[-1].ref, reason="countered", countered_by="B")

    def test_ginger_source_spans_and_six_rulings(self):
        import hashlib

        card = self.db.by_oracle_id(self.parent_id)
        self.assertEqual((self.queen, "normal", "{6}", "6", "4", "Legendary Artifact Creature — Food Noble"),
                         (card.name, card.layout, card.mana_cost, card.power, card.toughness, card.type_line))
        self.assertFalse(card.faces or card.colors or card.color_identity)
        rulings = sorted((r.published_at, r.source, r.comment) for r in self.db.rulings(card))
        self.assertEqual(6, len(rulings))
        self.assertEqual("c18d44b9812c02463059d44948b352c0541d1ced322edf032ecd60a5f8a4fe9e",
                         hashlib.sha256(json.dumps(rulings, separators=(",", ":")).encode()).hexdigest())
        ir = self._compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual([1, 2, 3], [n.span.line for n in face.nodes])
        self.assertEqual(card.oracle_text.splitlines(),
                         [card.oracle_text[n.span.start:n.span.end] for n in face.nodes])
        self.assertEqual("step.begin", face.nodes[-1].event)
        game = self._game()
        self.add(game.engine, self.queen)
        self.assertEqual("fixed-controller-monarch-upkeep-oracle-token-v1",
                         self._program(game).provenance["template_id"])

    def test_ginger_changed_text_and_missing_sibling(self):
        card = self.db.by_oracle_id(self.parent_id)
        lines = card.oracle_text.splitlines()
        for old, new in (("each upkeep", "each draw step"), ("you're", "a teammate is"),
                         ("Sacrifice Ginger", "Sacrifice another Ginger"), ("a Gingerbrute", "two Gingerbrute"),
                         ("Gingerbrute", "Gingerbread"), ("Food Golem", "Food Wizard")):
            with self.subTest(change=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", self._compile(changed).status)
        for i in range(3):
            truncated = replace(card, oracle_text="\n".join(lines[:i] + lines[i + 1:]))
            nodes = self._compile(truncated).faces[0].nodes
            self.assertNotEqual([1, 2, 3], [node.span.line for node in nodes])

    def test_ginger_cast_direct_and_redirected_entry(self):
        for counter in (False, True):
            game = self._game()
            card = self.add(game.engine, self.queen, zone="hand")
            scenario.prepare_checkpoint(self, game, card, mana={"C": 6})
            self.cast_for(game, "A", card)
            self.assertIsNone(game.state.monarch)
            if counter:
                self._counter(game)
                self.assertEqual(0, self.trigger_count(game, card))
                self.assertEqual("graveyard", card.zone)
                continue
            self.resolve_top(game)
            trigger, = game.state.stack
            self.assertEqual(("triggered_ability", "A"), (trigger.kind, trigger.controller))
            self.assertFalse(trigger.targets)
            self.assertIsNone(game.state.monarch)
            self.resolve_top(game)
            self.assertEqual("A", game.state.monarch)
            self.replay(game, load=True)
        for denied in (False, True):
            game = self._game()
            source = self.add(game.engine, self.queen, zone="graveyard")
            if denied:
                self.add(game.engine, "Grafdigger's Cage")
            game.engine.move_card(source.object_id, "battlefield", reason="return", semantic_events=True)
            self.prepare(game)
            self.assertEqual(int(not denied), self.trigger_count(game, source))
            self.assertEqual("graveyard" if denied else "battlefield", source.zone)

    def test_ginger_entry_control_removal_and_counter(self):
        for counter in (True, False):
            game = self._game()
            source = self.add(game.engine, self.queen, zone="hand")
            game.engine.move_card(source.object_id, "battlefield", controller="B", reason="put into play", semantic_events=True)
            self.prepare(game)
            item, = game.state.stack
            self.assertEqual(("A", "B"), (source.owner, item.controller))
            game.engine.move_card(source.object_id, "exile", reason="response")
            if counter:
                self._counter(game)
            else:
                self.resolve_top(game)
            self.assertEqual(None if counter else "B", game.state.monarch)

    def test_ginger_unique_public_designation_and_repeat(self):
        from quorune.rules.monarch_capability_shapes import (
            controller_monarch_condition_holds, controller_monarch_upkeep_condition,
        )

        game = self._game()
        self.assertIsNone(game.state.monarch)
        step, leaf = controller_monarch_upkeep_condition()["all"]
        self.assertEqual({"field": "step", "op": "eq", "value": "upkeep"}, step)
        self.assertFalse(controller_monarch_condition_holds(game.engine, leaf, "A"))
        with self.assertRaises(ValueError):
            controller_monarch_condition_holds(game.engine, {**leaf, "value": 1}, "A")
        for seat in ("B", "A", "A"):
            game.engine.become_monarch(seat, reason="designation")
            for controller in "ABCD":
                self.assertEqual(controller == seat, controller_monarch_condition_holds(game.engine, leaf, controller))
        self.assertEqual(2, sum(e.code == "monarch.change" for e in game.state.events))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertEqual("A", game.packet(principal, full=True)["state"]["game"]["monarch"])
        game.state.active_player = "A"
        game.state.phase_index, game.state.phase, game.state.step = 10, "ending", "end_step"
        game.engine._enter_step()
        self.assertEqual(1, len(game.state.stack))

    def test_ginger_simultaneous_monarch_entries(self):
        game = self._game()
        game.state.active_player = "A"
        cards = [self.add(game.engine, self.queen, seat=s, ref="queen-" + s, zone="hand") for s in "CA"]
        game.engine._move_cards_simultaneously([(c.object_id, "battlefield") for c in cards], reason="return")
        self.prepare(game)
        self.assertEqual(["A", "C"], [item.controller for item in game.state.stack])
        for seat in "CA":
            self.resolve_top(game)
            self.assertEqual(seat, game.state.monarch)

    def _end_step(self, active):
        game = self._game()
        game.engine.become_monarch("A", reason="designation")
        game.state.active_player = active
        game.state.phase_index, game.state.phase, game.state.step = 10, "ending", "end_step"
        game.engine._enter_step()
        return game

    def test_ginger_end_step_draw_after_transfer(self):
        self.assertFalse(self._end_step("B").state.stack)
        game = self._end_step("A")
        item, = game.state.stack
        self.assertEqual(("A", None), (item.controller, item.source_object_id))
        hands = [len(game.state.players[s].zones["hand"]) for s in "AB"]
        game.engine.become_monarch("B", reason="response")
        game.state.priority_player = None
        game.engine._prepare_stack_resolution()
        self.assertEqual([hands[0] + 1, hands[1]], [len(game.state.players[s].zones["hand"]) for s in "AB"])

    def _damage(self, *, lethal=False):
        from engine_advance_support import set_phase_step
        from quorune.model import CombatState

        game = self._game()
        attacker = self.add(game.engine, "Generic Bound Body", seat="C")
        game.engine.become_monarch("B", reason="designation")
        set_phase_step(game.engine, "A" if lethal else "C", "combat", "combat_damage")
        game.state.combat = CombatState(attackers={attacker.object_id: "B"}, attackers_declared=True,
                                        defending_players=["B"])
        if lethal:
            game.state.players["B"].life = 1
        game.engine._apply_combat_assignments([{"source": attacker.ref, "target": "B", "amount": 1}])
        return game

    def test_ginger_combat_transfer_and_noncombat_denial(self):
        game = self._damage()
        item, = game.state.stack
        self.assertEqual(("B", "B", None), (game.state.monarch, item.controller, item.source_object_id))
        game.state.priority_player = None
        game.engine._prepare_stack_resolution()
        self.assertEqual("C", game.state.monarch)
        game = self._game()
        game.engine.become_monarch("B", reason="designation")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        scenario.prepare_checkpoint(self, game, bolt, mana={"R": 1})
        self.cast_for(game, "A", bolt, ["B"])
        self.resolve_top(game)
        self.assertEqual((37, "B", []), (game.state.players["B"].life, game.state.monarch, game.state.stack))

    def test_ginger_departing_active_and_inactive_holder(self):
        game = self._game()
        game.state.active_player = "A"
        game.engine.become_monarch("B", reason="designation")
        for departing, successor in (("B", "A"), ("A", "C")):
            game.engine._eliminate_players([departing], reason="loss")
            self.assertEqual(successor, game.state.monarch)

    def test_ginger_lethal_damage_removes_transfer(self):
        game = self._damage(lethal=True)
        game.engine._stabilize()
        self.assertNotIn("B", game.engine.active_seats)
        self.assertFalse(any(item.controller == "B" for item in game.state.stack))
        self.assertEqual("A", game.state.monarch)


    def test_ginger_oracle_child_binding_without_model(self):
        game = self._game()
        self.assertFalse(any(c.oracle_id == self.child_id for c in game.state.cards.values()))
        programs = tuple(game.engine.semantics.programs_for_oracle(self.child_id))
        self.assertEqual(2, sum(p.event == "activate" and p.active_zone == "battlefield" for p in programs),
                         [(p.event, p.active_zone, p.ability_id) for p in programs])
        for p in programs:
            self.assertTrue(game.engine.semantic_program_is_current_trusted(p), p.ability_id)
        game, token = self._created()
        self.assertEqual(self.child_id, token.oracle_id)
        self.assertFalse(any(c.oracle_id == self.child_id and not c.is_token for c in game.state.cards.values()))


    def test_ginger_own_opponent_extra_and_skipped_upkeeps(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        for seat in ("A", "B"):
            game, source = self._upkeep(seat=seat)
            self.assertEqual(1, self.trigger_count(game, source))
            self.resolve_top(game)
            self.assertEqual(["A"], [t.controller for t in self._tokens(game)])
            self.until(game, lambda g: g.state.phase == "precombat_main")
            game.engine.turn_steps.schedule_beginning_step(seat, "upkeep", controller_only=True)
            self.until(game, lambda g: g.state.step == "upkeep")
            self.assertEqual(1, self.trigger_count(game, source))
            self.resolve_top(game)
            self.assertEqual(2, len(self._tokens(game)))
        game = self._game()
        source = self.add(game.engine, self.queen)
        game.engine.become_monarch("A", reason="prior turn")
        self.prepare(game)
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
        _advance_through_cleanup(self, game, lambda g: g.state.active_player == "B" and g.state.step == "draw")
        self.assertFalse(self._tokens(game))
        self.assertEqual(0, self.trigger_count(game, source))

    def test_ginger_no_monarch_late_monarch_and_absent_source(self):
        for holder, zone in ((None, "battlefield"), ("C", "battlefield"), ("A", "hand"), ("A", "exile")):
            game, source = self._upkeep(holder=holder, zone=zone)
            game.engine.become_monarch("A", reason="late designation")
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertFalse(self._tokens(game))
        game = self._game()
        source = self.add(game.engine, self.queen)
        source.phased_out = True
        game.engine.become_monarch("A", reason="prior turn")
        self.next_upkeep(game, "B")
        self.assertEqual(0, self.trigger_count(game, source))

    def test_ginger_simultaneous_upkeep_order(self):
        game = self._game()
        source = self.add(game.engine, self.queen)
        other = self.add(game.engine, self.queen, seat="B", ref="opposing-queen")
        delegate = self.add(game.engine, "Wharf Delegate", seat="B")
        game.engine.become_monarch("A", reason="prior turn")
        self.next_upkeep(game, "B")
        self.assertEqual((1, 0), (self.trigger_count(game, source), self.trigger_count(game, other)))
        self.assertEqual([delegate.object_id, source.object_id], [i.source_object_id for i in game.state.stack])
        self.resolve_top(game)
        self.assertEqual(["A"], [t.controller for t in self._tokens(game)])
        self.resolve_top(game)
        self.assertCountEqual(["A", "B"], [t.controller for t in self._tokens(game)])
        self.replay(game, load=True)

    def test_ginger_monarch_loss_and_regain(self):
        for regain in (False, True):
            game, source = self._upkeep(seat="B")
            self.assertEqual(1, self.trigger_count(game, source))
            game.engine.become_monarch("C", reason="response")
            if regain:
                game.engine.become_monarch("A", reason="second response")
            self.resolve_top(game)
            self.assertEqual(int(regain), len(self._tokens(game)), "Recheck the resolving controller")

    def test_ginger_source_blink_theft_and_departure(self):
        from engine_advance_support import clear_engine_priority

        for response in ("blink", "theft", "exile"):
            game, source = self._upkeep(seat="B")
            original = source.logical_object_id
            if response == "theft":
                game.engine.change_control(source.object_id, "C", reason=response)
            else:
                game.engine.move_card(source.object_id, "exile", reason=response)
                if response == "blink":
                    game.engine.move_card(source.object_id, "battlefield", reason=response, semantic_events=True)
                    self.assertNotEqual(original, source.logical_object_id)
                    # A fresh entry trigger must be placed before the next priority window.
                    clear_engine_priority(game.engine, clear_passes=True)
                    game.engine._grant_priority(game.state.active_player)
                    game.engine.pump()
                    self.assertEqual(2, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
            token, = self._tokens(game)
            self.assertEqual(("A", "A"), (token.owner, token.controller))

    def test_ginger_copied_and_countered_upkeep(self):
        for holder in ("A", "C"):
            game, _ = self._upkeep(seat="B")
            game.engine._copy_stack_item(controller="C", target=game.state.stack[-1], targets=[],
                                         target_groups={}, reason="copy upkeep")
            game.engine.become_monarch(holder, reason="response")
            self.resolve_top(game)
            self.assertEqual(["C"] if holder == "C" else [], [t.controller for t in self._tokens(game)])
            self._counter(game)
            self.assertFalse(game.state.stack)
            self.assertEqual(int(holder == "C"), len(self._tokens(game)))

    def test_ginger_missing_stale_or_substituted_child(self):
        from quorune.errors import GameRuleError
        from quorune.fixed_token_production import oracle_reference_token_effect
        from quorune.record import authoritative_state_hash
        from quorune.token_creation_identity import TokenCreationError

        game = self._game()
        child = self.db.by_oracle_id(self.child_id)
        effect = oracle_reference_token_effect()
        for fault_index, (owner, method, change) in enumerate((
            (game.engine.card_db, "by_oracle_id", {"side_effect": KeyError(self.child_id)}),
            (game.engine.card_db, "by_oracle_id", {"return_value": replace(child, oracle_text="Haste")}),
            (game.engine.card_db, "by_oracle_id", {"return_value": replace(child, oracle_id=self.parent_id)}),
            (game.engine.card_db, "search_card_names", {"return_value": [child, child]}),
            (game.engine.card_db, "rulings", {"return_value": []}),
            (game.engine.semantics, "programs_for_oracle", {"return_value": ()}),
            (game.engine, "semantic_program_is_current_trusted", {"return_value": False}),
        )):
            with self.subTest(method=method, fault_index=fault_index), patch.object(owner, method, **change):
                before = authoritative_state_hash(game.state)
                with self.assertRaises(GameRuleError) as denied:
                    game.engine.create_token("A", name=effect["name"], characteristics=effect["characteristics"])
                self.assertIsInstance(denied.exception.__cause__, TokenCreationError)
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_ginger_name_cost_types_stats_and_abilities(self):
        game, token = self._created()
        self.assertEqual(("Gingerbrute", self.child_id, "A", "A", False),
                         (token.printed_name, token.oracle_id, token.owner, token.controller, token.tapped))
        data = game.engine._effective_card_data(token)
        self.assertEqual(("{1}", "1", "1"), (data["mana_cost"], data["power"], data["toughness"]))
        self.assertEqual(1, game.engine.card_record(token).mana_value)
        self.assertEqual("Artifact Creature — Food Golem", data["type_line"].removeprefix("Token "))
        self.assertFalse(data["colors"])
        self.assertIn("haste", game.engine._combat_keywords(token))
        self.assertEqual(2, len(self._offers(game, token)))

    def test_ginger_copied_token_retains_base_only(self):
        game, token = self._created()
        blocker = self.add(game.engine, "Generic Bound Body", seat="B")
        token.counters["+1/+1"] = 2
        self._activate(game, token, evasion=True)
        self.resolve_top(game)
        game.engine.create_token("A", name="", copy_of=token.ref)
        copy, = [t for t in self._tokens(game) if t.object_id != token.object_id]
        self.assertEqual("Gingerbrute", copy.printed_name)
        self.assertFalse(copy.counters)
        self.assertEqual(1, game.engine._numeric_stat(copy.object_id, "power"))
        self.assertIn("haste", game.engine._combat_keywords(copy))
        self.assertFalse(game.engine._can_block(token, blocker)[0])
        self.assertTrue(game.engine._can_block(copy, blocker)[0])

    def test_ginger_quantity_replacement_and_distinct_entries(self):
        game, _ = self._upkeep(extra="Parallel Lives")
        with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as events:
            self.resolve_top(game)
        tokens = self._tokens(game)
        self.assertEqual(2, len({t.logical_object_id for t in tokens}))
        self.assertEqual(2, sum(call.args[0] == "permanent.enter" for call in events.call_args_list))
        for token in tokens:
            self.assertEqual(("A", self.child_id), (token.controller, token.oracle_id))
            self.assertIn("haste", game.engine._combat_keywords(token))
        self.replay(game, load=True)

    def test_ginger_prohibited_creation_and_no_phantom_events(self):
        from quorune.token_creation import ResolvedTokenSpecs

        game, _ = self._upkeep()
        # Exercise the zero-result boundary downstream of replacement adjudication.
        with patch("quorune.token_creation._resolved_token_specs", return_value=ResolvedTokenSpecs((), (), ())) as deny:
            with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as events:
                self.resolve_top(game)
        deny.assert_called_once()
        self.assertFalse(self._tokens(game))
        self.assertFalse(any(e.code == "token.create" for e in game.state.events))
        self.assertFalse(any(c.args[0] in {"token.created", "permanent.enter", "creature.enter"}
                             for c in events.call_args_list))

    def test_ginger_immediate_attack_and_tap(self):
        game, token = self._created()
        self.attack(game, [(token, "B")])
        self.assertEqual("B", game.state.combat.attackers[token.object_id])
        game, token = self._created()
        self._activate(game, token)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertFalse(self._tokens(game))

    def test_ginger_loss_and_restoration_of_haste(self):
        from quorune.haste import summoning_sickness_prohibits_attack, summoning_sickness_prohibits_tap_or_untap_cost

        game, token = self._created()
        suppression = self.add(game.engine, "Dress Down", seat="B")
        for expected in (True, False):
            self.assertEqual(expected, summoning_sickness_prohibits_attack(game.engine, token))
            self.assertEqual(expected, summoning_sickness_prohibits_tap_or_untap_cost(game.engine, token))
            if expected:
                game.engine.move_card(suppression.object_id, "graveyard", reason="restore abilities")

    def test_ginger_evasion_cost_timing_and_counter(self):
        for counter in (True, False):
            game, token = self._created(mana=1)
            blocker = self.add(game.engine, "Generic Bound Body", seat="B")
            self._activate(game, token, evasion=True)
            self.assertFalse(token.tapped)
            self.assertEqual(0, game.state.players["A"].mana_pool["C"])
            self.assertTrue(game.engine._can_block(token, blocker)[0])
            if counter:
                self._counter(game)
            else:
                self.resolve_top(game)
            self.assertEqual(counter, game.engine._can_block(token, blocker)[0])

    def test_ginger_live_haste_and_mixed_blockers(self):
        game, token = self._created()
        ordinary = self.add(game.engine, "Generic Bound Body", seat="B", ref="ordinary")
        fast = self.add(game.engine, "Generic Bound Body", seat="B", ref="fast")
        haste = self.add(game.engine, "Expedite", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        self._activate(game, token, evasion=True)
        self.resolve_top(game)
        self.assertFalse(game.engine._can_block(token, fast)[0])
        self.cast_for(game, "B", haste, [fast.ref])
        self.resolve_top(game)
        self.assertTrue(game.engine._can_block(token, fast)[0], "Read current blocker haste")
        self.attack(game, [(token, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self._deny(game, {"action_id": "block", "blocks": {ordinary.ref: token.ref, fast.ref: token.ref}}, "pilot:B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {fast.ref: token.ref}})
        self.assertEqual([fast.object_id], game.state.combat.blockers[token.object_id])

    def test_ginger_restriction_expiry_and_incarnation(self):
        game, token = self._created()
        blocker = self.add(game.engine, "Generic Bound Body", seat="B")
        self._activate(game, token, evasion=True)
        self.resolve_top(game)
        self.assertFalse(game.engine._can_block(token, blocker)[0])
        _advance_through_cleanup(self, game, lambda g: g.state.active_player == "B")
        self.assertTrue(game.engine._can_block(token, blocker)[0])
        game, token = self._created()
        blocker = self.add(game.engine, "Generic Bound Body", seat="B")
        self._activate(game, token, evasion=True)
        game.engine.move_card(token.object_id, "exile", reason="response")
        replacement = self.add(game.engine, "Gingerbrute", ref="replacement")
        self.resolve_top(game)
        self.assertTrue(game.engine._can_block(replacement, blocker)[0])


    def _queen_ready(self, *, mana=2, sick=False, tapped=False, seat="A", double=False):
        game = self._game()
        queen = self.add(game.engine, self.queen, seat=seat)
        queen.tapped = tapped
        queen.acquired_control_turn_count = game.state.players[seat].turns_begun if sick else -1
        if double:
            self.add(game.engine, "Boon Reflection")
        scenario.prepare_checkpoint(self, game, queen, mana={"C": mana})
        return game, queen

    def test_ginger_ginger_payment_legality(self):
        for options in ({"mana": 1}, {"tapped": True}, {"sick": True}, {"seat": "B"}):
            with self.subTest(options=options):
                game, queen = self._queen_ready(**options)
                self.assertFalse(self._offers(game, queen))
                self.assertNotIn("haste", game.engine._combat_keywords(queen))
        game, queen = self._queen_ready()
        other = self.add(game.engine, "Gingerbrute")
        self._deny(game, {**self._command(game, queen), "cost_cards": [other.ref]})
        self.assertEqual(("battlefield", "battlefield"), (queen.zone, other.zone))

    def _gain(self, *, child, double, counter):
        if child:
            game, source = self._created(mana=2, extra="Boon Reflection" if double else None)
        else:
            game, source = self._queen_ready(double=double)
        self._activate(game, source)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual("outside" if child else "graveyard", game.state.cards[source.object_id].zone)
        if counter:
            self._counter(game)
        else:
            self.resolve_top(game)
        expected = (3 if child else 6) * (2 if double else 1)
        self.assertEqual(40 if counter else 40 + expected, game.state.players["A"].life)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertNotEqual("battlefield", game.state.cards[source.object_id].zone)

    def test_ginger_ginger_sacrifice_gain_six_and_counter(self):
        for double, counter in ((False, False), (True, False), (False, True)):
            self._gain(child=False, double=double, counter=counter)

    def test_ginger_token_gain_three_replacement_and_counter(self):
        for double, counter in ((False, False), (True, False), (False, True)):
            self._gain(child=True, double=double, counter=counter)

    def test_ginger_token_food_cost_and_cessation(self):
        game, token = self._created(mana=1)
        self.assertEqual(1, len(self._offers(game, token)))
        self._command(game, token, evasion=True)
        game, token = self._created()
        other = self.add(game.engine, "Gingerbrute")
        command = self._command(game, token)
        self._deny(game, {**command, "cost_cards": [other.ref]})
        game.state.cards[token.object_id].tapped = True
        self._deny(game, command)
        game, token = self._created()
        paid = self._activate(game, token)
        self.assertEqual("outside", game.state.cards[token.object_id].zone)
        self._deny(game, paid)
        self.resolve_top(game)
        self.assertEqual(43, game.state.players["A"].life)

    def test_ginger_offers_and_wrong_principal(self):
        game, token = self._created()
        self.assertEqual(2, len(self._offers(game, token)))
        for evasion in (True, False):
            command = self._command(game, token, evasion=evasion)
            for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                self._deny(game, command, principal)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.resolve_top(game)
        self.assertEqual(43, game.state.players["A"].life)

    def test_ginger_stale_duplicate_and_forged_commands(self):
        game, token = self._created()
        command = self._command(game, token)
        for forged in ({"targets": ["B"]}, {"controller": "C"}, {"copied_from_stack": "S1"},
                       {"effects": [{"op": "draw", "amount": 5}]}, {"action_id": command["action_id"] + "!"}):
            self._deny(game, {**command, **forged})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self._deny(game, command)
        self.resolve_top(game)
        self._deny(game, command)

    def test_ginger_public_tokens_and_private_draw(self):
        game, token = self._created()
        hand = set(game.state.players["A"].zones["hand"])
        self.until(game, lambda g: g.state.step == "end_step" and bool(g.state.stack))
        self.resolve_top(game)
        drawn, = set(game.state.players["A"].zones["hand"]) - hand
        ref = game.state.cards[drawn].ref
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertEqual("A", packet["state"]["game"]["monarch"])
            self.assertIn(token.ref, json.dumps(packet["state"]["players"]["A"]["bf"]))
            self.assertEqual(principal == "pilot:A", ref in json.dumps(packet))
            if principal not in game.pending_principals():
                self.assertIsNone(packet["decision"])

    def test_ginger_pending_resume_and_exact_replay(self):
        game = self._game()
        crown = self.add(game.engine, "Sudden Proclamation", zone="hand")
        game.engine.become_monarch("B", reason="prior turn")
        scenario.prepare_checkpoint(self, game, crown)
        self.cast_for(game, "A", crown)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.replay(game, load=True)
        game, _ = self._upkeep()
        game = self.replay(game, load=True)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        token, = self._tokens(game)
        scenario.prepare_checkpoint(self, game, mana={"C": 5})
        queen = next(c for c in game.state.cards.values() if c.oracle_id == self.parent_id)
        for card, evasion in ((token, True), (token, False), (queen, False)):
            self._activate(game, game.state.cards[card.object_id], evasion=evasion)
            game = self.replay(game, load=True)
            self.resolve_top(game)
            game = self.replay(game, load=True)
        self.assertEqual(49, game.state.players["A"].life)

    def test_ginger_rollback_after_payment_and_partial_creation(self):
        from quorune import token_creation
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        from quorune.rules.activation import commit

        game, queen = self._queen_ready()
        command = self._command(game, queen)
        pay_source = commit._commit_source_cost
        observed = []

        def interrupt_payment(*args, **kwargs):
            pay_source(*args, **kwargs)
            observed.append(game.state.cards[queen.object_id].zone)
            raise GameRuleError("Interrupted paid sacrifice")

        with patch.object(commit, "_commit_source_cost", side_effect=interrupt_payment):
            self._deny(game, command)
        self.assertEqual(["graveyard"], observed)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.resolve_top(game)
        self.assertEqual(46, game.state.players["A"].life)
        game, _ = self._upkeep(extra="Parallel Lives")
        create = token_creation._commit_token_object

        def interrupt_entry(*args, **kwargs):
            create(*args, **kwargs)
            observed.append(len(self._tokens(game)))
            raise GameRuleError("Interrupted first creation")

        with patch.object(token_creation, "_commit_token_object", side_effect=interrupt_entry):
            for _ in range(8):
                before = authoritative_state_hash(game.state)
                result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                if not result.ok:
                    self.assertIn("Interrupted first creation", result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    break
        self.assertEqual(["graveyard", 1], observed)
        self.assertFalse(self._tokens(game))
        self.resolve_top(game)
        self.assertEqual(2, len(self._tokens(game)))

    def test_ginger_dependency_and_descriptor_withdrawal(self):
        from quorune.rules.monarch_capability_shapes import (
            CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES, controller_monarch_upkeep_condition,
            controller_monarch_upkeep_dependencies, recheck_controller_monarch_upkeep,
        )

        game, _ = self._upkeep()
        program = self._program(game)
        self.assertTrue(set(CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES) <= set(program.capability_dependencies))
        for capability in CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES:
            deps = tuple(c for c in program.capability_dependencies if c != capability)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], capability)
        bad_leaf = controller_monarch_upkeep_condition()
        bad_leaf["all"][1]["value"] = 1
        for mutation in ({"event": "step.end"}, {"event_condition": bad_leaf}, {"event_condition": {}},
                         {"active_zone": "graveyard"}, {"target_schema": {}}, {"effects": ()},
                         {"effects": ({**program.effects[0], "quantity": True},)},
                         {"effects": ({**program.effects[0], "controller": "B"},)},
                         {"effects": ({**program.effects[0], "characteristics": {"power": "6"}},)}):
            with self.assertRaises(ValueError):
                controller_monarch_upkeep_dependencies(replace(program, **mutation))
        context = game.state.stack[-1].context
        for mutation in ({"event": "step.end"}, {"step": "draw"}, {"player": "unknown"},
                         {"intervening_condition_controller": "C"}, {"copied_from_stack": True}):
            with self.assertRaises(ValueError):
                recheck_controller_monarch_upkeep(game.engine, program, {**context, **mutation}, "A")

    def test_ginger_intervening_and_blocker_mutants(self):
        from quorune.rules import monarch_capability_shapes
        from quorune.engine import CommanderEngine

        self.test_ginger_monarch_loss_and_regain()
        with patch.object(monarch_capability_shapes, "recheck_controller_monarch_upkeep", return_value=True):
            with self.assertRaisesRegex(AssertionError, "Recheck the resolving controller"):
                self.test_ginger_monarch_loss_and_regain()
        self.test_ginger_live_haste_and_mixed_blockers()
        original = CommanderEngine._matches_declaration_predicate

        def printed_only(host, card, predicate, *, source):
            if "haste" in predicate.keywords_none:
                return "Haste" not in host.card_record(card).keywords
            return original(host, card, predicate, source=source)

        with patch.object(CommanderEngine, "_matches_declaration_predicate", printed_only):
            with self.assertRaisesRegex(AssertionError, "Read current blocker haste"):
                self.test_ginger_live_haste_and_mixed_blockers()

    def test_ginger_literal_food_and_shared_owner_regressions(self):
        from quorune.rules.entry_pay_life_counters import LINKED_DEPENDENCIES, linked_token_effect
        from quorune.rules.monarch_capability_shapes import (
            controller_monarch_upkeep_dependencies, opponent_monarch_upkeep_condition,
            opponent_monarch_upkeep_dependencies,
        )
        from quorune.rules.token_creation_capability_shapes import token_definition_payload_dependencies
        from test_fixed_choose_one_modal_spells import fatehold_record

        game, _ = self._upkeep()
        program = self._program(game)
        food = {"op": "create_token", "name": "Food", "controller": "$controller", "quantity": 1}
        for effect in (food, linked_token_effect()):
            with self.assertRaises(ValueError):
                controller_monarch_upkeep_dependencies(replace(program, effects=(effect,)))
        with self.assertRaises(ValueError):
            controller_monarch_upkeep_dependencies(replace(program, event_condition=opponent_monarch_upkeep_condition()))
        self.assertEqual((), opponent_monarch_upkeep_dependencies(program))
        self.assertEqual(LINKED_DEPENDENCIES, token_definition_payload_dependencies(linked_token_effect()))
        result = self._compile(fatehold_record())
        self.assertEqual("exact", result.status)
        self.assertIn("choice.modal.fixed_nonrepeating", result.faces[0].nodes[0].capability_closure)
