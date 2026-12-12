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

    def test_loss_conversion_keeps_restrictions_and_snow_but_only_for_the_controller(self):
        from quorune.mana_provenance import add_mana

        for i, name in enumerate(("Horizon Stone", "Kruphix, God of Horizons")):
            with self.subTest(name=name):
                game = self.session(389610620+i)
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "W": 2})
                restriction = "legendary_spell_uncounterable"
                add_mana(game.state.players["A"], {"U": 1, "R": 2}, snow=True, restriction=restriction)
                add_mana(game.state.players["A"], {"G": 1}, retention="end_of_turn")
                add_mana(game.state.players["B"], {"U": 1})
                self.checkpoint(game)
                self.until(game, lambda s: s.state.phase == "combat")
                current = game.state.players["A"]
                self.assertEqual((6, 1), (current.mana_pool["C"], current.mana_pool["G"]))
                self.assertFalse(any(game.state.players["B"].mana_pool.values()))
                self.assertEqual(3, game.engine._spendable_mana_pool("A", None)["C"])
                lots = mana_provenance_lots(current)
                self.assertTrue(any(lot.restriction == restriction and lot.snow and lot.bundle == (("C", 3),)
                                    for lot in lots))
                game = self.replay(game, load=True)
                OptionalResultFollowupFixture.finish_turn(self, game)
                self.assertEqual(7, game.state.players["A"].mana_pool["C"])
                self.assertEqual(1, len(mana_provenance_lots(game.state.players["A"])))
                self.replay(game, load=True)

    def test_global_retention_prevents_step_loss_but_not_explicit_loss(self):
        from quorune.mana_provenance import add_mana

        for converting in (False, True):
            with self.subTest(converting=converting):
                game = self.session(389610630+converting)
                upwelling = self.add(game.engine, "Upwelling", seat="C")
                self.assert_closed(game, upwelling)
                if converting:
                    self.assert_closed(game, self.add(game.engine, "Horizon Stone", seat="B"))
                short = self.add(game.engine, "Mana Short", zone="hand")
                self.prepare(game, mana={"U": 1, "C": 2})
                add_mana(game.state.players["B"], {"R": 2, "U": 1}, snow=True)
                add_mana(game.state.players["C"], {"G": 1}, retention="end_of_turn")
                self.checkpoint(game)
                self.until(game, lambda s: s.state.phase == "combat")
                self.assertEqual(2, game.state.players["B"].mana_pool["R"])
                self.cast(game, "A", short, ["B"])
                self.assertIsNone(self.resolve(game))
                player = game.state.players["B"]
                self.assertEqual(3 if converting else 0, player.mana_pool["C"])
                self.assertEqual(player.mana_pool["C"], sum(player.mana_pool.values()))
                self.assertEqual(3 if converting else 0, game.engine._snow_mana_pool("B", None)["C"])
                OptionalResultFollowupFixture.finish_turn(self, game)
                self.assertEqual(1, game.state.players["C"].mana_pool["G"])
                self.assertFalse(mana_provenance_lots(game.state.players["C"]))
                self.replay(game, load=True)

    def test_artifact_count_is_observed_on_resolution_and_cannot_fund_a_nonartifact_spell(self):
        from quorune.record import authoritative_state_hash

        game = self.session(389610660)
        source = self.add(game.engine, "Karn, Legacy Reforged", seat="B")
        self.assert_closed(game, source)
        self.add(game.engine, "Ornithopter", seat="B")
        self.add(game.engine, "Sol Ring", seat="C")
        swamp = self.add(game.engine, "Swamp", seat="B")
        equipment = self.add(game.engine, "Bonesplitter", seat="B", zone="hand")
        creature = self.add(game.engine, "Walking Corpse", seat="B", zone="hand")
        self.prepare(game)
        self.checkpoint(game)
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        pool = game.state.players["B"]
        self.assertEqual(2, pool.mana_pool["C"])
        lot, = mana_provenance_lots(pool)
        self.assertEqual(("end_of_turn", "nonartifact_spell_prohibited"), (lot.retention, lot.restriction))
        self.until(game, lambda s: s.state.phase == "precombat_main")
        self.priority(game, "B")
        self.produce(game, swamp, "B", seat="B")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": f"cast:{creature.ref}", "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        paid = game.act("pilot:B", {"action_id": f"cast:{equipment.ref}", "pay": "manual", "payment": {"C": 1}})
        self.assertTrue(paid.ok, paid.summary)
        self.resolve_top(game)
        self.assertEqual(1, game.state.players["B"].mana_pool["C"])
        self.until(game, lambda s: s.state.phase == "combat")
        self.assertEqual(1, game.state.players["B"].mana_pool["C"])
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertFalse(mana_provenance_lots(game.state.players["B"]))
        self.replay(game, load=True)

    def test_upkeep_mana_follows_the_trigger_recipient_and_only_lasts_the_turn(self):
        for index, (name, controller, amount) in enumerate((
            ("Sakura-Tribe Springcaller", "B", 1), ("Shizuko, Caller of Autumn", "A", 3),
        )):
            with self.subTest(name=name):
                game = self.session(389610640+index)
                source = self.add(game.engine, name, seat=controller)
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                OptionalResultFollowupFixture.finish_turn(self, game)
                self.assertEqual("B", game.state.active_player)
                self.until(game, lambda s: self.trigger_count(s, source) == 1)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(amount, game.state.players["B"].mana_pool["G"])
                self.assertEqual(0, game.state.players["A"].mana_pool["G"])
                self.until(game, lambda s: s.state.phase == "combat")
                self.assertEqual(amount, game.state.players["B"].mana_pool["G"])
                OptionalResultFollowupFixture.finish_turn(self, game)
                self.assertFalse(any(game.state.players["B"].mana_pool.values()))
                self.assertFalse(mana_provenance_lots(game.state.players["B"]))
                self.replay(game, load=True)

    def test_retained_death_mana_belongs_to_the_departed_creatures_controller(self):
        game = self.session(389610650)
        source = self.add(game.engine, "Su-Chi Cave Guard", seat="B")
        game.engine.change_control(source.object_id, "A")
        self.assert_closed(game, source)
        murder = self.add(game.engine, "Murder", zone="hand")
        self.prepare(game, mana={"B": 2, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(8, game.state.players["A"].mana_pool["C"])
        self.assertEqual(0, game.state.players["B"].mana_pool["C"])
        self.until(game, lambda s: s.state.phase == "combat")
        self.assertEqual(8, game.state.players["A"].mana_pool["C"])
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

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
