import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario_fixture
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.compiler.graveyard_arrival_batch import arrival_batch_spec
from quorune.native_rules import native
from quorune.public_zone_moves import PublicZoneMoveError, PublicZoneMoveSetSpec
from quorune.record import authoritative_state_hash

SPELL = "Thrilling Encore"
ETB = "Twilight Shepherd"


class CreatureArrivalHandTests(SelectedCatalogFixture, unittest.TestCase):
    oracle_id = "d03fd358-ff3f-45ab-9601-07dbb535cb51"

    def setUp(self):
        self.use_selected_catalog()
        self.record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual("No Rest for the Wicked", self.record.name)

    def test_activation_binds_only_owned_creature_arrivals_and_requires_the_native_profile(self):
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.card_programs.trust import FORMAT_INVENTORY_PINS, FORMAT_PROFILE_CAPABILITIES
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry()
        deck = DeckDefinition("Creature arrivals", [DeckEntry(self.record.name)], [])
        report = semantic_preflight(self.db, deck, registry=registry, collect_source_diagnostics=True)
        row, = report["cards"]
        self.assertEqual(("fully_playable", "trusted", [], True),
                         (row["status"], row["trust_level"], row["unresolved"], row["source_hash_match"]))
        self.assertEqual(("exact", 0), (row["oracle_ir"]["status"], row["oracle_ir"]["material_residual_count"]))
        self.assertEqual([], report["data_integrity_blockers"])
        self.assertTrue(report["card_rules_ready"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        program = registry.card_program_for_oracle(self.oracle_id)
        self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
        profile = "commander_review"
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(binding, row["card_program_runtime_binding"])
        self.assertEqual((), FORMAT_PROFILE_CAPABILITIES[profile])
        self.assertNotIn(profile, FORMAT_INVENTORY_PINS)
        self.assertEqual(["format_profile:capability_inventory_incomplete:commander_review"],
                         report["strict_binding_blockers"])
        self.assertFalse(report["trusted_only_ready"])
        self.assert_requires_capability(self.oracle_id, "zone.move.current_turn_graveyard_arrivals")

        body = self.record.oracle_text.split(": ", 1)[1].casefold()
        self.assertEqual(("actor", "hand", None, ["creature"]), native.graveyard_arrival_batch(body))
        spec = arrival_batch_spec(body)
        self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(spec.to_dict()))
        self.assertIsNone(spec.target_refs)
        with self.assertRaises(PublicZoneMoveError):
            replace(spec, query=replace(spec.query, types_any=("artifact",)))
        for old, new in (("this turn", "last turn"), ("your graveyard", "all graveyards"),
                         ("the battlefield", "anywhere"), ("creature cards", "artifact cards")):
            self.assertIsNone(arrival_batch_spec(body.replace(old, new)))

    def _activate(self, game, source, *, paid_zone="graveyard"):
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith("activate:" + current.ref + ":ab1"))
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario_fixture.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(paid_zone, game.state.cards[source.object_id].zone)
        item, = game.state.stack
        self.assertFalse(item.targets)
        self.priority(game, "A")
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_preexisting_deaths_follow_owner_and_exclude_a_later_discard_incarnation(self):
        game = self.session(7132201)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name, zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        regrowth = self.add(game.engine, "Regrowth", zone="hand")
        discard = self.add(game.engine, "Thrill of Possibility", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="own-death")
        stolen = self.add(game.engine, "Grizzly Bears", seat="B", ref="stolen-death")
        stolen.owner = "A"
        opposing = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-death")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="old-grave")
        stale = self.add(game.engine, "Grizzly Bears", ref="rediscarded")
        private = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-hand")
        scenario_fixture.prepare_checkpoint(self, game, source, wrath, regrowth, discard,
                                             mana={"C": 5, "W": 2, "G": 1, "R": 1, "B": 1})
        self.assertEqual(("A", "B"), (stolen.owner, stolen.controller))
        self.cast_for(game, "A", wrath, reserve={"C": 3, "G": 1, "R": 1, "B": 1})
        self.resolve_top(game)
        self.assertIn(stolen.object_id, game.state.players["A"].zones["graveyard"])
        original = game.state.cards[stale.object_id].logical_object_id
        self.cast_for(game, "A", regrowth, [game.state.cards[stale.object_id].ref], reserve={"C": 2, "R": 1, "B": 1})
        self.resolve_top(game)
        self.priority(game, "A")
        scenario_fixture.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", discard)["id"], "pay": "auto",
            "discard_cards": [game.state.cards[stale.object_id].ref], "reserve": {"C": 1, "B": 1},
        })
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[stale.object_id].logical_object_id)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self._activate(game, source)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in (own, stolen, stale)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for card in (own, stolen):
            self.assertIn(card.object_id, game.state.players["A"].zones["hand"])
        for card in (source, stale, old, opposing, wrath, regrowth, discard):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_previous_turn_death_does_not_return_when_activated_on_an_opponents_upkeep(self):
        game = self.session(7132204)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name)
        creature = self.add(game.engine, "Grizzly Bears")
        kill = self.add(game.engine, "Murder", zone="hand")
        scenario_fixture.prepare_checkpoint(self, game, source, kill, mana={"C": 1, "B": 2})
        self.cast_for(game, "A", kill, [creature.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        self._activate(game, source)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.replay(game, load=True)

    def test_death_in_response_counts_only_if_the_card_actually_reaches_the_graveyard(self):
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                game = self.session(7132202 + int(replaced))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, self.record.name)
                creature = self.add(game.engine, "Grizzly Bears")
                response = self.add(game.engine, "Murder", seat="B", zone="hand")
                if replaced:
                    replacement = self.add(game.engine, "Leyline of the Void", seat="B")
                    self.assert_closed(game, replacement)
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                scenario_fixture.prepare_checkpoint(self, game, source, response, mana={})
                self._activate(game, source, paid_zone="exile" if replaced else "graveyard")
                self.cast_for(game, "B", response, [creature.ref])
                self.resolve_top(game)
                self.assertEqual("exile" if replaced else "graveyard", game.state.cards[creature.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("exile" if replaced else "hand", game.state.cards[creature.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[response.object_id].zone)
                self.replay(game, load=True)


class ArrivalBatchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='arrival.sqlite3',
        sources=('precons-finish-cards.json', 'same-turn-graveyard-return-sets-cards.json', 'precons-wave2-cards.json'),
        deck_name='Arrival',
    )

    def scenario(self, name):
        game = self.session(410705)
        source = self.add(game.engine, name, zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="arrive-own")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="arrive-other")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="arrive-old")
        self.assert_closed(game, source)
        reserve = {"C": 4, "B": 1} if name == SPELL else {"C": 3, "W": 3}
        self.prepare(game, mana={**reserve, "C": reserve["C"] + 2, "W": reserve.get("W", 0) + 2})
        self.checkpoint(game)
        self.cast_for(game, "A", wrath, reserve=reserve)
        self.resolve_top(game)
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", source)
        game = self.replay(game, load=True)
        self.settle(game)
        a, b, prior, spent = (game.state.cards[c.object_id] for c in (own, enemy, old, wrath))
        self.assertEqual(("graveyard", "graveyard"), (prior.zone, spent.zone))
        if name == SPELL:
            self.assertEqual(("battlefield", "A", "battlefield", "A", "B"),
                             (a.zone, a.controller, b.zone, b.controller, b.owner))
        else:
            self.assertEqual(("hand", "graveyard"), (a.zone, b.zone))
        self.replay(game, load=True)

    def test_death_arrivals_rollback_replay(self):
        game = self.session(410706)
        source = self.add(game.engine, "Gerrard, Weatherlight Hero", ref="death-source")
        own = self.add(game.engine, "Grizzly Bears", ref="death-own")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="death-other")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="death-old")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        scenario_fixture.prepare_checkpoint(self, game, source, mana={"C": 2, "W": 2})
        offer = self.action(game, "A", wrath)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", wrath)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(
            ["exile", "battlefield", "graveyard", "graveyard", "graveyard"],
            [game.state.cards[c.object_id].zone for c in (source, own, other, old, wrath)],
        )
        self.replay(game, load=True)

    def test_death_arrivals_withdrawal(self):
        for capability in ("zone.move.current_turn_graveyard_arrivals", "zone.reanimate.after_source_death_exile"):
            self.assert_requires_capability("8a1e8435-16f2-475b-a8a9-7b9f0cf4594a", capability)

    def test_death_arrivals_order_and_rejection(self):
        from quorune.compiler.event_card_return_templates import _source_death_exile_then_owned_return
        from quorune.event_card_return import death_exile_then_return_node_capabilities

        body = self.db.lookup("Gerrard, Weatherlight Hero", fuzzy=False).oracle_text.split("dies, ")[1]
        _, effects, schema, _ = _source_death_exile_then_owned_return(body)
        self.assertIsNone(schema)
        self.assertTrue(death_exile_then_return_node_capabilities(effects, schema))
        self.assertFalse(death_exile_then_return_node_capabilities(effects[::-1], schema))
        self.assertIsNone(_source_death_exile_then_owned_return(body.replace("this turn", "last turn")))
        self.assertIsNone(_source_death_exile_then_owned_return(body.replace("your graveyard", "all graveyards")))

    def test_death_arrivals_mutation(self):
        with patch.object(native, "death_exile_arrival_batch", return_value=False):
            self.assert_mutation_detected(type(self)("test_death_arrivals_withdrawal"))

    def test_arrive_normal_action(self):
        self.scenario(SPELL)

    def test_arrive_rollback_replay(self):
        self.scenario(ETB)

    def test_arrive_withdrawal(self):
        for name in (SPELL, ETB):
            self.assert_requires_capability(self.db.lookup(name, fuzzy=False).oracle_id, "zone.move.current_turn_graveyard_arrivals")

    def test_arrive_native_parity(self):
        for name, expected in ((SPELL, ("any", "battlefield", "actor", ["creature"])),
                               (ETB, ("actor", "hand", None, []))):
            text = self.db.lookup(name, fuzzy=False).oracle_text.splitlines()[int(name == ETB)]
            body = text.removeprefix("When this creature enters, ").casefold()
            self.assertEqual(expected, native.graveyard_arrival_batch(body))
            spec = arrival_batch_spec(body)
            self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(spec.to_dict()))
            self.assertEqual(expected[:2], (spec.seat_relation.value, spec.destination.value))
            self.assertIsNone(arrival_batch_spec(body.replace("this turn", "last turn")))

    def test_arrive_mutation(self):
        with patch.object(native, "graveyard_arrival_batch", return_value=None):
            self.assert_mutation_detected(type(self)("test_arrive_native_parity"))

    def test_arrive_rejection(self):
        text = self.db.lookup(SPELL, fuzzy=False).oracle_text.casefold()
        with self.assertRaises(PublicZoneMoveError):
            replace(arrival_batch_spec(text), battlefield_tapped=True)
        self.assertIsNone(arrival_batch_spec(
            "exile it and return to the battlefield all artifact and creature cards in your graveyard "
            "that were put there from the battlefield this turn."
        ))
