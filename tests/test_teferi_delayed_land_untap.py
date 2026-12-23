"""Native loyalty, delayed land choice and replay for the original planeswalker."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.untargeted_untap_templates import draw_then_next_end_step_untap_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.delayed_land_untap import CAPABILITY, delayed_land_untap_runtime_dependencies
from scripts.build_test_database import build_fixture_database


TEFERI = "Teferi, Hero of Dominaria"


class TeferiDelayedLandUntapTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "deferred-untap.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        selection = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "targeted-opponent-protection-cards.json": {"Ancient Den"},
            "turn-life-loss-recovery-cards.json": {"Forest", "Mountain", "Plains", "Sol Ring", "Stifle"},
            "command-graveyard-cast-grant-cards.json": {"Hero's Downfall"},
            "hand-library-redraw-cards.json": {"Naturalize"},
            "spree-mode-cost-cards.json": {"Return the Favor"},
        }
        support = Path(cls.temporary.name) / "existing-support.json"
        cards, rulings = [], []
        for fixture, names in selection.items():
            data = json.loads((fixtures / fixture).read_bytes())
            rows = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in rows} == names
            oracle_ids = {row["oracle_id"] for row in rows}
            cards.extend(rows)
            rulings.extend(row for row in data["rulings"] if row["oracle_id"] in oracle_ids)
        support.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
        build_fixture_database([support, fixtures / "next-end-step-land-untap-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Delayed land untap", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def card(self, game, card):
        return game.state.cards[card.object_id]

    def add_source(self, game):
        source = self.add(game.engine, TEFERI)
        source.counters["loyalty"] = 4
        self.assert_closed(game, source)
        return source

    def land(self, game, ref, *, seat="A", name="Plains", tapped=True):
        card = self.add(game.engine, name, seat=seat, ref=ref)
        card.tapped = tapped
        return card

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def activate(self, game, source):
        ability, = [row for row in game.engine._activated_abilities(source) if row.loyalty_delta == 1]
        self.accept(game, "A", {"action_id": f"activate:{source.ref}:{ability.ability_id}"})
        self.assertEqual(5, self.card(game, source).counters["loyalty"])
        item, = game.state.stack
        self.assertEqual(("activated_ability", "A", [], source.object_id),
                         (item.kind, item.controller, item.targets, item.source_object_id))
        return item

    def end_step(self, game, delayed):
        self.until(game, lambda current: any(
            item.context.get("delayed_trigger_ref") == delayed.ref for item in current.state.stack
        ))
        self.assertEqual("end_step", game.state.step)
        item, = [row for row in game.state.stack if row.context.get("delayed_trigger_ref") == delayed.ref]
        self.assertEqual(("triggered_ability", "A", [], delayed.source_object_id),
                         (item.kind, item.controller, item.targets, item.source_object_id))
        current, = [row for row in game.state.delayed_triggers if row.ref == delayed.ref]
        self.assertFalse(current.active)
        return item

    def choice(self, game, actor):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        payload = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]
        return [row["id"] for row in payload["objects"]]

    def test_actual_paid_draw_then_one_live_foreign_land_choice_after_source_departure(self):
        game = self.session(173101)
        source = self.add_source(game)
        own = self.land(game, "teferi-own-land")
        foreign = self.land(game, "teferi-foreign-land", seat="B")
        removed = self.land(game, "teferi-removed-land", seat="B", name="Ancient Den")
        late = self.add(game.engine, "Plains", zone="hand", ref="teferi-late-land")
        green = self.land(game, "teferi-response-forest", seat="C", name="Forest", tapped=False)
        ring = self.add(game.engine, "Sol Ring", seat="C")
        kill = self.add(game.engine, "Hero's Downfall", zone="hand", seat="B")
        answer = self.add(game.engine, "Naturalize", zone="hand", seat="C")
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        drawn_id = game.state.players["A"].zones["library"][-1]
        incarnation = source.logical_object_id
        self.activate(game, source)
        self.assertIn(drawn_id, game.state.players["A"].zones["library"])
        self.assertFalse(game.state.delayed_triggers)
        self.cast_for(game, "B", kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.card(game, source).zone)
        self.assertIsNone(self.resolve(game))
        self.assertIn(drawn_id, game.state.players["A"].zones["hand"])
        self.assertNotIn(game.state.cards[drawn_id].ref, json.dumps(game.packet("pilot:B", full=True)))
        delayed, = game.state.delayed_triggers
        self.assertEqual(incarnation, delayed.source_logical_object_id)
        self.assertTrue(delayed.once)
        self.assertTrue(all(self.card(game, land).tapped for land in (own, foreign, removed)))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        land_play, = [row for row in actions if row.get("card") == late.ref and row["kind"] == "play_land"]
        self.accept(game, "A", {"action_id": land_play["id"]})
        self.assertEqual("battlefield", self.card(game, late).zone)
        game = self.replay(game, load=True)
        self.end_step(game, delayed)
        self.cast_for(game, "C", answer, [removed.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.card(game, removed).zone)
        self.assertTrue(self.card(game, green).tapped)
        self.assertTrue(self.card(game, ring).tapped)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(sorted([own.ref, foreign.ref, late.ref, green.ref]), self.choice(game, "A"))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.reject(game, "B", {"action_id": "choose", "objects": [foreign.ref]})
        self.reject(game, "A", {"action_id": "choose", "objects": [removed.ref]})
        self.reject(game, "A", {"action_id": "choose", "objects": [own.ref, own.ref]})
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": "choose", "objects": [own.ref, foreign.ref]})
        self.assertFalse(self.card(game, own).tapped)
        self.assertFalse(self.card(game, foreign).tapped)
        self.assertFalse(any(row.active for row in game.state.delayed_triggers))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_zero_and_copied_delayed_ability_uses_its_resolving_controller(self):
        game = self.session(173103)
        source = self.add_source(game)
        own = self.land(game, "teferi-choice-declined")
        lands = [self.land(game, f"teferi-copy-mountain-{index}", seat="B", name="Mountain", tapped=False)
                 for index in range(3)]
        other = self.land(game, "teferi-copy-foreign-land", seat="C")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.activate(game, source)
        self.assertIsNone(self.resolve(game))
        delayed, = game.state.delayed_triggers
        item = self.end_step(game, delayed)
        self.priority(game, "B")
        self.accept(game, "B", {"action_id": f"cast:{favor.ref}", "modes": ["mode_1"],
                                "targets": [item.ref], "pay": "auto"})
        self.resolve_top(game)
        copy = game.state.stack[-1]
        self.assertEqual(("triggered_ability", "B", item.ref),
                         (copy.kind, copy.controller, copy.context.get("copied_from_stack")))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(sorted([own.ref, other.ref, *(land.ref for land in lands)]), self.choice(game, "B"))
        game = self.replay(game, load=True)
        self.accept(game, "B", {"action_id": "choose", "objects": [other.ref]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choice(game, "A")
        self.accept(game, "A", {"action_id": "choose", "objects": []})
        self.assertTrue(self.card(game, own).tapped)
        self.assertFalse(self.card(game, other).tapped)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_countered_paid_activation_does_not_draw_or_schedule(self):
        game = self.session(173104)
        source = self.add_source(game)
        answer = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        hand_before = tuple(game.state.players["A"].zones["hand"])
        item = self.activate(game, source)
        self.cast_for(game, "B", answer, [item.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, self.card(game, source).counters["loyalty"])
        self.assertEqual(hand_before, tuple(game.state.players["A"].zones["hand"]))
        self.assertEqual([], game.state.delayed_triggers)
        self.replay(game, load=True)

    def test_runtime_rejects_early_choice_changed_scope_and_missing_draw(self):
        game = self.session(173105)
        source = self.add_source(game)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CAPABILITY in row.capability_dependencies]
        self.assertTrue(delayed_land_untap_runtime_dependencies(program))
        draw, delayed = program.effects
        for changed in ((delayed,), (delayed, draw), (draw, {**delayed, "once": False}),
                        (draw, {**delayed, "condition": {"phase": "ending", "step": "cleanup"}})):
            with self.assertRaises(ValueError):
                delayed_land_untap_runtime_dependencies(replace(program, effects=changed))
        for altered in (
            "Draw a card. Untap up to two lands.",
            "Draw a card. At the beginning of your next end step, untap up to two lands.",
            "Draw a card. At the beginning of the next end step, untap up to two target lands.",
        ):
            self.assertIsNone(draw_then_next_end_step_untap_template(altered))
