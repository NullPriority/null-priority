"""Neutral mechanic tests for tapping any number of untapped creatures to gain life.

Covers CR 118.12, 119.3, 119.6, 302.6, 608.2, 608.2c, 614.1, and 701.21a:
- compiler template parsing across parameterized life amounts (4, 2, one, etc.)
- fail-closed rejection of malformed specs, effects, and unsupported wording
- tapping 0 creatures (0 life gained, no life-gain event)
- tapping multiple creatures including summoning-sick creatures (CR 302.6)
- rejecting already-tapped, phased-out, non-creature, duplicate, missing, and
  opponent-controlled creatures atomically without partial state mutation
- life-gain replacement handling through the canonical life_change pipeline
- JSON state serialization round-trip preserving authoritative_state_hash
"""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.compiler.tap_any_number_creatures_gain_life_templates import (
    tap_any_number_creatures_gain_life_template,
)
from quorune.entity_models import CardInstance
from quorune.errors import GameRuleError
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.record_checkpoint import authoritative_state_hash
from quorune.rules.tap_any_number_creatures_gain_life import (
    DEPENDENCIES,
    FIELD,
    OPERATION,
    SPEC_FIELD,
    TEMPLATE,
    VERSION,
    TapAnyNumberCreaturesGainLifeSpec,
    eligible_untapped_creatures,
    parse_tap_any_number_creatures_gain_life_effect,
    resolve_tap_any_number_creatures_gain_life,
    tap_any_number_creatures_gain_life_effect,
    tap_any_number_creatures_gain_life_node_capabilities,
    tap_any_number_creatures_gain_life_runtime_dependencies,
)


CANONICAL_LINE = (
    "Tap any number of untapped creatures you control. "
    "You gain 4 life for each creature tapped this way."
)


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    controller: str,
    zone: str,
    *,
    tapped: bool = False,
    phased_out: bool = False,
    acquired_control_turn_count: int = 0,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"oracle:{object_id}",
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        phased_out=phased_out,
        acquired_control_turn_count=acquired_control_turn_count,
    )


def _make_state(
    *,
    cards: tuple[CardInstance, ...] = (),
    starting_life: int = 20,
    turn_count: int = 4,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=f"Player {seat}", life=starting_life)
        for seat in ("A", "B")
    }
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        if card.zone in players[card.controller].zones:
            players[card.controller].zones[card.zone].append(card.object_id)
    state = GameState(
        game_id="tap-gain-life-unit-game",
        config=GameConfig(),
        players=players,
        cards=card_map,
        deck_names={"A": "Deck A", "B": "Deck B"},
        commander_oracle_ids={"A": [], "B": []},
        turn_order=["A", "B"],
        current_turn=TurnEntry(turn_id=f"T{turn_count}", player="A"),
        last_normal_turn_player="A",
    )
    state.active_player = "A"
    state.phase = "precombat_main"
    state.step = "main"
    state.phase_index = 3
    state.turn_sequence = turn_count
    state.tap_state_event_version = 1
    return state


class _StubHost:
    def __init__(
        self,
        state: GameState,
        card_data: dict[str, dict[str, object]],
        *,
        replacement_effects: tuple[object, ...] = (),
    ) -> None:
        self.state = state
        self._card_data = card_data
        self.active_seats = tuple(state.players.keys())
        self.logs: list[dict[str, object]] = []
        self.replacement_effects = replacement_effects
        self.semantics = SimpleNamespace(
            runtime_handler_programs_for_oracle=lambda *args, **kwargs: ()
        )

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        return dict(self._card_data.get(card.object_id, {}))

    def _semantic_event_sources(self, *, zones: set[str] | None = None) -> list[CardInstance]:
        active_zones = zones or {"battlefield", "graveyard", "exile", "command", "stack"}
        return [
            card
            for card in self.state.cards.values()
            if card.zone in active_zones
            and (card.controller in self.active_seats or card.owner in self.active_seats)
        ]

    def apnap_order(self) -> tuple[str, ...]:
        return self.active_seats

    @staticmethod
    def _type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition("\u2014")
        supertypes_known = {"basic", "legendary", "snow", "world"}
        left_tokens = {tok.casefold() for tok in left.split() if tok.strip()}
        supertypes = left_tokens & supertypes_known
        types = left_tokens - supertypes
        subtypes = {tok.casefold() for tok in right.split() if tok.strip()}
        return types, subtypes, supertypes

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "message": message,
                "details": dict(details or {}),
                **kwargs,
            }
        )


