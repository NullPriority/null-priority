"""Source-spanned lowering of closed optional Gift spell compositions."""

from ..characteristic_evaluation import type_parts
from ..gift_card_model import (
    GIFT_CARD_CAPABILITY, GIFT_CARD_COST_FIELD, GIFT_CARD_PRICE, GIFT_CARD_TEMPLATE, GiftKind,
)
from ..linked_exile_return_model import LINKED_EXILE_RETURN_MECHANIC
from ..native_rules import native
from ..rules.all_player_turn_rules import CONTROLLER_TURN_HEXPROOF_CAPABILITY
from ..rules.fixed_resolution_characteristic_shapes import FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY
from ..rules.gift_card_spells import (
    GIFT_DESTRUCTION_DEPENDENCIES, GIFT_DESTRUCTION_TEMPLATE, gift_protection_effects,
    gift_destruction_cost_schema, gift_destruction_target_schema, gift_destruction_effect,
)
from ..rules.gift_counter_spells import (
    GIFT_COUNTER_DEPENDENCIES, GIFT_COUNTER_TEMPLATE, gift_counter_cost_schema,
    gift_counter_effect, gift_counter_target_schema,
)
from ..rules.gift_fish_spells import (
    GIFT_FISH_COUNTER_RETURN_DEPENDENCIES, GIFT_FISH_COUNTER_RETURN_TEMPLATE, GIFT_FISH_COUNTER_RETURN_VERSION,
    GIFT_FISH_DEPENDENCIES, GIFT_FISH_TEMPLATE, gift_bounce_effect, gift_fish_cost_schema,
    gift_fish_counter_return_effects, gift_fish_target_schema,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_GIFT_LINE = "gift a card"
_PROTECTION_LINE = (
    "you and permanents you control gain hexproof until end of turn. "
    "if the gift was promised, permanents you control also gain indestructible until end of turn."
)


_FISH_LINE = "gift a tapped fish"
_BOUNCE_LINE = (
    "return target creature an opponent controls to its owner's hand. "
    "if the gift was promised, instead return target nonland permanent an opponent controls to its owner's hand."
)


_COUNTER_RETURN_LINE = (
    "exile target nontoken creature. if the gift wasn't promised, return that card to the battlefield "
    "under its owner's control with a +1/+1 counter on it at the beginning of the next end step."
)


_COUNTER_LINE = "counter target creature spell. if the gift was promised, instead counter target spell."


_GRAVEYARD_LIMITS_LINE = (
    "return up to two target creature cards each with mana value 2 or less from your graveyard to the battlefield. "
    "if the gift was promised, instead return up to three target creature cards each with mana value 2 or less "
    "from your graveyard to the battlefield."
)


_RETURN_COPY_LINE = (
    "return target creature card from your graveyard to the battlefield. then if the gift was promised "
    "and that creature isn't legendary, create a token that's a copy of that creature, except it's 1/1."
)


_SWEEP_RETURN_LINE = (
    "destroy all creatures. if the gift was promised, return a creature card put into your graveyard "
    "this way to the battlefield under your control."
)


_GREED_LINE = (
    "target opponent sacrifices a creature with the greatest power among creatures they control. "
    "if the gift was promised, return target creature card from your graveyard to your hand."
)


def _gift_spell_form(keyword, body):
    if (keyword == _GIFT_LINE
            and native.GraveyardReturnChoiceCompiler.gift_owned_permanent_hand_return_text(body) is True):
        from ..rules import gift_graveyard_spells as graveyard

        return (graveyard.PERMANENT_HAND_RETURN_TEMPLATE, graveyard.permanent_hand_return_effects(),
                graveyard.permanent_hand_return_targets(False), graveyard.permanent_hand_return_cost(),
                ("cr-115-targets", "return-to-owner-hand"), graveyard.PERMANENT_HAND_RETURN_DEPENDENCIES)
    if keyword == _GIFT_LINE and native.DestructionShapes.gift_card_destruction_text(body):
        return (GIFT_DESTRUCTION_TEMPLATE, (gift_destruction_effect(False),), gift_destruction_target_schema(False),
                gift_destruction_cost_schema(), ("destroy", "cr-115-targets"), GIFT_DESTRUCTION_DEPENDENCIES)
    if keyword == _GIFT_LINE and body == _GREED_LINE:
        from ..rules import gift_graveyard_spells as graveyard

        return (graveyard.GREED_TEMPLATE, graveyard.greed_effects(), graveyard.greed_target_schema(False),
                graveyard.greed_cost_schema(), ("cr-115-targets", "fixed-affected-player-sacrifice", "return-to-owner-hand"),
                graveyard.greed_capabilities())
    if keyword == _GIFT_LINE and body == _SWEEP_RETURN_LINE:
        from ..rules import gift_graveyard_spells as graveyard

        return (graveyard.SWEEP_RETURN_TEMPLATE, (graveyard.sweep_return_base_effect(),), None,
                graveyard.sweep_return_cost_schema(), ("destroy",), graveyard.SWEEP_RETURN_DEPENDENCIES)
    if keyword == _GIFT_LINE and body == _RETURN_COPY_LINE:
        from ..rules import gift_graveyard_spells as graveyard

        return (graveyard.RETURN_COPY_TEMPLATE, (graveyard.return_copy_base_effect(),), graveyard.return_copy_target_schema(),
                graveyard.return_copy_cost_schema(), ("cr-115-targets", "fixed-target-reanimation"), graveyard.RETURN_COPY_DEPENDENCIES)
    if keyword == _GIFT_LINE and body == _GRAVEYARD_LIMITS_LINE:
        from ..rules import gift_graveyard_spells as graveyard

        return (graveyard.TEMPLATE, graveyard.effects(), graveyard.target_schema(False), graveyard.cost_schema(),
                ("cr-115-targets", "fixed-target-reanimation", "fixed-target-reanimation-set"), graveyard.DEPENDENCIES)
    if keyword == _GIFT_LINE and body == _COUNTER_LINE:
        return (
            GIFT_COUNTER_TEMPLATE, (gift_counter_effect(),), gift_counter_target_schema(False), gift_counter_cost_schema(),
            ("counter", "cr-115-targets"), GIFT_COUNTER_DEPENDENCIES,
        )
    if keyword == _GIFT_LINE and body == _PROTECTION_LINE:
        return (
            GIFT_CARD_TEMPLATE, gift_protection_effects(), None, {GIFT_CARD_COST_FIELD: dict(GIFT_CARD_PRICE)},
            ("cr-611-continuous-effects", "hexproof"),
            (GIFT_CARD_CAPABILITY, CONTROLLER_TURN_HEXPROOF_CAPABILITY, FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY,
             "target.protection.hexproof_permanent"),
        )
    if keyword == _FISH_LINE and body == _BOUNCE_LINE:
        return (
            GIFT_FISH_TEMPLATE, (gift_bounce_effect(),), gift_fish_target_schema(False), gift_fish_cost_schema(),
            ("cr-115-targets", "return-to-hand"), GIFT_FISH_DEPENDENCIES,
        )
    if keyword == _FISH_LINE and body == _COUNTER_RETURN_LINE:
        version = GIFT_FISH_COUNTER_RETURN_VERSION
        return (
            GIFT_FISH_COUNTER_RETURN_TEMPLATE, gift_fish_counter_return_effects(),
            gift_fish_target_schema(False, version=version), gift_fish_cost_schema(version=version),
            ("cr-115-targets", "cr-122-counters", LINKED_EXILE_RETURN_MECHANIC),
            GIFT_FISH_COUNTER_RETURN_DEPENDENCIES,
        )
    return None


def compile_gift_card_face(*, record, face_id, face_name, oracle_text, material_rows,
                           capability_registry, capability_profile, residuals):
    from .gift_extra_turn_spells import compile_gift_extra_turn_face

    extra_turn = compile_gift_extra_turn_face(
        record=record, face_id=face_id, face_name=face_name, oracle_text=oracle_text, material_rows=material_rows,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if extra_turn is not None:
        return extra_turn
    if record.layout != "normal" or record.faces or len(material_rows) != 2:
        return None
    types, _, _ = type_parts(record.type_line)
    if not {"instant", "sorcery"}.intersection(types):
        return None
    first, second = material_rows
    keyword = " ".join(first[1].casefold().split()).removesuffix(".")
    body = " ".join(second[1].casefold().replace("’", "'").split())
    form = _gift_spell_form(keyword, body)
    if form is None:
        return None
    template, effects, targets, cost, mechanics, dependencies = form
    gate = explicit_capabilities_gate(
        dependencies, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    span = SourceSpan(first[2].start, second[2].end, first[2].line)
    residual_ids = (
        (append_residual(residuals, kind="dependency_contract", text=oracle_text, span=span,
                         reason="The Gift spell requires current declaration and complete resolution authority",
                         blockers=gate.blockers),)
        if gate.blockers else ()
    )
    node = OracleNode(
        node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text, span=span,
        active_zone="stack", event="resolve", lowerable=True, exact=not residual_ids,
        template_id=template, effects=effects, target_schema=targets, mechanics=mechanics, cost=cost,
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,
        capability_fingerprint=gate.closure.fingerprint if gate.closure else None,
    )
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text,
        nodes=(node,), residuals=tuple(residuals),
    )


# CR 702.174b: On a permanent, the second ability represented by gift is
# "When this permanent enters, if its gift cost was paid, [effect]."
PERMANENT_GIFT_ETB_TEMPLATE = "gift-permanent-etb-conditional-v1"
PERMANENT_GIFT_COST_FIELD = "gift_permanent_promise"
PERMANENT_GIFT_ETB_CONDITION = {"field": "gift_cost_paid", "op": "truthy", "value": True}
_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_GIFT_KEYWORD_KINDS: dict[str, GiftKind] = {
    f"gift {kind.value.casefold()}": kind for kind in GiftKind
}
_GIFT_KIND_EFFECT_TEXT: dict[GiftKind, str] = {
    GiftKind.CARD: "the chosen player draws a card.",
    GiftKind.FOOD: "the chosen player creates a Food token.",
    GiftKind.FISH: "the chosen player creates a tapped 1/1 blue Fish creature token.",
    GiftKind.EXTRA_TURN: "the chosen player takes an extra turn after this one.",
    GiftKind.TREASURE: "the chosen player creates a Treasure token.",
    GiftKind.OCTOPUS: "the chosen player creates an 8/8 blue Octopus creature token.",
}


def gift_kind_from_keyword_line(keyword_line: object) -> GiftKind | None:
    """Parse one closed CR 702.174d-i Gift keyword line, or return None."""
    if type(keyword_line) is not str:
        return None
    normalized = " ".join(keyword_line.casefold().split()).removesuffix(".")
    return _GIFT_KEYWORD_KINDS.get(normalized)


def permanent_gift_etb_effect(kind: GiftKind) -> dict:
    """Build the closed recipient effect descriptor for a permanent Gift ETB trigger."""
    from ..fixed_token_production import (
        fixed_creature_token_characteristics, fixed_ordinary_token_name,
        food_token_effect, treasure_token_effect,
    )

    if not isinstance(kind, GiftKind):
        raise ValueError("Unsupported Gift kind for permanent ETB trigger")
    recipient = "$gift_recipient"
    if kind is GiftKind.CARD:
        return {"op": "draw", "player": recipient, "count": 1, "private": True}
    if kind is GiftKind.EXTRA_TURN:
        return {"op": "extra_turn", "player": recipient, "source": "$source"}
    if kind in (GiftKind.FOOD, GiftKind.TREASURE):
        token = food_token_effect if kind is GiftKind.FOOD else treasure_token_effect
        return {**token(1), "controller": recipient}
    species, size = {GiftKind.FISH: ("Fish", "1"), GiftKind.OCTOPUS: ("Octopus", "8")}[kind]
    return {
        "op": "create_token",
        "controller": recipient,
        "name": fixed_ordinary_token_name(species),
        "quantity": 1,
        **({"tapped": True} if kind is GiftKind.FISH else {}),
        "characteristics": fixed_creature_token_characteristics(("Creature",), species, ["U"], size, size),
    }


GIFT_ENTRY_DESTROY_CAPABILITY = "trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment"
GIFT_ENTRY_DESTROY_TEMPLATE = "gift-promised-opposing-permanent-destruction-v1"
_GIFT_DESTROY_BODY = "Destroy target artifact or enchantment an opponent controls."


def _promised_entry_destruction(*, node_id, record, text, span, capability_registry, capability_profile, residuals):
    # The promise is one paid fact. Its recipient and the destruction target are independent.
    if (text.casefold() != "when this creature enters, if the gift was promised, " + _GIFT_DESTROY_BODY.casefold()
            or "creature" not in type_parts(record.type_line)[0]
            or not any(line.split(" (", 1)[0].casefold() == _GIFT_LINE
                       for line in record.oracle_text.splitlines())):
        return None
    from .destruction_templates import targeted_destruction_effect_template
    from ..rules.destruction_regeneration_capability_shapes import targeted_destruction_node_capabilities

    destruction = targeted_destruction_effect_template(_GIFT_DESTROY_BODY)
    if destruction is None:
        return None
    dependencies = targeted_destruction_node_capabilities(
        effects=destruction.effects, target_schema=destruction.target_schema, mechanic_ids=destruction.mechanics,
    )
    if not dependencies:
        return None
    gate = explicit_capabilities_gate(
        (GIFT_ENTRY_DESTROY_CAPABILITY, GIFT_CARD_CAPABILITY, "trigger.event.normalized_zone_change",
         "trigger.placement.apnap", *dependencies),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=text, span=span,
        reason="Promised Gift entry destruction requires trusted payment, entry and targeting",
        blockers=gate.blockers,
    ),) if gate.blockers and residuals is not None else ()
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=text, span=span, active_zone="battlefield",
        event="permanent.enter.self", event_condition=dict(PERMANENT_GIFT_ETB_CONDITION),
        lowerable=True, exact=not gate.blockers, template_id=GIFT_ENTRY_DESTROY_TEMPLATE,
        effects=destruction.effects, target_schema=destruction.target_schema,
        mechanics=("cr-603-handling-triggered-abilities", *destruction.mechanics),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,
        capability_fingerprint=gate.closure.fingerprint if gate.closure else None,
    )


