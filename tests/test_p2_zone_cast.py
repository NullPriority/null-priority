from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import os
import sqlite3
import unittest

from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    FixedCastLifecycleKind,
    complete_fixed_cast_lifecycle_resolution,
    fixed_cast_lifecycle_stack_fields,
    fixed_cast_lifecycle_stack_replacement,
    was_foretold,
)
from quorune.model import CardInstance, StackItem
from quorune.rules.p2_zone_cast import (
    FLAMERUSH_RIDER_DASH_LINE,
    FLAMERUSH_RIDER_NAME,
    FLAMERUSH_TOKEN_CLEANUP,
    ORACLE_IR_DEFECT_NOTES,
    P2_ZONE_CAST_CAPABILITIES,
    P2_ZONE_CAST_CARDS,
    P2_ZONE_CAST_FAMILY,
    P2ZoneCastError,
    PHTHISIS_NAME,
    PHTHISIS_SUSPEND_LINE,
    TRANSPOSE_NAME,
    TRANSPOSE_REBOUND_LINE,
    TRANSPOSE_WIZARD_TOKEN_SPEC,
    ULTIMATE_MAGIC_METEOR_FORETELL_LINE,
    ULTIMATE_MAGIC_METEOR_NAME,
    FlamerushCopyTokenSpec,
    PhthisisResolutionResult,
    build_p2_zone_cast_manifest,
    compile_zone_cast_lifecycle,
    compute_phthisis_life_loss,
    flamerush_tokens_to_exile_at_end_of_combat,
    foretold_stack_context,
    get_zone_cast_entry,
    is_artifact_or_land,
    manifest_digest,
    phthisis_suspend_spec,
    plan_flamerush_attack_copy,
    project_foretold_card_for_viewer,
    resolve_phthisis,
    resolve_transpose,
    resolve_ultimate_magic_meteor,
    transpose_wizard_trigger_damage,
)
from quorune.util import stable_json
from quorune.zone_object_state import mark_fixed_zone_cast_designation


@dataclass
class _DashTestState:
    turn_sequence: int = 3
    timestamp_sequence: int = 0
    delayed_triggers: list = field(default_factory=list)
    continuous_effects: list = field(default_factory=list)
    cards: dict = field(default_factory=dict)
    logs: list = field(default_factory=list)
    counters: dict = field(default_factory=lambda: {"trigger": 0, "effect": 0})


class _MinimalDashHost:
    """Minimal host satisfying complete_fixed_cast_lifecycle_resolution for Dash."""

    def __init__(self) -> None:
        self.state = _DashTestState()
        self.seats = ("p1", "p2")
        self.semantics = None

    def _effective_card_data(self, card) -> dict:
        return {}

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def _next_ref(self, prefix: str) -> str:
        n = self.state.counters.get(prefix, 0) + 1
        self.state.counters[prefix] = n
        return f"{prefix}:{n}"

    def _stable_runtime_id(self, kind: str, ref: str) -> str:
        return f"{kind}:{ref}"

    def _log(self, actor, code, summary, details=None, **kwargs) -> None:
        self.state.logs.append((actor, code, summary, details))

    def move_card(self, object_id: str, zone: str, **kwargs) -> None:
        raise AssertionError("move_card should not run during resolution scheduling")


def _make_card(
    *,
    object_id: str,
    ref: str,
    owner: str,
    controller: str | None = None,
    zone: str = "exile",
    printed_name: str = ULTIMATE_MAGIC_METEOR_NAME,
    oracle_id: str = "31cc5d9d-9384-4a9b-ba7f-6a4edbcb7a35",
    zcc: int = 1,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        zone_change_counter=zcc,
    )


