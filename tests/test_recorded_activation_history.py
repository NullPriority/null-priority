"""Use committed actions to establish current-turn activation conditions."""

from dataclasses import replace
import json
from pathlib import Path
import scenario_protocol_fixture as scenario
import tempfile
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from common import ROOT
from fixture_db_support import write_fixture_card_subset
from native_database_fixture import finish_native_database
from quorune.activation_condition_model import ActivationCondition, activation_restriction_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.public_history_query_model import CONTROLLED_SUBTYPE_ENTRY_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY
from quorune.record import authoritative_state_hash
from runtime_assertion_support import advance_journey_until, assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database


class RecordedActivationHistoryTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "recorded-activation-history-cards.json"

    def test_cycling_enables_discard_condition_before_draw_and_replays(self):
        game = self.session(602610)
        source = self.add(game.engine, "Gilt-Blade Prowler")
        source.acquired_control_turn_count = -1
        cycle = self.add(game.engine, "Drifting Meadow", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3})
        ability, = game.engine._activated_abilities(source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cycling, = [a for a in actions if a["id"].startswith(f"activate:{cycle.ref}:")]
        self.play(game, cycling["id"], pay="auto")
        self.assertEqual("graveyard", game.state.cards[cycle.object_id].zone)
        game = self.replay(game, load=True)
        life = game.state.players["A"].life
        hand = len(game.state.players["A"].zones["hand"])
        self.play(game, action, pay="auto")
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_same_public_event_requires_complete_clause(self):
        for clause in ("discarded a card this turn", "sacrificed an artifact this turn"):
            condition = activation_restriction_spec("if you " + clause)
            self.assertIsNotNone(condition)
            self.assertEqual(condition, activation_restriction_spec("if you've " + clause))
            self.assertIsNone(activation_restriction_spec("if you've " + clause + " during combat"))


_SUBTYPE_ENTRY_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "70c268af-3fb4-42b8-a87a-d06d33c1c641",
            "name": "Cleaving Reaper", "mana_cost": "{3}{B}{B}", "cmc": 5.0,
            "type_line": "Creature — Angel Berserker",
            "oracle_text": (
                "Flying, trample\nPay 3 life: Return this card from your graveyard to your hand. Activate "
                "only if you had an Angel or Berserker enter the battlefield under your control this turn."
            ),
            "power": "5", "toughness": "3", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2022-11-21", "colors": ["B"], "color_identity": ["B"],
            "keywords": ["Flying", "Trample"], "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "5bb06e6f-e3af-4caa-b66d-77248ad46b61",
            "name": "Lilypad Village", "mana_cost": "", "cmc": 0.0,
            "type_line": "Land",
            "oracle_text": (
                "{T}: Add {C}.\n{T}: Add {U}. Spend this mana only to cast a creature spell.\n{U}, {T}: "
                "Surveil 2. Activate only if a Bird, Frog, Otter, or Rat entered the battlefield under "
                "your control this turn."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2024-08-02", "colors": [], "color_identity": ["U"], "keywords": ["Surveil"],
            "faces": [], "produced_mana": ["C", "U"],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal", "standard": "legal",
                "standardbrawl": "legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "70c268af-3fb4-42b8-a87a-d06d33c1c641",
            "published_at": "2021-02-05", "source": "wotc",
            "comment": (
                "The Angel or Berserker doesn't have to still be under your control in order to activate "
                "Cleaving Reaper's ability. Additionally, the Angel or Berserker could have entered the "
                "battlefield under your control at any point in the turn, even before Cleaving Reaper was "
                "put into the graveyard."
            ),
        },
        {
            "oracle_id": "5bb06e6f-e3af-4caa-b66d-77248ad46b61",
            "published_at": "2024-07-26", "source": "wotc",
            "comment": (
                "It doesn’t matter what happens to the Bird, Frog, Otter, or Rat that turn after it "
                "enters. It could leave the battlefield, leave your control, or stop being one of those "
                "creature types. As long as one entered the battlefield under your control that turn, you "
                "can activate Lilypad Village’s last ability."
            ),
        },
    ],
}


