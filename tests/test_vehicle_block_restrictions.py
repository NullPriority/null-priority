"""CR 301.7, 508.1a, 509.1b and 702.122 with an attacking Vehicle."""

import json
import unittest
from dataclasses import replace

import scenario_protocol_fixture as scenario
import test_compiled_reviewed_trigger_consumers as native
from common import resolve_pinned_card_db
from engine_card_fixture_support import bind_witness_methods
from quorune.carddb import CardDatabase
from quorune.control_history import record_battlefield_acquisition
from quorune.deck import DeckDefinition, DeckEntry
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.haste import is_summoning_sick
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


STOMPER = "Demolition Stomper"
ORACLE_ID = "282e5e5f-365a-4e11-aeac-ead71d1cf68a"
RESTRICTION = "This Vehicle can't be blocked by creatures with power 2 or less."


@bind_witness_methods(
    native.CompiledReviewedTriggerConsumerTests,
    "session", "add", "prepare", "checkpoint", "ready", "priority", "actions",
    "binding", "reject", "settle", "replay", "advance", "cast",
)
class VehicleBlockRestrictionTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    def setUp(self):
        self.db = self.enterContext(CardDatabase(resolve_pinned_card_db()))
        self.registry = load_default_capability_registry()
        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))
        commander = "Isamaru, Hound of Konda"
        self.deck = DeckDefinition("Vehicle blocking", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_vehicle_uses_source_bound_stat_evasion_and_retains_crew(self):
        record = self.db.lookup(STOMPER, fuzzy=False)
        self.assertEqual(ORACLE_ID, record.oracle_id)
        self.assertEqual(13, len(self.db.rulings(record)))

        def compile_record(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        restriction, crew = ir.faces[0].nodes
        self.assertEqual(RESTRICTION, record.oracle_text[restriction.span.start:restriction.span.end])
        self.assertEqual("intrinsic-blocker-stat-evasion-v1", restriction.template_id)
        self.assertIn("combat.declaration.typed_components", restriction.capability_dependencies)
        self.assertEqual(("ordinary-crew-activation-v1", 5), (crew.template_id, crew.cost["crew"]))
        self.assertIn("activation.crew.fixed_power", crew.capability_dependencies)
        self.assertEqual(
            parse_declaration_restriction_line(RESTRICTION.replace("Vehicle", "creature")).template,
            parse_declaration_restriction_line(RESTRICTION).template,
        )
        for neighbor in ("Another Vehicle", "Target Vehicle", "That Vehicle"):
            self.assertFalse(parse_declaration_restriction_line(
                RESTRICTION.replace("This Vehicle", neighbor),
            ).exact)
        altered = replace(record, oracle_text=record.oracle_text.replace("or less.", "or less during your turn."))
        self.assertTrue(compile_record(altered).material_residuals)

    def game(self, seed, *, zone="battlefield"):
        game = self.session(seed)
        self.assertIs(self.db, game.engine.card_db)
        game.state.config.semantic_policy = "trusted_only"
        vehicle = self.add(game.engine, STOMPER, ref="stomper", zone=zone)
        self.assertEqual(ORACLE_ID, vehicle.oracle_id)
        binding = self.binding(game, vehicle)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(2, len(binding["ability_bindings"]))
        if zone == "battlefield":
            vehicle.acquired_control_turn_count = -1
        pilots = [self.add(game.engine, name, ref=f"pilot-body-{i}") for i, name in enumerate(
            ("Grizzly Bears", "Hill Giant", "Grizzly Bears"),
        )]
        for pilot in pilots:
            record_battlefield_acquisition(game.state, pilot, pilot.zone_timestamp)
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        return game, vehicle, pilots, other

    def crew_command(self, game, vehicle, pilots):
        self.priority(game, "A")
        offer, = [row for row in self.actions(game) if row["id"].startswith("activate:" + vehicle.ref + ":")]
        return {"action_id": offer["id"], "cost_cards": [pilot.ref for pilot in pilots]}

    def test_cast_crew_cost_stack_sickness_and_expiry(self):
        game, vehicle, pilots, other = self.game(70212281, zone="hand")
        foreign = self.add(game.engine, "Hill Giant", seat="B", ref="foreign-pilot")
        self.ready(game, {"C": 6})
        for principal in ("pilot:B", "spectator"):
            self.assertNotIn(vehicle.ref, json.dumps(game.packet(principal, full=True)))
        self.cast(game, vehicle)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.settle(game))
        vehicle = game.state.cards[vehicle.object_id]
        payment = self.crew_command(game, vehicle, pilots[:2])
        self.reject(game, payment, seat="B")
        for invalid in ([pilots[0], pilots[2]], [pilots[1]] * 2, [pilots[0], foreign]):
            self.reject(game, {**payment, "cost_cards": [card.ref for card in invalid]})
        self.assertTrue(all(is_summoning_sick(game.engine, game.state.cards[p.object_id]) for p in pilots))
        scenario.accepted_action(self, game.act, "pilot:A", payment)
        self.assertEqual([True, True, False], [game.state.cards[p.object_id].tapped for p in pilots])
        self.assertEqual(5, game.state.stack[-1].context["crew"]["threshold"])
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[vehicle.object_id])[0])
        game = self.replay(game, load=True)
        self.assertIs(self.db, game.engine.card_db)
        self.assertIsNone(self.settle(game))
        vehicle = game.state.cards[vehicle.object_id]
        self.assertFalse(vehicle.tapped)
        self.assertTrue(is_summoning_sick(game.engine, vehicle))
        self.assertEqual({"artifact", "creature"}, set(game.engine._effective_type_parts(vehicle)[0]))
        self.assertIn("vehicle", game.engine._effective_type_parts(vehicle)[1])
        self.assertEqual((10, 7), tuple(game.engine._numeric_stat(vehicle.object_id, k) for k in ("power", "toughness")))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        self.reject(game, {"action_id": "attack", "atk": {vehicle.ref: "B"}})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "atk": {other.ref: "B"}})
        self.advance(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[vehicle.object_id])[0])
        self.replay(game, load=True)

    def test_power_at_declaration_filters_only_this_attacker_and_later_shrink_keeps_block(self):
        game, vehicle, pilots, other = self.game(70212282)
        small = self.add(game.engine, "Grizzly Bears", seat="B", ref="small-blocker")
        large = self.add(game.engine, "Hill Giant", seat="B", ref="large-blocker")
        shrink = self.add(game.engine, "Disfigure", zone="hand")
        self.add(game.engine, "Swamp")
        self.ready(game, {})
        payment = self.crew_command(game, vehicle, pilots)
        scenario.accepted_action(self, game.act, "pilot:A", payment)
        self.assertTrue(all(game.state.cards[p.object_id].tapped for p in pilots))
        self.assertIsNone(self.settle(game))
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        attack = {"action_id": "attack", "atk": {vehicle.ref: "B", other.ref: "B"}}
        self.reject(game, attack, seat="B")
        scenario.accepted_action(self, game.act, "pilot:A", attack)
        self.advance(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        domains = game.state.pending_decision.payload_by_actor["B"]["declaration_constraints"]["domains"]
        self.assertEqual([other.ref], domains[small.ref])
        self.assertEqual({vehicle.ref, other.ref}, set(domains[large.ref]))
        self.reject(game, {"action_id": "block", "blocks": {small.ref: vehicle.ref}}, seat="B")
        block = {"action_id": "block", "blocks": {small.ref: other.ref, large.ref: vehicle.ref}}
        self.reject(game, block, seat="C")
        scenario.accepted_action(self, game.act, "pilot:B", block)
        self.cast(game, shrink, [large.ref])
        self.assertIsNone(self.settle(game))
        self.assertEqual(1, game.engine._numeric_stat(large.object_id, "power"))
        self.assertEqual([large.object_id], game.state.combat.blockers[vehicle.object_id])
        self.assertEqual([small.object_id], game.state.combat.blockers[other.object_id])
        game = self.replay(game, load=True)
        self.advance(game, lambda s: s.state.cards[large.object_id].zone == "graveyard")
        self.assertEqual(1, game.state.cards[vehicle.object_id].marked_damage)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)