class TestP2ZoneCastCatalogAndDB(unittest.TestCase):
    def test_family_metadata_and_canonical_lifecycle_specs(self) -> None:
        self.assertEqual(P2_ZONE_CAST_FAMILY, "p2-zone-cast")
        self.assertEqual(
            set(P2_ZONE_CAST_CAPABILITIES),
            {"casting.lifecycle.fixed_public", "casting.lifecycle.fixed_zone_cast"},
        )
        self.assertEqual(len(P2_ZONE_CAST_CARDS), 4)

        dash = compile_zone_cast_lifecycle(FLAMERUSH_RIDER_NAME)
        self.assertIs(dash.kind, FixedCastLifecycleKind.DASH)
        self.assertEqual(dash.cost_text, "{2}{R}{R}")

        suspend = phthisis_suspend_spec()
        self.assertIs(suspend.kind, FixedCastLifecycleKind.SUSPEND)
        self.assertEqual(suspend.counter_count, 5)
        self.assertEqual(suspend.cost_text, "{1}{B}")

        rebound = compile_zone_cast_lifecycle(TRANSPOSE_NAME)
        self.assertIs(rebound.kind, FixedCastLifecycleKind.REBOUND)
        self.assertIsNone(rebound.cost_text)

        foretell = compile_zone_cast_lifecycle(ULTIMATE_MAGIC_METEOR_NAME)
        self.assertIs(foretell.kind, FixedCastLifecycleKind.FORETELL)
        self.assertEqual(foretell.cost_text, "{5}{R}")

        self.assertIn(ULTIMATE_MAGIC_METEOR_NAME, ORACLE_IR_DEFECT_NOTES)

    def test_unknown_card_fails_closed(self) -> None:
        with self.assertRaises(P2ZoneCastError):
            get_zone_cast_entry("Not In Family")

    def test_pinned_catalog_oracle_lines_match_exactly(self) -> None:
        db_path = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not db_path or not os.path.exists(db_path):
            self.skipTest("QUORUNE_PINNED_CARD_DB not configured")
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            for entry in P2_ZONE_CAST_CARDS:
                row = conn.execute(
                    "SELECT oracle_id, oracle_text FROM cards WHERE name = ? LIMIT 1",
                    (entry.name,),
                ).fetchone()
                self.assertIsNotNone(row, f"Missing {entry.name} in pinned DB")
                self.assertEqual(row["oracle_id"], entry.oracle_id)
                lines = [line.strip() for line in row["oracle_text"].splitlines()]
                self.assertIn(entry.oracle_line, lines)
        finally:
            conn.close()