def compile_permanent_gift_etb_trigger_node(
    *, node_id: str, record, keyword_line: str, span: SourceSpan,
    capability_registry=None, capability_profile=None, residuals=None,
) -> OracleNode | None:
    """Lower the CR 702.174b conditional ETB trigger for a permanent with Gift.

    Returns ``None`` for non-permanent cards or unrecognized Gift keyword lines
    so callers fail closed instead of inventing unsupported gift abilities.
    """
    types, _, _ = type_parts(record.type_line)
    if not _PERMANENT_TYPES.intersection(types):
        return None
    if isinstance(keyword_line, str) and keyword_line.casefold().startswith("when this creature enters, if the gift was promised, "):
        return _promised_entry_destruction(
            node_id=node_id, record=record, text=keyword_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
    kind = gift_kind_from_keyword_line(keyword_line)
    if kind is None:
        return None
    effect = permanent_gift_etb_effect(kind)
    text = f"When this permanent enters, if its gift cost was paid, {_GIFT_KIND_EFFECT_TEXT[kind]}"
    residual_ids: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    closure_reachable: tuple[str, ...] = ()
    closure_profile: str | None = None
    closure_fingerprint: str | None = None
    if capability_registry is not None and capability_profile is not None:
        gate = explicit_capabilities_gate(
            (GIFT_CARD_CAPABILITY, "zone.draw.library_to_hand") if kind is GiftKind.CARD else (GIFT_CARD_CAPABILITY,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        capabilities = gate.capabilities
        closure_reachable = gate.closure.reachable if gate.closure else ()
        closure_profile = gate.closure.profile if gate.closure else None
        closure_fingerprint = gate.closure.fingerprint if gate.closure else None
        if gate.blockers and residuals is not None:
            residual_ids = (append_residual(
                residuals, kind="dependency_contract", text=keyword_line, span=span,
                reason="Permanent Gift ETB trigger requires trusted Gift casting authority",
                blockers=gate.blockers,
            ),)
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=text,
        span=span,
        active_zone="battlefield",
        event="permanent.enter.self",
        event_condition=dict(PERMANENT_GIFT_ETB_CONDITION),
        lowerable=True,
        exact=not residual_ids,
        template_id=PERMANENT_GIFT_ETB_TEMPLATE,
        effects=(effect,),
        mechanics=("gift",),
        cost={PERMANENT_GIFT_COST_FIELD: {"schema_version": 1, "kind": kind.value}},
        residual_ids=residual_ids,
        capability_dependencies=capabilities,
        capability_closure=closure_reachable,
        capability_profile=closure_profile,
        capability_fingerprint=closure_fingerprint,
    )
