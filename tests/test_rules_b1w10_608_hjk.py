from __future__ import annotations

import copy
import unittest

from common import keep_all, load_assets, make_session
from quorune.characteristic_evaluation import type_parts as type_line_parts
from quorune.model import CardInstance, GameState, StackItem
from quorune.object_predicate import ObjectQueryError, ObjectQuerySpec
from quorune.object_query import (
    CharacteristicProjection,
    CharacteristicProjectionSpec,
    characteristic_matches_isolated,
    object_query_result,
    project_object_characteristics,
)
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.values import (
    GameInfoQuerySpec,
    InformationSourceKind,
    OneTimeGameInfoCache,
    OneTimeGameInfoResult,
    UntargetedLogicalObjectHandle,
    UntargetedObjectOrigin,
    bind_untargeted_logical_object,
    capture_object_lki,
    resolve_object_action_actor,
    resolve_one_time_game_info,
    resolve_semantic_value,
    resolve_untargeted_handle_from_item,
    resolve_untargeted_logical_object,
    store_untargeted_handle_in_context,
)
from quorune.target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericCharacteristicSpec,
    TargetNumericComparison,
)
from native_database_fixture import native_database_teardown


class B1w10Cr608HjkTests(unittest.TestCase):
    """Conformance tests closing CR 608.2h, 608.2j, and 608.2k."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session, engine

    def put_any_creature_on_battlefield(
        self, engine, owner: str, *, controller: str | None = None, skip_ids: set[str] | None = None
    ) -> CardInstance:
        skip = skip_ids or set()
        card = next(
            c
            for c in engine.state.cards.values()
            if c.owner == owner
            and c.object_id not in skip
            and not c.is_commander
            and c.zone != "battlefield"
            and "creature" in str(engine._effective_card_data(c).get("type_line") or "").casefold()
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "battlefield")
        card.zone = "battlefield"
        card.controller = controller or owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        engine.state.players[card.controller].zones["battlefield"].append(card.object_id)
        return card

    def make_stack_item(self, engine, controller: str, ref: str, *, context: dict | None = None) -> StackItem:
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=controller,
            label=ref,
            card_object_id=None,
            default_destination="graveyard",
            visibility=list(engine.seats),
            context=context if context is not None else {},
        )
        engine.state.stack.append(item)
        return item

    def make_query_row(
        self,
        oid: str,
        *,
        type_line: str,
        colors: tuple[str, ...],
        power: str = "2",
        toughness: str = "3",
        keywords: tuple[str, ...] = (),
        known: bool = True,
        zone: str = "battlefield",
    ):
        card = CardInstance(oid, f"P-{oid}", f"custom:{oid}", f"Card {oid}", "A", "A", zone)
        types, subtypes, supertypes = type_line_parts(type_line)
        return object_query_result(
            card,
            {
                "name": f"Card {oid}",
                "type_line": type_line,
                "colors": list(colors),
                "keywords": list(keywords),
                "power": power,
                "toughness": toughness,
            },
            type_parts=(types, subtypes, supertypes),
            known_to_actor=known,
            attached_to_ref=None,
        )

    # ------------------------------------------------------------------
    # CR 608.2h — one-time game-info query, audited LKI, hidden safety, actor attribution
    # ------------------------------------------------------------------
    def test_b1w10_608_2h_one_time_game_info_cache_evaluates_once_and_ignores_later_state_change(self):
        _, engine = self.make_engine(6081001)
        c1 = self.put_any_creature_on_battlefield(engine, "A")
        cache = OneTimeGameInfoCache()
        calls = 0

        def count_battlefield_creatures(host) -> int:
            nonlocal calls
            calls += 1
            return sum(
                1
                for card in host.state.cards.values()
                if card.zone == "battlefield"
                and "creature" in str(host._effective_card_data(card).get("type_line") or "").casefold()
            )

        spec = GameInfoQuerySpec(query_id="creature_count")
        first = resolve_one_time_game_info(engine, spec, cache=cache, evaluator=count_battlefield_creatures)
        self.assertEqual(InformationSourceKind.CURRENT, first.source_kind)
        self.assertFalse(first.used_lki)
        self.assertEqual(1, calls)
        self.assertGreaterEqual(first.value, 1)

        # Mutate the battlefield after the query was already determined once.
        self.put_any_creature_on_battlefield(engine, "A", skip_ids={c1.object_id})
        second = resolve_one_time_game_info(engine, spec, cache=cache, evaluator=count_battlefield_creatures)
        self.assertEqual(1, calls)
        self.assertEqual(first.value, second.value)
        self.assertEqual(first, second)

        # Cache round-trips deterministically through plain dicts.
        restored = OneTimeGameInfoCache.from_dict(cache.to_dict())
        self.assertEqual(("creature_count",), restored.keys())
        self.assertEqual(first, restored.get("creature_count"))

        # Game-wide query without evaluator fails closed.
        with self.assertRaises(SemanticNodeError):
            resolve_one_time_game_info(engine, GameInfoQuerySpec(query_id="missing_eval"))

        # Invalid GameInfoQuerySpec combinations fail closed.
        with self.assertRaises(SemanticNodeError):
            GameInfoQuerySpec(query_id="bad_actor", as_actor=True)
        with self.assertRaises(SemanticNodeError):
            GameInfoQuerySpec(query_id="bad_hidden", moved_to_hidden=True)
        with self.assertRaises(SemanticNodeError):
            GameInfoQuerySpec(query_id="bad_logical", logical_object_id="x@1")

    def test_b1w10_608_2h_current_public_info_vs_lki_after_zone_change_and_phasing(self):
        _, engine = self.make_engine(6081002)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        base_power = int(engine._effective_card_data(creature)["power"])
        original_logical = creature.logical_object_id

        # While still on the battlefield (expected public zone), current effective power is used.
        creature.annotations.setdefault("until_end_of_turn", {})["power"] = 3
        spec = GameInfoQuerySpec(
            query_id="source_power",
            object_id=creature.object_id,
            logical_object_id=original_logical,
            expected_zone="battlefield",
            fields=("power", "zone", "logical_object_id"),
        )
        live_res = resolve_one_time_game_info(engine, spec)
        self.assertEqual(InformationSourceKind.CURRENT, live_res.source_kind)
        self.assertFalse(live_res.used_lki)
        self.assertEqual(base_power + 3, live_res.value["power"])
        self.assertEqual("battlefield", live_res.zone)

        # Capture audited LKI before leaving the battlefield.
        lki = capture_object_lki(engine, creature)
        self.assertTrue(lki["known_to_actor"])
        self.assertEqual(base_power + 3, lki["power"])

        # Move to graveyard (public, but NOT the expected zone "battlefield"): uses LKI.
        engine.move_card(creature.object_id, "graveyard", reason="CR 608.2h departure")
        self.assertEqual("graveyard", creature.zone)
        self.assertNotEqual(original_logical, creature.logical_object_id)

        lki_res = resolve_one_time_game_info(engine, spec, lki_snapshot=lki)
        self.assertEqual(InformationSourceKind.LAST_KNOWN, lki_res.source_kind)
        self.assertTrue(lki_res.used_lki)
        self.assertEqual(base_power + 3, lki_res.value["power"])
        self.assertEqual("battlefield", lki_res.zone)
        self.assertEqual(original_logical, lki_res.logical_object_id)

        # Missing LKI for departed object fails closed.
        with self.assertRaises(SemanticNodeError):
            resolve_one_time_game_info(engine, spec)

        # Mismatched LKI object_id or logical_object_id fails closed.
        with self.assertRaises(SemanticNodeError):
            resolve_one_time_game_info(
                engine, spec, lki_snapshot={**dict(lki), "object_id": "other-object"}
            )
        with self.assertRaises(SemanticNodeError):
            resolve_one_time_game_info(
                engine, spec, lki_snapshot={**dict(lki), "logical_object_id": "wrong@99"}
            )

        # Phased-out creature in expected zone also consults audited LKI.
        c2 = self.put_any_creature_on_battlefield(engine, "B")
        c2_lki = capture_object_lki(engine, c2)
        c2.phased_out = True
        c2_spec = GameInfoQuerySpec(
            query_id="phased_info",
            object_id=c2.object_id,
            logical_object_id=c2.logical_object_id,
            expected_zone="battlefield",
            fields=("zone", "name"),
        )
        phased_res = resolve_one_time_game_info(engine, c2_spec, lki_snapshot=c2_lki)
        self.assertEqual(InformationSourceKind.LAST_KNOWN, phased_res.source_kind)
        self.assertEqual(c2_lki["name"], phased_res.value["name"])

    def test_b1w10_608_2h_public_to_hidden_uses_lki_and_unrecorded_hidden_is_withheld(self):
        _, engine = self.make_engine(6081003)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        original_logical = creature.logical_object_id
        lki = capture_object_lki(engine, creature)

        # Move from public zone (battlefield) to hidden zone (hand).
        engine.move_card(creature.object_id, "hand", reason="CR 608.2h public to hidden")
        spec = GameInfoQuerySpec(
            query_id="bounced_power",
            object_id=creature.object_id,
            logical_object_id=original_logical,
            expected_zone="battlefield",
            moved_to_hidden=True,
            fields=("power", "type_line", "zone"),
        )
        res = resolve_one_time_game_info(engine, spec, lki_snapshot=lki)
        self.assertEqual(InformationSourceKind.LAST_KNOWN, res.source_kind)
        self.assertEqual("battlefield", res.value["zone"])
        self.assertEqual(lki["power"], res.value["power"])

        # Unrecorded hidden-zone object returns HIDDEN_WITHHELD without leaking identity.
        hidden_card_id = engine.state.players["B"].zones["library"][0]
        hidden_card = engine.state.cards[hidden_card_id]
        hidden_capture = capture_object_lki(engine, hidden_card)
        self.assertFalse(hidden_capture["known_to_actor"])
        self.assertNotIn("name", hidden_capture)
        self.assertNotIn("type_line", hidden_capture)
        self.assertNotIn("power", hidden_capture)

        withheld = resolve_one_time_game_info(
            engine,
            GameInfoQuerySpec(query_id="hidden_lib", object_id=hidden_card.object_id),
        )
        self.assertEqual(InformationSourceKind.HIDDEN_WITHHELD, withheld.source_kind)
        self.assertIsNone(withheld.value)

        # Face-down permanent without prior public LKI is also withheld.
        c_fd = self.put_any_creature_on_battlefield(engine, "A")
        c_fd.face_down = True
        fd_res = resolve_one_time_game_info(
            engine,
            GameInfoQuerySpec(query_id="fd_check", object_id=c_fd.object_id, expected_zone="battlefield"),
        )
        self.assertEqual(InformationSourceKind.HIDDEN_WITHHELD, fd_res.source_kind)
        self.assertIsNone(fd_res.value)

    def test_b1w10_608_2h_actor_attribution_and_semantic_value_replay_determinism(self):
        _, engine = self.make_engine(6081004)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        original_logical = creature.logical_object_id
        base_spec = GameInfoQuerySpec(
            query_id="damage_actor",
            object_id=creature.object_id,
            logical_object_id=original_logical,
            expected_zone="battlefield",
            fields=("name", "colors", "power"),
        )

        live_actor = resolve_object_action_actor(engine, base_spec)
        self.assertEqual(creature.object_id, live_actor.object_id)
        self.assertEqual(original_logical, live_actor.logical_object_id)
        self.assertEqual(InformationSourceKind.CURRENT, live_actor.source_kind)
        self.assertFalse(live_actor.is_last_known)

        # Capture LKI into stack item context (JSON-safe plain dict) for replay & semantic value.
        lki_plain = {
            k: v
            for k, v in dict(capture_object_lki(engine, creature)).items()
            if k != "counters"
        }
        lki_plain["colors"] = list(lki_plain["colors"])
        lki_plain["keywords"] = list(lki_plain["keywords"])
        lki_plain["counters"] = {}

        item = self.make_stack_item(
            engine,
            "A",
            "S-6082h-actor",
            context={"object_lki": {original_logical: lki_plain}},
        )
        engine.move_card(creature.object_id, "graveyard", reason="CR 608.2h source dies")

        departed_actor = resolve_object_action_actor(engine, base_spec, item=item)
        self.assertEqual(creature.object_id, departed_actor.object_id)
        self.assertEqual(original_logical, departed_actor.logical_object_id)
        self.assertEqual(InformationSourceKind.LAST_KNOWN, departed_actor.source_kind)
        self.assertTrue(departed_actor.is_last_known)
        self.assertEqual(lki_plain["power"], departed_actor.info["power"])

        # Round-trip the semantic value spec via resolve_semantic_value and GameState serialization.
        spec_dict = GameInfoQuerySpec(
            query_id="sv_lki_power",
            object_id=creature.object_id,
            logical_object_id=original_logical,
            expected_zone="battlefield",
            fields=("power", "zone"),
            as_actor=True,
        ).to_dict()
        self.assertEqual(spec_dict, GameInfoQuerySpec.from_dict(spec_dict).to_dict())

        val_before = resolve_semantic_value(engine, spec_dict, item)
        hash_before = authoritative_state_hash(engine.state)

        restored_state = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        hash_after = authoritative_state_hash(restored_state)
        self.assertEqual(hash_before, hash_after)

        engine.state = restored_state
        restored_item = next(s for s in engine.state.stack if s.ref == "S-6082h-actor")
        val_after = resolve_semantic_value(engine, spec_dict, restored_item)
        self.assertEqual(val_before, val_after)
        self.assertEqual(lki_plain["power"], val_after["power"])
        self.assertEqual("battlefield", val_after["zone"])

        # Hidden unrecorded object cannot be attributed as an action actor.
        hidden_card_id = engine.state.players["B"].zones["library"][0]
        with self.assertRaises(SemanticNodeError):
            resolve_object_action_actor(
                engine,
                GameInfoQuerySpec(query_id="hidden_actor", object_id=hidden_card_id),
            )

    # ------------------------------------------------------------------
    # CR 608.2j — typed characteristic projection isolation
    # ------------------------------------------------------------------
    def test_b1w10_608_2j_characteristic_projection_isolates_specified_fields_and_blocks_related(self):
        wb_creature = self.make_query_row(
            "wb",
            type_line="Artifact Creature — Cleric",
            colors=("W", "B"),
            power="3",
            toughness="4",
            keywords=("flying",),
        )

        # Colors-only projection derived from ObjectQuerySpec.
        color_spec = ObjectQuerySpec(zones=("battlefield",), colors_all=("B",))
        proj_spec = CharacteristicProjectionSpec.from_query_spec(color_spec)
        self.assertEqual(("colors",), proj_spec.characteristics)
        self.assertEqual(proj_spec, CharacteristicProjectionSpec.from_dict(proj_spec.to_dict()))

        proj = wb_creature.project_characteristics(proj_spec)
        self.assertIsInstance(proj, CharacteristicProjection)
        self.assertEqual(("colors",), proj.keys())
        self.assertEqual(("W", "B"), proj["colors"])
        self.assertIn("colors", proj)
        self.assertNotIn("types", proj)
        self.assertNotIn("power", proj)
        self.assertNotIn("owner", proj)

        # Reading related/unprojected characteristics or metadata raises ObjectQueryError.
        for forbidden in ("types", "subtypes", "keywords", "power", "toughness", "name", "owner", "controller"):
            with self.assertRaises(ObjectQueryError):
                _ = proj[forbidden]
            with self.assertRaises(ObjectQueryError):
                proj.get(forbidden)

        # Power-only numeric projection excludes toughness (ObjectQuerySpec requires types_all=("creature",)).
        power_spec = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER,
                TargetNumericComparison.AT_LEAST,
                3,
            ),
        )
        p_proj = project_object_characteristics(
            wb_creature, CharacteristicProjectionSpec.from_query_spec(power_spec)
        )
        self.assertEqual(("power", "types"), p_proj.keys())
        self.assertEqual(3, p_proj["power"])
        with self.assertRaises(ObjectQueryError):
            _ = p_proj["toughness"]
        with self.assertRaises(ObjectQueryError):
            _ = p_proj["colors"]

        # Reject non-characteristic metadata and empty projections.
        for invalid in (("owner",), ("controller",), ("zone",), ("counters",), ("tapped",), ("logical_object_id",), ()):
            with self.assertRaises(ObjectQueryError):
                CharacteristicProjectionSpec(invalid)
        with self.assertRaises(ObjectQueryError):
            CharacteristicProjectionSpec.from_names("colors")

        # Hidden rows fail closed.
        hidden_row = self.make_query_row("hid", type_line="Creature", colors=("B",), known=False)
        with self.assertRaises(ObjectQueryError):
            hidden_row.project_characteristics(("colors",))

    def test_b1w10_608_2j_isolated_matching_ignores_related_characteristics_and_rejects_metadata_filters(self):
        wb_creature = self.make_query_row("wb", type_line="Creature — Cleric", colors=("W", "B"))
        wb_as_artifact = self.make_query_row("wb2", type_line="Artifact — Clue", colors=("W", "B"))
        w_creature = self.make_query_row("w", type_line="Creature — Soldier", colors=("W",))
        art_creature = self.make_query_row("ac", type_line="Artifact Creature — Golem", colors=())

        black_spec = ObjectQuerySpec(zones=("battlefield",), colors_all=("B",))
        nonblack_spec = ObjectQuerySpec(zones=("battlefield",), colors_none=("B",))
        nonartifact_creature = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), excluded_types=("artifact",)
        )

        # CR 608.2j example: W/B creature is black and NOT nonblack regardless of unrelated types.
        self.assertTrue(characteristic_matches_isolated(wb_creature, black_spec))
        self.assertFalse(characteristic_matches_isolated(wb_creature, nonblack_spec))
        self.assertEqual(
            characteristic_matches_isolated(wb_creature, black_spec),
            characteristic_matches_isolated(wb_as_artifact, black_spec),
        )
        self.assertFalse(characteristic_matches_isolated(w_creature, black_spec))
        self.assertTrue(characteristic_matches_isolated(w_creature, nonblack_spec))
        self.assertTrue(characteristic_matches_isolated(art_creature, nonblack_spec))
        self.assertFalse(characteristic_matches_isolated(art_creature, nonartifact_creature))

        # Non-characteristic predicates are rejected in isolated characteristic matching.
        for bad_spec in (
            ObjectQuerySpec(types_all=("creature",), controller="A"),
            ObjectQuerySpec(types_all=("creature",), owner="A"),
            ObjectQuerySpec(types_all=("creature",), tapped=True),
            ObjectQuerySpec(types_all=("creature",), commander=True),
            ObjectQuerySpec(types_all=("creature",), token=False),
            ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False, mana_value_max=3),
            ObjectQuerySpec(types_all=("creature",), exclude_ref="card:1"),
        ):
            with self.assertRaises(ObjectQueryError):
                characteristic_matches_isolated(wb_creature, bad_spec)

    # ------------------------------------------------------------------
    # CR 608.2k — untargeted logical-object handles survive characteristic changes
    # ------------------------------------------------------------------
    def test_b1w10_608_2k_untargeted_handle_survives_characteristic_and_control_changes(self):
        _, engine = self.make_engine(6081005)
        cost_creature = self.put_any_creature_on_battlefield(engine, "A")
        trigger_creature = self.put_any_creature_on_battlefield(
            engine, "A", skip_ids={cost_creature.object_id}
        )

        cost_handle = bind_untargeted_logical_object(
            cost_creature,
            binding_id="paid_cost_perm",
            origin=UntargetedObjectOrigin.COST,
        )
        trigger_handle = bind_untargeted_logical_object(
            trigger_creature,
            binding_id="triggered_perm",
            origin="trigger_condition",
        )
        self.assertEqual(cost_handle, UntargetedLogicalObjectHandle.from_dict(cost_handle.to_dict()))
        self.assertEqual(trigger_handle, UntargetedLogicalObjectHandle.from_dict(trigger_handle.to_dict()))

        item = self.make_stack_item(engine, "A", "S-6082k-survive")
        store_untargeted_handle_in_context(item.context, cost_handle)
        store_untargeted_handle_in_context(item.context, trigger_handle)

        # Mutate characteristics AND in-zone controller on both objects.
        for card in (cost_creature, trigger_creature):
            card.annotations["continuous_set_types"] = ["Artifact"]
            card.annotations["continuous_colors"] = []
            card.annotations.setdefault("until_end_of_turn", {})["power"] = 5
            card.controller = "B"

        # Untargeted logical handles still resolve to the exact same objects.
        self.assertIs(cost_creature, resolve_untargeted_handle_from_item(engine, item, "paid_cost_perm"))
        self.assertIs(trigger_creature, resolve_untargeted_handle_from_item(engine, item, "triggered_perm"))
        self.assertEqual(
            cost_creature.ref,
            resolve_semantic_value(engine, cost_handle.to_dict(), item),
        )
        self.assertEqual(
            trigger_creature.ref,
            resolve_semantic_value(engine, trigger_handle.to_dict(), item),
        )

        # Rebinding an existing slot to a different object fails closed.
        with self.assertRaises(SemanticNodeError):
            store_untargeted_handle_in_context(
                item.context,
                bind_untargeted_logical_object(
                    trigger_creature,
                    binding_id="paid_cost_perm",
                    origin=UntargetedObjectOrigin.COST,
                ),
            )

    def test_b1w10_608_2k_untargeted_handle_breaks_on_zone_change_and_ignores_legacy_ref_fallback(self):
        _, engine = self.make_engine(6081006)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        handle = bind_untargeted_logical_object(
            creature,
            binding_id="bound_perm",
            origin=UntargetedObjectOrigin.TRIGGER_CONDITION,
        )
        original_ref = creature.ref
        self.assertEqual(original_ref, handle.original_ref)

        # Phased-out permanent is treated as non-existent.
        creature.phased_out = True
        self.assertIsNone(resolve_untargeted_logical_object(engine, handle))
        creature.phased_out = False
        self.assertIs(creature, resolve_untargeted_logical_object(engine, handle))

        # Zone change (bounce + re-enter) yields a new object even with identical physical ref.
        engine.move_card(creature.object_id, "hand", reason="CR 608.2k leave zone")
        engine.move_card(creature.object_id, "battlefield", reason="CR 608.2k re-enter")
        self.assertEqual(original_ref, creature.ref)
        self.assertIsNone(resolve_untargeted_logical_object(engine, handle))
        self.assertIsNone(resolve_untargeted_logical_object(engine, handle, require_current_zone=False))

        item = self.make_stack_item(engine, "A", "S-6082k-broken")
        self.assertIsNone(resolve_semantic_value(engine, handle.to_dict(), item))

        # Malformed serialized handles fail closed.
        bad = handle.to_dict()
        bad["zone_change_counter"] = True
        with self.assertRaises(SemanticNodeError):
            UntargetedLogicalObjectHandle.from_dict(bad)
        bad2 = handle.to_dict()
        bad2["origin"] = "target"
        with self.assertRaises(SemanticNodeError):
            UntargetedLogicalObjectHandle.from_dict(bad2)
        bad3 = handle.to_dict()
        bad3["schema_version"] = 2
        with self.assertRaises(SemanticNodeError):
            UntargetedLogicalObjectHandle.from_dict(bad3)

    def test_b1w10_608_2k_untargeted_handle_graveyard_cost_binding_and_replay_determinism(self):
        _, engine = self.make_engine(6081007)
        creature = self.put_any_creature_on_battlefield(engine, "A")
        engine.move_card(creature.object_id, "graveyard", reason="CR 608.2k sacrifice cost")

        handle = bind_untargeted_logical_object(
            creature,
            binding_id="sacrificed_card",
            origin=UntargetedObjectOrigin.COST,
        )
        self.assertEqual("graveyard", handle.expected_zone)
        item = self.make_stack_item(engine, "A", "S-6082k-replay")
        store_untargeted_handle_in_context(item.context, handle)

        # In-zone characteristic change keeps the graveyard object matched.
        creature.annotations["continuous_set_types"] = ["Enchantment"]
        hash_before = authoritative_state_hash(engine.state)

        restored_state = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        self.assertEqual(hash_before, authoritative_state_hash(restored_state))
        engine.state = restored_state

        restored_item = next(s for s in engine.state.stack if s.ref == "S-6082k-replay")
        resolved_card = resolve_untargeted_handle_from_item(engine, restored_item, "sacrificed_card")
        self.assertIsNotNone(resolved_card)
        self.assertEqual(creature.object_id, resolved_card.object_id)

        # Leaving graveyard breaks the handle.
        engine.move_card(creature.object_id, "exile", reason="CR 608.2k leave graveyard")
        self.assertIsNone(resolve_untargeted_handle_from_item(engine, restored_item, "sacrificed_card"))


if __name__ == "__main__":
    unittest.main()
