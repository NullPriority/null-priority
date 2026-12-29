"""Focused tests for neutral end-step intervening-if pay-X-life X/X creature token creation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.life_gained_pay_token_templates import (
    life_gained_pay_token_body_template,
    life_gained_pay_token_template,
    life_gained_pay_token_trigger_template,
)
from quorune.continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from quorune.errors import GameRuleError
from quorune.life_state import LifeChange, commit_life_changes, plan_life_changes
from quorune.record import authoritative_state_hash
from quorune.rules import life_gained_pay_token as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError

TARGET_ORACLE_ID = "b5641fcf-135e-43e7-a547-344fac61e279"
EXACT_END_STEP_LINE = (
    "At the beginning of your end step, if you gained life this turn, "
    "you may pay X life, where X is the amount of life you gained this turn. "
    "If you do, create an X/X black Demon creature token with flying."
)
EXACT_BODY = (
    "you may pay X life, where X is the amount of life you gained this turn. "
    "If you do, create an X/X black Demon creature token with flying."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class LifeGainedPayTokenUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings_life_gained_pay_token(self) -> None:
        compiled = life_gained_pay_token_template(EXACT_END_STEP_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn(FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, mechanics)
        self.assertEqual(
            effects,
            (
                owner.life_gained_pay_token_effect(
                    controller="$controller",
                    colors=("B",),
                    subtypes=("Demon",),
                    keywords=("Flying",),
                ),
            ),
        )
        self.assertEqual(
            owner.life_gained_pay_token_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Generalized token definitions: alternate colors, subtypes, keyword, and keywordless
        alt = life_gained_pay_token_template(
            "At the beginning of your end step, if you gained life this turn, "
            "you may pay X life, where X is the amount of life you gained this turn. "
            "If you do, create an X/X green and white Avatar creature token with lifelink",
            source_is_permanent=True,
        )
        self.assertIsNotNone(alt)
        self.assertEqual(
            alt[1],
            (
                owner.life_gained_pay_token_effect(
                    controller="$controller",
                    colors=("W", "G"),
                    subtypes=("Avatar",),
                    keywords=("Lifelink",),
                ),
            ),
        )

        no_kw = life_gained_pay_token_template(
            "At the beginning of your end step, if you gained life this turn, "
            "you may pay X life, where X is the amount of life you gained this turn. "
            "If you do, create an X/X blue Ooze creature token.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(no_kw)
        self.assertEqual(
            no_kw[1],
            (
                owner.life_gained_pay_token_effect(
                    controller="$controller",
                    colors=("U",),
                    subtypes=("Ooze",),
                    keywords=(),
                ),
            ),
        )

        # Trigger binding wrapper enforces exact intervening-if controller end-step schedule
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            event_condition=owner.life_gained_pay_token_event_condition(),
        )
        self.assertEqual(life_gained_pay_token_trigger_template(good_binding, EXACT_BODY), compiled)
        self.assertEqual(life_gained_pay_token_body_template(EXACT_BODY, source_is_permanent=True), compiled)

        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone="battlefield",
                event_condition=owner.life_gained_pay_token_event_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                active_zone="graveyard",
                event_condition=owner.life_gained_pay_token_event_condition(),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                active_zone="battlefield",
                event_condition={"all": [{"field": "step", "op": "eq", "value": "end_step"}]},
            ),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(life_gained_pay_token_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent or unknown source_is_permanent fails closed
        self.assertIsNone(life_gained_pay_token_template(EXACT_END_STEP_LINE, source_is_permanent=False))
        self.assertIsNone(life_gained_pay_token_template(EXACT_END_STEP_LINE, source_is_permanent=None))
        self.assertIsNone(life_gained_pay_token_body_template(EXACT_BODY, source_is_permanent=False))

        # Negative nearby wordings must all fail closed
        bad_clauses = (
            "",
            "At the beginning of your end step, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of each end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you lost life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained and lost life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if an opponent gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you lost this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is your life total. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may gain X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn, then create an X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create X 1/1 black Demon creature tokens with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create a 1/1 black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon artifact creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create a tapped X/X black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black and black Demon creature token with flying.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying and lifelink.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with flying. Draw a card.",
            "At the beginning of your end step, if you gained life this turn, you may pay X life, where X is the amount of life you gained this turn. If you do, create an X/X black Demon creature token with shadow.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(life_gained_pay_token_template(bad, source_is_permanent=True))

    def test_oracle_db_text_and_trigger_body_match_life_gained_pay_token(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertEqual(record.type_line, "Legendary Creature \u2014 Human Warlock")
        self.assertEqual(record.power, "4")
        self.assertEqual(record.toughness, "4")
        self.assertIn("Lifelink", record.keywords)
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, ["Lifelink", EXACT_END_STEP_LINE])
        compiled = life_gained_pay_token_template(lines[1], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.life_gained_pay_token_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_life_gained_pay_token(self) -> None:
        effect = owner.life_gained_pay_token_effect()
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "ability_id": "test:end-step-life-gained-pay-token",
            "event_condition": owner.life_gained_pay_token_event_condition(),
            "coverage": (FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, owner.MECHANIC),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.life_gained_pay_token_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"coverage": (owner.MECHANIC,)},
            {"event_condition": {"field": "step", "op": "eq", "value": "end_step"}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.life_gained_pay_token_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.life_gained_pay_token_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_kwargs in (
            {"colors": ()},
            {"colors": ("B", "B")},
            {"colors": ("G", "W")},
            {"colors": ("X",)},
            {"subtypes": ()},
            {"subtypes": ("artifact",)},
            {"subtypes": ("demon",)},
            {"keywords": ("Shadow",)},
            {"keywords": ("Flying", "Flying")},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.life_gained_pay_token_effect(**bad_kwargs)


class LifeGainedPayTokenEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Life gained pay token",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _change_life(self, engine, player: str, delta: int) -> None:
        plan = plan_life_changes(engine, (LifeChange(player, delta),))
        commit_life_changes(engine, plan)

    def _tokens_for(self, engine, controller: str, name: str) -> list:
        return [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == controller
            and getattr(card, "is_token", False)
            and card.printed_name == name
        ]

    def test_intervening_if_zero_life_gained_does_not_trigger_or_mutate(self) -> None:
        game = self.session(80505001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-zero")
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()
        before_hash = authoritative_state_hash(game.state)
        before_life = game.state.players["A"].life

        self.assertEqual(owner.life_gained_this_turn(game.engine, "A"), 0)
        self.assertFalse(owner.intervening_if_matches(game.engine, "A"))

        result = owner.resolve_life_gained_pay_token(
            game.engine,
            effect,
            actor="A",
            pay=True,
            source_card=source,
        )
        self.assertTrue(result.intervening_if_failed)
        self.assertFalse(result.paid)
        self.assertEqual(result.life_paid, 0)
        self.assertEqual(result.tokens_created, ())
        self.assertEqual(game.state.players["A"].life, before_life)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_decline_pays_no_life_and_creates_no_token(self) -> None:
        game = self.session(80505002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-decline")
        self._change_life(game.engine, "A", 4)
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()
        before_hash = authoritative_state_hash(game.state)
        before_life = game.state.players["A"].life

        self.assertTrue(owner.intervening_if_matches(game.engine, "A"))
        result = owner.resolve_life_gained_pay_token(
            game.engine,
            effect,
            actor="A",
            pay=False,
            source_card=source,
        )
        self.assertTrue(result.declined)
        self.assertFalse(result.intervening_if_failed)
        self.assertFalse(result.paid)
        self.assertEqual(result.life_gained, 4)
        self.assertEqual(result.life_paid, 0)
        self.assertEqual(result.tokens_created, ())
        self.assertEqual(game.state.players["A"].life, before_life)
        self.assertEqual(self._tokens_for(game.engine, "A", "Demon"), [])
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_accept_pays_total_life_gained_and_creates_xx_black_demon_with_flying(self) -> None:
        game = self.session(80505003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-accept")
        self._change_life(game.engine, "A", 3)
        self._change_life(game.engine, "A", 2)
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()
        before_life = game.state.players["A"].life

        self.assertEqual(owner.life_gained_this_turn(game.engine, "A"), 5)
        result = owner.resolve_life_gained_pay_token(
            game.engine,
            effect,
            actor="A",
            pay=True,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertFalse(result.declined)
        self.assertFalse(result.intervening_if_failed)
        self.assertEqual(result.life_gained, 5)
        self.assertEqual(result.life_paid, 5)
        self.assertEqual(result.life_lost, 5)
        self.assertEqual(result.token_power, 5)
        self.assertEqual(result.token_toughness, 5)
        self.assertEqual(game.state.players["A"].life, before_life - 5)
        self.assertEqual(len(result.tokens_created), 1)

        tokens = self._tokens_for(game.engine, "A", "Demon")
        self.assertEqual(len(tokens), 1)
        token = tokens[0]
        data = game.engine._effective_card_data(token)
        self.assertEqual(data.get("type_line"), "Creature \u2014 Demon")
        self.assertEqual(list(data.get("colors", ())), ["B"])
        self.assertEqual(game.engine._numeric_stat(token.object_id, "power"), 5)
        self.assertEqual(game.engine._numeric_stat(token.object_id, "toughness"), 5)
        self.assertIn("Flying", set(data.get("keywords", ())))

    def test_cannot_pay_when_life_less_than_x_and_exact_life_is_payable(self) -> None:
        game = self.session(80505004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-life-edge")
        # Gain 6 life, then lose life down to 4 so life (4) < X (6).
        current = game.state.players["A"].life
        self._change_life(game.engine, "A", 6)
        self._change_life(game.engine, "A", -(current + 2))
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()
        before_hash = authoritative_state_hash(game.state)

        self.assertEqual(game.state.players["A"].life, 4)
        self.assertEqual(owner.life_gained_this_turn(game.engine, "A"), 6)
        self.assertFalse(owner.can_pay_life_amount(game.engine, "A", 6))

        with self.assertRaises(GameRuleError):
            owner.resolve_life_gained_pay_token(
                game.engine,
                effect,
                actor="A",
                pay=True,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(self._tokens_for(game.engine, "A", "Demon"), [])

        # Choice preparation automatically resolves as no-op when life < X; forced accept fails closed.
        ctx = SimpleNamespace(
            query=SimpleNamespace(host=game.engine, state=game.state, active_seats=game.engine.active_seats),
            actor="A",
            source=SimpleNamespace(zone_object_ref=source.ref),
            stack_ref="stack:1",
            stack_label="end step",
        )
        prep = owner.prepare_life_gained_pay_token(effect, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_life_gained_pay_token(
                SimpleNamespace(
                    effect={
                        **effect,
                        "_choice_actor": "A",
                        "_stack_label": "end step",
                        "_source_ref": source.ref,
                        "_life_gained": 6,
                    }
                ),
                {"accept": True},
                SimpleNamespace(host=game.engine, state=game.state, active_seats=game.engine.active_seats),
            )

        # Paying exact life == X is legal (CR 119.4).
        game2 = self.session(80505005)
        source2 = self.add(game2.engine, "Grizzly Bears", seat="A", ref="src-exact-life")
        cur2 = game2.state.players["A"].life
        self._change_life(game2.engine, "A", 4)
        self._change_life(game2.engine, "A", -cur2)
        self.checkpoint(game2)
        self.assertEqual(game2.state.players["A"].life, 4)
        self.assertTrue(owner.can_pay_life_amount(game2.engine, "A", 4))
        query2 = SimpleNamespace(host=game2.engine, state=game2.state, active_seats=game2.engine.active_seats)
        ctx2 = SimpleNamespace(
            query=query2,
            actor="A",
            source=SimpleNamespace(zone_object_ref=source2.ref),
            stack_ref="stack:2",
            stack_label="end step",
        )
        prep_ok = owner.prepare_life_gained_pay_token(effect, ctx2)
        self.assertIsNotNone(prep_ok.request)
        self.assertIsNone(prep_ok.auto_continue)
        cont2 = SimpleNamespace(effect=prep_ok.continuation_effect)
        declined_completion = owner.complete_life_gained_pay_token(cont2, {"accept": False}, query2)
        self.assertEqual(declined_completion.intents, ())
        accepted_completion = owner.complete_life_gained_pay_token(cont2, {"accept": True}, query2)
        self.assertEqual(len(accepted_completion.intents), 1)
        self.assertEqual(accepted_completion.intents[0].operation, owner.OPERATION)
        res_exact = owner.resolve_life_gained_pay_token(
            game2.engine,
            effect,
            actor="A",
            pay=True,
            source_card=source2,
        )
        self.assertTrue(res_exact.paid)
        self.assertEqual(game2.state.players["A"].life, 0)
        self.assertEqual(len(self._tokens_for(game2.engine, "A", "Demon")), 1)

    def test_token_replacement_effect_is_preserved(self) -> None:
        game = self.session(80505006)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-repl")
        try:
            self.add(game.engine, "Parallel Lives", seat="A", ref="lives-repl")
        except KeyError:
            self.skipTest(f"Parallel Lives not present in {self.db_path.name}")
        self._change_life(game.engine, "A", 3)
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()

        result = owner.resolve_life_gained_pay_token(
            game.engine,
            effect,
            actor="A",
            pay=True,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertEqual(result.life_paid, 3)
        self.assertEqual(len(result.tokens_created), 2)
        tokens = self._tokens_for(game.engine, "A", "Demon")
        self.assertEqual(len(tokens), 2)
        for token in tokens:
            self.assertEqual(game.engine._numeric_stat(token.object_id, "power"), 3)
            self.assertEqual(game.engine._numeric_stat(token.object_id, "toughness"), 3)

    def test_wrong_actor_rollback_privacy_and_replay(self) -> None:
        game = self.session(80505007)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-sec")
        self._change_life(game.engine, "A", 3)
        self.checkpoint(game)
        effect = owner.life_gained_pay_token_effect()
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor rejected with full state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_life_gained_pay_token(
                game.engine,
                effect,
                actor="B",
                pay=True,
                source_card=source,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Malformed pay flag and malformed effect fail closed
        with self.assertRaises(GameRuleError):
            owner.resolve_life_gained_pay_token(
                game.engine,
                effect,
                actor="A",
                pay="yes",  # type: ignore[arg-type]
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        with self.assertRaises(GameRuleError):
            owner.resolve_life_gained_pay_token(
                game.engine,
                {**effect, "extra": True},
                actor="A",
                pay=True,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy sentinel: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Record replay(load=True) preserves authoritative state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
