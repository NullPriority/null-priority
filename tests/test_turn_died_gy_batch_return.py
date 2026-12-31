"""Focused tests for neutral turn-died graveyard batch return mechanic owner."""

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
from quorune.compiler.turn_died_gy_batch_return_templates import (
    turn_died_gy_batch_return_template,
    turn_died_gy_batch_return_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import turn_died_gy_batch_return as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError


TARGET_ORACLE_ID = "5fd78088-53db-453b-90a3-b8426b0a8269"
EXACT_TRIGGER_LINE = (
    "Whenever this creature deals combat damage to a player, "
    "you may return to your hand all creature cards that were put into your graveyard "
    "from the battlefield this turn."
)
EXACT_BODY = (
    "you may return to your hand all creature cards that were put into your graveyard "
    "from the battlefield this turn."
)
ALT_ORDER_BODY = (
    "you may return all creature cards that were put into your graveyard "
    "from the battlefield this turn to your hand."
)
MANDATORY_BODY = (
    "return to your hand all creature cards that were put into your graveyard "
    "from the battlefield this turn."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _valid_event_condition() -> dict[str, object]:
    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        ]
    }


def _combat_player_binding(body: str = EXACT_BODY) -> SimpleNamespace:
    return SimpleNamespace(
        event=SimpleNamespace(value="damage.dealt.self"),
        variant="source_combat_damage_player",
        active_zone="battlefield",
        public_state_condition=None,
        body=body,
        event_condition=_valid_event_condition(),
    )


class TurnDiedGyBatchReturnUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_negative_wordings_turn_died_gy_batch_return(self) -> None:
        compiled = turn_died_gy_batch_return_template(EXACT_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.turn_died_gy_batch_return_effect(
                    controller="$controller",
                    optional=True,
                    card_types=("creature",),
                    origin="battlefield",
                ),
            ),
        )
        self.assertEqual(
            owner.turn_died_gy_batch_return_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Alternate word order and omitted trailing period / curly apostrophe
        alt = turn_died_gy_batch_return_template(
            ALT_ORDER_BODY.rstrip("."),
            source_is_permanent=True,
        )
        self.assertEqual(alt, compiled)

        # Mandatory variant
        mandatory = turn_died_gy_batch_return_template(MANDATORY_BODY, source_is_permanent=True)
        self.assertIsNotNone(mandatory)
        self.assertEqual(
            mandatory[1],
            (
                owner.turn_died_gy_batch_return_effect(
                    controller="$controller",
                    optional=False,
                    card_types=("creature",),
                    origin="battlefield",
                ),
            ),
        )

        # Trigger binding adapter accepts exact source combat damage to a player only
        self.assertEqual(
            turn_died_gy_batch_return_trigger_template(_combat_player_binding(), EXACT_BODY),
            compiled,
        )
        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_damage_player",
                active_zone="battlefield",
                public_state_condition=None,
                body=EXACT_BODY,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_combat_damage_player",
                active_zone="graveyard",
                public_state_condition=None,
                body=EXACT_BODY,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_combat_damage_player",
                active_zone="battlefield",
                public_state_condition=object(),
                body=EXACT_BODY,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                variant="source_combat_damage_player",
                active_zone="battlefield",
                public_state_condition=None,
                body=EXACT_BODY,
            ),
            _combat_player_binding(body="Draw a card."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(turn_died_gy_batch_return_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent or unknown source_is_permanent fails closed
        self.assertIsNone(turn_died_gy_batch_return_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(turn_died_gy_batch_return_template(EXACT_BODY, source_is_permanent=None))

        # Negative nearby wordings fail closed
        for bad_text in (
            "",
            "You may return to your hand target creature card that was put into your graveyard from the battlefield this turn.",
            "You may return to your hand all permanent cards that were put into your graveyard from the battlefield this turn.",
            "You may return to your hand all creature cards that were put into your graveyard from anywhere this turn.",
            "You may return to your hand all creature cards that were put into your graveyard from your library this turn.",
            "You may return to your hand all creature cards that were put into your graveyard from your hand this turn.",
            "You may return to your hand all creature cards that were put into an opponent's graveyard from the battlefield this turn.",
            "You may return to your hand all creature cards that were put into your graveyard from the battlefield last turn.",
            "You may return to the battlefield all creature cards that were put into your graveyard from the battlefield this turn.",
            f"{EXACT_BODY} Then draw a card.",
        ):
            with self.subTest(bad_text=bad_text):
                self.assertIsNone(turn_died_gy_batch_return_template(bad_text, source_is_permanent=True))

    def test_oracle_db_text_matches_template_turn_died_gy_batch_return(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_TRIGGER_LINE, lines)
        _, body = EXACT_TRIGGER_LINE.split(", ", 1)
        compiled = turn_died_gy_batch_return_template(body, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.turn_died_gy_batch_return_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_mutations_fail_closed(self) -> None:
        effect = owner.turn_died_gy_batch_return_effect()
        base_program = {
            "event": "damage.dealt.self",
            "active_zone": "battlefield",
            "ability_id": "trigger:combat-batch-return",
            "event_condition": _valid_event_condition(),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.turn_died_gy_batch_return_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "step.begin"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "combat", "op": "truthy", "value": True}},
            {"event_condition": {"all": [
                {"field": "target_kind", "op": "eq", "value": "planeswalker"},
                {"field": "combat", "op": "truthy", "value": True},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ]}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.turn_died_gy_batch_return_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.turn_died_gy_batch_return_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_spec in (
            {"origin": "library"},
            {"origin": "hand"},
            {"card_types": ()},
            {"card_types": ("instant",)},
            {"card_types": ("creature", "creature")},
            {"card_types": ("land", "creature")},
            {"optional": "yes"},
            {"controller": ""},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.turn_died_gy_batch_return_effect(**bad_spec)


class TurnDiedGyBatchReturnEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Turn died graveyard batch return",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _put_in_graveyard_from_bf(self, engine, card) -> None:
        engine.move_card(
            card.object_id,
            "graveyard",
            reason="test battlefield death",
            semantic_events=True,
        )

    def _advance_turn(self, state) -> None:
        from quorune.turn_history import roll_turn_history

        next_seq = state.turn_sequence + 1
        state.turn_history = roll_turn_history(
            state.turn_history,
            next_turn_sequence=next_seq,
            previous_active_player=state.active_player,
        )
        state.turn_sequence = next_seq

    def test_positive_multi_creature_and_source_died_same_turn(self) -> None:
        game = self.session(80501001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-avatar")
        died_one = self.add(game.engine, "Grizzly Bears", seat="A", ref="died-creature-1")
        died_two = self.add(game.engine, "Savannah Lions", seat="A", ref="died-creature-2")
        # Include source itself dying simultaneously (e.g. trample + lethal blocker damage)
        self._put_in_graveyard_from_bf(game.engine, died_one)
        self._put_in_graveyard_from_bf(game.engine, died_two)
        self._put_in_graveyard_from_bf(game.engine, source)
        self.checkpoint(game)

        effect = owner.turn_died_gy_batch_return_effect(optional=True)
        result = owner.resolve_turn_died_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            accept=True,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
        )
        self.assertFalse(result.declined)
        self.assertFalse(result.no_eligible)
        self.assertFalse(result.history_unavailable)
        self.assertEqual(set(result.returned_refs), {died_one.ref, died_two.ref, source.ref})
        self.assertEqual(result.redirected_refs, ())
        for card in (died_one, died_two, source):
            self.assertEqual(card.zone, "hand")
            self.assertIn(card.object_id, game.state.players["A"].zones["hand"])
            self.assertNotIn(card.object_id, game.state.players["A"].zones["graveyard"])

    def test_negative_milled_discarded_noncreature_left_gy_prior_turn_and_decline(self) -> None:
        game = self.session(80501002)
        # Prior turn death must be excluded after rolling turn history
        prior_turn_dead = self.add(game.engine, "Grizzly Bears", seat="A", ref="prior-turn-dead")
        self._put_in_graveyard_from_bf(game.engine, prior_turn_dead)
        self._advance_turn(game.state)

        # Current turn eligible death
        eligible_dead = self.add(game.engine, "Grizzly Bears", seat="A", ref="eligible-current-dead")
        self._put_in_graveyard_from_bf(game.engine, eligible_dead)

        # Milled creature (origin=library)
        milled = self.add(game.engine, "Savannah Lions", seat="A", ref="milled-creature", zone="library")
        game.engine.move_card(milled.object_id, "graveyard", reason="test mill", semantic_events=True)

        # Discarded creature (origin=hand)
        discarded = self.add(game.engine, "Grizzly Bears", seat="A", ref="discarded-creature", zone="hand")
        game.engine.move_card(discarded.object_id, "graveyard", reason="test discard", semantic_events=True)

        # Noncreature permanent put into GY from battlefield
        noncreature = self.add(game.engine, "Plains", seat="A", ref="bf-land-dead")
        self._put_in_graveyard_from_bf(game.engine, noncreature)

        # Creature that died from battlefield this turn, then left GY and returned from hand
        bounced_then_discarded = self.add(game.engine, "Grizzly Bears", seat="A", ref="reentered-from-hand")
        self._put_in_graveyard_from_bf(game.engine, bounced_then_discarded)
        game.engine.move_card(bounced_then_discarded.object_id, "hand", reason="test leave gy", semantic_events=True)
        game.engine.move_card(bounced_then_discarded.object_id, "graveyard", reason="test discard back", semantic_events=True)

        # Creature that died from battlefield this turn and was exiled
        exiled_after_death = self.add(game.engine, "Savannah Lions", seat="A", ref="exiled-after-death")
        self._put_in_graveyard_from_bf(game.engine, exiled_after_death)
        game.engine.move_card(exiled_after_death.object_id, "exile", reason="test exile from gy", semantic_events=True)

        # Token put into GY from battlefield is not a physical card object
        token_ids = game.engine.create_token(
            "A",
            name="Spirit",
            quantity=1,
            characteristics={"type_line": "Creature \u2014 Spirit", "colors": ["W"], "power": "1", "toughness": "1"},
            reason="test token",
        )
        token_card = game.engine._resolve_object("A", token_ids[0], zones={"battlefield"})
        self._put_in_graveyard_from_bf(game.engine, token_card)

        self.checkpoint(game)
        effect = owner.turn_died_gy_batch_return_effect(optional=True)

        # Decline leaves every card untouched with identical authoritative_state_hash
        before_decline = authoritative_state_hash(game.state)
        declined = owner.resolve_turn_died_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            accept=False,
        )
        self.assertTrue(declined.declined)
        self.assertEqual(declined.eligible_refs, (eligible_dead.ref,))
        self.assertEqual(declined.returned_refs, ())
        self.assertEqual(eligible_dead.zone, "graveyard")
        self.assertEqual(authoritative_state_hash(game.state), before_decline)

        # Accept returns ONLY eligible_dead
        result = owner.resolve_turn_died_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            accept=True,
        )
        self.assertEqual(result.eligible_refs, (eligible_dead.ref,))
        self.assertEqual(result.returned_refs, (eligible_dead.ref,))
        self.assertEqual(eligible_dead.zone, "hand")
        for stays_gy in (prior_turn_dead, milled, discarded, noncreature, bounced_then_discarded):
            self.assertEqual(stays_gy.zone, "graveyard")
            self.assertIn(stays_gy.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual(exiled_after_death.zone, "exile")

    def test_multiplayer_owner_graveyard_isolation_and_privacy(self) -> None:
        game = self.session(80501003)
        # A's creature controlled by B dies -> goes to A's GY, returns to A's hand
        owned_a_ctrl_b = self.add(game.engine, "Grizzly Bears", seat="A", ref="owned-a-ctrl-b")
        owned_a_ctrl_b.controller = "B"
        self._put_in_graveyard_from_bf(game.engine, owned_a_ctrl_b)

        # B's creature controlled by A dies -> goes to B's GY, must NOT return to A
        owned_b_ctrl_a = self.add(game.engine, "Savannah Lions", seat="B", ref="owned-b-ctrl-a")
        owned_b_ctrl_a.controller = "A"
        self._put_in_graveyard_from_bf(game.engine, owned_b_ctrl_a)

        # C's creature dies -> stays in C's GY
        owned_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="owned-c-dead")
        self._put_in_graveyard_from_bf(game.engine, owned_c)

        # Sentinel private card already in A's hand (non-Plains per lint rule)
        sentinel_hand = self.add(game.engine, "Savannah Lions", seat="A", ref="secret-sentinel-hand", zone="hand")
        self.checkpoint(game)

        effect = owner.turn_died_gy_batch_return_effect(optional=True)
        result = owner.resolve_turn_died_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            accept=True,
        )
        self.assertEqual(result.returned_refs, (owned_a_ctrl_b.ref,))
        self.assertEqual(owned_a_ctrl_b.zone, "hand")
        self.assertIn(owned_a_ctrl_b.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual(owned_b_ctrl_a.zone, "graveyard")
        self.assertIn(owned_b_ctrl_a.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual(owned_c.zone, "graveyard")
        self.assertIn(owned_c.object_id, game.state.players["C"].zones["graveyard"])

        # Privacy: opponents and spectator must not see A's private hand card refs
        for principal in ("pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(sentinel_hand.ref, packet_text)

    def test_history_unavailable_rollback_replay_and_choice_lifecycle(self) -> None:
        game = self.session(80501004)
        dead = self.add(game.engine, "Grizzly Bears", seat="A", ref="dead-replay-check")
        self._put_in_graveyard_from_bf(game.engine, dead)
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.turn_died_gy_batch_return_effect(optional=True)

        # Wrong actor / non-bool accept / missing optional accept / wrong stack controller fail closed
        for kwargs in (
            {"actor": "B", "accept": True, "stack_item": SimpleNamespace(controller="A")},
            {"actor": "A", "accept": "yes"},
            {"actor": "A", "accept": None},
            {"actor": "A", "accept": True, "stack_item": SimpleNamespace(controller="B")},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_turn_died_gy_batch_return(game.engine, effect, **kwargs)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Mandatory variant cannot be declined
        mandatory = owner.turn_died_gy_batch_return_effect(optional=False)
        with self.assertRaises(GameRuleError):
            owner.resolve_turn_died_gy_batch_return(game.engine, mandatory, actor="A", accept=False)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Choice prepare / complete lifecycle and tampered continuation rejection
        context = SimpleNamespace(
            query=game.engine,
            actor="A",
            stack_ref="stack:1",
            stack_label="test-trigger",
            source=None,
        )
        prepared = owner.prepare_turn_died_gy_batch_return(effect, context)
        self.assertIsNotNone(prepared.request)
        continuation = SimpleNamespace(effect=prepared.continuation_effect)

        declined_completion = owner.complete_turn_died_gy_batch_return(
            continuation,
            {"accept": False},
            game.engine,
        )
        self.assertEqual(declined_completion.intents, ())

        accepted_completion = owner.complete_turn_died_gy_batch_return(
            continuation,
            {"accept": True},
            game.engine,
        )
        self.assertEqual(len(accepted_completion.intents), 1)
        intent = accepted_completion.intents[0]
        self.assertEqual(intent.operation, owner.OPERATION)
        self.assertTrue(intent.effect["accept"])

        with self.assertRaises(SemanticChoiceError):
            owner.complete_turn_died_gy_batch_return(continuation, {"accept": 1}, game.engine)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_turn_died_gy_batch_return(
                SimpleNamespace(effect={**dict(prepared.continuation_effect), "_extra": True}),
                {"accept": True},
                game.engine,
            )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_turn_died_gy_batch_return(
                SimpleNamespace(effect={**dict(prepared.continuation_effect), "_eligible_refs": ("stale",)}),
                {"accept": True},
                game.engine,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Missing arrival_history_version fails closed without mutating state
        saved_version = game.state.turn_history.arrival_history_version
        try:
            game.state.turn_history.arrival_history_version = None
            unavailable = owner.resolve_turn_died_gy_batch_return(
                game.engine,
                effect,
                actor="A",
                accept=True,
            )
            self.assertTrue(unavailable.history_unavailable)
            self.assertEqual(unavailable.returned_refs, ())
            self.assertEqual(dead.zone, "graveyard")
        finally:
            game.state.turn_history.arrival_history_version = saved_version
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Replay(load=True) preserves exact authoritative_state_hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