class TestFlamerushRider(unittest.TestCase):
    def test_dash_resolution_grants_haste_and_identity_pinned_return(self) -> None:
        dash = compile_zone_cast_lifecycle(FLAMERUSH_RIDER_NAME)
        host = _MinimalDashHost()
        card = _make_card(
            object_id="obj-fr",
            ref="card:fr",
            owner="p1",
            zone="battlefield",
            printed_name=FLAMERUSH_RIDER_NAME,
            oracle_id="f797a325-ec2a-4142-b0ff-90cac1356da9",
            zcc=2,
        )
        host.state.cards[card.object_id] = card
        item = StackItem(
            stack_id="stack-1",
            ref="stack:1",
            kind="spell",
            controller="p1",
            label=FLAMERUSH_RIDER_NAME,
            card_object_id=card.object_id,
            context={FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: dash.to_dict()},
        )
        # Reusing the canonical cast_lifecycles completion owner directly.
        complete_fixed_cast_lifecycle_resolution(host, item=item, card=card)

        self.assertEqual(len(host.state.continuous_effects), 1)
        self.assertEqual(len(host.state.delayed_triggers), 1)
        trig = host.state.delayed_triggers[0]
        self.assertEqual(trig.condition, {"phase": "ending", "step": "end_step"})
        eff = trig.stack_template["context"]["dynamic_effects"][0]
        self.assertEqual(eff["destination"], "hand")
        self.assertEqual(eff["expected_zone_change_counter"], card.zone_change_counter)
        self.assertEqual(eff["expected_object_identity"], card.logical_object_id)

        # If the card left the battlefield before resolution, no haste/return is scheduled.
        card_gone = _make_card(
            object_id="obj-fr-dead",
            ref="card:fr2",
            owner="p1",
            zone="graveyard",
            printed_name=FLAMERUSH_RIDER_NAME,
            oracle_id="f797a325-ec2a-4142-b0ff-90cac1356da9",
        )
        host2 = _MinimalDashHost()
        complete_fixed_cast_lifecycle_resolution(host2, item=item, card=card_gone)
        self.assertEqual(host2.state.delayed_triggers, [])

    def test_attack_copy_positive_round_trip_and_batch_cleanup(self) -> None:
        spec = plan_flamerush_attack_copy(
            source_ref="card:fr",
            source_logical_object_id="obj-fr@2",
            target_ref="card:ally",
            target_logical_object_id="obj-ally@1",
            target_zone="battlefield",
            target_is_attacking=True,
            copiable_name="Goblin Guide",
            copiable_type_line="Creature — Goblin Scout",
            copiable_colors=("R",),
            copiable_power="2",
            copiable_toughness="2",
            copiable_oracle_text="Haste",
            defending_target="p3",
            legal_defending_targets=("p2", "p3", "pw:kaito"),
        )
        self.assertTrue(spec.enters_as_creature)
        self.assertTrue(spec.tapped)
        self.assertTrue(spec.attacking)
        self.assertEqual(spec.defending_target, "p3")
        self.assertFalse(spec.triggers_attack_declared)
        self.assertFalse(spec.copied_dash_effects)
        self.assertEqual(spec.cleanup, FLAMERUSH_TOKEN_CLEANUP)
        self.assertEqual(FlamerushCopyTokenSpec.from_dict(spec.to_dict()), spec)

        # Doubling Season batch exiles both created tokens, not later external clones.
        to_exile = flamerush_tokens_to_exile_at_end_of_combat(
            ("tok:1", "tok:2", "tok:dead"),
            battlefield_object_ids=("tok:1", "tok:2", "clone:ext"),
            external_copy_ids=("clone:ext",),
        )
        self.assertEqual(to_exile, ("tok:1", "tok:2"))

    def test_attack_copy_negative_guards_and_noncreature_copy(self) -> None:
        # Cannot target itself.
        with self.assertRaises(P2ZoneCastError):
            plan_flamerush_attack_copy(
                source_ref="card:fr",
                source_logical_object_id="obj-fr@2",
                target_ref="card:fr",
                target_logical_object_id="obj-fr@2",
                target_zone="battlefield",
                target_is_attacking=True,
                copiable_name=FLAMERUSH_RIDER_NAME,
                copiable_type_line="Creature — Human Warrior",
                copiable_colors=("R",),
                copiable_power="3",
                copiable_toughness="3",
                copiable_oracle_text=FLAMERUSH_RIDER_DASH_LINE,
                defending_target="p2",
            )
        # Non-attacking target rejected.
        with self.assertRaises(P2ZoneCastError):
            plan_flamerush_attack_copy(
                source_ref="card:fr",
                source_logical_object_id="obj-fr@2",
                target_ref="card:ally",
                target_logical_object_id="obj-ally@1",
                target_zone="battlefield",
                target_is_attacking=False,
                copiable_name="Grizzly Bears",
                copiable_type_line="Creature — Bear",
                copiable_colors=("G",),
                copiable_power="2",
                copiable_toughness="2",
                copiable_oracle_text="",
                defending_target="p2",
            )
        # Animated noncreature's copiable values aren't a creature -> enters tapped, NOT attacking.
        noncreature = plan_flamerush_attack_copy(
            source_ref="card:fr",
            source_logical_object_id="obj-fr@2",
            target_ref="card:keyrune",
            target_logical_object_id="obj-key@1",
            target_zone="battlefield",
            target_is_attacking=True,
            copiable_name="Boros Keyrune",
            copiable_type_line="Artifact",
            copiable_colors=(),
            copiable_power=None,
            copiable_toughness=None,
            copiable_oracle_text="",
        )
        self.assertFalse(noncreature.enters_as_creature)
        self.assertTrue(noncreature.tapped)
        self.assertFalse(noncreature.attacking)
        self.assertIsNone(noncreature.defending_target)

        # Illegal defender fails closed.
        with self.assertRaises(P2ZoneCastError):
            plan_flamerush_attack_copy(
                source_ref="card:fr",
                source_logical_object_id="obj-fr@2",
                target_ref="card:ally",
                target_logical_object_id="obj-ally@1",
                target_zone="battlefield",
                target_is_attacking=True,
                copiable_name="Bear",
                copiable_type_line="Creature — Bear",
                copiable_colors=("G",),
                copiable_power="2",
                copiable_toughness="2",
                copiable_oracle_text="",
                defending_target="p1",
                legal_defending_targets=("p2", "p3"),
            )


