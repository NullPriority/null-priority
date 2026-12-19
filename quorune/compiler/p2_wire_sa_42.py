"""P2 face-handler wiring for Stage A ``sa-42`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- ``Jegantha, the Wellspring`` (``front:n1`` companion, ``front:n2`` restricted WUBRG mana wired)
- ``Necroskitter`` (``front:n1`` Wither preserved; ``front:n2`` dies trigger wired)
- ``Puca's Covenant`` (``front:n1`` once-per-turn counter dies trigger wired)
- ``Slithermuse`` (``front:n2:evoke`` Evoke ``{3}{U}`` preserved; ``front:n1`` LTB draw wired)
- ``Subterfuge`` (``front:n2`` Encore ``{7}{U}{U}`` preserved; ``front:n1`` ETB grant wired)
- ``The Reaper, King No More`` (``front:n1`` ETB counters preserved; ``front:n2`` dies trigger wired)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

JEGANTHA_COMPANION_CAPABILITY = "setup.commander.companion_unique_mana_symbols"
JEGANTHA_MANA_CAPABILITY = "mana.activated.wubrg_no_generic_spend"
NECROSKITTER_CAPABILITY = "trigger.dies.opponent_minus_one_counter_reanimate"
PUCAS_COVENANT_CAPABILITY = "trigger.dies.controlled_with_counter_return_permanent_mv_le"
SLITHERMUSE_CAPABILITY = "trigger.ltb.choose_opponent_draw_hand_difference"
SUBTERFUGE_CAPABILITY = "trigger.etb.grant_flying_and_combat_damage_draw_eot"
REAPER_CAPABILITY = "trigger.dies.opponent_minus_one_counter_reanimate_once_per_turn"

JEGANTHA_COMPANION_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JEGANTHA_COMPANION_CAPABILITY,
            "mana.spend.noncast_payment",
            "setup.commander.companion_role_ban",
        }
    )
)

JEGANTHA_MANA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            JEGANTHA_MANA_CAPABILITY,
            "mana.activated.fixed_output",
            "mana.activated.restricted_fixed_output",
            "mana.activated.typed_spend_rules",
        }
    )
)

JEGANTHA_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(JEGANTHA_COMPANION_CAPS) | set(JEGANTHA_MANA_CAPS))
)

NECROSKITTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NECROSKITTER_CAPABILITY,
            "trigger.event.counter_qualified_zone_change",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

PUCAS_COVENANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PUCAS_COVENANT_CAPABILITY,
            "trigger.event.counter_qualified_zone_change",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "trigger.usage.once_per_turn_optional_result",
        }
    )
)

SLITHERMUSE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SLITHERMUSE_CAPABILITY,
            "trigger.event.normalized_card_draw",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

SUBTERFUGE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SUBTERFUGE_CAPABILITY,
            "combat.block.flying",
            "target.revalidate_resolution",
            "trigger.event.normalized_card_draw",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

REAPER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            REAPER_CAPABILITY,
            "trigger.event.counter_qualified_zone_change",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "trigger.usage.once_per_turn_optional_result",
        }
    )
)

_MARKER_FIELD = "p2_sa_42_version"

_JEGANTHA_COMPANION_TEXT = (
    "Companion — No card in your starting deck has more than one of the same "
    "mana symbol in its mana cost. (If this card is your chosen companion, you "
    "may put it into your hand from outside the game for {3} as a sorcery.)"
)
_JEGANTHA_MANA_TEXT = (
    "{T}: Add {W}{U}{B}{R}{G}. This mana can't be spent to pay generic mana costs."
)
_NECROSKITTER_TEXT = (
    "Whenever a creature an opponent controls with a -1/-1 counter on it dies, "
    "you may return that card to the battlefield under your control."
)
_PUCAS_COVENANT_TEXT = (
    "Whenever a creature you control with a counter on it dies, you may return "
    "another target permanent card with mana value less than or equal to the "
    "number of counters on that creature from your graveyard to your hand. Do "
    "this only once each turn."
)
_SLITHERMUSE_TEXT = (
    "When this creature leaves the battlefield, choose an opponent. If that "
    "player has more cards in hand than you, draw cards equal to the difference."
)
_SUBTERFUGE_TEXT = (
    'When this creature enters, target creature gains flying and "Whenever this '
    'creature deals combat damage to a player, draw that many cards" until end '
    "of turn."
)
_REAPER_TEXT = (
    "Whenever a creature an opponent controls with a -1/-1 counter on it dies, "
    "you may put that card onto the battlefield under your control. Do this "
    "only once each turn."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_id: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    op_name: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (idx for idx, node in enumerate(face.nodes) if node.node_id == node_id),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target = face.nodes[target_idx]
        line_text = material_line_for(target.text)
        if (
            _normalize(line_text) != _normalize(expected_text)
            and _normalize(target.text) != _normalize(expected_text)
        ):
            updated.append(face)
            continue

        target_residuals = set(target.residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in target_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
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
        new_node = OracleNode(
            node_id=target.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=target.event_condition,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=({"op": op_name, _MARKER_FIELD: 1},),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_jegantha_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Jegantha, the Wellspring",
        node_id="front:n1",
        expected_text=_JEGANTHA_COMPANION_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=JEGANTHA_COMPANION_CAPS,
        kind="static_ability",
        active_zone="outside_the_game",
        event=None,
        template_id="p2-sa-42-jegantha-companion-v1",
        op_name="p2_sa_42_jegantha_companion",
        mechanics=("companion", "deck-restriction", "cr-702-139a"),
        reason=(
            "Jegantha, the Wellspring requires companion deck validation checking "
            "unique exact mana symbols per card and the {3} sorcery special action."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Jegantha, the Wellspring",
        node_id="front:n2",
        expected_text=_JEGANTHA_MANA_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=JEGANTHA_MANA_CAPS,
        kind="mana_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-42-jegantha-mana-v1",
        op_name="p2_sa_42_jegantha_mana",
        mechanics=("mana-ability", "wubrg", "no-generic-spend"),
        reason=(
            "Jegantha, the Wellspring requires an activated mana ability producing "
            "{W}{U}{B}{R}{G} that cannot be spent to pay generic mana costs."
        ),
    )


def compile_necroskitter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Necroskitter",
        node_id="front:n2",
        expected_text=_NECROSKITTER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NECROSKITTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change.dies",
        template_id="p2-sa-42-necroskitter-dies-reanimate-v1",
        op_name="p2_sa_42_necroskitter_dies_reanimate",
        mechanics=("dies-trigger", "minus-one-counter", "opponent-reanimate"),
        reason=(
            "Necroskitter requires a dies trigger returning an opponent's creature "
            "with a -1/-1 counter to the battlefield under your control."
        ),
    )


def compile_pucas_covenant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Puca's Covenant",
        node_id="front:n1",
        expected_text=_PUCAS_COVENANT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PUCAS_COVENANT_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change.dies",
        template_id="p2-sa-42-pucas-covenant-dies-return-v1",
        op_name="p2_sa_42_pucas_covenant_dies_return",
        mechanics=("dies-trigger", "counter-qualified", "once-per-turn", "graveyard-to-hand"),
        reason=(
            "Puca's Covenant requires a once-per-turn dies trigger returning another "
            "target permanent card with MV <= counter count from graveyard to hand."
        ),
    )


def compile_slithermuse_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Slithermuse",
        node_id="front:n1",
        expected_text=_SLITHERMUSE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SLITHERMUSE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change.leaves_battlefield",
        template_id="p2-sa-42-slithermuse-ltb-draw-v1",
        op_name="p2_sa_42_slithermuse_ltb_draw",
        mechanics=("ltb-trigger", "choose-opponent", "hand-size-difference-draw"),
        reason=(
            "Slithermuse requires a leaves-the-battlefield trigger choosing an "
            "opponent on resolution and drawing the hand-size difference."
        ),
    )


def compile_subterfuge_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Subterfuge",
        node_id="front:n1",
        expected_text=_SUBTERFUGE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SUBTERFUGE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change.enters_battlefield",
        template_id="p2-sa-42-subterfuge-etb-grant-v1",
        op_name="p2_sa_42_subterfuge_etb_grant",
        mechanics=("etb-trigger", "grant-flying", "grant-combat-damage-draw"),
        reason=(
            "Subterfuge requires an ETB trigger granting flying and combat-damage "
            "player card draw to target creature until end of turn."
        ),
    )


def compile_reaper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="The Reaper, King No More",
        node_id="front:n2",
        expected_text=_REAPER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=REAPER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone_change.dies",
        template_id="p2-sa-42-reaper-dies-reanimate-v1",
        op_name="p2_sa_42_reaper_dies_reanimate",
        mechanics=("dies-trigger", "minus-one-counter", "once-per-turn", "opponent-reanimate"),
        reason=(
            "The Reaper, King No More requires a once-per-turn dies trigger putting "
            "an opponent's creature with a -1/-1 counter onto the battlefield under your control."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Jegantha, the Wellspring"}),
        compile_fn=compile_jegantha_faces,
        source="p2_wire_sa_42",
        required_capabilities=JEGANTHA_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Necroskitter"}),
        compile_fn=compile_necroskitter_faces,
        source="p2_wire_sa_42",
        required_capabilities=NECROSKITTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Puca's Covenant"}),
        compile_fn=compile_pucas_covenant_faces,
        source="p2_wire_sa_42",
        required_capabilities=PUCAS_COVENANT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Slithermuse"}),
        compile_fn=compile_slithermuse_faces,
        source="p2_wire_sa_42",
        required_capabilities=SLITHERMUSE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Subterfuge"}),
        compile_fn=compile_subterfuge_faces,
        source="p2_wire_sa_42",
        required_capabilities=SUBTERFUGE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"The Reaper, King No More"}),
        compile_fn=compile_reaper_faces,
        source="p2_wire_sa_42",
        required_capabilities=REAPER_CAPS,
    ),
)
