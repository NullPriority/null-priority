"""Original paid Navigator activation, blessing, and extra-turn replay."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activated_ability_descriptor import SOURCE_LIBRARY_BOTTOM_CAPABILITY
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.activation_zone_change_costs import activation_zone_change_cost_reference
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


NAME = "Timestream Navigator"


class TimestreamNavigatorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "navigator.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / "timestream-navigator-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Navigator witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_navigator_exact_cost_shape_and_authority_fail_closed(self):
        card = self.db.lookup(NAME, fuzzy=False)
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        activation, = (node for node in result.faces[0].nodes if node.event == "activate")
        self.assertIn(SOURCE_LIBRARY_BOTTOM_CAPABILITY, activation.capability_dependencies)
        self.assertIn("activation.condition.citys_blessing", activation.capability_dependencies)
        self.assertIn("turn.extra.fixed_after_current", activation.capability_dependencies)
        for new in ("top of its owner's library", "bottom of your library"):
            changed = replace(card, oracle_text=card.oracle_text.replace("bottom of its owner's library", new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == SOURCE_LIBRARY_BOTTOM_CAPABILITY)
        row.update(status="blocked", blockers=["Withhold exact source-placement authority"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)

        response = {"source": "S", "from": "battlefield",
                    "cost_summary": {"bottom_library_self": 1, "m": {"GENERIC": 2, "U": 2}, "tap": 1}}
        reference = activation_zone_change_cost_reference
        self.assertEqual("S", reference(response, origin="battlefield", destination="library", object_ref="S"))
        for destination, object_ref in (("hand", "S"), ("library", "different-incarnation")):
            self.assertIsNone(reference(response, origin="battlefield", destination=destination, object_ref=object_ref))
        for invalid in (True, 2, "1"):
            response["cost_summary"]["bottom_library_self"] = invalid
            self.assertIsNone(reference(response, origin="battlefield", destination="library", object_ref="S"))

    def _setup(self, seed, mana, *, ready):
        session = self.session(seed)
        engine = session.engine
        source = self.add(engine, NAME, seat="B", ref="actual-navigator")
        engine.change_control(source.object_id, "A")
        if ready:
            source.acquired_control_turn_count = -1
        for index in range(8):
            self.add(engine, "Generic Bound Plains", ref=f"blessing-land-{index}").tapped = True
        tenth = self.add(engine, "Generic Bound Body", zone="hand", ref="tenth-permanent")
        self.assert_closed(session, source)
        self.prepare(session, mana=mana)
        self.checkpoint(session)
        return session, source, tenth

    def _offer(self, session, source):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith(f"activate:{source.ref}:")), None)

    def _tenth(self, session, source, tenth):
        self.assertFalse(session.state.players["A"].stats.get("citys_blessing", False))
        self.assertIsNone(self._offer(session, source))
        self.cast(session, "A", tenth)
        self.resolve_top(session)
        self.assertTrue(session.state.players["A"].stats["citys_blessing"])
        self.assertFalse(session.state.players["B"].stats.get("citys_blessing", False))

    def test_actual_navigator_pays_to_owner_bottom_then_controller_takes_distinct_extra_turn(self):
        session, source, tenth = self._setup(414_702, {"U": 4, "W": 1}, ready=True)
        original_turn = session.state.current_turn.turn_id
        original_object = source.logical_object_id
        self._tenth(session, source, tenth)
        action = self._offer(session, source)
        self.assertIsNotNone(action)
        self.assertEqual(1, action["cost_summary"]["bottom_library_self"])
        self.assertEqual({"GENERIC": 2, "U": 2}, action["cost_summary"]["m"])
        owner_library = list(session.state.players["B"].zones["library"])
        self.assertGreater(len(owner_library), 1)
        controller_library = list(session.state.players["A"].zones["library"])
        command = {"action_id": action["id"], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        activated = session.act("pilot:A", command)
        self.assertTrue(activated.ok, activated.summary)
        moved = session.state.cards[source.object_id]
        self.assertEqual("library", moved.zone)
        self.assertNotEqual(original_object, moved.logical_object_id)
        self.assertEqual([source.object_id] + owner_library, session.state.players["B"].zones["library"])
        self.assertEqual(controller_library, session.state.players["A"].zones["library"])
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.assertTrue(session.state.players["A"].stats["citys_blessing"])
        self.assertFalse(session.state.extra_turns)
        for viewer in "ACD":
            self.assertNotIn(moved.logical_object_id, json.dumps(session.packet("pilot:" + viewer, full=True)))
        session = self.replay(session, load=True)
        self.resolve_top(session)
        turn, = session.state.extra_turns
        self.assertEqual("A", turn.player)
        self.assertNotEqual(original_turn, turn.turn_id)
        self.until(session, lambda game: game.state.current_turn.turn_id == turn.turn_id)
        self.assertEqual(("A", True), (session.state.active_player, session.state.current_turn.extra))
        self.until(session, lambda game: game.state.active_player == "B"
                   or game.state.pending_decision is not None and game.state.pending_decision.kind == "cleanup.discard")
        if session.state.active_player != "B":
            principal = session.pending_principals()[0]
            context = session.packet(principal, full=True)["decision"]["ctx"]
            cards = [card["id"] for card in context["hand"][:context["count"]]]
            discarded = session.act(principal, {"a": "discard", "cards": cards})
            self.assertTrue(discarded.ok, discarded.summary)
            self.until(session, lambda game: game.state.active_player == "B")
        self.assertFalse(session.state.current_turn.extra)
        self.assertNotIn(session.state.current_turn.turn_id, {original_turn, turn.turn_id})
        self.replay(session, load=True)

    def test_actual_navigator_sickness_and_short_mana_do_not_pay_or_schedule(self):
        for seed, mana, ready in ((414_703, {"U": 4, "W": 1}, False), (414_704, {"U": 1, "W": 1}, True)):
            with self.subTest(ready=ready):
                session, source, tenth = self._setup(seed, mana, ready=ready)
                self._tenth(session, source, tenth)
                self.assertIsNone(self._offer(session, source))
                ability, = session.engine._activated_abilities(session.state.cards[source.object_id])
                command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto"}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(session.state.cards[source.object_id].tapped)
                self.assertFalse(session.state.extra_turns)
                self.replay(session, load=True)



class SelectedCreatureUntapNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "halo-fountain.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "halo-fountain-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Halo Fountain costs", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def prepare_payment(self, seed, *, count, white, mana_creature=True):
        game = self.session(seed)
        fountain = self.add(game.engine, "Halo Fountain", ref="native-halo-fountain")
        body = [self.add(game.engine, "Generic Bound Body", ref=f"untap-payer-{index}") for index in range(count)]
        for card in body:
            card.tapped = True
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", ref="foreign-untap")
        foreign.tapped = True
        pilgrim = None
        if mana_creature:
            pilgrim = self.add(game.engine, "Avacyn's Pilgrim", ref="native-mana-payer")
            pilgrim.acquired_control_turn_count = -1
        self.prepare(game, mana={"W": white})
        self.assert_closed(game, fountain)
        if pilgrim is not None:
            self.assert_closed(game, pilgrim)
        return game, fountain, body, foreign, pilgrim

    def fountain_offer(self, game, fountain, count):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith(f"activate:{fountain.ref}:")
                     and row.get("cost_summary", {}).get("choose_cost", [{}])[0].get("n") == count), None)

    def reject_payment(self, game, command, actor="A"):
        original = authoritative_state_hash(game.state)
        response = game.act(f"pilot:{actor}", command)
        self.assertFalse(response.ok, response.summary)
        self.assertEqual(original, authoritative_state_hash(game.state))

    def test_fountain_one_untap_pays_through_stun_then_creates_the_stock_citizen(self):
        game, fountain, bodies, foreign, _pilgrim = self.prepare_payment(887640, count=1, white=1)
        body = bodies[0]
        body.counters["stun"] = 2
        self.checkpoint(game)
        offer = self.fountain_offer(game, fountain, 1)
        self.assertIsNotNone(offer)
        cmd = {"action_id": offer["id"], "cost_cards": [body.ref], "pay": "auto"}
        self.reject_payment(game, cmd, actor="B")
        self.reject_payment(game, {**cmd, "cost_cards": [foreign.ref]})
        outcome = game.act("pilot:A", cmd)
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertTrue(game.state.cards[fountain.object_id].tapped)
        self.assertTrue(game.state.cards[body.object_id].tapped)
        self.assertEqual(1, game.state.cards[body.object_id].counters["stun"])
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual("A", token.controller)
        data = game.engine._effective_card_data(token)
        self.assertEqual({"creature"}, game.engine._type_parts(data["type_line"])[0])
        self.assertEqual({"citizen"}, game.engine._type_parts(data["type_line"])[1])
        self.assertEqual({"W", "G"}, set(data["colors"]))
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.replay(game, load=True)

    def test_fountain_mana_payment_can_tap_an_announced_payer_before_two_untaps(self):
        game, fountain, bodies, _foreign, pilgrim = self.prepare_payment(887641, count=1, white=1)
        body = bodies[0]
        self.checkpoint(game)
        offer = self.fountain_offer(game, fountain, 2)
        self.assertIsNotNone(offer)
        self.assertIn(pilgrim.ref, offer["cost_summary"]["choose_cost"][0]["legal_refs"])
        cmd = {"action_id": offer["id"], "cost_objects": [body.ref, pilgrim.ref], "pay": "manual",
               "payment": {"W": 2}, "mana": [{"source": pilgrim.ref, "bundle": {"W": 1}}]}
        self.reject_payment(game, {**cmd, "cost_objects": [body.ref, body.ref]})
        self.reject_payment(game, {**cmd, "mana": []})
        outcome = game.act("pilot:A", cmd)
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertFalse(game.state.cards[body.object_id].tapped)
        self.assertFalse(game.state.cards[pilgrim.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["W"])
        game = self.replay(game, load=True)
        before = set(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        drawn, = set(game.state.players["A"].zones["hand"]) - before
        private = game.state.cards[drawn].logical_object_id
        for seat in "BCD":
            self.assertNotIn(private, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_fountain_requires_fifteen_distinct_payers_and_wins_only_when_the_ability_resolves(self):
        short, denied, _, _, _ = self.prepare_payment(887642, count=14, white=5, mana_creature=False)
        self.checkpoint(short)
        self.assertIsNone(self.fountain_offer(short, denied, 15))

        game, fountain, bodies, _foreign, _pilgrim = self.prepare_payment(887643, count=15, white=5)
        self.checkpoint(game)
        offer = self.fountain_offer(game, fountain, 15)
        self.assertIsNotNone(offer)
        refs = [card.ref for card in bodies]
        cmd = {"action_id": offer["id"], "cost_objects": refs, "pay": "auto"}
        self.reject_payment(game, {**cmd, "cost_objects": refs[:-1]})
        self.reject_payment(game, {**cmd, "cost_objects": [refs[0]] * 15})
        accepted = game.act("pilot:A", cmd)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertFalse(game.state.game_over)
        self.assertTrue(all(not game.state.cards[card.object_id].tapped for card in bodies))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertTrue(game.state.game_over)
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)

    def test_selected_creature_untap_price_and_winning_result_demote_when_removed(self):
        from unittest.mock import patch
        from quorune.rules.selected_untap_price import CAPABILITY, WIN_CAPABILITY

        card = self.db.lookup("Halo Fountain", fuzzy=False)
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        baseline = compile_oracle_card(card, **settings)
        self.assertEqual("exact", baseline.status, baseline.material_residuals)
        activations = [node for node in baseline.faces[0].nodes if node.kind == "activated_ability"]
        self.assertEqual(3, len(activations))
        self.assertTrue(all(CAPABILITY in node.capability_dependencies for node in activations))
        self.assertIn(WIN_CAPABILITY, activations[-1].capability_dependencies)
        with patch("quorune.compiler.activated_costs.fixed_untap_creature_cost", side_effect=lambda ability: ability):
            changed = compile_oracle_card(card, **settings)
        self.assertNotEqual("exact", changed.status)
        self.assertEqual(3, sum(residual.kind == "cost" for residual in changed.material_residuals))
