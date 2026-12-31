"""Focused tests for neutral player-attacks-opponent Treasure triggers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from unittest.mock import patch

from fixture_db_support import build_fixture_card_database
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.attack_batch_model import (
    DIRECT_PLAYER_ATTACK_EVENT,
    direct_player_attack_condition,
)
from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
from quorune.attack_transition_model import (
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
)
from quorune.compiler.opponent_attack_treasure_trigger_templates import (
    opponent_attack_treasure_body,
    opponent_attack_treasure_result,
    opponent_attack_treasure_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.fixed_token_production import treasure_token_effect
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules import opponent_attack_treasure_trigger as owner
from quorune.rules.attack_batches import (
    declared_attack_groups,
    direct_player_attack_facts,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.team_combat import TeamCombat
from quorune.session import CommanderSession
from quorune.team import TeamLedger
from quorune.trigger_discovery import _semantic_condition_actual
from quorune.util import stable_json


EXACT_BODY = "that attacking player creates a Treasure token."
EXACT_BODY_WITH_REMINDER = (
    'that attacking player creates a Treasure token. '
    '(It\'s an artifact with "{T}, Sacrifice this token: '
    'Add one mana of any color.")'
)
EXACT_FULL = (
    "Whenever a player attacks one or more of your opponents, "
    f"{EXACT_BODY}"
)
EXACT_FULL_WITH_REMINDER = (
    "Whenever a player attacks one or more of your opponents, "
    f"{EXACT_BODY_WITH_REMINDER}"
)
ADDITIONAL_TREASURE_REPLACEMENT = (
    "If you would create one or more Treasure tokens, instead create those "
    "tokens plus an additional Treasure token."
)

SYNTHETIC_FIXTURE_CARDS = (
    {
        "oracle_id": "fixture:treasure-attack-observer",
        "name": "Constructed Treasure Observer",
        "mana_cost": "{2}{R}{G}",
        "cmc": 4.0,
        "type_line": "Legendary Creature \u2014 Human Warrior",
        "oracle_text": f"{EXACT_FULL}\n{ADDITIONAL_TREASURE_REPLACEMENT}",
        "colors": ["G", "R"],
        "color_identity": ["G", "R"],
        "keywords": [],
        "layout": "normal",
        "power": "2",
        "toughness": "2",
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:treasure-raider",
        "name": "Constructed Raider",
        "mana_cost": "{1}{R}",
        "cmc": 2.0,
        "type_line": "Creature \u2014 Human",
        "oracle_text": "",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "layout": "normal",
        "power": "2",
        "toughness": "2",
        "produced_mana": [],
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "fixture:private-sentinel",
        "name": "Constructed Secret Relic",
        "mana_cost": "{3}",
        "cmc": 3.0,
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
)


def _make_binding(**overrides) -> SimpleNamespace:
    defaults = {
        "event": SimpleNamespace(value=DIRECT_PLAYER_ATTACK_EVENT),
        "active_zone": "battlefield",
        "variant": owner.VARIANT,
        "event_condition": owner.opponent_attack_treasure_condition(),
        "public_state_condition": None,
        "body": EXACT_BODY,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:treasure-attack-observer:trigger:front:n1",
        "oracle_id": "fixture:treasure-attack-observer",
        "ability_id": "trigger:front:n1",
        "active_zone": "battlefield",
        "event": DIRECT_PLAYER_ATTACK_EVENT,
        "event_condition": owner.opponent_attack_treasure_condition(),
        "effects": (owner.opponent_attack_treasure_effect(),),
        "handlers": (),
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, owner.ONE_OR_MORE_COVERAGE),
        "capability_dependencies": owner.DEPENDENCIES,
        "provenance": {"template_id": owner.TEMPLATE},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _aggregation_key(program: SimpleNamespace, source_logical_id: str, context: dict) -> str:
    scope = owner.opponent_attack_treasure_aggregation_scope(program, context)
    return hashlib.sha256(
        stable_json(
            {
                "event": program.event,
                "event_id": context.get("event_id"),
                **scope,
                "source_logical_object_id": source_logical_id,
                "source_ability_id": program.key,
            }
        ).encode("utf-8")
    ).hexdigest()


def _make_attack_event(
    *,
    active_player: str,
    assignments: tuple[tuple[str, str, AttackRecipient], ...],
    shared_attacking: tuple[str, ...] = (),
    shared_defending: tuple[str, ...] = (),
) -> AttackTransitionEvent:
    participants = tuple(
        sorted(
            (
                AttackTransitionParticipant(
                    object_id=obj_id,
                    logical_object_id=f"lid-{obj_id}",
                    reference=f"ref-{obj_id}",
                    controller=ctrl,
                    is_creature=True,
                    power=2,
                )
                for obj_id, ctrl, _ in assignments
            ),
            key=lambda p: (p.reference, p.object_id),
        )
    )
    attack_assignments = tuple(
        sorted(
            (
                AttackTransitionAssignment(
                    attacker_object_id=obj_id,
                    recipient=recipient,
                )
                for obj_id, _, recipient in assignments
            ),
            key=lambda a: (f"ref-{a.attacker_object_id}", a.attacker_object_id),
        )
    )
    shared = (
        TeamCombat(attacking=shared_attacking, defending=shared_defending, shared=True)
        if shared_attacking
        else None
    )
    return AttackTransitionEvent.create(
        turn_sequence=1,
        priority_epoch=0,
        active_player=active_player,
        participants=participants,
        assignments=attack_assignments,
        shared_combat=shared,
    )


class OpponentAttackTreasureCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_exact_template_matches_with_and_without_reminder(self) -> None:
        expected = owner.opponent_attack_treasure_effect()
        self.assertEqual("create_token", expected["op"])
        self.assertEqual("$context.player", expected["controller"])
        self.assertEqual(1, expected["quantity"])
        self.assertEqual("Treasure Token", expected["name"])
        self.assertEqual(1, expected[owner.FIELD])

        for text in (
            EXACT_FULL,
            EXACT_FULL_WITH_REMINDER,
            EXACT_FULL_WITH_REMINDER.replace("It's", "It\u2019s"),
            f"  {EXACT_FULL.upper()}  ",
        ):
            with self.subTest(text=text):
                compiled = opponent_attack_treasure_template(text, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(owner.TEMPLATE, template_id)
                self.assertEqual((expected,), effects)
                self.assertIsNone(target_schema)
                self.assertEqual(owner.CORE_MECHANICS, mechanics)

        body_compiled = opponent_attack_treasure_body(EXACT_BODY)
        self.assertIsNotNone(body_compiled)
        self.assertEqual(opponent_attack_treasure_body(EXACT_BODY_WITH_REMINDER), body_compiled)

    def test_result_adapter_accepts_only_closed_direct_player_attack_binding(self) -> None:
        binding = _make_binding()
        result = opponent_attack_treasure_result(binding, EXACT_BODY)
        self.assertIsNotNone(result)
        compiled, requires_current = result
        self.assertFalse(requires_current)
        self.assertEqual(owner.TEMPLATE, compiled[0])

        wrong_cond = direct_player_attack_condition("opponent_attacks_controller")
        for bad_binding in (
            _make_binding(event=SimpleNamespace(value="creature.attacks")),
            _make_binding(active_zone="graveyard"),
            _make_binding(variant="opponent_attacks_controller", event_condition=wrong_cond),
            _make_binding(event_condition=wrong_cond),
            _make_binding(event_condition="not-a-mapping"),
            _make_binding(public_state_condition={"kind": "public_fact_at_least"}),
            _make_binding(body=EXACT_BODY_WITH_REMINDER),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(opponent_attack_treasure_result(bad_binding, EXACT_BODY))
        self.assertIsNone(opponent_attack_treasure_result(None, EXACT_BODY))

    def test_nearby_wordings_fail_closed(self) -> None:
        negatives = (
            "",
            "   ",
            EXACT_FULL.replace("a player", "an opponent"),
            EXACT_FULL.replace("one or more of your opponents", "you"),
            EXACT_FULL.replace("one or more of your opponents", "one of your opponents"),
            EXACT_FULL.replace("one or more of your opponents", "a player"),
            EXACT_FULL.replace("that attacking player creates", "you create"),
            EXACT_FULL.replace("that attacking player creates", "that player creates"),
            EXACT_FULL.replace("a Treasure token", "a tapped Treasure token"),
            EXACT_FULL.replace("a Treasure token", "two Treasure tokens"),
            EXACT_FULL.replace("a Treasure token", "a Gold token"),
            EXACT_FULL.replace("a Treasure token", "a Clue token"),
            EXACT_FULL.replace("a Treasure token", "a Food token"),
            EXACT_FULL.replace("creates", "may create"),
            f"{EXACT_FULL[:-1]} for each opponent they attacked.",
            f"{EXACT_FULL} You draw a card.",
            f"{EXACT_FULL} (It works.)",
            f"{EXACT_FULL_WITH_REMINDER} You gain 1 life.",
            EXACT_FULL.replace(
                "that attacking player",
                "if you control an artifact, that attacking player",
            ),
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(opponent_attack_treasure_template(text))
        self.assertIsNone(opponent_attack_treasure_template(EXACT_FULL, source_is_permanent=False))
        self.assertIsNone(opponent_attack_treasure_template(None))  # type: ignore[arg-type]
        self.assertIsNone(opponent_attack_treasure_body(None))  # type: ignore[arg-type]

    def test_reused_dependencies_trusted_and_program_closure_enforced(self) -> None:
        reused = tuple(dep for dep in owner.DEPENDENCIES if dep != owner.CAPABILITY)
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = self.registry.closure(reused, profile=profile)
            self.assertTrue(closure.trusted, (profile, closure.blockers))
            self.assertEqual((), closure.blockers, profile)

        caps = owner.opponent_attack_treasure_node_capabilities(
            effects=(owner.opponent_attack_treasure_effect(),),
            target_schema=None,
            mechanic_ids=owner.CORE_MECHANICS,
        )
        self.assertTrue(set(owner.DEPENDENCIES).issubset(caps))
        self.assertEqual(
            (),
            owner.opponent_attack_treasure_node_capabilities(
                effects=(owner.opponent_attack_treasure_effect(),),
                target_schema={"count": 1},
                mechanic_ids=owner.CORE_MECHANICS,
            ),
        )
        self.assertEqual(
            (),
            owner.opponent_attack_treasure_node_capabilities(
                effects=(owner.opponent_attack_treasure_effect(),),
                target_schema=None,
                mechanic_ids=owner.CORE_MECHANICS,
                cost_schema={"tap": True},
            ),
        )
        self.assertEqual(
            (),
            owner.opponent_attack_treasure_node_capabilities(
                effects=(owner.opponent_attack_treasure_effect(),),
                target_schema=None,
                mechanic_ids=(),
            ),
        )

        valid = _make_program()
        self.assertTrue(owner.is_opponent_attack_treasure_program(valid))
        self.assertTrue(owner.is_closed_opponent_attack_treasure_program(valid))
        self.assertTrue(
            set(owner.DEPENDENCIES).issubset(
                owner.opponent_attack_treasure_program_dependencies(valid)
            )
        )

        missing_cap = _make_program(
            capability_dependencies=tuple(
                dep for dep in owner.DEPENDENCIES if dep != owner.CAPABILITY
            )
        )
        self.assertFalse(owner.is_closed_opponent_attack_treasure_program(missing_cap))

        base_eff = owner.opponent_attack_treasure_effect()
        wrong_cond = direct_player_attack_condition("opponent_attacks_controller")
        for mutation in (
            {"event": "creature.attacks"},
            {"active_zone": "graveyard"},
            {"ability_id": "spell:front:n1"},
            {"event_condition": wrong_cond},
            {"event_condition": None},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"handlers": ({"handler_id": "extra"},)},
            {"trigger_limit": 1},
            {"destination": "hand"},
            {"coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE,)},
            {"coverage": (owner.ONE_OR_MORE_COVERAGE,)},
            {"coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, owner.ONE_OR_MORE_COVERAGE, "intervening_condition")},
            {"effects": (base_eff, {"op": "draw", "count": 1})},
            {"effects": ({**base_eff, "quantity": 2},)},
            {"effects": ({**base_eff, "controller": "$controller"},)},
            {"effects": ({**base_eff, "tapped": True},)},
            {"effects": ({**base_eff, "name": "Gold Token"},)},
            {"effects": ({**base_eff, owner.FIELD: 2},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.opponent_attack_treasure_program_dependencies(
                        _make_program(**mutation)
                    )

    def test_coalescing_scope_and_team_opponent_filtering(self) -> None:
        program = _make_program()
        # Same attacking player hitting two opponents in one combat declaration coalesces.
        key_bc = _aggregation_key(program, "lid-src", {"player": "B", "defender": "C"})
        key_bd = _aggregation_key(program, "lid-src", {"player": "B", "defender": "D"})
        self.assertEqual(key_bc, key_bd)

        # Different attacking players in the same shared combat stay distinct.
        key_cc = _aggregation_key(program, "lid-src", {"player": "C", "defender": "D"})
        self.assertNotEqual(key_bc, key_cc)

        # Unrelated direct-player-attack program receives empty scope.
        unrelated = _make_program(
            provenance={"template_id": "other-template"},
            capability_dependencies=("trigger.event.direct_player_attack",),
            effects=({"op": "draw", "player": "$controller", "count": 1},),
        )
        self.assertEqual({}, owner.opponent_attack_treasure_aggregation_scope(unrelated, {"player": "B"}))

        with self.assertRaises(ValueError):
            owner.opponent_attack_treasure_aggregation_scope(program, {"player": ""})

        # Verify defender_is_source_opponent matches FFA and 2HG teams.
        cond = owner.opponent_attack_treasure_condition()
        source_a = SimpleNamespace(controller="A")
        ffa_host = SimpleNamespace(
            state=SimpleNamespace(players={s: SimpleNamespace() for s in "ABCD"}, config=None)
        )
        self.assertTrue(_semantic_condition_actual(ffa_host, cond, source=source_a, context={"defender": "B"}))
        self.assertTrue(_semantic_condition_actual(ffa_host, cond, source=source_a, context={"defender": "C"}))
        self.assertFalse(_semantic_condition_actual(ffa_host, cond, source=source_a, context={"defender": "A"}))

        two_hg_ledger = TeamLedger(pairs=(("A", "B"), ("C", "D")))
        teams_host = SimpleNamespace(
            state=SimpleNamespace(players={s: SimpleNamespace() for s in "ABCD"}, config=None)
        )
        with patch("quorune.team.TeamLedger.read", return_value=two_hg_ledger):
            self.assertFalse(_semantic_condition_actual(teams_host, cond, source=source_a, context={"defender": "B"}))
            self.assertTrue(_semantic_condition_actual(teams_host, cond, source=source_a, context={"defender": "C"}))

        # Verify qualifying_attacking_players over AttackTransitionEvent in FFA and 2HG.
        ffa_ledger = TeamLedger.read(ffa_host.state)
        multi_opp = _make_attack_event(
            active_player="B",
            assignments=(
                ("r1", "B", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
                ("r2", "B", AttackRecipient(AttackRecipientKind.PLAYER, "D", "D")),
            ),
        )
        self.assertEqual(2, len(direct_player_attack_facts(declared_attack_groups(multi_opp), None)))
        self.assertEqual(("B",), owner.qualifying_attacking_players(multi_opp, controller="A", team_ledger=ffa_ledger))

        self_only = _make_attack_event(
            active_player="B",
            assignments=(
                ("r1", "B", AttackRecipient(AttackRecipientKind.PLAYER, "A", "A")),
            ),
        )
        self.assertEqual((), owner.qualifying_attacking_players(self_only, controller="A", team_ledger=ffa_ledger))

        self_and_opp = _make_attack_event(
            active_player="B",
            assignments=(
                ("r1", "B", AttackRecipient(AttackRecipientKind.PLAYER, "A", "A")),
                ("r2", "B", AttackRecipient(AttackRecipientKind.PLAYER, "D", "D")),
            ),
        )
        self.assertEqual(("B",), owner.qualifying_attacking_players(self_and_opp, controller="A", team_ledger=ffa_ledger))

        walker_only = _make_attack_event(
            active_player="B",
            assignments=(
                ("r1", "B", AttackRecipient(AttackRecipientKind.PLANESWALKER, "pw-c", "C", "lid-pw-c")),
            ),
        )
        self.assertEqual((), direct_player_attack_facts(declared_attack_groups(walker_only), None))
        self.assertEqual((), owner.qualifying_attacking_players(walker_only, controller="A", team_ledger=ffa_ledger))

        ctrl_attacks = _make_attack_event(
            active_player="A",
            assignments=(
                ("r1", "A", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                ("r2", "A", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
            ),
        )
        self.assertEqual(("A",), owner.qualifying_attacking_players(ctrl_attacks, controller="A", team_ledger=ffa_ledger))

        # 2-team shared combat (A, B) vs (C, D) with third-party observer A:
        # C and D both attack opposing side B in one shared combat declaration.
        shared_ledger = TeamLedger(alliances=(("A",), ("B",), ("C", "D")))
        shared_evt = _make_attack_event(
            active_player="C",
            assignments=(
                ("r1", "C", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                ("r2", "D", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
            ),
            shared_attacking=("C", "D"),
            shared_defending=("B",),
        )
        self.assertEqual(
            ("C", "D"),
            owner.qualifying_attacking_players(shared_evt, controller="A", team_ledger=shared_ledger),
        )


class OpponentAttackTreasureNativeTests(InheritedNativeFixture, unittest.TestCase):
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
        custom_path = folder / "neutral-opponent-attack-treasure.json"
        custom_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source": "Synthetic neutral opponent-attack Treasure fixture",
                    "cards": list(SYNTHETIC_FIXTURE_CARDS),
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        cls.db = build_fixture_card_database(
            folder,
            "opponent-attack-treasure.sqlite3",
            (base_path, custom_path),
        )
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Opponent attack Treasure",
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

    def _treasures_for(self, game, seat: str) -> list:
        return [
            card
            for card in game.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == seat
            and card.is_token
            and card.printed_name == "Treasure Token"
        ]

    def _bind_host(self, game, program):
        return SimpleNamespace(
            semantics={program.key: program},
            seats=game.engine.seats,
            active_seats=game.engine.active_seats,
            state=game.state,
            semantic_program_is_current_trusted=lambda p: p is program,
        )

    def _make_item(
        self,
        program,
        *,
        controller: str,
        attacker: str,
        defender: str,
        kind: str = "triggered_ability",
        copied_from_stack: str | None = None,
        attacker_count: int = 1,
        currently_resolving: bool = True,
        targets: tuple = (),
        event: str = DIRECT_PLAYER_ATTACK_EVENT,
        ref: str = "stack-item-1",
    ) -> SimpleNamespace:
        context = {
            "event": event,
            "player": attacker,
            "defender": defender,
            "attacker_count": attacker_count,
            "currently_resolving": currently_resolving,
        }
        if copied_from_stack is not None:
            context["copied_from_stack"] = copied_from_stack
        return SimpleNamespace(
            ref=ref,
            kind=kind,
            controller=controller,
            semantic_key=program.key,
            context=context,
            targets=targets,
        )

    def test_binding_contract_and_copy_and_fail_closed(self) -> None:
        game = self.session(2026122911)
        program = _make_program()
        host = self._bind_host(game, program)
        raw = owner.opponent_attack_treasure_effect()
        expected = {**treasure_token_effect(1), "controller": "B"}

        # Opponent B attacks opponent C -> Treasure for B.
        self.assertEqual(
            expected,
            owner.bind_opponent_attack_treasure_token(
                host, self._make_item(program, controller="A", attacker="B", defender="C"), raw
            ),
        )
        # Controller A attacks opponent B -> Treasure for A.
        self.assertEqual(
            {**treasure_token_effect(1), "controller": "A"},
            owner.bind_opponent_attack_treasure_token(
                host, self._make_item(program, controller="A", attacker="A", defender="B"), raw
            ),
        )
        # Stack copy preserves attacking-player recipient.
        self.assertEqual(
            expected,
            owner.bind_opponent_attack_treasure_token(
                host,
                self._make_item(
                    program,
                    controller="A",
                    attacker="B",
                    defender="C",
                    kind="triggered_ability_copy",
                    copied_from_stack="stack-orig-1",
                    ref="stack-copy-1",
                ),
                raw,
            ),
        )

        # Attacking player already eliminated -> returns None cleanly.
        game.state.players["D"].in_game = False
        self.assertIsNone(
            owner.bind_opponent_attack_treasure_token(
                self._bind_host(game, program),
                self._make_item(program, controller="A", attacker="D", defender="C"),
                raw,
            )
        )
        # Defending player eliminated after trigger -> attacking player still gets Treasure!
        self.assertEqual(
            expected,
            owner.bind_opponent_attack_treasure_token(
                self._bind_host(game, program),
                self._make_item(program, controller="A", attacker="B", defender="D"),
                raw,
            ),
        )
        game.state.players["D"].in_game = True

        # Fail-closed negatives.
        for bad_item, bad_raw in (
            (self._make_item(program, controller="A", attacker="B", defender="A"), raw),
            (self._make_item(program, controller="A", attacker="B", defender="C", attacker_count=0), raw),
            (self._make_item(program, controller="A", attacker="B", defender="C", currently_resolving=False), raw),
            (self._make_item(program, controller="A", attacker="B", defender="C", targets=("t1",)), raw),
            (self._make_item(program, controller="A", attacker="B", defender="C", event="creature.attacks"), raw),
            (
                self._make_item(
                    program,
                    controller="A",
                    attacker="B",
                    defender="C",
                    kind="triggered_ability_copy",
                    copied_from_stack="same",
                    ref="same",
                ),
                raw,
            ),
            (self._make_item(program, controller="A", attacker="B", defender="C"), {**raw, "quantity": 2}),
        ):
            with self.subTest(bad_item=bad_item, bad_raw=bad_raw):
                with self.assertRaises(ValueError):
                    owner.bind_opponent_attack_treasure_token(host, bad_item, bad_raw)

        # Untrusted program fails closed.
        untrusted_host = SimpleNamespace(
            semantics={program.key: program},
            seats=game.engine.seats,
            active_seats=game.engine.active_seats,
            state=game.state,
            semantic_program_is_current_trusted=lambda _p: False,
        )
        with self.assertRaises(ValueError):
            owner.bind_opponent_attack_treasure_token(
                untrusted_host,
                self._make_item(program, controller="A", attacker="B", defender="C"),
                raw,
            )

    def test_multiplayer_replacement_privacy_rollback_and_replay(self) -> None:
        game = self.session(2026122912)
        observer = self.add(game.engine, "Constructed Treasure Observer", seat="A", ref="obs-a")
        self.add(game.engine, "Constructed Secret Relic", seat="A", zone="hand", ref="secret-a")
        ledger = TeamLedger.read(game.state)
        self.assertIsNotNone(observer)

        # Opponent B attacks C and D in one combat -> coalesces to 1 qualifying attacker ("B") -> 1 Treasure.
        b_attacks_cd = _make_attack_event(
            active_player="B",
            assignments=(
                ("b1", "B", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
                ("b2", "B", AttackRecipient(AttackRecipientKind.PLAYER, "D", "D")),
            ),
        )
        for attacker in owner.qualifying_attacking_players(b_attacks_cd, controller="A", team_ledger=ledger):
            owner.apply_opponent_attack_treasure_token(
                game.engine,
                trigger_controller="A",
                attacking_player=attacker,
                defender="C",
            )
        # B does NOT benefit from A's additional-Treasure replacement.
        self.assertEqual(1, len(self._treasures_for(game, "B")))

        # Controller A attacks B and C -> 1 qualifying trigger -> A creates 1 Treasure,
        # replaced by A's own additional-Treasure replacement into 2 Treasure tokens!
        a_attacks_bc = _make_attack_event(
            active_player="A",
            assignments=(
                ("a1", "A", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                ("a2", "A", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
            ),
        )
        for attacker in owner.qualifying_attacking_players(a_attacks_bc, controller="A", team_ledger=ledger):
            res = owner.apply_opponent_attack_treasure_token(
                game.engine,
                trigger_controller="A",
                attacking_player=attacker,
                defender="B",
            )
            self.assertEqual(2, len(res.created))
        self.assertEqual(2, len(self._treasures_for(game, "A")))
        for token in self._treasures_for(game, "A"):
            chars = game.engine._copyable_characteristics(token)
            self.assertIn("Treasure", str(chars.get("type_line", "")))
            self.assertIn("Artifact", str(chars.get("type_line", "")))

        # Attacking controller A does NOT qualify and direct helper rejects non-opponent defender.
        with self.assertRaises(GameRuleError):
            owner.apply_opponent_attack_treasure_token(
                game.engine,
                trigger_controller="A",
                attacking_player="B",
                defender="A",
            )
        self.assertEqual(1, len(self._treasures_for(game, "B")))

        # Privacy: B sees public Treasures created, NOT A's private hand card.
        pkt_b = json.dumps(game.packet("pilot:B", full=True))
        self.assertNotIn("Constructed Secret Relic", pkt_b)
        self.assertIn("Treasure Token", pkt_b)

        # Rejected wrong-seat action leaves authoritative_state_hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "targets": ["B"]}).ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Save, verify replay_record, and reload with identical authoritative_state_hash.
        self.checkpoint(game)
        path = Path(self.temporary.name) / "opponent-attack-treasure-save"
        game.save(path)
        manifest = json.loads((path / "manifest.json").read_bytes())
        self.assertEqual(3, manifest["schema_version"])
        self.assertTrue(manifest["runtime_trust"])
        expected_hash = authoritative_state_hash(game.state)
        replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])
        restored = CommanderSession.load(self.db, path)
        self.assertEqual(expected_hash, authoritative_state_hash(restored.state))
        self.assertEqual(2, len(self._treasures_for(restored, "A")))
        self.assertEqual(1, len(self._treasures_for(restored, "B")))

    def test_live_attack_aggregation_binding_and_effect_dispatch_opponent_attack_treasure(self) -> None:
        from quorune.effect_runtime.objects_stack_and_tokens import _apply_create_token
        from quorune.rules.aggregated_arrival_counters import capture_trigger_aggregation_context
        from quorune.semantic_runtime.stack_effect_binding import _bind_trailing_resolution_results

        game = self.session(2026122913)
        observer = self.add(game.engine, "Constructed Treasure Observer", seat="A", ref="obs-live")
        program = _make_program()

        ctx_b_c: dict[str, object] = {}
        ctx_b_d: dict[str, object] = {}
        ctx_c_d: dict[str, object] = {}
        capture_trigger_aggregation_context(
            ctx_b_c, program, observer, owner.EVENT, {"event_id": "atk-1", "player": "B", "defender": "C"}
        )
        capture_trigger_aggregation_context(
            ctx_b_d, program, observer, owner.EVENT, {"event_id": "atk-1", "player": "B", "defender": "D"}
        )
        capture_trigger_aggregation_context(
            ctx_c_d, program, observer, owner.EVENT, {"event_id": "atk-1", "player": "C", "defender": "D"}
        )
        self.assertEqual(ctx_b_c["one_or_more_aggregation_id"], ctx_b_d["one_or_more_aggregation_id"])
        self.assertNotEqual(ctx_b_c["one_or_more_aggregation_id"], ctx_c_d["one_or_more_aggregation_id"])

        host = self._bind_host(game, program)
        item = self._make_item(program, controller="A", attacker="B", defender="C")
        bound = _bind_trailing_resolution_results(host, item, owner.opponent_attack_treasure_effect())
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "B")
        self.assertNotIn(owner.FIELD, bound)
        self.assertEqual(
            bound["_opponent_attack_treasure_context"],
            {"trigger_controller": "A", "attacking_player": "B", "defender": "C"},
        )
        created = _apply_create_token(
            game.engine, bound, actor="A", operation="create_token", reason="live-opponent-attack-treasure"
        )
        self.assertEqual(1, len(created))
        self.assertEqual(1, len(self._treasures_for(game, "B")))

        # Controller A attacking B runs through A's additional-Treasure replacement -> 2 Treasures.
        item_a = self._make_item(program, controller="A", attacker="A", defender="B")
        bound_a = _bind_trailing_resolution_results(host, item_a, owner.opponent_attack_treasure_effect())
        created_a = _apply_create_token(
            game.engine, bound_a, actor="A", operation="create_token", reason="live-self-attack-treasure"
        )
        self.assertEqual(2, len(created_a))
        self.assertEqual(2, len(self._treasures_for(game, "A")))


if __name__ == "__main__":
    unittest.main()
