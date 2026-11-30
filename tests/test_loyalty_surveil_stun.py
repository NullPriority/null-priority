"""Playtest Chandra in the native loyalty and private-choice flows."""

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
from quorune.rules.loyalty_stun import CAPABILITY as STUN, announced_stun_runtime_dependencies
from quorune.rules.surveil_nonland_return import CAPABILITY as RECOVERY, recovery_surveil_runtime_dependencies
from scripts.build_test_database import build_fixture_database


CHANDRA = "Chandra, Chill of Compliance"


class LoyaltySurveilStunTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        selection = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "ability-source-counter-cards.json": {"Grizzly Bears", "Sol Ring"},
            "activation-restriction-material-cards.json": {"Cloudshift", "Plains"},
            "hand-library-redraw-cards.json": {"Naturalize"},
            "event-player-fixed-damage-cards.json": {"Voltaic Key"},
            "aftermath-cards.json": {"Dauthi Voidwalker"},
            "any-number-sacrifice-resolution-cards.json": {"Leyline of the Void"},
        }
        cards, rulings = [], []
        for name, names in selection.items():
            data = json.loads((fixtures / name).read_bytes())
            rows = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in rows} == names
            oracle_ids = {row["oracle_id"] for row in rows}
            cards.extend(rows)
            rulings.extend(row for row in data["rulings"] if row["oracle_id"] in oracle_ids)
        support = local / "existing-support.json"
        support.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
        db = local / "loyalty-surveil-stun.sqlite3"
        build_fixture_database([support, fixtures / "surveil-recovery-loyalty-stun-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Surveil and stun", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    def source(self, game):
        card = self.add(game.engine, CHANDRA)
        card.counters["loyalty"] = 4
        self.assert_closed(game, card)
        return card

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def ability(self, game, source, prefix):
        ability, = [ability for ability in game.engine._activated_abilities(source)
                    if ability.effect_text.casefold().startswith(prefix)]
        return f"activate:{source.ref}:{ability.ability_id}"

    def activate_surveil(self, game, source):
        self.accept(game, "A", {"action_id": self.ability(game, source, "surveil 1.")})
        self.assertEqual(5, self.current(game, source).counters["loyalty"])

    def choose_surveil(self, game, *, card, into_graveyard=True):
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual([card.ref], [row["id"] for row in decision["ctx"]["objects"]])
        partition = {"top": [] if into_graveyard else [card.ref],
                     "graveyard": [card.ref] if into_graveyard else []}
        self.accept(game, "A", {"action_id": "choose", "cards": partition})

    def test_private_surveil_moves_only_its_eligible_committed_card_to_hand(self):
        game = self.session(180101)
        source = self.source(game)
        top = self.add(game.engine, "Naturalize", zone="library", ref="chill-private-top")
        decoy = self.add(game.engine, "Naturalize", zone="graveyard", ref="chill-older-graveyard")
        self.prepare(game)
        self.checkpoint(game)
        self.activate_surveil(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(top.ref, json.dumps(packet))
        self.reject(game, "A", {"action_id": "choose", "cards": {"top": [], "graveyard": [decoy.ref]}})
        original = top.logical_object_id
        game = self.replay(game, load=True)
        self.choose_surveil(game, card=top)
        current = self.current(game, top)
        self.assertEqual(("hand", "A"), (current.zone, current.owner))
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual("graveyard", self.current(game, decoy).zone)
        self.assertEqual(2, current.zone_change_counter)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_land_creature_and_kept_top_do_not_return(self):
        for index, name in enumerate(("Plains", "Grizzly Bears", "Naturalize")):
            with self.subTest(name=name):
                game = self.session(180110 + index)
                source = self.source(game)
                top = self.add(game.engine, name, zone="library", ref=f"chill-other-top-{index}")
                self.prepare(game)
                self.checkpoint(game)
                self.activate_surveil(game, source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.choose_surveil(game, card=top, into_graveyard=index < 2)
                self.assertEqual("graveyard" if index < 2 else "library", self.current(game, top).zone)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_competing_surveil_redirects_wait_privately_and_do_not_return(self):
        game = self.session(180120)
        source = self.source(game)
        voidwalker = self.add(game.engine, "Dauthi Voidwalker", seat="B")
        leyline = self.add(game.engine, "Leyline of the Void", seat="B")
        top = self.add(game.engine, "Naturalize", zone="library", ref="chill-diverted-top")
        self.assert_closed(game, voidwalker)
        self.assert_closed(game, leyline)
        self.prepare(game)
        self.checkpoint(game)
        self.activate_surveil(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose_surveil(game, card=top)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("library", self.current(game, top).zone)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.accept(game, "A", {"action_id": "choose", "choices": {"replacement": options[0]["id"]}})
        self.assertEqual("exile", self.current(game, top).zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_zero_x_still_requires_one_legal_target_and_taps(self):
        game = self.session(180130)
        source = self.source(game)
        target = self.add(game.engine, "Sol Ring", seat="B")
        wrong = self.add(game.engine, "Plains", seat="B")
        self.prepare(game)
        self.checkpoint(game)
        action = self.ability(game, source, "tap target")
        for invalid in ({"x": -1, "targets": [target.ref]}, {"x": 5, "targets": [target.ref]},
                        {"x": 0, "targets": []}, {"x": 0, "targets": [wrong.ref]}):
            self.reject(game, "A", {"action_id": action, **invalid})
        self.accept(game, "A", {"action_id": action, "x": 0, "targets": [target.ref]})
        self.assertEqual(4, source.counters["loyalty"])
        self.assertEqual(0, game.state.stack[0].x_value)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.current(game, target).tapped)
        self.assertFalse(self.current(game, target).counters.get("stun"))
        self.priority(game, "A")
        self.reject(game, "A", {"action_id": self.ability(game, source, "surveil 1.")})
        self.replay(game, load=True)

    def test_paid_x_remains_after_source_death_and_stuns_an_already_tapped_artifact(self):
        game = self.session(180140)
        source = self.source(game)
        target = self.add(game.engine, "Sol Ring", seat="B")
        target.tapped = True
        key = self.add(game.engine, "Voltaic Key", seat="B")
        self.prepare(game)
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        self.accept(game, "A", {"action_id": self.ability(game, source, "tap target"),
                                "x": 4, "targets": [target.ref]})
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual(4, game.state.stack[0].x_value)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, self.current(game, target).counters["stun"])
        self.priority(game, "B")
        self.accept(game, "B", {"action_id": self.ability(game, key, "untap target"),
                                "targets": [target.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.current(game, target).tapped)
        self.assertEqual(3, self.current(game, target).counters["stun"])
        self.replay(game, load=True)

    def test_blinked_target_invalidates_both_instructions_without_refund(self):
        game = self.session(180150)
        source = self.source(game)
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        old = target.logical_object_id
        self.prepare(game)
        game.state.players["B"].mana_pool["W"] = 1
        self.checkpoint(game)
        self.accept(game, "A", {"action_id": self.ability(game, source, "tap target"),
                                "x": 2, "targets": [target.ref]})
        self.cast_for(game, "B", blink, [target.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old, self.current(game, target).logical_object_id)
        self.assertFalse(self.current(game, target).tapped)
        self.assertFalse(self.current(game, target).counters.get("stun"))
        self.assertEqual(2, self.current(game, source).counters["loyalty"])
        self.replay(game, load=True)

    def test_activation_mutations_lose_exact_surveillance_or_stun(self):
        game = self.session(180160)
        source = self.source(game)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        recover, = [program for program in programs if RECOVERY in program.capability_dependencies]
        stun, = [program for program in programs if STUN in program.capability_dependencies]
        self.assertIn(RECOVERY, recovery_surveil_runtime_dependencies(recover))
        self.assertIn(STUN, announced_stun_runtime_dependencies(stun))
        with self.assertRaises(ValueError):
            recovery_surveil_runtime_dependencies(
                replace(recover, effects=({**recover.effects[0], "count": 2},)))
        with self.assertRaises(ValueError):
            announced_stun_runtime_dependencies(replace(stun, effects=stun.effects[::-1]))
