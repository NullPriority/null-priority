"""Focused tests for neutral active-opponent graveyard entry with haste, goad, and exile."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.active_opponent_graveyard_entry_templates import (
    active_opponent_graveyard_entry_body,
    active_opponent_graveyard_entry_template,
    parse_permanent_card_types_phrase,
)
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.continuous_effect_values import ContinuousEffectDuration
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import active_opponent_graveyard_entry as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.combat_metadata import active_goading_players
from quorune.targets import target_plan
from quorune.zone_transitions import ZoneTransitionOwner

TARGET_ORACLE_ID = "62d394e1-6e7d-4703-8fd8-494f0f043876"
EXACT_BODY = (
    "Target opponent whose turn it is puts target nonlegendary creature card from your graveyard "
    "onto the battlefield under their control. It gains haste. Goad it. "
    "At the beginning of the next end step, exile it."
)
EXACT_REMINDER = (
    " (Until your next turn, that creature attacks each combat if able "
    "and attacks a player other than you if able.)"
)
EXACT_FULL_LINE = f"{{T}}: {EXACT_BODY}{EXACT_REMINDER}"
TAP_COST_SCHEMA = {"tap_source": True}


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _make_resolved_effect(
    *,
    actor: str,
    opponent: str | None,
    card_ref: str | None,
    source_stack_ref: str,
    source_object_id: str,
    source_logical_object_id: str,
    source_card_ref: str | None = None,
    replacement_selections: tuple = (),
) -> dict:
    effect = owner.active_opponent_graveyard_entry_effect()
    effect["controller"] = actor
    effect["opponent"] = opponent
    effect["card"] = card_ref
    effect["_runtime_source"] = ResolutionEffectSource(
        source_stack_ref,
        source_object_id,
        source_logical_object_id,
        source_card_ref,
    ).to_dict()
    if replacement_selections:
        effect["_replacement_selections"] = list(replacement_selections)
    return effect


class ActiveOpponentGraveyardEntryUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_pinned_oracle_text_and_zero_new_capabilities(self) -> None:
        row = self.db.by_oracle_id(TARGET_ORACLE_ID)
        self.assertIsNotNone(row)
        lines = [line.strip() for line in row.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_FULL_LINE, lines)

        compiled = active_opponent_graveyard_entry_template(
            EXACT_FULL_LINE,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.active_opponent_graveyard_entry_effect(),))
        self.assertEqual(
            schema,
            owner.active_opponent_graveyard_entry_target_schema(
                types_any=("creature",),
                supertypes_none=("legendary",),
            ),
        )
        self.assertIn(owner.MECHANIC, mechanics)

        registry = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                closure = registry.closure(owner.DEPENDENCIES, profile=profile)
                self.assertTrue(closure.trusted, closure.blockers)
                self.assertEqual(tuple(closure.blockers), ())

        no_period = EXACT_BODY.rstrip(".")
        self.assertEqual(
            active_opponent_graveyard_entry_body(no_period, source_is_permanent=True),
            compiled,
        )
        self.assertEqual(
            active_opponent_graveyard_entry_body(
                f"{EXACT_BODY}{EXACT_REMINDER}",
                source_is_permanent=True,
            ),
            compiled,
        )

        plan = target_plan(schema)
        self.assertEqual(len(plan.groups), 2)
        self.assertEqual(plan.groups[0].group_id, owner.OPPONENT_GROUP_ID)
        self.assertEqual(plan.groups[0].controller_relation, "active_player")
        self.assertEqual(plan.groups[0].player_relation, "opponent")
        self.assertEqual(plan.groups[1].group_id, owner.CARD_GROUP_ID)
        self.assertEqual(plan.groups[1].owner_relation, "you")
        self.assertEqual(plan.groups[1].types_any, ("creature",))
        self.assertEqual(plan.groups[1].supertypes_none, ("legendary",))

    def test_template_generalization_and_fail_closed_negatives(self) -> None:
        for phrase, expected in (
            ("creature", ("creature",)),
            ("artifact", ("artifact",)),
            ("enchantment", ("enchantment",)),
            ("land", ("land",)),
            ("planeswalker", ("planeswalker",)),
            ("battle", ("battle",)),
            ("permanent", tuple(sorted(owner.SUPPORTED_PERMANENT_TYPES))),
            ("creature or artifact", ("artifact", "creature")),
            ("artifact, enchantment, or creature", ("artifact", "creature", "enchantment")),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_permanent_card_types_phrase(phrase), expected)

        plain_creature = active_opponent_graveyard_entry_template(
            "{T}: Target opponent whose turn it is puts target creature card from your graveyard "
            "onto the battlefield under their control. It gains haste. Goad it. "
            "At the beginning of the next end step, exile it.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(plain_creature)
        self.assertNotIn("supertypes_none", plain_creature[2]["groups"][1])

        nonbasic_land = active_opponent_graveyard_entry_template(
            "{T}: Target opponent whose turn it is puts target nonbasic land card from your graveyard "
            "onto the battlefield under their control. It gains haste. Goad it. "
            "At the beginning of the next end step, exile it.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(nonbasic_land)
        self.assertEqual(nonbasic_land[2]["groups"][1]["types_any"], ["land"])
        self.assertEqual(nonbasic_land[2]["groups"][1]["supertypes_none"], ["basic"])

        self.assertIsNone(active_opponent_graveyard_entry_template(EXACT_FULL_LINE, source_is_permanent=False))
        self.assertIsNone(active_opponent_graveyard_entry_template(EXACT_FULL_LINE, source_is_permanent=None))
        self.assertIsNone(active_opponent_graveyard_entry_body(EXACT_BODY, source_is_permanent=False))

        rejected = (
            "{T}: Target opponent puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from their graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under your control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield tapped under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste until end of turn. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, sacrifice it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of your end step, exile it.",
            "{T}: Target opponent whose turn it is may put target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary instant card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary Goblin creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            "{T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it. Draw a card.",
            "{1}, {T}: Target opponent whose turn it is puts target nonlegendary creature card from your graveyard onto the battlefield under their control. It gains haste. Goad it. At the beginning of the next end step, exile it.",
            f"{{T}}: {EXACT_BODY} (outer (inner))",
        )
        for text in rejected:
            with self.subTest(text=text):
                self.assertIsNone(active_opponent_graveyard_entry_template(text, source_is_permanent=True))

    def test_runtime_dependencies_and_schema_validation(self) -> None:
        effect = owner.active_opponent_graveyard_entry_effect()
        schema = owner.active_opponent_graveyard_entry_target_schema()
        self.assertEqual(
            owner.active_opponent_graveyard_entry_node_capabilities((effect,), schema),
            owner.DEPENDENCIES,
        )

        good_program = SimpleNamespace(
            event="activate",
            active_zone="battlefield",
            event_condition=None,
            trigger_limit=None,
            cost_schema=TAP_COST_SCHEMA,
            effects=(effect,),
            target_schema=schema,
        )
        self.assertEqual(
            owner.active_opponent_graveyard_entry_runtime_dependencies(good_program),
            owner.DEPENDENCIES,
        )

        for bad_program in (
            SimpleNamespace(**{**good_program.__dict__, "event": "step.begin"}),
            SimpleNamespace(**{**good_program.__dict__, "active_zone": "graveyard"}),
            SimpleNamespace(**{**good_program.__dict__, "cost_schema": None}),
            SimpleNamespace(**{**good_program.__dict__, "event_condition": {"step": "end_step"}}),
            SimpleNamespace(**{**good_program.__dict__, "effects": (effect, {"op": "draw", "player": "$controller", "count": 1})}),
        ):
            with self.subTest(bad_program=bad_program):
                with self.assertRaises(ValueError):
                    owner.active_opponent_graveyard_entry_runtime_dependencies(bad_program)

        self.assertEqual(
            owner.active_opponent_graveyard_entry_runtime_dependencies(
                SimpleNamespace(effects=({"op": "draw", "player": "$controller", "count": 1},))
            ),
            (),
        )


class ActiveOpponentGraveyardEntryEngineTests(InheritedNativeFixture, unittest.TestCase):
    tearDownClass = native_database_teardown()

    def test_multiplayer_resolution_owner_control_haste_goad_delay_privacy_and_replay(self) -> None:
        game = self.session(80502801)
        engine = game.engine
        game.state.active_player = "B"
        game.state.phase = "precombat_main"
        game.state.step = "main"
        game.state.priority_player = "A"

        source = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="fixture-activator")
        target_card = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="fixture-gy-nonlegend")
        legendary_card = self.add(engine, "Isamaru, Hound of Konda", seat="A", zone="graveyard", ref="fixture-gy-legend")
        opp_gy_card = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="fixture-opp-gy")
        secret_hand_card = self.add(engine, "Island", seat="D", zone="hand", ref="sentinel-d-secret-hand")

        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Fail-closed checks do not mutate authoritative state.
        for label, opponent, card_ref, expected_reason in (
            ("legendary", "B", legendary_card.ref, "card_excluded_supertype"),
            ("opp_graveyard", "B", opp_gy_card.ref, "card_not_owned_by_actor"),
            ("inactive_opponent", "C", target_card.ref, "opponent_not_active_player"),
            ("self_opponent", "A", target_card.ref, "opponent_is_actor"),
            ("missing_opponent", None, target_card.ref, "no_legal_opponent"),
            ("missing_card", "B", None, "no_legal_card"),
        ):
            with self.subTest(label=label):
                bad_res = owner.resolve_active_opponent_graveyard_entry(
                    engine,
                    _make_resolved_effect(
                        actor="A",
                        opponent=opponent,
                        card_ref=card_ref,
                        source_stack_ref=f"ST:{label}",
                        source_object_id=source.object_id,
                        source_logical_object_id=source.logical_object_id,
                        source_card_ref=source.ref,
                    ),
                    actor="A",
                    reason=f"test_{label}",
                )
                self.assertTrue(bad_res.fizzled)
                self.assertFalse(bad_res.entered)
                self.assertEqual(bad_res.fizzle_reason, expected_reason)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid payload fails closed with rollback hash preserved.
        bad_payload = _make_resolved_effect(
            actor="A",
            opponent="B",
            card_ref=target_card.ref,
            source_stack_ref="ST:bad",
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
            source_card_ref=source.ref,
        )
        bad_payload["grant_haste"] = False
        with self.assertRaises(GameRuleError):
            owner.resolve_active_opponent_graveyard_entry(engine, bad_payload, actor="A", reason="test_bad_payload")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Positive resolution: B puts A's nonlegendary creature onto battlefield under B's control.
        result = owner.resolve_active_opponent_graveyard_entry(
            engine,
            _make_resolved_effect(
                actor="A",
                opponent="B",
                card_ref=target_card.ref,
                source_stack_ref="ST:ok",
                source_object_id=source.object_id,
                source_logical_object_id=source.logical_object_id,
                source_card_ref=source.ref,
            ),
            actor="A",
            reason="test_entry",
        )
        self.assertTrue(result.entered)
        self.assertFalse(result.fizzled)
        self.assertEqual(result.owner, "A")
        self.assertEqual(result.controller, "B")
        self.assertTrue(result.haste_granted)
        self.assertTrue(result.goaded)
        self.assertFalse(result.goad_prevented)
        self.assertTrue(result.delayed_exile_scheduled)

        entered = game.state.cards[target_card.object_id]
        self.assertEqual(entered.zone, "battlefield")
        self.assertEqual(entered.owner, "A")
        self.assertEqual(entered.controller, "B")
        self.assertIn("A", active_goading_players(engine, entered))

        # Haste duration is zone_object (indefinite per CR 611.2a), not until_end_of_turn.
        haste_effects = [
            ce
            for ce in game.state.continuous_effects
            if ce.duration is ContinuousEffectDuration.ZONE_OBJECT
            and any(op.op == "add_ability" and op.value == "Haste" for op in ce.operations)
            and any(obj.logical_object_id == entered.logical_object_id for obj in ce.locked_objects)
        ]
        self.assertTrue(haste_effects)

        # Delayed trigger belongs to A and schedules one-shot next-end-step exile.
        delays = [dt for dt in game.state.delayed_triggers if dt.active]
        self.assertEqual(len(delays), 1)
        self.assertEqual(delays[0].controller, "A")
        self.assertEqual(delays[0].event_kind, "step.begin")
        self.assertEqual(delays[0].condition, {"phase": "ending", "step": "end_step"})
        self.assertTrue(delays[0].once)

        # Privacy sentinel: seat D's hidden hand card stays redacted from other seats and spectators.
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(secret_hand_card.ref, packet_text)

        # Leaving the battlefield preserves ownership (returns to A's graveyard, not B's).
        ZoneTransitionOwner(engine).move_card(
            entered.object_id,
            "graveyard",
            reason="test_post_entry_death",
            semantic_events=True,
        )
        self.assertEqual(entered.zone, "graveyard")
        self.assertIn(entered.object_id, game.state.players["A"].zones["graveyard"])
        self.assertNotIn(entered.object_id, game.state.players["B"].zones["graveyard"])


class RegisteredActiveOpponentEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(_active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Active opponent entry",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 35)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _stage(self, seed, active="B"):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, "The Beamtown Bullies", ref="entry-source")
        target = self.add(engine, "Grizzly Bears", ref="entry-card", zone="graveyard")
        self.add(engine, "Isamaru, Hound of Konda", ref="legendary-card", zone="graveyard")
        self.add(engine, "Grizzly Bears", ref="foreign-card", zone="graveyard", seat="B")
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="A", active=active)
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase = "postcombat_main"
        game.state.step = "main"
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        game.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        return game, source, target

    def _offers(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

    def test_real_activation_registration_and_mutations(self):
        from quorune.compiler.program_generation import _is_closed_effect_program
        from server.deck_readiness import assess_deck

        report = assess_deck(self.db, DeckDefinition("Entry", [DeckEntry("The Beamtown Bullies", 1)], []))
        card, = report["cards"]
        self.assertEqual(card["status"], "fully_playable")
        self.assertEqual(card["trust_level"], "trusted")
        self.assertTrue(card["source_hash_match"])
        self.assertTrue(card["card_program_strict_capability_ready"])
        self.assertTrue(card["card_program_runtime_binding"]["compatible_ready"])
        self.assertFalse(card["unresolved"])

        game, source, _target = self._stage(80502802, active="A")
        self.assertFalse(self._offers(game, source))
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "activate"]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertFalse(program.requires_arbiter)
        self.assertTrue(_is_closed_effect_program(program))
        schema = owner.active_opponent_graveyard_entry_target_schema()
        schema["groups"][0]["controller_relation"] = "any"
        reduced = [c for c in program.capability_dependencies if c != "combat.goad.fixed_instruction"]
        for invalid in (
            replace(program, cost_schema={**program.cost_schema, "tap_source": False}),
            replace(program, handlers=[]),
            replace(program, effects=[{**program.effects[0], "controller": "B"}]),
            replace(program, effects=[{**program.effects[0], "goad": False}]),
            replace(program, target_schema=schema),
            replace(program, target_schema=owner.active_opponent_graveyard_entry_target_schema(supertypes_none=())),
            replace(program, capability_dependencies=reduced,
                    capability_closure=self.registry.closure(reduced, profile="commander_review").to_dict()),
        ):
            self.assertFalse(_is_closed_effect_program(invalid))

    def test_real_activation_pays_tap_waits_for_priority_and_exiles_at_end_step(self):
        game, source, target = self._stage(80502803)
        action, = self._offers(game, source)
        groups = action["target_schema"]["groups"]
        self.assertEqual([group["legal_refs"] for group in groups], [["B"], [target.ref]])

        def command(seat, ref):
            return {"action_id": action["id"], "pay": "auto", "targets": {"target_0": [seat], "target_1": [ref]}}

        before = authoritative_state_hash(game.state)
        for actor, opponent, card in (
            ("B", "B", target.ref), ("A", "C", target.ref), ("A", "B", "legendary-card"),
            ("A", "B", "foreign-card"),
        ):
            self.assertFalse(game.act(f"pilot:{actor}", command(opponent, card)).ok)
            self.assertEqual(authoritative_state_hash(game.state), before)
        result = game.act("pilot:A", command("B", target.ref))
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(game.state.cards[target.object_id].zone, "graveyard")
        ability, = game.state.stack
        self.assertEqual((ability.controller, list(ability.targets)), ("A", ["B", target.ref]))
        self.assertEqual(game.state.pending_decision.kind, "priority")
        self.resolve_top(game)
        entered = game.state.cards[target.object_id]
        self.assertEqual((entered.zone, entered.owner, entered.controller), ("battlefield", "A", "B"))
        self.assertIn("A", active_goading_players(game.engine, entered))
        self.assertIn("Haste", game.engine._effective_card_data(entered)["keywords"])
        delay, = [d for d in game.state.delayed_triggers if d.active]
        self.assertEqual((delay.controller, delay.condition), ("A", {"phase": "ending", "step": "end_step"}))
        self.until(game, lambda current: current.state.step == "end_step" and bool(current.state.stack))
        self.assertEqual(game.state.stack[-1].controller, "A")
        self.resolve_top(game)
        self.assertEqual(game.state.cards[target.object_id].zone, "exile")
        self.replay(game)

    def test_illegal_graveyard_target_at_resolution_keeps_the_paid_tap(self):
        game, source, target = self._stage(80502804)
        action, = self._offers(game, source)
        result = game.act("pilot:A", {
            "action_id": action["id"], "pay": "auto",
            "targets": {"target_0": ["B"], "target_1": [target.ref]},
        })
        self.assertTrue(result.ok, result.summary)
        game.engine.move_card(target.object_id, "exile", reason="response", semantic_events=True)
        self.checkpoint(game)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(game.state.cards[target.object_id].zone, "exile")
        self.assertFalse([d for d in game.state.delayed_triggers if d.active])
        self.replay(game)


if __name__ == "__main__":
    unittest.main()
