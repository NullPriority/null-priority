"""Unit tests for equipped-creature subtype deathtouch and combat-damage token owners."""

from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.compiler.equipped_combat_subtype_deathtouch_templates import (
    equipped_combat_damage_token_body,
    equipped_combat_damage_token_result,
    equipped_combat_damage_token_template,
    equipped_creature_attacks_or_blocks_body,
    equipped_subtype_deathtouch_body,
    equipped_subtype_deathtouch_result,
    equipped_subtype_deathtouch_template,
)
from quorune.rules.equipped_combat_subtype_deathtouch import (
    ACTIVE_ZONE,
    ATTACK_BLOCK_CORE_MECHANICS,
    ATTACK_BLOCK_DEPENDENCIES,
    ATTACK_BLOCK_EVENT,
    ATTACK_BLOCK_FIELD,
    ATTACK_BLOCK_TEMPLATE,
    ATTACK_BLOCK_VARIANT,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_TOKEN_CORE_MECHANICS,
    COMBAT_DAMAGE_TOKEN_DEPENDENCIES,
    COMBAT_DAMAGE_TOKEN_TEMPLATE,
    COMBAT_DAMAGE_VARIANT,
    GRANTED_KEYWORD,
    bind_equipped_combat_damage_token_quantity,
    equipped_attack_block_condition,
    equipped_combat_damage_token_effect,
    equipped_combat_damage_token_node_capabilities,
    equipped_combat_damage_token_program_dependencies,
    equipped_player_combat_damage_condition,
    equipped_subtype_deathtouch_effect,
    equipped_subtype_deathtouch_node_capabilities,
    equipped_subtype_deathtouch_program_dependencies,
    is_closed_equipped_combat_damage_token_program,
    is_closed_equipped_subtype_deathtouch_program,
    is_equipped_combat_damage_token_program,
    is_equipped_subtype_deathtouch_program,
    resolve_equipped_subtype_deathtouch,
)


_ATTACK_BLOCK_TEXT = (
    "Whenever equipped creature attacks or blocks, "
    "it and Zombies you control gain deathtouch until end of turn."
)
_ATTACK_BLOCK_BODY = (
    "it and Zombies you control gain deathtouch until end of turn."
)
_COMBAT_DAMAGE_TEXT = (
    "Whenever equipped creature deals combat damage to a player, "
    "create that many 2/2 black Zombie creature tokens."
)
_COMBAT_DAMAGE_BODY = "create that many 2/2 black Zombie creature tokens."


def _binding(
    *,
    event: str,
    variant: str,
    body: str,
    condition: dict,
    active_zone: str = ACTIVE_ZONE,
    public_state_condition: object = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        event=SimpleNamespace(value=event),
        active_zone=active_zone,
        variant=variant,
        body=body,
        event_condition=condition,
        public_state_condition=public_state_condition,
    )


