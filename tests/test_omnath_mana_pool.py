"""Pinned colored mana retention and live self-statistics through native actions."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.characteristic_fragments import CONTROLLER_GREEN_MANA_CAPABILITY
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_provenance import mana_provenance_lots
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.step_mana_retention import RETENTION_CAPABILITY, retention_descriptor, validate_retention_descriptor
from scripts.build_test_database import build_fixture_database


class OmnathManaPoolTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "green-retention.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/omnath-mana-pool-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Green retention", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def produce(self, game, source, color, *, seat="A", restriction=None):
        self.priority(game, seat)
        source = game.state.cards[source.object_id]
        ability = next(ability for ability in game.engine._activated_abilities(source)
                       if ability.mana_ability and ability.mana_spend_restriction == restriction)
        action = f"activate:{source.ref}:{ability.ability_id}"
        result = game.act("pilot:" + seat, {"action_id": action, "mana_output": {color: 1}})
        self.assertTrue(result.ok, result.summary)

    def test_native_green_survives_cleanup_and_other_turn_with_its_snow_and_restriction(self):
        game = self.session(389610601)
        source = self.add(game.engine, "Omnath, Locus of Mana", zone="hand")
        forest = self.add(game.engine, "Forest")
        snow = self.add(game.engine, "Snow-Covered Forest")
        mountain = self.add(game.engine, "Mountain")
        halfling = self.add(game.engine, "Delighted Halfling")
        halfling.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assert_closed(game, halfling)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"G": 4})
        game.state.players["B"].mana_pool["G"] = 1
        self.checkpoint(game)

        self.produce(game, forest, "G")
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, source))
        self.produce(game, snow, "G")
        restriction = "legendary_spell_uncounterable"
        self.produce(game, halfling, "G", restriction=restriction)
        self.produce(game, mountain, "R")
        self.assertEqual((5, 5), self.stats(game, source))
        game = self.replay(game, load=True)

        self.until(game, lambda current: current.state.phase == "combat")
        pool = game.state.players["A"].mana_pool
        self.assertEqual((4, 0, 0), (pool["G"], pool["R"], game.state.players["B"].mana_pool["G"]))
        self.assertEqual((5, 5), self.stats(game, source))
        start_turn = game.state.turn_sequence
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertGreater(game.state.turn_sequence, start_turn)
        self.assertNotEqual("A", game.state.active_player)
        current = game.state.players["A"]
        self.assertEqual(4, current.mana_pool["G"])
        self.assertEqual(3, game.engine._spendable_mana_pool("A", None)["G"])
        self.assertEqual(1, game.engine._snow_mana_pool("A", None)["G"])
        self.assertEqual(
            {(True, None, (("G", 1),)), (False, restriction, (("G", 1),))},
            {(lot.snow, lot.restriction, lot.bundle) for lot in mana_provenance_lots(current)},
        )
        self.assertEqual((5, 5), self.stats(game, source))
        self.replay(game, load=True)

    def test_native_control_change_and_departure_switch_retention_at_the_boundary(self):
        game = self.session(389610602)
        source = self.add(game.engine, "Omnath, Locus of Mana")
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        island = self.add(game.engine, "Island", seat="C")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"G": 2})
        game.state.players["B"].mana_pool.update({"R": 3, "G": 7})
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.active_player = "B"
        game.engine._grant_priority("B")
        game.engine.pump()
        self.checkpoint(game)
        self.assertEqual((3, 3), self.stats(game, source))

        self.cast_for(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        held = game.state.players["B"].mana_pool["G"]
        self.assertGreaterEqual(held, 5)
        self.assertEqual((held + 1, held + 1), self.stats(game, source))
        self.assertEqual(2, game.state.players["A"].mana_pool["G"])

        self.until(game, lambda current: current.state.phase == "combat")
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertEqual(held, game.state.players["B"].mana_pool["G"])
        self.produce(game, island, "U", seat="C")
        self.cast_for(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(held, game.state.players["B"].mana_pool["G"])
        self.assertEqual((1, 1), self.stats(game, source))

        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(0, game.state.players["B"].mana_pool["G"])
        self.replay(game, load=True)

    def test_native_mana_payment_immediately_changes_lethal_damage_check(self):
        game = self.session(389610603)
        source = self.add(game.engine, "Omnath, Locus of Mana")
        elves = self.add(game.engine, "Llanowar Elves", zone="hand")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"G": 2})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", shock, [source.ref])
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertEqual(("battlefield", 2), (game.state.cards[source.object_id].zone,
                                            game.state.cards[source.object_id].marked_damage))
        self.cast(game, "A", elves)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(("graveyard", "stack"), (game.state.cards[source.object_id].zone,
                                                game.state.cards[elves.object_id].zone))
        self.replay(game, load=True)

    def test_green_retention_and_quantity_require_exact_typed_authorities(self):
        game = self.session(389610604)
        source = self.add(game.engine, "Omnath, Locus of Mana")
        self.assert_closed(game, source)
        record = self.db.by_oracle_id(source.oracle_id)
        profile = "commander_review"
        for bad in (record.oracle_text.replace("unspent green mana", "unspent blue mana", 1),
                    record.oracle_text.replace("for each unspent", "for each spent"),
                    record.oracle_text.replace("+1/+1", "+2/+1")):
            ir = compile_oracle_card(replace(record, oracle_text=bad), capability_registry=self.registry,
                                     capability_profile=profile)
            self.assertNotEqual("exact", ir.status)
        self.assertEqual("R", validate_retention_descriptor(retention_descriptor()))
        self.assertEqual("G", validate_retention_descriptor(retention_descriptor("G")))
        for bad in ({**retention_descriptor(), "schema_version": True}, retention_descriptor("U")):
            with self.assertRaises(ValueError):
                validate_retention_descriptor(bad)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        for owner in (RETENTION_CAPABILITY, CONTROLLER_GREEN_MANA_CAPABILITY):
            program, = (candidate for candidate in programs if owner in candidate.capability_dependencies)
            deps = [cap for cap in program.capability_dependencies if cap != owner]
            closure = self.registry.closure(deps, profile=profile).to_dict() if deps else None
            changed = replace(program, capability_dependencies=deps, capability_closure=closure)
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=profile)
            self.assertIn("capability:undeclared_runtime_dependency:" + owner, bound["blockers"])