class TestPhthisis(unittest.TestCase):
    def test_life_loss_arithmetic_and_rulings(self) -> None:
        self.assertEqual(compute_phthisis_life_loss(4, 5), 9)
        self.assertEqual(compute_phthisis_life_loss(-1, 3), 2)
        self.assertEqual(compute_phthisis_life_loss(-4, 3), 0)
        self.assertEqual(compute_phthisis_life_loss(0, 0), 0)

        normal = resolve_phthisis(
            target_ref="card:t1",
            target_legal=True,
            target_controller="p2",
            power=3,
            toughness=4,
        )
        self.assertFalse(normal.fizzled)
        self.assertTrue(normal.destroyed)
        self.assertEqual(normal.life_loss, 7)
        self.assertEqual(PhthisisResolutionResult.from_dict(normal.to_dict()), normal)

        # Indestructible survives but controller STILL loses life (ruling 2021-03-19).
        indestruct = resolve_phthisis(
            target_ref="card:t2",
            target_legal=True,
            target_controller="p2",
            power=5,
            toughness=5,
            indestructible=True,
        )
        self.assertFalse(indestruct.fizzled)
        self.assertFalse(indestruct.destroyed)
        self.assertEqual(indestruct.life_loss, 10)
        self.assertEqual(indestruct.reason, "indestructible")

        # Illegal target at resolution fizzles -> no destroy, no life loss.
        fizzled = resolve_phthisis(
            target_ref="card:t3",
            target_legal=False,
            target_controller="p2",
            power=8,
            toughness=8,
        )
        self.assertTrue(fizzled.fizzled)
        self.assertFalse(fizzled.destroyed)
        self.assertEqual(fizzled.life_loss, 0)

    def test_non_integer_power_rejected(self) -> None:
        with self.assertRaises(P2ZoneCastError):
            compute_phthisis_life_loss("3", 4)  # type: ignore[arg-type]


