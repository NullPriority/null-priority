from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.abilities import parse_activated_abilities
from quorune.card_programs import compile_card_program
from quorune.mana_undo import (
    available_mana_undo,
    undo_mana_activation,
)
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from common import assert_saved_fixture_replay
from stack_item_support import make_rules_fixture_session
from engine_advance_support import grant_priority_and_reset_checkpoint, set_phase_step


class ManaAbilityRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=2, seed=seed, priority_player="A",
        ).engine

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    @staticmethod
    def prepare_main(engine, seat: str = "A") -> None:
        set_phase_step(engine, seat)
        engine.state.stack.clear()
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine.state.pending_decision = None

    def test_automatic_pool_payment_preserves_reserved_and_snow_mana_without_discovery(self):
        engine = self.make_engine(71005090)
        engine._add_mana_to_pool("A", {"U": 2})
        engine._add_mana_to_pool("A", {"U": 1}, snow_source=True)
        with patch.object(engine, "available_mana_sources", side_effect=AssertionError("unused source discovery")):
            payment = engine._pay_for_cost("A", {"U": 1}, {"pay": "auto", "reserve": {"U": 1}}, snow_required=1)
        self.assertEqual([], payment.activations)
        self.assertEqual(2, payment.spent["U"])
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        self.assertEqual(0, engine._snow_mana_pool("A", None)["U"])

    def test_tapped_snow_duals_produce_each_color_with_snow_provenance(self):
        from capability_registry_support import add_fixture_card
        from common import (
            add_fixture_permanent, assert_fixture_replays, prepare_fixture_main_phase,
            register_current_fixture_programs, reset_rules_fixture_session_with_empty_stack,
        )
        from engine_advance_support import reset_session_checkpoint_and_logs
        from runtime_assertion_support import advance_journey_until, pass_all_priority

        cases = (
            ("Rimewood Falls", "983739cd-0b36-40d9-9a03-7b6aa7ffd0df", {"forest": "G", "island": "U"}),
            ("Woodland Chasm", "bf5482b6-dd3e-4fb7-bc62-29e23b417a5f", {"swamp": "B", "forest": "G"}),
            ("Highland Forest", "35137378-6754-4bb1-a38e-5940890ccab1", {"mountain": "R", "forest": "G"}),
            ("Snowfield Sinkhole", "749c2c8e-9588-4e83-b07f-3c37eb63338b", {"plains": "W", "swamp": "B"}),
            ("Glacial Floodplain", "5d3563dd-a2c1-463c-a0ed-5ac22388bdbe", {"plains": "W", "island": "U"}),
        )
        registry = load_default_capability_registry()
        golem = self.db.lookup("Icehide Golem", fuzzy=False)
        self.assertEqual("{S}", golem.mana_cost)
        prepared, completed = {}, set()

        def actions(game):
            return game.packet("pilot:A", full=True)["decision"]["legal_actions"]

        def hand_card(game, record, ref):
            card = add_fixture_card(
                self.db, game, registry, record, seat="A", zone="hand", ref=ref,
                register_programs=register_current_fixture_programs, card_cls=CardInstance,
            )
            card.known_to = ["A"]
            card.revealed_to = []
            return card

        for name, oid, colors in cases:
            for subtype, color in colors.items():
                with self.subTest(card=name, subtype=subtype, color=color):
                    game = make_session(self.db, self.mishra, self.zimone, players=2, seed=1074200,
                                        prepared_rules_by_players=prepared)
                    keep_all(game)
                    reset_rules_fixture_session_with_empty_stack(game)
                    engine = game.engine
                    # Leave space to keep the snow spell through the first cleanup.
                    for card_id in tuple(game.state.players["A"].zones["hand"])[5:]:
                        engine.move_card(card_id, "library", log=False)
                    land = hand_card(game, self.db.lookup(name, fuzzy=False), "private-snow-dual")
                    spell = hand_card(game, golem, "private-snow-golem")
                    plain = add_fixture_permanent(engine, self.db, seat="A", name=subtype.title(), ref="plain")
                    add_fixture_permanent(engine, self.db, seat="A", name="Foundry Inspector", ref="reducer")
                    add_fixture_permanent(engine, self.db, seat="A", name="Chromatic Orrery", ref="spending")
                    self.assertEqual(oid, land.oracle_id)
                    self.assertCountEqual(
                        ["static:front:n2", *(f"static:front:intrinsic-mana-{t}" for t in colors)],
                        [p.ability_id for p in engine.semantics.programs_for_oracle(oid)],
                    )
                    game.state.players["A"].land_plays_remaining = 1
                    prepare_fixture_main_phase(game, "A")
                    reset_session_checkpoint_and_logs(game, game.state, checkpoint_envelope)
                    self.assertNotIn("private-snow-", json.dumps(game.packet("pilot:B", full=True)))
                    play, = (a for a in actions(game) if a["id"] == f"play-land:{land.ref}")
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
                    entered = game.state.cards[land.object_id]
                    self.assertEqual(("battlefield", True), (entered.zone, entered.tapped))
                    self.assertEqual(({"land"}, set(colors), {"snow"}), engine._effective_type_parts(entered))
                    self.assertFalse(game.state.stack)
                    self.assertFalse(any(a.get("source") == entered.ref for a in actions(game)))
                    reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{entered.ref}:intrinsic_{subtype}"})

                    ordinary, = (a for a in actions(game) if a.get("source") == plain.ref)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": ordinary["id"]})
                    self.assertEqual(1, game.state.players["A"].mana_pool[color])
                    self.assertEqual(0, engine._snow_mana_pool("A", None)[color])
                    self.assertNotIn(f"cast:{spell.ref}", {a["id"] for a in actions(game)})
                    reject_unchanged(self, game, "pilot:A", {"action_id": f"cast:{spell.ref}", "pay": "auto"})
                    turn = game.state.turn_sequence
                    advance_journey_until(
                        self, game, lambda g: g.state.turn_sequence > turn and g.state.active_player == "A"
                        and g.state.phase == "precombat_main", decision_principal="pilot:A",
                    )
                    self.assertFalse(game.state.cards[land.object_id].tapped)
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                    offers = [a for a in actions(game) if a.get("source") == entered.ref]
                    self.assertCountEqual([f"intrinsic_{t}" for t in colors], [a["ability"] for a in offers])
                    chosen, = (a for a in offers if a["ability"] == f"intrinsic_{subtype}")
                    self.assertTrue(chosen["mana_ability"])
                    command = {"action_id": chosen["id"]}
                    reject_unchanged(self, game, "pilot:B", command)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertTrue(game.state.cards[land.object_id].tapped)
                    self.assertFalse(game.state.stack)
                    self.assertEqual({color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                    self.assertEqual(1, engine._snow_mana_pool("A", None)[color])
                    for action in offers:
                        reject_unchanged(self, game, "pilot:A", {"action_id": action["id"]})
                    assert_fixture_replays(self, game, self.db, "snow-dual-mana")

                    # Even the cost reducer cannot remove the snow symbol.
                    cast, = (a for a in actions(game) if a["id"] == f"cast:{spell.ref}")
                    option, = cast["cost_options"]
                    self.assertEqual((1, 0), (option["snow"], sum(option["requirements"].values())))
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast["id"], "pay": "auto"})
                    item, = game.state.stack
                    self.assertEqual((color,), tuple(item.mana_colors_spent))
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                    self.assertEqual(0, engine._snow_mana_pool("A", None)[color])
                    pass_all_priority(game)
                    self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                    assert_fixture_replays(self, game, self.db, "snow-dual-spent")
                    completed.add((land.oracle_id, color))
        self.assertEqual(10, len(completed))
        self.assertEqual({(oid, color) for _, oid, colors in cases for color in colors.values()}, completed)

    def test_contract_traces_every_cr_605_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "mana-abilities.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "605",
                "605.1",
                "605.1a",
                "605.1b",
                "605.2",
                "605.3",
                "605.3a",
                "605.3b",
                "605.3c",
                "605.4",
                "605.4a",
                "605.5",
                "605.5a",
                "605.5b",
            },
            {
                rule_id
                for rule_id in contract["rule_references"]
                if str(rule_id).startswith("605")
            },
        )

    def test_activated_mana_ability_excludes_targets_and_loyalty(self):
        ordinary = parse_activated_abilities(
            card_name="Mana Relic",
            oracle_text="{T}: Add {G}.",
        )[0]
        targeted = parse_activated_abilities(
            card_name="Targeted Mana Relic",
            oracle_text="{T}: Target player adds {G}.",
        )[0]
        loyalty = parse_activated_abilities(
            card_name="Loyalty Mana Relic",
            oracle_text="+1: Add {G}.",
        )[0]
        nonmana = parse_activated_abilities(
            card_name="Drawing Relic",
            oracle_text="{T}: Draw a card.",
        )[0]

        self.assertTrue(ordinary.mana_ability)
        self.assertFalse(targeted.mana_ability)
        self.assertEqual(1, loyalty.loyalty_delta)
        self.assertFalse(loyalty.mana_ability)
        self.assertFalse(nonmana.mana_ability)

    def test_library_moving_output_is_not_a_mana_ability(self):
        for oracle_text in (
            "Mill a card, {T}: Add {C}.",
            "{T}: Add {C}, then draw a card.",
            "{T}: Add {C}, then put a card from your graveyard on the "
            "bottom of your library.",
            "{T}: Add {C}, then explore.",
        ):
            with self.subTest(oracle_text=oracle_text):
                ability = parse_activated_abilities(
                    card_name="Library Mana Relic",
                    oracle_text=oracle_text,
                )[0]
                self.assertFalse(ability.mana_ability)

    def test_mana_classification_survives_zero_output_or_unavailability(self):
        conditional = parse_activated_abilities(
            card_name="Conditional Mana Relic",
            oracle_text="{T}: Add {G} for each creature you control.",
        )[0]
        self.assertTrue(conditional.mana_ability)

        engine = self.make_engine(60501)
        island = self.card(engine, "A", "Island")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        island.tapped = True
        ability = engine._activated_abilities(island)[0]
        self.assertTrue(ability.mana_ability)
        self.assertEqual(
            ("unavailable", "source_tapped"),
            engine._ability_availability("A", island, ability),
        )

    def test_activated_mana_ability_resolves_without_using_stack(self):
        engine = self.make_engine(60502)
        island = self.card(engine, "A", "Island")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.prepare_main(engine)
        existing = StackItem(
            stack_id="S-existing",
            ref="S-existing",
            kind="spell",
            controller="B",
            label="Existing spell",
        )
        engine.state.stack.append(existing)
        ability = engine._activated_abilities(island)[0]
        before = engine.state.players["A"].mana_pool["U"]

        engine._activate(
            "A",
            {"source": island.ref, "ability": ability.ability_id},
        )

        self.assertEqual([existing], engine.state.stack)
        self.assertEqual(
            before + 1,
            engine.state.players["A"].mana_pool["U"],
        )
        self.assertTrue(island.tapped)

    def test_multityped_land_exposes_distinct_intrinsic_mana_abilities(self):
        engine = self.make_engine(60505)
        pool = self.card(engine, "B", "Breeding Pool")
        engine.move_card(
            pool.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        pool.tapped = False
        self.prepare_main(engine, "B")
        abilities = {
            ability.ability_id: ability
            for ability in engine._activated_abilities(pool)
        }
        self.assertEqual(
            {"intrinsic_island", "intrinsic_forest"},
            set(abilities),
        )
        self.assertEqual(
            {"intrinsic_island", "intrinsic_forest"},
            {
                action["ability"]
                for action in engine._priority_action_hints("B")["actions"]
                if action.get("source") == pool.ref
            },
        )
        forest_ability = abilities["intrinsic_forest"]
        self.assertEqual(
            [{"G": 1}],
            [
                {key: amount for key, amount in mode.bundle.items() if amount}
                for mode in engine._mana_modes_for_ability(
                    "B", pool, forest_ability
                )
            ],
        )

        engine._activate(
            "B",
            {
                "source": pool.ref,
                "ability": forest_ability.ability_id,
            },
        )

        self.assertTrue(pool.tapped)
        self.assertEqual(1, engine.state.players["B"].mana_pool["G"])
        self.assertEqual(0, engine.state.players["B"].mana_pool["U"])

        painland = self.card(engine, "B", "Elves of Deep Shadow")
        engine.move_card(
            painland.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        engine.state.players["B"].turns_begun = (
            painland.acquired_control_turn_count + 1
        )
        pain_ability = next(
            candidate
            for candidate in engine._activated_abilities(painland)
            if "Add {B}" in candidate.effect_text
        )
        before_life = engine.state.players["B"].life
        engine._activate(
            "B",
            {
                "source": painland.ref,
                "ability": pain_ability.ability_id,
                "mana_output": {"B": 1},
            },
        )
        self.assertEqual(before_life - 1, engine.state.players["B"].life)
        self.assertEqual(1, engine.state.players["B"].mana_pool["B"])

    def test_intrinsic_basic_land_mana_offer_submission_and_replay_are_controller_scoped(
        self,
    ):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=60506,
        )
        keep_all(session)
        engine = session.engine
        pool = self.card(engine, "B", "Breeding Pool")
        record = engine.card_record(pool)
        card_program = compile_card_program(
            self.db,
            record,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            trust_level="trusted",
        )
        declarations = [
            ability
            for ability in card_program.to_dict()["abilities"]
            if ability["runtime"]["provenance"].get("template_id")
            == "intrinsic_basic_land_mana"
        ]
        self.assertEqual(
            {"forest", "island"},
            {
                ability["runtime"]["provenance"]["card_form_descriptor"]
                ["basic_land_type"]
                for ability in declarations
            },
        )
        pool = engine.move_card(
            pool.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        pool.tapped = False
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        set_phase_step(engine, 'B')
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        grant_priority_and_reset_checkpoint(session, 'B', checkpoint_fn=checkpoint_envelope)

        packet = session.packet("pilot:B", full=True)
        action = next(
            value
            for value in packet["decision"]["legal_actions"]
            if value.get("action") == "activate"
            and value.get("source") == pool.ref
            and value.get("ability") == "intrinsic_forest"
        )
        self.assertEqual(
            {"intrinsic_island", "intrinsic_forest"},
            {
                value["ability"]
                for value in packet["decision"]["legal_actions"]
                if value.get("action") == "activate"
                and value.get("source") == pool.ref
            },
        )
        before = {
            seat: engine.state.players[seat].mana_pool["G"]
            for seat in "ABCD"
        }
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": action["id"]})
        self.assertTrue(pool.tapped)
        self.assertEqual(before["B"] + 1, engine.state.players["B"].mana_pool["G"])
        for seat in "ACD":
            self.assertEqual(before[seat], engine.state.players[seat].mana_pool["G"])
        self.assertEqual([], engine.state.stack)

        # The same offer is stale now that the source is tapped. No pilot
        # can reuse it, even if the originating player retains priority.
        expected = authoritative_state_hash(engine.state)
        for seat in "ABCD":
            packet = session.packet(f"pilot:{seat}", full=True)
            self.assertNotIn(pool.object_id, json.dumps(packet, sort_keys=True))
            repeat = session.act(f"pilot:{seat}", {"action_id": action["id"]})
            self.assertFalse(repeat.ok)
            self.assertEqual(expected, authoritative_state_hash(session.state))

        replay = assert_saved_fixture_replay(self, session, "intrinsic-basic-land-mana")

    def test_murmuring_bosk_intrinsic_mana_executes_with_closed_reveal_entry(
        self,
    ):
        capabilities = load_default_capability_registry()
        record = self.db.lookup("Murmuring Bosk", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertFalse(compiled.material_residuals)
        self.assertIn(
            "zone.entry.reveal_hand_or_tapped",
            {
                dependency
                for face in compiled.faces
                for node in face.nodes
                for dependency in node.capability_dependencies
            },
        )
        self.assertTrue(
            any(
                node.template_id
                == "intrinsic-basic-land-mana-reminder-v1"
                and node.capability_dependencies
                == ("mana.intrinsic.basic_land_type",)
                for node in compiled.faces[0].nodes
            )
        )

        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=60507,
        )
        keep_all(session)
        engine = session.engine
        bosk = CardInstance(
            object_id="fixture:murmuring-bosk",
            ref="B-murmuring-bosk",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="B",
            controller="B",
            zone="hand",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[bosk.object_id] = bosk
        engine.state.players["B"].zones["hand"].append(bosk.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        engine.move_card(bosk.object_id, "battlefield", controller="B", log=False)
        self.assertTrue(bosk.tapped)
        engine.apply_effect({"op": "untap", "card": bosk.ref}, actor="B")
        self.prepare_main(engine, "B")
        engine.permissions.invalidate_current()
        grant_priority_and_reset_checkpoint(session, 'B', checkpoint_fn=checkpoint_envelope)

        packet = session.packet("pilot:B", full=True)
        action = next(
            value
            for value in packet["decision"]["legal_actions"]
            if value.get("action") == "activate"
            and value.get("source") == bosk.ref
            and value.get("ability") == "intrinsic_forest"
        )
        before = engine.state.players["B"].mana_pool["G"]
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": action["id"]})
        self.assertTrue(bosk.tapped)
        self.assertEqual(before + 1, engine.state.players["B"].mana_pool["G"])
        self.assertEqual([], engine.state.stack)

        replay = assert_saved_fixture_replay(self, session, "murmuring-bosk-intrinsic-mana")

    def test_murmuring_bosk_treefolk_reveal_and_distinct_pain_mana(self):
        from capability_registry_support import add_fixture_card
        from common import assert_fixture_replays, register_current_fixture_programs
        from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
        from quorune.damage_prevention_creation import (
            PreventionShieldCreationRequest, PreventionSubjectAllocation,
            commit_prevention_shield_creation, plan_prevention_shield_creation,
        )
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.effect_runtime.hand_inspection import validate_entry_hand_reveal
        from quorune.errors import GameRuleError

        oracle_id = "42b9d383-3fe2-4fc8-ab86-f80a288d502b"
        caps = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        deck = DeckDefinition("Forest entry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])
        exercised = set()

        def in_hand(game, name, seat, ref):
            record = self.db.lookup(name, fuzzy=False)
            card = add_fixture_card(
                self.db, game, caps, record, seat=seat, zone="hand", ref=ref,
                register_programs=register_current_fixture_programs, card_cls=CardInstance,
            )
            card.known_to = [seat]
            card.revealed_to = [seat]
            return card

        cases = ("no-match", "decline", "G", "W", "B", "prevent-W", "prevent-B")
        for index, case in enumerate(cases):
            with self.subTest(case=case):
                game = make_session(self.db, deck, deck, players=3, seed=3056050 + index)
                keep_all(game)
                engine = game.engine
                source = in_hand(game, "Murmuring Bosk", "A", "reveal-bosk")
                self.assertEqual(oracle_id, source.oracle_id)
                programs = engine.semantics.programs_for_oracle(oracle_id)
                self.assertCountEqual(
                    ["static:front:n2", "static:front:intrinsic-mana-forest", "ability:ab3"],
                    [p.ability_id for p in programs],
                )
                self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
                other = in_hand(game, "Grizzly Bears", "A", "own-non-tree")
                foreign = in_hand(game, "Redwood Treefolk", "B", "foreign-tree")
                tree = None if case == "no-match" else in_hand(game, "Ironroot Treefolk", "A", "own-tree")
                prevent = case.startswith("prevent-")
                if prevent:
                    shield = PreventionShieldCreationRequest(
                        source_id="fixture:mana-prevention", controller="A", mode=PreventionMode.AMOUNT,
                        duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                        subjects=(PreventionSubjectAllocation("A", 1),), label="Prevent next point",
                    )
                    commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, shield))
                    self.assertEqual(1, len(game.state.damage_prevention_shields))
                engine.permissions.invalidate_current()
                self.prepare_main(engine)
                grant_priority_and_reset_checkpoint(game, checkpoint_fn=checkpoint_envelope)
                actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                play, = [row for row in actions if row["id"] == "play-land:" + source.ref]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
                if tree:
                    self.assertEqual("replacement.order", game.state.pending_decision.kind)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual(2, len(options))
                    reveal, = [option["id"] for option in options if tree.ref in option["id"]]
                    decline, = [option["id"] for option in options
                                if option["label"] == "Enter tapped without revealing a card"]
                    for card in (other, foreign):
                        self.assertNotIn(card.ref, json.dumps(options))
                    for seat in "BC":
                        private = json.dumps(game.packet("pilot:" + seat, full=True))
                        self.assertNotIn(tree.ref, private)
                        self.assertNotIn(tree.printed_name, private)
                    if case == "decline":
                        assert_fixture_replays(self, game, self.db, "bosk-pending")
                    reject_unchanged(self, game, "pilot:B", {"action_id": "choose", "replacement": reveal})
                    reject_unchanged(self, game, "pilot:A", {
                        "action_id": "choose", "replacement": reveal.replace(tree.ref, foreign.ref),
                    })
                    before = authoritative_state_hash(game.state)
                    with self.assertRaises(GameRuleError):
                        validate_entry_hand_reveal(game.engine, {
                            "object_id": tree.object_id, "logical_object_id": tree.logical_object_id + ":stale",
                            "ref": tree.ref, "player": "A", "oracle_id": tree.oracle_id, "name": tree.printed_name,
                        })
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    choice = decline if case == "decline" else reveal
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": choice})
                    current = game.state.cards[tree.object_id]
                    self.assertEqual(("hand", ["A"]), (current.zone, current.revealed_to))
                    self.assertEqual(set("A" if case == "decline" else "ABC"), set(current.known_to))
                    for seat in "BC":
                        projected = json.dumps(game.projector._snapshot("pilot:" + seat))
                        self.assertEqual(case != "decline", tree.ref in projected)
                land = game.state.cards[source.object_id]
                self.assertEqual(("battlefield", "A"), (land.zone, land.controller))
                self.assertFalse(game.state.stack)
                types, subtypes, supertypes = game.engine._effective_type_parts(land)
                self.assertEqual(({"land"}, {"forest"}), (set(types), set(subtypes)))
                self.assertNotIn("basic", supertypes)
                outside = json.dumps(game.projector._snapshot("pilot:C"))
                self.assertNotIn(foreign.ref, outside)
                self.assertNotIn(other.ref, outside)
                actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                offers = [a for a in actions if a.get("source") == land.ref and a["action"] == "activate"]
                if case in ("no-match", "decline"):
                    self.assertTrue(land.tapped)
                    self.assertFalse(offers)
                    for ability in ("ab3", "intrinsic_forest"):
                        reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{land.ref}:{ability}"})
                else:
                    self.assertFalse(land.tapped)
                    self.assertCountEqual(["ab3", "intrinsic_forest"], [a["ability"] for a in offers])
                    self.assertTrue(all(a["mana_ability"] for a in offers))
                    modes = {a["ability"]: a for a in offers}
                    pain = modes["ab3"]
                    self.assertCountEqual([{"W": 1}, {"B": 1}], [
                        option["value"] for option in pain["choice_schema"]["mana_output"]["options"]
                    ])
                    reject_unchanged(self, game, "pilot:A", {"action_id": pain["id"], "mana_output": {"G": 1}})
                    color = case[-1]
                    command = ({"action_id": modes["intrinsic_forest"]["id"]} if color == "G" else
                               {"action_id": pain["id"], "mana_output": {color: 1}})
                    reject_unchanged(self, game, "pilot:B", command)
                    life = {s: player.life for s, player in game.state.players.items()}
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.assertFalse(game.state.stack)
                    if color != "G":
                        if not prevent:
                            life["A"] -= 1
                        self.assertIsNone(available_mana_undo(game.state, "A"))
                        reject_unchanged(self, game, "pilot:A", {"action_id": "undo-mana:" + land.ref})
                    self.assertFalse(game.state.damage_prevention_shields)
                    self.assertEqual(life, {s: player.life for s, player in game.state.players.items()})
                    for seat, player in game.state.players.items():
                        self.assertEqual({color: 1} if seat == "A" else {},
                                         {k: v for k, v in player.mana_pool.items() if v})
                    reject_unchanged(self, game, "pilot:A", command)
                assert_fixture_replays(self, game, self.db, "bosk-" + case)
                exercised.add((source.oracle_id, case))
        self.assertEqual({
            (oracle_id, "no-match"), (oracle_id, "decline"), (oracle_id, "G"),
            (oracle_id, "W"), (oracle_id, "B"), (oracle_id, "prevent-W"), (oracle_id, "prevent-B"),
        }, exercised)

    def test_mana_ability_can_activate_during_spell_payment(self):
        engine = self.make_engine(60503)
        island = self.card(engine, "A", "Island")
        ring = self.card(engine, "A", "Sol Ring")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(ring.object_id, "hand", log=False)
        self.prepare_main(engine)

        engine._cast("A", {"card": ring.ref, "pay": "auto"})

        self.assertTrue(island.tapped)
        self.assertEqual(1, len(engine.state.stack))
        self.assertEqual(ring.object_id, engine.state.stack[0].card_object_id)
        self.assertEqual(
            0,
            sum(engine.state.players["A"].mana_pool.values()),
        )

    def test_treasure_exposes_color_choice_and_auto_payment_sacrifices_it(self):
        engine = self.make_engine(60506)
        treasure_ref = engine.create_token(
            "A",
            name="Treasure",
            characteristics={
                "type_line": "Token Artifact — Treasure",
                "oracle_text": (
                    "{T}, Sacrifice this token: Add one mana of any color."
                ),
                "activated_ability_profile": "tap_sac_any_color_mana_v1",
            },
        )[0]
        treasure = next(
            card
            for card in engine.state.cards.values()
            if card.ref == treasure_ref
        )
        ring = self.card(engine, "A", "Sol Ring")
        engine.move_card(ring.object_id, "hand", log=False)
        self.prepare_main(engine)
        engine.pump()

        action = next(
            action
            for action in engine.state.pending_decision.payload_by_actor[
                "A"
            ]["legal"]["actions"]
            if action.get("source") == treasure.ref
        )

        self.assertTrue(action["mana_ability"])
        self.assertEqual(
            [{color: 1} for color in "WUBRG"],
            [
                option["value"]
                for option in action["choice_schema"]["mana_output"][
                    "options"
                ]
            ],
        )
        opportunity = engine.state.action_opportunities[-1]
        self.assertTrue(opportunity["pilot_task_issued"])
        self.assertIn(
            f"cast:{ring.ref}", opportunity["meaningful_action_ids"]
        )
        self.assertEqual(
            0,
            engine.state.players["A"].stats[
                "decision_optimization"
            ]["suppressed_meaningful_windows"],
        )

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"

        engine._cast("A", {"card": ring.ref, "pay": "auto"})

        self.assertEqual("outside", treasure.zone)
        self.assertEqual("stack", ring.zone)
        self.assertEqual(
            0,
            sum(engine.state.players["A"].mana_pool.values()),
        )

    def test_recordless_mana_plan_ignores_submitted_side_effects(self):
        engine = self.make_engine(60507)
        treasure_ref = engine.create_token(
            "A",
            name="Treasure",
            characteristics={
                "type_line": "Token Artifact — Treasure",
                "oracle_text": (
                    "{T}, Sacrifice this token: Add one mana of any color."
                ),
                "activated_ability_profile": "tap_sac_any_color_mana_v1",
            },
        )[0]
        treasure = next(
            card
            for card in engine.state.cards.values()
            if card.ref == treasure_ref
        )
        ring = self.card(engine, "A", "Sol Ring")
        engine.move_card(ring.object_id, "hand", log=False)
        self.prepare_main(engine)
        starting_life = engine.state.players["A"].life

        engine._cast(
            "A",
            {
                "card": ring.ref,
                "pay": "manual",
                "mana": [
                    {
                        "source": treasure.ref,
                        "bundle": {"U": 1},
                        "side_effects": [
                            {"op": "pay_life", "amount": starting_life}
                        ],
                    }
                ],
                "payment": {"U": 1},
            },
        )

        self.assertEqual(starting_life, engine.state.players["A"].life)
        self.assertEqual("outside", treasure.zone)
        self.assertEqual("stack", ring.zone)

    def test_mana_producing_spell_is_not_a_mana_ability(self):
        engine = self.make_engine(60504)
        drain = self.card(engine, "A", "Mana Drain")
        target_card = self.card(engine, "B", "Sol Ring")
        engine._remove_from_zone(target_card)
        engine._reset_zone_change(target_card, "stack")
        target_card.zone = "stack"
        target_card.controller = "B"
        target = StackItem(
            stack_id="S-mana-drain-target",
            ref="S-mana-drain-target",
            kind="spell",
            controller="B",
            label="Sol Ring",
            card_object_id=target_card.object_id,
            default_destination="battlefield",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(target)
        engine.move_card(drain.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["U"] = 2
        set_phase_step(engine, 'B')
        engine.state.priority_player = "A"
        engine.state.priority_passes = []

        engine._cast(
            "A",
            {"card": drain.ref, "targets": [target.ref]},
        )

        self.assertEqual(2, len(engine.state.stack))
        self.assertEqual("spell", engine.state.stack[-1].kind)
        self.assertEqual(
            drain.object_id,
            engine.state.stack[-1].card_object_id,
        )
        self.assertEqual(
            [],
            [
                ability
                for ability in engine._activated_abilities(drain)
                if ability.mana_ability
            ],
        )

    def test_pure_manual_mana_activation_can_be_undone_in_same_window(self):
        engine = self.make_engine(60508)
        island = self.card(engine, "A", "Island")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.prepare_main(engine)
        ability = engine._activated_abilities(island)[0]

        engine._activate(
            "A", {"source": island.ref, "ability": ability.ability_id}
        )

        self.assertTrue(island.tapped)
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        undo = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action["action"] == "undo_mana"
        )
        self.assertEqual(island.ref, undo["source"])

        undo_mana_activation(engine, "A", {"source": island.ref})

        self.assertFalse(island.tapped)
        self.assertEqual(0, engine.state.players["A"].mana_pool["U"])
        self.assertIsNone(available_mana_undo(engine.state, "A"))

    def test_passing_priority_closes_manual_mana_rollback_window(self):
        engine = self.make_engine(60509)
        island = self.card(engine, "A", "Island")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.prepare_main(engine)
        ability = engine._activated_abilities(island)[0]
        engine._activate(
            "A", {"source": island.ref, "ability": ability.ability_id}
        )
        self.assertIsNotNone(available_mana_undo(engine.state, "A"))

        engine._complete_priority(
            SimpleNamespace(
                kind="priority",
                actors=["A"],
                responses={"A": {"action": "pass"}},
            )
        )

        self.assertIsNone(available_mana_undo(engine.state, "A"))
        self.assertTrue(island.tapped)
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])

    def test_mana_activation_with_side_effect_is_not_reversible(self):
        engine = self.make_engine(60510)
        elves = self.card(engine, "B", "Elves of Deep Shadow")
        engine.move_card(
            elves.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        engine.state.players["B"].turns_begun = (
            elves.acquired_control_turn_count + 1
        )
        self.prepare_main(engine, "B")
        ability = next(
            ability
            for ability in engine._activated_abilities(elves)
            if "Add {B}" in ability.effect_text
        )
        engine._activate(
            "B", {"source": elves.ref, "ability": ability.ability_id}
        )
        self.assertIsNone(available_mana_undo(engine.state, "B"))


if __name__ == "__main__":
    unittest.main()