def _attack_block_program(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "ability_id": "trigger:0",
        "event": ATTACK_BLOCK_EVENT,
        "active_zone": ACTIVE_ZONE,
        "event_condition": equipped_attack_block_condition(),
        "target_schema": None,
        "cost_schema": None,
        "handlers": (),
        "trigger_limit": None,
        "destination": None,
        "coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, *ATTACK_BLOCK_CORE_MECHANICS),
        "effects": (equipped_subtype_deathtouch_effect("zombie"),),
        "capability_dependencies": ATTACK_BLOCK_DEPENDENCIES,
        "provenance": {"template_id": ATTACK_BLOCK_TEMPLATE},
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _combat_damage_program(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "ability_id": "trigger:1",
        "event": COMBAT_DAMAGE_EVENT,
        "active_zone": ACTIVE_ZONE,
        "event_condition": equipped_player_combat_damage_condition(),
        "target_schema": None,
        "cost_schema": None,
        "handlers": (),
        "trigger_limit": None,
        "destination": None,
        "coverage": (
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            *COMBAT_DAMAGE_TOKEN_CORE_MECHANICS,
        ),
        "effects": (
            equipped_combat_damage_token_effect(
                power="2",
                toughness="2",
                colors=("B",),
                subtypes="Zombie",
            ),
        ),
        "capability_dependencies": COMBAT_DAMAGE_TOKEN_DEPENDENCIES,
        "provenance": {"template_id": COMBAT_DAMAGE_TOKEN_TEMPLATE},
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class EquippedCombatSubtypeDeathtouchTests(unittest.TestCase):
    def test_compile_attack_block_template_and_body_equipped_subtype_deathtouch(self) -> None:
        compiled = equipped_subtype_deathtouch_template(
            _ATTACK_BLOCK_TEXT,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, ATTACK_BLOCK_TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, ATTACK_BLOCK_CORE_MECHANICS)
        self.assertEqual(effects, (equipped_subtype_deathtouch_effect("zombie"),))
        self.assertEqual(equipped_subtype_deathtouch_body(_ATTACK_BLOCK_BODY), compiled)
        self.assertEqual(
            equipped_creature_attacks_or_blocks_body(_ATTACK_BLOCK_TEXT),
            _ATTACK_BLOCK_BODY,
        )

    def test_attack_block_template_fails_closed_equipped_subtype_deathtouch(self) -> None:
        rejected = (
            "Whenever equipped creature attacks, it and Zombies you control gain deathtouch until end of turn.",
            "Whenever enchanted creature attacks or blocks, it and Zombies you control gain deathtouch until end of turn.",
            "Whenever equipped creature attacks or blocks, it and Zombies you control gain lifelink until end of turn.",
            "Whenever equipped creature attacks or blocks, it and Zombie you control gain deathtouch until end of turn.",
            "Whenever equipped creature attacks or blocks, it and NotASubtypes you control gain deathtouch until end of turn.",
            "Whenever equipped creature attacks or blocks, it and Zombies you control gain deathtouch.",
            _ATTACK_BLOCK_TEXT + " Draw a card.",
        )
        for text in rejected:
            self.assertIsNone(equipped_subtype_deathtouch_template(text), msg=text)
        self.assertIsNone(
            equipped_subtype_deathtouch_template(_ATTACK_BLOCK_TEXT, source_is_permanent=False)
        )
        self.assertIsNone(equipped_creature_attacks_or_blocks_body(
            "Whenever equipped creature attacks or blocks, draw a card."
        ))

    def test_attack_block_binding_adapter_equipped_subtype_deathtouch(self) -> None:
        binding = _binding(
            event=ATTACK_BLOCK_EVENT,
            variant=ATTACK_BLOCK_VARIANT,
            body=_ATTACK_BLOCK_BODY,
            condition=equipped_attack_block_condition(),
        )
        result = equipped_subtype_deathtouch_result(binding, _ATTACK_BLOCK_BODY)
        self.assertIsNotNone(result)
        assert result is not None
        compiled, requires_current = result
        self.assertTrue(requires_current)
        self.assertEqual(compiled[0], ATTACK_BLOCK_TEMPLATE)

        wrong_variant = _binding(
            event=ATTACK_BLOCK_EVENT,
            variant="enchanted_creature_attacks_or_blocks",
            body=_ATTACK_BLOCK_BODY,
            condition=equipped_attack_block_condition(),
        )
        self.assertIsNone(equipped_subtype_deathtouch_result(wrong_variant, _ATTACK_BLOCK_BODY))

    def test_attack_block_capabilities_and_program_validation_equipped_subtype_deathtouch(self) -> None:
        effect = equipped_subtype_deathtouch_effect("zombie")
        self.assertEqual(
            equipped_subtype_deathtouch_node_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=ATTACK_BLOCK_CORE_MECHANICS,
            ),
            ATTACK_BLOCK_DEPENDENCIES,
        )
        self.assertEqual(
            equipped_subtype_deathtouch_node_capabilities(
                effects=(effect,),
                target_schema={"count": 1},
                mechanic_ids=ATTACK_BLOCK_CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            equipped_subtype_deathtouch_node_capabilities(
                effects=({**effect, ATTACK_BLOCK_FIELD: 2},),
                target_schema=None,
                mechanic_ids=ATTACK_BLOCK_CORE_MECHANICS,
            ),
            (),
        )
        program = _attack_block_program()
        self.assertTrue(is_equipped_subtype_deathtouch_program(program))
        self.assertTrue(is_closed_equipped_subtype_deathtouch_program(program))
        self.assertEqual(
            equipped_subtype_deathtouch_program_dependencies(program),
            ATTACK_BLOCK_DEPENDENCIES,
        )
        missing_dep = _attack_block_program(capability_dependencies=())
        self.assertFalse(is_closed_equipped_subtype_deathtouch_program(missing_dep))
        batched = _attack_block_program(
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch")
        )
        self.assertFalse(is_equipped_subtype_deathtouch_program(batched))

    def test_compile_combat_damage_token_template_and_adapter_equipped_subtype_deathtouch(self) -> None:
        compiled = equipped_combat_damage_token_template(
            _COMBAT_DAMAGE_TEXT,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, COMBAT_DAMAGE_TOKEN_TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, COMBAT_DAMAGE_TOKEN_CORE_MECHANICS)
        self.assertEqual(
            effects,
            (
                equipped_combat_damage_token_effect(
                    power="2",
                    toughness="2",
                    colors=("B",),
                    subtypes="Zombie",
                ),
            ),
        )
        self.assertEqual(equipped_combat_damage_token_body(_COMBAT_DAMAGE_BODY), compiled)

        binding = _binding(
            event=COMBAT_DAMAGE_EVENT,
            variant=COMBAT_DAMAGE_VARIANT,
            body=_COMBAT_DAMAGE_BODY,
            condition=equipped_player_combat_damage_condition(),
        )
        adapted = equipped_combat_damage_token_result(binding, _COMBAT_DAMAGE_BODY)
        self.assertIsNotNone(adapted)
        assert adapted is not None
        self.assertTrue(adapted[1])
        self.assertEqual(adapted[0][0], COMBAT_DAMAGE_TOKEN_TEMPLATE)

    def test_combat_damage_token_fails_closed_equipped_subtype_deathtouch(self) -> None:
        rejected = (
            "Whenever equipped creature deals damage to a player, create that many 2/2 black Zombie creature tokens.",
            "Whenever equipped creature deals combat damage to a planeswalker, create that many 2/2 black Zombie creature tokens.",
            "Whenever this creature deals combat damage to a player, create that many 2/2 black Zombie creature tokens.",
            "Whenever equipped creature deals combat damage to a player, create two 2/2 black Zombie creature tokens.",
            "Whenever equipped creature deals combat damage to a player, create that many 2/2 black NotASubtype creature tokens.",
            _COMBAT_DAMAGE_TEXT + " You gain 1 life.",
        )
        for text in rejected:
            self.assertIsNone(equipped_combat_damage_token_template(text), msg=text)
        self.assertIsNone(
            equipped_combat_damage_token_template(_COMBAT_DAMAGE_TEXT, source_is_permanent=False)
        )

    def test_combat_damage_token_capabilities_and_binding_equipped_subtype_deathtouch(self) -> None:
        effect = equipped_combat_damage_token_effect(
            power="2",
            toughness="2",
            colors=("B",),
            subtypes="Zombie",
        )
        self.assertEqual(
            equipped_combat_damage_token_node_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=COMBAT_DAMAGE_TOKEN_CORE_MECHANICS,
            ),
            COMBAT_DAMAGE_TOKEN_DEPENDENCIES,
        )
        program = _combat_damage_program()
        self.assertTrue(is_equipped_combat_damage_token_program(program))
        self.assertTrue(is_closed_equipped_combat_damage_token_program(program))
        self.assertEqual(
            equipped_combat_damage_token_program_dependencies(program),
            COMBAT_DAMAGE_TOKEN_DEPENDENCIES,
        )

        bound = bind_equipped_combat_damage_token_quantity(
            effect,
            {"combat": True, "target_kind": "player", "amount": 4},
        )
        assert bound is not None
        self.assertEqual(bound["quantity"], 4)
        self.assertEqual(bound["name"], "Zombie Token")
        self.assertEqual(bound["characteristics"]["power"], "2")
        self.assertEqual(bound["characteristics"]["toughness"], "2")
        self.assertEqual(bound["characteristics"]["colors"], ["B"])

        self.assertIsNone(
            bind_equipped_combat_damage_token_quantity(
                effect,
                {"combat": True, "target_kind": "player", "amount": 0},
            )
        )
        with self.assertRaises(ValueError):
            bind_equipped_combat_damage_token_quantity(
                effect,
                {"combat": False, "target_kind": "player", "amount": 3},
            )
        with self.assertRaises(ValueError):
            bind_equipped_combat_damage_token_quantity(
                effect,
                {"combat": True, "target_kind": "player", "amount": True},
            )

    def test_resolve_grant_dedup_and_equipped_left_equipped_subtype_deathtouch(self) -> None:
        zombie_equipped = SimpleNamespace(object_id="obj-1", ref="obj-1", type_line="Creature — Zombie")
        other_zombie = SimpleNamespace(object_id="obj-2", ref="obj-2", type_line="Creature — Zombie")
        non_zombie = SimpleNamespace(object_id="obj-3", ref="obj-3", type_line="Creature — Human")
        battlefield = (zombie_equipped, other_zombie, non_zombie)

        class _Host:
            def __init__(self, objects: dict[str, SimpleNamespace]) -> None:
                self._objects = objects
                self.state = SimpleNamespace(players={"p1": SimpleNamespace(battlefield=battlefield)})
                self.logs: list[tuple] = []

            def _resolve_object(self, actor: str, ref: str, *, zones: set[str]) -> SimpleNamespace:
                del actor, zones
                if ref not in self._objects:
                    from quorune.errors import GameRuleError

                    raise GameRuleError("missing")
                return self._objects[ref]

            def _effective_card_data(self, card: SimpleNamespace) -> dict[str, str]:
                return {"type_line": card.type_line}

            def _type_parts(self, type_line: str) -> tuple[list[str], list[str], list[str]]:
                _, sub = type_line.split(" — ", 1)
                return ["Creature"], sub.split(), []

            def _log(self, *args: object, **kwargs: object) -> None:
                self.logs.append((args, kwargs))

        recorded: list[tuple] = []

        def _fake_create(host: object, *, source: object, targets: tuple, components: tuple, duration: object) -> tuple:
            recorded.append((source, targets, components, duration))
            return ()

        effect = equipped_subtype_deathtouch_effect("zombie")
        with (
            patch(
                "quorune.rules.equipped_combat_subtype_deathtouch.resolution_effect_source",
                return_value="src",
            ),
            patch(
                "quorune.rules.equipped_combat_subtype_deathtouch.create_resolution_continuous_effect_components",
                side_effect=_fake_create,
            ),
        ):
            host_live = _Host({"obj-1": zombie_equipped})
            res_live = resolve_equipped_subtype_deathtouch(
                host_live, effect, actor="p1", equipped_ref="obj-1"
            )
            self.assertTrue(res_live.equipped_included)
            self.assertEqual(res_live.keyword, GRANTED_KEYWORD)
            self.assertEqual(res_live.recipient_refs, ("obj-1", "obj-2"))

            host_left = _Host({})
            res_left = resolve_equipped_subtype_deathtouch(
                host_left, effect, actor="p1", equipped_ref="gone-obj"
            )
            self.assertFalse(res_left.equipped_included)
            self.assertEqual(res_left.recipient_refs, ("obj-1", "obj-2"))
            self.assertEqual(len(recorded), 2)


if __name__ == "__main__":
    unittest.main()