class TestTranspose(unittest.TestCase):
    def test_hand_vs_rebound_exile_vs_copy_vs_countered(self) -> None:
        rebound = compile_zone_cast_lifecycle(TRANSPOSE_NAME)

        # Verify canonical stack replacement activates for hand-cast Rebound.
        _, hand_ctx = fixed_cast_lifecycle_stack_fields({}, "graveyard", rebound=rebound)
        self.assertTrue(hand_ctx.get("rebound_from_hand"))
        stack_card = _make_card(
            object_id="obj-tr",
            ref="card:tr",
            owner="p1",
            zone="stack",
            printed_name=TRANSPOSE_NAME,
            oracle_id="77d5f298-06b4-49d1-9b33-f1f176665ba2",
        )
        stack_card.annotations[FIXED_CAST_LIFECYCLE_STACK_ANNOTATION] = rebound.to_dict()
        repl = fixed_cast_lifecycle_stack_replacement(stack_card)
        self.assertIsNotNone(repl)

        # Hand cast: creates Wizard token and exiles for Rebound.
        from_hand = resolve_transpose(controller="p1", cast_origin="hand")
        self.assertTrue(from_hand.creates_wizard_token)
        self.assertEqual(from_hand.wizard_token_spec, TRANSPOSE_WIZARD_TOKEN_SPEC)
        self.assertTrue(from_hand.rebound_eligible)
        self.assertEqual(from_hand.destination_after_resolution, "exile")

        # Exile recast (Rebound): NO Wizard token, goes to graveyard.
        from_exile = resolve_transpose(controller="p1", cast_origin="exile")
        self.assertEqual((from_exile.draw_count, from_exile.discard_count, from_exile.life_loss), (1, 1, 1))
        self.assertFalse(from_exile.creates_wizard_token)
        self.assertIsNone(from_exile.wizard_token_spec)
        self.assertFalse(from_exile.rebound_eligible)
        self.assertEqual(from_exile.destination_after_resolution, "graveyard")

        # Stack copy: NO Wizard token, ceases to exist.
        copied = resolve_transpose(controller="p1", cast_origin="hand", is_spell_copy=True)
        self.assertFalse(copied.creates_wizard_token)
        self.assertFalse(copied.rebound_eligible)
        self.assertEqual(copied.destination_after_resolution, "cease_to_exist")

        # Countered: nothing happens, goes to graveyard.
        countered = resolve_transpose(controller="p1", cast_origin="hand", countered=True)
        self.assertEqual((countered.draw_count, countered.discard_count, countered.life_loss), (0, 0, 0))
        self.assertFalse(countered.creates_wizard_token)
        self.assertFalse(countered.rebound_eligible)
        self.assertEqual(countered.destination_after_resolution, "graveyard")

    def test_wizard_token_multiplayer_noncreature_trigger(self) -> None:
        dmg = transpose_wizard_trigger_damage(
            token_controller="p1",
            caster="p1",
            spell_type_line="Instant",
            seats_in_order=("p1", "p2", "p3", "p4"),
            in_game_seats=("p1", "p2", "p4"),  # p3 eliminated
        )
        self.assertEqual(dmg, (("p2", 1), ("p4", 1)))

        # Creature spell does not trigger.
        self.assertEqual(
            transpose_wizard_trigger_damage(
                token_controller="p1",
                caster="p1",
                spell_type_line="Artifact Creature — Construct",
                seats_in_order=("p1", "p2", "p3"),
                in_game_seats=("p1", "p2", "p3"),
            ),
            (),
        )
        # Opponent's noncreature spell does not trigger.
        self.assertEqual(
            transpose_wizard_trigger_damage(
                token_controller="p1",
                caster="p2",
                spell_type_line="Sorcery",
                seats_in_order=("p1", "p2", "p3"),
                in_game_seats=("p1", "p2", "p3"),
            ),
            (),
        )


