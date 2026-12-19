"""Focused conformance tests for B9-w3 rules (CR 113.x and CR 115.x)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.announced_counter_allocation import (
    COUNTER_ALLOCATION_FIELD,
    announced_counter_target_schema,
)
from quorune.aura.runtime import aura_target_identities
from quorune.compiler.counter_permission_templates import fixed_counter_prohibition
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousOperation,
    Layer,
)
from quorune.counter_permission import CounterPlacementFact, FixedCounterProhibitionSpec
from quorune.enchant_spec import AuraRuleError
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.modular import ModularCounterTransferHandler
from quorune.semantic_runtime.action_permissions import (
    ACTION_PERMISSION_EVENT,
    ActionPermissionKind,
    ActionPermissionSourceContext,
)
from quorune.semantic_runtime.conditional_flash import (
    OWNED_FLASH_HANDLER,
    OWNED_FLASH_ZONES,
    OwnedOffBattlefieldFlashHandler,
    owned_flash_descriptor,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.hand_ninjutsu_grants import (
    HAND_NINJUTSU_GRANT_HANDLER,
    HAND_NINJUTSU_RECIPIENT,
    HandNinjutsuGrantHandler,
)
from quorune.semantic_runtime.hand_visibility import (
    HAND_VISIBILITY_HANDLER,
    HandVisibilityScope,
    StaticHandVisibilityHandler,
)
from quorune.semantic_runtime.self_graveyard_exile import SelfGraveyardExileHandler
from quorune.semantic_runtime.target_requirements import (
    FLAGBEARER_TARGET_EVENT,
    FlagbearerTargetRequirementHandler,
)
from quorune.semantic_runtime.target_restrictions import TargetRestrictionHandler
from quorune.semantic_runtime.turn_cast_grants import (
    TURN_CAST_TAPPED_HANDLER,
    turn_cast_rider_handlers,
)
from quorune.target_restrictions import TargetRestrictionSpec
from quorune.target_source import TargetingSource


class _RetargetHost:
    def __init__(self, *, illegal_refs: frozenset[str] = frozenset(), cards: dict | None = None):
        self.state = SimpleNamespace(players={}, cards=dict(cards or {}), stack=[])
        self.illegal_refs = illegal_refs

    def _target_snapshot(self, ref: str) -> dict:
        return {"ref": ref}

    def _group_target_submission(self, plan, targets):
        grouped: dict[str, list[str]] = {}
        idx = 0
        for group in plan.groups:
            grouped[group.group_id] = list(targets[idx : idx + group.max_targets])
            idx += group.max_targets
        return grouped

    def _validate_semantic_targets(self, actor, program, selected, **options):
        for entry in selected:
            if entry["ref"] in self.illegal_refs:
                raise GameRuleError(f"Illegal target {entry['ref']}")
        grouped: dict[str, list[str]] = {}
        for entry in selected:
            grouped.setdefault(entry["group"], []).append(entry["ref"])
        return [entry["ref"] for entry in selected], grouped


class B9w3RulesTests(unittest.TestCase):
    def test_b9w3_113_1b_player_ability_granted_by_static_hand_visibility(self):
        # CR 113.1b: An ability can be something that a player has that changes
        # how the game affects the player.
        handler = StaticHandVisibilityHandler()
        ctx = ActionPermissionSourceContext(
            source_ref="S1",
            source_logical_object_id="log-S1",
            source_semantic_key="sem-S1",
            source_controller="A",
            active_seats=("A", "B", "C", "D"),
        )
        # Positive: ALL_PLAYERS grants PUBLIC_HAND to every active player.
        all_perms = handler.lower(
            {
                "handler_id": HAND_VISIBILITY_HANDLER,
                "schema_version": 1,
                "event": ACTION_PERMISSION_EVENT,
                "scope": HandVisibilityScope.ALL_PLAYERS.value,
            },
            ctx,
        )
        self.assertEqual(tuple(p.player for p in all_perms), ("A", "B", "C", "D"))
        self.assertTrue(all(p.kind is ActionPermissionKind.PUBLIC_HAND for p in all_perms))
        # Interaction: SOURCE_OPPONENTS grants only to opponents, not the source controller.
        opp_perms = handler.lower(
            {
                "handler_id": HAND_VISIBILITY_HANDLER,
                "schema_version": 1,
                "event": ACTION_PERMISSION_EVENT,
                "scope": HandVisibilityScope.SOURCE_OPPONENTS.value,
            },
            ctx,
        )
        self.assertEqual(tuple(p.player for p in opp_perms), ("B", "C", "D"))
        # Interaction: inactive source controller grants no player abilities.
        inactive_ctx = ActionPermissionSourceContext(
            source_ref="S1",
            source_logical_object_id="log-S1",
            source_semantic_key="sem-S1",
            source_controller="Z",
            active_seats=("A", "B", "C", "D"),
        )
        self.assertEqual(
            handler.lower(
                {
                    "handler_id": HAND_VISIBILITY_HANDLER,
                    "schema_version": 1,
                    "event": ACTION_PERMISSION_EVENT,
                    "scope": "all_players",
                },
                inactive_ctx,
            ),
            (),
        )
        # Negative: unknown scope fails closed.
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "handler_id": HAND_VISIBILITY_HANDLER,
                    "schema_version": 1,
                    "event": ACTION_PERMISSION_EVENT,
                    "scope": "invalid_scope",
                },
                ctx,
            )

    def test_b9w3_113_6_zone_functioning_defaults_and_exceptions(self):
        # CR 113.6: Abilities usually function only on the stack (instant/sorcery)
        # or battlefield (other objects), with explicit off-battlefield exceptions.
        owned_flash = OwnedOffBattlefieldFlashHandler()
        desc = owned_flash_descriptor()
        self.assertEqual(desc["handler_id"], OWNED_FLASH_HANDLER)
        self.assertIn("113.6", owned_flash.rule_references)
        self.assertEqual(
            OWNED_FLASH_ZONES,
            ("command", "exile", "graveyard", "hand", "library", "stack"),
        )
        self.assertNotIn("battlefield", OWNED_FLASH_ZONES)
        # Positive: exact descriptor validates cleanly.
        owned_flash.validate(desc)
        # Negative: mutated descriptor fails closed.
        with self.assertRaises(SemanticNodeError):
            owned_flash.validate({**desc, "schema_version": 2})
        with self.assertRaises(SemanticNodeError):
            owned_flash.validate({**desc, "extra": True})
        # Interaction: graveyard replacement handler also cites CR 113.6 and
        # only activates on graveyard destination.
        gy_handler = SelfGraveyardExileHandler()
        self.assertIn("113.6", gy_handler.rule_references)
        gy_desc = {
            "handler_id": gy_handler.handler_id,
            "schema_version": 1,
            "event": "zone.change",
            "requires_complete_card_program": True,
        }
        gy_handler.validate(gy_desc)
        subject_exile = SimpleNamespace(
            destination="exile",
            logical_object_id="log-1",
            object_ref="O1",
        )
        subject_gy = SimpleNamespace(
            destination="graveyard",
            logical_object_id="log-1",
            object_ref="O1",
        )
        self.assertEqual(
            gy_handler.subject_replacement_effects(gy_desc, subject=subject_exile, component_id="c1"),
            (),
        )
        self.assertEqual(
            len(gy_handler.subject_replacement_effects(gy_desc, subject=subject_gy, component_id="c1")),
            1,
        )

    def test_b9w3_113_6a_characteristic_defining_ability_flag_is_strict(self):
        # CR 113.6a: Characteristic-defining abilities function everywhere, even
        # outside the game and before the game begins.
        cda = ContinuousEffect(
            effect_id="cda-1",
            source_id="src-1",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7a",
            timestamp=1,
            operations=(ContinuousOperation("set_power_toughness", (2, 2)),),
            characteristic_defining=True,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
        )
        non_cda = ContinuousEffect(
            effect_id="eff-1",
            source_id="src-1",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7b",
            timestamp=2,
            operations=(ContinuousOperation("set_power_toughness", (3, 3)),),
            characteristic_defining=False,
            origin=ContinuousEffectOrigin.OBJECT,
        )
        self.assertTrue(cda.characteristic_defining)
        self.assertFalse(non_cda.characteristic_defining)
        # Negative: non-boolean characteristic_defining fails closed.
        with self.assertRaises(ContinuousEffectError):
            ContinuousEffect(
                effect_id="bad-1",
                source_id="src-1",
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7a",
                timestamp=1,
                operations=(ContinuousOperation("set_power_toughness", (1, 1)),),
                characteristic_defining="yes",  # type: ignore[arg-type]
            )
        # Interaction: CDA vs non-CDA preserve distinct sublayer ordering metadata.
        self.assertNotEqual(cda.sublayer, non_cda.sublayer)

    def test_b9w3_113_6h_entry_modification_rider_handler_validates_closed_shape(self):
        # CR 113.6h: An object's ability that modifies how it enters the
        # battlefield functions as that object is entering the battlefield.
        riders = {h.handler_id: h for h in turn_cast_rider_handlers()}
        tapped_handler = riders[TURN_CAST_TAPPED_HANDLER]
        self.assertIn("614.12", tapped_handler.rule_references)
        self.assertEqual(tapped_handler.cast_rider, "tapped_entry")
        # Negative: malformed descriptor fails closed.
        with self.assertRaises(SemanticNodeError):
            tapped_handler.validate({"handler_id": TURN_CAST_TAPPED_HANDLER, "schema_version": 1})
        with self.assertRaises(SemanticNodeError):
            tapped_handler.validate(
                {
                    "handler_id": TURN_CAST_TAPPED_HANDLER,
                    "schema_version": 1,
                    "event": tapped_handler.event,
                    "requires_complete_card_program": False,
                    "grant": {},
                }
            )

    def test_b9w3_113_6i_counter_prohibition_spec_blocks_self_on_battlefield_and_reports_zone_limit(self):
        # CR 113.6i: An object's ability that states counters can't be put on that
        # object functions as it enters the battlefield and while on the battlefield.
        spec = fixed_counter_prohibition(
            "This creature can't have counters put on it.",
            source_name="Test Construct",
        )
        self.assertIsInstance(spec, FixedCounterProhibitionSpec)
        self.assertEqual(spec.target_kind, "permanent")
        self.assertEqual(spec.relation, "self")
        # Positive (battlefield): blocks +1/+1 counter on self.
        self_bf = CounterPlacementFact(
            subject_kind="permanent",
            subject_id="obj-1",
            counter_name="+1/+1",
            amount=1,
            controller="A",
            zone="battlefield",
            types=("creature",),
        )
        self.assertTrue(spec.blocks(self_bf, source_object_id="obj-1", source_controller="A"))
        # Negative: does not block a different permanent or zero amount.
        other_bf = CounterPlacementFact(
            subject_kind="permanent",
            subject_id="obj-2",
            counter_name="+1/+1",
            amount=1,
            controller="A",
            zone="battlefield",
            types=("creature",),
        )
        self.assertFalse(spec.blocks(other_bf, source_object_id="obj-1", source_controller="A"))
        zero_bf = CounterPlacementFact(
            subject_kind="permanent",
            subject_id="obj-1",
            counter_name="+1/+1",
            amount=0,
            controller="A",
            zone="battlefield",
            types=("creature",),
        )
        self.assertFalse(spec.blocks(zero_bf, source_object_id="obj-1", source_controller="A"))
        # Interaction: entering-from-stack/hand fact is not currently blocked by blocks().
        self_stack = CounterPlacementFact(
            subject_kind="permanent",
            subject_id="obj-1",
            counter_name="+1/+1",
            amount=1,
            controller="A",
            zone="stack",
            types=("creature",),
        )
        self.assertFalse(spec.blocks(self_stack, source_object_id="obj-1", source_controller="A"))

    def test_b9w3_113_6j_hand_ninjutsu_functions_from_hand_zone(self):
        # CR 113.6j: An object's activated ability whose cost can't be paid while
        # on the battlefield functions from any zone in which its cost can be paid.
        handler = HandNinjutsuGrantHandler()
        self.assertEqual(HAND_NINJUTSU_RECIPIENT.zones, ("hand",))
        self.assertEqual(HAND_NINJUTSU_RECIPIENT.types_all, ("creature",))
        # Negative: wrong zone or malformed modifier fails closed.
        with self.assertRaises(SemanticNodeError):
            handler.validate(
                {
                    "handler_id": HAND_NINJUTSU_GRANT_HANDLER,
                    "schema_version": 1,
                    "event": "characteristics.evaluate",
                    "predicate": {"zones": ["battlefield"], "types_all": ["creature"]},
                    "modifier": {"add_ability_fragments": [{}]},
                }
            )
        with self.assertRaises(SemanticNodeError):
            handler.validate(
                {
                    "handler_id": HAND_NINJUTSU_GRANT_HANDLER,
                    "schema_version": 1,
                    "event": "characteristics.evaluate",
                    "predicate": HAND_NINJUTSU_RECIPIENT.to_dict(),
                    "modifier": {"add_ability_fragments": []},
                }
            )
        # Interaction: wrong handler id fails closed.
        with self.assertRaises(SemanticNodeError):
            handler.validate(
                {
                    "handler_id": "wrong.handler",
                    "schema_version": 1,
                    "event": "characteristics.evaluate",
                    "predicate": HAND_NINJUTSU_RECIPIENT.to_dict(),
                    "modifier": {"add_ability_fragments": [{}]},
                }
            )

    def test_b9w3_115_1a_spell_targeting_requirement_and_restriction(self):
        # CR 115.1a: An instant or sorcery spell is targeted if its spell ability
        # uses "target [something]".
        req = FlagbearerTargetRequirementHandler()
        self.assertIn("115.1a", req.rule_references)
        req.validate(req.descriptor())
        with self.assertRaises(SemanticNodeError):
            req.validate({**req.descriptor(), "event": "wrong.event"})
        # Positive: spell restriction blocks matching spell source.
        spec = TargetRestrictionSpec(
            affected="controlled_creatures",
            kinds=("spell",),
            controller_relation="acting_opponent",
            colors_any=("R",),
        )
        red_spell = TargetingSource(
            kind="spell",
            source_controller="B",
            colors=frozenset({"R"}),
            card_types=frozenset({"instant"}),
            subtypes=frozenset(),
        )
        blue_spell = TargetingSource(
            kind="spell",
            source_controller="B",
            colors=frozenset({"U"}),
            card_types=frozenset({"instant"}),
            subtypes=frozenset(),
        )
        self.assertTrue(spec.blocks(red_spell, acting_controller="B", observer_controller="A"))
        # Negative: wrong color or own controller is not blocked.
        self.assertFalse(spec.blocks(blue_spell, acting_controller="B", observer_controller="A"))
        self.assertFalse(spec.blocks(red_spell, acting_controller="A", observer_controller="A"))
        # Interaction: an ability source is not matched by a spell-only restriction.
        red_ability = TargetingSource(
            kind="ability",
            source_controller="B",
            colors=frozenset({"R"}),
            card_types=frozenset({"creature"}),
            subtypes=frozenset(),
        )
        self.assertFalse(spec.blocks(red_ability, acting_controller="B", observer_controller="A"))

    def test_b9w3_115_1b_aura_spell_target_identity_and_restriction(self):
        # CR 115.1b: Aura spells are always targeted; Aura target identity
        # distinguishes players and objects without leaking private state.
        card = CardInstance(
            object_id="obj-c1",
            ref="C1",
            oracle_id="ora-c1",
            printed_name="Grizzly Bears",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        player = SimpleNamespace(in_game=True, seat="B")
        host = SimpleNamespace(state=SimpleNamespace(players={"B": player}, cards={"obj-c1": card}))
        # Object identity resolves to "object:<logical_object_id>".
        ids = aura_target_identities(host, ("C1",))
        self.assertEqual(ids, {"C1": f"object:{card.logical_object_id}"})
        # Negative: missing target raises AuraRuleError.
        with self.assertRaises(AuraRuleError):
            aura_target_identities(host, ("MISSING",))
        # Interaction: Aura-subtype restriction matches aura spells and ignores non-aura spells.
        aura_spec = TargetRestrictionSpec(
            affected="source",
            kinds=("spell",),
            subtypes_all=("aura",),
        )
        aura_spell = TargetingSource(
            kind="spell",
            source_controller="B",
            colors=frozenset({"W"}),
            card_types=frozenset({"enchantment"}),
            subtypes=frozenset({"aura"}),
        )
        non_aura_spell = TargetingSource(
            kind="spell",
            source_controller="B",
            colors=frozenset({"W"}),
            card_types=frozenset({"enchantment"}),
            subtypes=frozenset(),
        )
        self.assertTrue(aura_spec.blocks(aura_spell, acting_controller="B", observer_controller="A"))
        self.assertFalse(aura_spec.blocks(non_aura_spell, acting_controller="B", observer_controller="A"))

    def test_b9w3_115_1c_activated_ability_targeting_and_source_controller(self):
        # CR 115.1c: An activated ability is targeted if it uses "target [something]".
        req = FlagbearerTargetRequirementHandler()
        self.assertIn("115.1c", req.rule_references)
        spec = TargetRestrictionSpec(
            affected="creatures",
            kinds=("ability",),
            controller_relation="source_opponent",
        )
        opp_ability = TargetingSource(
            kind="ability",
            source_controller="B",
            colors=frozenset(),
            card_types=frozenset({"artifact"}),
            subtypes=frozenset(),
        )
        own_ability = TargetingSource(
            kind="ability",
            source_controller="A",
            colors=frozenset(),
            card_types=frozenset({"artifact"}),
            subtypes=frozenset(),
        )
        # Positive: opposing ability source is blocked.
        self.assertTrue(spec.blocks(opp_ability, acting_controller="B", observer_controller="A"))
        # Negative: own ability source is allowed even if activated by an opponent.
        self.assertFalse(spec.blocks(own_ability, acting_controller="B", observer_controller="A"))
        # Interaction: TargetRestrictionHandler validates closed descriptor shape.
        handler = TargetRestrictionHandler()
        parsed = handler.validate(
            {
                "handler_id": handler.handler_id,
                "schema_version": 1,
                "event": handler.event,
                "restrictions": [spec.to_dict()],
            }
        )
        self.assertEqual(parsed, (spec,))
        with self.assertRaises(SemanticNodeError):
            handler.validate(
                {
                    "handler_id": handler.handler_id,
                    "schema_version": 1,
                    "event": handler.event,
                    "restrictions": [],
                }
            )

    def test_b9w3_115_1d_and_115_1e_triggered_and_keyword_modular_targeting(self):
        # CR 115.1d & 115.1e: Triggered abilities (and keyword abilities such as
        # modular, CR 702.43a) can represent targeted triggered abilities.
        modular = ModularCounterTransferHandler()
        self.assertIn("CR 115.1d", modular.rule_references)
        self.assertIn("CR 702.43a", modular.rule_references)
        bad_effect = {
            "op": "offer_modular_counter_transfer",
            "player": "A",
            "card": "C1",
            "amount": 1,
            "counter_snapshot": {"+1/+1": 1},
            "source": "S1",
            "rule_id": "999.99",
        }
        ctx = SimpleNamespace(
            actor="A",
            stack_ref="stack-1",
            stack_label="Modular trigger",
            query=SimpleNamespace(card=lambda ref: None, active_seats=("A", "B", "C", "D")),
        )
        # Negative: wrong rule_id fails closed.
        with self.assertRaises(SemanticChoiceError):
            modular.prepare(bad_effect, ctx)
        # Negative: mismatched counter transfer count fails closed.
        mismatch = {**bad_effect, "rule_id": "702.43a", "amount": 5}
        with self.assertRaises(SemanticChoiceError):
            modular.prepare(mismatch, ctx)
        # Interaction: TargetRestrictionHandler rule references include 115.1d.
        tr_handler = TargetRestrictionHandler()
        self.assertIn("115.1d", tr_handler.rule_references)

    def test_b9w3_115_7b_change_a_target_changes_exactly_one(self):
        # CR 115.7b: "change a target" allows changing only one target.
        host = _RetargetHost()
        schema = {"groups": [{"id": k, "zones": ["battlefield"], "count": 1} for k in "xyz"]}
        groups = {k: [r] for k, r in zip("xyz", "abc")}
        snaps = {r: {"ref": r} for r in "abc"}
        # Positive: changing exactly 1 target succeeds.
        res = prepare_copy_targets(
            host,
            actor="P2",
            schema=schema,
            modes=(),
            source_ref=None,
            original_targets=list("abc"),
            original_groups=groups,
            original_snapshots=snaps,
            submitted=list("adc"),
            change=TargetChange.ONE,
        )
        self.assertEqual(res.targets, ("a", "d", "c"))
        # Negative: changing 0 targets fails closed.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=list("abc"),
                original_groups=groups,
                original_snapshots=snaps,
                submitted=list("abc"),
                change=TargetChange.ONE,
            )
        # Negative: changing 2 targets fails closed.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=list("abc"),
                original_groups=groups,
                original_snapshots=snaps,
                submitted=list("ade"),
                change=TargetChange.ONE,
            )

    def test_b9w3_115_7c_change_any_targets_allows_subset_and_rejects_fake_change(self):
        # CR 115.7c: "change any targets" allows changing any number of targets.
        host = _RetargetHost()
        schema = {"groups": [{"id": k, "zones": ["battlefield"], "count": 1} for k in "xyz"]}
        groups = {k: [r] for k, r in zip("xyz", "abc")}
        snaps = {r: {"ref": r} for r in "abc"}
        # Positive: changing 2 of 3 targets succeeds.
        res = prepare_copy_targets(
            host,
            actor="P2",
            schema=schema,
            modes=(),
            source_ref=None,
            original_targets=list("abc"),
            original_groups=groups,
            original_snapshots=snaps,
            submitted=list("ade"),
            change=TargetChange.ANY,
        )
        self.assertEqual(res.targets, ("a", "d", "e"))
        # Positive: retaining all 3 targets via explicit retain succeeds.
        retained = prepare_copy_targets(
            host,
            actor="P2",
            schema=schema,
            modes=(),
            source_ref=None,
            original_targets=list("abc"),
            original_groups=groups,
            original_snapshots=snaps,
            submitted=None,
            change=TargetChange.ANY,
        )
        self.assertEqual(retained.targets, ("a", "b", "c"))
        # Negative: electing an identical target {"ref": "a"} fails closed.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=list("abc"),
                original_groups=groups,
                original_snapshots=snaps,
                submitted=[{"ref": "a"}, "b", "c"],
                change=TargetChange.ANY,
            )

    def test_b9w3_115_7e_only_final_target_set_evaluated_for_legality(self):
        # CR 115.7e: When changing targets or choosing new targets, only the
        # final set of targets is evaluated to determine whether the change is legal.
        host = _RetargetHost(illegal_refs=frozenset({"illegal"}))
        schema = {"groups": [{"id": k, "zones": ["battlefield"], "count": 1} for k in "xyz"]}
        groups = {k: [r] for k, r in zip("xyz", "abc")}
        snaps = {r: {"ref": r} for r in "abc"}
        # Positive: final swapped set (b, c, a) is legal as a whole.
        swapped = prepare_copy_targets(
            host,
            actor="P2",
            schema=schema,
            modes=(),
            source_ref=None,
            original_targets=list("abc"),
            original_groups=groups,
            original_snapshots=snaps,
            submitted=list("bca"),
            change=TargetChange.ALL,
        )
        self.assertEqual(swapped.targets, ("b", "c", "a"))
        # Negative: final set containing an illegal target is rejected atomically.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=list("abc"),
                original_groups=groups,
                original_snapshots=snaps,
                submitted=["d", "illegal", "f"],
                change=TargetChange.ALL,
            )
        # Original groups are never mutated.
        self.assertEqual(groups, {"x": ["a"], "y": ["b"], "z": ["c"]})

    def test_b9w3_115_7f_divided_allocation_cannot_change_count_or_division(self):
        # CR 115.7f: When changing targets or choosing new targets for a spell or
        # ability that divides/distributes an effect, the original division can't be changed.
        host = _RetargetHost()
        schema = announced_counter_target_schema()
        self.assertIn(COUNTER_ALLOCATION_FIELD, schema)
        # Original announcement chose 2 targets (so division is fixed across 2 slots).
        groups = {"target_0": ["a", "b"]}
        snaps = {"a": {"ref": "a"}, "b": {"ref": "b"}}
        # Positive: retargeting preserves exact 2-slot structure.
        res = prepare_copy_targets(
            host,
            actor="P2",
            schema=schema,
            modes=(),
            source_ref=None,
            original_targets=["a", "b"],
            original_groups=groups,
            original_snapshots=snaps,
            submitted=["c", "d"],
            change=TargetChange.RESELECT,
        )
        self.assertEqual(res.targets, ("c", "d"))
        # Negative: changing the number of targets (3 instead of 2) fails closed.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=["a", "b"],
                original_groups=groups,
                original_snapshots=snaps,
                submitted=["c", "d", "e"],
                change=TargetChange.RESELECT,
            )
        # Negative: collapsing to 1 target fails closed.
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(
                host,
                actor="P2",
                schema=schema,
                modes=(),
                source_ref=None,
                original_targets=["a", "b"],
                original_groups=groups,
                original_snapshots=snaps,
                submitted=["c"],
                change=TargetChange.RESELECT,
            )


if __name__ == "__main__":
    unittest.main()
