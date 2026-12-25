"""Focused conformance tests for B9-w2 rules (CR 111.2, 113.x, 115.1x, 115.7x, 115.8)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.compiled_cast_timing import compiled_conditional_flash_stack_effects
from quorune.deck_copy_limits import DeckCopyLimitSpec
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.semantic_runtime.activation_restrictions import (
    ActivationRestrictionContext,
    SemanticNodeError,
)
from quorune.stack_counter import _validate_counter_category, stack_item_can_be_countered
from quorune.stack_target_change_model import (
    MANDATORY_STACK_TARGET_CHANGE_FIELD,
    OPTIONAL_STACK_TARGET_CHANGE_FIELD,
    OptionalStackTargetChangeSpec,
    SingleStackTargetChangeSpec,
    StackSpellControlHistory,
    is_mandatory_single_stack_target_change,
    is_optional_stack_target_change,
    matches_announced_stack_target,
    matches_single_announced_stack_target,
)
from quorune.token_creation import PreparedTokenObject, _card_from_token_plan
from stack_item_support import make_stack_item as _build_stack_item


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner: str = "A",
    controller: str = "A",
    zone: str = "battlefield",
    name: str = "Fixture",
    annotations: dict | None = None,
    face_down: bool = False,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"oracle-{ref}",
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        annotations=dict(annotations or {}),
        face_down=face_down,
    )


def _make_stack_item(
    ref: str,
    kind: str,
    *,
    controller: str = "A",
    card_object_id: str | None = None,
    source_object_id: str | None = None,
    semantic_key: str | None = None,
    targets: list[str] | None = None,
    modes: list[int] | None = None,
    context: dict | None = None,
) -> StackItem:
    return _build_stack_item(
        stack_id=f"stack:{ref}", ref=ref, kind=kind, controller=controller, label=f"{kind}:{ref}",
        card_object_id=card_object_id, source_object_id=source_object_id, semantic_key=semantic_key,
        targets=list(targets or []), modes=list(modes or []), context=dict(context or {}),
    )


class B9w2RulesTests(unittest.TestCase):
    def test_b9w2_111_2_token_owner_and_controller_are_creator(self):
        # CR 111.2: The player who creates a token is its owner. The token enters
        # the battlefield under that player's control.
        host = SimpleNamespace(
            seats=("A", "B", "C", "D"),
            state=SimpleNamespace(
                turn_sequence=1,
                turn_count=1,
                players={
                    seat: SimpleNamespace(zones={"battlefield": []}, turns_begun=0)
                    for seat in ("A", "B", "C", "D")
                },
                battlefield_acquisitions={},
            ),
        )
        for creator in ("A", "C"):
            plan = PreparedTokenObject(
                ref=f"T-{creator}",
                object_id=f"tok-{creator}",
                oracle_id=f"tok-oracle-{creator}",
                printed_name="Soldier",
                annotations={},
                zone_timestamp=10 if creator == "A" else 11,
                tapped=False,
                attacking=None,
                battle_protector=None,
                temporary_keywords=(),
                aura_target_ref=None,
                replacement_component=None,
                equipment_entry_target=None,
                aura_target_identity=None,
                effect_entry_counters=(),
            )
            token = _card_from_token_plan(host, creator, plan)
            self.assertTrue(token.is_token)
            self.assertEqual("battlefield", token.zone)
            self.assertEqual(creator, token.owner)
            self.assertEqual(creator, token.controller)
            # Negative/interaction: later control change does not alter owner.
            token.controller = "B"
            self.assertEqual(creator, token.owner)
            self.assertEqual("B", token.controller)

    def test_b9w2_113_4_mana_ability_status_requires_explicit_boolean(self):
        # CR 113.4: Mana abilities are a distinct subset of activated/triggered
        # abilities tracked separately for activation restriction checks.
        mana_ctx = ActivationRestrictionContext(
            restriction_source_ref="S1",
            chosen_name="Sol Ring",
            candidate_source_name="Sol Ring",
            candidate_is_mana_ability=True,
            restriction_source_controller="A",
            restriction_attached_object_id=None,
            restriction_attached_player=None,
            candidate_row=None,
            candidate_is_loyalty_ability=False,
        )
        nonmana_ctx = ActivationRestrictionContext(
            restriction_source_ref="S1",
            chosen_name="Sol Ring",
            candidate_source_name="Sol Ring",
            candidate_is_mana_ability=False,
            restriction_source_controller="A",
            restriction_attached_object_id=None,
            restriction_attached_player=None,
            candidate_row=None,
            candidate_is_loyalty_ability=False,
        )
        self.assertTrue(mana_ctx.candidate_is_mana_ability)
        self.assertFalse(nonmana_ctx.candidate_is_mana_ability)
        # Negative: non-boolean mana-ability flag fails closed.
        with self.assertRaises(SemanticNodeError):
            ActivationRestrictionContext(
                restriction_source_ref="S1",
                chosen_name="Sol Ring",
                candidate_source_name="Sol Ring",
                candidate_is_mana_ability=1,  # type: ignore[arg-type]
                restriction_source_controller="A",
                restriction_attached_object_id=None,
                restriction_attached_player=None,
                candidate_row=None,
                candidate_is_loyalty_ability=False,
            )

    def test_b9w2_113_6e_conditional_flash_only_evaluates_face_up_on_stack(self):
        # CR 113.6e: A self-granted cast/play timing ability functions on the stack
        # while face-up, not from the battlefield/graveyard or when face-down.
        host = SimpleNamespace(card_record=lambda _card: None)
        for zone in ("battlefield", "hand", "graveyard", "exile"):
            card = _make_card(f"c-{zone}", f"R-{zone}", zone=zone)
            self.assertEqual((), compiled_conditional_flash_stack_effects(host, card))
        face_down_stack = _make_card("c-fd", "R-fd", zone="stack", face_down=True)
        self.assertEqual((), compiled_conditional_flash_stack_effects(host, face_down_stack))
        # On stack and face-up with no card record, safely yields no effects.
        face_up_stack = _make_card("c-fu", "R-fu", zone="stack", face_down=False)
        self.assertEqual((), compiled_conditional_flash_stack_effects(host, face_up_stack))

    def test_b9w2_113_6g_cant_be_countered_protects_object_on_stack(self):
        # CR 113.6g: An object's ability that states it can't be countered functions
        # on the stack; player-level spell protection covers spells only, not abilities.
        protected_card = _make_card(
            "card-prot", "CP", zone="stack", annotations={"cant_be_countered": True}
        )
        normal_card = _make_card("card-norm", "CN", zone="stack")
        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={protected_card.object_id: protected_card, normal_card.object_id: normal_card},
                players={
                    "A": SimpleNamespace(stats={"spells_cant_be_countered_until_end": True}),
                    "B": SimpleNamespace(stats={}),
                },
                stack=[],
                continuous_effects=[],
                static_effects=[],
                turn_history=None,
            ),
            _semantic_event_sources=lambda *, zones: (),
            _active_stack_item=lambda: None,
            static_stack_item_uncounterable=lambda _item: False,
        )
        # Positive: context flag blocks countering for spells and abilities alike.
        self.assertFalse(
            stack_item_can_be_countered(
                host, _make_stack_item("S1", "spell", controller="B", card_object_id="card-norm", context={"cant_be_countered": True})
            )
        )
        self.assertFalse(
            stack_item_can_be_countered(
                host, _make_stack_item("S2", "activated_ability", controller="B", context={"cant_be_countered": True})
            )
        )
        # Positive: card annotation on stack protects the spell.
        self.assertFalse(
            stack_item_can_be_countered(
                host, _make_stack_item("S3", "spell", controller="B", card_object_id="card-prot")
            )
        )
        # Negative: unprotected spell under player B can be countered.
        self.assertTrue(
            stack_item_can_be_countered(
                host, _make_stack_item("S4", "spell", controller="B", card_object_id="card-norm")
            )
        )
        # Interaction: player A's spell protection protects spells/copies, NOT abilities.
        self.assertFalse(
            stack_item_can_be_countered(
                host, _make_stack_item("S5", "spell", controller="A", card_object_id="card-norm")
            )
        )
        self.assertFalse(
            stack_item_can_be_countered(
                host, _make_stack_item("S6", "spell_copy", controller="A")
            )
        )
        self.assertTrue(
            stack_item_can_be_countered(
                host, _make_stack_item("S7", "activated_ability", controller="A")
            )
        )
        self.assertTrue(
            stack_item_can_be_countered(
                host, _make_stack_item("S8", "triggered_ability", controller="A")
            )
        )

    def test_b9w2_113_6n_deck_copy_limit_spec_validates_pregame_copy_limits(self):
        # CR 113.6n: Abilities modifying deck construction rules (such as printed
        # copy limits) are modeled as closed pregame specs.
        unlimited = DeckCopyLimitSpec("Relentless Rats", None)
        self.assertEqual(unlimited, DeckCopyLimitSpec.from_dict(unlimited.to_dict()))
        seven = DeckCopyLimitSpec("Seven Dwarves", 7)
        self.assertEqual(seven, DeckCopyLimitSpec.from_dict(seven.to_dict()))
        # Negative: invalid limits, unnormalized names, and malformed mappings fail closed.
        for bad_name, bad_max in (("", 7), ("Relentless  Rats", None), ("Test", 0), ("Test", -1), ("Test", True)):
            with self.assertRaises(ValueError):
                DeckCopyLimitSpec(bad_name, bad_max)
        with self.assertRaises(ValueError):
            DeckCopyLimitSpec.from_dict({"card_name": "Seven Dwarves"})
        with self.assertRaises(ValueError):
            DeckCopyLimitSpec.from_dict({"card_name": "Seven Dwarves", "maximum": 7, "extra": 1})

    def test_b9w2_113_7_ability_stack_item_pins_source_distinct_from_controller(self):
        # CR 113.7: The source of an activated or triggered ability on the stack
        # is the object that generated it, independent of its controller and targets.
        source_card = _make_card("src-1", "SRC", owner="A", controller="B")
        activated = _make_stack_item(
            "AB1", "activated_ability", controller="B", source_object_id=source_card.object_id, targets=["T1"]
        )
        triggered = _make_stack_item(
            "TR1", "triggered_ability", controller="B", source_object_id=source_card.object_id, targets=["T2"]
        )
        self.assertEqual("src-1", activated.source_object_id)
        self.assertEqual("src-1", triggered.source_object_id)
        self.assertEqual("B", activated.controller)
        self.assertNotEqual(activated.source_object_id, activated.targets[0])
        # Control change of the source object does not rewrite the stack item's source or controller.
        source_card.controller = "C"
        self.assertEqual("src-1", activated.source_object_id)
        self.assertEqual("B", activated.controller)

    def test_b9w2_113_9_abilities_on_stack_are_not_spells_and_static_cannot_be_countered(self):
        # CR 113.9: Activated/triggered abilities aren't spells and can't be countered
        # by effects that only counter spells; static abilities don't use the stack.
        def _host_with_parent(target_ref: str, schema: dict):
            parent = _make_stack_item(
                "COUNTER",
                "spell",
                controller="B",
                targets=[target_ref],
                context={"currently_resolving": True, "target_schema_override": schema},
            )
            return SimpleNamespace(
                state=SimpleNamespace(stack=[parent], cards={}, players={}),
                semantics={},
                _stack_target_schema=lambda p, _prog: p.context.get("target_schema_override"),
            )

        spell = _make_stack_item("SP1", "spell")
        spell_copy = _make_stack_item("SP2", "spell_copy")
        act = _make_stack_item("AC1", "activated_ability")
        act_copy = _make_stack_item("AC2", "activated_ability_copy")
        trig = _make_stack_item("TR1", "triggered_ability")

        # Spell-only counter accepts spells/copies, rejects abilities.
        spell_schema = {"categories": ["spell"]}
        _validate_counter_category(_host_with_parent("SP1", spell_schema), spell)
        _validate_counter_category(_host_with_parent("SP2", spell_schema), spell_copy)
        for ab in (act, act_copy, trig):
            with self.assertRaises(GameRuleError):
                _validate_counter_category(_host_with_parent(ab.ref, spell_schema), ab)

        # Ability-only counter accepts activated/triggered abilities, rejects spells.
        ab_schema = {"categories": ["ability"]}
        for ab in (act, act_copy, trig):
            _validate_counter_category(_host_with_parent(ab.ref, ab_schema), ab)
        for sp in (spell, spell_copy):
            with self.assertRaises(GameRuleError):
                _validate_counter_category(_host_with_parent(sp.ref, ab_schema), sp)

        # Activated-ability-only counter rejects triggered abilities and spells.
        act_schema = {"predicate": "activated_ability"}
        _validate_counter_category(_host_with_parent("AC1", act_schema), act)
        _validate_counter_category(_host_with_parent("AC2", act_schema), act_copy)
        for non_act in (trig, spell):
            with self.assertRaises(GameRuleError):
                _validate_counter_category(_host_with_parent(non_act.ref, act_schema), non_act)

        # Static abilities don't use the stack and can't be countered.
        minimal_host = SimpleNamespace(
            state=SimpleNamespace(cards={}, players={}),
            static_stack_item_uncounterable=lambda _item: False,
        )
        self.assertFalse(stack_item_can_be_countered(minimal_host, _make_stack_item("ST1", "static_ability")))

    def test_b9w2_115_7_stack_target_change_specs_and_policy_markers_fail_closed(self):
        # CR 115.7: Changing targets uses explicit closed retarget instructions with
        # mutually exclusive policy markers; malformed policies fail closed.
        single = SingleStackTargetChangeSpec(spell_or_ability=True)
        opt = OptionalStackTargetChangeSpec(spell_or_ability=False)
        self.assertEqual(["spell", "ability"], single.target_schema["categories"])
        self.assertEqual(["spell"], opt.target_schema["categories"])
        self.assertTrue(is_mandatory_single_stack_target_change(single.effects[0]))
        self.assertFalse(is_optional_stack_target_change(single.effects[0]))
        self.assertTrue(is_optional_stack_target_change(opt.effects[0]))
        self.assertFalse(is_mandatory_single_stack_target_change(opt.effects[0]))

        # Negative: mixing both policy markers or wrong version/op fails closed.
        with self.assertRaises(ValueError):
            is_mandatory_single_stack_target_change({
                "op": "retarget_stack_item",
                MANDATORY_STACK_TARGET_CHANGE_FIELD: 1,
                OPTIONAL_STACK_TARGET_CHANGE_FIELD: 1,
            })
        with self.assertRaises(ValueError):
            is_optional_stack_target_change({"op": "copy_stack_item", OPTIONAL_STACK_TARGET_CHANGE_FIELD: 1})
        with self.assertRaises(ValueError):
            SingleStackTargetChangeSpec("spell")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            OptionalStackTargetChangeSpec(1)  # type: ignore[arg-type]

        # Interaction: control history tracks acquisition and player departure cleanly.
        hist = StackSpellControlHistory("A").acquire("B").acquire("C")
        self.assertEqual("C", hist.controller)
        self.assertEqual("B", hist.without({"C"}).controller)
        self.assertEqual("A", hist.without({"B", "C"}).controller)
        self.assertEqual(hist, StackSpellControlHistory.from_dict(hist.to_dict()))

    def test_b9w2_115_7a_single_and_announced_stack_target_matchers(self):
        # CR 115.7a / 115.7: Single-target vs multi-target stack matchers require
        # represented stack kinds and exact announced target slot counts.
        zero = _make_stack_item("Z0", "spell", targets=[])
        one = _make_stack_item("O1", "spell", targets=["T1"])
        one_ab = _make_stack_item("O2", "activated_ability", targets=["T1"])
        one_trig = _make_stack_item("O3", "triggered_ability", targets=["T1"])
        two = _make_stack_item("M2", "spell", targets=["T1", "T2"])
        non_rep = _make_stack_item("S1", "static_ability", targets=["T1"])

        self.assertFalse(matches_single_announced_stack_target(zero))
        self.assertTrue(matches_single_announced_stack_target(one))
        self.assertTrue(matches_single_announced_stack_target(one_ab))
        self.assertTrue(matches_single_announced_stack_target(one_trig))
        self.assertFalse(matches_single_announced_stack_target(two))
        self.assertFalse(matches_single_announced_stack_target(non_rep))

        self.assertFalse(matches_announced_stack_target(zero))
        self.assertTrue(matches_announced_stack_target(one))
        self.assertTrue(matches_announced_stack_target(two))
        self.assertFalse(matches_announced_stack_target(non_rep))

    def test_b9w2_115_8_modal_stack_item_preserves_modes_on_target_reselection_model(self):
        # CR 115.8: Changing targets of a modal spell or ability doesn't allow
        # changing its chosen modes; retarget descriptors carry no mode field.
        modal_item = _make_stack_item("MOD1", "spell", targets=["T1"], modes=[0, 2])
        self.assertEqual([0, 2], modal_item.modes)
        single_eff = SingleStackTargetChangeSpec(True).effects[0]
        opt_eff = OptionalStackTargetChangeSpec(True).effects[0]
        self.assertNotIn("modes", single_eff)
        self.assertNotIn("modes", opt_eff)
        self.assertEqual({"op", "stack", MANDATORY_STACK_TARGET_CHANGE_FIELD}, set(single_eff))
        self.assertEqual({"op", "stack", OPTIONAL_STACK_TARGET_CHANGE_FIELD}, set(opt_eff))


if __name__ == "__main__":
    unittest.main()
