"""Native grouped loyalty and static command step participation."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, set_fixture_turn
from inherited_composition_fixture import InheritedNativeFixture
from quorune import untap_step_coordination
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import CompiledEmblemSpec, EMBLEM_PROGRAM_ANNOTATION
from quorune.emblems import create_compiled_emblem
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.grouped_controller_tap_state import CAPABILITY as GROUPED, grouped_loyalty_runtime_dependencies
from quorune.semantic_runtime.command_step_emblems import DRAW_EVENT, UNTAP_EVENT, command_step_program_dependencies
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


SUNSET = "Teferi, Who Slows the Sunset"


class SunsetTurnStepTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        selection = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "activation-result-views-cards.json": {"Ornithopter"},
            "ability-source-counter-cards.json": {"Sol Ring"},
            "targeted-opponent-protection-cards.json": {"Ancient Den"},
            "activation-restriction-material-cards.json": {"Plains", "Murder"},
            "hand-library-redraw-cards.json": {"Naturalize"},
            "activated-self-transform-cards.json": {"Word of Seizing"},
            "draw-discard-replacement-cards.json": {"Abundance"},
            "sylvan-library-cards.json": {"Sylvan Library"},
            "event-player-fixed-damage-cards.json": {"Underworld Dreams"},
            "discard-result-negative-offset-cards.json": {"Narset, Parter of Veils"},
            "static-step-skip-cards.json": {"Infernal Sovereign"},
        }
        cards, rulings = [], []
        for name, names in selection.items():
            data = json.loads((fixtures / name).read_bytes())
            rows = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in rows} == names
            ids = {row["oracle_id"] for row in rows}
            cards.extend(rows)
            rulings.extend(row for row in data["rulings"] if row["oracle_id"] in ids)
        support = local / "existing-support.json"
        support.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
        db = local / "sunset-step.sqlite3"
        build_fixture_database([support, fixtures / "sunset-turn-step-emblem-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Command turn steps", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def source(self, game, *, loyalty=4):
        source = self.add(game.engine, SUNSET)
        source.counters["loyalty"] = loyalty
        self.assert_closed(game, source)
        return source

    @staticmethod
    def card(game, card):
        return game.state.cards[card.object_id]

    def accept(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def stage(self, game, *, active="A", step="main"):
        self.prepare(game, active=active, actor=active)
        game.state.config.auto_pass_empty_priority = False
        game.state.current_turn = replace(game.state.current_turn, player=active)
        game.state.last_normal_turn_player = active
        set_fixture_turn(game.engine, 2)
        if step == "upkeep":
            game.engine.permissions.invalidate_current()
            game.state.pending_decision = None
            game.state.phase = "beginning"
            game.state.step = step
            game.state.phase_index = TURN_STEPS.index(("beginning", step))
            game.engine._grant_priority(active)
            game.engine.pump()

    def activate(self, game, source, loyalty, *, groups=None):
        ability, = [row for row in game.engine._activated_abilities(source) if row.loyalty_delta == loyalty]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}"}
        if groups is not None:
            command["targets"] = groups
        self.accept(game, "A", command)

    def until_native(self, game, predicate):
        for _ in range(200):
            if predicate(game):
                return
            pending = game.state.pending_decision
            self.assertIsNotNone(pending)
            seat, = pending.actors
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "cleanup.discard":
                ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]}
            else:
                self.assertEqual("combat.attackers", pending.kind)
                command = {"action_id": "attack", "attackers": {}}
            self.accept(game, seat, command)
        self.fail("Expected native step boundary was not reached")

    def emblems(self, game, source, *owners):
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        spec, = [CompiledEmblemSpec.from_dict(effect["emblem"]) for program in programs
                 for effect in program.effects if effect["op"] == "create_compiled_emblem"]
        return tuple(create_compiled_emblem(game.engine, owner, spec, reason="native step fixture") for owner in owners)

    @staticmethod
    def draws_since(game, after):
        return [event.actor for event in game.state.events if event.event_id > after and event.code == "card.draw"]

    def test_grouped_loyalty_deduplicates_each_role_and_uses_current_control(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                game = self.session(184100 + changed)
                source = self.source(game)
                dual = self.add(game.engine, "Ornithopter")
                dual.tapped = True
                land = self.add(game.engine, "Plains", seat="C")
                reply = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
                self.stage(game)
                game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
                self.checkpoint(game)
                self.activate(game, source, 1, groups={"artifact": [dual.ref], "creature": [dual.ref], "land": [land.ref]})
                self.assertEqual([dual.ref, dual.ref, land.ref], game.state.stack[0].targets)
                self.assertEqual(5, self.card(game, source).counters["loyalty"])
                if changed:
                    self.cast_for(game, "B", reply, [dual.ref])
                    self.resolve_top(game)
                    self.assertEqual("B", self.card(game, dual).controller)
                    self.assertFalse(self.card(game, dual).tapped)
                game = self.replay(game, load=True)
                after = game.state.event_sequence
                self.assertIsNone(self.resolve(game))
                self.assertEqual(changed, self.card(game, dual).tapped)
                self.assertTrue(self.card(game, land).tapped)
                self.assertEqual(42, game.state.players["A"].life)
                code = "permanent.tap" if changed else "permanent.untap"
                transitions = [event for event in game.state.events if event.event_id > after and event.code == code
                               and dual.object_id in event.changed_objects]
                self.assertEqual(1, len(transitions))
                self.replay(game, load=True)

    def test_zero_partial_and_all_illegal_original_groups(self):
        for index, scenario in enumerate(("zero", "partial", "all")):
            with self.subTest(scenario=scenario):
                game = self.session(184110 + index)
                source = self.source(game)
                artifact_land = self.add(game.engine, "Ancient Den", seat="B")
                other = self.add(game.engine, "Ornithopter", seat="C")
                answer = self.add(game.engine, "Naturalize", seat="B", zone="hand")
                self.stage(game)
                game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
                self.checkpoint(game)
                groups = {"artifact": [], "creature": [], "land": []}
                if scenario != "zero":
                    groups.update(artifact=[artifact_land.ref], land=[artifact_land.ref])
                if scenario == "partial":
                    groups["creature"] = [other.ref]
                self.activate(game, source, 1, groups=groups)
                if scenario != "zero":
                    self.cast_for(game, "B", answer, [artifact_land.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if scenario == "all" else 42, game.state.players["A"].life)
                self.assertEqual(scenario == "partial", self.card(game, other).tapped)
                self.assertEqual(5, self.card(game, source).counters["loyalty"])
                self.replay(game, load=True)

    def test_paid_ultimate_returns_the_emblem_and_opponent_untaps_are_one_batch(self):
        game = self.session(184120)
        source = self.source(game, loyalty=7)
        next_seat = game.state.turn_order[(game.state.turn_order.index("A") + 1) % len(game.state.turn_order)]
        other_seat = next(seat for seat in "BCD" if seat != next_seat)
        own = self.add(game.engine, "Sol Ring", ref="sunset-owner-untap")
        active = self.add(game.engine, "Sol Ring", seat=next_seat, ref="sunset-opponent-untap")
        unrelated = self.add(game.engine, "Sol Ring", seat=other_seat, ref="sunset-untap-outside")
        stunned = self.add(game.engine, "Plains", ref="sunset-stunned")
        for card in (own, active, unrelated, stunned):
            card.tapped = True
        stunned.counters["stun"] = 1
        self.stage(game)
        self.checkpoint(game)
        self.activate(game, source, -7)
        self.assertEqual("graveyard", self.card(game, source).zone)
        self.assertIsNone(self.resolve(game))
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        refs = CompiledEmblemSpec.from_dict(emblem.annotations[EMBLEM_PROGRAM_ANNOTATION])
        self.assertEqual((UNTAP_EVENT, DRAW_EVENT), tuple(ability.event for ability in refs.abilities))
        for principal in ("pilot:A", "spectator"):
            projected, = [row for row in game.packet(principal, full=True)["state"]["players"]["A"]["cmd"]
                          if row["id"] == emblem.ref]
            self.assertEqual(emblem.ref, projected["id"])
            self.assertEqual("Emblem", projected["t"])
            self.assertEqual("\n".join(ability.text for ability in refs.abilities), projected["o"])
        observed = []
        collect = untap_step_coordination.collect_trigger_items

        def observe(host, event, context, **kwargs):
            if event == "permanent.untap" and context.get("card") in {own.ref, active.ref}:
                observed.append((context["card"], self.card(game, own).tapped, self.card(game, active).tapped))
            return collect(host, event, context, **kwargs)

        with patch("quorune.untap_step_coordination.collect_trigger_items", side_effect=observe):
            self.until_native(game, lambda current: current.state.active_player == next_seat and current.state.step == "upkeep")
        self.assertEqual({(own.ref, False, False), (active.ref, False, False)}, set(observed))
        self.assertFalse(self.card(game, own).tapped)
        self.assertFalse(self.card(game, active).tapped)
        self.assertTrue(self.card(game, unrelated).tapped)
        self.assertTrue(self.card(game, stunned).tapped)
        self.assertEqual(0, self.card(game, stunned).counters.get("stun", 0))
        self.replay(game, load=True)

    def test_multiple_command_emblems_draw_in_apnap_before_normal_trigger_order(self):
        game = self.session(184125)
        source = self.source(game)
        self.emblems(game, source, "A", "A", "B", "C")
        library = self.add(game.engine, "Sylvan Library", seat="B")
        dreams = self.add(game.engine, "Underworld Dreams", seat="B")
        self.assert_closed(game, library)
        self.assert_closed(game, dreams)
        self.stage(game, active="B", step="upkeep")
        self.checkpoint(game)
        after = game.state.event_sequence
        expected = ["B", *(seat for seat in game.engine.apnap_order() for _ in range({"A": 2, "C": 1}.get(seat, 0)))]
        self.until_native(game, lambda current: current.state.pending_decision.kind == "trigger.order")
        self.assertEqual("draw", game.state.step)
        self.assertEqual(expected, self.draws_since(game, after))
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(4, len(rows))
        self.accept(game, "B", {"action_id": "order", "triggers": [row["id"] for row in rows]})
        self.assertEqual("B", game.state.priority_player)
        self.replay(game, load=True)

    def test_draw_replacements_hold_active_and_later_emblem_draws_before_priority(self):
        game = self.session(184130)
        source = self.source(game)
        self.emblems(game, source, "A", "C", "D")
        self.add(game.engine, "Abundance", seat="B", ref="sunset-active-replacement")
        turn_order = game.state.turn_order
        drawer = turn_order[(turn_order.index("B") + 1) % len(turn_order)]
        self.add(game.engine, "Abundance", seat=drawer, ref="sunset-emblem-replacement")
        self.stage(game, active="B", step="upkeep")
        self.checkpoint(game)
        after = game.state.event_sequence
        self.until_native(game, lambda current: current.state.pending_decision.kind == "draw.replacement")
        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertEqual([], self.draws_since(game, after))
        self.assertIsNone(game.state.priority_player)
        self.assertIsNone(game.packet("pilot:" + drawer, full=True)["decision"])
        game = self.replay(game, load=True)
        self.accept(game, "B", {"action_id": "choose", "choice": "draw"})
        self.assertEqual(("draw.replacement", [drawer]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        self.assertEqual(["B"], self.draws_since(game, after))
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        options = game.packet("pilot:" + drawer, full=True)["decision"]["ctx"]["options"]
        replacement, = [option["id"] for option in options if option["id"] != "draw"]
        self.accept(game, drawer, {"action_id": "choose", "choice": replacement})
        self.assertEqual("draw.library_kind", game.state.pending_decision.kind)
        self.assertEqual(["B"], self.draws_since(game, after))
        self.assertIsNone(game.state.priority_player)
        game = self.replay(game, load=True)
        top = game.state.players[drawer].zones["library"][-1]
        self.accept(game, drawer, {"action_id": "choose", "category": "land"})
        self.assertIn(top, game.state.players[drawer].zones["hand"])
        self.assertEqual([seat for seat in game.engine.apnap_order() if seat != drawer], self.draws_since(game, after))
        self.assertEqual("B", game.state.priority_player)
        self.replay(game, load=True)

    def test_skipped_draw_and_preexisting_prohibition_use_ordinary_draw_owners(self):
        for skip in (False, True):
            with self.subTest(skip=skip):
                game = self.session(184140 + skip)
                source = self.source(game)
                self.emblems(game, source, "A", "C")
                static = self.add(game.engine, "Infernal Sovereign" if skip else "Narset, Parter of Veils", seat="B")
                self.assert_closed(game, static)
                if not skip:
                    static.counters["loyalty"] = 5
                self.stage(game, active="B", step="upkeep")
                if not skip:
                    game.engine._begin_draw_sequence("A", 1, reason="prior draw this turn")
                self.checkpoint(game)
                after = game.state.event_sequence
                self.until_native(game, lambda current: current.state.step == ("main" if skip else "draw"))
                self.assertEqual([] if skip else ["B", "C"], self.draws_since(game, after))
                self.replay(game, load=True)

    def test_retained_active_draw_step_omits_departed_players_and_keeps_live_emblems(self):
        game = self.session(184150)
        source = self.source(game)
        self.emblems(game, source, "A", "B", "C", "D")
        self.stage(game, active="B", step="upkeep")
        game.engine._eliminate_players(("B", "D"), reason="native fixture departure")
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.engine._grant_priority(game.engine.apnap_order()[0])
        game.engine.pump()
        self.checkpoint(game)
        after = game.state.event_sequence
        self.until_native(game, lambda current: current.state.step == "draw")
        self.assertEqual("B", game.state.active_player)
        self.assertEqual(game.engine.apnap_order(), self.draws_since(game, after))
        self.assertFalse(game.state.players["D"].in_game)
        self.replay(game, load=True)

    def test_exact_static_command_and_grouped_shapes_reject_mutations(self):
        game = self.session(184160)
        source = self.source(game)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        grouped, = [program for program in programs if GROUPED in program.capability_dependencies]
        self.assertIn(GROUPED, grouped_loyalty_runtime_dependencies(grouped))
        with self.assertRaises(ValueError):
            grouped_loyalty_runtime_dependencies(replace(grouped, target_schema={**grouped.target_schema, "globally_distinct": True}))
        for program in programs:
            if program.event not in {DRAW_EVENT, UNTAP_EVENT}:
                continue
            self.assertTrue(command_step_program_dependencies(program))
            with self.assertRaises(ValueError):
                command_step_program_dependencies(replace(program, active_zone="battlefield"))
