"""Original public counter-kind selection and optional payment at committed placement."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.chosen_counter_placement import (
    CHOSEN_COUNTER_PLACEMENT_CAPABILITY,
    chosen_counter_placement_effect,
    chosen_counter_placement_target_schema,
)
from test_controller_creature_keyword_absence import register_card
import test_fixed_one_counter_movement as movement_fixture


PROFILE = "commander_review"


class ChosenCounterPlacementTests(InheritedNativeFixture, unittest.TestCase):
    reject = movement_fixture.FixedOneCounterMovementTests.reject
    ready = movement_fixture.FixedOneCounterMovementTests.ready
    activate = movement_fixture.FixedOneCounterMovementTests.activate
    lands = movement_fixture.FixedOneCounterMovementTests.lands

    setUpClass = native_database_setup(
        filename="chosen-counter-placement.sqlite3",
        sources=(
            "fixed-one-counter-movement-cards.json",
            "attached-counter-prohibition-cards.json",
            "chosen-counter-placement-cards.json",
        ),
        deck_name="Chosen counter placement",
    )

    def test_animation_module_preserves_both_printed_authority_paths(self):
        card = self.db.lookup("Animation Module", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, "Animation Module")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(card.oracle_id)
        trigger, = (program for program in programs if program.event == "counter.put")
        activate, = (program for program in programs if program.event == "activate")
        self.assertIn("trigger.event.normalized_counter_placement", trigger.capability_dependencies)
        payment, = trigger.effects
        self.assertEqual("offer_optional_mana_payment", payment["op"])
        self.assertEqual(1, payment["cost"]["GENERIC"])
        self.assertEqual("Servo Token", payment["effects"][0]["name"])
        self.assertEqual([chosen_counter_placement_effect()], activate.effects)
        self.assertEqual(chosen_counter_placement_target_schema(), activate.target_schema)
        self.assertIn(CHOSEN_COUNTER_PLACEMENT_CAPABILITY, activate.capability_dependencies)
        deps = tuple(cap for cap in activate.capability_dependencies if cap != CHOSEN_COUNTER_PLACEMENT_CAPABILITY)
        for changed in (
            replace(activate, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
            replace(activate, cost_schema={**activate.cost_schema, "tap_source": False}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        for printed, unsupported in (
            ("target permanent or player", "target player"),
            ("another counter of that kind", "two counters of that kind"),
            ("{3}, {T}", "{2}, {T}"),
        ):
            with self.subTest(unsupported=unsupported):
                changed = replace(card, oracle_text=card.oracle_text.replace(printed, unsupported))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)

    def offer_kind(self, game):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        offer, = context["legal_actions"]
        schema = offer["choice_schema"]
        self.assertEqual("counter_kind", schema["field"])
        return schema["legal_values"]

    def choose_kind(self, game, name):
        command = {"action_id": "choose", "counter_kind": name}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "counter_kind": "unoffered"})
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_actual_animation_module_places_the_chosen_player_counter_with_actor_rollback(self):
        game = self.session(76483001)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 3)
        target = game.state.players["B"]
        target.poison = 2
        target.energy = 1
        self.ready(game, source)
        self.activate(game, source, "ab2", ["B"])
        self.assertEqual(["energy", "poison"], self.offer_kind(game))
        game = self.replay(game, load=True)
        self.choose_kind(game, "poison")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.players["B"].poison, "The chosen poison kind must be placed")
        self.assertEqual(1, game.state.players["B"].energy)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_animation_module_witness_detects_a_substituted_player_counter_kind(self):
        from quorune.semantic_choices import chosen_counter_placement

        original = chosen_counter_placement.PlacePlayerCountersIntent

        def substitute_kind(*args, **kwargs):
            return original(*args, **{**kwargs, "counter_name": "energy"})

        with patch.object(chosen_counter_placement, "PlacePlayerCountersIntent", side_effect=substitute_kind):
            with self.assertRaisesRegex(AssertionError, "chosen poison kind"):
                self.test_actual_animation_module_places_the_chosen_player_counter_with_actor_rollback()

    def test_actual_animation_module_offers_one_servo_payment_after_two_committed_counters(self):
        game = self.session(76483002)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 4)
        scales = self.add(game.engine, "Hardened Scales")
        creature = self.add(game.engine, "Grizzly Bears", ref="animation-countered-creature")
        creature.counters.update({"+1/+1": 1, "charge": 2})
        self.ready(game, source, scales)
        self.activate(game, source, "ab2", [creature.ref])
        self.assertEqual(["+1/+1", "charge"], self.offer_kind(game))
        self.choose_kind(game, "+1/+1")
        self.assertEqual({"+1/+1": 3, "charge": 2}, game.state.cards[creature.object_id].counters)
        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "pay": True}
        self.reject(game, "C", command)
        game = self.replay(game, load=True)
        paid = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        servo, = (card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token)
        self.assertEqual(("Servo Token", "A"), (servo.printed_name, servo.controller))
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_actual_animation_module_does_not_trigger_when_placement_is_prohibited(self):
        game = self.session(76483003)
        source = self.add(game.engine, "Animation Module")
        self.lands(game, "Forest", 3)
        prohibition = self.add(game.engine, "Solemnity", seat="B")
        creature = self.add(game.engine, "Grizzly Bears", ref="animation-guarded-creature")
        creature.counters["+1/+1"] = 1
        self.ready(game, source, prohibition)
        self.activate(game, source, "ab2", [creature.ref])
        self.assertEqual(["+1/+1"], self.offer_kind(game))
        self.choose_kind(game, "+1/+1")
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 1}, game.state.cards[creature.object_id].counters)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)


_ARMAMENT_DRAGON_FIXTURE_CARDS = (
    {
        "oracle_id": "23c75386-8011-4ee4-97e2-eaafeb20b788",
        "name": "Armament Dragon",
        "mana_cost": "{3}{W}{B}{G}",
        "cmc": 6.0,
        "type_line": "Creature — Dragon",
        "oracle_text": (
            "Flying\n"
            "When this creature enters, distribute three +1/+1 counters among "
            "one, two, or three target creatures you control."
        ),
        "power": "3",
        "toughness": "4",
        "colors": ["B", "G", "W"],
        "color_identity": ["B", "G", "W"],
        "keywords": ["Flying"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2025-04-11",
        "legalities": {
            "alchemy": "legal", "brawl": "legal", "commander": "legal",
            "competitivebrawl": "legal", "duel": "legal", "future": "legal",
            "gladiator": "legal", "historic": "legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
            "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
            "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
            "tlr": "not_legal", "vintage": "legal",
        },
        "rulings": [
            {
                "published_at": "2025-04-04",
                "source": "wotc",
                "comment": (
                    "If some of the creatures are illegal targets as Armament Dragon\u2019s "
                    "triggered ability resolves, the original distribution of counters still "
                    "applies and the counters that would have been put on the illegal targets "
                    "are lost."
                ),
            },
            {
                "published_at": "2025-04-04",
                "source": "wotc",
                "comment": (
                    "You choose how many targets Armament Dragon\u2019s triggered ability has "
                    "and how the counters are distributed as you put the ability onto the stack. "
                    "Each target must receive at least one counter."
                ),
            },
        ],
    },
    {
        "oracle_id": "14c8f55d-d177-4c25-a931-ebeb9e6062a0",
        "name": "Grizzly Bears",
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "type_line": "Creature — Bear",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1999-04-21",
        "legalities": {"commander": "legal", "tlr": "not_legal", "penny": "legal"},
    },
    {
        "oracle_id": "6f7728b4-8d26-4479-9306-30633223437f",
        "name": "Unsummon",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "Return target creature to its owner's hand.",
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-07-08",
        "legalities": {"commander": "legal", "tlr": "legal", "penny": "legal"},
    },
    {
        "oracle_id": "cfb756dd-6fe1-430a-8f04-8b10cac62a86",
        "name": "Isamaru, Hound of Konda",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Legendary Creature — Dog",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-03-13",
        "legalities": {"commander": "legal", "tlr": "not_legal", "penny": "not_legal"},
    },
    {
        "oracle_id": "bc71ebf6-2056-41f7-be35-b2e5c34afa99",
        "name": "Plains",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Plains",
        "oracle_text": "({T}: Add {W}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": ["W"],
        "layout": "normal",
        "released_at": "2017-06-09",
        "legalities": {"commander": "legal", "tlr": "legal", "penny": "legal"},
    },
)


class ArmamentDragonCounterDistributionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import json
        import tempfile
        from pathlib import Path
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "armament-dragon-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": list(_ARMAMENT_DRAGON_FIXTURE_CARDS)}),
            encoding="utf-8",
        )
        db_path = root / "armament-dragon.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "armament-dragon",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmpdir.cleanup()

    def test_armament_dragon_compiles_exact_and_rejects_adjacent_boundaries(self) -> None:
        from quorune.announced_counter_allocation import ANNOUNCED_COUNTER_CAPABILITY
        from quorune.compiler.counter_resolution_effect_templates import (
            counter_resolution_effect_template,
        )

        record = self.db.lookup("Armament Dragon", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        etb = next(
            node
            for face in ir.faces
            for node in face.nodes
            if node.event == "permanent.enter" or node.kind == "triggered_ability"
        )
        self.assertIn(ANNOUNCED_COUNTER_CAPABILITY, etb.capability_dependencies)

        # Negative guards: non-permanent spell text and mismatched distribution grammars.
        exact_body = (
            "Distribute three +1/+1 counters among one, two, or three "
            "target creatures you control."
        )
        self.assertIsNone(
            counter_resolution_effect_template(
                exact_body,
                card_name="Armament Dragon",
                source_is_permanent=False,
                source_attachment_relation=None,
            )
        )
        for bad in (
            "Distribute four +1/+1 counters among any number of target creatures you control.",
            "Distribute three +1/+1 counters among one, two, or three target creatures.",
            "Distribute three +1/+1 counters among up to three target creatures you control.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(
                    counter_resolution_effect_template(
                        bad,
                        card_name="Armament Dragon",
                        source_is_permanent=True,
                        source_attachment_relation=None,
                    )
                )

    def test_armament_dragon_announces_split_loses_illegal_share_and_replays(self) -> None:
        from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD
        from quorune.record import authoritative_state_hash

        session = self.session(76483101)
        dragon = self.add(session.engine, "Armament Dragon", seat="A", zone="hand", ref="arm-dragon")
        first = self.add(session.engine, "Grizzly Bears", seat="A", ref="arm-first")
        second = self.add(session.engine, "Grizzly Bears", seat="A", ref="arm-second")
        foreign = self.add(session.engine, "Grizzly Bears", seat="C", ref="arm-foreign")
        bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand", ref="arm-bounce")
        session.state.players["B"].mana_pool["U"] = 1
        self.assert_closed(session, dragon)
        scenario.prepare_checkpoint(self, session, mana={"C": 3, "W": 1, "B": 1, "G": 1})

        self.cast(session, "A", dragon)
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        packet = session.packet("pilot:A", full=True)
        offered = next(row for row in packet["decision"]["legal_actions"] if row["id"] == "choose")
        field = next(row for row in offered["form"]["fields"] if row["control"] == "targets")
        self.assertEqual({"schema_version": 1, "total": 3}, field["schema"][COUNTER_ALLOCATION_FIELD])
        before = authoritative_state_hash(session.state)
        for principal, targets, shares in (
            ("pilot:B", [first.ref, second.ref], {first.ref: 2, second.ref: 1}),
            ("pilot:A", [first.ref, foreign.ref], {first.ref: 2, foreign.ref: 1}),
            ("pilot:A", [first.ref, first.ref], {first.ref: 3}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 3, second.ref: 0}),
            ("pilot:A", [first.ref, second.ref], {first.ref: 1, second.ref: 1}),
        ):
            result = session.act(principal, {"action_id": "choose", "targets": targets, COUNTER_ALLOCATION_FIELD: shares})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))

        for kept in (1, 2):
            with self.subTest(kept=kept):
                resumed = self.replay(session, load=True)
                scenario.accepted_action(self, resumed.act, "pilot:A", {
                    "action_id": "choose",
                    "targets": [first.ref, second.ref],
                    "choices": {COUNTER_ALLOCATION_FIELD: {first.ref: kept, second.ref: 3 - kept}},
                })
                for viewer in "ABCD":
                    public = resumed.packet(f"pilot:{viewer}", full=True)["state"]["stack"][0]
                    self.assertEqual(([first.ref, second.ref], [kept, 3 - kept]),
                                     (public["targets"], public["counter_shares"]))
                self.cast(resumed, "B", bounce, [second.ref])
                self.resolve_top(resumed)
                resumed = self.replay(resumed, load=True)
                self.assertIsNone(self.resolve(resumed))
                self.assertEqual(kept, resumed.state.cards[first.object_id].counters["+1/+1"])
                self.assertEqual("hand", resumed.state.cards[second.object_id].zone)
                self.assertEqual(0, resumed.state.cards[second.object_id].counters.get("+1/+1", 0))
                self.replay(resumed, load=True)