class ControlledSubtypeEntryActivationTests(ActivatedOracleFixture, unittest.TestCase):
    """Entries use the controller and subtype at entry. CR 602.2 checks history before paying."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = (
            "Isamaru, Hound of Konda", "Plains", "Island", "Swamp", "Mountain", "Unsummon",
            "Raging Goblin", "Serra Angel", "Suntail Hawk", "Merfolk of the Pearl Trident",
        )
        payload = {**_SUBTYPE_ENTRY_FIXTURE, "cards": [
            *_SUBTYPE_ENTRY_FIXTURE["cards"], *(shared[name] for name in support),
        ]}
        source = directory / "entry-restrictions.json"
        source.write_text(json.dumps(payload), encoding="utf-8")
        database = directory / "entry-restrictions.sqlite3"
        build_fixture_database([
            source,
            write_fixture_card_subset(fixtures, directory, "attacking-card-entry-cards.json", {"Typhoid Rats"}),
            write_fixture_card_subset(fixtures, directory, "activation-public-state-cards.json",
                                      {"Kitsa, Otterball Elite"}),
            write_fixture_card_subset(fixtures, directory, "legendary-equipped-attack-tokens-cards.json",
                                      {"Yargle, Glutton of Urborg"}),
        ], database)
        finish_native_database(cls, database, deck_name="Recorded entries",
                               commander="Isamaru, Hound of Konda", land="Plains")

    def command(self, game, source):
        current = game.state.cards[source.object_id]
        ability, = [a for a in game.engine._activated_abilities(current) if not a.mana_ability]
        return {"action_id": f"activate:{current.ref}:{ability.ability_id}", "pay": "auto"}

    def offered(self, game):
        self.priority(game, "A")
        return {a["id"] for a in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

    def assert_unavailable(self, game, source):
        command = self.command(game, source)
        self.assertNotIn(command["action_id"], self.offered(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_printed_restrictions_use_distinct_recorded_entry_leaves(self):
        game = self.session(602620)
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, zone, subtypes in (
            ("Cleaving Reaper", "graveyard", ("angel", "berserker")),
            ("Lilypad Village", "battlefield", ("bird", "frog", "otter", "rat")),
        ):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **settings)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                node, = [n for n in face.nodes if n.kind == "activated_ability"]
                printed = record.oracle_text.splitlines()[-1]
                self.assertEqual(printed, record.oracle_text[node.span.start:node.span.end])
                self.assertEqual(zone, node.active_zone)
                for cap in ("activation.condition.fixed_public_state",
                            PUBLIC_HISTORY_QUERY_CAPABILITY, CONTROLLED_SUBTYPE_ENTRY_CAPABILITY):
                    self.assertIn(cap, node.capability_dependencies)
                source = self.add(game.engine, name, zone=zone)
                self.assert_closed(game, source)
                ability, = [a for a in game.engine._activated_abilities(source) if not a.mana_ability]
                condition, = ability.activation_conditions
                self.assertEqual(condition, ActivationCondition.from_dict(condition.to_dict()))
                state = condition.public_state
                self.assertEqual((6, "any"), (state.schema_version, state.kind.value))
                self.assertEqual(subtypes, tuple(term.history_query.creature_subtype for term in state.terms))
                for term in state.terms:
                    self.assertEqual(
                        ("history_count_at_least", 1, "permanent_entered", "controller"),
                        (term.kind.value, term.amount, term.history_query.event, term.history_query.relation),
                    )
                if zone == "graveyard":
                    self.assertEqual(3, node.cost["life_payment"])
                    self.assertEqual("hand", node.effects[0]["destination"])
                else:
                    self.assertEqual(2, sum(n.kind == "mana_ability" for n in face.nodes))
                    self.assertTrue(node.cost["tap_source"])
                    self.assertEqual(1, node.cost["mana"]["U"])
                    self.assertEqual([{"op": "surveil", "player": "$controller", "count": 2}], list(node.effects))
                for old, new in (("this turn", "last turn"), (" or ", " and "), (subtypes[0].title(), "Unknownkind")):
                    changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(changed, **settings).material_residuals, changed.oracle_text)
        for subject in ("you had an Angel or Angel enter", "a Bird, Frog, or Rat entered",
                        "a Bird, Frog, Otter, Rat, or Bat entered"):
            clause = f"if {subject} the battlefield under your control this turn"
            self.assertIsNone(activation_restriction_spec(clause))

    def test_reaper_requires_a_committed_entry_and_three_life_even_after_the_entrant_leaves(self):
        for index, (name, lands, life) in enumerate((
            ("Serra Angel", ["Plains"] * 5, 40),
            ("Raging Goblin", ["Mountain"], 40),
            ("Raging Goblin", ["Mountain"], 2),
        )):
            with self.subTest(entrant=name, life=life):
                game = self.session(602621 + index)
                game.state.config.semantic_policy = "trusted_only"
                game.state.players["A"].life = life
                source = self.add(game.engine, "Cleaving Reaper", zone="graveyard")
                creature = self.add(game.engine, name, zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                for number, land in enumerate(lands):
                    self.add(game.engine, land, ref=f"entry-mana-{number}")
                scenario.prepare_checkpoint(self, game, source)
                self.assert_unavailable(game, source)
                self.cast_for(game, "A", creature)
                self.assert_unavailable(game, source)
                self.assertIsNone(self.resolve(game))
                self.cast_for(game, "B", bounce, [creature.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[creature.object_id].zone)
                game = self.replay(game, load=True)
                if life < 3:
                    self.assert_unavailable(game, source)
                else:
                    command = self.command(game, source)
                    self.assertIn(command["action_id"], self.offered(game))
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertEqual(life - 3, game.state.players["A"].life)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    for seat in "BCD":
                        self.assertNotIn("hand", game.packet("pilot:" + seat, full=True)["state"]["players"]["A"])
                self.replay(game, load=True)

    def test_private_surveil_after_each_subtype_and_late_graveyard_entry(self):
        for index, (entrant, lands) in enumerate((
            ("Suntail Hawk", ["Plains", "Mountain", "Island"]),
            ("Yargle, Glutton of Urborg", ["Swamp"] + ["Island"] * 5),
            ("Kitsa, Otterball Elite", ["Island"] * 3),
            ("Typhoid Rats", ["Swamp", "Island"]),
        )):
            with self.subTest(entrant=entrant):
                game = self.session(602630 + index)
                game.state.config.semantic_policy = "trusted_only"
                village = self.add(game.engine, "Lilypad Village", zone="hand")
                creature = self.add(game.engine, entrant, zone="hand", ref="entrant")
                reaper = self.add(game.engine, "Cleaving Reaper", zone="library", ref="private-reaper")
                keep = self.add(game.engine, "Unsummon", zone="library", ref="keep-private")
                basics = [self.add(game.engine, land, ref=f"support-{i}") for i, land in enumerate(lands)]
                if index == 0:
                    berserker = self.add(game.engine, "Raging Goblin", zone="hand")
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="opposing-bounce")
                    self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, village, reaper)
                if index == 0:
                    self.cast_for(game, "A", berserker)
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", creature)
                self.assertIsNone(self.resolve(game))
                if index == 0:
                    self.cast_for(game, "B", bounce, [creature.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[creature.object_id].zone)
                self.play(game, "play-land:" + village.ref)
                command = self.command(game, village)
                self.assertIn(command["action_id"], self.offered(game))
                untapped, = [game.state.cards[c.object_id] for c in basics if not game.state.cards[c.object_id].tapped]
                self.assertEqual("Island", untapped.printed_name)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[untapped.object_id].tapped)
                self.assertTrue(game.state.cards[village.object_id].tapped)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual([keep.ref, reaper.ref], [row["id"] for row in ctx["objects"]])
                for seat in "BCD":
                    packet = game.packet("pilot:" + seat, full=True)
                    self.assertIsNone(packet["decision"])
                    self.assertNotIn(keep.ref, json.dumps(packet))
                    self.assertNotIn(reaper.ref, json.dumps(packet))
                choice = {"action_id": "choose", "cards": {"top": [keep.ref], "graveyard": [reaper.ref]}}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", choice)
                duplicate = {"action_id": "choose", "cards": {"top": [keep.ref], "graveyard": [keep.ref]}}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", duplicate)
                scenario.accepted_action(self, game.act, "pilot:A", choice)
                self.assertEqual(keep.object_id, game.state.players["A"].zones["library"][-1])
                self.assertEqual("graveyard", game.state.cards[reaper.object_id].zone)
                if index == 0:
                    self.play(game, self.command(game, reaper)["action_id"], pay="auto")
                    self.assertEqual(37, game.state.players["A"].life)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[reaper.object_id].zone)
                else:
                    self.assert_unavailable(game, reaper)
                loaded = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))

    def test_village_mana_is_immediate_and_only_blue_is_restricted_to_creature_spells(self):
        for index, color in enumerate(("C", "U")):
            game = self.session(602640 + index)
            game.state.config.semantic_policy = "trusted_only"
            source = self.add(game.engine, "Lilypad Village")
            reaper = self.add(game.engine, "Cleaving Reaper")
            creature = self.add(game.engine, "Merfolk of the Pearl Trident", zone="hand")
            bounce = self.add(game.engine, "Unsummon", zone="hand")
            scenario.prepare_checkpoint(self, game, source, reaper)
            self.assertTrue({"flying", "trample"}.issubset(game.engine._combat_keywords(reaper)))
            ability, = [a for a in game.engine._activated_abilities(source)
                        if a.mana_ability and a.fixed_mana_outputs[0].bundle[color]]
            self.play(game, f"activate:{source.ref}:{ability.ability_id}")
            self.assertFalse(game.state.stack)
            self.assertTrue(game.state.cards[source.object_id].tapped)
            self.assertEqual({color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
            if color == "U":
                self.assertEqual(1, game.engine._restricted_mana("A")["creature_spell_only"]["U"])
                self.assertNotIn("cast:" + bounce.ref, self.offered(game))
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "cast:" + bounce.ref, "targets": [reaper.ref], "pay": "auto"},
                )
                self.cast_for(game, "A", creature)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
                self.assertEqual(0, game.state.players["A"].mana_pool["U"])
            else:
                self.assertFalse(game.engine._restricted_mana("A"))
            self.replay(game, load=True)

    def test_opponents_entries_and_prior_turn_entries_do_not_unlock_either_activation(self):
        for index, actor in enumerate(("A", "B")):
            game = self.session(602650 + index)
            game.state.config.semantic_policy = "trusted_only"
            reaper = self.add(game.engine, "Cleaving Reaper", zone="graveyard")
            village = self.add(game.engine, "Lilypad Village")
            self.add(game.engine, "Island")
            self.add(game.engine, "Mountain", seat=actor)
            self.add(game.engine, "Plains", seat=actor)
            goblin = self.add(game.engine, "Raging Goblin", seat=actor, zone="hand")
            bird = self.add(game.engine, "Suntail Hawk", seat=actor, zone="hand")
            scenario.prepare_checkpoint(self, game, reaper, village, actor=actor, active=actor)
            for entrant in (goblin, bird):
                self.cast_for(game, actor, entrant)
                self.assertIsNone(self.resolve(game))
                if actor == "A" and entrant is goblin:
                    self.assert_unavailable(game, village)
            if actor == "A":
                for source in (reaper, village):
                    self.assertIn(self.command(game, source)["action_id"], self.offered(game))
                advance_journey_until(self, game, lambda g: g.state.active_player == "B"
                                      and g.state.phase == "precombat_main")
            self.assert_unavailable(game, reaper)
            self.assert_unavailable(game, village)
            self.replay(game, load=True)
