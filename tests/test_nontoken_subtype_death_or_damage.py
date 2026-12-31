"""Focused tests for neutral nontoken subtype death-or-combat-damage token triggers."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.nontoken_subtype_death_or_damage_templates import (
    nontoken_subtype_death_or_damage_node,
    nontoken_subtype_death_or_damage_result,
    nontoken_subtype_death_or_damage_template,
    parse_nontoken_subtype_death_or_damage_text,
)
from quorune.permanent_event_state_model import CREATURE_TOKEN_DAMAGE_FIELD
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import nontoken_subtype_death_or_damage as owner
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet


SYNTHETIC_NAME = "Constructed Revenant, Endless Warden"
SYNTHETIC_SHORT = "Constructed Revenant"
EXACT_BODY = "create a 1/1 white Spirit creature token with flying."
EXACT_FULL_NAMED = (
    f"Whenever {SYNTHETIC_SHORT} or another nontoken Spirit you control "
    f"dies or deals combat damage to a player, {EXACT_BODY}"
)
EXACT_FULL_SELF = (
    "Whenever this creature or another nontoken Spirit you control "
    f"dies or deals combat damage to a player, {EXACT_BODY}"
)


def _make_binding(**overrides) -> SimpleNamespace:
    defaults = {
        "event": SimpleNamespace(value=owner.PRIMARY_EVENT),
        "active_zone": owner.ACTIVE_ZONE,
        "event_condition": owner.nontoken_subtype_death_or_damage_condition("spirit"),
        "public_state_condition": None,
        "body": EXACT_BODY,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:revenant-warden:trigger:front:n1",
        "oracle_id": "fixture:revenant-warden",
        "ability_id": "trigger:front:n1",
        "active_zone": owner.ACTIVE_ZONE,
        "event": owner.PRIMARY_EVENT,
        "event_condition": owner.nontoken_subtype_death_or_damage_condition("spirit"),
        "effects": (owner.default_flying_token_effect("spirit"),),
        "handlers": (),
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "coverage": list(owner.COVERAGE),
        "capability_dependencies": owner.DEPENDENCIES,
        "trust_level": "trusted",
        "provenance": {"template_id": owner.TEMPLATE},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class _StubRegistry:
    def __init__(self, supported: set[str]) -> None:
        self._supported = set(supported)

    def closure(self, capabilities, *, profile: str | None = None) -> SimpleNamespace:
        ordered = tuple(sorted(set(capabilities)))
        blockers = tuple(
            f"status:{cap}:blocked" for cap in ordered if cap not in self._supported
        )
        return SimpleNamespace(
            blockers=blockers,
            reachable=ordered,
            profile=profile,
            fingerprint="stub-closure-fingerprint",
        )


class NontokenSubtypeDeathOrDamageTests(unittest.TestCase):
    def test_parses_named_short_and_self_forms_nontoken_subtype_death_dmg(self) -> None:
        parsed_short = parse_nontoken_subtype_death_or_damage_text(
            EXACT_FULL_NAMED,
            card_name=SYNTHETIC_NAME,
            source_is_permanent=True,
        )
        self.assertIsNotNone(parsed_short)
        assert parsed_short is not None
        subtype, compiled = parsed_short
        self.assertEqual(subtype, "spirit")
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertIsNone(compiled[2])
        self.assertTrue(owner.is_fixed_token_result_effect(compiled[1][0]))

        full_name_text = (
            f"Whenever {SYNTHETIC_NAME} or another nontoken Spirit you control "
            f"dies or deals combat damage to a player, {EXACT_BODY}"
        )
        self.assertIsNotNone(
            parse_nontoken_subtype_death_or_damage_text(
                full_name_text,
                card_name=SYNTHETIC_NAME,
                source_is_permanent=True,
            )
        )
        self.assertIsNotNone(
            nontoken_subtype_death_or_damage_template(
                EXACT_FULL_SELF,
                source_is_permanent=True,
            )
        )

    def test_rejects_invalid_wording_and_non_permanents_nontoken_subtype_death_dmg(
        self,
    ) -> None:
        rejected = (
            "",
            EXACT_FULL_NAMED,  # missing card_name for named subject
            (
                "Whenever Other Creature or another nontoken Spirit you control "
                f"dies or deals combat damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another Spirit you control "
                f"dies or deals combat damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another nontoken Spirits you control "
                f"dies or deals combat damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another nontoken BogusType you control "
                f"dies or deals combat damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another nontoken Spirit you control "
                f"dies or deals damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another nontoken Spirit you control "
                f"dies or deals combat damage to a planeswalker, {EXACT_BODY}"
            ),
            (
                "Whenever one or more nontoken Spirits you control "
                f"die or deal combat damage to a player, {EXACT_BODY}"
            ),
            (
                "Whenever this creature or another nontoken Spirit you control "
                f"dies or deals combat damage to a player, {EXACT_BODY} "
                "This ability triggers only once each turn."
            ),
            (
                "Whenever this creature or another nontoken Spirit you control "
                "dies or deals combat damage to a player, draw a card."
            ),
            (
                "Whenever this creature or another nontoken Spirit you control "
                "dies or deals combat damage to a player, "
                "create a token that's a copy of it."
            ),
        )
        for index, text in enumerate(rejected):
            card_name = None if index == 1 else SYNTHETIC_NAME
            self.assertIsNone(
                parse_nontoken_subtype_death_or_damage_text(
                    text,
                    card_name=card_name,
                    source_is_permanent=True,
                ),
                msg=f"should reject: {text!r}",
            )
        self.assertIsNone(
            parse_nontoken_subtype_death_or_damage_text(
                EXACT_FULL_SELF,
                source_is_permanent=False,
            )
        )

    def test_subscription_schema_round_trip_nontoken_subtype_death_dmg(self) -> None:
        condition = owner.nontoken_subtype_death_or_damage_condition("Spirit")
        decoded = FixedEventSubscriptionSet.from_condition(condition)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual(
            tuple(row.event for row in decoded.subscriptions),
            (owner.DEATH_EVENT, owner.DAMAGE_EVENT),
        )
        self.assertEqual(
            owner.extract_nontoken_subtype_from_condition(condition),
            "spirit",
        )
        self.assertEqual(
            owner.extract_nontoken_subtype_from_condition(
                owner.nontoken_subtype_death_or_damage_condition("Elf")
            ),
            "elf",
        )
        tampered = owner.nontoken_subtype_death_or_damage_condition("spirit")
        tampered["event_subscriptions"][1]["condition"]["all"].append(
            {"field": "extra", "op": "eq", "value": True}
        )
        self.assertIsNone(owner.extract_nontoken_subtype_from_condition(tampered))

    def test_death_event_predicate_edges_nontoken_subtype_death_dmg(self) -> None:
        kwargs = {
            "subtype": "spirit",
            "source_ref": "obj:src",
            "source_logical_object_id": "lid:src",
            "source_controller": "A",
        }
        # Self matches even as a token that lost the Spirit subtype (CR 603.10a, 700.7).
        self.assertTrue(
            owner.matches_nontoken_subtype_death_or_damage_event(
                owner.DEATH_EVENT,
                {
                    "card": "obj:src",
                    "card_object_identity": "lid:src",
                    "previous_controller": "A",
                    "token": True,
                    "types": ["creature"],
                    "subtypes": ["soldier"],
                },
                **kwargs,
            )
        )
        # Another nontoken controlled Spirit creature matches.
        self.assertTrue(
            owner.matches_nontoken_subtype_death_or_damage_event(
                owner.DEATH_EVENT,
                {
                    "card": "obj:other",
                    "card_object_identity": "lid:other",
                    "previous_controller": "A",
                    "token": False,
                    "types": ["creature"],
                    "subtypes": ["spirit"],
                },
                **kwargs,
            )
        )
        # Token Spirit, wrong subtype, opponent Spirit, or stale incarnation rejected.
        for ctx in (
            {
                "card": "obj:tok",
                "card_object_identity": "lid:tok",
                "previous_controller": "A",
                "token": True,
                "types": ["creature"],
                "subtypes": ["spirit"],
            },
            {
                "card": "obj:elf",
                "card_object_identity": "lid:elf",
                "previous_controller": "A",
                "token": False,
                "types": ["creature"],
                "subtypes": ["elf"],
            },
            {
                "card": "obj:opp",
                "card_object_identity": "lid:opp",
                "previous_controller": "B",
                "token": False,
                "types": ["creature"],
                "subtypes": ["spirit"],
            },
            {
                "card": "obj:src",
                "card_object_identity": "lid:new-incarnation",
                "previous_controller": "A",
                "token": True,
                "types": ["creature"],
                "subtypes": ["soldier"],
            },
        ):
            self.assertFalse(
                owner.matches_nontoken_subtype_death_or_damage_event(
                    owner.DEATH_EVENT,
                    ctx,
                    **kwargs,
                )
            )

    def test_combat_damage_predicate_edges_nontoken_subtype_death_dmg(self) -> None:
        kwargs = {
            "subtype": "spirit",
            "source_ref": "obj:src",
            "source_logical_object_id": "lid:src",
            "source_controller": "A",
        }
        # Self combat damage to player matches even if token / lost subtype.
        self.assertTrue(
            owner.matches_nontoken_subtype_death_or_damage_event(
                owner.DAMAGE_EVENT,
                {
                    "card": "obj:src",
                    "source_logical_object_id": "lid:src",
                    "source_controller": "A",
                    "target_kind": "player",
                    "combat": True,
                    "amount": 4,
                    CREATURE_TOKEN_DAMAGE_FIELD: True,
                    "source_types": ["creature"],
                    "source_subtypes": ["soldier"],
                },
                **kwargs,
            )
        )
        # Other nontoken controlled Spirit combat damage to player matches.
        self.assertTrue(
            owner.matches_nontoken_subtype_death_or_damage_event(
                owner.DAMAGE_EVENT,
                {
                    "card": "obj:other",
                    "source_logical_object_id": "lid:other",
                    "source_controller": "A",
                    "target_kind": "player",
                    "combat": True,
                    "amount": 2,
                    CREATURE_TOKEN_DAMAGE_FIELD: False,
                    "source_types": ["creature"],
                    "source_subtypes": ["spirit"],
                },
                **kwargs,
            )
        )
        # Missing sealed token flag, token, noncombat, permanent target, zero dealt, or opponent rejected.
        for bad_update in (
            {CREATURE_TOKEN_DAMAGE_FIELD: None},
            {CREATURE_TOKEN_DAMAGE_FIELD: True},
            {"combat": False},
            {"target_kind": "permanent"},
            {"amount": 0},
            {"source_controller": "B"},
            {"source_subtypes": ["human"]},
        ):
            base = {
                "card": "obj:other",
                "source_logical_object_id": "lid:other",
                "source_controller": "A",
                "target_kind": "player",
                "combat": True,
                "amount": 2,
                CREATURE_TOKEN_DAMAGE_FIELD: False,
                "source_types": ["creature"],
                "source_subtypes": ["spirit"],
            }
            base.update(bad_update)
            self.assertFalse(
                owner.matches_nontoken_subtype_death_or_damage_event(
                    owner.DAMAGE_EVENT,
                    base,
                    **kwargs,
                ),
                msg=f"should reject update: {bad_update!r}",
            )

    def test_program_validation_and_result_adapter_nontoken_subtype_death_dmg(
        self,
    ) -> None:
        program = _make_program()
        self.assertEqual(
            owner.nontoken_subtype_death_or_damage_program_dependencies(program),
            owner.DEPENDENCIES,
        )
        self.assertTrue(owner.is_nontoken_subtype_death_or_damage_program(program))
        self.assertTrue(
            owner.is_closed_nontoken_subtype_death_or_damage_program(program)
        )

        # Reject batch/intervening coverage, trigger limits, targets, and wrong event.
        for bad_overrides in (
            {"coverage": [*owner.COVERAGE, "one_or_more_event_batch"]},
            {"coverage": [*owner.COVERAGE, "intervening_condition"]},
            {"trigger_limit": {"schema_version": 1, "kind": "once_per_turn"}},
            {"target_schema": {"kind": "creature"}},
            {"event": owner.DAMAGE_EVENT},
        ):
            with self.assertRaises(ValueError):
                owner.nontoken_subtype_death_or_damage_program_dependencies(
                    _make_program(**bad_overrides)
                )

        adapted = nontoken_subtype_death_or_damage_result(_make_binding(), EXACT_BODY)
        self.assertIsNotNone(adapted)
        assert adapted is not None
        compiled, requires_current = adapted
        self.assertFalse(requires_current)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            FrozenMap(compiled[1][0]),
            FrozenMap(owner.default_flying_token_effect("spirit")),
        )

        self.assertIsNone(
            nontoken_subtype_death_or_damage_result(
                _make_binding(event=SimpleNamespace(value=owner.DAMAGE_EVENT)),
                EXACT_BODY,
            )
        )
        self.assertIsNone(
            nontoken_subtype_death_or_damage_result(
                _make_binding(public_state_condition={"kind": "something"}),
                EXACT_BODY,
            )
        )

    def test_gated_node_blocks_missing_capability_nontoken_subtype_death_dmg(
        self,
    ) -> None:
        span = SourceSpan(start=0, end=len(EXACT_FULL_NAMED), line=1)
        parsed = parse_nontoken_subtype_death_or_damage_text(
            EXACT_FULL_NAMED,
            card_name=SYNTHETIC_NAME,
            source_is_permanent=True,
        )
        assert parsed is not None
        trusted_mechanics = frozenset(str(m).casefold() for m in parsed[1][3])
        residuals: list[object] = []
        blocked_node = nontoken_subtype_death_or_damage_node(
            node_id="trigger:front:n1",
            line=EXACT_FULL_NAMED,
            material_line=EXACT_FULL_NAMED,
            span=span,
            card_name=SYNTHETIC_NAME,
            capability_registry=_StubRegistry(
                (set(owner.DEPENDENCIES) | {"combat.block.flying"}) - {owner.CAPABILITY_ID}
            ),
            capability_profile="commander_review",
            residuals=residuals,
            trusted_mechanics=trusted_mechanics,
            source_is_permanent=True,
        )
        self.assertIsNotNone(blocked_node)
        assert blocked_node is not None
        self.assertFalse(blocked_node.exact)
        self.assertTrue(residuals)

        trusted_residuals: list[object] = []
        trusted_node = nontoken_subtype_death_or_damage_node(
            node_id="trigger:front:n1",
            line=EXACT_FULL_NAMED,
            material_line=EXACT_FULL_NAMED,
            span=span,
            card_name=SYNTHETIC_NAME,
            capability_registry=_StubRegistry(
                set(owner.DEPENDENCIES) | {"combat.block.flying"}
            ),
            capability_profile="commander_review",
            residuals=trusted_residuals,
            trusted_mechanics=trusted_mechanics,
            source_is_permanent=True,
        )
        self.assertIsNotNone(trusted_node)
        assert trusted_node is not None
        self.assertTrue(trusted_node.exact)
        self.assertEqual(trusted_residuals, [])


class NontokenSubtypeDeathOrDamageReplayTests(InheritedNativeFixture, unittest.TestCase):
    def test_replay_roundtrip_nontoken_subtype_death_or_damage(self) -> None:
        game = self.session(80506001)
        source = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="nontoken-src")
        self.checkpoint(game)

        condition = owner.nontoken_subtype_death_or_damage_condition("spirit")
        decoded = FixedEventSubscriptionSet.from_condition(condition)
        self.assertIsNotNone(decoded)
        self.assertTrue(
            owner.matches_nontoken_subtype_death_or_damage_event(
                owner.DEATH_EVENT,
                {
                    "card": source.ref,
                    "card_object_identity": source.logical_object_id,
                    "previous_controller": "A",
                    "token": False,
                    "types": ["creature"],
                    "subtypes": ["spirit"],
                },
                subtype="spirit",
                source_ref=source.ref,
                source_logical_object_id=source.logical_object_id,
                source_controller="A",
            )
        )

        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_live_trigger_discovery_and_token_damage_fact_nontoken_subtype_death_or_damage(self) -> None:
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.damage_snapshots import source_snapshot
        from quorune.semantics import SemanticProgram
        from quorune.trigger_discovery import dispatch_semantic_event, semantic_event_matches

        game = self.session(80506002)
        source = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="nontoken-live-src")
        other = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="nontoken-live-other")
        tok = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="nontoken-live-tok")
        tok.is_token = True
        closure = load_default_capability_registry().closure(owner.DEPENDENCIES, profile="commander_review")
        program = SemanticProgram.from_dict({
            "key": f"{source.oracle_id}:trigger:front:n1",
            "oracle_id": source.oracle_id,
            "ability_id": "trigger:front:n1",
            "label": "Constructed subtype trigger",
            "active_zone": owner.ACTIVE_ZONE,
            "event": owner.PRIMARY_EVENT,
            "event_condition": owner.nontoken_subtype_death_or_damage_condition("spirit"),
            "effects": [owner.default_flying_token_effect("spirit")],
            "handlers": [],
            "target_schema": None,
            "cost_schema": None,
            "trigger_limit": None,
            "destination": None,
            "coverage": [],
            "capability_dependencies": list(owner.DEPENDENCIES),
            "capability_closure": closure.to_dict(),
            "trust_level": "trusted",
            "tests": ["tests.test_nontoken_subtype_death_or_damage"],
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

        nontoken_snap = source_snapshot(
            game.engine, other.ref, controller="A", source_card=other,
            characteristics={"type_line": "Creature — Spirit", "keywords": [], "colors": ["W"], "mana_value": 2},
            combat=True,
        )
        token_snap = source_snapshot(
            game.engine, tok.ref, controller="A", source_card=tok,
            characteristics={"type_line": "Token Creature — Spirit", "keywords": [], "colors": ["W"], "mana_value": 0},
            combat=True,
        )
        self.assertIs(nontoken_snap.is_creature_token, False)
        self.assertIs(token_snap.is_creature_token, True)

        base_damage = {
            "target_kind": "player",
            "combat": True,
            "amount": 2,
            "card": other.ref,
            "source_logical_object_id": other.logical_object_id,
            "source_controller": "A",
            "source_types": ["creature"],
            "source_subtypes": ["spirit"],
            CREATURE_TOKEN_DAMAGE_FIELD: False,
        }
        self.assertTrue(semantic_event_matches(game.engine, program, source, owner.DAMAGE_EVENT, base_damage))
        self.assertFalse(semantic_event_matches(game.engine, program, source, owner.DAMAGE_EVENT, {**base_damage, CREATURE_TOKEN_DAMAGE_FIELD: True}))
        missing_token_flag = {k: v for k, v in base_damage.items() if k != CREATURE_TOKEN_DAMAGE_FIELD}
        self.assertFalse(semantic_event_matches(game.engine, program, source, owner.DAMAGE_EVENT, missing_token_flag))
        self.assertFalse(semantic_event_matches(game.engine, program, source, owner.DAMAGE_EVENT, {**base_damage, "amount": 0}))
        self.assertTrue(semantic_event_matches(
            game.engine, program, source, owner.DAMAGE_EVENT,
            {**base_damage, "card": source.ref, "source_logical_object_id": source.logical_object_id, CREATURE_TOKEN_DAMAGE_FIELD: True},
        ))

        base_death = {
            "card": other.ref,
            "card_object_identity": other.logical_object_id,
            "previous_controller": "A",
            "token": False,
            "types": ["creature"],
            "subtypes": ["spirit"],
        }
        self.assertTrue(semantic_event_matches(game.engine, program, source, owner.DEATH_EVENT, base_death))
        self.assertFalse(semantic_event_matches(game.engine, program, source, owner.DEATH_EVENT, {**base_death, "token": True}))
        self.assertTrue(semantic_event_matches(
            game.engine, program, source, owner.DEATH_EVENT,
            {**base_death, "card": source.ref, "card_object_identity": source.logical_object_id, "token": True},
        ))
        refs = dispatch_semantic_event(game.engine, owner.DEATH_EVENT, base_death, sources=[source])
        self.assertEqual(len(refs), 1)
        refs_token = dispatch_semantic_event(game.engine, owner.DEATH_EVENT, {**base_death, "token": True}, sources=[source])
        self.assertEqual(refs_token, [])


if __name__ == "__main__":
    unittest.main()
