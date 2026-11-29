"""Native committed loyalty, named Cadet, and selective mass creature damage."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.creature_ability_activation import (
    LOYALTY_ABILITY_ACTIVATED, LOYALTY_ABILITY_ACTIVATION_CAPABILITY,
)
from scripts.build_test_database import build_fixture_database


SOURCE = "Ajani Unrelenting"
PROFILE = "commander_review"


class LoyaltyActivationCadetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name)/"loyalty-cadet.sqlite3"
        build_fixture_database([ROOT/"tests/fixtures/loyalty-activation-cadet-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Cadet activation", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act(self, game, actor, command, *, accepted=True):
        snapshot = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{actor}", command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(snapshot, authoritative_state_hash(game.state))

    def ready(self, game, source, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def activate(self, game, actor, source, *, delta=None, targets=()):
        self.priority(game, actor)
        current = game.state.cards[source.object_id]
        window = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
        actions = [row for row in window["legal"]["actions"] if row["id"].startswith(f"activate:{current.ref}:")]
        if delta is not None:
            ability, = [ability for ability in game.engine._activated_abilities(current)
                        if ability.loyalty_delta == delta]
            actions = [row for row in actions if row["id"] == f"activate:{current.ref}:{ability.ability_id}"]
        action, = actions
        command = {"action_id":action["id"],"targets":list(targets),"pay":"auto"}
        self.act(game,actor,command)
        return command

    def cadets(self, game, seat="A"):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.controller == seat
                and card.printed_name == "Cadet"]

    def assert_cadet(self, game, card, *, power, haste):
        self.assertEqual(("Cadet", "A", "A"), (card.printed_name,card.owner,card.controller))
        state = game.engine._effective_card_data(card)
        types, subtypes, _ = game.engine._type_parts(state["type_line"])
        self.assertEqual(({"creature"}, {"wizard","soldier"}), (types, subtypes))
        self.assertFalse(state["colors"])
        self.assertEqual((power,2),tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power","toughness")))
        self.assertEqual(haste, "haste" in game.engine._combat_keywords(card))

    def test_exact_playtest_rules_require_the_actual_activation_event(self):
        row = self.db.lookup(SOURCE)
        self.assertEqual("legal", row.legalities["commander"])
        def compile_row(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_row(row)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for before,after in (("activate a loyalty ability","activate a mana ability"),
                             ("for tokens you control","for permanents you control")):
            self.assertNotEqual("exact", compile_row(replace(row,oracle_text=row.oracle_text.replace(before,after))).status)
        with patch("quorune.compiler.fixed_public_action_event_bindings._loyalty_activation_token_spec", return_value=None):
            self.assertNotEqual("exact", compile_row(row).status)
        game = self.session(179001)
        source = self.add(game.engine,SOURCE)
        observer, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     if program.event == LOYALTY_ABILITY_ACTIVATED]
        self.assertIn(LOYALTY_ABILITY_ACTIVATION_CAPABILITY,observer.capability_dependencies)
        deps = tuple(d for d in observer.capability_dependencies if d != LOYALTY_ABILITY_ACTIVATION_CAPABILITY)
        mutated = replace(observer,capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps,profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(mutated,capability_registry=self.registry,profile=PROFILE)
        self.assertFalse(result["strict"],result)

    def test_actual_loyalty_creates_cadet_before_plus_one_and_copies_do_not_trigger(self):
        game = self.session(179011)
        source = self.add(game.engine,SOURCE,zone="hand")
        copier = self.add(game.engine,"Lithoform Engine")
        walker = self.add(game.engine,"Nissa, Vital Force",ref="different-planeswalker")
        walker.counters["loyalty"] = 5
        forest = self.add(game.engine,"Forest",ref="retained-loyalty-target")
        self.ready(game,source,mana={"C":6,"R":2})
        self.cast(game,"A",source)
        self.assertIsNone(self.resolve(game))
        command = self.activate(game,"A",source,delta=1)
        self.assertEqual(6,game.state.cards[source.object_id].counters["loyalty"])
        original = next(item for item in game.state.stack if item.kind == "activated_ability")
        game = self.replay(game,load=True)
        self.resolve_top(game)
        self.assertEqual([original.ref],[item.ref for item in game.state.stack])
        cadet, = self.cadets(game)
        self.assert_cadet(game,cadet,power=2,haste=False)
        self.activate(game,"A",copier,targets=[original.ref])
        self.assertIsNone(self.resolve(game))
        cadet, = self.cadets(game)
        self.assert_cadet(game,cadet,power=4,haste=True)
        self.act(game,"A",command,accepted=False)

        self.activate(game,"A",walker,delta=1,targets=[forest.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2,len(self.cadets(game)))
        self.replay(game,load=True)

    def test_minus_three_uses_current_token_control_and_one_four_damage_batch_after_departure(self):
        game = self.session(179012)
        source = self.add(game.engine,SOURCE,ref="last-loyalty-source")
        source.counters["loyalty"] = 3
        own = self.add(game.engine,"Grizzly Bears",ref="own-nontoken")
        tall = self.add(game.engine,"Colossal Dreadmaw",seat="B",ref="enemy-nontoken")
        rock = self.add(game.engine,"Sol Ring",ref="not-creature")
        raise_alarm = self.add(game.engine,"Raise the Alarm",seat="B",zone="hand")
        steal = self.add(game.engine,"Act of Treason",zone="hand")
        game.state.players["B"].mana_pool.update({"C":1,"W":1})
        self.ready(game,source,mana={"C":2,"R":1})
        self.cast(game,"B",raise_alarm)
        self.assertIsNone(self.resolve(game))
        protected, enemy = [card for card in game.state.cards.values()
                             if card.is_token and card.controller=="B" and card.zone=="battlefield"]
        self.cast(game,"A",steal,[protected.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B","A"),(game.state.cards[protected.object_id].owner,
                                   game.state.cards[protected.object_id].controller))
        self.activate(game,"A",source,delta=-3)
        self.assertEqual(0,game.state.cards[source.object_id].counters.get("loyalty",0))
        game = self.replay(game,load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard",game.state.cards[source.object_id].zone)
        self.assertEqual(1,len(self.cadets(game)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard",game.state.cards[own.object_id].zone)
        self.assertEqual(4,game.state.cards[tall.object_id].marked_damage)
        self.assertEqual("battlefield",game.state.cards[protected.object_id].zone)
        self.assertEqual(0,game.state.cards[protected.object_id].marked_damage)
        self.assertEqual(0,game.state.cards[rock.object_id].marked_damage)
        self.assertNotEqual("battlefield",game.state.cards[enemy.object_id].zone)
        cadet, = self.cadets(game)
        self.assertEqual(0,cadet.marked_damage)
        self.replay(game,load=True)

    def test_retained_discard_draw_counts_new_cadet_and_ignores_other_players_loyalty(self):
        game = self.session(179013)
        source = self.add(game.engine,SOURCE)
        source.counters["loyalty"] = 5
        self.add(game.engine,"Grizzly Bears",ref="counted-creature")
        other = self.add(game.engine,"Nissa, Vital Force",seat="B")
        other.counters["loyalty"] = 5
        forest = self.add(game.engine,"Forest",seat="B")
        for player in game.state.players.values():
            for oid in tuple(player.zones["hand"][3:]):
                game.engine.move_card(oid,"library",log=False)
        self.ready(game,source)
        old_hand = tuple(game.state.players["A"].zones["hand"])
        self.activate(game,"A",source,delta=-2)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2,len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[oid].zone=="graveyard" for oid in old_hand))
        self.assertEqual(1,len(self.cadets(game)))
        self.until(game,lambda s:s.state.active_player=="B" and s.state.phase=="precombat_main"
                   and s.state.pending_decision.kind=="priority")
        self.activate(game,"B",other,delta=1,targets=[forest.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1,len(self.cadets(game)))
        self.assertFalse(self.cadets(game,"B"))
        self.replay(game,load=True)
