from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord
from quorune.compiler import cycling_nodes as cycling_nodes_module
from quorune.cycling_abilities import (
    CyclingAbilityError,
    OrdinaryCyclingAbilitySpec,
    compile_ordinary_cycling_ability,
)
from quorune.model import CardInstance
from quorune.oracle_ir import (
    compile_oracle_card,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantic_runtime.cycling_abilities import (
    ordinary_cycling_specs_from_descriptors,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from fixture_db_support import attach_fixture_db_deck
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


def cycling_record(
    base: CardRecord,
    oracle_text: str,
    *,
    keywords: tuple[str, ...] = ("Cycling",),
) -> CardRecord:
    return replace(
        base,
        oracle_id="00000000-0000-4000-8000-000000000029",
        name="Ordinary Cycling Fixture",
        oracle_text=oracle_text,
        keywords=keywords,
        faces=(),
    )


class OrdinaryCyclingModelTests(unittest.TestCase):
    def test_descriptor_is_strict_immutable_and_round_trips(self):
        spec = compile_ordinary_cycling_ability(
            material_line="Cycling {2}{U}",
            oracle_line=(
                "Cycling {2}{U} ({2}{U}, Discard this card: Draw a card.)"
            ),
            line_index=1,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        payload = spec.to_dict()
        payload["mana_cost"]["GENERIC"] = 99
        self.assertEqual(2, spec.mana_cost["GENERIC"])
        self.assertEqual(spec, OrdinaryCyclingAbilitySpec.from_dict(spec.to_dict()))
        ability = spec.to_activated_ability()
        self.assertEqual(("hand",), ability.zones)
        self.assertTrue(ability.discard_source)
        self.assertEqual("Draw a card.", ability.effect_text)
        malformed = spec.to_dict()
        malformed["unknown"] = True
        with self.assertRaises(CyclingAbilityError):
            OrdinaryCyclingAbilitySpec.from_dict(malformed)
        malformed = spec.to_dict()
        malformed["mana_cost"]["GENERIC"] = True
        with self.assertRaises(CyclingAbilityError):
            OrdinaryCyclingAbilitySpec.from_dict(malformed)
        descriptor = {
            "handler_id": "ability.activated.cycling.v1",
            "schema_version": 1,
            "event": "activate",
            "ability": spec.to_dict(),
        }
        self.assertEqual(
            (spec,), ordinary_cycling_specs_from_descriptors([descriptor])
        )
        descriptor["unknown"] = True
        with self.assertRaisesRegex(ValueError, "unknown"):
            ordinary_cycling_specs_from_descriptors([descriptor])


class OrdinaryCyclingCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.base = cls.db.lookup("Zagoth Triome")
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def compile(self, text: str, *, keywords=("Cycling",)):
        return compile_oracle_card(
            cycling_record(self.base, text, keywords=tuple(keywords)),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_ordinary_cycling_compiles_typed_hand_activation(self):
        text = "Cycling {2}{U} ({2}{U}, Discard this card: Draw a card.)"
        ir = self.compile(text)

        self.assertEqual("exact", ir.status)
        self.assertEqual(1, len(ir.faces[0].nodes))
        node = ir.faces[0].nodes[0]
        self.assertEqual("activated_ability", node.kind)
        self.assertEqual("ordinary-cycling-activation-v1", node.template_id)
        self.assertEqual("hand", node.active_zone)
        self.assertEqual("activate", node.event)
        self.assertEqual(
            ("activation.cycling.hand", "zone.draw.library_to_hand"),
            node.capability_dependencies,
        )
        self.assertTrue(node.cost["discard_source"])
        self.assertEqual(2, node.cost["mana"]["GENERIC"])
        self.assertEqual(1, node.cost["mana"]["U"])
        self.assertEqual(text, text[node.span.start : node.span.end])
        self.assertEqual(
            "ability.activated.cycling.v1",
            node.handlers[0]["handler_id"],
        )
        no_reminder = self.compile("Cycling {2}{U}")
        self.assertEqual("exact", no_reminder.status)

    def test_hybrid_cycling_requires_both_exact_payment_arms_and_self_discard(self):
        from types import SimpleNamespace
        from quorune.activation_mana_cost import activation_mana_option_runtime_dependencies

        node, = self.compile("Cycling {W/U}").faces[0].nodes
        self.assertTrue(node.exact)
        self.assertIn("activation.mana_cost.fixed_complex", node.capability_dependencies)
        self.assertTrue(node.cost["discard_source"])
        arms = node.cost["mana_cost_options"]
        self.assertCountEqual([{"W": 1}, {"U": 1}], [
            {k: v for k, v in arm["requirements"].items() if v} for arm in arms
        ])
        for changed in ({"mana_cost_options": arms[:1]}, {"mana_cost_options": []}, {"discard_source": False}):
            with self.assertRaises(ValueError):
                activation_mana_option_runtime_dependencies(SimpleNamespace(
                    event="activate", handlers=node.handlers, cost_schema={**node.cost, **changed},
                ))
        for price in ("{B/R}", "{0}", "Pay 2 life"):
            with self.assertRaises(CyclingAbilityError):
                OrdinaryCyclingAbilitySpec.from_dict({**node.handlers[0]["ability"], "cost_text": price})
        self.assertIsNone(compile_ordinary_cycling_ability(
            material_line="Cycling {W/U}", oracle_line="Cycling {W/U} ({G}, Discard this card: Draw a card.)",
            line_index=0,
        ))

    def test_unsupported_cycling_variants_remain_precise_residuals(self):
        for text in (
            "Cycling {X}{2}",
            "Cycling {2/W}",
            "Cycling {W/W}",
            "Cycling {W/P}",
            "Cycling {W/U}{1}",
            "Cycling—Sacrifice a creature.",
            "Cycling—Pay 3 life.",
            "Cycling—Pay X life.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertEqual(
                    "unsupported_cycling_cost",
                    ir.faces[0].residuals[0].kind,
                )
        residual_cases = (
            ("Forestcycling {2}", ("Forestcycling",)),
            (
                "Whenever you cycle or exile a card, draw a card.",
                ("Cycling",),
            ),
            (
                "Cycling abilities you activate cost {1} less to activate.",
                ("Cycling",),
            ),
        )
        for text, keywords in residual_cases:
            with self.subTest(text=text):
                self.assertTrue(self.compile(text, keywords=keywords).material_residuals)

    def test_generated_cycling_program_is_capability_closed(self):
        record = cycling_record(self.base, "Cycling {2}")
        registry = SemanticRegistry(include_builtin_packs=False)
        result = register_generated_programs(
            self.db,
            registry,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        program = registry.get(f"{record.oracle_id}:ability:ab1")
        self.assertIsNotNone(program)
        assert program is not None
        self.assertEqual("trusted", program.trust_level)
        self.assertEqual("hand", program.active_zone)
        self.assertEqual(
            ["activation.cycling.hand", "zone.draw.library_to_hand"],
            program.capability_dependencies,
        )
        self.assertEqual(1, result["runtime_handlers_promoted"])

    def test_ordinary_cycling_compiler_mutant_is_killed(self):
        def assert_exact() -> None:
            ir = self.compile("Cycling {2}")
            node = ir.faces[0].nodes[0]
            self.assertTrue(node.exact)
            self.assertTrue(node.cost["discard_source"])

        assert_exact()
        with mock.patch.object(
            cycling_nodes_module,
            "compile_ordinary_cycling_ability",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class OrdinaryCyclingRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        return session

    @staticmethod
    def card(engine, seat: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == name
        )

    def install_generic_program(self, engine, record: CardRecord) -> None:
        registry = SemanticRegistry(include_builtin_packs=False)
        result = register_generated_programs(
            self.db,
            registry,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        self.assertEqual(2, result["runtime_handlers_promoted"])
        engine.semantics = registry
        engine._semantic_trust_cache.clear()

    def prepare(
        self,
        session,
        *,
        seat: str = "A",
        active_player: str | None = None,
        mana: int = 3,
        expect_action: bool = True,
    ):
        engine = session.engine
        source = self.card(engine, seat, "Xander's Lounge")
        engine.move_card(source.object_id, "hand", log=False)
        self.install_generic_program(engine, self.db.lookup(source.printed_name))
        engine.state.players[seat].mana_pool["C"] = mana
        engine.state.active_player = active_player or seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()
        action_id = f"activate:{source.ref}:ab3"
        packet = session.packet(f"pilot:{seat}", full=True)
        actions = packet["decision"]["ctx"]["legal"]["actions"]
        action_ids = {action["id"] for action in actions}
        if expect_action:
            self.assertIn(action_id, action_ids)
        else:
            self.assertNotIn(action_id, action_ids)
        return source, action_id

    @staticmethod
    def resolve_until(session, predicate, *, limit: int = 32) -> None:
        for _ in range(limit):
            if predicate():
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Cycling resolution stopped without priority")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Cycling did not resolve within the bounded loop")

    def _cycling_land_session(self, record, mana, prepared, *, with_response=False):
        from capability_registry_support import add_fixture_card
        from common import make_rules_fixture_session, prepare_fixture_main_phase, register_current_fixture_programs
        from engine_advance_support import reset_session_checkpoint_and_logs

        game = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=305614, players=2, prepared_rules_by_players=prepared,
        )
        card = add_fixture_card(
            self.db, game, self.capabilities, record, seat="A", zone="hand", ref="private-typed-cycler",
            register_programs=register_current_fixture_programs, card_cls=CardInstance,
        )
        # The shared fixture normally seeds public cards. This one starts in a private hand.
        card.known_to = ["A"]
        card.revealed_to = ["A"]
        if with_response:
            answer = add_fixture_card(
                self.db, game, self.capabilities, self.db.lookup("Stifle", fuzzy=False),
                seat="B", zone="hand", ref="cycling-answer",
                register_programs=register_current_fixture_programs, card_cls=CardInstance,
            )
            answer.known_to = ["B"]
            answer.revealed_to = []
            game.state.players["B"].mana_pool["U"] = 1
        player = game.state.players["A"]
        player.land_plays_remaining = 1
        player.mana_pool["C"] = mana
        prepare_fixture_main_phase(game, "A")
        reset_session_checkpoint_and_logs(game, game.state, checkpoint_envelope)
        return game, card

    def _assert_cycling_land_programs(self, game, record, price, subtypes):
        programs = game.engine.semantics.programs_for_oracle(record.oracle_id)
        expected = {
            "ability:ab3": ("activate", "hand", "trusted"),
            "ability:catalog:front:ab3": ("activate", "hand", "provisional"),
            "static:front:n2": ("zone.change", "all", "trusted"),
            **{f"static:front:intrinsic-mana-{t}": ("intrinsic_ability", "all", "trusted") for t in subtypes},
        }
        self.assertCountEqual(expected, [p.ability_id for p in programs])
        self.assertEqual(expected, {p.ability_id: (p.event, p.active_zone, p.trust_level) for p in programs})
        executable, = [p for p in programs if p.ability_id == "ability:ab3"]
        catalog, = [p for p in programs if p.ability_id == "ability:catalog:front:ab3"]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(executable))
        self.assertEqual(["activation.catalog.pinned.v1"], [h["handler_id"] for h in catalog.handlers])
        self.assertFalse(catalog.requires_arbiter)
        spec, = ordinary_cycling_specs_from_descriptors(executable.handlers)
        self.assertEqual(("ab3", f"{{{price}}}", price), (spec.ability_id, spec.cost_text, spec.mana_cost["GENERIC"]))

    @staticmethod
    def _land_activations(game, card):
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        return [action for action in actions if action["id"].startswith(f"activate:{card.ref}:")]

    def _exercise_hand_cycling(self, game, card, price):
        from common import assert_fixture_replays

        self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
        offer, = self._land_activations(game, card)
        self.assertEqual(f"activate:{card.ref}:ab3", offer["id"])
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        player = game.state.players["A"]
        top = player.zones["library"][-1]
        draws = {seat: len(row.draw_history) for seat, row in game.state.players.items()}
        before_mana = player.mana_pool["C"]
        scenario.accepted_action(self, game.act, "pilot:A", command)
        player = game.state.players["A"]
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual(before_mana - price, player.mana_pool["C"])
        self.assertEqual(1, player.land_plays_remaining)
        self.assertEqual(["activated_ability"], [item.kind for item in game.state.stack])
        self.assertEqual(top, player.zones["library"][-1])
        self.assertEqual(draws["A"], len(player.draw_history))
        self.resolve_until(game, lambda: not game.state.stack)
        self.assertEqual(draws["A"] + 1, len(game.state.players["A"].draw_history))
        self.assertEqual(draws["B"], len(game.state.players["B"].draw_history))
        self.assertIn(top, game.state.players["A"].zones["hand"])
        self.assertNotIn(top, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual(1, game.state.players["A"].land_plays_remaining)
        # Enough mana remains to pay again, but this hand activation has expired.
        self.assertFalse(self._land_activations(game, card))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        assert_fixture_replays(self, game, self.db, "typed-land-cycling")

    def _counter_cycling_after_payment(self, game, card):
        from common import assert_fixture_replays

        self.assertNotIn("cycling-answer", json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
        player = game.state.players["A"]
        top = player.zones["library"][-1]
        draws = len(player.draw_history)
        action, = self._land_activations(game, card)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        item, = game.state.stack
        self.assertEqual("activated_ability", item.kind)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.resolve_until(game, lambda: game.pending_principals() == ["pilot:B"])
        reply, = (a for a in game.packet("pilot:B", full=True)["decision"]["legal_actions"]
                  if a["id"] == "cast:cycling-answer")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": reply["id"], "targets": [item.ref], "pay": "auto"})
        self.resolve_until(game, lambda: not game.state.stack)
        player = game.state.players["A"]
        self.assertEqual((top, draws, 1), (player.zones["library"][-1], len(player.draw_history),
                                          player.land_plays_remaining))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertFalse(any(player.mana_pool.values()))
        assert_fixture_replays(self, game, self.db, "countered-land-cycling")

    def _exercise_tapped_land(self, game, card, colors):
        from common import assert_fixture_replays
        from runtime_assertion_support import advance_journey_until

        self.assertFalse(self._land_activations(game, card))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": f"activate:{card.ref}:ab3", "pay": "auto"},
        )
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        play, = [a for a in actions if a["id"] == f"play-land:{card.ref}"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
        land = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", True), (land.zone, land.tapped))
        self.assertFalse(game.state.stack)
        self.assertFalse(self._land_activations(game, card))
        types, subtypes, supertypes = game.engine._effective_type_parts(land)
        self.assertEqual({"land"}, set(types))
        self.assertEqual(set(colors), set(subtypes))
        self.assertNotIn("basic", supertypes)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": f"activate:{card.ref}:intrinsic_{next(iter(colors))}"},
        )
        produced = set()
        for subtype, color in colors.items():
            turn = game.state.turn_sequence
            advance_journey_until(
                self, game, lambda s: s.state.turn_sequence > turn and s.state.active_player == "A"
                and s.state.phase == "precombat_main", decision_principal="pilot:A",
            )
            self.assertFalse(game.state.cards[card.object_id].tapped)
            offers = self._land_activations(game, card)
            self.assertCountEqual([f"intrinsic_{t}" for t in colors], [a["ability"] for a in offers])
            self.assertTrue(all(a["mana_ability"] and a["source"] == card.ref for a in offers))
            chosen, = [a for a in offers if a["ability"] == f"intrinsic_{subtype}"]
            command = {"action_id": chosen["id"]}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            self.assertFalse(any(game.state.players["A"].mana_pool.values()))
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertTrue(game.state.cards[card.object_id].tapped)
            self.assertFalse(game.state.stack)
            pool = game.state.players["A"].mana_pool
            self.assertEqual({color: 1}, {key: value for key, value in pool.items() if value})
            self.assertFalse(self._land_activations(game, card))
            other = next(a for a in offers if a["id"] != chosen["id"])
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": other["id"]})
            produced.add(color)
        assert_fixture_replays(self, game, self.db, "typed-land-mana")
        return produced

    def test_typed_cycling_lands_entry_mana_and_hand_only_discard_then_draw(self):
        # CR 305.6 and 702.29a. Expected colors and prices come from the original lands.
        cases = (
            ("c7fa1dda-9312-4ec8-82cd-a1ba7bc33497", "Raugrin Triome", "URW", 3),
            ("00625242-9348-4ef4-b975-f2ac82fee21d", "Savai Triome", "RWB", 3),
            ("6e9ef5ef-6aed-4d3e-a59b-9e3dc8740b1b", "Raffine's Tower", "WUB", 3),
            ("8291543f-d086-48aa-b2b7-5481ca8c9198", "Xander's Lounge", "UBR", 3),
            ("fdd46004-eaba-4024-8687-39b23dc6a58c", "Zagoth Triome", "BGU", 3),
            ("3123ec89-8e95-4761-ba17-747ec667509f", "Spara's Headquarters", "GWU", 3),
            ("f7e7b78c-c769-4720-8585-1874773eb342", "Ziatora's Proving Ground", "BRG", 3),
            ("6bae00e8-06cf-4ac4-a1cc-757e454109fe", "Ketria Triome", "GUR", 3),
            ("ec2b3779-55f7-4169-aa66-6312fb52721f", "Indatha Triome", "WBG", 3),
            ("f5896356-5744-4f7e-a4e5-1cc36dde5958", "Jetmir's Garden", "RGW", 3),
            ("2031b17c-0536-446f-a9aa-b46fe79b7ea7", "Canyon Slough", "BR", 2),
            ("32b03b48-06da-4a74-a7ac-e5ae39a4f428", "Fetid Pools", "UB", 2),
            ("0e25faa2-efb0-4ca5-b280-18c38faa860c", "Coastal Peak", "UR", 2),
            ("23732d20-aba6-46cc-89d0-0542629bc6b5", "Glittering Massif", "RW", 2),
            ("406eabe2-df62-49e2-bb39-c0227509d875", "Irrigated Farmland", "WU", 2),
            ("5a1dfc60-645d-4bc0-8883-e06ed9c80706", "Umbral Expanse", "WB", 2),
            ("3c87ea85-ca29-45a7-b5b2-758c62898b0a", "Scattered Groves", "GW", 2),
            ("633a41f0-3889-49a0-b2fc-9baf59f4ddc2", "Rain-Slicked Copse", "GU", 2),
            ("bdb9b2ce-342c-4935-8943-d0c3971b1e38", "Festering Thicket", "BG", 2),
            ("db8d8643-3d0b-4f20-bf53-f4cd26a0e8df", "Sheltered Thicket", "RG", 2),
        )
        types = {"W": "plains", "U": "island", "B": "swamp", "R": "mountain", "G": "forest"}
        prepared, cycled, produced = {}, set(), set()
        countered = set()
        for oracle_id, name, colors, price in cases:
            with self.subTest(card=name, oracle_id=oracle_id, cycling=price):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oracle_id, record.oracle_id)
                expected = {types[color]: color for color in colors}
                game, card = self._cycling_land_session(record, 2 * price, prepared)
                self._assert_cycling_land_programs(game, record, price, expected)
                self._exercise_hand_cycling(game, card, price)
                cycled.add((card.oracle_id, price))
                if price == 2:
                    game, card = self._cycling_land_session(record, price, prepared, with_response=True)
                    self._counter_cycling_after_payment(game, card)
                    countered.add((card.oracle_id, colors))
                game, card = self._cycling_land_session(record, price - 1, prepared)
                produced.update((card.oracle_id, color) for color in self._exercise_tapped_land(game, card, expected))
        self.assertEqual(20, len(cycled))
        self.assertEqual({(oid, price) for oid, _, _, price in cases}, cycled)
        self.assertEqual(50, len(produced))
        self.assertEqual({(oid, color) for oid, _, colors, _ in cases for color in colors}, produced)
        self.assertEqual(10, len(countered))
        self.assertEqual({(oid, colors) for oid, _, colors, price in cases if price == 2}, countered)

    def test_generic_cycling_discards_before_stack_draw_and_replays_exactly(self):
        session = self.session(7022901)
        engine = session.engine
        source, action_id = self.prepare(session)
        before_draws = len(engine.state.players["A"].draw_history)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action_id})
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(before_draws, len(engine.state.players["A"].draw_history))
        self.assertTrue(engine.state.stack)
        self.resolve_until(
            session,
            lambda: len(engine.state.players["A"].draw_history) == before_draws + 1,
        )
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "ordinary-cycling-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_cycling_discard_replacement_suspends_before_mutation_and_replays(self):
        session = self.session(7022906, players=4)
        engine = session.engine
        source, action_id = self.prepare(session)
        voidwalker_record = self.db.lookup("Dauthi Voidwalker")
        voidwalker = CardInstance(
            object_id="fixture:cycling-voidwalker",
            ref="B-cycling-voidwalker",
            oracle_id=voidwalker_record.oracle_id,
            printed_name=voidwalker_record.name,
            owner="B",
            controller="B",
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[voidwalker.object_id] = voidwalker
        engine.state.players["B"].zones["battlefield"].append(
            voidwalker.object_id
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            (voidwalker_record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="Cycling discard replacement ordering witness",
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        mana_before = sum(engine.state.players["A"].mana_pool.values())

        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action_id})
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertEqual("hand", source.zone)
        self.assertFalse(engine.state.stack)
        self.assertEqual(
            mana_before,
            sum(engine.state.players["A"].mana_pool.values()),
        )
        projector = StateProjector(self.db, engine.state)
        projected = projector._decision("pilot:A")
        self.assertIsNotNone(projected)
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        assert projected is not None
        selected = projected["ctx"]["options"][0]["id"]

        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "cycling-discard-replacement"
            session.save(game_dir)
            restarted = CommanderSession.load(self.db, game_dir)
            restarted_packet = StateProjector(
                self.db, restarted.engine.state
            )._decision("pilot:A")
            assert restarted_packet is not None
            self.assertEqual(
                selected,
                restarted_packet["ctx"]["options"][0]["id"],
            )
            result = scenario.accepted_action(self, restarted.act,
                "pilot:A",
                {"a": "choose", "replacement": selected},
            )
            self.assertEqual(
                "exile",
                restarted.engine.state.cards[source.object_id].zone,
            )
            self.assertTrue(restarted.engine.state.stack)
            expected_hash = authoritative_state_hash(restarted.engine.state)
            restarted.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_changed_cycling_oracle_fails_closed_without_runtime_reparse(self):
        session = self.session(7022902)
        engine = session.engine
        source, _ = self.prepare(session)
        original_data = engine._effective_card_data

        def changed(card):
            data = dict(original_data(card))
            if getattr(card, "object_id", card) == source.object_id:
                data["executable_oracle_text"] = "Cycling {1}"
                data["activated_abilities"] = []
            return data

        with mock.patch.object(
            engine, "_effective_card_data", side_effect=changed
        ), mock.patch(
            "quorune.compiler.activated_ability_catalog.parse_compiled_activated_abilities",
            side_effect=AssertionError("runtime activation discovery recompiled Oracle"),
        ):
            abilities = engine._activated_abilities(source)
            self.assertFalse(
                any(
                    ability.ability_id == "ab3" or ability.discard_source
                    for ability in abilities
                )
            )

    def test_cycling_descriptor_exists_in_every_zone_but_activates_only_from_hand(self):
        session = self.session(7022904)
        engine = session.engine
        source, action_id = self.prepare(session)

        for zone in ("hand", "battlefield", "graveyard", "exile", "library"):
            with self.subTest(zone=zone):
                engine.move_card(source.object_id, zone, log=False)
                abilities = engine._activated_abilities(source)
                cycling = next(
                    ability for ability in abilities if ability.ability_id == "ab3"
                )
                self.assertEqual(("hand",), cycling.zones)

        engine.move_card(source.object_id, "battlefield", log=False)
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"][
            "legal"
        ]["actions"]
        self.assertNotIn(action_id, {action["id"] for action in actions})

    def test_cycling_stale_hand_offer_rejected_without_spending_or_drawing(self):
        for index, zone in enumerate(("graveyard", "battlefield", "exile", "library")):
            with self.subTest(zone=zone):
                session = self.session(70229410 + index, players=4)
                source, action_id = self.prepare(session)
                engine = session.engine
                ability = next(
                    a for a in engine._activated_abilities(source) if a.ability_id == "ab3"
                )
                engine.move_card(source.object_id, zone, log=False)
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine.permissions.invalidate_current()
                engine._grant_priority("A")
                engine.pump()
                self.assertIn(ability, engine._activated_abilities(source))
                before = authoritative_state_hash(engine.state)
                result = session.act("pilot:A", {"action_id": action_id, "pay": "auto"})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertEqual(zone, session.state.cards[source.object_id].zone)
                self.assertEqual(3, session.state.players["A"].mana_pool["C"])


    def test_unpayable_cycling_is_not_offered_and_rejects_without_mutation(self):
        session = self.session(7022905)
        engine = session.engine
        source, action_id = self.prepare(
            session,
            mana=0,
            expect_action=False,
        )
        before = authoritative_state_hash(engine.state)

        result = scenario.rejected_action_without_message(self, session.act, "pilot:A", {"action_id": action_id})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", source.zone)

    def test_four_player_cycling_draw_is_private_and_seat_scoped(self):
        session = self.session(7022903, players=4)
        engine = session.engine
        source, action_id = self.prepare(session, active_player="B")
        self.assertEqual("B", engine.state.active_player)
        self.assertEqual("A", engine.state.priority_player)
        hidden_before = json.dumps(
            session.packet("pilot:D", full=True), sort_keys=True
        )
        self.assertNotIn(source.object_id, hidden_before)
        drawn_object_id = engine.state.players["A"].zones["library"][-1]
        before = {
            seat: len(player.draw_history)
            for seat, player in engine.state.players.items()
        }

        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action_id})
        self.resolve_until(
            session,
            lambda: len(engine.state.players["A"].draw_history)
            == before["A"] + 1,
        )
        self.assertEqual(
            before["A"] + 1,
            len(engine.state.players["A"].draw_history),
        )
        for seat in ("B", "C", "D"):
            self.assertEqual(
                before[seat], len(engine.state.players[seat].draw_history)
            )
        opposing = json.dumps(
            session.packet("pilot:D", full=True), sort_keys=True
        )
        self.assertNotIn(drawn_object_id, opposing)


