"""Focused tests for neutral lone-combat creature death exile and investigate."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    BlockDeclarationAssignment,
    commit_attack_declaration,
    commit_block_declaration,
)
from quorune.compiler.alone_combat_death_exile_templates import (
    alone_combat_death_exile_binding,
    alone_combat_death_exile_body,
    alone_combat_death_exile_result,
    alone_combat_death_exile_template,
)
from quorune.errors import GameRuleError
from quorune.fixed_token_production import (
    INVESTIGATE_CAPABILITY_ID,
    clue_token_effect,
)
from quorune.model import CardInstance, CombatState, PlayerState
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import alone_combat_death_exile as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.rules.death_battlefield_return import DeathBattlefieldArrival


EXACT_BODY = "if it was attacking or blocking alone, exile it and investigate."
EXACT_BODY_WITH_REMINDER = (
    'if it was attacking or blocking alone, exile it and investigate. '
    '(Create a Clue token. It\'s an artifact with "{2}, Sacrifice this token: Draw a card.")'
)
EXACT_FULL = f"Whenever another creature dies, {EXACT_BODY}"
EXACT_FULL_WITH_REMINDER = f"Whenever another creature dies, {EXACT_BODY_WITH_REMINDER}"
EXACT_WITH_ABILITY_WORD = f"Solemn Observe \u2014 {EXACT_FULL_WITH_REMINDER}"


def _make_binding(**overrides) -> SimpleNamespace:
    defaults = {
        "event": SimpleNamespace(value=owner.EVENT),
        "active_zone": owner.ACTIVE_ZONE,
        "variant": owner.VARIANT,
        "event_condition": owner.alone_combat_death_event_condition(),
        "public_state_condition": None,
        "body": EXACT_BODY_WITH_REMINDER,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:sentinel:trigger:front:n2",
        "oracle_id": "fixture:sentinel",
        "ability_id": "trigger:front:n2",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.EVENT,
        "event_condition": owner.alone_combat_death_event_condition(),
        "effects": (owner.alone_combat_death_exile_effect(),),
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


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner_seat: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    is_token: bool = False,
    zone_change_counter: int = 1,
    phased_out: bool = False,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"fixture:{object_id}",
        printed_name=f"Constructed {object_id}",
        owner=owner_seat,
        controller=controller or owner_seat,
        zone=zone,
        is_token=is_token,
        zone_change_counter=zone_change_counter,
        phased_out=phased_out,
    )


def _make_combat_host() -> SimpleNamespace:
    players = {
        seat: PlayerState(seat=seat, name=f"Player {seat}")
        for seat in ("A", "B", "C", "D")
    }
    state = SimpleNamespace(players=players, cards={}, combat=CombatState())
    return SimpleNamespace(state=state, active_seats=("A", "B", "C", "D"))


class AloneCombatDeathExileCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_exact_template_and_ability_word_and_reminder_alone_combat_death_exile(self) -> None:
        expected_effect = owner.alone_combat_death_exile_effect()
        variants = (
            EXACT_FULL,
            EXACT_FULL_WITH_REMINDER,
            EXACT_WITH_ABILITY_WORD,
            EXACT_WITH_ABILITY_WORD.replace("'", "\u2019")
            .replace('"', "\u201c", 1)
            .replace('"', "\u201d", 1),
            f"  {EXACT_FULL_WITH_REMINDER.upper()}  ",
        )
        for text in variants:
            with self.subTest(text=text):
                compiled = alone_combat_death_exile_template(text, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(owner.TEMPLATE, template_id)
                self.assertEqual((expected_effect,), effects)
                self.assertIsNone(target_schema)
                self.assertEqual(owner.CORE_MECHANICS, mechanics)

        body_compiled = alone_combat_death_exile_body(EXACT_BODY_WITH_REMINDER)
        self.assertIsNotNone(body_compiled)
        self.assertEqual(alone_combat_death_exile_body(EXACT_BODY), body_compiled)

    def test_binding_and_result_adapters_alone_combat_death_exile(self) -> None:
        spec = alone_combat_death_exile_binding(EXACT_WITH_ABILITY_WORD)
        self.assertIsNotNone(spec)
        self.assertEqual(owner.EVENT, spec["event"])
        self.assertEqual(owner.VARIANT, spec["variant"])
        self.assertEqual(owner.TEMPLATE, spec["template_id"])
        self.assertEqual(owner.ACTIVE_ZONE, spec["active_zone"])
        self.assertEqual(owner.DEPENDENCIES, spec["capabilities"])
        self.assertEqual(
            FrozenMap(owner.alone_combat_death_event_condition()),
            FrozenMap(spec["condition"]),
        )
        self.assertIsNone(alone_combat_death_exile_binding("Whenever a creature dies, draw a card."))

        result = alone_combat_death_exile_result(_make_binding(), EXACT_BODY_WITH_REMINDER)
        self.assertIsNotNone(result)
        compiled, requires_current = result
        self.assertFalse(requires_current)
        self.assertEqual(owner.TEMPLATE, compiled[0])

        bad_condition = {"all": [{"field": "types", "op": "contains_any", "value": ["creature"]}]}
        for bad_binding in (
            _make_binding(variant="another_creature_dies"),
            _make_binding(active_zone="graveyard"),
            _make_binding(event=SimpleNamespace(value="permanent.leave")),
            _make_binding(public_state_condition={"kind": "public_fact_at_least"}),
            _make_binding(event_condition=bad_condition),
            _make_binding(event_condition="not-a-mapping"),
            _make_binding(body=EXACT_BODY),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(
                    alone_combat_death_exile_result(bad_binding, EXACT_BODY_WITH_REMINDER)
                )
        self.assertIsNone(alone_combat_death_exile_result(None, EXACT_BODY_WITH_REMINDER))

    def test_nearby_wording_fails_closed_alone_combat_death_exile(self) -> None:
        negatives = (
            "",
            "   ",
            EXACT_FULL.replace("another creature", "a creature"),
            EXACT_FULL.replace("another creature", "this creature"),
            EXACT_FULL.replace("another creature", "another nontoken creature"),
            EXACT_FULL.replace("another creature", "another creature you control"),
            EXACT_FULL.replace("dies,", "leaves the battlefield,"),
            EXACT_FULL.replace("dies,", "is put into a graveyard from anywhere,"),
            EXACT_FULL.replace("attacking or blocking alone", "attacking alone"),
            EXACT_FULL.replace("attacking or blocking alone", "blocking alone"),
            EXACT_FULL.replace("attacking or blocking alone", "attacking or blocking"),
            EXACT_FULL.replace("was attacking or blocking alone", "attacked or blocked alone"),
            EXACT_FULL.replace("exile it and investigate.", "you may exile it and investigate."),
            EXACT_FULL.replace("exile it and investigate.", "exile it. If you do, investigate."),
            EXACT_FULL.replace("exile it and investigate.", "investigate and exile it."),
            EXACT_FULL.replace("exile it and investigate.", "exile it and draw a card."),
            f"{EXACT_FULL} You gain 1 life.",
            f"{EXACT_FULL} (It works.)",
            f"{EXACT_FULL_WITH_REMINDER} Draw a card.",
        )
        for text in negatives:
            with self.subTest(text=text):
                self.assertIsNone(alone_combat_death_exile_template(text))
        self.assertIsNone(
            alone_combat_death_exile_template(EXACT_FULL, source_is_permanent=False)
        )
        self.assertIsNone(alone_combat_death_exile_template(None))  # type: ignore[arg-type]
        self.assertIsNone(alone_combat_death_exile_body(None))  # type: ignore[arg-type]

    def test_reused_dependencies_trusted_and_program_validation_alone_combat_death_exile(self) -> None:
        reused = tuple(dep for dep in owner.DEPENDENCIES if dep != owner.CAPABILITY)
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = self.registry.closure(reused, profile=profile)
            self.assertTrue(closure.trusted, (profile, closure.blockers))
            self.assertEqual((), closure.blockers, profile)

        caps = owner.alone_combat_death_exile_node_capabilities(
            effects=(owner.alone_combat_death_exile_effect(),),
            target_schema=None,
            mechanic_ids=owner.CORE_MECHANICS,
        )
        self.assertEqual(owner.DEPENDENCIES, caps)
        self.assertEqual(
            (),
            owner.alone_combat_death_exile_node_capabilities(
                effects=(owner.alone_combat_death_exile_effect(),),
                target_schema={"count": 1},
            ),
        )
        self.assertEqual(
            (),
            owner.alone_combat_death_exile_node_capabilities(
                effects=(owner.alone_combat_death_exile_effect(),),
                target_schema=None,
                cost_schema={"tap": True},
            ),
        )

        valid = _make_program()
        self.assertTrue(owner.is_alone_combat_death_exile_program(valid))
        self.assertTrue(owner.is_closed_alone_combat_death_exile_program(valid))
        self.assertEqual(
            owner.DEPENDENCIES,
            owner.alone_combat_death_exile_program_dependencies(valid),
        )

        missing_cap = _make_program(
            capability_dependencies=tuple(
                dep for dep in owner.DEPENDENCIES if dep != INVESTIGATE_CAPABILITY_ID
            )
        )
        self.assertFalse(owner.is_closed_alone_combat_death_exile_program(missing_cap))

        for mutation in (
            {"event": "permanent.leave"},
            {"active_zone": "graveyard"},
            {"ability_id": "spell:front:n2"},
            {"event_condition": None},
            {"event_condition": {"all": []}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"discard": 1}},
            {"handlers": ({"handler_id": "extra"},)},
            {"trigger_limit": 1},
            {"destination": "exile"},
            {"coverage": ("one_or_more_event_batch",)},
            {"effects": (owner.alone_combat_death_exile_effect(), clue_token_effect(1))},
            {"effects": ({**owner.alone_combat_death_exile_effect(), owner.VERSION_FIELD: 2},)},
            {"effects": ({**owner.alone_combat_death_exile_effect(), "controller": "A"},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.alone_combat_death_exile_program_dependencies(
                        _make_program(**mutation)
                    )


class AloneCombatDeathExileSnapshotAndRulesTests(unittest.TestCase):
    def test_snapshot_validation_and_roundtrip_alone_combat_death_exile(self) -> None:
        snap = owner.AloneCombatDepartureSnapshot(
            was_attacking=True,
            was_blocking=False,
            was_attacking_alone=True,
            was_blocking_alone=False,
        )
        self.assertTrue(snap.is_alone_in_combat)
        self.assertEqual(snap, owner.AloneCombatDepartureSnapshot.from_dict(snap.to_dict()))

        for bad_kwargs in (
            {
                "was_attacking": False,
                "was_blocking": False,
                "was_attacking_alone": True,
                "was_blocking_alone": False,
            },
            {
                "was_attacking": False,
                "was_blocking": False,
                "was_attacking_alone": False,
                "was_blocking_alone": True,
            },
            {
                "was_attacking": 1,
                "was_blocking": False,
                "was_attacking_alone": False,
                "was_blocking_alone": False,
            },
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.AloneCombatDepartureSnapshot(**bad_kwargs)

        with self.assertRaises(ValueError):
            owner.AloneCombatDepartureSnapshot.from_dict({"was_attacking": True})

    def test_capture_lone_vs_multi_attacker_and_blocker_alone_combat_death_exile(self) -> None:
        host = _make_combat_host()
        atk_1 = _make_card("atk1", "obj-atk1", owner_seat="A")
        atk_2 = _make_card("atk2", "obj-atk2", owner_seat="A")
        blk_1 = _make_card("blk1", "obj-blk1", owner_seat="B")
        blk_2 = _make_card("blk2", "obj-blk2", owner_seat="B")
        bystander = _make_card("byst", "obj-byst", owner_seat="C")
        for card in (atk_1, atk_2, blk_1, blk_2, bystander):
            host.state.cards[card.object_id] = card

        # Bystander not in combat.
        byst_snap = owner.capture_alone_combat_departure(host, bystander)
        self.assertFalse(byst_snap.is_alone_in_combat)

        # Single attacker and single blocker: both qualify independently.
        commit_attack_declaration(
            host.state.combat,
            host.state.cards,
            controller="A",
            assignments=(AttackDeclarationAssignment("atk1", "B", "player", "B"),),
        )
        commit_block_declaration(
            host.state.combat,
            host.state.cards,
            controller="B",
            assignments=(BlockDeclarationAssignment("blk1", "atk1"),),
        )
        atk_alone = owner.capture_alone_combat_departure(host, atk_1)
        blk_alone = owner.capture_alone_combat_departure(host, blk_1)
        self.assertTrue(atk_alone.was_attacking_alone)
        self.assertFalse(atk_alone.was_blocking_alone)
        self.assertTrue(blk_alone.was_blocking_alone)
        self.assertFalse(blk_alone.was_attacking_alone)

        # Add second attacker and second blocker: neither group is alone anymore.
        commit_attack_declaration(
            host.state.combat,
            host.state.cards,
            controller="A",
            assignments=(AttackDeclarationAssignment("atk2", "B", "player", "B"),),
        )
        commit_block_declaration(
            host.state.combat,
            host.state.cards,
            controller="B",
            assignments=(BlockDeclarationAssignment("blk2", "atk2"),),
        )
        self.assertFalse(owner.capture_alone_combat_departure(host, atk_1).was_attacking_alone)
        self.assertFalse(owner.capture_alone_combat_departure(host, atk_2).was_attacking_alone)
        self.assertFalse(owner.capture_alone_combat_departure(host, blk_1).was_blocking_alone)
        self.assertFalse(owner.capture_alone_combat_departure(host, blk_2).was_blocking_alone)

        # Phased-out or non-battlefield objects never report combat solitude.
        atk_1.phased_out = True
        self.assertFalse(owner.capture_alone_combat_departure(host, atk_1).is_alone_in_combat)
        atk_1.phased_out = False
        atk_1.zone = "graveyard"
        self.assertFalse(owner.capture_alone_combat_departure(host, atk_1).is_alone_in_combat)

    def test_event_predicate_and_source_exclusion_alone_combat_death_exile(self) -> None:
        alone_ctx = {
            "event": owner.EVENT,
            "object_id": "dead-1",
            "types": ("Creature",),
            owner.SNAPSHOT_FIELD: owner.AloneCombatDepartureSnapshot(
                was_attacking=True,
                was_blocking=False,
                was_attacking_alone=True,
                was_blocking_alone=False,
            ).to_dict(),
        }
        self.assertTrue(
            owner.is_alone_combat_death_event(alone_ctx, source_object_id="watcher-1")
        )
        # Source dying itself is excluded by "another creature".
        self.assertFalse(
            owner.is_alone_combat_death_event(alone_ctx, source_object_id="dead-1")
        )
        # Non-creature or non-death events return False.
        self.assertFalse(
            owner.is_alone_combat_death_event({**alone_ctx, "types": ("Artifact",)})
        )
        self.assertFalse(
            owner.is_alone_combat_death_event({**alone_ctx, "event": "permanent.leave"})
        )
        # Missing snapshot fails closed.
        missing = dict(alone_ctx)
        missing.pop(owner.SNAPSHOT_FIELD)
        with self.assertRaises(ValueError):
            owner.is_alone_combat_death_event(missing)

    def test_resolve_fails_closed_on_invalid_controller_effect_or_arrival_alone_combat_death_exile(self) -> None:
        host = _make_combat_host()
        valid_arrival = DeathBattlefieldArrival("obj-1", "ref-1", 2, "B").to_dict()
        context = {
            owner.DEATH_BATTLEFIELD_ARRIVALS: [valid_arrival],
            owner.SNAPSHOT_FIELD: owner.AloneCombatDepartureSnapshot(
                was_attacking=True,
                was_blocking=False,
                was_attacking_alone=True,
                was_blocking_alone=False,
            ).to_dict(),
        }
        with self.assertRaises(GameRuleError):
            owner.resolve_alone_combat_death_exile(
                host,
                owner.alone_combat_death_exile_effect(),
                actor="Z",
                context=context,
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_alone_combat_death_exile(
                host,
                {"op": owner.OPERATION},
                actor="A",
                context=context,
            )
        not_alone_context = {
            **context,
            owner.SNAPSHOT_FIELD: owner.AloneCombatDepartureSnapshot(
                was_attacking=True,
                was_blocking=False,
                was_attacking_alone=False,
                was_blocking_alone=False,
            ).to_dict(),
        }
        with self.assertRaises(GameRuleError):
            owner.resolve_alone_combat_death_exile(
                host,
                owner.alone_combat_death_exile_effect(),
                actor="A",
                context=not_alone_context,
            )
        with self.assertRaises(GameRuleError):
            owner.resolve_alone_combat_death_exile(
                host,
                owner.alone_combat_death_exile_effect(),
                actor="A",
                context={owner.SNAPSHOT_FIELD: context[owner.SNAPSHOT_FIELD]},
            )


class AloneCombatDeathExileReplayTests(InheritedNativeFixture, unittest.TestCase):
    def test_replay_roundtrip_alone_combat_death_exile(self) -> None:
        game = self.session(80505001)
        dead_card = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="alone-dead-card")
        ZoneTransitionOwner(game.engine).move_card(dead_card.object_id, "graveyard", reason="test_death")
        self.checkpoint(game)

        arrival = DeathBattlefieldArrival(
            dead_card.object_id,
            dead_card.ref,
            dead_card.zone_change_counter,
            dead_card.owner,
        )
        snapshot = owner.AloneCombatDepartureSnapshot(
            was_attacking=True,
            was_blocking=False,
            was_attacking_alone=True,
            was_blocking_alone=False,
        )
        result = owner.resolve_alone_combat_death_exile(
            game.engine,
            owner.alone_combat_death_exile_effect(),
            actor="A",
            context={
                owner.DEATH_BATTLEFIELD_ARRIVALS: [arrival.to_dict()],
                owner.SNAPSHOT_FIELD: snapshot.to_dict(),
            },
        )
        self.assertEqual(result.exiled_refs, (dead_card.ref,))
        self.assertTrue(result.investigated)
        self.assertEqual(dead_card.zone, "exile")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_live_death_capture_and_discovery_alone_combat_death_exile(self) -> None:
        from quorune.semantics import SemanticProgram

        game = self.session(80505002)
        witness = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="alone-live-witness")
        lone_attacker = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="alone-live-atk1")
        closure = load_default_capability_registry().closure(owner.DEPENDENCIES, profile="commander_review")
        program = SemanticProgram.from_dict({
            "key": f"{witness.oracle_id}:trigger:front:n2",
            "oracle_id": witness.oracle_id,
            "ability_id": "trigger:front:n2",
            "label": "Constructed lone combat death exile",
            "active_zone": owner.ACTIVE_ZONE,
            "event": owner.EVENT,
            "event_condition": owner.alone_combat_death_event_condition(),
            "effects": [owner.alone_combat_death_exile_effect()],
            "handlers": [],
            "target_schema": None,
            "cost_schema": None,
            "trigger_limit": None,
            "destination": None,
            "coverage": [],
            "capability_dependencies": list(owner.DEPENDENCIES),
            "capability_closure": closure.to_dict(),
            "trust_level": "trusted",
            "tests": ["tests.test_alone_combat_death_exile"],
            "provenance": {
                "template_id": owner.TEMPLATE,
                "capability_closure_fingerprint": closure.fingerprint,
                "authored_by": "smoke-test",
                "review_status": "approved",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "0" * 64,
            },
        })
        game.engine.semantics.put(program)

        game.state.combat = CombatState()
        commit_attack_declaration(
            game.state.combat,
            game.state.cards,
            controller="B",
            assignments=(AttackDeclarationAssignment(lone_attacker.object_id, "A", "player", "A"),),
        )
        ZoneTransitionOwner(game.engine).move_card(
            lone_attacker.object_id, "graveyard", reason="test_lone_death", semantic_events=True,
        )
        queued = [
            item
            for batch in game.state.pending_trigger_batches
            for group in batch.groups
            for item in group.items
            if item.payload.get("semantic_key") == program.key
        ]
        self.assertEqual(len(queued), 1)
        self.assertEqual(
            queued[0].payload["context"].get(owner.SNAPSHOT_FIELD),
            {
                "was_attacking": True,
                "was_blocking": False,
                "was_attacking_alone": True,
                "was_blocking_alone": False,
            },
        )
        self.assertIn(owner.DEATH_BATTLEFIELD_ARRIVALS, queued[0].payload["context"])

        # Simultaneous multi-attacker death must NOT capture was_attacking_alone=True.
        game.state.pending_trigger_batches.clear()
        atk2 = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="alone-live-atk2")
        atk3 = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref="alone-live-atk3")
        game.state.combat = CombatState()
        commit_attack_declaration(
            game.state.combat,
            game.state.cards,
            controller="B",
            assignments=(
                AttackDeclarationAssignment(atk2.object_id, "A", "player", "A"),
                AttackDeclarationAssignment(atk3.object_id, "A", "player", "A"),
            ),
        )
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            [(atk2.object_id, "graveyard"), (atk3.object_id, "graveyard")],
            reason="test_multi_death",
        )
        queued_multi = [
            item
            for batch in game.state.pending_trigger_batches
            for group in batch.groups
            for item in group.items
            if item.payload.get("semantic_key") == program.key
        ]
        self.assertEqual(queued_multi, [])


if __name__ == "__main__":
    unittest.main()
