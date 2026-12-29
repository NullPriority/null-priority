"""Focused tests for neutral once-per-turn controlled artifact departure token triggers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from fixture_db_support import build_fixture_card_database
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_usage import commit_trigger_usage, trigger_usage_available
from quorune.compiler.artifact_leave_turn_trigger_templates import (
    artifact_leave_turn_trigger_body,
    artifact_leave_turn_trigger_node,
    artifact_leave_turn_trigger_result,
    artifact_leave_turn_trigger_template,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import TurnHistory
from quorune.record import authoritative_state_hash, replay_record
from quorune.replacement.immutable import FrozenMap
from quorune.rules import artifact_leave_turn_trigger as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.util import stable_json
import scenario_protocol_fixture as scenario


EXACT_BODY = "create a 1/1 colorless Construct artifact creature token."
EXACT_FULL = (
    "Whenever one or more artifacts you control leave the battlefield during your turn, "
    f"{EXACT_BODY} This ability triggers only once each turn."
)

SYNTHETIC_FIXTURE_CARDS = (
    {
        "oracle_id": "fixture:departure-foundry",
        "name": "Constructed Departure Foundry",
        "mana_cost": "{B}{R}",
        "cmc": 2.0,
        "type_line": "Artifact",
        "oracle_text": EXACT_FULL,
        "colors": ["B", "R"],
        "color_identity": ["B", "R"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:plain-artifact",
        "name": "Constructed Relic",
        "mana_cost": "{0}",
        "cmc": 0.0,
        "type_line": "Artifact",
        "oracle_text": "",
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:plain-enchantment",
        "name": "Constructed Banner",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Enchantment",
        "oracle_text": "",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:private-secret-card",
        "name": "Constructed Cipher Scroll",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "",
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:token-doubler",
        "name": "Constructed Token Amplifier",
        "mana_cost": "{3}{W}",
        "cmc": 4.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "If an effect would create one or more tokens under your control, "
            "it creates twice that many of those tokens instead."
        ),
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
)


def _make_binding(**overrides) -> SimpleNamespace:
    defaults = {
        "event": SimpleNamespace(value=owner.EVENT),
        "active_zone": owner.ACTIVE_ZONE,
        "event_condition": owner.artifact_leave_turn_condition(),
        "public_state_condition": None,
        "body": EXACT_BODY,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:departure-foundry:trigger:front:n1",
        "oracle_id": "fixture:departure-foundry",
        "ability_id": "trigger:front:n1",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.EVENT,
        "event_condition": owner.artifact_leave_turn_condition(),
        "effects": (owner.default_construct_token_effect(),),
        "handlers": (),
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": owner.artifact_leave_turn_trigger_limit(),
        "destination": None,
        "coverage": list(owner.COVERAGE),
        "capability_dependencies": owner.DEPENDENCIES,
        "provenance": {"template_id": owner.TEMPLATE},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _register_departure_program(db, engine, source, registry) -> SemanticProgram:
    closure = registry.closure(owner.DEPENDENCIES, profile="commander_review")
    assert closure.trusted, closure.blockers
    record = db.by_oracle_id(source.oracle_id)
    oracle_hash = hashlib.sha256(record.oracle_text.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        stable_json(
            [
                {
                    "published_at": str(r.published_at),
                    "source": str(r.source),
                    "comment": str(r.comment),
                    "oracle_id": str(r.oracle_id),
                }
                for r in db.rulings(record)
            ]
        ).encode("utf-8")
    ).hexdigest()
    for existing in engine.semantics.programs_for_oracle(record.oracle_id):
        if (
            existing.event == owner.EVENT
            and existing.active_zone == owner.ACTIVE_ZONE
            and existing.provenance.get("template_id") == owner.TEMPLATE
        ):
            return existing
    program = SemanticProgram(
        key=f"fixture:{record.oracle_id}:trigger:front:n99",
        label="Artifact departure once-per-turn token trigger",
        oracle_id=record.oracle_id,
        ability_id="trigger:front:n99",
        active_zone=owner.ACTIVE_ZONE,
        event=owner.EVENT,
        event_condition=owner.artifact_leave_turn_condition(),
        effects=[owner.default_construct_token_effect()],
        trigger_limit=owner.artifact_leave_turn_trigger_limit(),
        coverage=list(owner.COVERAGE),
        trust_level="trusted",
        provenance={
            "compiler_version": "neutral-artifact-leave-fixture-v1",
            "authored_by": "test fixture",
            "face_id": "front",
            "review_status": "focused runtime fixture",
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "template_id": owner.TEMPLATE,
        },
        tests=["artifact departure once-per-turn runtime fixture"],
        capability_dependencies=list(owner.DEPENDENCIES),
        capability_closure=closure.to_dict(),
    )
    engine.semantics.put(program)
    assert engine.semantic_program_is_current_trusted(program)
    return program


class ArtifactLeaveTurnTriggerCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_exact_template_matches_construct_and_general_fixed_tokens(self) -> None:
        compiled = artifact_leave_turn_trigger_template(EXACT_FULL, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(owner.TEMPLATE, template_id)
        self.assertEqual((owner.default_construct_token_effect(),), effects)
        self.assertIsNone(target_schema)
        self.assertEqual(owner.CORE_MECHANICS, mechanics)

        upper = f"  {EXACT_FULL.upper()}  "
        upper_compiled = artifact_leave_turn_trigger_template(upper)
        self.assertIsNotNone(upper_compiled)
        self.assertEqual(owner.TEMPLATE, upper_compiled[0])
        self.assertEqual(compiled[1][0]["name"].casefold(), upper_compiled[1][0]["name"].casefold())
        self.assertEqual(
            {k: (v.casefold() if k == "type_line" else v) for k, v in compiled[1][0]["characteristics"].items()},
            {k: (v.casefold() if k == "type_line" else v) for k, v in upper_compiled[1][0]["characteristics"].items()},
        )
        self.assertEqual(compiled[2:], upper_compiled[2:])
        self.assertEqual(compiled, artifact_leave_turn_trigger_body(EXACT_BODY))

        general = (
            "Whenever one or more artifacts you control leave the battlefield during your turn, "
            "create two 2/2 black Zombie creature tokens. This ability triggers only once each turn."
        )
        gen_compiled = artifact_leave_turn_trigger_template(general)
        self.assertIsNotNone(gen_compiled)
        self.assertEqual(2, gen_compiled[1][0]["quantity"])
        self.assertEqual(["B"], gen_compiled[1][0]["characteristics"]["colors"])

        predefined = (
            "Whenever one or more artifacts you control leave the battlefield during your turn, "
            "create a Treasure token. This ability triggers only once each turn."
        )
        pred_compiled = artifact_leave_turn_trigger_template(predefined)
        self.assertIsNotNone(pred_compiled)
        self.assertEqual("Treasure Token", pred_compiled[1][0]["name"])
        self.assertEqual(
            (*owner.DEPENDENCIES, "mana.activated.fixed_output"),
            owner.artifact_leave_turn_node_capabilities(
                effects=pred_compiled[1],
                target_schema=None,
                trigger_limit=owner.artifact_leave_turn_trigger_limit(),
                event_condition=owner.artifact_leave_turn_condition(),
            ),
        )

    def test_gated_node_closes_on_existing_trusted_capabilities_across_profiles(self) -> None:
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                residuals: list = []
                closure = self.registry.closure(owner.DEPENDENCIES, profile=profile)
                self.assertTrue(closure.trusted, closure.blockers)
                self.assertEqual((), closure.blockers)
                node = artifact_leave_turn_trigger_node(
                    node_id="n1",
                    line=EXACT_FULL,
                    material_line=EXACT_FULL,
                    span=SourceSpan(start=0, end=len(EXACT_FULL), line=1),
                    capability_registry=self.registry,
                    capability_profile=profile,
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertTrue(node.exact, residuals)
                self.assertEqual((), node.residual_ids)
                self.assertEqual(owner.EVENT, node.event)
                self.assertEqual(owner.ACTIVE_ZONE, node.active_zone)
                self.assertEqual(owner.TEMPLATE, node.template_id)
                self.assertEqual(owner.COVERAGE, node.runtime_coverage)
                self.assertEqual(owner.artifact_leave_turn_trigger_limit(), node.trigger_limit)
                self.assertEqual(
                    FrozenMap(owner.artifact_leave_turn_condition()),
                    FrozenMap(node.event_condition),
                )
                self.assertEqual((owner.default_construct_token_effect(),), node.effects)
                self.assertEqual(sorted(owner.DEPENDENCIES), sorted(node.capability_dependencies))

    def test_result_adapter_accepts_only_exact_battlefield_condition_binding(self) -> None:
        result = artifact_leave_turn_trigger_result(_make_binding(), EXACT_BODY)
        self.assertIsNotNone(result)
        compiled, requires_current = result
        self.assertFalse(requires_current)
        self.assertEqual(owner.TEMPLATE, compiled[0])

        without_turn = {
            "all": [
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["artifact"]},
            ]
        }
        for bad_binding in (
            _make_binding(event=SimpleNamespace(value="artifact.graveyard")),
            _make_binding(active_zone="graveyard"),
            _make_binding(public_state_condition={"kind": "public_fact_at_least"}),
            _make_binding(event_condition=without_turn),
            _make_binding(event_condition="not-a-mapping"),
            _make_binding(body="create a Treasure token."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(artifact_leave_turn_trigger_result(bad_binding, EXACT_BODY))
        self.assertIsNone(artifact_leave_turn_trigger_result(None, EXACT_BODY))

    def test_nearby_wording_fails_closed_artifact_leave_turn_trigger(self) -> None:
        negatives = (
            "",
            "   ",
            EXACT_FULL.replace(" This ability triggers only once each turn.", ""),
            EXACT_FULL.replace("This ability triggers only once each turn.", "Do this only once each turn."),
            EXACT_FULL.replace(" during your turn", ""),
            EXACT_FULL.replace("during your turn", "during each turn"),
            EXACT_FULL.replace("during your turn", "during an opponent's turn"),
            EXACT_FULL.replace("one or more artifacts", "an artifact"),
            EXACT_FULL.replace("one or more artifacts", "one or more other artifacts"),
            EXACT_FULL.replace("one or more artifacts", "one or more nontoken artifacts"),
            EXACT_FULL.replace("artifacts you control", "creatures you control"),
            EXACT_FULL.replace("artifacts you control", "permanents you control"),
            EXACT_FULL.replace("artifacts you control", "artifacts an opponent controls"),
            EXACT_FULL.replace("leave the battlefield", "are put into a graveyard"),
            EXACT_FULL.replace("leave the battlefield", "are exiled"),
            EXACT_FULL.replace("leave the battlefield", "are returned to hand"),
            EXACT_FULL.replace("create a 1/1", "you may create a 1/1"),
            EXACT_FULL.replace("create a 1/1", "if you control a creature, create a 1/1"),
            EXACT_FULL.replace("create a 1/1", "create X 1/1"),
            EXACT_FULL.replace(
                EXACT_BODY,
                "create a 1/1 colorless Construct artifact creature token and draw a card.",
            ),
            EXACT_FULL.replace(
                EXACT_BODY,
                "create a token that's a copy of one of them.",
            ),
            EXACT_FULL.replace(
                EXACT_BODY,
                "create a 1/1 colorless Construct artifact creature token and a Treasure token.",
            ),
            f"{EXACT_FULL} You gain 1 life.",
            EXACT_FULL.replace(EXACT_BODY, f"{EXACT_BODY} Draw a card."),
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(artifact_leave_turn_trigger_template(text))
        self.assertIsNone(artifact_leave_turn_trigger_template(EXACT_FULL, source_is_permanent=False))
        self.assertIsNone(artifact_leave_turn_trigger_template(None))  # type: ignore[arg-type]
        self.assertIsNone(artifact_leave_turn_trigger_body(None))  # type: ignore[arg-type]

    def test_program_validation_and_event_predicate_fail_closed(self) -> None:
        valid = _make_program()
        self.assertTrue(owner.is_artifact_leave_turn_program(valid))
        self.assertTrue(owner.is_closed_artifact_leave_turn_program(valid))
        self.assertEqual(owner.DEPENDENCIES, owner.artifact_leave_turn_program_dependencies(valid))

        missing_cap = _make_program(
            capability_dependencies=tuple(
                dep for dep in owner.DEPENDENCIES if dep != "trigger.usage.departure_incarnation"
            )
        )
        self.assertFalse(owner.is_closed_artifact_leave_turn_program(missing_cap))

        schema_v1 = {"schema_version": 1, "kind": "once_per_turn"}
        without_turn = {
            "all": [
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["artifact"]},
            ]
        }
        for mutation in (
            {"event": "artifact.graveyard"},
            {"active_zone": "graveyard"},
            {"ability_id": "activate:front:n1"},
            {"event_condition": without_turn},
            {"event_condition": None},
            {"trigger_limit": schema_v1},
            {"trigger_limit": None},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"handlers": ({"handler_id": "extra"},)},
            {"destination": "hand"},
            {"coverage": ["current_ability_fragment_required"]},
            {"coverage": [*owner.COVERAGE, "intervening_condition"]},
            {"effects": (owner.default_construct_token_effect(), {"op": "draw", "count": 1})},
            {"effects": ({"op": "draw", "player": "$controller", "count": 1},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.artifact_leave_turn_program_dependencies(_make_program(**mutation))

        self.assertTrue(
            owner.matches_artifact_leave_turn_event(
                owner.EVENT,
                {"previous_controller": "A", "types": ["artifact"], "to": "exile"},
                source_controller="A",
                active_player="A",
            )
        )
        self.assertFalse(
            owner.matches_artifact_leave_turn_event(
                owner.EVENT,
                {"previous_controller": "A", "types": ["artifact"], "to": "graveyard"},
                source_controller="A",
                active_player="B",
            )
        )
        self.assertFalse(
            owner.matches_artifact_leave_turn_event(
                owner.EVENT,
                {"previous_controller": "B", "types": ["artifact"], "to": "graveyard"},
                source_controller="A",
                active_player="A",
            )
        )
        self.assertFalse(
            owner.matches_artifact_leave_turn_event(
                owner.EVENT,
                {"previous_controller": "A", "types": ["enchantment"], "to": "graveyard"},
                source_controller="A",
                active_player="A",
            )
        )


class ArtifactLeaveTurnTriggerNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads(
            (Path(__file__).resolve().parent / "fixtures" / "bound-effect-program-cards.json").read_text(
                encoding="utf-8"
            )
        )
        base["cards"] = [
            row
            for row in base["cards"]
            if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}
        ]
        base["rulings"] = []
        base_path = folder / "base.json"
        base_path.write_text(json.dumps(base), encoding="utf-8")
        custom_path = folder / "neutral-artifact-leave.json"
        custom_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source": "Synthetic neutral artifact departure trigger fixture",
                    "cards": list(SYNTHETIC_FIXTURE_CARDS),
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        cls.db = build_fixture_card_database(
            folder,
            "artifact-leave-turn-trigger.sqlite3",
            (base_path, custom_path),
        )
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Artifact departure trigger",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "db") and hasattr(cls.db, "close"):
            cls.db.close()
        cls.temporary.cleanup()

    def _construct_tokens(self, game, seat: str = "A") -> list:
        return [
            card
            for card in game.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == seat
            and card.is_token
            and card.printed_name == "Construct Token"
        ]

    def _pending_trigger_items(self, game) -> list:
        return [
            item
            for batch in game.state.pending_trigger_batches
            for item in batch.items
        ]

    def _resolve_pending(self, game) -> None:
        if game.state.pending_trigger_batches:
            begin_pending_trigger_batch(game.engine)
        if game.state.pending_decision is None and game.state.stack:
            game.engine._grant_priority(game.state.active_player)
        result = self.resolve(game)
        self.assertIsNone(result)

    def _setup_source(self, seed: int):
        game = self.session(seed)
        source = self.add(game.engine, "Constructed Departure Foundry", seat="A", ref="foundry-src")
        program = _register_departure_program(self.db, game.engine, source, self.registry)
        scenario.prepare_checkpoint(self, game, active="A", actor="A")
        return game, source, program

    def test_any_destination_triggers_once_per_turn_and_refreshes_next_turn(self) -> None:
        for destination in ("graveyard", "exile", "hand", "library"):
            with self.subTest(destination=destination):
                seed = 2026122920 + ("graveyard", "exile", "hand", "library").index(destination)
                game, source, _program = self._setup_source(seed)
                first = self.add(game.engine, "Constructed Relic", seat="A", ref=f"relic-{destination}-1")
                second = self.add(game.engine, "Constructed Relic", seat="A", ref=f"relic-{destination}-2")

                game.engine.move_card(first.object_id, destination, semantic_events=True, reason="test_leave")
                self.assertEqual(1, len(self._pending_trigger_items(game)))
                self._resolve_pending(game)
                tokens = self._construct_tokens(game, "A")
                self.assertEqual(1, len(tokens))
                token = tokens[0]
                token_data = game.engine._effective_card_data(token)
                self.assertEqual("Artifact Creature \u2014 Construct", token_data["type_line"])
                self.assertEqual([], list(token_data["colors"]))
                self.assertEqual("1", str(token_data["power"]))
                self.assertEqual("1", str(token_data["toughness"]))

                # Second artifact leaving in the same turn does not trigger again.
                game.engine.move_card(second.object_id, destination, semantic_events=True, reason="test_leave_2")
                self.assertEqual([], self._pending_trigger_items(game))
                self.assertEqual([], list(game.state.stack))
                self.assertEqual(1, len(self._construct_tokens(game, "A")))

                # Next turn refreshes the once-per-turn allowance.
                game.state.turn_sequence += 1
                game.state.turn_history = TurnHistory(turn_sequence=game.state.turn_sequence)
                third = self.add(game.engine, "Constructed Relic", seat="A", ref=f"relic-{destination}-3")
                game.engine.move_card(third.object_id, destination, semantic_events=True, reason="test_next_turn")
                self.assertEqual(1, len(self._pending_trigger_items(game)))
                self._resolve_pending(game)
                self.assertEqual(2, len(self._construct_tokens(game, "A")))
                self.assertFalse(
                    trigger_usage_available(
                        game.state.cards[source.object_id],
                        ability_id="trigger:front:n1",
                        turn_sequence=game.state.turn_sequence,
                    )
                )

    def test_simultaneous_batch_and_artifact_tokens_trigger_once(self) -> None:
        game, _source, _program = self._setup_source(2026122930)
        relic_a = self.add(game.engine, "Constructed Relic", seat="A", ref="batch-relic-a")
        relic_b = self.add(game.engine, "Constructed Relic", seat="A", ref="batch-relic-b")
        game.engine._move_cards_simultaneously(
            [(relic_a.object_id, "graveyard"), (relic_b.object_id, "exile")],
            reason="test_simultaneous_leave",
        )
        self.assertEqual(1, len(self._pending_trigger_items(game)))
        self._resolve_pending(game)
        self.assertEqual(1, len(self._construct_tokens(game, "A")))

        # Next turn, an artifact token leaving the battlefield also triggers.
        game.state.turn_sequence += 1
        game.state.turn_history = TurnHistory(turn_sequence=game.state.turn_sequence)
        created = game.engine.create_token(
            "A",
            name="Treasure Token",
            quantity=1,
            characteristics={
                "type_line": "Token Artifact \u2014 Treasure",
                "literal_token_name_version": 1,
                "colors": [],
            },
            reason="test_treasure",
        )
        token_obj_id = next(
            card.object_id
            for card in game.state.cards.values()
            if card.ref == created[0]
        )
        game.engine.move_card(token_obj_id, "graveyard", semantic_events=True, reason="test_token_leave")
        self.assertEqual(1, len(self._pending_trigger_items(game)))
        self._resolve_pending(game)
        self.assertEqual(2, len(self._construct_tokens(game, "A")))

    def test_turn_controller_and_type_filters_exclude_nonmatching_events(self) -> None:
        game, _source, _program = self._setup_source(2026122931)
        own_enchantment = self.add(game.engine, "Constructed Banner", seat="A", ref="own-ench")
        opp_artifact = self.add(game.engine, "Constructed Relic", seat="B", ref="opp-relic")
        own_artifact = self.add(game.engine, "Constructed Relic", seat="A", ref="own-relic")

        game.engine.move_card(own_enchantment.object_id, "graveyard", semantic_events=True, reason="non_artifact")
        game.engine.move_card(opp_artifact.object_id, "graveyard", semantic_events=True, reason="opp_artifact")
        self.assertEqual([], self._pending_trigger_items(game))
        self.assertEqual([], list(game.state.stack))
        self.assertEqual(0, len(self._construct_tokens(game, "A")))

        # Opponent B's turn: A's artifact leaving does not trigger A's ability.
        game.state.active_player = "B"
        game.engine.move_card(own_artifact.object_id, "exile", semantic_events=True, reason="opp_turn")
        self.assertEqual([], self._pending_trigger_items(game))
        self.assertEqual([], list(game.state.stack))
        self.assertEqual(0, len(self._construct_tokens(game, "A")))

    def test_self_departure_lki_spent_usage_control_change_and_blink_reset(self) -> None:
        # Unused source leaving simultaneously with another artifact triggers once via LKI.
        game, source, _program = self._setup_source(2026122932)
        other = self.add(game.engine, "Constructed Relic", seat="A", ref="simultaneous-other")
        game.engine._move_cards_simultaneously(
            [(source.object_id, "graveyard"), (other.object_id, "exile")],
            reason="test_self_and_other_leave",
        )
        self.assertEqual(1, len(self._pending_trigger_items(game)))
        self._resolve_pending(game)
        self.assertEqual(1, len(self._construct_tokens(game, "A")))

        # Already-used source leaving later in the same turn does not trigger again.
        game_used, source_used, _program_used = self._setup_source(2026122933)
        commit_trigger_usage(
            game_used.state.cards[source_used.object_id],
            ability_id="trigger:front:n1",
            turn_sequence=game_used.state.turn_sequence,
        )
        game_used.engine.move_card(source_used.object_id, "exile", semantic_events=True, reason="already_used_leave")
        self.assertEqual([], self._pending_trigger_items(game_used))
        self.assertEqual([], list(game_used.state.stack))
        self.assertEqual(0, len(self._construct_tokens(game_used, "A")))

        # Returning as a fresh incarnation (blink) resets once-per-turn quota.
        game_used.engine.move_card(source_used.object_id, "battlefield", controller="A", reason="test_blink_return")
        fresh_relic = self.add(game_used.engine, "Constructed Relic", seat="A", ref="after-blink-relic")
        game_used.engine.move_card(fresh_relic.object_id, "graveyard", semantic_events=True, reason="after_blink")
        self.assertEqual(1, len(self._pending_trigger_items(game_used)))
        self._resolve_pending(game_used)
        self.assertEqual(1, len(self._construct_tokens(game_used, "A")))

        # Control change mid-turn preserves spent usage on the same permanent incarnation.
        game_ctrl, source_ctrl, _program_ctrl = self._setup_source(2026122934)
        first = self.add(game_ctrl.engine, "Constructed Relic", seat="A", ref="pre-steal-relic")
        game_ctrl.engine.move_card(first.object_id, "graveyard", semantic_events=True, reason="pre_steal")
        self.assertEqual(1, len(self._pending_trigger_items(game_ctrl)))
        self._resolve_pending(game_ctrl)
        self.assertEqual(1, len(self._construct_tokens(game_ctrl, "A")))
        game_ctrl.state.cards[source_ctrl.object_id].controller = "B"
        game_ctrl.state.active_player = "B"
        second = self.add(game_ctrl.engine, "Constructed Relic", seat="B", ref="post-steal-relic")
        game_ctrl.engine.move_card(second.object_id, "graveyard", semantic_events=True, reason="post_steal")
        self.assertEqual([], self._pending_trigger_items(game_ctrl))
        self.assertEqual([], list(game_ctrl.state.stack))
        self.assertEqual(0, len(self._construct_tokens(game_ctrl, "B")))

    def test_token_replacement_privacy_rollback_and_replay(self) -> None:
        game, source, _program = self._setup_source(2026122935)
        self.add(game.engine, "Constructed Token Amplifier", seat="A", ref="token-amp")
        secret_hand = self.add(
            game.engine,
            "Constructed Cipher Scroll",
            seat="A",
            zone="hand",
            ref="secret-cipher-card",
        )
        self.assertEqual("hand", secret_hand.zone)

        # Wrong-seat command is rejected without changing authoritative_state_hash.
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "targets": [source.ref]}).ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Rollback: failed transaction restores exact state hash and leaves quota unspent.
        relic = self.add(game.engine, "Constructed Relic", seat="A", ref="rollback-relic")
        rollback_hash = authoritative_state_hash(game.state)
        original_create = game.engine.create_token

        def _failing_create(*args, **kwargs):
            raise RuntimeError("injected token failure")

        game.engine.create_token = _failing_create  # type: ignore[assignment]
        try:
            with self.assertRaises(RuntimeError):
                with game.engine.transaction():
                    game.engine.move_card(relic.object_id, "graveyard", semantic_events=True, reason="rollback_test")
                    self._resolve_pending(game)
        finally:
            game.engine.create_token = original_create  # type: ignore[assignment]
        self.assertEqual(rollback_hash, authoritative_state_hash(game.state))
        self.assertTrue(
            trigger_usage_available(
                game.state.cards[source.object_id],
                ability_id="trigger:front:n1",
                turn_sequence=game.state.turn_sequence,
            )
        )

        # Now commit normally: token replacement doubles 1 -> 2 Construct tokens.
        game.engine.move_card(relic.object_id, "graveyard", semantic_events=True, reason="doubled_leave")
        self.assertEqual(1, len(self._pending_trigger_items(game)))
        self._resolve_pending(game)
        self.assertEqual(2, len(self._construct_tokens(game, "A")))

        # Privacy: opponent packets never leak controller A's hidden hand card name.
        for seat in ("B", "C", "D"):
            packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertNotIn("Constructed Cipher Scroll", packet_text)

        # Save + load preserves exact authoritative_state_hash.
        save_path = Path(self.temporary.name) / "artifact-leave-state"
        game.save(save_path)
        manifest = json.loads((save_path / "manifest.json").read_bytes())
        self.assertEqual(3, manifest["schema_version"])
        self.assertTrue(manifest["runtime_trust"])
        expected_hash = authoritative_state_hash(game.state)
        restored = CommanderSession.load(self.db, save_path)
        self.assertEqual(expected_hash, authoritative_state_hash(restored.state))
        self.assertEqual(2, len(self._construct_tokens(restored, "A")))

        # Real legal-action session verifies Game Record v3 command_replay end-to-end.
        replay_game = self.session(2026122936)
        relic_hand = self.add(replay_game.engine, "Constructed Relic", seat="A", zone="hand", ref="relic-hand")
        scenario.prepare_checkpoint(self, replay_game, active="A", actor="A")
        self.cast(replay_game, "A", relic_hand)
        self.assertIsNone(self.resolve(replay_game))
        replay_path = Path(self.temporary.name) / "artifact-leave-replay"
        replay_game.save(replay_path)
        replay_manifest = json.loads((replay_path / "manifest.json").read_bytes())
        replay_result = replay_record(replay_path, self.db, verify=True)
        self.assertEqual(3, replay_manifest["schema_version"])
        self.assertTrue(replay_manifest["runtime_trust"])
        self.assertTrue(replay_result["ok"], replay_result)
        self.assertEqual("command_replay", replay_result["mode"])
        self.assertEqual(authoritative_state_hash(replay_game.state), replay_result["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
