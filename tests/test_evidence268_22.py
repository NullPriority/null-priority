"""November 2026 CR 702 boundary witnesses with the existing session fixtures."""
import json
import unittest
from pathlib import Path

from common import ROOT
from forecast_fixture import ForecastFixture
from quorune.carddb import CardDatabase
from quorune.convoke import ConvokeCandidate, canonical_mana_requirements, convoke_plans_for_selected
from quorune.forecast_model import FORECAST_REVEAL_FIELD
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from test_recovered265_02 import fixture


class KeywordBoundaries(unittest.TestCase):
    def test_convoke_cannot_spend_an_extra_body_after_reduction(self):
        red = ConvokeCandidate("A1", "object:a1", "object:a1@0", ("R",))
        blank = ConvokeCandidate("A2", "object:a2", "object:a2@0", ())
        full = canonical_mana_requirements({"R": 1, "GENERIC": 1})
        reduced = canonical_mana_requirements({"R": 1})
        free = canonical_mana_requirements({})
        plans = convoke_plans_for_selected(full, (blank, red))
        self.assertEqual(1, len(plans))
        self.assertEqual(free, plans[0].remaining_dict)
        self.assertEqual(plans, convoke_plans_for_selected(full, (red, blank)))
        self.assertFalse(convoke_plans_for_selected(reduced, (red, blank)))
        self.assertFalse(convoke_plans_for_selected(reduced, (blank,)))
        self.assertFalse(convoke_plans_for_selected(free, (red,)))
        self.assertEqual(free, convoke_plans_for_selected(reduced, (red,))[0].remaining_dict)

    def test_electromancer_cannot_convoke_the_generic_it_removed(self):
        from test_fixed_spell_cost_reductions import FixedSpellCostReductionRuntimeTests
        with fixture(FixedSpellCostReductionRuntimeTests) as f:
            s = f.session(2682250)
            reducer = f.add_card(s, name="Goblin Electromancer", ref="REDUCER", zone="battlefield")
            chord = f.add_card(s, name="Chord of Calling", ref="CHORD")
            s.state.players["B"].mana_pool["G"] = 3
            f.prepare_main(s)
            program = s.engine.semantics.get(f"{chord.oracle_id}:spell:front")

            def options(x, refs):
                return s.engine._cast_cost_options("B", chord, program,
                                                   response={"x": x, "convoke_cards": refs}, hint=False)

            paid, = options(2, [reducer.ref])
            self.assertEqual(1, paid["cost_reductions"][0]["count"])
            self.assertEqual(0, paid["requirements"]["GENERIC"])
            self.assertEqual(3, paid["requirements"]["G"])
            self.assertTrue(options(1, []))
            self.assertFalse(options(1, [reducer.ref]))
            self.assertFalse(reducer.tapped)

    def test_free_base_convoke_pays_only_net_off_turn_tax(self):
        from test_fixed_spell_cost_reductions import FixedSpellCostReductionRuntimeTests
        with fixture(FixedSpellCostReductionRuntimeTests) as f:
            s = f.session(2682251, players=4)
            engine = s.engine
            reducer = f.add_card(s, name="Goblin Electromancer", ref="REDUCER", zone="battlefield")
            tax = f.add_card(s, name="Public Caster Turn Tax Source Fixture", ref="TAX", zone="battlefield")
            chord = f.add_card(s, name="Chord of Calling", ref="CHORD")
            s.state.players["B"].mana_pool["C"] = 1
            f.prepare_main(s)
            program = engine.semantics.get(f"{chord.oracle_id}:spell:front")

            def options(refs):
                return engine._cast_cost_options("B", chord, program, hint=False,
                                                 force_without_mana_cost=True,
                                                 response={"x": 0, "convoke_cards": refs})

            self.assertFalse(options([reducer.ref]))
            engine.permissions.invalidate_current()
            s.state.pending_decision = None
            s.state.priority_player = None
            s.state.priority_passes = []
            s.state.active_player = "A"
            engine._grant_priority("B")
            engine.pump()
            paid, = options([reducer.ref])
            self.assertEqual(("without_mana_cost", "alternate"), (paid["id"], paid["kind"]))
            self.assertFalse(paid.get("additional_costs"))
            self.assertEqual(3, paid["cost_increases"][0]["count"])
            self.assertEqual(1, paid["cost_reductions"][0]["count"])
            self.assertEqual(1, paid["requirements"]["GENERIC"])
            self.assertEqual(1, sum(paid["requirements"].values()))
            self.assertEqual([reducer.ref], [c["candidate"]["ref"]
                                             for c in paid["convoke_payment"]["contributions"]])
            tax.phased_out = True
            engine.permissions.invalidate_current()
            self.assertFalse(options([reducer.ref]))
            self.assertFalse(reducer.tapped)

    def test_darkblast_exact_library_and_short_draw(self):
        from test_mill_rules import MillAmountReplacementTests
        with fixture(MillAmountReplacementTests) as f:
            for size in (3, 2):
                with self.subTest(size=size):
                    game = f.session(2682200 + size)
                    spell = f.add(game.engine, "Reach Through Mists", seat="B", zone="hand")
                    source = f.add(game.engine, "Darkblast", seat="B", zone="graveyard")
                    for card in (source, spell):
                        f.assert_closed(game, card)
                    f.truncate(game, "B", size)
                    library = list(game.state.players["B"].zones["library"])
                    self.assertEqual(size, len(library))
                    f.prepare(game, actor="B", active="B", mana={"U": 1})
                    f.checkpoint(game)
                    f.cast_for(game, "B", spell)
                    pending = f.resolve(game)
                    if size == 3:
                        self.assertEqual("draw.replacement", pending.kind)
                        for seat in "ACD":
                            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                        game = f.replay(game, load=True)
                        command = {"action_id": "choose", "choice": source.ref}
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:C", command).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        result = game.act("pilot:B", command)
                        self.assertTrue(result.ok, result.summary)
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                        self.assertFalse(game.state.players["B"].zones["library"])
                        self.assertTrue(all(game.state.cards[obj].zone == "graveyard" for obj in library))
                    else:
                        self.assertIsNone(pending)
                        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                        self.assertEqual("hand", game.state.cards[library[-1]].zone)
                        self.assertEqual(library[:-1], list(game.state.players["B"].zones["library"]))
                    self.assertTrue(game.state.players["B"].in_game)
                    f.replay(game, load=True)

    def test_stale_dredge_commit_cannot_partially_mill(self):
        from quorune.drawing.transaction import DrawError, _commit_dredge
        from test_draw_transaction_model import ORDER, DrawEventRequest, dredge_effect, prepare_draw_event
        from test_mill_rules import MillAmountReplacementTests
        with fixture(MillAmountReplacementTests) as f:
            game = f.session(2682205)
            card = f.add(game.engine, "Darkblast", seat="A", zone="graveyard")
            f.truncate(game, "A", 3)
            effect = dredge_effect(source_ref=card.ref, object_id=card.object_id,
                                   incarnation=card.zone_change_counter)
            event = prepare_draw_event(DrawEventRequest("draw:event:shrink", "A", 3),
                                       apnap_order=ORDER, effects=(effect,), selections=(effect.effect_id,))
            self.assertEqual(3, event.resolution.dredge_mill_count)
            f.truncate(game, "A", 2)
            before = authoritative_state_hash(game.state)
            with self.assertRaisesRegex(DrawError, "library became too small"):
                _commit_dredge(game.engine, event)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_gravestorm_second_resolution_counts_intervening_artifact(self):
        from test_gravestorm import GravestormNativeTests
        with fixture(GravestormNativeTests) as f:
            s, source, secret = f.prepared_deaths("Follow the Bodies", 2682210)
            ring = f.add(s.engine, "Sol Ring", seat="C", ref="late-ring")
            shatter = f.add(s.engine, "Shatter", zone="hand", ref="second-shatter")
            s.state.players["A"].mana_pool.update({"C": 1, "R": 1})
            trigger = next(item for item in s.state.stack if item.kind == "triggered_ability")
            s.engine._copy_stack_item(controller="B", target=trigger, targets=[], target_groups={},
                                      reason="Compare Gravestorm resolution times")
            f.checkpoint(s)
            f.resolve_top(s)
            self.assertEqual(4, sum(item.kind == "spell_copy" for item in s.state.stack))
            for _ in range(4):
                f.resolve_top(s)
            self.assertEqual(4, len(f.clues(s, "B")))
            self.assertEqual(1, f.trigger_count(s, source))
            f.cast_for(s, "A", shatter, [ring.ref])
            f.resolve_top(s)
            self.assertEqual("graveyard", s.state.cards[ring.object_id].zone)
            f.resolve_top(s)
            self.assertEqual(5, sum(item.kind == "spell_copy" for item in s.state.stack))
            self.assertEqual(0, f.trigger_count(s, source))
            s = f.replay(s, load=True)
            self.assertIsNone(f.resolve(s))
            self.assertEqual((6, 4), (len(f.clues(s, "A")), len(f.clues(s, "B"))))
            for seat in "ABC":
                self.assertNotIn(secret.ref, str(s.packet("pilot:" + seat, full=True)))
            f.replay(s, load=True)

    def test_bare_vanishing_requires_external_time_then_sacrifices(self):
        from test_vanishing_rules import VanishingRuntimeTests
        with fixture(VanishingRuntimeTests) as f:
            # Preserve the fixed body and price, changing only the keyword.
            root = Path(f.temporary.name)
            from scripts.compact_ci_dependencies import read_card_fixture
            data = read_card_fixture(ROOT / "tests/fixtures/vanishing-cards.json")
            row = next(card for card in data["cards"] if card.get("name") == "Generic Vanishing One")
            row["oracle_text"] = "Vanishing"
            path = root / "bare.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", path],
                                   root / "bare.sqlite3")
            f.db = CardDatabase(root / "bare.sqlite3")
            try:
                game = f.session(2682220)
                card = f.add(game.engine, "Generic Vanishing One", zone="hand")
                action = f.ready(game, card, {})
                f.checkpoint(game)
                result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(f.resolve(game))
                self.assertEqual("battlefield", card.zone)
                self.assertEqual(0, card.counters.get("time", 0))
                f.replay(game)
                f.upkeep(game)
                self.assertFalse(game.state.stack)
                self.assertEqual("battlefield", card.zone)
                card.counters["time"] = 1
                f.upkeep(game)
                self.assertEqual(1, len(game.state.stack))
                f.checkpoint(game)
                f.resolve_top(game)
                self.assertEqual("battlefield", card.zone)
                self.assertEqual(0, card.counters.get("time", 0))
                self.assertTrue(f.is_sacrifice(game.engine, game.state.stack[-1]))
                resumed = f.replay(game, load=True)
                self.assertIsNone(f.resolve(resumed))
                self.assertEqual("graveyard", resumed.state.cards[card.object_id].zone)
                f.replay(resumed)
            finally:
                f.db.close()

    def test_vanishing_numbered_instances_stack_on_entry_and_upkeep(self):
        from test_vanishing_rules import VanishingRuntimeTests
        with fixture(VanishingRuntimeTests) as f:
            for name, count, triggers in (("Generic Vanishing One", 1, 1),
                                          ("Generic Repeated Vanishing", 5, 2)):
                with self.subTest(name=name):
                    game = f.session(2682230 + count)
                    source = f.add(game.engine, name, zone="hand")
                    action = f.ready(game, source, {})
                    f.checkpoint(game)
                    result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    while (decision := f.resolve(game)) is not None:
                        self.assertEqual("replacement.order", decision.kind)
                        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "replacement": options[0]["id"]}).ok)
                    self.assertEqual(count, source.counters["time"])
                    f.replay(game)
                    f.upkeep(game)
                    if game.state.stack:
                        self.assertEqual(triggers, len(game.state.stack))
                        self.assertEqual(triggers, len({item.semantic_key for item in game.state.stack}))
                        self.assertFalse(f.is_sacrifice(game.engine, game.state.stack[-1]))
                    else:
                        self.assertEqual(2, triggers)
                        decision = game.packet("pilot:A", full=True)["decision"]
                        self.assertEqual(2, len({t["id"] for t in decision["ctx"]["triggers"]}))
                        for seat in "BCD":
                            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])


