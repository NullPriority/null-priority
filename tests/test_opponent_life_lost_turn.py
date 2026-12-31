"""Focused tests for neutral controller end-step per-opponent actual turn life loss."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import minimal_card_record
from fixture_db_support import build_fixture_card_database
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.class_context_nodes import (
    CLASS_LEVEL_SCOPE_TEMPLATE_ID,
    apply_class_context,
    parse_class_context,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.opponent_life_lost_turn_templates import (
    opponent_life_lost_turn_body,
    opponent_life_lost_turn_result,
    opponent_life_lost_turn_template,
)
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.life_state import LifeChange, pay_life_cost
from quorune.model import TurnHistory
from quorune.oracle_ir import compile_oracle_card
from quorune.per_player_query_life_model import (
    OPPONENT_ACTUAL_TURN_LOSS_VERSION,
    PerPlayerQueryLifeLossSpec,
    PlayerLifeLossRelation,
    TurnLifeLossHistory,
)
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.record import authoritative_state_hash, replay_record
from quorune.replacement.immutable import FrozenMap
from quorune.rules import opponent_life_lost_turn as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
import scenario_protocol_fixture as scenario


EXACT_BODY = (
    "Each opponent loses life equal to the life they lost this turn."
)
EXACT_BODY_WITH_REMINDER = (
    "Each opponent loses life equal to the life they lost this turn. "
    "(Damage causes loss of life.)"
)
EXACT_FULL = f"At the beginning of your end step, {EXACT_BODY[0].lower()}{EXACT_BODY[1:]}"
EXACT_FULL_WITH_REMINDER = (
    f"At the beginning of your end step, "
    f"{EXACT_BODY_WITH_REMINDER[0].lower()}{EXACT_BODY_WITH_REMINDER[1:]}"
)

CLASS_ORACLE_TEXT = (
    "(Gain the next level as a sorcery to add its ability.)\n"
    "At the beginning of your end step, if a creature died this turn, each opponent loses 1 life.\n"
    "{1}{B}: Level 2\n"
    "When this Class becomes level 2, look at the top three cards of your library. "
    "Put one of them into your hand and the rest into your graveyard.\n"
    "{6}{B}: Level 3\n"
    f"{EXACT_FULL_WITH_REMINDER}"
)

MULTIPLIER_ORACLE_TEXT = (
    "If an opponent would lose life during your turn, they lose twice that much life instead."
)

SYNTHETIC_FIXTURE_CARDS = (
    {
        "oracle_id": "fixture:loss-class",
        "name": "Constructed Loss Class",
        "mana_cost": "{B}",
        "cmc": 1.0,
        "type_line": "Enchantment \u2014 Class",
        "oracle_text": CLASS_ORACLE_TEXT,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "class",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:loss-multiplier",
        "name": "Constructed Loss Multiplier",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": "Enchantment",
        "oracle_text": MULTIPLIER_ORACLE_TEXT,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:basic-swamp",
        "name": "Constructed Swamp",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land \u2014 Swamp",
        "oracle_text": "({T}: Add {B}.)",
        "colors": [],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "normal",
        "power": None,
        "toughness": None,
        "produced_mana": ["B"],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:basic-burn",
        "name": "Constructed Burn",
        "mana_cost": "{R}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "Constructed Burn deals 3 damage to any target.",
        "colors": ["R"],
        "color_identity": ["R"],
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
        "event": SimpleNamespace(value="step.begin"),
        "active_zone": "battlefield",
        "variant": "your end step",
        "event_condition": dict(owner.CONTROLLER_END_STEP_CONDITION),
        "public_state_condition": None,
        "body": EXACT_BODY_WITH_REMINDER,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:loss-class:trigger:front:n6",
        "oracle_id": "fixture:loss-class",
        "ability_id": "trigger:front:n6",
        "active_zone": "battlefield",
        "event": "step.begin",
        "event_condition": dict(owner.CONTROLLER_END_STEP_CONDITION),
        "effects": (owner.opponent_life_lost_turn_effect(),),
        "handlers": (),
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "coverage": (),
        "capability_dependencies": owner.DEPENDENCIES,
        "provenance": {"template_id": owner.TEMPLATE},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class OpponentLifeLostTurnCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_exact_template_matches_with_and_without_reminder_and_pronouns(self) -> None:
        expected_spec = PerPlayerQueryLifeLossSpec(
            TurnLifeLossHistory.ACTUAL_CURRENT_TURN_LOSS,
            PlayerLifeLossRelation.OPPONENTS,
            schema_version=OPPONENT_ACTUAL_TURN_LOSS_VERSION,
        )
        expected_effect = {
            "op": "lose_life_each_opponent",
            "amount": expected_spec.to_dict(),
        }
        variants = (
            EXACT_FULL,
            EXACT_FULL_WITH_REMINDER,
            EXACT_FULL.replace("they lost", "that player lost"),
            EXACT_FULL_WITH_REMINDER.replace("they lost", "that player lost"),
            f"  {EXACT_FULL_WITH_REMINDER.upper()}  ",
        )
        for text in variants:
            with self.subTest(text=text):
                compiled = opponent_life_lost_turn_template(text, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(owner.TEMPLATE, template_id)
                self.assertEqual((expected_effect,), effects)
                self.assertIsNone(target_schema)
                self.assertEqual(owner.CORE_MECHANICS, mechanics)

        body_compiled = opponent_life_lost_turn_body(EXACT_BODY_WITH_REMINDER)
        self.assertIsNotNone(body_compiled)
        self.assertEqual(opponent_life_lost_turn_body(EXACT_BODY), body_compiled)

    def test_result_adapter_accepts_only_unconditional_controller_end_step_binding(self) -> None:
        binding = _make_binding()
        result = opponent_life_lost_turn_result(binding, EXACT_BODY_WITH_REMINDER)
        self.assertIsNotNone(result)
        compiled, requires_current = result
        self.assertFalse(requires_current)
        self.assertEqual(owner.TEMPLATE, compiled[0])

        each_end_step = {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}
        for bad_binding in (
            _make_binding(variant="each end step", event_condition=each_end_step),
            _make_binding(variant="the end step", event_condition=each_end_step),
            _make_binding(active_zone="graveyard"),
            _make_binding(event=SimpleNamespace(value="step.end")),
            _make_binding(public_state_condition={"kind": "public_fact_at_least"}),
            _make_binding(event_condition=each_end_step),
            _make_binding(event_condition="not-a-mapping"),
            _make_binding(body=EXACT_BODY),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(
                    opponent_life_lost_turn_result(bad_binding, EXACT_BODY_WITH_REMINDER)
                )
        self.assertIsNone(opponent_life_lost_turn_result(None, EXACT_BODY_WITH_REMINDER))

    def test_nearby_wording_fails_closed_opponent_life_lost_turn(self) -> None:
        negatives = (
            "",
            "   ",
            EXACT_FULL.replace("your end step", "each end step"),
            EXACT_FULL.replace("your end step", "the end step"),
            EXACT_FULL.replace("your end step", "your upkeep"),
            EXACT_FULL.replace("your end step", "your draw step"),
            EXACT_FULL.replace("this turn", "last turn"),
            EXACT_FULL.replace("this turn", "next turn"),
            EXACT_FULL.replace("each opponent", "each player"),
            EXACT_FULL.replace("each opponent", "target opponent"),
            EXACT_FULL.replace("each opponent loses", "you lose"),
            EXACT_FULL.replace("they lost", "you lost"),
            EXACT_FULL.replace("they lost", "all players lost"),
            EXACT_FULL.replace("each opponent loses", "each opponent may lose"),
            EXACT_FULL.replace(
                "each opponent loses",
                "if a creature died this turn, each opponent loses",
            ),
            EXACT_FULL.replace("equal to the life", "equal to twice the life"),
            EXACT_FULL.replace("equal to the life", "equal to half the life"),
            EXACT_FULL.replace("this turn.", "this turn, rounded up."),
            EXACT_FULL.replace("this turn.", "this turn plus 1."),
            f"{EXACT_FULL} You draw a card.",
            f"{EXACT_FULL} (It works.)",
            f"{EXACT_FULL_WITH_REMINDER} You gain 1 life.",
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(opponent_life_lost_turn_template(text))
        self.assertIsNone(opponent_life_lost_turn_template(EXACT_FULL, source_is_permanent=False))
        self.assertIsNone(opponent_life_lost_turn_template(None))  # type: ignore[arg-type]
        self.assertIsNone(opponent_life_lost_turn_body(None))  # type: ignore[arg-type]

    def test_reuses_existing_trusted_capabilities_and_validates_program_closure(self) -> None:
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = self.registry.closure(owner.DEPENDENCIES, profile=profile)
            self.assertTrue(closure.trusted, (profile, closure.blockers))
            self.assertEqual((), closure.blockers, profile)

        caps = owner.opponent_life_lost_turn_node_capabilities(
            effects=(owner.opponent_life_lost_turn_effect(),),
            target_schema=None,
            mechanic_ids=owner.CORE_MECHANICS,
        )
        self.assertEqual(owner.DEPENDENCIES, caps)
        self.assertEqual(
            (),
            owner.opponent_life_lost_turn_node_capabilities(
                effects=(owner.opponent_life_lost_turn_effect(),),
                target_schema={"count": 1},
            ),
        )
        self.assertEqual(
            (),
            owner.opponent_life_lost_turn_node_capabilities(
                effects=(owner.opponent_life_lost_turn_effect(),),
                target_schema=None,
                cost_schema={"tap": True},
            ),
        )

        valid = _make_program()
        self.assertTrue(owner.is_your_end_step_opponent_turn_life_loss_program(valid))
        self.assertTrue(owner.is_closed_opponent_life_lost_turn_program(valid))
        self.assertEqual(
            owner.DEPENDENCIES,
            owner.your_end_step_opponent_turn_life_loss_program_dependencies(valid),
        )

        missing_cap = _make_program(
            capability_dependencies=tuple(
                dep
                for dep in owner.DEPENDENCIES
                if dep != owner.OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY
            )
        )
        self.assertFalse(owner.is_closed_opponent_life_lost_turn_program(missing_cap))

        each_end_step = {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}
        for mutation in (
            {"event": "step.end"},
            {"active_zone": "graveyard"},
            {"ability_id": "spell:front:n6"},
            {"event_condition": each_end_step},
            {"event_condition": None},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"discard": 1}},
            {"handlers": ({"handler_id": "extra"},)},
            {"trigger_limit": 1},
            {"destination": "hand"},
            {"coverage": ("intervening_condition",)},
            {"coverage": ("one_or_more_event_batch",)},
            {"effects": (owner.opponent_life_lost_turn_effect(), {"op": "draw", "count": 1})},
            {"effects": ({"op": "lose_life", "scope": "all_active_players", "amount": owner.opponent_life_lost_turn_spec().to_dict()},)},
            {"effects": ({"op": "lose_life_each_opponent", "amount": 3},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.your_end_step_opponent_turn_life_loss_program_dependencies(
                        _make_program(**mutation)
                    )

    def test_class_context_scopes_line_six_to_level_three(self) -> None:
        record = minimal_card_record(
            oracle_id="fixture:loss-class",
            name="Constructed Loss Class",
            mana_cost="{B}",
            mana_value=1.0,
            type_line="Enchantment \u2014 Class",
            oracle_text=CLASS_ORACLE_TEXT,
            colors=("B",),
            color_identity=("B",),
            layout="class",
        )
        compiled = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        lines = CLASS_ORACLE_TEXT.splitlines()
        rows = [
            (line, "" if index == 1 else line, SourceSpan(start=0, end=len(line), line=index))
            for index, line in enumerate(lines, 1)
        ]
        context = parse_class_context(
            layout="class",
            type_line=record.type_line,
            material_rows=rows,
        )
        self.assertIsNotNone(context)
        self.assertEqual((2, 3), tuple(level.level for level in context.levels))
        self.assertIn(6, context.levels[1].member_lines)
        self.assertNotIn(6, context.levels[0].member_lines)

        nodes = list(compiled.faces[0].nodes)
        line6_index = next(i for i, node in enumerate(nodes) if node.span.line == 6)
        raw_node = nodes[line6_index]
        self.assertEqual(owner.EVENT, raw_node.event)
        self.assertEqual(owner.CONTROLLER_END_STEP_CONDITION, FrozenMap(raw_node.event_condition))

        template_id, effects, target_schema, mechanics = opponent_life_lost_turn_template(
            raw_node.text,
            source_is_permanent=True,
        )
        from dataclasses import replace

        patched_line6 = replace(
            raw_node,
            exact=True,
            template_id=template_id,
            effects=effects,
            target_schema=target_schema,
            mechanics=mechanics,
            capability_dependencies=owner.DEPENDENCIES,
            residual_ids=(),
        )
        residuals = []
        scoped = apply_class_context(
            context=context,
            oracle_id=record.oracle_id,
            face_id="front",
            material_rows=rows,
            printed_keywords=(),
            nodes=[
                node
                for node in nodes
                if node.span.line != 6
                and node.template_id
                not in {
                    "class-lifecycle-reminder-v1",
                    "class-level-activation-v1",
                    CLASS_LEVEL_SCOPE_TEMPLATE_ID,
                }
            ]
            + [patched_line6],
            residuals=residuals,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        level_scopes = [
            node for node in scoped if node.template_id == CLASS_LEVEL_SCOPE_TEMPLATE_ID
        ]
        self.assertEqual(2, len(level_scopes))
        level2_scope = level_scopes[0].handlers[0]["fragment"]["value"]
        level3_scope = level_scopes[1].handlers[0]["fragment"]["value"]
        self.assertEqual(2, level2_scope["applicability"]["minimum"])
        self.assertEqual(3, level3_scope["applicability"]["minimum"])
        self.assertEqual((), tuple(k for k in level2_scope["child_semantic_keys"] if "n6" in k))
        self.assertTrue(
            any("n6" in k for k in level3_scope["child_semantic_keys"]),
            level3_scope,
        )


class OpponentLifeLostTurnNativeTests(InheritedNativeFixture, unittest.TestCase):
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
        custom_path = folder / "neutral-opponent-loss.json"
        custom_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source": "Synthetic neutral opponent turn life-loss fixture",
                    "cards": list(SYNTHETIC_FIXTURE_CARDS),
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        cls.db = build_fixture_card_database(
            folder,
            "opponent-life-lost-turn.sqlite3",
            (base_path, custom_path),
        )
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Opponent turn life loss",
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

    def _deal_damage(self, game, *, source_ref: str, controller: str, recipient: str, amount: int) -> None:
        proposal = damage_proposal(
            game.engine,
            proposal_id=f"test.dmg:{game.state.revision}:{game.state.event_sequence}:{recipient}:{amount}",
            actor=controller,
            source_ref=source_ref,
            target=recipient,
            amount=amount,
            combat=False,
            reason="test_damage",
        )
        resolve_damage_batch(game.engine, (proposal,))

    def _save_and_verify_load(self, game, case: str):
        path = Path(self.temporary.name) / f"opponent-loss-{case}"
        game.save(path)
        manifest = json.loads((path / "manifest.json").read_bytes())
        self.assertEqual(3, manifest["schema_version"])
        self.assertTrue(manifest["runtime_trust"])
        expected = authoritative_state_hash(game.state)
        restored = CommanderSession.load(self.db, path)
        self.assertEqual(expected, authoritative_state_hash(restored.state))
        return restored

    def test_multiplayer_per_opponent_damage_and_pay_life_and_gain_isolation(self) -> None:
        game = self.session(2026122901)
        source = self.add(game.engine, "Constructed Loss Class", seat="A", ref="class-src")
        self.assertIsNone(source.class_level)

        # Controller A loses 4 (2 damage + 2 paid life).
        self._deal_damage(game, source_ref=source.ref, controller="A", recipient="A", amount=2)
        pay_life_cost(game.engine, "A", 2, source_ref=source.ref)
        # Opponent B loses 5 (3 damage + 2 paid life), then gains 3 (gain does NOT erase prior loss).
        self._deal_damage(game, source_ref=source.ref, controller="A", recipient="B", amount=3)
        pay_life_cost(game.engine, "B", 2, source_ref=source.ref)
        from quorune.life_state import commit_life_changes, plan_life_changes

        commit_life_changes(game.engine, plan_life_changes(game.engine, (LifeChange("B", 3),)))
        # Opponent C loses 0.
        # Opponent D loses 2 (damage).
        self._deal_damage(game, source_ref=source.ref, controller="A", recipient="D", amount=2)

        self.assertEqual(
            {"A": 4, "B": 5, "D": 2},
            owner.life_lost_this_turn_by_player(game.state),
        )
        self.assertEqual(
            (36, 38, 40, 38),
            tuple(game.state.players[s].life for s in "ABCD"),
        )

        # Level 3 trigger applies simultaneously: B loses 5, C loses 0, D loses 2, A loses 0.
        result = owner.apply_opponent_life_lost_turn(
            game.engine,
            actor="A",
            source_ref=source.ref,
        )
        self.assertEqual(7, result.total_loss)
        self.assertEqual(("B", "D"), tuple(sorted(result.changed_players)))
        self.assertEqual(
            (36, 33, 40, 36),
            tuple(game.state.players[s].life for s in "ABCD"),
        )

        # Rejected wrong-seat action leaves authoritative_state_hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(
            game.act("pilot:C", {"action_id": "choose", "targets": ["B"]}).ok
        )
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Save + load preserves exact authoritative_state_hash and totals.
        restored = self._save_and_verify_load(game, "multiplayer")
        self.assertEqual(
            (36, 33, 40, 36),
            tuple(restored.state.players[s].life for s in "ABCD"),
        )

        # Advancing to next turn resets current-turn life loss to zero.
        restored.state.turn_sequence += 1
        restored.state.turn_history = TurnHistory(turn_sequence=restored.state.turn_sequence)
        self.assertEqual({}, owner.life_lost_this_turn_by_player(restored.state))
        empty = owner.apply_opponent_life_lost_turn(
            restored.engine,
            actor="A",
            source_ref=source.ref,
        )
        self.assertEqual((), empty.transitions)
        self.assertEqual(0, empty.total_loss)
        self.assertEqual(
            (36, 33, 40, 36),
            tuple(restored.state.players[s].life for s in "ABCD"),
        )

    def test_loss_multiplier_replacement_preserved_and_class_level_activations_replay(self) -> None:
        game = self.session(2026122902)
        source = self.add(game.engine, "Constructed Loss Class", seat="A", zone="hand", ref="class-hand")
        multiplier = self.add(
            game.engine,
            "Constructed Loss Multiplier",
            seat="A",
            zone="hand",
            ref="mult-hand",
        )
        for index in range(14):
            self.add(game.engine, "Constructed Swamp", seat="A", ref=f"swamp-{index}")
        scenario.prepare_checkpoint(self, game, active="A", actor="A")

        # Cast both permanents via legal actions.
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", multiplier)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(game.state.cards[source.object_id].class_level)

        def _action_ids() -> set[str]:
            decision = game.packet("pilot:A", full=True)["decision"]
            if decision is None:
                return set()
            return {row["id"] for row in decision["ctx"]["legal"]["actions"]}

        # Activate Class Level 2 and Level 3 via real legal actions.
        class_card = game.state.cards[source.object_id]
        abilities = {
            int(ability.effect_text.rsplit(" ", 1)[1]): ability
            for ability in game.engine._activated_abilities(class_card)
            if ability.effect_text.startswith("Level ")
        }
        level_2 = f"activate:{class_card.ref}:{abilities[2].ability_id}"
        level_3 = f"activate:{class_card.ref}:{abilities[3].ability_id}"
        legal_ids = _action_ids()
        self.assertIn(level_2, legal_ids)
        self.assertNotIn(level_3, legal_ids)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": level_2, "pay": "auto"})
        pending = self.resolve(game)
        self.assertEqual(2, class_card.class_level)
        if pending is not None:
            ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
            cards = ctx["objects"]
            picked = cards[0]["id"] if isinstance(cards[0], dict) else cards[0]
            scenario.accepted_action(
                self, game.act, "pilot:A", {"action_id": "choose", "cards": [picked]}
            )
            self.assertIsNone(self.resolve(game))

        legal_ids = _action_ids()
        self.assertNotIn(level_2, legal_ids)
        self.assertIn(level_3, legal_ids)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": level_3, "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, class_card.class_level)

        # Replay(load=True) verifies the full command log up to Level 3 + multiplier on battlefield.
        path = Path(self.temporary.name) / "class-level-activations"
        game.save(path)
        manifest = json.loads((path / "manifest.json").read_bytes())
        result = replay_record(path, self.db, verify=True)
        self.assertEqual(3, manifest["schema_version"])
        self.assertTrue(manifest["runtime_trust"])
        self.assertTrue(result["ok"], result)
        self.assertEqual("command_replay", result["mode"])
        expected = authoritative_state_hash(game.state)
        self.assertEqual(expected, result["final_state_hash"])
        restored = CommanderSession.load(self.db, path)
        self.assertEqual(expected, authoritative_state_hash(restored.state))

        # Now B loses 2 by paying life (multiplied to 4 during A's turn by Constructed Loss Multiplier!),
        # so turn_history records 4 actual life lost by B.
        pay_life_cost(restored.engine, "B", 2, source_ref=class_card.ref)
        self.assertEqual(36, restored.state.players["B"].life)
        self.assertEqual({"B": 4}, owner.life_lost_this_turn_by_player(restored.state))

        # Resolving per-opponent turn life loss applies the multiplier again: B loses 4 * 2 = 8!
        outcome = owner.apply_opponent_life_lost_turn(
            restored.engine,
            actor="A",
            source_ref=class_card.ref,
        )
        self.assertEqual(8, outcome.total_loss)
        self.assertEqual(28, restored.state.players["B"].life)
        self.assertEqual(40, restored.state.players["C"].life)
        self.assertEqual(40, restored.state.players["D"].life)
        self.assertEqual(40, restored.state.players["A"].life)

    def test_corrupt_history_and_inactive_controller_fail_closed(self) -> None:
        game = self.session(2026122903)
        original_history = game.state.turn_history

        game.state.turn_history = None
        with self.assertRaises(PublicQueryAmountError):
            owner.life_lost_this_turn_by_player(game.state)

        game.state.turn_history = TurnHistory(turn_sequence=original_history.turn_sequence + 1)
        with self.assertRaises(PublicQueryAmountError):
            owner.life_lost_this_turn_by_player(game.state)

        game.state.turn_history = original_history
        with self.assertRaises(GameRuleError):
            owner.apply_opponent_life_lost_turn(game.engine, actor="Z")


if __name__ == "__main__":
    unittest.main()
