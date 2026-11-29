"""Chainer's committed one-use casts and original-entry haste through exact replay."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.nonhand_cast_entry_haste import TEMPLATE as HASTE_TEMPLATE, entry_haste_program_dependencies
from quorune.rules.resolved_graveyard_creature_cast import (
    STATS_FIELD, TEMPLATE as CAST_TEMPLATE, current_creature_cast_receipts, graveyard_creature_grant_dependencies,
)
from quorune.source_entry_cast_information import SOURCE_ENTRY_CAST_INFORMATION_FIELD
from scripts.build_test_database import build_fixture_database


CHAINER = "Chainer, Nightmare Adept"


class ChainerGraveyardHasteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        wanted = {"Generic Bound Commander", "Generic Bound Plains"}
        base["cards"] = [row for row in base["cards"] if row["name"] in wanted]
        base["rulings"] = []
        basics = local / "basic.json"
        basics.write_text(json.dumps(base), encoding="utf-8")
        db_path = local / "chainer.sqlite3"
        build_fixture_database([basics, fixtures / "chainer-graveyard-haste-cards.json"], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Chainer native scope", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def begin(self, game, *, active="A", opposing_mana=None):
        self.prepare(game, actor="A", active=active, mana={"C": 18, "B": 5, "R": 5, "U": 6, "G": 6})
        if opposing_mana:
            game.state.players["B"].mana_pool.update(opposing_mana)
        self.checkpoint(game)

    def activate(self, game, source, discard):
        self.priority(game, "A")
        source = self.current(game, source)
        ability, = [ability for ability in game.engine._activated_abilities(source)
                    if ability.cost_text.casefold() == "discard a card"]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "cost_cards": [discard.ref]}
        self.accept(game, "A", command)
        self.assertEqual("graveyard", self.current(game, discard).zone)
        item, = game.state.stack
        self.assertEqual(("activated_ability", [], source.object_id), (item.kind, item.targets, item.source_object_id))
        return command

    def choices(self, game, card, actor="A"):
        self.priority(game, actor)
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        actions = decision["ctx"]["legal"]["actions"]
        return next((row["cost_options"] for row in actions if row["id"] == f"cast:{card.ref}"), [])

    def cast_with(self, game, card, option):
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": f"cast:{card.ref}", "cost_option": option["id"], "pay": "auto"})

    def finish(self, game):
        while (decision := self.resolve(game)) is not None:
            self.assertEqual("trigger.order", decision.kind)
            seat, = decision.actors
            rows = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["triggers"]
            self.accept(game, seat, {"action_id": "order", "triggers": [row["id"] for row in rows]})

    def haste(self, game, card):
        return "haste" in game.engine._combat_keywords(self.current(game, card))

    def grants(self, game):
        return current_creature_cast_receipts(game.engine, "A")

    def test_source_departure_and_failed_cast_preserve_distinct_normal_permission(self):
        game = self.session(164001)
        source = self.add(game.engine, CHAINER)
        discard = self.add(game.engine, "Plains", zone="hand")
        self_cast = self.add(game.engine, "Squee, the Immortal", zone="graveyard")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        spare = self.add(game.engine, "Ambush Viper", zone="graveyard")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opponent-grave")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "B": 2})
        self.activate(game, source, discard)
        self.assertFalse(self.grants(game))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.finish(game)
        self.assertEqual(1, len(self.grants(game)))
        self.assertFalse(self.choices(game, foreign))
        game = self.replay(game, load=True)
        choices = self.choices(game, self_cast)
        separate, = [row for row in choices if not row.get("permission_source")]
        granted, = [row for row in choices if row.get("permission_source") == source.ref]
        self.reject(game, "A", {"action_id": f"cast:{self_cast.ref}", "cost_option": granted["id"],
                                "pay": "manual", "payment": {"C": 99}})
        self.assertEqual(1, len(self.grants(game)))
        self.cast_with(game, self_cast, separate)
        self.finish(game)
        self.assertEqual(1, len(self.grants(game)))
        choice, = self.choices(game, bear)
        self.assertEqual(source.ref, choice["permission_source"])
        self.cast_with(game, bear, choice)
        self.finish(game)
        self.assertFalse(self.grants(game))
        self.assertFalse(self.choices(game, spare))
        self.replay(game, load=True)

    def test_actual_discard_once_per_incarnation_and_separate_resolved_uses(self):
        game = self.session(164002)
        source = self.add(game.engine, CHAINER)
        land = self.add(game.engine, "Plains", ref="flicker-land")
        first = self.add(game.engine, "Grizzly Bears", zone="hand", ref="first-graveyard-creature")
        second = self.add(game.engine, "Grizzly Bears", zone="hand", ref="second-graveyard-creature")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        self.assert_closed(game, source)
        self.begin(game)
        command = self.activate(game, source, first)
        self.finish(game)
        identity = self.current(game, source).logical_object_id
        self.priority(game, "A")
        self.reject(game, "A", {**command, "cost_cards": [second.ref]})
        self.cast_for(game, "A", flicker, [source.ref, land.ref])
        self.finish(game)
        self.assertNotEqual(identity, self.current(game, source).logical_object_id)
        self.assertTrue(self.haste(game, source))
        self.activate(game, source, second)
        self.finish(game)
        self.assertEqual(2, len(self.grants(game)))
        game = self.replay(game, load=True)
        options = self.choices(game, first)
        self.assertEqual(2, len({row["id"] for row in options}))
        self.cast_with(game, first, options[0])
        self.finish(game)
        self.assertTrue(self.haste(game, first))
        self.assertEqual(1, len(self.grants(game)))
        option, = self.choices(game, second)
        self.cast_with(game, second, option)
        self.finish(game)
        self.assertTrue(self.haste(game, second))
        self.assertFalse(self.grants(game))
        self.replay(game, load=True)

    def test_entry_distinguishes_own_hand_opponent_spell_reanimation_and_token(self):
        game = self.session(164003)
        source = self.add(game.engine, CHAINER)
        own = self.add(game.engine, "Grizzly Bears", zone="hand", ref="own-hand-creature")
        foreign = self.add(game.engine, "Ambush Viper", seat="B", zone="hand")
        reanimated = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="uncast-creature")
        takeover = self.add(game.engine, "Aethersnatch", zone="hand")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        fodder = self.add(game.engine, "Dragon Fodder", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "G": 1})
        self.cast_for(game, "A", own)
        self.finish(game)
        self.assertFalse(self.haste(game, own))
        self.cast_for(game, "B", foreign)
        spell, = game.state.stack
        self.cast_for(game, "A", takeover, [spell.ref])
        self.resolve_top(game)
        self.resolve_top(game)
        trigger, = game.state.stack
        cast = trigger.context[SOURCE_ENTRY_CAST_INFORMATION_FIELD]["cast"]
        self.assertEqual("A", trigger.context["intervening_condition_controller"])
        self.assertEqual(("B", "B", "hand", "A"), (cast["caster"], cast["origin_owner"], cast["origin"], trigger.controller))
        game = self.replay(game, load=True)
        self.finish(game)
        self.assertTrue(self.haste(game, foreign))
        self.cast_for(game, "A", reanimate, [reanimated.ref])
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertIsNone(trigger.context[SOURCE_ENTRY_CAST_INFORMATION_FIELD]["cast"])
        self.finish(game)
        self.assertTrue(self.haste(game, reanimated))
        self.cast_for(game, "A", fodder)
        self.finish(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(not self.haste(game, card) for card in tokens))
        self.replay(game, load=True)

    def test_entry_haste_keeps_the_original_creature_incarnation_after_source_leaves(self):
        game = self.session(164006)
        source = self.add(game.engine, CHAINER)
        land = self.add(game.engine, "Plains", ref="original-entry-flicker-land")
        original = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "B": 2})
        self.cast_for(game, "A", reanimate, [original.ref])
        self.resolve_top(game)
        old = self.current(game, original).logical_object_id
        trigger, = game.state.stack
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.cast_for(game, "A", flicker, [original.ref, land.ref])
        self.finish(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertNotEqual(old, self.current(game, original).logical_object_id)
        self.assertFalse(self.haste(game, original))
        self.replay(game, load=True)

    def test_off_turn_flash_uses_normal_timing_and_haste_expires_at_controllers_turn(self):
        game = self.session(164004)
        source = self.add(game.engine, CHAINER)
        discard = self.add(game.engine, "Plains", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        flash = self.add(game.engine, "Ambush Viper", zone="graveyard")
        self.assert_closed(game, source)
        turn_order = game.state.turn_order
        previous_seat = turn_order[turn_order.index("A") - 1]
        self.begin(game, active=previous_seat)
        game.state.current_turn = replace(game.state.current_turn, player=previous_seat)
        game.state.last_normal_turn_player = previous_seat
        self.checkpoint(game)
        self.activate(game, source, discard)
        self.finish(game)
        self.assertFalse(self.choices(game, bear))
        option, = self.choices(game, flash)
        self.cast_with(game, flash, option)
        self.finish(game)
        self.assertTrue(self.haste(game, flash))
        previous = game.state.turn_sequence
        for _ in range(100):
            if game.state.active_player == "A" and game.state.turn_sequence > previous:
                break
            pending = game.state.pending_decision
            actor, = pending.actors
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "cleanup.discard":
                context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [
                    row["id"] for row in context["hand"][:context["count"]]
                ]}
            else:
                self.assertEqual("combat.attackers", pending.kind)
                command = {"action_id": "attack", "attackers": {}}
            self.accept(game, actor, command)
        else:
            self.fail("The next turn of the trigger controller did not begin")
        self.assertFalse(self.haste(game, flash))
        self.assertNotIn(STATS_FIELD, game.state.players["A"].stats)
        self.replay(game, load=True)


    def test_binding_rejects_unbounded_activation_and_token_entry_mutations(self):
        game = self.session(164007)
        source = self.add(game.engine, CHAINER)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        grant, = [entry for entry in programs if entry.provenance.get("template_id") == CAST_TEMPLATE]
        haste, = [entry for entry in programs if entry.provenance.get("template_id") == HASTE_TEMPLATE]
        self.assertTrue(graveyard_creature_grant_dependencies(grant))
        self.assertTrue(entry_haste_program_dependencies(haste))
        with self.assertRaises(ValueError):
            graveyard_creature_grant_dependencies(replace(grant, cost_schema={
                key: value for key, value in grant.cost_schema.items() if key != "activation_limit"
            }))
        conditions = [{**dict(term), "value": True} if term["field"] == "token" else dict(term)
                      for term in haste.event_condition["all"]]
        with self.assertRaises(ValueError):
            entry_haste_program_dependencies(replace(haste, event_condition={"all": conditions}))