class ForecastBoundary(ForecastFixture, unittest.TestCase):
    def test_hand_offer_cannot_activate_after_departure(self):
        game = self.session(2682241)
        source = self.add(game.engine, "Skyscribing", zone="hand", ref="forecast-moved")
        ring = self.add(game.engine, "Sol Ring")
        island = self.add(game.engine, "Island")
        self.prepare_forecast(game)
        for mana in (ring, island):
            self.tap_for_mana(game, mana)
        action = self.forecast_actions(game, source)[0]["id"]
        game.engine.move_card(source.object_id, "graveyard", log=False, semantic_events=False)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(FORECAST_REVEAL_FIELD, game.state.cards[source.object_id].annotations)
        self.assertFalse(game.state.stack)

    def test_same_turn_upkeep_retains_disclosure_and_consumed_use(self):
        game = self.session(2682240)
        source = self.add(game.engine, "Skyscribing", zone="hand", ref="forecast-first")
        other = self.add(game.engine, "Skyscribing", zone="hand", ref="forecast-second")
        rings = [self.add(game.engine, "Sol Ring", ref=f"ring-{i}") for i in range(2)]
        islands = [self.add(game.engine, "Island", ref=f"island-{i}") for i in range(2)]
        self.prepare_forecast(game)
        turn = game.state.turn_sequence
        self.tap_for_mana(game, rings[0])
        self.tap_for_mana(game, islands[0])
        action = self.activate_forecast(game, source)
        self.settle(game)
        game = self.replay(game, load=True)
        # Re-enter the upkeep directly, with no intervening untap or draw.
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        game.engine._enter_step()
        game.engine.pump()
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertEqual("upkeep", game.state.step)
        self.checkpoint(game)
        for mana in (rings[1], islands[1]):
            self.tap_for_mana(game, game.state.cards[mana.object_id])
        current = game.state.cards[source.object_id]
        self.assertTrue(self.forecast_actions(game, game.state.cards[other.object_id]))
        self.assertFalse(self.forecast_actions(game, current))
        self.assertEqual(set("ABCD"), set(current.revealed_to))
        for seat in "BCD":
            packet = str(game.packet("pilot:" + seat, full=True))
            self.assertIn(source.ref, packet)
            self.assertNotIn(other.ref, packet)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.until(game, lambda s: s.state.step == "draw")
        self.assertNotIn(FORECAST_REVEAL_FIELD, game.state.cards[source.object_id].annotations)
        self.replay(game, load=True)