class TestUltimateMagicMeteor(unittest.TestCase):
    def test_multiplayer_exile_cast_and_negative_validation(self) -> None:
        permanents = (
            {"ref": "p1:sol", "controller": "p1", "type_line": "Artifact", "zone": "battlefield"},
            {"ref": "p2:land", "controller": "p2", "type_line": "Basic Land — Forest", "zone": "battlefield"},
            {"ref": "p2:bear", "controller": "p2", "type_line": "Creature — Bear", "zone": "battlefield"},
            {"ref": "p3:ench", "controller": "p3", "type_line": "Enchantment", "zone": "battlefield"},
            {"ref": "p4:ring", "controller": "p4", "type_line": "Artifact", "zone": "battlefield"},
        )
        # Hand cast: no bonus.
        hand_res = resolve_ultimate_magic_meteor(
            controller="p1",
            cast_origin="hand",
            opponents_in_order=("p2", "p3", "p4"),
            in_game_seats=("p1", "p2", "p3", "p4"),
            permanents=permanents,
        )
        self.assertEqual(hand_res.damage_to_each_creature, 7)
        self.assertFalse(hand_res.exile_bonus_active)
        self.assertEqual(hand_res.chosen_destroy_targets, ())

        # Submitting choices when cast from hand fails closed.
        with self.assertRaises(P2ZoneCastError):
            resolve_ultimate_magic_meteor(
                controller="p1",
                cast_origin="hand",
                opponents_in_order=("p2",),
                in_game_seats=("p1", "p2"),
                permanents=permanents,
                choices_by_opponent={"p2": "p2:land"},
            )

        # Exile cast: p3 has no artifact or land so is skipped cleanly.
        exile_res = resolve_ultimate_magic_meteor(
            controller="p1",
            cast_origin="exile",
            opponents_in_order=("p2", "p3", "p4"),
            in_game_seats=("p1", "p2", "p3", "p4"),
            permanents=permanents,
            choices_by_opponent={"p2": "p2:land", "p4": "p4:ring"},
        )
        self.assertTrue(exile_res.exile_bonus_active)
        self.assertEqual(
            exile_res.chosen_destroy_targets,
            (("p2", "p2:land"), ("p4", "p4:ring")),
        )

        # Choosing a creature (non-artifact/non-land) fails closed.
        with self.assertRaises(P2ZoneCastError):
            resolve_ultimate_magic_meteor(
                controller="p1",
                cast_origin="exile",
                opponents_in_order=("p2", "p3", "p4"),
                in_game_seats=("p1", "p2", "p3", "p4"),
                permanents=permanents,
                choices_by_opponent={"p2": "p2:bear", "p4": "p4:ring"},
            )

        # Missing required opponent choice fails closed.
        with self.assertRaises(P2ZoneCastError):
            resolve_ultimate_magic_meteor(
                controller="p1",
                cast_origin="exile",
                opponents_in_order=("p2", "p3", "p4"),
                in_game_seats=("p1", "p2", "p3", "p4"),
                permanents=permanents,
                choices_by_opponent={"p2": "p2:land"},
            )

        # Copy on stack does not qualify as cast from exile.
        copy_res = resolve_ultimate_magic_meteor(
            controller="p1",
            cast_origin="exile",
            opponents_in_order=("p2",),
            in_game_seats=("p1", "p2"),
            permanents=permanents,
            is_spell_copy=True,
        )
        self.assertFalse(copy_res.exile_bonus_active)
        self.assertEqual(copy_res.chosen_destroy_targets, ())

        self.assertTrue(is_artifact_or_land("Artifact Creature — Golem"))
        self.assertFalse(is_artifact_or_land("Enchantment — Aura"))

    def test_foretell_privacy_and_stack_context(self) -> None:
        foretell = compile_zone_cast_lifecycle(ULTIMATE_MAGIC_METEOR_NAME)
        card = _make_card(
            object_id="obj-met",
            ref="card:met",
            owner="p1",
            zone="exile",
            printed_name=ULTIMATE_MAGIC_METEOR_NAME,
            oracle_id="31cc5d9d-9384-4a9b-ba7f-6a4edbcb7a35",
        )
        mark_fixed_zone_cast_designation(
            card,
            spec=foretell,
            turn_sequence=1,
            viewers=("p1", "p2", "p3"),
        )
        owner_view = project_foretold_card_for_viewer(card, viewer="p1")
        opp_view = project_foretold_card_for_viewer(card, viewer="p2")
        spec_view = project_foretold_card_for_viewer(card, viewer="spectator")

        self.assertFalse(owner_view["hidden"])
        self.assertEqual(owner_view["name"], ULTIMATE_MAGIC_METEOR_NAME)
        self.assertEqual(owner_view["oracle_id"], card.oracle_id)

        for hidden_view in (opp_view, spec_view):
            self.assertTrue(hidden_view["hidden"])
            self.assertTrue(hidden_view["face_down"])
            self.assertTrue(hidden_view["foretold"])
            self.assertNotIn("name", hidden_view)
            self.assertNotIn("oracle_id", hidden_view)

        # Canonical foretold_stack_context + was_foretold reuse.
        ctx = foretold_stack_context(card)
        self.assertEqual(ctx, {"was_foretold": True})
        spell_item = StackItem(
            stack_id="st-met",
            ref="stack:met",
            kind="spell",
            controller="p1",
            label=ULTIMATE_MAGIC_METEOR_NAME,
            card_object_id=card.object_id,
            context=ctx,
        )
        self.assertTrue(was_foretold(spell_item))


