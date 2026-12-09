"""Original prospective animated-entry tests for functional-01 enrollment."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AnnouncedGraveyardAnimationWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "animated-entry.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902118", "name": "Gather the Escapements",
             "type_line": "Sorcery", "mana_cost": "{X}{W}", "colors": ["W"], "color_identity": ["W"], "cmc": 1,
             "oracle_text": "Return up to X target artifact and/or non-Aura enchantment cards each with mana value X or less from your graveyard to the battlefield. If X is 3 or more, those permanents are 3/5 creatures in addition to their other types."},
            {"oracle_id": "00000000-0000-4000-8000-000000903118", "name": "Ancient Escapement",
             "type_line": "Artifact", "mana_cost": "{0}", "cmc": 0},
            {"oracle_id": "00000000-0000-4000-8000-000000904118", "name": "The Workshop Vow",
             "type_line": "Enchantment", "mana_cost": "{2}", "cmc": 2},
            {"oracle_id": "00000000-0000-4000-8000-000000905118", "name": "Elmgrove Link",
             "type_line": "Enchantment — Aura", "keywords": ["Enchant"], "oracle_text": "Enchant creature"},
            {"oracle_id": "00000000-0000-4000-8000-000000906118", "name": "Stoneworks Foreman",
             "type_line": "Creature — Gnome", "power": "1", "toughness": "3",
             "oracle_text": "Whenever another creature you control enters, you gain 1 life."},
            {"oracle_id": "00000000-0000-4000-8000-000000907118", "name": "Vault of Heavy Parts",
             "type_line": "Artifact", "mana_cost": "{4}", "cmc": 4},
            {"oracle_id": "00000000-0000-4000-8000-000000908118", "name": "Completely Different Relay",
             "type_line": "Artifact", "mana_cost": "{0}", "cmc": 0},
            {"oracle_id": "fdfac093-a5c0-47b4-9052-e0af517d83cf", "name": "Dance of the Manse",
             "type_line": "Sorcery", "mana_cost": "{X}{W}{U}", "colors": ["W", "U"], "color_identity": ["W", "U"], "cmc": 2,
             "oracle_text": "Return up to X target artifact and/or non-Aura enchantment cards each with mana value X or less from your graveyard to the battlefield. If X is 6 or more, those permanents are 4/4 creatures in addition to their other types."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "animated-entry.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/estrids-invocation-copy-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Escapement Workshop", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _scene(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, "Gather the Escapements", zone="hand")
        observer = self.add(game.engine, "Stoneworks Foreman")
        zero = self.add(game.engine, "Ancient Escapement", zone="graveyard")
        other_zero = self.add(game.engine, "Completely Different Relay", zone="graveyard")
        two = self.add(game.engine, "The Workshop Vow", zone="graveyard")
        aura = self.add(game.engine, "Elmgrove Link", zone="graveyard")
        high = self.add(game.engine, "Vault of Heavy Parts", zone="graveyard")
        foreign = self.add(game.engine, "Ancient Escapement", seat="B", zone="graveyard", ref="FOREIGN")
        for card in (spell, observer, zero, other_zero, two, aura, high, foreign):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "W": 1})
        self.checkpoint(game)
        offer = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if row["id"] == f"cast:{spell.ref}")
        return game, spell, observer, zero, other_zero, two, aura, high, foreign, offer

    @staticmethod
    def _submission(offer, x, cards):
        return {"action_id": offer["id"], "pay": "auto", "x": x, "targets": [card.ref for card in cards]}

    def test_joint_announcement_rejects_excess_count_mana_and_aura_then_replays_zero(self):
        game, spell, observer, zero, other_zero, two, aura, high, foreign, offer = self._scene(902118)
        self.assertEqual({zero.ref, other_zero.ref, two.ref}, set(offer["target_schema"]["legal_refs"]))
        starting_state = authoritative_state_hash(game.state)
        for x, cards in ((0, [zero]), (1, [zero, other_zero]), (1, [two]), (3, [aura]),
                         (3, [foreign]), (3, [high])):
            with self.subTest(x=x, choices=tuple(card.ref for card in cards)):
                result = game.act("pilot:A", self._submission(offer, x, cards))
                self.assertFalse(result.ok)
                self.assertEqual(starting_state, authoritative_state_hash(game.state))
        result = game.act("pilot:A", self._submission(offer, 0, []))
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in (zero, other_zero, two)))
        self.replay(game, load=True)

    def _run_entry(self, x, seed, expected_creatures):
        game, _, observer, zero, _, two, _, _, _, offer = self._scene(seed)
        original = {card.object_id: card.logical_object_id for card in (zero, two)}
        life = game.state.players["A"].life
        result = game.act("pilot:A", self._submission(offer, x, [zero, two]))
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        while game.state.stack and game.state.stack[-1].kind == "spell":
            actor = game.pending_principals()[0]
            self.assertTrue(game.act(actor, {"action_id": "pass"}).ok)
        for model in (zero, two):
            current = game.state.cards[model.object_id]
            self.assertEqual("battlefield", current.zone)
            self.assertNotEqual(original[model.object_id], current.logical_object_id)
            data = game.engine._effective_card_data(current)
            types, _, _ = game.engine._type_parts(data["type_line"])
            self.assertEqual(expected_creatures, "creature" in types)
            if expected_creatures:
                self.assertEqual((3, 5), tuple(game.engine._numeric_stat(current.object_id, stat) for stat in ("power", "toughness")))
                copy = game.engine._copyable_characteristics(current)
                self.assertNotIn("creature", game.engine._type_parts(copy["type_line"])[0])
        pending = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        if expected_creatures:
            if game.state.pending_decision.kind == "trigger.order":
                group = next(group for group in game.state.pending_trigger_batches[0].groups if group.controller == "A")
                self.assertEqual(2, len(group.items))
                order = {"action_id": "order", "triggers": [item.ref for item in group.items]}
                self.assertTrue(game.act("pilot:A", order).ok)
            else:
                self.assertEqual(2, len(pending))
            self.settle(game)
        else:
            self.assertFalse(pending)
        self.assertEqual(life + (2 if expected_creatures else 0), game.state.players["A"].life)
        self.replay(game, load=True)

    def test_below_threshold_enters_unanimated_and_above_threshold_is_seen_by_entry_trigger(self):
        self._run_entry(2, 903118, False)
        self._run_entry(3, 904118, True)

    def _dance(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, "Dance of the Manse", zone="hand")
        return game, spell

    def test_dance_of_the_manse_can_return_and_animate_fourteen_eligible_cards(self):
        game, spell = self._dance(907118)
        cards = [self.add(game.engine, "The Workshop Vow" if index % 2 else "Ancient Escapement",
                          zone="graveyard", ref=f"dance-target-{index}") for index in range(15)]
        self.prepare(game, mana={"C": 14, "W": 1, "U": 1})
        self.checkpoint(game)
        offer = self.action(game, "A", spell)
        self.assertEqual(14, offer["target_schema"]["groups"][0]["max"])
        self.assertEqual({card.ref for card in cards}, set(offer["target_schema"]["legal_refs"]))
        self.assertFalse(game.act("pilot:A", self._submission(offer, 14, cards)).ok)
        receipt = game.act("pilot:A", self._submission(offer, 14, cards[:14]))
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertIsNone(self.resolve(game))
        for card in cards[:14]:
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
            self.assertEqual((4, 4), tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")))
        self.assertEqual("graveyard", game.state.cards[cards[-1].object_id].zone)

    def test_dance_copy_choice_excludes_other_members_of_the_same_entry_batch(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                game, spell = self._dance(908118 + int(reverse))
                existing = self.add(game.engine, "Dueling Grounds", ref="existing-copy-source")
                invocation = self.add(game.engine, "Estrid's Invocation", zone="graveyard", ref="entering-copier")
                other = self.add(game.engine, "The Workshop Vow", zone="graveyard", ref="simultaneous-enchantment")
                self.prepare(game, mana={"C": 6, "W": 1, "U": 1})
                self.checkpoint(game)
                offer = self.action(game, "A", spell)
                targets = [other, invocation] if reverse else [invocation, other]
                receipt = game.act("pilot:A", self._submission(offer, 6, targets))
                self.assertTrue(receipt.ok, receipt.summary)
                self.assertEqual("replacement.order", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                copies = [option for option in options if not option["id"].startswith("decline:")]
                self.assertEqual(1, len(copies))
                self.assertIn(existing.ref, copies[0]["label"])
                self.assertNotIn(other.ref, str(options))
                self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                receipt = game.act("pilot:A", {"action_id": "choose", "replacement": copies[0]["id"]})
                self.assertTrue(receipt.ok, receipt.summary)
                self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
                self.assertEqual("Dueling Grounds", game.engine.display_name(invocation.object_id))

    def test_runtime_rejects_unbound_or_mismatched_animation_shape(self):
        game, spell, *_ = self._scene(905118)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        marker = "announced_graveyard_animation"
        effect, = program.effects
        for changed in (replace(program, target_schema={key: value for key, value in program.target_schema.items()
                                                         if key != "announced_mana_value_limit"}),
                        replace(program, event="step.begin"),
                        replace(program, effects=({**effect, marker: {**effect[marker], "announced_x": 9}},))):
            binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)

    def test_missing_prospective_mutation_changes_the_entry_observation(self):
        from quorune.rules import announced_graveyard_animation as owner
        original = owner.prepare_announced_graveyard_animation_entry

        def omit_effect(host, intent, cards):
            return {key: value for key, value in original(host, intent, cards).items()
                    if key != "entry_characteristic_additions"}

        with patch.object(owner, "prepare_announced_graveyard_animation_entry", side_effect=omit_effect):
            with self.assertRaises(AssertionError):
                self._run_entry(3, 906118, True)
