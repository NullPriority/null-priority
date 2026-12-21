"""CR 605.3b. The current public board determines one bounded mana output."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.dungeon_progress import DungeonJourney
from quorune.oracle_ir import compile_oracle_card
from quorune.public_quantity_mana_model import PUBLIC_BOARD_MANA_CAPABILITY, PublicBoardManaAmount
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card


class PublicBoardManaTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "public-board-mana-cards.json"

    def start(self, game, source):
        self.assert_closed(game, source)
        source.acquired_control_turn_count = -1
        hidden = self.add(game.engine, "Grizzly Bears", zone="hand", seat="C", ref="foreign-private")
        self.prepare(game)
        self.checkpoint(game)
        self.assertNotIn(hidden.ref, str(game.packet("pilot:A", full=True)))
        ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
        return f"activate:{source.ref}:{ability.ability_id}"

    def reject(self, game, action, output):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "mana_output": output}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_current_public_facts_select_fixed_output_and_replay(self):
        for name, color, base, enhanced in (("Sarevok's Tome", "C", 1, 2),
                                             ("Undermountain Adventurer", "G", 2, 6),
                                             ("Tower Worker", "C", 1, 3)):
            for matches in (False, True):
                with self.subTest(name=name, matches=matches):
                    game = self.session(6051600 + int(matches))
                    source = self.add(game.engine, name)
                    seat = "A" if matches else "B"
                    if name == "Sarevok's Tome":
                        game.state.initiative = seat
                    elif name == "Undermountain Adventurer":
                        game.state.players[seat].dungeon_journey = DungeonJourney(completed=1)
                    else:
                        self.add(game.engine, "Mine Worker")
                        self.add(game.engine, "Power Plant Worker", seat=seat)
                    action = self.start(game, source)
                    self.reject(game, action, {color: base if matches else enhanced})
                    self.play(game, action)
                    self.assertEqual(enhanced if matches else base, game.state.players["A"].mana_pool[color])
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.assertFalse(game.state.stack)
                    self.replay(game, load=True)

    def test_largest_shared_type_uses_effective_controlled_creatures_and_replays(self):
        game = self.session(6051602)
        source = self.add(game.engine, "White Lotus Tile")
        for name in ("Grizzly Bears", "Runeclaw Bear", "Colossal Dreadmaw", "Changeling Outcast"):
            self.add(game.engine, name)
        self.add(game.engine, "Grizzly Bears", seat="B", ref="other-bear")
        self.add(game.engine, "Runeclaw Bear", ref="phased-bear").phased_out = True
        action = self.start(game, source)
        for invalid in ({"W": 2}, {"R": 4}, {"C": 3}, {"G": 2, "B": 1}):
            self.reject(game, action, invalid)
        self.play(game, action, mana_output={"G": 3})
        self.assertEqual(3, game.state.players["A"].mana_pool["G"])
        self.replay(game, load=True)

    def test_board_amount_requires_exact_contract_and_capability(self):
        card = self.db.lookup("Tower Worker")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id)
                    if PUBLIC_BOARD_MANA_CAPABILITY in p.capability_dependencies)
        deps = tuple(dep for dep in program.capability_dependencies if dep != PUBLIC_BOARD_MANA_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile="commander_review")["strict"])
        for original, new in (("{T}:", "{1}, {T}:"), ("{C}{C}{C}", "{C}{C}"),
                              ("Mine Worker and", "Power Plant Worker and")):
            altered = replace(card, oracle_text=card.oracle_text.replace(original, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, **opts).status)
        for malformed in ({"fact": "initiative", "names": ["sample"]},
                          {"fact": "named_creatures", "names": ["sample", "sample"]}):
            with self.assertRaises(ValueError):
                PublicBoardManaAmount.from_dict({"kind": "public_board_mana", **malformed})
        with patch("quorune.native_rules.native.native_board_mana_clause", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)

class ControlledCommanderManaTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "pinned-ci-backfill-part-01-cards.json"

    def test_commander_maximum_schema_is_closed(self):
        from quorune.characteristic_fragments import CharacteristicQuantityReduction
        from quorune.public_quantity_mana_model import (
            CONTROLLED_COMMANDER_MANA_VERSION, PublicQuantityManaOutput, controlled_commander_mana_value,
        )

        amount = controlled_commander_mana_value()
        output = PublicQuantityManaOutput(
            "choose_one", tuple("BGRUW"), amount, schema_version=CONTROLLED_COMMANDER_MANA_VERSION,
        )
        self.assertEqual(output, PublicQuantityManaOutput.from_dict(output.to_dict()))
        for changes in ({"schema_version": 1}, {"selection": "combination"}, {"colors": ("U",)}):
            with self.assertRaises(ValueError):
                replace(output, **changes)
        for changes in ({"schema_version": 1}, {"query": replace(amount.query, commander=False)},
                        {"query": replace(amount.query, zones=("graveyard",))},
                        {"reduction": CharacteristicQuantityReduction.TOTAL_MANA_VALUE}, {"multiplier": 2}):
            with self.assertRaises(ValueError):
                replace(amount, **changes)

    def test_command_chair_enters_tapped_and_preflights(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        report = semantic_preflight(self.db, DeckDefinition("Chair", [DeckEntry("Command Chair", 1)], []))
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("exact", row["oracle_ir"]["status"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])
        game = self.session(6051700)
        source = self.add(game.engine, "Command Chair", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 6})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_command_chair_immediate_tap_modes_control_not_ownership(self):
        for dynamic, total in ((False, 3), (True, 0), (True, 4)):
            with self.subTest(dynamic=dynamic, total=total):
                game = self.session(6051710 + total)
                source = self.add(game.engine, "Command Chair")
                self.assert_closed(game, source)
                hidden = self.add(game.engine, "Generic Bound Body", seat="C", zone="hand", ref="private-body")
                self.add(game.engine, "Commander Spock", seat="D").is_commander = True
                if total == 4:
                    self.add(game.engine, "Generic Bound Commander", ref="small").is_commander = True
                    other = self.add(game.engine, "Deathleaper, Terror Weapon")
                    other.owner = "B"
                    other.is_commander = True
                self.prepare(game)
                self.checkpoint(game)
                ability, = (a for a in game.engine._activated_abilities(source)
                            if a.mana_ability and (a.dynamic_mana_output is not None) == dynamic)
                action = f"activate:{source.ref}:{ability.ability_id}"
                packet = game.packet("pilot:A", full=True)
                self.assertNotIn(hidden.ref, str(packet))
                self.assertIn(action, {row["id"] for row in packet["decision"]["ctx"]["legal"]["actions"]})
                command = {"action_id": action, "mana_output": {"G": total} if total else {}}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                for invalid in ({"G": total + 1}, {"C": total or 1}, {"B": 1, "U": max(total - 1, 1)}):
                    self.assertFalse(game.act("pilot:A", {**command, "mana_output": invalid}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.assertEqual(total, game.state.players["A"].mana_pool.get("G", 0))
                self.assertEqual(total, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)