class TestReplayHashDeterminism(unittest.TestCase):
    def test_manifest_and_resolution_replay_hashes_are_stable(self) -> None:
        m1 = build_p2_zone_cast_manifest()
        m2 = build_p2_zone_cast_manifest()
        h1 = hashlib.sha256(stable_json(m1).encode("utf-8")).hexdigest()
        h2 = hashlib.sha256(stable_json(m2).encode("utf-8")).hexdigest()
        self.assertEqual(h1, h2)
        self.assertEqual(manifest_digest(), m1["digest"])

        run_a = stable_json(
            {
                "flamerush": plan_flamerush_attack_copy(
                    source_ref="c1",
                    source_logical_object_id="o1@1",
                    target_ref="c2",
                    target_logical_object_id="o2@1",
                    target_zone="battlefield",
                    target_is_attacking=True,
                    copiable_name="Bear",
                    copiable_type_line="Creature — Bear",
                    copiable_colors=("G",),
                    copiable_power="2",
                    copiable_toughness="2",
                    copiable_oracle_text="",
                    defending_target="p2",
                ).to_dict(),
                "phthisis": resolve_phthisis(
                    target_ref="c3",
                    target_legal=True,
                    target_controller="p2",
                    power=-1,
                    toughness=3,
                ).to_dict(),
                "transpose": resolve_transpose(controller="p1", cast_origin="hand").to_dict(),
                "meteor": resolve_ultimate_magic_meteor(
                    controller="p1",
                    cast_origin="exile",
                    opponents_in_order=("p2", "p3"),
                    in_game_seats=("p1", "p2", "p3"),
                    permanents=(
                        {"ref": "p2:sol", "controller": "p2", "type_line": "Artifact"},
                        {"ref": "p3:mnt", "controller": "p3", "type_line": "Land"},
                    ),
                    choices_by_opponent={"p2": "p2:sol", "p3": "p3:mnt"},
                ).to_dict(),
            }
        )
        run_b = stable_json(
            {
                "meteor": resolve_ultimate_magic_meteor(
                    controller="p1",
                    cast_origin="exile",
                    opponents_in_order=("p2", "p3"),
                    in_game_seats=("p1", "p2", "p3"),
                    permanents=(
                        {"ref": "p2:sol", "controller": "p2", "type_line": "Artifact"},
                        {"ref": "p3:mnt", "controller": "p3", "type_line": "Land"},
                    ),
                    choices_by_opponent={"p2": "p2:sol", "p3": "p3:mnt"},
                ).to_dict(),
                "transpose": resolve_transpose(controller="p1", cast_origin="hand").to_dict(),
                "phthisis": resolve_phthisis(
                    target_ref="c3",
                    target_legal=True,
                    target_controller="p2",
                    power=-1,
                    toughness=3,
                ).to_dict(),
                "flamerush": plan_flamerush_attack_copy(
                    source_ref="c1",
                    source_logical_object_id="o1@1",
                    target_ref="c2",
                    target_logical_object_id="o2@1",
                    target_zone="battlefield",
                    target_is_attacking=True,
                    copiable_name="Bear",
                    copiable_type_line="Creature — Bear",
                    copiable_colors=("G",),
                    copiable_power="2",
                    copiable_toughness="2",
                    copiable_oracle_text="",
                    defending_target="p2",
                ).to_dict(),
            }
        )
        self.assertEqual(
            hashlib.sha256(run_a.encode("utf-8")).hexdigest(),
            hashlib.sha256(run_b.encode("utf-8")).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
