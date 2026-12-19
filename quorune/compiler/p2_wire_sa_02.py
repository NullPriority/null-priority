"""P2 face-handler wiring for Stage A ``sa-02`` (6 newest 2026-11-13 TRC Commander cards).

Covers:
- Borg Incursion (front:n1)
- Captain Kirk, Boldly Going (front:n2, front:n3; front:n1 Vigilance preserved untouched)
- Chief Montgomery Scott (front:n1)
- Chronomantic Escape (front:n1; front:n2 Suspend 3—{2}{W} preserved untouched)
- Cmdr. Troi, Outgoing Empath (front:n2; front:n1 Vigilance preserved untouched)
- Colossal Clone Master (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

BORG_INCURSION_CAPABILITY = "spell.tokens_and_artifact_creature_protection_choice"
CAPTAIN_KIRK_ANTHEM_CAPABILITY = "static.anthem.spacecraft_creatures_plus_three"
CAPTAIN_KIRK_SEARCH_CAPABILITY = "trigger.etb_or_attack.search_basic_land_or_named_card_to_hand"
CHIEF_MONTGOMERY_SCOTT_CAPABILITY = "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters"
CHRONOMANTIC_ESCAPE_CAPABILITY = "spell.prevent_attacks_until_next_turn_and_exile_with_time_counters"
CMDR_TROI_CAPABILITY = "activation.target_active_opponent_free_hand_cast_copy_or_draw"
COLOSSAL_CLONE_MASTER_CAPABILITY = "replacement.entry.copy_creature_nonlegendary_distinct_lands_pt"

BORG_INCURSION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BORG_INCURSION_CAPABILITY,
            "continuous.ability.temporary_each_color_protection",
            "token.creation.fixed_definition",
        }
    )
)

CAPTAIN_KIRK_ANTHEM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPTAIN_KIRK_ANTHEM_CAPABILITY,
            "continuous.power_toughness.fixed_anthem",
        }
    )
)

CAPTAIN_KIRK_SEARCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPTAIN_KIRK_SEARCH_CAPABILITY,
            "library.search.basic_land_after_shuffle_untap",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

CAPTAIN_KIRK_CAPS: tuple[str, ...] = tuple(
    sorted(set(CAPTAIN_KIRK_ANTHEM_CAPS) | set(CAPTAIN_KIRK_SEARCH_CAPS))
)

CHIEF_MONTGOMERY_SCOTT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHIEF_MONTGOMERY_SCOTT_CAPABILITY,
            "activation.condition.shared_land_name",
            "zone.reanimate.entry_counters",
        }
    )
)

CHRONOMANTIC_ESCAPE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CHRONOMANTIC_ESCAPE_CAPABILITY,
            "combat.attack.chosen_set_next_turn",
            "stack.exile.resolving_spell_suspend",
        }
    )
)

CMDR_TROI_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CMDR_TROI_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "stack.copy.cast_event_spell",
        }
    )
)

COLOSSAL_CLONE_MASTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            COLOSSAL_CLONE_MASTER_CAPABILITY,
            "activation.condition.shared_land_name",
            "continuous.characteristics.composition_copiable_values",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_sa_02_version"

_BORG_INCURSION_TEXT = (
    "Create two 1/1 colorless Borg artifact creature tokens, then artifact creatures you "
    "control gain protection from the color of your choice until end of turn."
)
_CAPTAIN_KIRK_ANTHEM_TEXT = "Spacecraft creatures you control get +3/+3."
_CAPTAIN_KIRK_SEARCH_TEXT = (
    "Whenever Captain Kirk enters or attacks, search your library and/or graveyard for a "
    "basic land card or a card named Starship Enterprise, reveal it, and put it into your "
    "hand. If you search your library this way, shuffle."
)
_CHIEF_SCOTT_TEXT = (
    "Strange new worlds — {6}, {T}: You may put a creature or Spacecraft card from your "
    "hand onto the battlefield. It enters with X additional +1/+1 counters on it if it's "
    "a creature and X additional charge counters on it if it's a Spacecraft, where X is "
    "the number of differently named lands you control."
)
_CHRONOMANTIC_ESCAPE_TEXT = (
    "Until your next turn, creatures can't attack you. Exile Chronomantic Escape with "
    "three time counters on it."
)
_CMDR_TROI_TEXT = (
    "{T}: Target opponent whose turn it is may cast a spell from their hand without "
    "paying its mana cost. If they do, you copy that spell. You may choose new targets "
    "for the copy. If they don't, you draw a card."
)
_COLOSSAL_CLONE_TEXT = (
    'Strange new worlds — You may have this creature enter as a copy of any creature on '
    'the battlefield, except it isn\'t legendary and it has "This creature\'s power and '
    'toughness are each equal to the number of differently named lands you control."'
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    expected = _norm_text(expected_text)
    return _norm_text(line) == expected or _norm_text(node.text) == expected


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-02 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_borg_incursion_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Borg Incursion's token creation and artifact-creature protection choice."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Borg Incursion"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _BORG_INCURSION_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-02-borg-incursion-v1",
            operation="p2_sa_02_borg_incursion_resolve",
            mechanics=("p2-sa-02-borg-incursion", "cr-111-tokens", "cr-702-16-protection"),
            required_capabilities=BORG_INCURSION_CAPS,
            reason=(
                "Borg Incursion requires creating two 1/1 colorless Borg artifact creature "
                "tokens and granting artifact creatures you control protection from a chosen "
                "color until end of turn."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_captain_kirk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Captain Kirk's Spacecraft anthem and search trigger, preserving Vigilance."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Captain Kirk, Boldly Going"
            or len(face.nodes) != 3
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _CAPTAIN_KIRK_ANTHEM_TEXT, material_line_for)
            or not _node_matches(face.nodes[2], _CAPTAIN_KIRK_SEARCH_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        anthem = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-02-captain-kirk-anthem-v1",
            operation="p2_sa_02_captain_kirk_anthem",
            mechanics=("p2-sa-02-captain-kirk-anthem", "cr-613-4c-pt-modify"),
            required_capabilities=CAPTAIN_KIRK_ANTHEM_CAPS,
            reason="Captain Kirk requires a static +3/+3 anthem for Spacecraft creatures you control.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        search = _wired_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enters_or_attacks",
            active_zone="battlefield",
            template_id="p2-sa-02-captain-kirk-search-v1",
            operation="p2_sa_02_captain_kirk_search",
            mechanics=("p2-sa-02-captain-kirk-search", "cr-603-2-triggers", "cr-701-23-search"),
            required_capabilities=CAPTAIN_KIRK_SEARCH_CAPS,
            reason=(
                "Captain Kirk requires searching library and/or graveyard for a basic land "
                "or Starship Enterprise and shuffling only if library was searched."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], anthem, search),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_chief_montgomery_scott_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Chief Montgomery Scott's activated hand-to-battlefield counter deployment."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Chief Montgomery Scott"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _CHIEF_SCOTT_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-02-chief-montgomery-scott-v1",
            operation="p2_sa_02_chief_montgomery_scott_activate",
            mechanics=("p2-sa-02-chief-scott", "cr-122-counters", "cr-614-1c-entry-counters"),
            required_capabilities=CHIEF_MONTGOMERY_SCOTT_CAPS,
            reason=(
                "Chief Montgomery Scott requires putting a creature or Spacecraft from hand "
                "onto the battlefield with +1/+1 and/or charge counters equal to differently named lands."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_chronomantic_escape_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Chronomantic Escape's spell effect while preserving exact Suspend node."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Chronomantic Escape"
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _CHRONOMANTIC_ESCAPE_TEXT, material_line_for)
            or not face.nodes[1].exact
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-sa-02-chronomantic-escape-v1",
            operation="p2_sa_02_chronomantic_escape_resolve",
            mechanics=("p2-sa-02-chronomantic-escape", "cr-508-1c-attack-restrictions", "cr-702-62-suspend"),
            required_capabilities=CHRONOMANTIC_ESCAPE_CAPS,
            reason=(
                "Chronomantic Escape requires preventing attacks on you until your next turn "
                "and exiling itself with three time counters."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_cmdr_troi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Cmdr. Troi's activated ability while preserving exact Vigilance node."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Cmdr. Troi, Outgoing Empath"
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _CMDR_TROI_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="activated_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-02-cmdr-troi-v1",
            operation="p2_sa_02_cmdr_troi_activate",
            mechanics=("p2-sa-02-cmdr-troi", "cr-118-9-without-paying-mana-cost", "cr-707-10-copying-spells"),
            required_capabilities=CMDR_TROI_CAPS,
            reason=(
                "Cmdr. Troi requires targeting an opponent whose turn it is for an optional "
                "free hand cast that you copy with new targets, or drawing a card if declined."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_colossal_clone_master_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Colossal Clone Master's entry-copy replacement with nonlegendary CDA exception."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Colossal Clone Master"
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _COLOSSAL_CLONE_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-02-colossal-clone-master-v1",
            operation="p2_sa_02_colossal_clone_master_entry",
            mechanics=("p2-sa-02-colossal-clone-master", "cr-614-1c-enters-as-copy", "cr-707-9-copy-exceptions"),
            required_capabilities=COLOSSAL_CLONE_MASTER_CAPS,
            reason=(
                "Colossal Clone Master requires entering as a nonlegendary copy of any "
                "creature with P/T equal to differently named lands you control."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Borg Incursion"}),
        compile_borg_incursion_faces,
        required_capabilities=BORG_INCURSION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Captain Kirk, Boldly Going"}),
        compile_captain_kirk_faces,
        required_capabilities=CAPTAIN_KIRK_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Chief Montgomery Scott"}),
        compile_chief_montgomery_scott_faces,
        required_capabilities=CHIEF_MONTGOMERY_SCOTT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Chronomantic Escape"}),
        compile_chronomantic_escape_faces,
        required_capabilities=CHRONOMANTIC_ESCAPE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Cmdr. Troi, Outgoing Empath"}),
        compile_cmdr_troi_faces,
        required_capabilities=CMDR_TROI_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Colossal Clone Master"}),
        compile_colossal_clone_master_faces,
        required_capabilities=COLOSSAL_CLONE_MASTER_CAPS,
    ),
)

__all__ = [
    "BORG_INCURSION_CAPABILITY",
    "BORG_INCURSION_CAPS",
    "CAPTAIN_KIRK_ANTHEM_CAPABILITY",
    "CAPTAIN_KIRK_ANTHEM_CAPS",
    "CAPTAIN_KIRK_CAPS",
    "CAPTAIN_KIRK_SEARCH_CAPABILITY",
    "CAPTAIN_KIRK_SEARCH_CAPS",
    "CHIEF_MONTGOMERY_SCOTT_CAPABILITY",
    "CHIEF_MONTGOMERY_SCOTT_CAPS",
    "CHRONOMANTIC_ESCAPE_CAPABILITY",
    "CHRONOMANTIC_ESCAPE_CAPS",
    "CMDR_TROI_CAPABILITY",
    "CMDR_TROI_CAPS",
    "COLOSSAL_CLONE_MASTER_CAPABILITY",
    "COLOSSAL_CLONE_MASTER_CAPS",
    "P2_FACE_HANDLERS",
    "compile_borg_incursion_faces",
    "compile_captain_kirk_faces",
    "compile_chief_montgomery_scott_faces",
    "compile_chronomantic_escape_faces",
    "compile_cmdr_troi_faces",
    "compile_colossal_clone_master_faces",
]