def _scene(
    *,
    starting_life: int = 20,
    turn_count: int = 4,
    replacement_effects: tuple[object, ...] = (),
) -> tuple[_StubHost, list[CardInstance]]:
    c1 = _make_card("c-1", "C-1", "Untapped Creature 1", "A", "A", "battlefield", acquired_control_turn_count=turn_count)
    c2 = _make_card("c-2", "C-2", "Untapped Creature 2", "A", "A", "battlefield")
    c3 = _make_card("c-3", "C-3", "Untapped Creature 3", "A", "A", "battlefield")
    tapped = _make_card("t-1", "T-1", "Tapped Creature", "A", "A", "battlefield", tapped=True)
    phased = _make_card("p-1", "P-1", "Phased Creature", "A", "A", "battlefield", phased_out=True)
    artifact = _make_card("a-1", "A-1", "Untapped Artifact", "A", "A", "battlefield")
    opp = _make_card("o-1", "O-1", "Opponent Creature", "B", "B", "battlefield")
    card_data = {
        "c-1": {"type_line": "Creature \u2014 Elf"},
        "c-2": {"type_line": "Creature \u2014 Soldier"},
        "c-3": {"type_line": "Artifact Creature \u2014 Construct"},
        "t-1": {"type_line": "Creature \u2014 Bear"},
        "p-1": {"type_line": "Creature \u2014 Spirit"},
        "a-1": {"type_line": "Artifact"},
        "o-1": {"type_line": "Creature \u2014 Goblin"},
    }
    state = _make_state(
        cards=(c1, c2, c3, tapped, phased, artifact, opp),
        starting_life=starting_life,
        turn_count=turn_count,
    )
    host = _StubHost(state, card_data, replacement_effects=replacement_effects)
    return host, [c1, c2, c3]


