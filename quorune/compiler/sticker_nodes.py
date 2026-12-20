"""Honest, typed Oracle IR lowering for CR 123 ``Stickers`` sheets.

Sticker sheets are outside-the-game supplemental objects (CR 123.2), never
starting maindeck cards or battlefield permanents with activated abilities.
This module prevents sticker-sheet ``{TK}+ — <body>`` slot lines from being
falsely lowered as ordinary ``{T}`` activated abilities, cross-checks reviewed
sheets against ``quorune.rules.name_stickers``, and emits explicit material
residuals for every slot:

* ``sticker_slot_outside_game`` — represented in ``name_stickers`` runtime
  (all 20 stats slots and the 5 keyword-grant ability slots), but not a
  maindeck CardProgram ability.
* ``sticker_ability_unimplemented`` — pinned verbatim in
  ``name_stickers._ABILITIES``, not yet executable as a Layer 6 grant.
* ``unreviewed_sticker_sheet`` — sheet is not in ``NAME_STICKER_SHEETS``.
* ``malformed_sticker_slot`` — printed line failed strict CR 123 slot parsing.
"""
from __future__ import annotations

from typing import Sequence

from ..errors import GameRuleError
from ..rules.name_stickers import MarkerKind
from ..rules.sticker_ability_grants import sticker_ability_slot_spec
from ..rules.stickers import (
    is_sticker_sheet_type_line,
    parse_sticker_slot_line,
    sheet_slot_coverage,
    sticker_sheet_spec,
)
from .ir_model import OracleFaceIR, OracleNode, OracleResidual, SourceSpan, append_residual

STICKER_SHEET_NON_GAME_MECHANIC = "cr-123-sticker-sheet-outside-game"
STICKER_SLOT_MECHANIC = "cr-123-sticker-sheet-slot"
STICKER_ACTIVE_ZONE = "outside_the_game"
STICKER_EVENT = "sticker_placement"


def _line_spans(oracle_text: str) -> list[tuple[str, SourceSpan]]:
    rows: list[tuple[str, SourceSpan]] = []
    offset = 0
    for line_number, raw in enumerate(oracle_text.splitlines(keepends=True), start=1):
        stripped = raw.rstrip("\r\n")
        if stripped.strip():
            leading = len(stripped) - len(stripped.lstrip())
            text = stripped.strip()
            start = offset + leading
            rows.append((text, SourceSpan(start=start, end=start + len(text), line=line_number)))
        offset += len(raw)
    return rows


def _residual_node(
    *,
    node_id: str,
    text: str,
    span: SourceSpan,
    kind: str,
    reason: str,
    blockers: Sequence[str],
    mechanics: Sequence[str],
    residuals: list[OracleResidual],
) -> OracleNode:
    residual_id = append_residual(
        residuals,
        kind=kind,
        text=text,
        span=span,
        reason=reason,
        blockers=blockers,
    )
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=text,
        span=span,
        active_zone=STICKER_ACTIVE_ZONE,
        event=STICKER_EVENT,
        lowerable=False,
        exact=False,
        mechanics=tuple(mechanics),
        residual_ids=(residual_id,),
    )