class HybridCyclingTests(InheritedNativeFixture, unittest.TestCase):
    """CR 107.4e, 602.2, 702.29a. Either printed color pays, discard precedes draw."""

    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "hybrid-cycling.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "hybrid-cycling-cards.json",
            fixtures / "inherited-rule-composition-cards.json",
            fixtures / "bound-effect-program-cards.json",
        ], database)
        attach_fixture_db_deck(cls, database, 'Hybrid cycling', commander='Isamaru, Hound of Konda')

    def test_actual_life_cycling_requires_affordable_payment_and_discards_before_draw(self):
        from types import SimpleNamespace
        from quorune.activation_mana_cost import activation_mana_option_runtime_dependencies

        card = self.db.lookup("Street Wraith", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        node, = (n for n in ir.faces[0].nodes if n.active_zone == "hand" and n.event == "activate")
        self.assertEqual(2, node.cost["life_payment"])
        self.assertNotIn("mana_cost_options", node.cost)
        with self.assertRaises(CyclingAbilityError):
            OrdinaryCyclingAbilitySpec.from_dict({**node.handlers[0]["ability"], "cost_text": "{0}"})
        with self.assertRaises(ValueError):
            activation_mana_option_runtime_dependencies(SimpleNamespace(
                event="activate", handlers=node.handlers, cost_schema={**node.cost, "life_payment": 0},
            ))
        for life in (1, 2, 3):
            with self.subTest(life=life):
                game = self.session(7022908)
                source = self.add(game.engine, card.name, zone="hand")
                self.assert_closed(game, source)
                game.state.players["A"].life = life
                scenario.prepare_checkpoint(self, game, mana={"C": 2})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:")]
                self.assertEqual(int(life >= 2), len(offers))
                if life < 3:
                    continue
                command = {"action_id": offers[0]["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                library = list(game.state.players["A"].zones["library"])
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(1, game.state.players["A"].life)
                self.assertEqual(2, game.state.players["A"].mana_pool["C"])
                self.assertEqual(library, game.state.players["A"].zones["library"])
                self.assertEqual(["activated_ability"], [item.kind for item in game.state.stack])
                self.resolve_top(game)
                self.assertEqual(library[-1], game.state.players["A"].zones["hand"][-1])
                self.assertEqual(library[:-1], game.state.players["A"].zones["library"])
                self.replay(game)

    def test_actual_hybrid_cyclers_pay_either_color_discard_then_draw_and_replay(self):
        for name, colors in (
            ("Monstrous Carabid", "BR"), ("Deadshot Minotaur", "RG"),
            ("Sigil of the Nayan Gods", "GW"), ("Glassdust Hulk", "WU"),
        ):
            for color in colors + "C":
                with self.subTest(name=name, color=color):
                    game = self.session(7022907)
                    card = self.add(game.engine, name, zone="hand")
                    scenario.prepare_checkpoint(self, game, card, mana={color: 1})
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offers = [a for a in actions if a["id"].startswith(f"activate:{card.ref}:")]
                    if color == "C":
                        self.assertFalse(offers)
                        continue
                    offer, = offers
                    option, = offer["cost_options"]
                    self.assertEqual(1, option["requirements"][color])
                    command = {"action_id": offer["id"], "cost_option": option["id"], "pay": "auto"}
                    other = "complex-2" if option["id"] == "complex-1" else "complex-1"
                    before = authoritative_state_hash(game.state)
                    for seat, invalid in (("B", command), ("A", {**command, "cost_option": other})):
                        self.assertFalse(game.act("pilot:" + seat, invalid).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    player = game.state.players["A"]
                    library = list(player.zones["library"])
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                    self.assertEqual(0, game.state.players["A"].mana_pool[color])
                    self.assertEqual(library, game.state.players["A"].zones["library"])
                    self.assertEqual(["activated_ability"], [item.kind for item in game.state.stack])
                    self.resolve_top(game)
                    self.assertEqual(library[-1], game.state.players["A"].zones["hand"][-1])
                    self.assertEqual(library[:-1], game.state.players["A"].zones["library"])
                    self.replay(game)


class SharkTyphoonCyclingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "variable-cycling-shark.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/variable-cycling-shark-cards.json"], database)
        attach_fixture_db_deck(
            cls,
            database,
            'Variable Cycling',
            commander='Isamaru, Hound of Konda',
            land='Plains',
        )

    def sharks(self, game):
        return tuple(card for card in game.state.cards.values()
                     if card.zone == "battlefield" and card.is_token
                     and "shark" in game.engine._effective_type_parts(card)[1])

    def register_for_profile(self, game, profile, *cards):
        records = tuple(self.db.by_oracle_id(card.oracle_id) for card in cards)
        register_generated_programs(
            self.db, game.engine.semantics, records, trust_level="provisional",
            capability_registry=self.registry, capability_profile=profile,
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )

    def cycling_scene(self, seed, x, profile, *, redirect=False, blue=True):
        game = self.session(seed)
        game.state.config.review_profile = profile
        original_registration = self.register_fixture_cards_on_add
        self.register_fixture_cards_on_add = False
        try:
            card = self.add(game.engine, "Shark Typhoon", zone="hand", ref="OWN-CYCLING-SOURCE")
            support = [self.add(game.engine, "Rest in Peace", seat="B")] if redirect else []
        finally:
            self.register_fixture_cards_on_add = original_registration
        self.register_for_profile(game, profile, card, *support)
        programs = game.engine.semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual({"activate", "card.cycled.self", "spell.cast"}, {program.event for program in programs})
        for program in programs:
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
            self.assertEqual(profile, program.capability_closure["profile"])
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 1 + x, **({"U": 1} if blue else {})})
        self.checkpoint(game)
        return game, card

    def reject(self, game, seat, payload):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, payload)

    def verify_cycling_value(self, seed, x, profile, *, redirect=False):
        from quorune.rules.cycling_activation_x import PaidCyclingX, RECEIPT_FIELD

        game, card = self.cycling_scene(seed, x, profile, redirect=redirect)
        action = "activate:" + card.ref + ":ab2"
        self.assertIn(action, {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]})
        for invalid in (-1, True, "0", 1 + x):
            self.reject(game, "A", {"action_id": action, "x": invalid, "pay": "auto"})
        self.reject(game, "B", {"action_id": action, "x": x, "pay": "auto"})
        old_library = tuple(game.state.players["A"].zones["library"])
        old_hand = tuple(game.state.players["A"].zones["hand"])
        chosen = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "x": x, "pay": "manual",
                                      "payment": {"C": 1 + x, "U": 1}})
        self.assertEqual("exile" if redirect else "graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool["U"])
        cycling, creating = game.state.stack
        self.assertEqual(("activated_ability", "triggered_ability"), (cycling.kind, creating.kind))
        receipt = PaidCyclingX.from_dict(creating.context[RECEIPT_FIELD])
        self.assertEqual((cycling.stack_id, card.ref, x), (receipt.activation_stack_id, receipt.source_ref, receipt.x))
        self.assertEqual(x, cycling.x_value)

        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([cycling.ref], [item.ref for item in game.state.stack])
        self.assertEqual(old_library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(tuple(value for value in old_hand if value != card.object_id),
                         tuple(game.state.players["A"].zones["hand"]))
        changes = [event for event in game.state.events if event.code == "token.create"]
        self.assertEqual(1, len(changes))
        self.assertEqual(1, len(changes[0].details["objects"]))
        if x:
            token, = self.sharks(game)
            self.assertEqual((x, x), (game.engine._numeric_stat(token.object_id, "power"),
                                     game.engine._numeric_stat(token.object_id, "toughness")))
            self.assertIn("flying", game.engine._combat_keywords(token))
            self.assertEqual(["U"], list(game.engine._effective_card_data(token)["colors"]))
        else:
            self.assertFalse(self.sharks(game))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(old_library[:-1], tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(old_library[-1], game.state.players["A"].zones["hand"][-1])
        draw_ref = game.state.cards[old_library[-1]].ref
        self.assertIn(draw_ref, json.dumps(game.packet("pilot:A", full=True)))
        for viewer in "BCD":
            self.assertNotIn(draw_ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_shark_cycling_zero_creates_then_loses_its_token_before_draw(self):
        self.verify_cycling_value(702_029_301, 0, "commander_review")

    def test_actual_shark_positive_cycling_retains_x_through_discard_redirection(self):
        self.verify_cycling_value(702_029_302, 2, "traditional", redirect=True)

    def test_stale_cycling_source_cannot_publish_trigger_or_consume_cost(self):
        from quorune.rules.activation import commit

        game, card = self.cycling_scene(702_029_315, 1, "traditional", redirect=True)
        hand_identity = card.logical_object_id
        command = {"action_id": "activate:" + card.ref + ":ab2", "x": 1,
                   "pay": "manual", "payment": {"C": 2, "U": 1}}
        dispatch = commit._dispatch_cycling_event
        observed = []

        def stale_source(host, proposal, item, snapshot):
            source, characteristics, kind = snapshot
            current = host.state.cards[source.object_id]
            observed.append((source.logical_object_id, current.logical_object_id, current.zone))
            # Feed the already-discarded incarnation back as the purported payer.
            return dispatch(host, proposal, item, (current, characteristics, kind))

        with mock.patch.object(commit, "_dispatch_cycling_event", side_effect=stale_source):
            self.reject(game, "A", command)
        (origin, final, destination), = observed
        self.assertEqual((hand_identity, "exile"), (origin, destination))
        self.assertNotEqual(origin, final)
        self.assertEqual(hand_identity, game.state.cards[card.object_id].logical_object_id)
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertFalse(self.sharks(game))
        self.checkpoint(game)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        activation, trigger = game.state.stack
        self.assertEqual(activation.stack_id, trigger.context["event_id"])
        self.assertEqual(final, game.state.cards[card.object_id].logical_object_id)
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)

    def test_plain_discard_to_exile_does_not_pay_shark_cycling(self):
        from quorune.zone_trigger_events import ZoneTransitionKind

        game, card = self.cycling_scene(702_029_314, 2, "traditional", redirect=True)
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        before = dict(game.state.players["A"].mana_pool)
        library = tuple(game.state.players["A"].zones["library"])
        engine.move_card(
            card.object_id, "graveyard", reason="discard", semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        engine._grant_priority("A")
        engine.pump()
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.assertEqual(before, game.state.players["A"].mana_pool)
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertFalse(game.state.stack)
        self.assertFalse(self.sharks(game))


    def test_actual_shark_cycling_zero_still_requires_the_printed_blue_cost(self):
        game, card = self.cycling_scene(702_029_303, 0, "commander_review", blue=False)
        action = "activate:" + card.ref + ":ab2"
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn(action, {row["id"] for row in offers})
        self.reject(game, "A", {"action_id": action, "x": 0, "pay": "auto"})
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_actual_shark_noncreature_cast_uses_spell_mana_value_and_replays(self):
        game = self.session(702_029_304)
        self.add(game.engine, "Shark Typhoon")
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "G": 1})
        self.cast_for(game, "A", ring, reserve={"C": 1, "G": 1})
        self.assertEqual(2, len(game.state.stack))
        self.resolve_top(game)
        shark, = self.sharks(game)
        self.assertEqual((1, 1), (game.engine._numeric_stat(shark.object_id, "power"),
                                 game.engine._numeric_stat(shark.object_id, "toughness")))
        self.resolve_top(game)
        self.cast(game, "A", bear)
        self.assertEqual(1, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.sharks(game)))
        self.replay(game, load=True)

    def test_shark_variable_price_codec_and_own_trigger_minimum_are_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.cycling_abilities import VARIABLE_CYCLING_CAPABILITY, ordinary_cycling_handler_descriptor
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Shark Typhoon", fuzzy=False)
        cost = compile_ordinary_cycling_ability(
            material_line="Cycling {X}{1}{U}", oracle_line="Cycling {X}{1}{U}", line_index=1,
        )
        descriptor = ordinary_cycling_handler_descriptor(cost)
        self.assertEqual(2, descriptor["schema_version"])
        self.assertEqual((cost,), ordinary_cycling_specs_from_descriptors([descriptor]))
        for bad in (True, 0, 2, None):
            malformed = {**descriptor["ability"], "announced_x_symbols": bad}
            with self.assertRaises(CyclingAbilityError):
                OrdinaryCyclingAbilitySpec.from_dict(malformed)
        with self.assertRaises(ValueError):
            ordinary_cycling_specs_from_descriptors([{**descriptor, "schema_version": 1}])
        report, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        with mock.patch("quorune.compiler.cycling_nodes.cycling_x_token_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                            capability_profile="commander_review").status)
        for program in registry.programs_for_oracle(card.oracle_id):
            if program.event not in {"activate", "card.cycled.self"}:
                continue
            deps = tuple(value for value in program.capability_dependencies if value != VARIABLE_CYCLING_CAPABILITY)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result["blockers"])
        for altered in (
            card.oracle_text.replace("Cycling {X}{1}{U}", "Cycling {2}{U}"),
            card.oracle_text.replace("When you cycle this card", "Whenever you cycle a card"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(card, oracle_text=altered), capability_registry=self.registry,
                capability_profile="commander_review",
            ).status)


if __name__ == "__main__":
    unittest.main()
