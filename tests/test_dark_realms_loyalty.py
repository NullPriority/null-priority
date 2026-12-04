"""Native subtype search, resolution sign choice and ongoing emblem mana."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import (
    EMBLEM_LAND_MANA_CAPABILITY, EMBLEM_LAND_MANA_COVERAGE, EMBLEM_PROGRAM_ANNOTATION, CompiledEmblemSpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_target_interactions import LAND_COUNT_SIGN_CAPABILITY
from scripts.build_test_database import build_fixture_database


NAME = "Liliana of the Dark Realms"
PROFILE = "commander_review"


class DarkRealmsLoyaltyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "dark-realms-loyalty.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_DARK_REALMS_TEST_FIXTURE",
                                      ROOT / "tests/fixtures/dark-realms-loyalty-cards.json"))
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Swamp loyalty", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
                                  [commander])

    def begin(self, game, source, loyalty, *strict):
        source.counters["loyalty"] = loyalty
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, *strict):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 0})
        self.checkpoint(game)

    def act(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def loyalty(self, game, source, delta, target=None):
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        ability, = [ability for ability in game.engine._activated_abilities(current) if ability.loyalty_delta == delta]
        action = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto"}
        if target is not None:
            action["targets"] = [target.ref]
        self.act(game, "A", action)

    def test_whole_card_and_independent_signed_choice_and_command_grant_authority(self):
        record = self.db.lookup(NAME)
        settings = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for old, new in (("+X/+X or -X/-X", "+X/+X and -X/-X"),
                         ("Swamps you control have", "Swamps your opponents control have")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **settings).status)

        game = self.session(200000)
        source = self.add(game.engine, NAME)
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        sign, = [p for p in programs if LAND_COUNT_SIGN_CAPABILITY in p.capability_dependencies]
        grant, = [p for p in programs if EMBLEM_LAND_MANA_COVERAGE in p.coverage]
        self.assertEqual(("characteristics.evaluate", "command"), (grant.event, grant.active_zone))
        for chosen, cap in ((sign, LAND_COUNT_SIGN_CAPABILITY), (grant, EMBLEM_LAND_MANA_CAPABILITY)):
            deps = tuple(dep for dep in chosen.capability_dependencies if dep != cap)
            changed = replace(chosen, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, result["blockers"])

    def test_plus_one_reveals_only_selected_swamp_and_shuffles_even_when_declined(self):
        for choose in (True, False):
            with self.subTest(choose=choose):
                game = self.session(200001 + choose)
                source = self.add(game.engine, NAME)
                shrine = self.add(game.engine, "Godless Shrine", zone="library", ref="private-nonbasic-swamp")
                basic = self.add(game.engine, "Swamp", zone="library", ref="private-basic-swamp")
                vault = self.add(game.engine, "Vault of Whispers", zone="library", ref="private-black-non-swamp")
                self.begin(game, source, 3)
                self.loyalty(game, source, 1)
                self.assertEqual(4, game.state.cards[source.object_id].counters["loyalty"])
                pending = self.resolve(game)
                self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
                packet = game.packet("pilot:A", full=True)["decision"]
                schema = packet["legal_actions"][0]["choice_schema"]
                self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
                self.assertEqual({basic.ref, shrine.ref}, set(schema["legal_refs"]))
                for seat in "BCD":
                    visible = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertTrue(all(card.ref not in visible for card in (basic, shrine, vault)))
                self.act(game, "A", {"action_id": "choose", "search_cards": [vault.ref]}, accepted=False)
                before = game.state.players["A"].stats.get("shuffle_count", 0)
                game = self.replay(game, load=True)
                self.act(game, "A", {"action_id": "choose", "search_cards": [shrine.ref] if choose else []})
                result = game.state.cards[shrine.object_id]
                self.assertEqual("hand" if choose else "library", result.zone)
                if choose:
                    self.assertEqual(set("ABCD"), set(result.known_to))
                self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
                events = [event for event in game.state.events if event.code in {"library.search", "library.shuffle"}]
                self.assertEqual(["library.search", "library.shuffle"], [event.code for event in events[-2:]])
                self.replay(game, load=True)

    def test_minus_three_chooses_sign_at_resolution_after_swamp_loss_and_source_departure(self):
        for choice, retained, expected in (("increase", True, 3), ("decrease", True, 1), ("decrease", False, 2)):
            with self.subTest(choice=choice, retained=retained):
                game = self.session(200010 + expected)
                source = self.add(game.engine, NAME)
                shrine = self.add(game.engine, "Godless Shrine")
                if retained:
                    self.add(game.engine, "Swamp", ref="remaining-basic-swamp")
                self.add(game.engine, "Vault of Whispers")
                self.add(game.engine, "Swamp", seat="B", ref="opposing-basic-swamp")
                fresh = self.add(game.engine, "Swamp", zone="hand", ref="later-basic-swamp")
                target = self.add(game.engine, "Grizzly Bears", seat="C")
                mine = self.add(game.engine, "Strip Mine", seat="B")
                self.begin(game, source, 3, mine)
                self.loyalty(game, source, -3, target)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual([target.ref], game.state.stack[-1].targets)

                self.priority(game, "B")
                removal, = [a for a in game.engine._activated_abilities(mine) if not a.mana_ability]
                self.act(game, "B", {"action_id": f"activate:{mine.ref}:{removal.ability_id}",
                                     "targets": [shrine.ref], "pay": "auto"})
                pending = self.resolve(game)
                self.assertEqual("graveyard", game.state.cards[shrine.object_id].zone)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.act(game, "D", {"action_id": "choose", "choice": choice}, accepted=False)
                self.act(game, "A", {"action_id": "choose", "choice": "double"}, accepted=False)
                game = self.replay(game, load=True)
                self.act(game, "A", {"action_id": "choose", "choice": choice})
                self.assertEqual([expected, expected],
                                 [game.engine._numeric_stat(target.object_id, stat) for stat in ("power", "toughness")])
                self.priority(game, "A")
                self.act(game, "A", {"action_id": f"play-land:{fresh.ref}"})
                self.assertEqual(expected, game.engine._numeric_stat(target.object_id, "power"))
                self.replay(game, load=True)

    def test_illegal_target_offers_no_sign(self):
        game = self.session(200020)
        source = self.add(game.engine, NAME)
        target = self.add(game.engine, "Grizzly Bears", seat="C")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self.begin(game, source, 4, bounce)
        self.loyalty(game, source, -3, target)
        self.cast(game, "B", bounce, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertFalse(any(event.code == "permanent.stats" for event in game.state.events))
        self.replay(game, load=True)

    def test_emblem_grants_four_actual_black_to_live_controlled_swamps(self):
        game = self.session(200030)
        source = self.add(game.engine, NAME)
        shrine = self.add(game.engine, "Godless Shrine")
        basic = self.add(game.engine, "Swamp", ref="current-owned-swamp")
        vault = self.add(game.engine, "Vault of Whispers")
        foreign = self.add(game.engine, "Swamp", seat="B", ref="foreign-swamp")
        late = self.add(game.engine, "Swamp", zone="hand", ref="late-emblem-swamp")
        spell = self.add(game.engine, "Phyrexian Arena", zone="hand")
        self.begin(game, source, 6, spell)
        self.loyalty(game, source, -6)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        self.assertEqual(("A", "A", "command"), (emblem.owner, emblem.controller, emblem.zone))
        spec = CompiledEmblemSpec.from_dict(emblem.annotations[EMBLEM_PROGRAM_ANNOTATION])
        child, = spec.abilities
        self.assertIn(EMBLEM_LAND_MANA_CAPABILITY, child.capabilities)

        def granted(card):
            abilities = game.engine._activated_abilities(game.state.cards[card.object_id])
            return [ability for ability in abilities if ability.ability_id.startswith("ability:granted:")]

        self.assertFalse(granted(vault))
        self.assertFalse(granted(foreign))
        self.assertEqual(1, len(granted(basic)))
        grant, = granted(shrine)
        original = game.engine._activated_abilities(game.state.cards[shrine.object_id])
        self.assertTrue({"intrinsic_plains", "intrinsic_swamp"} <= {ability.ability_id for ability in original})

        game = self.replay(game, load=True)
        self.priority(game, "A")
        command = {"action_id": f"activate:{shrine.ref}:{grant.ability_id}", "mana_output": {"B": 4}, "pay": "auto"}
        self.act(game, "B", command, accepted=False)
        self.act(game, "A", {**command, "mana_output": {"B": 3}}, accepted=False)
        self.act(game, "A", command)
        self.assertFalse(game.state.stack)
        self.assertEqual(4, game.state.players["A"].mana_pool["B"])
        self.assertTrue(game.state.cards[shrine.object_id].tapped)
        self.act(game, "A", {"action_id": f"cast:{spell.ref}", "pay": "manual", "payment": {"B": 3}})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.players["A"].mana_pool["B"])
        self.priority(game, "A")
        self.act(game, "A", {"action_id": f"play-land:{late.ref}"})
        self.assertEqual(1, len(granted(late)))
        self.replay(game, load=True)
