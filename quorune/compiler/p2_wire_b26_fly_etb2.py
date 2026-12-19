"""Auto-discovered P2 face handlers for the ``p2-b26-fly-etb2`` flying/ETB/token precon family.

Wires all eight residual cards from ``quorune/rules/p2_b26_fly_etb2.py`` into exact,
capability-gated ``OracleFaceIR`` lowering without modifying ``oracle_ir.py`` or
engine runtime modules.

Cards handled:
- Bloodlord of Vaasgoth (grants bloodthirst 3 to cast Vampire creature spells)
- Celes, Rune Knight (batch other-creature graveyard-entry +1/+1 counter trigger)
- Ebony Fly (``{4}: Roll a d6`` optional animate to X/X Insect artifact creature with flying)
- Esix, Fractal Bloom (first-time-each-turn token-creation replacement with creature copy)
- Estinien Varlineau (second main phase draw X / lose X life per Dragon/self combat hit)
- Felisa, Fang of Silverquill (nontoken death trigger creates X tapped Inkling tokens)
- Guardian Scalelord (Backup 1 printed-bundle snapshot + attack reanimate MV <= power)
- Harper Recruiter (attack look top 4, party-slot reveal to hand, random bottom non-shuffle)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules import p2_b26_fly_etb2 as _rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

BLOODLORD_NAME = "Bloodlord of Vaasgoth"
CELES_NAME = "Celes, Rune Knight"
EBONY_FLY_NAME = "Ebony Fly"
ESIX_NAME = "Esix, Fractal Bloom"
ESTINIEN_NAME = "Estinien Varlineau"
FELISA_NAME = "Felisa, Fang of Silverquill"
GUARDIAN_SCALELORD_NAME = "Guardian Scalelord"
HARPER_RECRUITER_NAME = "Harper Recruiter"

BLOODLORD_CAPABILITY = "trigger.spell_cast.grant_vampire_bloodthirst_three"
CELES_CAPABILITY = "trigger.etb.batch_graveyard_entry_team_counter"
EBONY_FLY_CAPABILITY = "activated.die_roll.ebony_fly_optional_animate"
ESIX_CAPABILITY = "replacement.token_creation.first_each_turn_creature_copy"
ESTINIEN_CAPABILITY = "trigger.second_main.combat_hit_dragon_draw_lose_life"
FELISA_CAPABILITY = "trigger.dies.nontoken_counters_to_inkling_tokens"
GUARDIAN_SCALELORD_CAPABILITY = "trigger.backup.attack_reanimate_nonland_mv_le_power"
HARPER_RECRUITER_CAPABILITY = "trigger.attack.look_four_party_reveal_random_bottom"

BLOODLORD_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            BLOODLORD_CAPABILITY,
            "counter.producer.bloodthirst",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)
CELES_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            CELES_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
EBONY_FLY_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            EBONY_FLY_CAPABILITY,
            "activation.mana_cost.static_generic",
            "random.die.controller_extra_ignore_lowest",
        }
    )
)
ESIX_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            ESIX_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
ESTINIEN_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            ESTINIEN_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
FELISA_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            FELISA_CAPABILITY,
            "counter.producer.mentor",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
GUARDIAN_SCALELORD_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            GUARDIAN_SCALELORD_CAPABILITY,
            "trigger.keyword.backup",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
HARPER_RECRUITER_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            HARPER_RECRUITER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

BLOODLORD_TRIGGER_TEXT = "Whenever you cast a Vampire creature spell, it gains bloodthirst 3."
CELES_TRIGGER_TEXT = (
    "Whenever one or more other creatures you control enter, if one or more of them "
    "entered from a graveyard or was cast from a graveyard, put a +1/+1 counter on "
    "each creature you control."
)
EBONY_FLY_ACTIVATED_TEXT = (
    "{4}: Roll a d6. Until end of turn, you may have this artifact become an X/X "
    "Insect artifact creature with flying, where X is the result."
)
ESIX_REPLACEMENT_TEXT = (
    "The first time you would create one or more tokens during each of your turns, "
    "you may instead choose a creature other than Esix and create that many tokens "
    "that are copies of that creature."
)
ESTINIEN_SECOND_MAIN_TEXT = (
    "At the beginning of your second main phase, you draw X cards and lose X life, "
    "where X is the number of your opponents who were dealt combat damage by "
    "Estinien Varlineau or a Dragon this turn."
)
FELISA_DEATH_TEXT = (
    "Whenever a nontoken creature you control dies, if it had counters on it, create "
    "X tapped 2/1 white and black Inkling creature tokens with flying, where X is "
    "the number of counters it had on it."
)
GUARDIAN_SCALELORD_BACKUP_TEXT = "Backup 1"
GUARDIAN_SCALELORD_ATTACK_TEXT = (
    "Whenever this creature attacks, return target nonland permanent card with mana "
    "value X or less from your graveyard to the battlefield, where X is this "
    "creature's power."
)
HARPER_RECRUITER_ATTACK_TEXT = (
    "Whenever this creature attacks, look at the top four cards of your library. You "
    "may reveal a Cleric card, a Rogue card, a Warrior card, and/or a Wizard card "
    "from among them and put those cards into your hand. Put the rest on the bottom "
    "of your library in a random order."
)


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _node_span_and_text(face: OracleFaceIR, node: OracleNode) -> tuple[SourceSpan, str]:
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    return span, face.oracle_text[span.start : span.end]


def _blocked_residual(
    residuals: list[Any],
    *,
    text: str,
    span: SourceSpan,
    reason: str,
    blockers: tuple[str, ...],
) -> tuple[str, ...]:
    if not blockers:
        return ()
    return (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=blockers,
        ),
    )


def compile_bloodlord_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Bloodlord of Vaasgoth's Vampire spell bloodthirst-3 grant trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != BLOODLORD_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or _norm_line(material_line_for, nodes[2].text) != BLOODLORD_TRIGGER_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            BLOODLORD_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[2])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Bloodlord of Vaasgoth requires a Vampire creature spell-cast trigger "
                "that grants cumulative bloodthirst 3."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="spell.cast",
            event_condition={
                "controller": "$source.controller",
                "types": ["creature"],
                "subtypes": ["Vampire"],
            },
            lowerable=False,
            exact=not blocked,
            template_id="bloodlord-of-vaasgoth-grant-bloodthirst-v1",
            effects=(
                {
                    "op": "p2_b26_bloodlord_grant_bloodthirst",
                    "bloodthirst_amount": _rules.BLOODLORD_BLOODTHIRST.amount,
                    "cumulative": True,
                    "requires_cast": True,
                    "excludes_tokens": True,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-bloodlord-of-vaasgoth",
                "cr-702-54-bloodthirst",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_celes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Celes, Rune Knight's batch graveyard-entry team counter trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != CELES_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != CELES_TRIGGER_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            CELES_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Celes, Rune Knight requires a batch other-creature entry trigger "
                "checking graveyard entry or cast-from-graveyard provenance."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="permanent.enters_batch",
            event_condition={
                "controller": "$source.controller",
                "other_only": True,
                "types": ["creature"],
                "from_or_cast_from_zone": "graveyard",
            },
            lowerable=False,
            exact=not blocked,
            template_id="celes-rune-knight-graveyard-entry-counters-v1",
            effects=(
                {
                    "op": "p2_b26_celes_team_plus_one_counter",
                    "counter": "+1/+1",
                    "amount": 1,
                    "scope": "creatures_you_control",
                    "once_per_batch": True,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-celes-rune-knight",
                "cr-603-2c-batch-triggers",
                "cr-603-4-intervening-if",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ebony_fly_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Ebony Fly's ``{4}: Roll a d6`` optional animation activated ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != EBONY_FLY_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or nodes[3].residual_ids
            or _norm_line(material_line_for, nodes[2].text) != EBONY_FLY_ACTIVATED_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            EBONY_FLY_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[2])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Ebony Fly requires a fixed d6 die-roll activated ability with "
                "inline optional end-of-turn animation."
            ),
            blockers=gate.blockers,
        )
        activated_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked,
            template_id="ebony-fly-d6-animate-v1",
            effects=(
                {
                    "op": "p2_b26_ebony_fly_animate_d6",
                    "cost": {"mana": "{4}"},
                    "die_sides": 6,
                    "optional_after_roll": True,
                    "priority_window_after_roll": False,
                    "subtypes": ["Insect"],
                    "types": ["artifact", "creature"],
                    "keywords": ["Flying"],
                    "duration": "end_of_turn",
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-ebony-fly",
                "cr-706-rolling-a-die",
                "cr-602-activated-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], activated_node, nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_esix_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Esix, Fractal Bloom's first-time-each-turn token-creation replacement."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ESIX_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != ESIX_REPLACEMENT_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            ESIX_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Esix, Fractal Bloom requires a first-time-each-turn optional "
                "token-creation replacement choosing another creature to copy."
            ),
            blockers=gate.blockers,
        )
        replacement_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="replacement_effect",
            text=text,
            span=span,
            active_zone="battlefield",
            event="token.create",
            lowerable=False,
            exact=not blocked,
            template_id="esix-fractal-bloom-token-copy-replacement-v1",
            effects=(
                {
                    "op": "p2_b26_esix_token_copy_replacement",
                    "first_time_each_own_turn": True,
                    "consumes_window_if_declined": True,
                    "applies_before_entry_modifiers": True,
                    "exclude_self": True,
                    "any_token_kind": True,
                    "preserves_legendary": True,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-esix-fractal-bloom",
                "cr-614-replacement-effects",
                "cr-707-copying-objects",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], replacement_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_estinien_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Estinien Varlineau's second-main-phase combat-hit draw/lose-life trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ESTINIEN_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != ESTINIEN_SECOND_MAIN_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            ESTINIEN_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Estinien Varlineau requires a second-main-phase trigger counting "
                "distinct opponents dealt combat damage by self or a Dragon this turn."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="phase.second_main_begin",
            event_condition={"active_player": "$source.controller"},
            lowerable=False,
            exact=not blocked,
            template_id="estinien-varlineau-second-main-draw-life-v1",
            effects=(
                {
                    "op": "p2_b26_estinien_second_main_draw_lose_life",
                    "count_distinct_opponents_hit": True,
                    "source_or_subtype": "Dragon",
                    "combat_damage_only": True,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-estinien-varlineau",
                "cr-505-main-phase",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_felisa_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Felisa, Fang of Silverquill's nontoken counter-count Inkling death trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FELISA_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or _norm_line(material_line_for, nodes[2].text) != FELISA_DEATH_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            FELISA_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[2])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Felisa, Fang of Silverquill requires a death trigger counting all "
                "counter kinds on a dying nontoken creature to create tapped Inkling tokens."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="creature.dies",
            event_condition={
                "controller": "$source.controller",
                "nontoken_only": True,
                "min_total_counters": 1,
            },
            lowerable=False,
            exact=not blocked,
            template_id="felisa-fang-of-silverquill-death-inklings-v1",
            effects=(
                {
                    "op": "p2_b26_felisa_death_inklings",
                    "count_all_counter_kinds": True,
                    "tapped": True,
                    "token": dict(_rules.FELISA_INKLING_TOKEN_DEFINITION),
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-felisa-fang-of-silverquill",
                "cr-603-10a-dies-look-back",
                "cr-702-134-mentor",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_guardian_scalelord_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Guardian Scalelord's Backup 1 and attack graveyard-reanimate trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != GUARDIAN_SCALELORD_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[1].residual_ids
            or _norm_line(material_line_for, nodes[0].text) != GUARDIAN_SCALELORD_BACKUP_TEXT.casefold()
            or _norm_line(material_line_for, nodes[2].text) != GUARDIAN_SCALELORD_ATTACK_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            GUARDIAN_SCALELORD_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []

        span0, text0 = _node_span_and_text(face, nodes[0])
        blocked0 = _blocked_residual(
            residuals,
            text=text0,
            span=span0,
            reason=(
                "Guardian Scalelord requires Backup 1 snapshotting only printed "
                "abilities below Backup at trigger time."
            ),
            blockers=gate.blockers,
        )
        backup_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event="permanent.enters",
            event_condition={"card": "$source.ref"},
            lowerable=False,
            exact=not blocked0,
            template_id="guardian-scalelord-backup-1-v1",
            effects=(
                {
                    "op": "p2_b26_guardian_scalelord_backup",
                    "backup_amount": 1,
                    "printed_below_backup": list(_rules.GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP),
                    "snapshot_at_trigger": True,
                    "ignore_gained_abilities": True,
                    "self_gets_counter_only": True,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-guardian-scalelord",
                "cr-702-165-backup",
            ),
            residual_ids=blocked0,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span2, text2 = _node_span_and_text(face, nodes[2])
        blocked2 = _blocked_residual(
            residuals,
            text=text2,
            span=span2,
            reason=(
                "Guardian Scalelord requires an attack trigger returning a nonland "
                "permanent card with mana value <= power from graveyard to battlefield."
            ),
            blockers=gate.blockers,
        )
        attack_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="triggered_ability",
            text=text2,
            span=span2,
            active_zone="battlefield",
            event="creature.attacks",
            event_condition={"card": "$source.ref"},
            target_schema={
                "count": 1,
                "zone": "graveyard",
                "owner": "$source.controller",
                "card_kind": "nonland_permanent",
                "max_mana_value": "$source.power",
            },
            lowerable=False,
            exact=not blocked2,
            template_id="guardian-scalelord-attack-reanimate-v1",
            effects=(
                {
                    "op": "p2_b26_guardian_scalelord_attack_reanimate",
                    "destination": "battlefield",
                    "controller": "$source.controller",
                    "max_mana_value": "$source.power",
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-guardian-scalelord",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(backup_node, nodes[1], attack_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_harper_recruiter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Harper Recruiter's top-4 party-slot reveal and random-bottom attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != HARPER_RECRUITER_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _norm_line(material_line_for, nodes[1].text) != HARPER_RECRUITER_ATTACK_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            HARPER_RECRUITER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        span, text = _node_span_and_text(face, nodes[1])
        blocked = _blocked_residual(
            residuals,
            text=text,
            span=span,
            reason=(
                "Harper Recruiter requires an attack trigger looking at the top 4 cards, "
                "revealing up to one distinct card per party subtype, and random-bottoming the rest."
            ),
            blockers=gate.blockers,
        )
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="creature.attacks",
            event_condition={"card": "$source.ref"},
            lowerable=False,
            exact=not blocked,
            template_id="harper-recruiter-party-attack-v1",
            effects=(
                {
                    "op": "p2_b26_harper_recruiter_attack",
                    "look_count": 4,
                    "party_types": list(_rules.PARTY_TYPES),
                    "distinct_picks_only": True,
                    "rest_destination": "library_bottom_random",
                    "is_shuffle_event": False,
                },
            ),
            mechanics=(
                "p2-b26-fly-etb2-harper-recruiter",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({BLOODLORD_NAME}),
        compile_fn=compile_bloodlord_faces,
        required_capabilities=BLOODLORD_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({CELES_NAME}),
        compile_fn=compile_celes_faces,
        required_capabilities=CELES_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({EBONY_FLY_NAME}),
        compile_fn=compile_ebony_fly_faces,
        required_capabilities=EBONY_FLY_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ESIX_NAME}),
        compile_fn=compile_esix_faces,
        required_capabilities=ESIX_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ESTINIEN_NAME}),
        compile_fn=compile_estinien_faces,
        required_capabilities=ESTINIEN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FELISA_NAME}),
        compile_fn=compile_felisa_faces,
        required_capabilities=FELISA_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GUARDIAN_SCALELORD_NAME}),
        compile_fn=compile_guardian_scalelord_faces,
        required_capabilities=GUARDIAN_SCALELORD_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({HARPER_RECRUITER_NAME}),
        compile_fn=compile_harper_recruiter_faces,
        required_capabilities=HARPER_RECRUITER_DEPENDENCIES,
    ),
)

__all__ = [
    "BLOODLORD_CAPABILITY",
    "BLOODLORD_DEPENDENCIES",
    "CELES_CAPABILITY",
    "CELES_DEPENDENCIES",
    "EBONY_FLY_CAPABILITY",
    "EBONY_FLY_DEPENDENCIES",
    "ESIX_CAPABILITY",
    "ESIX_DEPENDENCIES",
    "ESTINIEN_CAPABILITY",
    "ESTINIEN_DEPENDENCIES",
    "FELISA_CAPABILITY",
    "FELISA_DEPENDENCIES",
    "GUARDIAN_SCALELORD_CAPABILITY",
    "GUARDIAN_SCALELORD_DEPENDENCIES",
    "HARPER_RECRUITER_CAPABILITY",
    "HARPER_RECRUITER_DEPENDENCIES",
    "P2_FACE_HANDLERS",
    "compile_bloodlord_faces",
    "compile_celes_faces",
    "compile_ebony_fly_faces",
    "compile_esix_faces",
    "compile_estinien_faces",
    "compile_felisa_faces",
    "compile_guardian_scalelord_faces",
    "compile_harper_recruiter_faces",
]
