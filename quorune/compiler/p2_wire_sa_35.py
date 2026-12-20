"""P2 face-handler wiring for Stage A ``sa-35`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Lorehold Archivist (front:n2 residual wired; Lorehold Archivist:n1 First strike preserved)
- Restore Relic (Restore Relic:n1 residual wired)
- Muddle, the Ever-Changing (front:n1 residual wired)
- Nev, the Practical Dean (front:n2 residual wired; front:n1 trample static preserved)
- Prismari Pianist (front:n1 residual wired)
- Quintorius, Loremaster (front:n2 and front:n3 residuals wired; front:n1 Vigilance preserved)
- Mana Bloom (already 100% exact in oracle_ir; NO handler registered)"""

from __future__ import annotations

from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler

LOREHOLD_ARCHIVIST_CAPABILITY = "trigger.upkeep.if_gy_artifact_or_creature_3_become_prepared"
RESTORE_RELIC_CAPABILITY = "spell.graveyard.exile_artifact_or_creature_token_copy"
MUDDLE_CAPABILITY = "trigger.spell_cast.become_copy_nonlegendary_with_myriad"
NEV_CAPABILITY = "trigger.first_x_spell_cast.put_x_plus1_counters"
PRISMARI_PIANIST_CAPABILITY = "trigger.spell_cast.elemental_token_scaled_mv5"
QUINTORIUS_END_STEP_CAPABILITY = "trigger.end_step.exile_gy_noncreature_nonland_create_spirit"
QUINTORIUS_ACTIVATED_CAPABILITY = "activated.linked_exile_free_cast_library_bottom"
LOREHOLD_ARCHIVIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            LOREHOLD_ARCHIVIST_CAPABILITY,
            "trigger.condition.fixed_public_state",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
RESTORE_RELIC_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RESTORE_RELIC_CAPABILITY,
            "card.exile.public_graveyard_token_copy",
        }
    )
)
MUDDLE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MUDDLE_CAPABILITY,
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "token.copy.optional_controlled_set",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
NEV_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEV_CAPABILITY,
            "counter.producer.dynamic_self_entry",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
PRISMARI_PIANIST_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PRISMARI_PIANIST_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
QUINTORIUS_END_STEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            QUINTORIUS_END_STEP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)
QUINTORIUS_ACTIVATED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            QUINTORIUS_ACTIVATED_CAPABILITY,
            "activation.selected_zone_change.fixed",
            "zone.library_bottom.resolving_spell",
        }
    )
)
QUINTORIUS_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(QUINTORIUS_END_STEP_CAPS) | set(QUINTORIUS_ACTIVATED_CAPS))
)
_MARKER_FIELD = "p2_sa_35_version"
_LOREHOLD_ARCHIVIST_TEXT = (
    "At the beginning of your upkeep, if there are three or more artifact and/or "
    "creature cards in your graveyard, this creature becomes prepared. "
    "(While it's prepared, you may cast a copy of its spell. Doing so unprepares it.)"
)
_RESTORE_RELIC_TEXT = (
    "Exile target artifact or creature card from your graveyard. "
    "Create a token that's a copy of it."
)
_MUDDLE_TEXT = (
    "Whenever you cast an instant or sorcery spell, Muddle becomes a copy of up to "
    "one target nonlegendary creature you control until end of turn, except it has myriad. "
    "(Whenever it attacks, for each opponent other than defending player, you may create "
    "a token copy that's tapped and attacking that player or a planeswalker they control. "
    "Exile the tokens at end of combat.)"
)
_NEV_TEXT = (
    "Whenever you cast your first spell with {X} in its mana cost each turn, "
    "put X +1/+1 counters on Nev."
)
_PRISMARI_PIANIST_TEXT = (
    "Whenever you cast an instant or sorcery spell, create a 1/1 blue and red "
    "Elemental creature token. If that spell's mana value is 5 or greater, "
    "create three of those tokens instead."
)
_QUINTORIUS_END_STEP_TEXT = (
    "At the beginning of your end step, exile target noncreature, nonland card "
    "from your graveyard. Create a 3/2 red and white Spirit creature token."
)
_QUINTORIUS_ACTIVATED_TEXT = (
    "{1}{R}{W}, {T}, Sacrifice a Spirit: Choose target card exiled with Quintorius. "
    "You may cast that card this turn without paying its mana cost. If that spell "
    "would be put into a graveyard, put it on the bottom of its owner's library instead."
)

