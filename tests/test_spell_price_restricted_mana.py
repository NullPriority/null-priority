"""CR 106.6, 605.3, 702.33. Selected payments are validated before mana is spent."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.kicker import KICKER_CAST_OPTION_ID
from quorune.opponent_library_exile import grant_bounded_opponent_play
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card


class SpellPriceRestrictedManaTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "spell-price-restricted-mana-cards.json"

    def start(self, game, source, mana, **fields):
        self.assert_closed(game, source)
        source.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, mana=mana)
        ability, = [a for a in game.engine._activated_abilities(source)
                    if a.mana_ability and (a.mana_spend_restriction or a.fixed_mana_result)]
        self.play(game, f"activate:{source.ref}:{ability.ability_id}", **fields)
        self.priority(game, "A")
        self.assertTrue(game.state.cards[source.object_id].tapped)

    def reject(self, game, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_kicked_creature_cost_accepts_restricted_mana_only_for_the_negotiated_option(self):
        for name, mana, wrong in (("Elfhame Druid", {"C": 3}, {"G": 2}),
                                  ("Volshe Tideturner", {"C": 2, "G": 2}, {"U": 1, "G": 1})):
            with self.subTest(name=name):
                game = self.session(7023301)
                source = self.add(game.engine, name)
                card = self.add(game.engine, "Kavu Titan", zone="hand")
                self.start(game, source, mana)
                action = "cast:" + card.ref
                self.reject(game, {"action_id": action, "cost_option": "normal", "pay": "manual",
                                   "payment": wrong})
                self.reject(game, {"action_id": action, "cost_option": "unknown-kicker", "pay": "auto"})
                self.play(game, action, cost_option=KICKER_CAST_OPTION_ID, pay="auto")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(3, game.state.cards[card.object_id].counters["+1/+1"])
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_disturb_payment_and_sorcery_alternative_both_replay(self):
        for disturb in (True, False):
            with self.subTest(disturb=disturb):
                game = self.session(70214614 + int(disturb))
                source = self.add(game.engine, "Unblinking Observer")
                if disturb:
                    card = self.add(game.engine, "Lunarch Veteran // Luminous Phantom", zone="graveyard")
                    self.start(game, source, {"W": 1})
                    back = "Luminous Phantom"
                    self.play(game, f"cast:{card.ref}:face:{back}", face=back, cost_option="disturb",
                              targets=[], pay="auto")
                else:
                    card = self.add(game.engine, "Divination", zone="hand")
                    self.start(game, source, {"C": 2})
                    self.play(game, "cast:" + card.ref, pay="auto")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_spell_ownership_is_checked_even_with_permission_to_cast_from_exile(self):
        game = self.session(106614)
        source = self.add(game.engine, "Thieving Varmint")
        owned = self.add(game.engine, "Grizzly Bears", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="exile", ref="foreign-bear")
        grant_bounded_opponent_play(game.engine, foreign, "A")
        life = game.state.players["A"].life
        self.start(game, source, {}, mana_output={"G": 2})
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.reject(game, {"action_id": "cast:" + owned.ref, "pay": "auto"})
        self.play(game, "cast:" + foreign.ref, pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[foreign.object_id].controller)
        self.assertEqual("B", game.state.cards[foreign.object_id].owner)
        self.replay(game, load=True)

    def test_charge_mana_applies_replacement_and_replays(self):
        game = self.session(605314)
        source = self.add(game.engine, "Vulshok Factory")
        self.add(game.engine, "Doubling Season")
        private = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="private-bear")
        self.start(game, source, {})
        self.assertEqual({"charge": 2}, game.state.cards[source.object_id].counters)
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.assertNotIn(private.ref, str(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_charge_mana_rejects_changed_output_and_missing_capability(self):
        name = "Vulshok Factory"
        cap = "mana.activated.fixed_charge_counter"
        card = self.db.lookup(name)
        profile = "commander_review"
        opts = dict(capability_registry=self.registry, capability_profile=profile)
        report, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if cap in p.capability_dependencies)
        deps = tuple(dep for dep in program.capability_dependencies if dep != cap)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile=profile)["strict"])
        wrong = replace(card, oracle_text=card.oracle_text.replace("Add {R}.", "Add {G}."))
        self.assertNotEqual("exact", compile_oracle_card(wrong, **opts).status)
        with patch("quorune.fixed_mana_abilities.native.native_mana_counter_result_parts", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)
