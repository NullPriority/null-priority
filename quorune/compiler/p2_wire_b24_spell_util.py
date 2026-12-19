"""P2 compiler face wiring for the ``p2-b24-spell-util`` instant/sorcery family.

Wires all nine cards from ``quorune.rules.p2_b24_spell_util`` via ``P2_FACE_HANDLERS``:
- Fresh Meat (``spell.token.graveyard_creatures_died_this_turn``)
- Illusionist's Gambit (``spell.combat.gambit_extra_combat_forced_redirect``)
- Unexpectedly Absent (``spell.library.tuck_nonland_beneath_top_x``)
- Aetherspouts (``spell.library.attackers_owner_top_or_bottom``)
- Animist's Awakening (``spell.library.reveal_x_lands_spell_mastery_untap``)
- Apex of Power (``spell.exile.impulse_seven_hand_ten_mana``)
- Avacyn's Judgment (``spell.damage.madness_x_divided_damage``)
- Bathe in Light (``spell.protection.radiance_shared_color_eot``)
- Benevolent Offering (``spell.token_life.offering_dual_opponent_choice``)

Every lowered node sets ``lowerable=False``, uses sorted
``capability_dependencies``, preserves any already-exact node untouched, and
fails closed via ``explicit_capabilities_gate`` when the required capability is
missing or untrusted for the active registry/profile.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FRESH_MEAT_NAME = "Fresh Meat"
ILLUSIONISTS_GAMBIT_NAME = "Illusionist's Gambit"
UNEXPECTEDLY_ABSENT_NAME = "Unexpectedly Absent"
AETHERSPOUTS_NAME = "Aetherspouts"
ANIMISTS_AWAKENING_NAME = "Animist's Awakening"
APEX_OF_POWER_NAME = "Apex of Power"
AVACYNS_JUDGMENT_NAME = "Avacyn's Judgment"
BATHE_IN_LIGHT_NAME = "Bathe in Light"
BENEVOLENT_OFFERING_NAME = "Benevolent Offering"

FRESH_MEAT_CAPABILITY = "spell.token.graveyard_creatures_died_this_turn"
ILLUSIONISTS_GAMBIT_CAPABILITY = "spell.combat.gambit_extra_combat_forced_redirect"
UNEXPECTEDLY_ABSENT_CAPABILITY = "spell.library.tuck_nonland_beneath_top_x"
AETHERSPOUTS_CAPABILITY = "spell.library.attackers_owner_top_or_bottom"
ANIMISTS_AWAKENING_CAPABILITY = "spell.library.reveal_x_lands_spell_mastery_untap"
APEX_OF_POWER_CAPABILITY = "spell.exile.impulse_seven_hand_ten_mana"
AVACYNS_JUDGMENT_CAPABILITY = "spell.damage.madness_x_divided_damage"
BATHE_IN_LIGHT_CAPABILITY = "spell.protection.radiance_shared_color_eot"
BENEVOLENT_OFFERING_CAPABILITY = "spell.token_life.offering_dual_opponent_choice"

FRESH_MEAT_DEPENDENCIES: tuple[str, ...] = (FRESH_MEAT_CAPABILITY,)
ILLUSIONISTS_GAMBIT_DEPENDENCIES: tuple[str, ...] = (ILLUSIONISTS_GAMBIT_CAPABILITY,)
UNEXPECTEDLY_ABSENT_DEPENDENCIES: tuple[str, ...] = (UNEXPECTEDLY_ABSENT_CAPABILITY,)
AETHERSPOUTS_DEPENDENCIES: tuple[str, ...] = (AETHERSPOUTS_CAPABILITY,)
ANIMISTS_AWAKENING_DEPENDENCIES: tuple[str, ...] = (ANIMISTS_AWAKENING_CAPABILITY,)
APEX_OF_POWER_DEPENDENCIES: tuple[str, ...] = (APEX_OF_POWER_CAPABILITY,)
AVACYNS_JUDGMENT_DEPENDENCIES: tuple[str, ...] = (AVACYNS_JUDGMENT_CAPABILITY,)
BATHE_IN_LIGHT_DEPENDENCIES: tuple[str, ...] = (BATHE_IN_LIGHT_CAPABILITY,)
BENEVOLENT_OFFERING_DEPENDENCIES: tuple[str, ...] = (BENEVOLENT_OFFERING_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class _NodeSpec:
    material_line: str
    kind: str
    active_zone: str
    event: str
    template_id: str
    effects: tuple[dict[str, Any], ...]
    mechanics: tuple[str, ...]
    target_schema: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class _CardWireSpec:
    face_name: str
    capability_id: str
    required_capabilities: tuple[str, ...]
    reason: str
    nodes: tuple[_NodeSpec, ...]


def _normalize_material_line(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).casefold().split())


_CARD_SPECS: tuple[_CardWireSpec, ...] = (
    _CardWireSpec(
        face_name=FRESH_MEAT_NAME,
        capability_id=FRESH_MEAT_CAPABILITY,
        required_capabilities=FRESH_MEAT_DEPENDENCIES,
        reason=(
            "Fresh Meat requires counting creatures put into the caster's graveyard "
            "from the battlefield this turn (including tokens and owned nontokens)."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "create a 3/3 green beast creature token for each creature put "
                    "into your graveyard from the battlefield this turn."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="fresh-meat-beast-tokens-v1",
                effects=({"op": "resolve_fresh_meat", "p2_b24_spell_util_version": 1},),
                mechanics=("fresh-meat-beast-tokens", "cr-111-tokens", "cr-700-4-dies"),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=ILLUSIONISTS_GAMBIT_NAME,
        capability_id=ILLUSIONISTS_GAMBIT_CAPABILITY,
        required_capabilities=ILLUSIONISTS_GAMBIT_DEPENDENCIES,
        reason=(
            "Illusionist's Gambit requires declare-blockers timing on an opponent's turn, "
            "removing/untapping attackers, and scheduling a forced additional combat phase."
        ),
        nodes=(
            _NodeSpec(
                material_line="cast this spell only during the declare blockers step on an opponent's turn.",
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="illusionists-gambit-timing-v1",
                effects=({"op": "can_cast_illusionists_gambit", "p2_b24_spell_util_version": 1},),
                mechanics=("illusionists-gambit-timing", "cr-509-declare-blockers-step"),
            ),
            _NodeSpec(
                material_line=(
                    "remove all attacking creatures from combat and untap them. after this phase, "
                    "there is an additional combat phase. each of those creatures attacks that combat "
                    "if able. they can't attack you or planeswalkers you control that combat."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="illusionists-gambit-extra-combat-v1",
                effects=({"op": "resolve_illusionists_gambit", "p2_b24_spell_util_version": 1},),
                mechanics=(
                    "illusionists-gambit-extra-combat",
                    "cr-506-4-remove-from-combat",
                    "cr-508-1d-attack-requirements",
                ),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=UNEXPECTEDLY_ABSENT_NAME,
        capability_id=UNEXPECTEDLY_ABSENT_CAPABILITY,
        required_capabilities=UNEXPECTEDLY_ABSENT_DEPENDENCIES,
        reason=(
            "Unexpectedly Absent requires tucking a target nonland permanent beneath "
            "the top X cards of its owner's library (clamped for X=0 and small libraries)."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "put target nonland permanent into its owner's library just beneath "
                    "the top x cards of that library."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="unexpectedly-absent-tuck-x-v1",
                effects=({"op": "resolve_unexpectedly_absent", "p2_b24_spell_util_version": 1},),
                target_schema={"kind": "nonland_permanent", "count": 1},
                mechanics=("unexpectedly-absent-tuck-x", "cr-401-library"),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=AETHERSPOUTS_NAME,
        capability_id=AETHERSPOUTS_CAPABILITY,
        required_capabilities=AETHERSPOUTS_DEPENDENCIES,
        reason=(
            "Aetherspouts requires APNAP owner-chosen top/bottom library placement "
            "for attacking creatures with hidden relative ordering."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "for each attacking creature, its owner puts it on their choice "
                    "of the top or bottom of their library."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="aetherspouts-owner-top-bottom-v1",
                effects=({"op": "resolve_aetherspouts", "p2_b24_spell_util_version": 1},),
                mechanics=("aetherspouts-owner-top-bottom", "cr-101-4-apnap", "cr-401-library"),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=ANIMISTS_AWAKENING_NAME,
        capability_id=ANIMISTS_AWAKENING_CAPABILITY,
        required_capabilities=ANIMISTS_AWAKENING_DEPENDENCIES,
        reason=(
            "Animist's Awakening requires revealing top X cards, putting lands onto "
            "the battlefield tapped (untapped if spell mastery), and bottoming the rest "
            "in a random order without triggering shuffle events."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "reveal the top x cards of your library. put all land cards from among them "
                    "onto the battlefield tapped and the rest on the bottom of your library in a random order."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="animists-awakening-reveal-x-v1",
                effects=({"op": "resolve_animists_awakening", "p2_b24_spell_util_version": 1},),
                mechanics=("animists-awakening-reveal-x", "cr-401-library"),
            ),
            _NodeSpec(
                material_line=(
                    "spell mastery — if there are two or more instant and/or sorcery cards "
                    "in your graveyard, untap those lands."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="animists-awakening-spell-mastery-v1",
                effects=({"op": "animists_awakening_spell_mastery", "p2_b24_spell_util_version": 1},),
                mechanics=("animists-awakening-spell-mastery", "cr-207-2c-ability-word"),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=APEX_OF_POWER_NAME,
        capability_id=APEX_OF_POWER_CAPABILITY,
        required_capabilities=APEX_OF_POWER_DEPENDENCIES,
        reason=(
            "Apex of Power requires exiling the top seven cards castable until end of turn "
            "and adding ten mana of one color only if cast from hand."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "exile the top seven cards of your library. until end of turn, "
                    "you may cast spells from among them."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="apex-of-power-exile-seven-v1",
                effects=({"op": "resolve_apex_of_power_exile", "p2_b24_spell_util_version": 1},),
                mechanics=("apex-of-power-exile-seven", "cr-406-exile"),
            ),
            _NodeSpec(
                material_line="if this spell was cast from your hand, add ten mana of any one color.",
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="apex-of-power-hand-mana-v1",
                effects=({"op": "resolve_apex_of_power_mana", "p2_b24_spell_util_version": 1},),
                mechanics=("apex-of-power-hand-mana", "cr-106-mana"),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=AVACYNS_JUDGMENT_NAME,
        capability_id=AVACYNS_JUDGMENT_CAPABILITY,
        required_capabilities=AVACYNS_JUDGMENT_DEPENDENCIES,
        reason=(
            "Avacyn's Judgment requires madness {X}{R} discard-to-exile casting and "
            "divided damage preserving original division on partial fizzle."
        ),
        nodes=(
            _NodeSpec(
                material_line="madness {x}{r}",
                kind="keyword_ability",
                active_zone="hand",
                event="zone.change",
                template_id="avacyns-judgment-madness-x-r-v1",
                effects=({"op": "madness_discard_to_exile", "p2_b24_spell_util_version": 1},),
                mechanics=("avacyns-judgment-madness", "cr-702-35-madness"),
            ),
            _NodeSpec(
                material_line=(
                    "avacyn's judgment deals 2 damage divided as you choose among any number of targets. "
                    "if this spell's madness cost was paid, it deals x damage divided as you choose among "
                    "those permanents and/or players instead."
                ),
                kind="replacement_effect",
                active_zone="stack",
                event="replace",
                template_id="avacyns-judgment-divided-damage-v1",
                effects=({"op": "resolve_avacyns_judgment", "p2_b24_spell_util_version": 1},),
                mechanics=(
                    "avacyns-judgment-divided-damage",
                    "cr-601-2d-divided-damage",
                    "cr-614-replacement-effects",
                ),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=BATHE_IN_LIGHT_NAME,
        capability_id=BATHE_IN_LIGHT_CAPABILITY,
        required_capabilities=BATHE_IN_LIGHT_DEPENDENCIES,
        reason=(
            "Bathe in Light requires radiance protection granting checked on resolution "
            "with single-target fizzle and colorless non-sharing."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "radiance — choose a color. target creature and each other creature that "
                    "shares a color with it gain protection from the chosen color until end of turn."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="bathe-in-light-radiance-protection-v1",
                effects=({"op": "resolve_bathe_in_light", "p2_b24_spell_util_version": 1},),
                target_schema={"kind": "creature", "count": 1},
                mechanics=(
                    "bathe-in-light-radiance",
                    "cr-702-16-protection",
                    "cr-207-2c-ability-word",
                ),
            ),
        ),
    ),
    _CardWireSpec(
        face_name=BENEVOLENT_OFFERING_NAME,
        capability_id=BENEVOLENT_OFFERING_CAPABILITY,
        required_capabilities=BENEVOLENT_OFFERING_DEPENDENCIES,
        reason=(
            "Benevolent Offering requires two sequential non-target opponent choices "
            "creating Spirit tokens before counting creatures for life gain with no SBAs between."
        ),
        nodes=(
            _NodeSpec(
                material_line=(
                    "choose an opponent. you and that player each create three "
                    "1/1 white spirit creature tokens with flying."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="benevolent-offering-tokens-v1",
                effects=({"op": "resolve_benevolent_offering_tokens", "p2_b24_spell_util_version": 1},),
                mechanics=("benevolent-offering-tokens", "cr-111-tokens"),
            ),
            _NodeSpec(
                material_line=(
                    "choose an opponent. you gain 2 life for each creature you control "
                    "and that player gains 2 life for each creature they control."
                ),
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="benevolent-offering-life-v1",
                effects=({"op": "resolve_benevolent_offering_life", "p2_b24_spell_util_version": 1},),
                mechanics=("benevolent-offering-life", "cr-704-3-sba-timing"),
            ),
        ),
    ),
)

CARD_SPECS_BY_NAME: dict[str, _CardWireSpec] = {spec.face_name: spec for spec in _CARD_SPECS}


def _make_face_compiler(spec: _CardWireSpec) -> Any:
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        updated: list[OracleFaceIR] = []
        for face in faces:
            if face.face_name != spec.face_name or len(face.nodes) != len(spec.nodes):
                updated.append(face)
                continue
            lines_match = all(
                _normalize_material_line(material_line_for, node.text) == node_spec.material_line
                for node, node_spec in zip(face.nodes, spec.nodes)
            )
            if not lines_match:
                updated.append(face)
                continue

            gate = explicit_capabilities_gate(
                spec.required_capabilities,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            residuals: list[Any] = []
            lowered_nodes: list[OracleNode] = []

            for node, node_spec in zip(face.nodes, spec.nodes):
                # Preserve any already-exact node verbatim.
                if not node.residual_ids and node.exact:
                    lowered_nodes.append(node)
                    continue
                span = SourceSpan(node.span.start, node.span.end, node.span.line)
                text = face.oracle_text[span.start:span.end]
                blocked = (
                    (
                        append_residual(
                            residuals,
                            kind="dependency_contract",
                            text=text,
                            span=span,
                            reason=spec.reason,
                            blockers=gate.blockers,
                        ),
                    )
                    if gate.blockers
                    else ()
                )
                lowered_nodes.append(
                    OracleNode(
                        node_id=node.node_id,
                        kind=node_spec.kind,
                        text=text,
                        span=span,
                        active_zone=node_spec.active_zone,
                        event=node_spec.event,
                        # Dedicated P2 rules helper semantics; not a generic SemanticProgram op.
                        lowerable=False,
                        exact=not blocked,
                        template_id=node_spec.template_id,
                        effects=node_spec.effects,
                        target_schema=dict(node_spec.target_schema) if node_spec.target_schema is not None else None,
                        mechanics=node_spec.mechanics,
                        residual_ids=blocked,
                        capability_dependencies=gate.capabilities,
                        capability_closure=closure.reachable if closure else (),
                        capability_profile=closure.profile if closure else None,
                        capability_fingerprint=closure.fingerprint if closure else None,
                    )
                )

            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(lowered_nodes),
                    residuals=tuple(residuals),
                )
            )
        return tuple(updated)

    _compile.__name__ = (
        "compile_"
        + spec.face_name.lower().replace("'", "").replace(" ", "_")
        + "_faces"
    )
    return _compile


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    P2FaceHandler(
        face_names=frozenset({spec.face_name}),
        compile_fn=_make_face_compiler(spec),
        required_capabilities=spec.required_capabilities,
    )
    for spec in _CARD_SPECS
)

__all__ = [
    "AETHERSPOUTS_CAPABILITY",
    "AETHERSPOUTS_DEPENDENCIES",
    "AETHERSPOUTS_NAME",
    "ANIMISTS_AWAKENING_CAPABILITY",
    "ANIMISTS_AWAKENING_DEPENDENCIES",
    "ANIMISTS_AWAKENING_NAME",
    "APEX_OF_POWER_CAPABILITY",
    "APEX_OF_POWER_DEPENDENCIES",
    "APEX_OF_POWER_NAME",
    "AVACYNS_JUDGMENT_CAPABILITY",
    "AVACYNS_JUDGMENT_DEPENDENCIES",
    "AVACYNS_JUDGMENT_NAME",
    "BATHE_IN_LIGHT_CAPABILITY",
    "BATHE_IN_LIGHT_DEPENDENCIES",
    "BATHE_IN_LIGHT_NAME",
    "BENEVOLENT_OFFERING_CAPABILITY",
    "BENEVOLENT_OFFERING_DEPENDENCIES",
    "BENEVOLENT_OFFERING_NAME",
    "CARD_SPECS_BY_NAME",
    "FRESH_MEAT_CAPABILITY",
    "FRESH_MEAT_DEPENDENCIES",
    "FRESH_MEAT_NAME",
    "ILLUSIONISTS_GAMBIT_CAPABILITY",
    "ILLUSIONISTS_GAMBIT_DEPENDENCIES",
    "ILLUSIONISTS_GAMBIT_NAME",
    "P2_FACE_HANDLERS",
    "UNEXPECTEDLY_ABSENT_CAPABILITY",
    "UNEXPECTEDLY_ABSENT_DEPENDENCIES",
    "UNEXPECTEDLY_ABSENT_NAME",
]