_LOREHOLD_ARCHIVIST_HANDLER = build_face_handler(
    'Lorehold Archivist',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.begin',
            template_id='p2-sa-35-lorehold-archivist-upkeep-prepare-v1',
            effects=({"op": 'p2_sa_35_lorehold_archivist_upkeep_prepare', _MARKER_FIELD: 1},),
            capability_deps=LOREHOLD_ARCHIVIST_CAPS,
            mechanics=('prepared', 'intervening-if', 'cr-603-handling-triggered-abilities'),
            reason='Lorehold Archivist requires intervening-if upkeep trigger to become prepared.',
            exact_text=_LOREHOLD_ARCHIVIST_TEXT,
            node_id='Lorehold Archivist:n2',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    required_capabilities=LOREHOLD_ARCHIVIST_CAPS,
)

_RESTORE_RELIC_HANDLER = build_face_handler(
    'Restore Relic',
    (
        NodeWireSpec(
            kind='spell_ability',
            active_zone='stack',
            event='resolve',
            template_id='p2-sa-35-restore-relic-token-copy-v1',
            effects=({"op": 'p2_sa_35_restore_relic_token_copy', _MARKER_FIELD: 1},),
            capability_deps=RESTORE_RELIC_CAPS,
            mechanics=('graveyard-exile', 'token-copy', 'cr-707-copying-objects'),
            reason='Restore Relic requires exiling target artifact/creature card from graveyard and creating a token copy.',
            exact_text=_RESTORE_RELIC_TEXT,
            node_id='Restore Relic:n1',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    required_capabilities=RESTORE_RELIC_CAPS,
)

_MUDDLE_HANDLER = build_face_handler(
    'Muddle, the Ever-Changing',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-35-muddle-copy-myriad-v1',
            effects=({"op": 'p2_sa_35_muddle_copy_myriad', _MARKER_FIELD: 1},),
            capability_deps=MUDDLE_CAPS,
            mechanics=('copy-effect', 'myriad', 'cr-707-copying-objects', 'cr-702-116-myriad'),
            reason='Muddle, the Ever-Changing requires spell-cast trigger to become a copy with myriad until end of turn.',
            exact_text=_MUDDLE_TEXT,
            node_id='front:n1',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    required_capabilities=MUDDLE_CAPS,
)

_NEV_HANDLER = build_face_handler(
    'Nev, the Practical Dean',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-35-nev-first-x-spell-counters-v1',
            effects=({"op": 'p2_sa_35_nev_first_x_spell_counters', _MARKER_FIELD: 1},),
            capability_deps=NEV_CAPS,
            mechanics=('x-spell-watcher', 'plus-one-counters', 'cr-107-3-x-costs'),
            reason='Nev, the Practical Dean requires first-X-spell-each-turn trigger placing X +1/+1 counters.',
            exact_text=_NEV_TEXT,
            node_id='front:n2',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    required_capabilities=NEV_CAPS,
)

_PRISMARI_PIANIST_HANDLER = build_face_handler(
    'Prismari Pianist',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='spell.cast',
            template_id='p2-sa-35-prismari-pianist-elementals-v1',
            effects=({"op": 'p2_sa_35_prismari_pianist_elementals', _MARKER_FIELD: 1},),
            capability_deps=PRISMARI_PIANIST_CAPS,
            mechanics=('spell-cast-token', 'mana-value-scaling', 'cr-202-3-mana-value'),
            reason='Prismari Pianist requires spell-cast trigger creating 1 or 3 Elemental tokens scaled on mana value >= 5.',
            exact_text=_PRISMARI_PIANIST_TEXT,
            node_id='front:n1',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    required_capabilities=PRISMARI_PIANIST_CAPS,
)

_QUINTORIUS_HANDLER = build_face_handler(
    'Quintorius, Loremaster',
    (
        NodeWireSpec(
            kind='triggered_ability',
            active_zone='battlefield',
            event='step.begin',
            template_id='p2-sa-35-quintorius-end-step-exile-spirit-v1',
            effects=({"op": 'p2_sa_35_quintorius_end_step_exile_spirit', _MARKER_FIELD: 1},),
            capability_deps=QUINTORIUS_END_STEP_CAPS,
            mechanics=('linked-exile', 'token-creation', 'cr-607-linked-abilities'),
            reason='Quintorius, Loremaster requires end-step linked exile trigger creating a 3/2 Spirit token.',
            exact_text=_QUINTORIUS_END_STEP_TEXT,
            node_id='front:n2',
        ),
        NodeWireSpec(
            kind='activated_ability',
            active_zone='battlefield',
            event='activate',
            template_id='p2-sa-35-quintorius-linked-free-cast-bottom-v1',
            effects=({"op": 'p2_sa_35_quintorius_linked_free_cast_bottom', _MARKER_FIELD: 1},),
            capability_deps=QUINTORIUS_ACTIVATED_CAPS,
            mechanics=('linked-exile', 'free-cast', 'replacement-effect', 'cr-607-linked-abilities', 'cr-614-replacement-effects'),
            reason='Quintorius, Loremaster requires linked exile free-cast activation with bottom-of-library replacement.',
            exact_text=_QUINTORIUS_ACTIVATED_TEXT,
            node_id='front:n3',
        ),
    ),
    source="p2_wire_sa_35",
    require_siblings_exact=False,
    require_all_specs_matched=False,
    required_capabilities=QUINTORIUS_ALL_CAPS,
)

compile_lorehold_archivist_faces = _LOREHOLD_ARCHIVIST_HANDLER.compile_fn
compile_restore_relic_faces = _RESTORE_RELIC_HANDLER.compile_fn
compile_muddle_faces = _MUDDLE_HANDLER.compile_fn
compile_nev_faces = _NEV_HANDLER.compile_fn
compile_prismari_pianist_faces = _PRISMARI_PIANIST_HANDLER.compile_fn
compile_quintorius_faces = _QUINTORIUS_HANDLER.compile_fn

P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    _LOREHOLD_ARCHIVIST_HANDLER,
    _RESTORE_RELIC_HANDLER,
    _MUDDLE_HANDLER,
    _NEV_HANDLER,
    _PRISMARI_PIANIST_HANDLER,
    _QUINTORIUS_HANDLER,
)

__all__ = [
    "LOREHOLD_ARCHIVIST_CAPABILITY",
    "LOREHOLD_ARCHIVIST_CAPS",
    "MUDDLE_CAPABILITY",
    "MUDDLE_CAPS",
    "NEV_CAPABILITY",
    "NEV_CAPS",
    "P2_FACE_HANDLERS",
    "PRISMARI_PIANIST_CAPABILITY",
    "PRISMARI_PIANIST_CAPS",
    "QUINTORIUS_ACTIVATED_CAPABILITY",
    "QUINTORIUS_ACTIVATED_CAPS",
    "QUINTORIUS_ALL_CAPS",
    "QUINTORIUS_END_STEP_CAPABILITY",
    "QUINTORIUS_END_STEP_CAPS",
    "RESTORE_RELIC_CAPABILITY",
    "RESTORE_RELIC_CAPS",
    "compile_lorehold_archivist_faces",
    "compile_muddle_faces",
    "compile_nev_faces",
    "compile_prismari_pianist_faces",
    "compile_quintorius_faces",
    "compile_restore_relic_faces",
]