def _compile_single_sticker_face(record, face: OracleFaceIR) -> OracleFaceIR:
    spans = _line_spans(face.oracle_text)
    residuals: list[OracleResidual] = []
    nodes: list[OracleNode] = []

    spec = None
    spec_error: str | None = None
    try:
        spec = sticker_sheet_spec(record)
    except (GameRuleError, ValueError) as exc:
        spec_error = str(exc)

    coverage_by_slot: dict[tuple[MarkerKind, int], bool] = {}
    if spec is not None and spec.reviewed:
        for entry in sheet_slot_coverage(spec.oracle_id):
            coverage_by_slot[(entry.kind, entry.slot)] = entry.runtime_supported

    kind_counts = {MarkerKind.ABILITY: 0, MarkerKind.STATS: 0}
    for index, (line, span) in enumerate(spans, start=1):
        node_id = f"{face.face_id}:n{index}"
        try:
            slot = parse_sticker_slot_line(line)
        except ValueError as exc:
            nodes.append(
                _residual_node(
                    node_id=node_id,
                    text=line,
                    span=span,
                    kind="malformed_sticker_slot",
                    reason=str(exc) or "malformed CR 123 sticker sheet slot line",
                    blockers=("sticker_sheet_outside_game", "malformed_sticker_slot"),
                    mechanics=(STICKER_SHEET_NON_GAME_MECHANIC,),
                    residuals=residuals,
                )
            )
            continue

        slot_index = kind_counts[slot.kind]
        kind_counts[slot.kind] += 1

        if spec is None:
            nodes.append(
                _residual_node(
                    node_id=node_id,
                    text=line,
                    span=span,
                    kind="malformed_sticker_slot",
                    reason=f"sticker sheet validation failed: {spec_error}",
                    blockers=("sticker_sheet_outside_game", "invalid_sticker_sheet"),
                    mechanics=(STICKER_SHEET_NON_GAME_MECHANIC, STICKER_SLOT_MECHANIC),
                    residuals=residuals,
                )
            )
            continue

        if not spec.reviewed:
            nodes.append(
                _residual_node(
                    node_id=node_id,
                    text=line,
                    span=span,
                    kind="unreviewed_sticker_sheet",
                    reason=(
                        "CR 123 sticker sheet is outside the game and is not yet "
                        "in the reviewed NAME_STICKER_SHEETS registry"
                    ),
                    blockers=("sticker_sheet_outside_game", "unreviewed_sticker_sheet"),
                    mechanics=(STICKER_SHEET_NON_GAME_MECHANIC, STICKER_SLOT_MECHANIC),
                    residuals=residuals,
                )
            )
            continue

        slot_spec = (
            sticker_ability_slot_spec(spec.oracle_id, slot_index)
            if slot.kind is MarkerKind.ABILITY
            else None
        )
        if coverage_by_slot.get((slot.kind, slot_index), False) or slot_spec is not None:
            nodes.append(
                _residual_node(
                    node_id=node_id,
                    text=line,
                    span=span,
                    kind="sticker_slot_outside_game",
                    reason=(
                        f"CR 123 {slot.kind.value} sticker slot (cost {slot.ticket_cost} ticket(s)) "
                        "is represented in quorune.rules.name_stickers / sticker_ability_grants for "
                        "placement on owned objects, not as a playable CardProgram ability on the sheet itself"
                    ),
                    blockers=("sticker_sheet_outside_game", "sticker_marker_runtime_slot"),
                    mechanics=(STICKER_SHEET_NON_GAME_MECHANIC, STICKER_SLOT_MECHANIC),
                    residuals=residuals,
                )
            )
        else:
            nodes.append(
                _residual_node(
                    node_id=node_id,
                    text=line,
                    span=span,
                    kind="sticker_ability_unimplemented",
                    reason=(
                        f"CR 123 ability sticker slot (cost {slot.ticket_cost} ticket(s)) is pinned "
                        "in name_stickers._ABILITIES but not yet executable as a Layer 6 grant"
                    ),
                    blockers=(
                        "sticker_sheet_outside_game",
                        "sticker_ability_grant_unimplemented",
                    ),
                    mechanics=(STICKER_SHEET_NON_GAME_MECHANIC, STICKER_SLOT_MECHANIC),
                    residuals=residuals,
                )
            )

    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=tuple(nodes),
        residuals=tuple(residuals),
    )


def compile_sticker_sheet_faces(
    record,
    faces: Sequence[OracleFaceIR],
) -> tuple[OracleFaceIR, ...]:
    """Replace compiler output for ``type_line == 'Stickers'`` faces honestly.

    Non-sticker records pass through unchanged with zero overhead.
    """
    if not is_sticker_sheet_type_line(getattr(record, "type_line", None)):
        return tuple(faces)
    return tuple(_compile_single_sticker_face(record, face) for face in faces)
