from __future__ import annotations

"""Focused CR 400 (400.6, 400.7f-i) and CR 407 (407.1, 407.2, 407.4) verification tests."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import load_assets, make_session
from quorune.attachment_source_return import (
    apply_attachment_source_return,
    attachment_source_return_context,
    bind_attachment_source_return,
)
from quorune.attachment_source_return_model import (
    OPERATION as ATTACHMENT_RETURN_OP,
    AttachmentDepartureSource,
    AttachmentSourceReturnSpec,
)
from quorune.errors import GameRuleError
from quorune.flashback import (
    FLASHBACK_CAST_ANNOTATION,
    flashed_back_subject_replacements,
)
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.cast_grant_riders import (
    CAST_GRANT_RIDER_FIELD,
    CastGrantRiderBinding,
    cast_grant_rider_replacements,
)
from quorune.rules.death_exile_life_grant import (
    DEATH_EXILE_LIFE_FIELD,
    death_exile_life_trigger_item,
    finalize_death_exile_life_entry,
    grant_death_exile_life_on_permanent,
    stage_death_exile_life_on_spell,
)
from quorune.rules.object_continuation import match_aura_departure_continuation
from quorune.semantic_runtime.zone_replacements import (
    prepare_zone_change_replacement,
    resolve_zone_change_replacements,
)
from quorune.session import CommanderSession
from quorune.zone_object_state import (
    mark_cast_grant_rider,
    mark_card_flashed_back,
    reset_card_after_zone_change,
)
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_teardown

ROOT = Path(__file__).resolve().parents[1]


def _pick_record(engine, predicate, *, label: str):
    for record in engine.card_db.iter_cards():
        if getattr(record, "layout", "normal") == "normal" and not getattr(record, "faces", None):
            if predicate(record):
                return record
    raise AssertionError(f"Could not find test DB record matching {label}")


def _spawn_card(engine, record, *, owner="A", controller=None, zone="battlefield", ref=None, counter=1):
    ctrl = owner if controller is None else controller
    oid = f"b8w9-{record.oracle_id[:8]}-{len(engine.state.cards) + 1}"
    card = CardInstance(
        object_id=oid,
        ref=ref or f"B8W9-{len(engine.state.cards) + 1}",
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        zone_change_counter=counter,
    )
    engine.state.cards[oid] = card
    if zone == "battlefield":
        engine.state.players[ctrl].zones["battlefield"].append(oid)
    elif zone in engine.state.players[owner].zones:
        engine.state.players[owner].zones[zone].append(oid)
    return card


def _put_stack_spell(engine, card, *, item_ref="S-B8W9-1", kind="spell"):
    card.zone = "stack"
    card.controller = card.owner
    item = StackItem(
        stack_id=item_ref,
        ref=item_ref,
        kind=kind,
        controller=card.controller,
        label=card.printed_name,
        card_object_id=card.object_id,
    )
    engine.state.stack.append(item)
    return item


def _attach(aura: CardInstance, host_card: CardInstance) -> None:
    aura.attached_to = host_card.object_id
    if aura.object_id not in host_card.attachments:
        host_card.attachments.append(aura.object_id)


class RulesB8W9Cr400And407Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        probe = make_session(cls.db, cls.mishra, cls.zimone, seed=400789).engine
        cls.creature_rec = _pick_record(
            probe,
            lambda r: "Creature" in r.type_line and "Instant" not in r.type_line and "Sorcery" not in r.type_line,
            label="normal creature",
        )
        cls.aura_rec = _pick_record(
            probe,
            lambda r: "Enchantment" in r.type_line and "Aura" in r.type_line,
            label="normal Aura",
        )
        cls.instant_rec = _pick_record(
            probe,
            lambda r: r.type_line.startswith("Instant"),
            label="normal instant",
        )
        cls.land_rec = _pick_record(
            probe,
            lambda r: r.type_line.startswith("Basic Land") or r.type_line == "Land",
            label="normal land",
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setUp(self) -> None:
        self.session = make_session(self.db, self.mishra, self.zimone, players=4, seed=400789)
        self.engine = self.session.engine

    # ------------------------------------------------------------------
    # CR 400.7f: Enchanted permanent + Aura departure pairing & SBA 704.5m
    # ------------------------------------------------------------------

    def test_b8w9_400_7f_simultaneous_enchanted_and_aura_graveyard_move(self) -> None:
        creature = _spawn_card(self.engine, self.creature_rec, owner="A", zone="battlefield", counter=2)
        aura = _spawn_card(self.engine, self.aura_rec, owner="B", controller="A", zone="battlefield", counter=3)
        _attach(aura, creature)

        spec_any = AttachmentSourceReturnSpec("any", "immediate", False, schema_version=2)
        spec_ctrl_only = AttachmentSourceReturnSpec("controller", "immediate", False)
        captured = attachment_source_return_context(aura, SimpleNamespace(effects=[spec_any.effect()]))
        trigger_item = SimpleNamespace(
            source_object_id=aura.object_id,
            context={**captured, "source_logical_object_id": aura.logical_object_id},
        )
        effect_any = bind_attachment_source_return(spec_any.effect(), trigger_item)
        effect_ctrl = bind_attachment_source_return(spec_ctrl_only.effect(), trigger_item)
        bf_logical_id = aura.logical_object_id

        owner = ZoneTransitionOwner(self.engine)
        owner.move_cards_simultaneously(
            ((creature.object_id, "graveyard"), (aura.object_id, "graveyard")),
            reason="simultaneous wipe",
        )

        # CR 400.3: Aura goes to its owner's (B's) graveyard, not controller A's.
        self.assertEqual(creature.zone, "graveyard")
        self.assertEqual(aura.zone, "graveyard")
        self.assertIn(aura.object_id, self.engine.state.players["B"].zones["graveyard"])
        self.assertNotIn(aura.object_id, self.engine.state.players["A"].zones["graveyard"])

        # CR 400.7f: exact first graveyard incarnation matches.
        link = match_aura_departure_continuation(
            aura_object_id=aura.object_id,
            battlefield_logical_id=bf_logical_id,
            destination_zone="graveyard",
            destination_logical_id=aura.logical_object_id,
        )
        self.assertIsNotNone(link)
        assert link is not None
        self.assertEqual(link.rule_id, "400.7f")
        dep = AttachmentDepartureSource.from_dict(effect_any["source"])
        self.assertTrue(dep.matches_first_graveyard(aura))

        # Controller-only scope ("your graveyard") refuses borrowed Aura in B's graveyard.
        self.assertIsNone(
            apply_attachment_source_return(
                self.engine, effect_ctrl, actor="A", operation=ATTACHMENT_RETURN_OP, reason="wrong graveyard scope"
            )
        )
        self.assertEqual(aura.zone, "graveyard")

        # Unqualified scope ("any", v2 owner-hand return) finds the exact first graveyard incarnation.
        returned = apply_attachment_source_return(
            self.engine, effect_any, actor="A", operation=ATTACHMENT_RETURN_OP, reason="return aura"
        )
        self.assertEqual(returned, aura.ref)
        self.assertEqual(aura.zone, "hand")
        self.assertEqual(aura.controller, "B")
        self.assertEqual(aura.owner, "B")

        # Second graveyard arrival (flickered/re-destroyed) must NOT match original departure link.
        owner.move_card(aura.object_id, "graveyard", reason="second death")
        self.assertFalse(dep.matches_first_graveyard(aura))
        self.assertIsNone(
            apply_attachment_source_return(
                self.engine, effect_any, actor="A", operation=ATTACHMENT_RETURN_OP, reason="stale return"
            )
        )

    def test_b8w9_400_7f_sba_detached_aura_graveyard_lookup_and_hidden_rejection(self) -> None:
        creature = _spawn_card(self.engine, self.creature_rec, owner="A", zone="battlefield", counter=1)
        aura = _spawn_card(self.engine, self.aura_rec, owner="A", zone="battlefield", counter=2)
        _attach(aura, creature)

        spec = AttachmentSourceReturnSpec("controller", "immediate", False)
        captured = attachment_source_return_context(aura, SimpleNamespace(effects=[spec.effect()]))
        trigger_item = SimpleNamespace(
            source_object_id=aura.object_id,
            context={**captured, "source_logical_object_id": aura.logical_object_id},
        )
        effect = bind_attachment_source_return(spec.effect(), trigger_item)
        dep = AttachmentDepartureSource.from_dict(effect["source"])
        bf_logical_id = aura.logical_object_id

        # Move enchanted creature alone -> unattached Aura goes to owner's graveyard as SBA (CR 704.5m).
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(creature.object_id, "graveyard", reason="destroyed")
        self.engine._stabilize()

        self.assertEqual(aura.zone, "graveyard")
        self.assertTrue(dep.matches_first_graveyard(aura))
        self.assertIsNotNone(
            match_aura_departure_continuation(
                aura_object_id=aura.object_id,
                battlefield_logical_id=bf_logical_id,
                destination_zone="graveyard",
                destination_logical_id=aura.logical_object_id,
            )
        )

        # Hidden-zone destination (hand) and exile are rejected by CR 400.7f lookup.
        self.assertIsNone(
            match_aura_departure_continuation(
                aura_object_id=aura.object_id,
                battlefield_logical_id=bf_logical_id,
                destination_zone="hand",
                destination_logical_id=f"{aura.object_id}@3",
            )
        )
        exile_aura = _spawn_card(self.engine, self.aura_rec, owner="A", zone="battlefield", counter=2)
        exile_dep = AttachmentDepartureSource(
            exile_aura.object_id, exile_aura.ref, exile_aura.logical_object_id, exile_aura.zone_change_counter, "A"
        )
        owner.move_card(exile_aura.object_id, "exile", reason="exiled instead")
        self.assertFalse(exile_dep.matches_first_graveyard(exile_aura))

    # ------------------------------------------------------------------
    # CR 400.7g: Granted cast ability continues onto the stack object
    # ------------------------------------------------------------------

    def test_b8w9_400_7g_granted_flashback_exile_continues_on_stack_and_resets_after_departure(self) -> None:
        # Positive: spell cast with granted Flashback keeps FLASHBACK_CAST_ANNOTATION on stack
        # and redirects BOTH resolution (stack -> graveyard) and counter to exile.
        spell_resolve = _spawn_card(self.engine, self.instant_rec, owner="A", zone="stack", counter=2)
        _put_stack_spell(self.engine, spell_resolve, item_ref="S-B8W9-FB-1")
        mark_card_flashed_back(spell_resolve)
        self.assertTrue(spell_resolve.annotations.get(FLASHBACK_CAST_ANNOTATION))

        effects = flashed_back_subject_replacements(self.engine.state.cards, (spell_resolve.object_id,))
        self.assertEqual(len(effects), 1)
        res_gy = resolve_zone_change_replacements(
            event_id="ev-fb-resolve",
            object_id=spell_resolve.object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="graveyard",
            is_card_object=True,
            effects=effects,
            apnap_order=("A", "B", "C", "D"),
            object_ref=spell_resolve.ref,
            logical_object_id=spell_resolve.logical_object_id,
        )
        self.assertEqual(res_gy.destination, "exile")

        # Redirects bounce (stack -> hand) to exile as well.
        res_bounce = resolve_zone_change_replacements(
            event_id="ev-fb-bounce",
            object_id=spell_resolve.object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="hand",
            is_card_object=True,
            effects=effects,
            apnap_order=("A", "B", "C", "D"),
            object_ref=spell_resolve.ref,
            logical_object_id=spell_resolve.logical_object_id,
        )
        self.assertEqual(res_bounce.destination, "exile")

        # Live ZoneTransitionOwner.move_card applies the Flashback exile replacement automatically.
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell_resolve.object_id, "graveyard", reason="resolve")
        self.assertEqual(spell_resolve.zone, "exile")
        # CR 400.7 reset: annotation is cleared upon leaving the stack.
        self.assertNotIn(FLASHBACK_CAST_ANNOTATION, spell_resolve.annotations)
        self.assertEqual(
            flashed_back_subject_replacements(self.engine.state.cards, (spell_resolve.object_id,)),
            (),
        )

        # Negative: normal non-flashback spell goes to graveyard as usual.
        normal_spell = _spawn_card(self.engine, self.instant_rec, owner="A", zone="stack", counter=1)
        _put_stack_spell(self.engine, normal_spell, item_ref="S-B8W9-NORM-1")
        owner.move_card(normal_spell.object_id, "graveyard", reason="resolve")
        self.assertEqual(normal_spell.zone, "graveyard")

    # ------------------------------------------------------------------
    # CR 400.7h: Cast-permission riders find the new stack object
    # ------------------------------------------------------------------

    def test_b8w9_400_7h_cast_grant_riders_bind_to_stack_incarnation_and_drop_on_departure(self) -> None:
        # 1. graveyard_exile rider follows stack incarnation -> exile on resolve or counter.
        spell = _spawn_card(self.engine, self.instant_rec, owner="A", zone="stack", counter=2)
        _put_stack_spell(self.engine, spell, item_ref="S-B8W9-RIDER-1")
        binding = CastGrantRiderBinding("graveyard_exile", spell.logical_object_id, "A", "SRC-KESS")
        mark_cast_grant_rider(spell, binding)

        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "graveyard", reason="resolve")
        self.assertEqual(spell.zone, "exile")
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, spell.annotations)

        # 2. tapped_entry rider causes permanent spell cast from grant to enter tapped.
        artifact = _spawn_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=3)
        _put_stack_spell(self.engine, artifact, item_ref="S-B8W9-RIDER-2")
        tap_binding = CastGrantRiderBinding("tapped_entry", artifact.logical_object_id, "A", "SRC-EDGAR")
        mark_cast_grant_rider(artifact, tap_binding)

        owner.move_card(artifact.object_id, "battlefield", controller="A", reason="resolve")
        self.assertEqual(artifact.zone, "battlefield")
        self.assertTrue(artifact.tapped)
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, artifact.annotations)

        # 3. Stale binding on a later logical incarnation produces NO replacement.
        recast = _spawn_card(self.engine, self.instant_rec, owner="A", zone="stack", counter=5)
        recast.annotations[CAST_GRANT_RIDER_FIELD] = CastGrantRiderBinding(
            "graveyard_exile", f"{recast.object_id}@4", "A", "SRC-KESS"
        ).to_dict()
        subject = SimpleNamespace(
            object_id=recast.object_id,
            object_ref=recast.ref,
            origin="stack",
            destination="graveyard",
            logical_object_id=recast.logical_object_id,
            owner="A",
        )
        self.assertEqual(cast_grant_rider_replacements(self.engine.state.cards, (subject,)), ())

    def test_b8w9_400_7h_staged_death_exile_life_promotes_on_entry_and_drops_on_counter(self) -> None:
        # Positive: spell staged with death_exile_life on stack promotes to schema v2 on battlefield entry.
        perm_spell = _spawn_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=2)
        _put_stack_spell(self.engine, perm_spell, item_ref="S-B8W9-DEL-1")
        stage_death_exile_life_on_spell(perm_spell, source_ref="SRC-SERRA", program_key="prog:serra")
        self.assertEqual(perm_spell.annotations[DEATH_EXILE_LIFE_FIELD]["schema_version"], 1)

        reset_card_after_zone_change(perm_spell, destination="battlefield", stack_to_battlefield=True)
        perm_spell.zone = "battlefield"
        perm_spell.zone_change_counter = 3
        finalize_death_exile_life_entry(self.engine, perm_spell, stack_ref="S-B8W9-DEL-1")
        marker = perm_spell.annotations[DEATH_EXILE_LIFE_FIELD]
        self.assertEqual(marker["schema_version"], 2)
        self.assertEqual(marker["logical_object_id"], perm_spell.logical_object_id)

        # Negative: countered spell (stack -> graveyard) drops the staged trigger completely.
        countered = _spawn_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=2)
        _put_stack_spell(self.engine, countered, item_ref="S-B8W9-DEL-CTR")
        stage_death_exile_life_on_spell(countered, source_ref="SRC-SERRA", program_key="prog:serra")
        reset_card_after_zone_change(countered, destination="graveyard", stack_to_battlefield=False)
        countered.zone = "graveyard"
        finalize_death_exile_life_entry(self.engine, countered, stack_ref="S-B8W9-DEL-CTR")
        self.assertNotIn(DEATH_EXILE_LIFE_FIELD, countered.annotations)

    # ------------------------------------------------------------------
    # CR 400.7i: Land-play permission finds the new battlefield object
    # ------------------------------------------------------------------

    def test_b8w9_400_7i_land_play_permission_binds_death_trigger_and_expires_on_flicker(self) -> None:
        land = _spawn_card(self.engine, self.land_rec, owner="A", zone="battlefield", counter=2)
        grant_death_exile_life_on_permanent(
            self.engine, land, source_ref="SRC-SERRA", program_key="prog:serra"
        )
        bf_id = land.logical_object_id
        marker = land.annotations[DEATH_EXILE_LIFE_FIELD]
        self.assertEqual(marker["schema_version"], 2)
        self.assertEqual(marker["logical_object_id"], bf_id)

        # Build the exact death trigger item using the battlefield incarnation's granted Layer-6 ability.
        characteristics = self.engine._effective_card_data(land)
        item = death_exile_life_trigger_item(
            self.engine,
            land,
            "permanent.graveyard",
            {"card": land.ref, "previous_controller": "A", "card_zone_change_counter": land.zone_change_counter + 1},
            characteristics=characteristics,
        )
        self.assertIsNotNone(item)
        assert item is not None
        self.assertTrue(item.context["death_exile_life"])
        self.assertEqual(item.context["source_logical_object_id"], bf_id)
        self.assertEqual(item.context["dynamic_effects"][0]["destination"], "exile")
        self.assertEqual(item.context["dynamic_effects"][1]["delta"], 2)

        # Flickering the land (battlefield -> exile -> battlefield) clears the granted death trigger.
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(land.object_id, "exile", reason="flicker out")
        self.assertNotIn(DEATH_EXILE_LIFE_FIELD, land.annotations)
        owner.move_card(land.object_id, "battlefield", controller="A", reason="flicker in")
        self.assertNotIn(DEATH_EXILE_LIFE_FIELD, land.annotations)
        self.assertIsNone(
            death_exile_life_trigger_item(
                self.engine,
                land,
                "permanent.graveyard",
                {"card": land.ref, "previous_controller": "A"},
                characteristics=self.engine._effective_card_data(land),
            )
        )

    # ------------------------------------------------------------------
    # CR 400.6: Partial live verification (kept unpromoted for viewer gate)
    # ------------------------------------------------------------------

    def test_b8w9_400_6_prepare_zone_change_runs_before_mutation_without_side_effects(self) -> None:
        card = _spawn_card(self.engine, self.creature_rec, owner="A", zone="battlefield", counter=1)
        before = authoritative_state_hash(self.engine.state)
        prepared = prepare_zone_change_replacement(
            self.engine, card, "graveyard", error_type=GameRuleError
        )
        self.assertEqual(prepared.object_id, card.object_id)
        self.assertEqual(prepared.origin, "battlefield")
        self.assertEqual(prepared.destination, "graveyard")
        self.assertEqual(authoritative_state_hash(self.engine.state), before)

    # ------------------------------------------------------------------
    # CR 407.1 / 407.2 / 407.4: Outside Commander profile & fail-closed
    # ------------------------------------------------------------------

    def test_b8w9_407_1_2_4_are_outside_in_profile_reviews_and_engine_fails_closed(self) -> None:
        reviews = json.loads((ROOT / "platform" / "profile-reviews.json").read_text(encoding="utf-8"))
        by_id = {entry["rule_id"]: entry for entry in reviews["entries"]}
        for rule_id in ("407.1", "407.2", "407.4"):
            self.assertIn(rule_id, by_id)
            self.assertEqual(by_id[rule_id]["scope"], "outside")
            self.assertEqual(by_id[rule_id]["predicate"], "never")

        # Profile creation and direct ante destination moves remain fail-closed.
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile 'ante'"):
            CommanderSession.create(
                self.db,
                {"A": self.mishra, "B": self.zimone},
                first_player="A",
                config=GameConfig(profile="ante", seed=40799),
            )
        card = next(c for c in self.engine.state.cards.values() if c.owner == "A" and c.zone == "library")
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaisesRegex(GameRuleError, "Unsupported destination ante"):
            self.engine.move_card(card.object_id, "ante")
        self.assertEqual(authoritative_state_hash(self.engine.state), before)


if __name__ == "__main__":
    unittest.main()