class TapAnyNumberCreaturesGainLifeTests(unittest.TestCase):
    def test_spec_effect_and_dependencies_tap_any_number_creatures_gain_life(self) -> None:
        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)
        self.assertEqual(OPERATION, effect["op"])
        self.assertEqual(VERSION, effect[FIELD])
        spec = parse_tap_any_number_creatures_gain_life_effect(effect, expected_controller="$controller")
        self.assertEqual(TapAnyNumberCreaturesGainLifeSpec(life_per_creature=4), spec)
        self.assertEqual(spec, TapAnyNumberCreaturesGainLifeSpec.from_dict(spec.to_dict()))
        self.assertEqual(DEPENDENCIES, tap_any_number_creatures_gain_life_node_capabilities((effect,)))
        self.assertEqual((), tap_any_number_creatures_gain_life_node_capabilities((effect,), {"count": 1}))

        program = SimpleNamespace(
            event="resolve",
            active_zone="stack",
            cost_schema=None,
            target_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=(effect,),
        )
        self.assertEqual(DEPENDENCIES, tap_any_number_creatures_gain_life_runtime_dependencies(program))

        for bad in (
            {"life_per_creature": 0},
            {"life_per_creature": -2},
            {"life_per_creature": True},
            {"life_per_creature": 4, "controller": ""},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                TapAnyNumberCreaturesGainLifeSpec(**bad)

        for bad_effect in (
            {**effect, "extra": 1},
            {**effect, FIELD: 2},
            {**effect, "op": "other"},
            {**effect, SPEC_FIELD: {"controller": "$controller", "life_per_creature": 0}},
        ):
            with self.subTest(bad_effect=bad_effect), self.assertRaises(ValueError):
                parse_tap_any_number_creatures_gain_life_effect(bad_effect)

    def test_compiler_parameterizes_and_fails_closed_tap_any_number_creatures_gain_life(self) -> None:
        cases = (
            (CANONICAL_LINE, 4),
            (
                "Tap any number of untapped creatures you control. "
                "You gain 2 life for each creature tapped this way.",
                2,
            ),
            (
                "Tap any number of untapped creatures you control. "
                "You gain three life for each creature tapped this way",
                3,
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                compiled = tap_any_number_creatures_gain_life_template(text)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(TEMPLATE, template_id)
                self.assertIsNone(target_schema)
                self.assertEqual(1, len(effects))
                self.assertEqual(expected, effects[0][SPEC_FIELD]["life_per_creature"])
                self.assertTrue(mechanics)

        self.assertIsNone(tap_any_number_creatures_gain_life_template(CANONICAL_LINE, source_is_permanent=True))
        for bad in (
            "Tap any number of creatures you control. You gain 4 life for each creature tapped this way.",
            "Tap any number of untapped creatures an opponent controls. You gain 4 life for each creature tapped this way.",
            "Tap any number of untapped artifacts you control. You gain 4 life for each artifact tapped this way.",
            "Tap any number of untapped creatures you control. You gain X life for each creature tapped this way.",
            "Tap any number of untapped creatures you control. You gain 0 life for each creature tapped this way.",
            "Tap any number of untapped creatures you control. You gain 4 life for each creature tapped this way and draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(tap_any_number_creatures_gain_life_template(bad))

    def test_tap_zero_creatures_gains_no_life_tap_any_number_creatures_gain_life(self) -> None:
        host, creatures = _scene(starting_life=20)
        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)
        before_hash = authoritative_state_hash(host.state)

        result = resolve_tap_any_number_creatures_gain_life(
            host,
            effect,
            actor="A",
            selected_refs=(),
            source_ref="S-1",
            reason="unit-zero",
        )
        self.assertEqual((), result.tapped_refs)
        self.assertEqual(0, result.requested_life)
        self.assertEqual(0, result.gained_life)
        self.assertFalse(result.replaced)
        self.assertEqual(20, host.state.players["A"].life)
        self.assertTrue(all(not c.tapped for c in creatures))
        self.assertEqual([], host.logs)
        self.assertEqual(before_hash, authoritative_state_hash(host.state))

    def test_tap_multiple_and_summoning_sick_tap_any_number_creatures_gain_life(self) -> None:
        host, creatures = _scene(starting_life=17, turn_count=4)
        eligible = eligible_untapped_creatures(host, "A")
        self.assertEqual([c.ref for c in creatures], [c.ref for c in eligible])
        self.assertEqual(host.state.turn_sequence, eligible[0].acquired_control_turn_count)

        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)
        with patch("quorune.rules.tap_any_number_creatures_gain_life.dispatch_tap_state_group") as mock_dispatch:
            result = resolve_tap_any_number_creatures_gain_life(
                host,
                effect,
                actor="A",
                selected_refs=[c.ref for c in creatures],
                source_ref="S-1",
                reason="unit-three",
            )
        mock_dispatch.assert_called_once()
        self.assertEqual(("C-1", "C-2", "C-3"), result.tapped_refs)
        self.assertEqual(12, result.requested_life)
        self.assertEqual(12, result.gained_life)
        self.assertFalse(result.replaced)
        self.assertEqual(29, host.state.players["A"].life)
        self.assertTrue(all(c.tapped for c in creatures))
        self.assertEqual(3, sum(1 for row in host.logs if row["code"] == "effect.tap"))
        self.assertEqual(1, sum(1 for row in host.logs if row["code"] == "effect.life"))

        expected_hash = authoritative_state_hash(host.state)
        reloaded = GameState.from_dict(json.loads(json.dumps(host.state.to_dict())))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))

    def test_rejects_invalid_selections_atomically_tap_any_number_creatures_gain_life(self) -> None:
        host, creatures = _scene(starting_life=20)
        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)
        before_hash = authoritative_state_hash(host.state)

        for bad_refs in (
            ("C-1", "T-1"),   # already tapped
            ("C-1", "O-1"),   # opponent controlled
            ("C-1", "P-1"),   # phased out
            ("C-1", "A-1"),   # non-creature artifact
            ("C-1", "C-1"),   # duplicate
            ("C-1", "MISSING"),
        ):
            with self.subTest(bad_refs=bad_refs), self.assertRaises(GameRuleError):
                resolve_tap_any_number_creatures_gain_life(
                    host,
                    effect,
                    actor="A",
                    selected_refs=bad_refs,
                    source_ref="S-1",
                )
            self.assertEqual(before_hash, authoritative_state_hash(host.state))
            self.assertTrue(all(not c.tapped for c in creatures))
            self.assertEqual(20, host.state.players["A"].life)

    def test_life_gain_replacement_applied_tap_any_number_creatures_gain_life(self) -> None:
        host, creatures = _scene(starting_life=20)
        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)

        def _fake_apply(
            _host: object,
            actor: str,
            amount: int,
            *,
            source_ref: str | None,
            reason: str,
            life_replacement_selections: object = (),
        ) -> int:
            del source_ref, reason, life_replacement_selections
            # Simulate a doubling life-gain replacement effect.
            doubled = amount * 2
            _host.state.players[actor].life += doubled
            return doubled

        with (
            patch("quorune.rules.tap_any_number_creatures_gain_life.dispatch_tap_state_group"),
            patch(
                "quorune.rules.tap_any_number_creatures_gain_life._apply_life_gain_with_replacements",
                side_effect=_fake_apply,
            ),
        ):
            result = resolve_tap_any_number_creatures_gain_life(
                host,
                effect,
                actor="A",
                selected_refs=(creatures[0].ref, creatures[1].ref),
                source_ref="S-1",
                reason="unit-replaced",
            )
        self.assertEqual(8, result.requested_life)
        self.assertEqual(16, result.gained_life)
        self.assertTrue(result.replaced)
        self.assertEqual(36, host.state.players["A"].life)

    def test_prepare_complete_subset_choice_tap_any_number_creatures_gain_life(self) -> None:
        from quorune.rules.tap_any_number_creatures_gain_life import (
            complete_tap_any_number_creatures_gain_life,
            prepare_tap_any_number_creatures_gain_life,
        )
        from quorune.semantic_choices.model import SemanticChoiceError

        host, creatures = _scene(starting_life=20)
        effect = tap_any_number_creatures_gain_life_effect(life_per_creature=4)
        ctx = SimpleNamespace(actor="A", stack_label="Harmony of Nature", source_ref="S-harm")
        query = SimpleNamespace(active_seats=("A", "B"))

        prep = prepare_tap_any_number_creatures_gain_life(host, effect, ctx)
        self.assertIsNotNone(prep.request)
        schema = prep.request.choice.choice_schema()
        self.assertEqual("selected_refs", schema["field"])
        self.assertEqual(0, schema["minimum"])
        self.assertTrue(schema["optional"])
        self.assertEqual([c.ref for c in creatures], schema["legal_refs"])

        # Choosing 0 or a valid subset both emit valid DomainEffectIntent.
        for choice in ([], [creatures[0].ref, creatures[2].ref]):
            completion = complete_tap_any_number_creatures_gain_life(
                host,
                SimpleNamespace(effect=prep.continuation_effect),
                {"selected_refs": choice},
                query,
            )
            (intent,) = completion.intents
            self.assertEqual(tuple(choice), intent.effect["selected_refs"])

        # Duplicate, ineligible, non-string, and inactive actor fail closed.
        for bad in (
            [creatures[0].ref, creatures[0].ref],
            ["foreign-or-missing"],
            [123],
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(SemanticChoiceError):
                    complete_tap_any_number_creatures_gain_life(
                        host,
                        SimpleNamespace(effect=prep.continuation_effect),
                        {"selected_refs": bad},
                        query,
                    )
        with self.assertRaises(SemanticChoiceError):
            complete_tap_any_number_creatures_gain_life(
                host,
                SimpleNamespace(effect=prep.continuation_effect),
                {"selected_refs": []},
                SimpleNamespace(active_seats=("B",)),
            )

        # Empty candidate set auto-continues with selected_refs=().
        empty_host, _ = _scene(starting_life=20)
        empty_host.state.cards.clear()
        auto_prep = prepare_tap_any_number_creatures_gain_life(empty_host, effect, ctx)
        self.assertIsNone(auto_prep.request)
        self.assertIsNotNone(auto_prep.auto_continue)
        self.assertEqual((), auto_prep.preparation_intents[0].effect["selected_refs"])


class TapAnyNumberCreaturesGainLifeCatalogActionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os
        from pathlib import Path
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db_path = Path(os.environ["MTG_CARD_DB"]) if os.environ.get("MTG_CARD_DB") else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Tap any number creatures gain life",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def _pass_priority_until_non_priority(self, game, *, max_steps: int = 20):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            decision = (game.packet(principal, full=True) or {}).get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return principal, decision
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def test_e2e_catalog_action_tap_multiple_privacy_and_rollback_tap_any_number_creatures_gain_life(self) -> None:
        from common import packet_without_decision_capability

        cases = (
            ("Harmony of Nature", ("Forest", "Plains", "Plains"), 8060311, "sentinel-hand-harmony-8c3a"),
            ("Marshaling the Troops", ("Forest", "Plains"), 8060312, "sentinel-hand-marshal-8c3b"),
        )
        for card_name, lands, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-tap-land-{seed}-{idx}")
                bear_ready = self.add(game.engine, "Grizzly Bears", seat="A", ref=f"e2e-tap-ready-{seed}")
                bear_ready.tapped = False
                bear_ready.acquired_control_turn_count = -1
                bear_sick = self.add(game.engine, "Grizzly Bears", seat="A", ref=f"e2e-tap-sick-{seed}")
                bear_sick.tapped = False
                bear_sick.acquired_control_turn_count = game.state.turn_sequence
                bear_tapped = self.add(game.engine, "Grizzly Bears", seat="A", ref=f"e2e-tap-already-{seed}")
                bear_tapped.tapped = True
                opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-tap-opp-{seed}")
                opp_bear.tapped = False
                secret_hand = self.add(game.engine, "Plains", seat="A", zone="hand", ref=sentinel_ref)
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-tap-spell-{seed}")
                self.prepare(game)

                programs = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                life_before = game.state.players["A"].life
                cast_action = self._find_cast_action(game, "A", spell.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                self.assertEqual(principal, "pilot:A")
                self.assertEqual(decision["kind"], "semantic.choice")
                self.assertEqual(decision["ctx"]["operation"], OPERATION)
                choice_schema = decision["legal_actions"][0]["choice_schema"]
                self.assertEqual(choice_schema["field"], "selected_refs")
                self.assertEqual(set(choice_schema["legal_refs"]), {bear_ready.ref, bear_sick.ref})
                self.assertNotIn(bear_tapped.ref, choice_schema["legal_refs"])
                self.assertNotIn(opp_bear.ref, choice_schema["legal_refs"])
                self.assertNotIn(sentinel_ref, choice_schema["legal_refs"])

                # Privacy sentinel in A's hand never leaks to non-actor seats.
                for non_actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_actor, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                # Negative rollback: wrong actor, already tapped, opponent creature, and duplicates fail closed.
                before_choice_hash = authoritative_state_hash(game.state)
                for bad_principal, bad_payload in (
                    ("pilot:B", {"a": "choose", "selected_refs": [bear_ready.ref]}),
                    ("pilot:A", {"a": "choose", "selected_refs": [bear_ready.ref, bear_tapped.ref]}),
                    ("pilot:A", {"a": "choose", "selected_refs": [bear_ready.ref, opp_bear.ref]}),
                    ("pilot:A", {"a": "choose", "selected_refs": [bear_ready.ref, bear_ready.ref]}),
                ):
                    with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                        bad_res = game.act(bad_principal, bad_payload)
                        self.assertFalse(bad_res.ok)
                        self.assertEqual(authoritative_state_hash(game.state), before_choice_hash)

                choose_res = game.act("pilot:A", {"a": "choose", "selected_refs": [bear_ready.ref, bear_sick.ref]})
                self.assertTrue(choose_res.ok, choose_res.summary)

                # Re-read from game.state.cards after negative rollback restored a snapshot.
                self.assertTrue(game.state.cards[bear_ready.object_id].tapped)
                self.assertTrue(game.state.cards[bear_sick.object_id].tapped)
                self.assertFalse(game.state.cards[opp_bear.object_id].tapped)
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                self.assertEqual(game.state.cards[spell.object_id].zone, "graveyard")
                self.assertEqual(game.state.players["A"].life, life_before + 8)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_tap_zero_gains_zero_life_tap_any_number_creatures_gain_life(self) -> None:
        game = self.session(8060313)
        for idx, land in enumerate(("Forest", "Plains")):
            self.add(game.engine, land, seat="A", ref=f"e2e-tap0-land-{idx}")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="e2e-tap0-bear")
        bear.tapped = False
        spell = self._add_or_skip(game, "Marshaling the Troops", seat="A", zone="hand", ref="e2e-tap0-spell")
        self.prepare(game)

        life_before = game.state.players["A"].life
        cast_action = self._find_cast_action(game, "A", spell.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        principal, decision = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(decision["kind"], "semantic.choice")
        choose_res = game.act("pilot:A", {"a": "choose", "selected_refs": []})
        self.assertTrue(choose_res.ok, choose_res.summary)
        self.assertFalse(game.state.cards[bear.object_id].tapped)
        self.assertEqual(game.state.players["A"].life, life_before)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
