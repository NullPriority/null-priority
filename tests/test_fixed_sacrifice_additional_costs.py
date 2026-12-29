from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.spell_additional_cost_templates import (
    FixedSacrificeAdditionalCostTemplate,
    fixed_sacrifice_additional_cost_template,
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement.replay import ReplacementContinuation
from quorune.replacement_effects import ReplacementEffectError
from quorune.rules.capabilities import CapabilityRegistry
from quorune.session import CommanderSession
from quorune.rules.casting_additional_costs import (
    AdditionalCostError,
    FixedSacrificeAdditionalCost,
)
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from common import assert_saved_fixture_replay
from capability_registry_support import load_trusted_registry
from stack_item_support import make_rules_fixture_session


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def trusted_registry() -> CapabilityRegistry:
    return load_trusted_registry(registry_path=REGISTRY_PATH, owns_document=True)


def fixture_card(text: str) -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000601021",
        name="Fixed Sacrifice Fixture",
        mana_cost="{1}{B}",
        mana_value=2.0,
        type_line="Sorcery",
        oracle_text=text,
        colors=("B",),
        color_identity=("B",),
    )


def sacrifice_cost(*types: str) -> dict:
    return dict(
        FixedSacrificeAdditionalCostTemplate(
            permanent_types=tuple(types),
        ).cost_schema
    )


class _NoRulingsDatabase:
    @staticmethod
    def rulings(_record: CardRecord) -> tuple[()]:
        return ()


class FixedSacrificeAdditionalCostCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capabilities = trusted_registry()

    def compile(self, text: str):
        return compile_oracle_card(
            fixture_card(text),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_sacrifice_cost_compiles_source_spanned_v2_program(self):
        examples = (
            ("a creature", ("creature",)),
            ("an artifact", ("artifact",)),
            ("a land", ("land",)),
            ("a creature or planeswalker", ("creature", "planeswalker")),
            ("an artifact or creature", ("artifact", "creature")),
            ("a permanent", ()),
        )
        for phrase, types in examples:
            text = (
                "As an additional cost to cast this spell, sacrifice "
                f"{phrase}.\nDraw two cards."
            )
            with self.subTest(phrase=phrase):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.to_dict())
                self.assertEqual(1, len(ir.faces[0].nodes))
                node = ir.faces[0].nodes[0]
                self.assertEqual(text, node.text)
                self.assertEqual(text, text[node.span.start : node.span.end])
                self.assertEqual(sacrifice_cost(*types), node.cost)
                self.assertEqual("draw", node.effects[0]["op"])
                self.assertIn(
                    "casting.additional_cost.fixed_sacrifice",
                    node.capability_dependencies,
                )
                programs = generated_programs(
                    _NoRulingsDatabase(),  # type: ignore[arg-type]
                    fixture_card(text),
                    trust_level="trusted",
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual(1, len(programs))
                self.assertEqual(sacrifice_cost(*types), programs[0].cost_schema)
                self.assertFalse(programs[0].requires_arbiter)

    def test_fixed_sacrifice_cost_grammar_fails_closed(self):
        unsupported = (
            "sacrifice two creatures with different powers",
            "sacrifice a modified creature",
            "sacrifice a creature with power 4 or greater",
            "sacrifice an tapped creature",
            "sacrifice a creature you control",
            "you may sacrifice a creature",
            "sacrifice a creature rather than pay this spell's mana cost",
        )
        for clause in unsupported:
            text = (
                f"As an additional cost to cast this spell, {clause}.\n"
                "Draw two cards."
            )
            with self.subTest(clause=clause):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        for text in (
            "As an additional cost to cast this spell, sacrifice a creature.\n"
            "Draw a card.\nYou gain 1 life.",
            "As an additional cost to cast this spell, sacrifice a creature.",
            "As an additional cost to cast this spell, sacrifice an creature.\n"
            "Draw two cards.",
            "As an additional cost to cast this spell, sacrifice a artifact.\n"
            "Draw two cards.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_sacrifice_descriptor_is_closed_and_isolated(self):
        descriptor = sacrifice_cost("artifact", "creature")[
            "additional_costs"
        ][0]
        parsed = FixedSacrificeAdditionalCost.from_descriptor(descriptor)
        original = deepcopy(descriptor)
        original["predicate"]["types_any"].append("land")
        self.assertEqual(("artifact", "creature"), parsed.predicate.types_any)
        self.assertEqual(
            sacrifice_cost("artifact", "creature")["additional_costs"][0],
            parsed.to_descriptor(),
        )
        for mutation in (
            {**descriptor, "count": True},
            {**descriptor, "count": 2},
            {**descriptor, "choice_field": "cost_cards"},
            {**descriptor, "unknown": True},
            {
                **descriptor,
                "predicate": {
                    **descriptor["predicate"],
                    "types_any": ["instant"],
                },
            },
            {
                **descriptor,
                "predicate": {
                    **descriptor["predicate"],
                    "types_any": ["artifact", "creature", "land"],
                },
            },
            {
                **descriptor,
                "predicate": {
                    **descriptor["predicate"],
                    "tapped": False,
                },
            },
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(AdditionalCostError):
                    FixedSacrificeAdditionalCost.from_descriptor(mutation)

    def test_fixed_sacrifice_capability_dependency_fails_closed(self):
        text = (
            "As an additional cost to cast this spell, sacrifice a creature.\n"
            "Draw two cards."
        )
        value = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "zone.change.destination_replacement"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        registry = CapabilityRegistry(value)
        registry.mark_evidence_verified("0" * 64)
        ir = compile_oracle_card(
            fixture_card(text),
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_fixed_sacrifice_compiler_mutant_is_killed(self):
        text = (
            "As an additional cost to cast this spell, sacrifice a creature.\n"
            "Draw two cards."
        )

        def assert_exact() -> None:
            ir = self.compile(text)
            self.assertEqual("exact", ir.status)
            self.assertEqual(
                sacrifice_cost("creature"),
                ir.faces[0].nodes[0].cost,
            )

        assert_exact()
        with patch(
            "quorune.compiler.spell_additional_cost_nodes."
            "fixed_sacrifice_additional_cost_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()

    def test_fixed_sacrifice_template_is_canonical(self):
        first = fixed_sacrifice_additional_cost_template(
            "As an additional cost to cast this spell, sacrifice "
            "a creature or artifact."
        )
        second = fixed_sacrifice_additional_cost_template(
            "As an additional cost to cast this spell, sacrifice "
            "a creature or artifact."
        )
        self.assertEqual(first, second)
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(("artifact", "creature"), first.permanent_types)


class FixedSacrificeAdditionalCostRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "sacrifice-cast-cost.sqlite3"
        build_fixture_database(
            [ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json"],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(
            self.db, self.zimone, self.mishra, players=players, seed=seed,
            priority_player="A", precombat_main=True, clear_passes=True, clear_logs=True,
        )

    @staticmethod
    def card(engine, owner: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    def stage_spell(self, session):
        engine = session.engine
        spell = self.card(engine, "A", "Diabolic Intent")
        engine.move_card(spell.object_id, "hand", log=False)
        program = engine.semantics.get(f"{spell.oracle_id}:spell:front")
        self.assertIsNotNone(program)
        self.assertEqual(sacrifice_cost("creature"), program.cost_schema)
        engine.state.players["A"].mana_pool.update({"B": 1, "C": 1})
        return spell

    @staticmethod
    def issue_priority(session) -> None:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority("A")
        engine._issue_priority("A")

    def test_offer_and_submission_share_effective_type_legality(self):
        session = self.session(601211)
        engine = session.engine
        spell = self.stage_spell(session)
        witness_ref = engine.create_token(
            "A",
            name="Effective Type Witness",
            characteristics={"type_line": "Token Artifact"},
        )[0]
        witness = engine._resolve_object(
            "A", witness_ref, zones={"battlefield"}
        )
        witness.annotations["until_end_of_turn"] = {
            "add_types": ["Creature"]
        }

        action = next(
            value
            for value in engine._priority_action_hints("A")["actions"]
            if value.get("card") == spell.ref
        )
        legal = action["cost_options"][0]["choice_schema"][
            "sacrifice_cards"
        ]["legal_refs"]
        self.assertIn(witness.ref, legal)

        witness.annotations.pop("until_end_of_turn")
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine._cast(
                "A",
                {"card": spell.ref, "sacrifice_cards": [witness.ref]},
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", spell.zone)
        self.assertEqual("battlefield", witness.zone)

    def test_fixed_sacrifice_cost_commits_and_replays(self):
        session = self.session(601212)
        engine = session.engine
        spell = self.stage_spell(session)
        creature = self.card(engine, "A", "Birds of Paradise")
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        self.issue_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "cast",
                "card": spell.ref,
                "sacrifice_cards": [creature.ref],
            },
        )
        self.assertEqual("graveyard", creature.zone)
        self.assertEqual("stack", spell.zone)
        cast_event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "stack.cast"
        )
        self.assertEqual(
            [creature.ref], cast_event.details["additional_cost_objects"]
        )
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "sacrifice-cast-cost-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_sacrifice_is_not_destruction_and_uses_owner_graveyard(self):
        session = self.session(601214, players=4)
        engine = session.engine
        spell = self.stage_spell(session)
        creature = self.card(engine, "C", "Birds of Paradise")
        opposing_creature = self.card(engine, "B", "Goblin Engineer")
        engine.move_card(
            opposing_creature.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        engine.move_card(
            creature.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        creature.temporary_keywords.append("Indestructible")
        self.assertIn(
            "indestructible",
            {
                str(keyword).casefold()
                for keyword in engine._effective_card_data(creature)[
                    "keywords"
                ]
            },
        )
        self.issue_priority(session)

        action = next(
            value
            for value in engine._priority_action_hints("A")["actions"]
            if value.get("card") == spell.ref
        )
        legal = action["cost_options"][0]["choice_schema"][
            "sacrifice_cards"
        ]["legal_refs"]
        self.assertIn(creature.ref, legal)
        self.assertNotIn(opposing_creature.ref, legal)

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "cast",
                "card": spell.ref,
                "sacrifice_cards": [creature.ref],
            },
        )
        self.assertEqual("C", creature.owner)
        self.assertEqual("graveyard", creature.zone)
        self.assertIn(
            creature.object_id,
            engine.state.players["C"].zones["graveyard"],
        )
        self.assertNotIn(
            creature.object_id,
            engine.state.players["A"].zones["graveyard"],
        )
        self.assertEqual("stack", spell.zone)

    def test_zone_replacement_suspends_cost_before_mutation_and_replays(self):
        session = self.session(601213, players=4)
        engine = session.engine
        spell = self.stage_spell(session)
        creature = self.card(engine, "A", "Birds of Paradise")
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        voidwalker = self.card(engine, "A", "Dauthi Voidwalker")
        engine.move_card(voidwalker.object_id, "battlefield", controller="B", log=False)
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="fixed sacrifice replacement ordering witness",
        )
        self.issue_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "cast",
                "card": spell.ref,
                "sacrifice_cards": [creature.ref],
            },
        )
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        # Suspending payment rolls back the attempted cast and replaces cards.
        creature = engine.state.cards[creature.object_id]
        spell = engine.state.cards[spell.object_id]
        self.assertEqual("battlefield", creature.zone)
        self.assertEqual("hand", spell.zone)
        self.assertFalse(engine.state.stack)
        self.assertEqual(1, engine.state.players["A"].mana_pool["B"])
        self.assertEqual(1, engine.state.players["A"].mana_pool["C"])

        projector = StateProjector(self.db, engine.state)
        projected = projector._decision("pilot:A")
        self.assertIsNotNone(projected)
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        assert projected is not None
        selected = projected["ctx"]["options"][0]["id"]

        continuation = deepcopy(engine.state.pending_decision.continuation)
        restored = ReplacementContinuation.from_dict(continuation)
        self.assertEqual("priority_action_cost", restored.resume_kind)
        self.assertEqual("zone.change", restored.batch.events[0].kind)
        tampered = deepcopy(continuation)
        tampered["replacement_batch"]["events"][0]["payload"][
            "destination"
        ] = "hand"
        with self.assertRaisesRegex(
            ReplacementEffectError,
            "continuation event",
        ):
            ReplacementContinuation.from_dict(tampered)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "sacrifice-replacement-record"
            session.save(record_dir)
            restarted = CommanderSession.load(self.db, record_dir)
            restarted_engine = restarted.engine
            restarted_projector = StateProjector(
                self.db, restarted_engine.state
            )
            restarted_packet = restarted_projector._decision("pilot:A")
            self.assertIsNotNone(restarted_packet)
            for seat in ("B", "C", "D"):
                self.assertIsNone(
                    restarted_projector._decision(f"pilot:{seat}")
                )
            restarted_selection = restarted_packet["ctx"]["options"][0]["id"]
            self.assertEqual(selected, restarted_selection)

            dispatched_destinations: list[tuple[str, str | None]] = []
            original_dispatch = restarted_engine._dispatch_zone_change_events

            def observe_dispatch(moved_card, *args, **kwargs):
                dispatched_destinations.append(
                    (moved_card.ref, kwargs.get("destination"))
                )
                return original_dispatch(moved_card, *args, **kwargs)

            with patch.object(
                restarted_engine,
                "_dispatch_zone_change_events",
                side_effect=observe_dispatch,
            ):
                result = restarted.act(
                    "pilot:A",
                    {"a": "choose", "replacement": restarted_selection},
                )
            self.assertTrue(result.ok, result.summary)
            current_creature = restarted_engine.state.cards[
                creature.object_id
            ]
            current_spell = restarted_engine.state.cards[spell.object_id]
            self.assertEqual("exile", current_creature.zone)
            self.assertEqual(1, current_creature.counters["void"])
            self.assertEqual("stack", current_spell.zone)
            self.assertIn(
                (current_creature.ref, "exile"),
                dispatched_destinations,
            )
            self.assertNotIn(
                (current_creature.ref, "graveyard"),
                dispatched_destinations,
            )
            expected_hash = authoritative_state_hash(restarted_engine.state)
            restarted.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])



class AnnouncedCreatureSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    members = (
        ("Eliminate the Competition", "26e549c0-a08b-475b-9138-6dde175cdf55", {"B": 1, "C": 4}),
        ("Immoral Bargain", "c82cc78b-ffd6-4f72-881d-85913830feb2", {"B": 1, "G": 1, "C": 1}),
    )

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "sacx.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "distinct-creature-damage-alternative-price-cards.json",
            "precons-wave2-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Sacrifice X", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def stage_sacx(self, name, mana):
        game = self.session(1200912)
        spell = self.add(game.engine, name, zone="hand")
        costs = [self.add(game.engine, "Grizzly Bears", ref=f"price-{i}") for i in range(2)]
        targets = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"victim-{seat}") for seat in "BC"]
        land = self.add(game.engine, "Generic Bound Plains", seat="D", ref="illegal-land")
        self.prepare(game, mana=dict(mana))
        self.checkpoint(game)
        self.priority(game, "A")
        for seat in "BCD":
            self.assertNotIn(spell.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == f"cast:{spell.ref}")
        command = {"action_id": action["id"], "x": 2, "pay": "auto",
                   "sacrifice_cards": [c.ref for c in costs], "targets": [c.ref for c in targets]}
        return game, command, costs, targets, land

    def test_sacx_normal_action(self):
        for name, _, mana in self.members:
            with self.subTest(name=name):
                game, cmd, costs, targets, _ = self.stage_sacx(name, mana)
                self.assertTrue(game.act("pilot:A", cmd).ok)
                for card in costs:
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                for card in targets:
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for card in targets:
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_sacx_rejection(self):
        for name, _, mana in self.members:
            game, cmd, costs, targets, land = self.stage_sacx(name, mana)
            before = authoritative_state_hash(game.state)
            for changes in ({"sacrifice_cards": [costs[0].ref] * 2}, {"x": 1},
                            {"sacrifice_cards": [costs[0].ref, targets[0].ref]},
                            {"targets": [targets[0].ref]}, {"targets": [targets[0].ref, land.ref]}):
                with self.subTest(name=name, changes=changes):
                    self.assertFalse(game.act("pilot:A", {**cmd, **changes}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_sacx_rollback_replay(self):
        for name, _, mana in self.members:
            with self.subTest(name=name):
                game, cmd, costs, targets, _ = self.stage_sacx(name, mana)
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**cmd, "sacrifice_cards": []}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(game.act("pilot:A", {**cmd, "x": 0, "sacrifice_cards": [], "targets": []}).ok)
                self.assertIsNone(self.resolve(game))
                for card in costs + targets:
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_sacx_withdrawal(self):
        for name, oracle_id, _ in self.members:
            with self.subTest(name=name):
                self.assert_requires_capability(oracle_id, "casting.additional_cost.announced_creature_sacrifice")

    def test_sacx_native_parity(self):
        from quorune.compiler.spell_additional_cost_templates import announced_x_additional_cost_template
        from quorune.native_rules import native

        prefix = "As an additional cost to cast this spell, sacrifice "
        for noun in ("X creatures", "X lands", "up to X creatures"):
            clause = prefix + noun + "."
            result = announced_x_additional_cost_template(clause)
            binding = native.announced_creature_sacrifice(clause)
            if noun == "X creatures":
                self.assertEqual(("sacrifice_cards", "x"), binding)
                self.assertEqual(binding, (result.specification.choice_field, result.specification.count_parameter))
            else:
                self.assertIsNone(binding)
                self.assertIsNone(result)

    def test_sacx_mutation(self):
        from dataclasses import replace
        from quorune.compiler.spell_additional_cost_templates import announced_x_additional_cost_template

        cost = announced_x_additional_cost_template("As an additional cost to cast this spell, sacrifice X creatures.").specification
        with self.assertRaises(AdditionalCostError):
            replace(cost, predicate=replace(cost.predicate, types_all=("artifact",)))


class DamageQualifiedSacrificeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "damage-qualified-sacrifice.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "distinct-creature-damage-alternative-price-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Damage-qualified sacrifice", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def _quote_greed(self, game, spell):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"] == f"cast:{spell.ref}"), None)

    def _ping(self, game, seat, source, recipient):
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "targets": [recipient], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def _pay(self, game, spell, creature):
        action = self._quote_greed(game, spell)
        self.assertIsNotNone(action)
        result = scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "sacrifice_cards": [creature.ref], "pay": "auto",
        })
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        cast = next(event for event in reversed(game.state.events) if event.code == "stack.cast")
        self.assertEqual([creature.ref], cast.details["additional_cost_objects"])

    def test_original_damage_price_and_both_results_require_complete_authority(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.casting_additional_costs import (
            DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY, DAMAGE_QUALIFIED_SACRIFICE_VERSION,
            FixedZoneChangeAdditionalCost, damage_qualified_sacrifice_predicate,
        )
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup("Treacherous Greed", fuzzy=False)
        bound, semantics = register_card(self.db, self.registry, original.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertEqual("capability_closed", bound["trust_basis"])
        program, = semantics.programs_for_oracle(original.oracle_id)
        cost, = program.cost_schema["additional_costs"]
        decoded = FixedZoneChangeAdditionalCost.from_descriptor(cost)
        self.assertEqual(DAMAGE_QUALIFIED_SACRIFICE_VERSION, decoded.schema_version)
        self.assertEqual(damage_qualified_sacrifice_predicate(), decoded.predicate)
        self.assertEqual(("sacrifice_one", "sacrifice_cards", 1), (decoded.operation, decoded.choice_field, decoded.count))
        self.assertIsNone(program.target_schema)
        self.assertEqual(["draw", "drain_each_opponent"], [effect["op"] for effect in program.effects])
        self.assertIn(DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY, program.capability_dependencies)
        for malformed in (
            {**cost, "count": 2},
            {**cost, "operation": "exile_one_from_battlefield", "choice_field": "exile_cards"},
            {**cost, "predicate": {**cost["predicate"], "types_all": ["artifact"]}},
            {**cost, "unblocked_attacker": False},
        ):
            with self.subTest(malformed=malformed), self.assertRaises(AdditionalCostError):
                FixedZoneChangeAdditionalCost.from_descriptor(malformed)
        remaining = tuple(cap for cap in program.capability_dependencies if cap != DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY)
        changed = replace(program, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        self.assertIn(
            f"capability:undeclared_runtime_dependency:{DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY}",
            bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")["blockers"],
        )
        for qualifier in ("was dealt damage this turn", "dealt combat damage this turn", "dealt damage last turn"):
            changed = replace(original, oracle_text=original.oracle_text.replace("dealt damage this turn", qualifier))
            self.assertNotEqual("exact", compile_oracle_card(
                changed, capability_registry=self.registry, capability_profile="commander_review",
            ).status)
        with patch("quorune.compiler.spell_additional_cost_nodes._damage_qualified_sacrifice_spell_cost", return_value=None):
            omitted, _ = register_card(self.db, self.registry, original.name)
            self.assertFalse(omitted["strict_capability_ready"], omitted)

    def test_actual_paid_price_checks_damage_source_and_keeps_a_departed_recipient(self):
        game = self.session(1200801)
        spell = self.add(game.engine, "Treacherous Greed", zone="hand")
        prevented = self.add(game.engine, "Cunning Sparkmage", ref="greed-prevented-source")
        dealer = self.add(game.engine, "Cunning Sparkmage", ref="greed-qualified-source")
        recipient = self.add(game.engine, "Grizzly Bears", ref="greed-damage-recipient")
        shielded = self.add(game.engine, "Grizzly Bears", seat="B", ref="greed-shielded")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        shielded.counters["shield"] = 1
        game.state.config.semantic_policy = "trusted_only"
        for card in (spell, prevented, dealer, bounce):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"U": 1})
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "B": 1, "C": 1})
        self.assertIsNone(self._quote_greed(game, spell))
        self._ping(game, "A", prevented, shielded.ref)
        self.assertEqual(0, game.state.cards[shielded.object_id].marked_damage)
        self.assertIsNone(self._quote_greed(game, spell))
        self._ping(game, "A", dealer, recipient.ref)
        action = self._quote_greed(game, spell)
        self.assertIsNotNone(action)
        before = authoritative_state_hash(game.state)
        for ineligible in (recipient, prevented, shielded):
            rejected = scenario.rejected_action_without_message(self, game.act, "pilot:A", {
                "action_id": action["id"], "sacrifice_cards": [ineligible.ref], "pay": "auto",
            })
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "B", bounce, [recipient.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[recipient.object_id].zone)
        before_hand = set(game.state.players["A"].zones["hand"])
        before_life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self._pay(game, spell, dealer)
        self.assertEqual(before_life, {seat: game.state.players[seat].life for seat in "ABCD"})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: before_life[seat] + (3 if seat == "A" else -3) for seat in "ABCD"},
                         {seat: game.state.players[seat].life for seat in "ABCD"})
        drawn = set(game.state.players["A"].zones["hand"]) - before_hand
        self.assertEqual(3, len(drawn))
        for seat in "BCD":
            packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertTrue(all(game.state.cards[oid].ref not in packet for oid in drawn))
        self.replay(game, load=True)

    def test_actual_source_reentry_drops_the_old_price_eligibility(self):
        game = self.session(1200802)
        spell = self.add(game.engine, "Treacherous Greed", zone="hand")
        source = self.add(game.engine, "Cunning Sparkmage", ref="greed-reentering-source")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        for card in (spell, source, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "B": 1, "C": 3, "U": 1, "R": 1})
        first = source.logical_object_id
        self._ping(game, "A", source, "B")
        self.assertIsNotNone(self._quote_greed(game, spell))
        self.cast(game, "A", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self._quote_greed(game, spell))
        self.cast(game, "A", game.state.cards[source.object_id])
        self.assertIsNone(self.resolve(game))
        reentered = game.state.cards[source.object_id]
        self.assertNotEqual(first, reentered.logical_object_id)
        self.assertIsNone(self._quote_greed(game, spell))
        self._ping(game, "A", reentered, "C")
        self.assertIsNotNone(self._quote_greed(game, spell))
        self.replay(game, load=True)

    def test_actual_new_controller_can_sacrifice_the_same_damage_source(self):
        game = self.session(1200803)
        spell = self.add(game.engine, "Treacherous Greed", zone="hand")
        source = self.add(game.engine, "Cunning Sparkmage", seat="B", ref="greed-transferred-source")
        control = self.add(game.engine, "Act of Treason", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        for card in (spell, source, control):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 1, "B": 1, "C": 3, "R": 1})
        incarnation = source.logical_object_id
        self._ping(game, "B", source, "D")
        self.assertIsNone(self._quote_greed(game, spell))
        self.cast(game, "A", control, [source.ref])
        self.assertIsNone(self.resolve(game))
        controlled = game.state.cards[source.object_id]
        self.assertEqual(("A", "B", incarnation), (controlled.controller, controlled.owner, controlled.logical_object_id))
        self._pay(game, spell, controlled)
        self.assertIn(source.object_id, game.state.players["B"].zones["graveyard"])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_verified_damage_sacrifice_withdrawal_preserves_the_distinct_damage_alternative(self):
        from quorune.rules.casting_additional_costs import DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from test_controller_creature_keyword_absence import register_card

        capability = DAMAGE_QUALIFIED_SACRIFICE_CAPABILITY
        raw = read_capability_registry_document(REGISTRY_PATH)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        next(row for row in raw["capabilities"] if row["id"] == capability).update(
            status="blocked", blockers=["Scoped damage-qualified sacrifice withdrawal"],
        )
        registry = build_verified_capability_registry(raw, declaration_source=declarations)
        closure = registry.closure((capability,), profile="commander_review")
        self.assertIn(f"status:{capability}:blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        rejected, _ = register_card(self.db, registry, "Treacherous Greed")
        self.assertFalse(rejected["strict_capability_ready"], rejected)
        retained, _ = register_card(self.db, registry, "Inferno Trap")
        self.assertTrue(retained["strict_capability_ready"], retained["blockers"])


class FixedSacrificeRiderTests(InheritedNativeFixture, unittest.TestCase):
    # CR 601.2h, 603.7, 701.23b, 702.27a. Pay one permanent before priority.
    # The search may fail, and Buyback changes only a resolving spell's destination.
    FIXTURE = {
        "schema_version": 1,
        "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": [
            {
                "oracle_id": "8df46910-ee13-416e-8282-dfe85a90e6d5",
                "name": "Renewal",
                "mana_cost": "{2}{G}",
                "type_line": "Sorcery",
                "oracle_text": (
                    "As an additional cost to cast this spell, sacrifice a land.\n"
                    "Search your library for a basic land card, put that card onto the battlefield, then "
                    "shuffle.\n"
                    "Draw a card at the beginning of the next turn's upkeep."
                ),
                "power": None,
                "toughness": None,
                "loyalty": None,
                "defense": None,
                "layout": "normal",
                "released_at": "1995-10-01",
                "colors": ["G"],
                "color_identity": ["G"],
                "keywords": [],
                "produced_mana": [],
                "legalities": {
                    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                    "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                    "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "legal", "paupercommander": "legal", "penny": "not_legal",
                    "pioneer": "not_legal", "predh": "legal", "premodern": "legal", "standard": "not_legal",
                    "standardbrawl": "not_legal", "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
                },
                "faces": [],
                "cmc": 3.0,
            },
            {
                "oracle_id": "b24063f7-157f-47c0-919a-33856d53b902",
                "name": "Worthy Cause",
                "mana_cost": "{W}",
                "type_line": "Instant",
                "oracle_text": (
                    "Buyback {2} (You may pay an additional {2} as you cast this spell. If you do, put this "
                    "card into your hand as it resolves.)\n"
                    "As an additional cost to cast this spell, sacrifice a creature.\n"
                    "You gain life equal to the sacrificed creature's toughness."
                ),
                "power": None,
                "toughness": None,
                "loyalty": None,
                "defense": None,
                "layout": "normal",
                "released_at": "1997-10-14",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": ["Buyback"],
                "produced_mana": [],
                "legalities": {
                    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                    "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                    "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                    "pioneer": "not_legal", "predh": "legal", "premodern": "legal", "standard": "not_legal",
                    "standardbrawl": "not_legal", "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
                },
                "faces": [],
                "cmc": 1.0,
            },
        ],
        "rulings": [
            {
                "oracle_id": "8df46910-ee13-416e-8282-dfe85a90e6d5",
                "published_at": "2004-10-04",
                "source": "wotc",
                "comment": (
                    "Because the \u201csearch\u201d requires you to find a card with certain characteristics, "
                    "you don\u2019t have to find the card if you don\u2019t want to."
                ),
            },
            {
                "oracle_id": "b24063f7-157f-47c0-919a-33856d53b902",
                "published_at": "2013-04-15",
                "source": "wotc",
                "comment": (
                    "Players can only respond once this spell has been cast and all its costs have been paid. "
                    "No one can try to destroy the creature you sacrificed to prevent you from casting this "
                    "spell."
                ),
            },
            {
                "oracle_id": "b24063f7-157f-47c0-919a-33856d53b902",
                "published_at": "2013-04-15",
                "source": "wotc",
                "comment": (
                    "You must sacrifice exactly one creature to cast this spell; you cannot cast it without "
                    "sacrificing a creature, and you cannot sacrifice additional creatures."
                ),
            },
        ],
    }

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        originals = folder / "sacrifice-riders.json"
        originals.write_text(json.dumps(cls.FIXTURE), encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        path = folder / "sacrifice-riders.sqlite3"
        build_fixture_database([
            originals,
            write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                      {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body", "Forest"}),
            write_fixture_card_subset(fixtures, folder, "public-history-query-cards.json",
                                      {"Plains", "Island", "Azorius Guildgate"}),
            write_fixture_card_subset(fixtures, folder, "committed-occurrence-history-cards.json", {"Counterspell"}),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Sacrifice and spell results")

    def test_original_prices_effects_and_sibling_spans_are_independently_closed(self):
        from quorune.cast_lifecycles import FixedCastLifecycleKind
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
        from quorune.semantic_runtime.cast_lifecycles import FixedCastLifecycleHandler
        from test_controller_creature_keyword_absence import register_card

        for name, kind, spell_index in (("Renewal", "land", 0), ("Worthy Cause", "creature", 1)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                first, last = ir.faces[0].nodes
                self.assertEqual(card.oracle_text, first.text + "\n" + last.text)
                for node in (first, last):
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                priced = ir.faces[0].nodes[spell_index]
                self.assertEqual(sacrifice_cost(kind), priced.cost)
                self.assertIn("casting.additional_cost.fixed_sacrifice", priced.capability_dependencies)
                self.assertIsNone(priced.target_schema)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                self.assertEqual("capability_closed", binding["trust_basis"])
                program, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve"]
                self.assertEqual(priced.cost, program.cost_schema)
                if kind == "land":
                    search, delayed = program.effects
                    self.assertEqual("search", search["op"])
                    self.assertEqual({"types": ["land"], "supertypes": ["basic"]}, search["selector"])
                    self.assertEqual("battlefield", search["destination"])
                    self.assertTrue(search["shuffle_after"])
                    self.assertIn("library.search.fixed_to_battlefield", first.capability_dependencies)
                    self.assertIn("trigger.delayed.fixed_next_turn_draw", last.capability_dependencies)
                    self.assertEqual("delayed_trigger", delayed["op"])
                    self.assertEqual("$turn_sequence", delayed["condition"]["next_turn_after_sequence"])
                else:
                    self.assertIn("casting.lifecycle.fixed_public", first.capability_dependencies)
                    spec = FixedCastLifecycleHandler().validate(first.handlers[0])
                    self.assertEqual((FixedCastLifecycleKind.BUYBACK, "{2}"), (spec.kind, spec.cost_text))
                    self.assertIn("quantity_expression.paid_sacrifice_creature_stat", last.capability_dependencies)
                    life, = program.effects
                    self.assertEqual(("life", "$controller"), (life["op"], life["player"]))
                    amount = ScalarEffectAmountSpec.from_dict(life["delta"])
                    self.assertEqual((ScalarAmountOrigin.PAID_SACRIFICE_CREATURE, "toughness"),
                                     (amount.origin, amount.characteristic))

    def test_unknown_costs_delays_and_extra_rows_stay_material(self):
        from dataclasses import replace

        for name, changes in (
            ("Renewal", (("sacrifice a land", "sacrifice a creature"),
                         ("next turn's upkeep", "next turn's second upkeep"),
                         ("Draw a card at the beginning of the next turn's upkeep.", "Draw a card."))),
            ("Worthy Cause", (("Buyback {2}", "Buyback {X}"),
                              ("sacrifice a creature", "sacrifice an artifact"),
                              ("sacrificed creature's toughness", "sacrificed creature's starting loyalty"))),
        ):
            record = self.db.lookup(name, fuzzy=False)
            texts = [record.oracle_text.replace(old, new, 1) for old, new in changes]
            for text in (*texts, record.oracle_text + "\nYou gain 1 life."):
                with self.subTest(name=name, text=text):
                    ir = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                             capability_profile="commander_review")
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

    def cast_with_price(self, game, spell, price, wrong_type, other, *, buyback=False):
        self.priority(game, "A")
        action = self.action(game, "A", spell)
        options = {op["id"]: op for op in action["cost_options"]}
        for option in options.values():
            selection = option["choice_schema"]["sacrifice_cards"]
            self.assertEqual(1, selection["count"])
            self.assertIn(price.ref, selection["legal_refs"])
            self.assertNotIn(wrong_type.ref, selection["legal_refs"])
        if buyback:
            self.assertEqual({"normal", "buyback"}, set(options))
            self.assertEqual(2, options["buyback"]["requirements"]["GENERIC"])
            self.assertEqual(1, options["buyback"]["requirements"]["W"])
        command = {"action_id": action["id"], "pay": "auto", "cost_option": "buyback" if buyback else "normal"}
        for cards in ([], [wrong_type.ref], [price.ref, other.ref]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "sacrifice_cards": cards})
        command["sacrifice_cards"] = [price.ref]
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        cast, = game.state.stack
        self.assertEqual(spell.object_id, cast.card_object_id)
        return cast

    def assert_replayed(self, game):
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        before = authoritative_state_hash(game.state)
        resumed = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(resumed.state))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private, json.dumps(resumed.packet(viewer, full=True)))
        return resumed

    def test_private_basic_search_can_fail_and_still_shuffles_then_draws_next_upkeep(self):
        for find in (False, True):
            with self.subTest(find=find):
                game = self.session(60370120 + find)
                spell = self.add(game.engine, "Renewal", zone="hand")
                price = self.add(game.engine, "Plains", ref="paid-land")
                price.tapped = True
                mana = [self.add(game.engine, "Forest", ref=f"mana-{i}") for i in range(3)]
                body = self.add(game.engine, "Generic Bound Body")
                basic = self.add(game.engine, "Island", zone="library", ref="find-basic")
                nonbasic = self.add(game.engine, "Azorius Guildgate", zone="library", ref="reject-gate")
                scenario.prepare_checkpoint(self, game, spell)
                self.cast_with_price(game, spell, price, body, mana[0])
                self.assertTrue(all(game.state.cards[c.object_id].tapped for c in mana))
                self.assertEqual("semantic.search", self.resolve(game).kind)
                self.assertFalse(game.state.delayed_triggers)
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
                self.assertTrue(schema["rules_may_fail_to_find"])
                self.assertIn(basic.ref, schema["legal_refs"])
                self.assertNotIn(nonbasic.ref, schema["legal_refs"])
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(viewer, full=True))
                    self.assertNotIn(basic.ref, packet)
                    self.assertNotIn(nonbasic.ref, packet)
                for actor, refs in (("pilot:B", [basic.ref]), ("pilot:A", [nonbasic.ref])):
                    assert_rejected_action_preserves_state_hash(self, game, actor, {
                        "action_id": "choose", "search_cards": refs,
                    })
                hand = set(game.state.players["A"].zones["hand"])
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                game = self.assert_replayed(game)
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "choose", "search_cards": [basic.ref] if find else [],
                })
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                found = game.state.cards[basic.object_id]
                self.assertEqual("battlefield" if find else "library", found.zone)
                if find:
                    self.assertFalse(found.tapped)
                self.assertEqual("library", game.state.cards[nonbasic.object_id].zone)
                scheduled, = [trigger for trigger in game.state.delayed_triggers if trigger.active]
                self.assertEqual("A", scheduled.controller)
                self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
                trigger, = game.state.stack
                self.assertEqual("A", trigger.controller)
                self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
                top = game.state.players["A"].zones["library"][-1]
                game = self.assert_replayed(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand | {top}, set(game.state.players["A"].zones["hand"]))
                self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(game.state.cards[top].ref, json.dumps(game.packet(viewer, full=True)))
                self.assert_replayed(game)

    def test_paid_toughness_survives_the_sacrifice_and_buyback_only_returns_a_resolving_spell(self):
        from quorune.scalar_effect_amount_model import PAID_SACRIFICE_STAT_CONTEXT, PaidCreatureStatSnapshot

        for index, (buyback, countered, destination) in enumerate((
            (False, False, "graveyard"), (True, False, "hand"), (True, True, "graveyard"),
        )):
            with self.subTest(buyback=buyback, countered=countered):
                game = self.session(60370130 + index)
                spell = self.add(game.engine, "Worthy Cause", zone="hand")
                price = self.add(game.engine, "Generic Bound Body", ref="creature-price")
                price.counters["+1/+1"] = 1
                original = price.logical_object_id
                other = self.add(game.engine, "Generic Bound Body", ref="other-creature")
                mana = [self.add(game.engine, "Plains", ref=f"white-{i}") for i in range(3)]
                if countered:
                    answer = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                    for i in range(2):
                        self.add(game.engine, "Island", seat="B", ref=f"blue-{i}")
                scenario.prepare_checkpoint(self, game, spell)
                cast = self.cast_with_price(game, spell, price, mana[0], other, buyback=buyback)
                self.assertEqual(PaidCreatureStatSnapshot(original, 3, 7).to_dict(),
                                 cast.context[PAID_SACRIFICE_STAT_CONTEXT])
                self.assertEqual(3 if buyback else 1, sum(game.state.cards[c.object_id].tapped for c in mana))
                if countered:
                    self.cast_for(game, "B", answer, [cast.ref])
                game = self.assert_replayed(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
                self.assertEqual(destination, game.state.cards[spell.object_id].zone)
                self.assertEqual([40 if countered else 47, 40, 40, 40], [game.state.players[s].life for s in "ABCD"])
                self.assert_replayed(game)


if __name__ == "__main__":
    unittest.main()
