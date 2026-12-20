"""Stage B real runtime handlers, bindings, intents, and graveyard permission/LTB
replacement hooks for P2 Batch 2 ``p2-sb-51`` (``p2-b2-36``).

Cards covered:
1. Gallifrey Stands (``52680471-a407-418b-9e74-c32308322772``, WHO)
   - Node 0: Already exact via ``move-fixed-public-set-70432c57fb293da7-v1``.
   - Node 1: At the beginning of your upkeep, you may put a Doctor creature card
     from your hand onto the battlefield. Then if you control thirteen or more
     Doctors, you win the game.
2. The Eighth Doctor (``0956bc16-ff04-4e96-8059-ef62afa2405f``, WHO)
   - Node 0: Already exact via ``mill-fixed-controller-v1``.
   - Node 1: Once during each of your turns, you may play a historic land or cast
     a historic permanent spell from your graveyard. If you do, it gains
     "If this permanent would leave the battlefield, exile it instead of putting
     it anywhere else."
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement import ReplacementClass, ReplacementEffect, SetField
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, WinGameIntent

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

GALLIFREY_NAME = "Gallifrey Stands"
GALLIFREY_ORACLE_ID = "52680471-a407-418b-9e74-c32308322772"
GALLIFREY_TEMPLATE_ID = "p2-b2-36-gallifrey-stands-upkeep-v1"
GALLIFREY_CAPABILITY = "trigger.upkeep.gallifrey_stands_doctor_put_and_win"
GALLIFREY_PUT_OP = "p2_b2_36_gallifrey_upkeep_put"
GALLIFREY_PUT_HANDLER_ID = "choice.p2_b2_36.gallifrey_upkeep_put.v1"
GALLIFREY_WIN_OP = "p2_b2_36_gallifrey_win_check"
GALLIFREY_WIN_HANDLER_ID = "p2.b2_36.gallifrey_win_check.v1"
GALLIFREY_DOCTOR_WIN_THRESHOLD = 13
GALLIFREY_RUNTIME_DEPS: tuple[str, ...] = (
    "effect.player.game_win",
    "trigger.placement.apnap",
)

EIGHTH_DOCTOR_NAME = "The Eighth Doctor"
EIGHTH_DOCTOR_ORACLE_ID = "0956bc16-ff04-4e96-8059-ef62afa2405f"
EIGHTH_DOCTOR_TEMPLATE_ID = "p2-b2-36-the-eighth-doctor-historic-graveyard-v1"
EIGHTH_DOCTOR_CAPABILITY = "static.graveyard.eighth_doctor_historic_play_cast_ltb_exile"
EIGHTH_DOCTOR_OP = "p2_b2_36_eighth_doctor_historic_graveyard"
EIGHTH_DOCTOR_HANDLER_ID = "p2.b2_36.eighth_doctor_static.v1"
EIGHTH_DOCTOR_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.permission.source_once_per_turn",
    "zone.change.destination_replacement",
)
EIGHTH_DOCTOR_USAGE_ANNOTATION = "p2_b2_36_eighth_doctor_used"
EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION = "p2_b2_36_eighth_doctor_ltb_exile"

_PERMANENT_NONLAND_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "planeswalker"}
)

P2_B2_36_CAPABILITIES: tuple[str, ...] = (
    GALLIFREY_CAPABILITY,
    EIGHTH_DOCTOR_CAPABILITY,
)

P2_B2_36_ORACLE_IDS: dict[str, str] = {
    GALLIFREY_NAME: GALLIFREY_ORACLE_ID,
    EIGHTH_DOCTOR_NAME: EIGHTH_DOCTOR_ORACLE_ID,
}

P2_B2_36_OPS: frozenset[str] = frozenset({
    GALLIFREY_PUT_OP,
    GALLIFREY_WIN_OP,
})


# ---------------------------------------------------------------------------
# Historic type classification (CR 700.6)
# ---------------------------------------------------------------------------


def is_historic_type_line(type_line: str) -> bool:
    """Return True if type line is historic: Legendary, Artifact, or Saga (CR 700.6)."""
    types, subtypes, supertypes = type_parts(str(type_line or ""))
    return (
        "legendary" in {s.casefold() for s in supertypes}
        or "artifact" in {t.casefold() for t in types}
        or "saga" in {s.casefold() for s in subtypes}
    )


def is_historic_land_type_line(type_line: str) -> bool:
    """Return True if type line is both a land and historic (CR 305.1 / 700.6)."""
    types, _, _ = type_parts(str(type_line or ""))
    return "land" in {t.casefold() for t in types} and is_historic_type_line(type_line)


def is_historic_permanent_spell_type_line(type_line: str) -> bool:
    """Return True if type line is a historic nonland permanent card (CR 110.4 / 700.6)."""
    types, _, _ = type_parts(str(type_line or ""))
    folded_types = {t.casefold() for t in types}
    return bool(folded_types & _PERMANENT_NONLAND_TYPES) and is_historic_type_line(type_line)


# ---------------------------------------------------------------------------
# 1. Gallifrey Stands — upkeep optional Doctor hand->BF + 13+ Doctors win
# ---------------------------------------------------------------------------


def _require_resolving_gallifrey_trigger(item: Any, *, step: str) -> None:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError(f"Gallifrey Stands {step} requires a resolving triggered ability")
    if item.context.get("event") != "step.begin":
        raise ValueError(f"Gallifrey Stands {step} requires a step.begin occurrence")


def bind_gallifrey_upkeep_put(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Gallifrey Stands' optional hand-to-battlefield Doctor put step."""
    del host
    _require_resolving_gallifrey_trigger(item, step="upkeep put")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    return bound


def bind_gallifrey_win_check(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Gallifrey Stands' 13+ Doctors alternate win-condition check."""
    del host
    _require_resolving_gallifrey_trigger(item, step="win check")
    threshold = raw_effect.get("threshold", GALLIFREY_DOCTOR_WIN_THRESHOLD)
    if type(threshold) is not int or threshold < 1:
        raise ValueError("Gallifrey Stands win threshold must be a positive integer")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["threshold"] = threshold
    return bound


@dataclass(frozen=True, slots=True)
class GallifreyUpkeepPutIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Gallifrey Stands put intent requires nonempty identities")


def execute_gallifrey_upkeep_put_intent(
    sink: Any,
    intent: GallifreyUpkeepPutIntent,
) -> str | None:
    """Put the chosen Doctor creature card from controller's hand onto the battlefield."""
    from .intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"hand"})
    if (
        card is None
        or card.owner != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    effective = sink._effective_card_data(card)
    types, subtypes, _ = type_parts(str(effective.get("type_line") or ""))
    if (
        "creature" not in {t.casefold() for t in types}
        or "doctor" not in {s.casefold() for s in subtypes}
    ):
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("hand",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


@dataclass(frozen=True, slots=True)
class GallifreyWinCheckIntent:
    actor: str
    stack_ref: str
    threshold: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Gallifrey Stands win-check intent requires nonempty identities")
        if type(self.threshold) is not int or self.threshold < 1:
            raise SemanticNodeError("Gallifrey Stands threshold must be a positive integer")


@dataclass(frozen=True, slots=True)
class GallifreyWinCheckHandler:
    operation: str = GALLIFREY_WIN_OP
    handler_id: str = GALLIFREY_WIN_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.player.game_win"
    rule_references: tuple[str, ...] = ("104.2b", "109.2", "205.3m", "503.1", "603.3", "608.2c")
    capability_dependencies: tuple[str, ...] = GALLIFREY_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Gallifrey Stands win check requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        threshold = effect.get("threshold", GALLIFREY_DOCTOR_WIN_THRESHOLD)
        if type(threshold) is not int or threshold < 1:
            raise SemanticNodeError("Gallifrey Stands threshold must be a positive integer")
        intent = GallifreyWinCheckIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            threshold=threshold,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def count_controlled_doctors(sink: Any, seat: str) -> int:
    """Count non-phased-out permanents controlled by ``seat`` with effective subtype Doctor."""
    player = sink.state.players.get(seat)
    if player is None:
        return 0
    count = 0
    for object_id in player.zones["battlefield"]:
        card = sink.state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller != seat
        ):
            continue
        effective = sink._effective_card_data(card)
        _, subtypes, _ = type_parts(str(effective.get("type_line") or ""))
        if "doctor" in {s.casefold() for s in subtypes}:
            count += 1
    return count


def execute_gallifrey_win_check_intent(
    sink: Any,
    intent: GallifreyWinCheckIntent,
) -> dict[str, Any]:
    """Check if ``intent.actor`` controls at least ``intent.threshold`` Doctors; if so, win."""
    doctor_count = count_controlled_doctors(sink, intent.actor)
    won = doctor_count >= intent.threshold
    if won:
        sink.player_outcome_intent(WinGameIntent(actor=intent.actor, player=intent.actor))
    return {"doctor_count": doctor_count, "threshold": intent.threshold, "won": won}


# ---------------------------------------------------------------------------
# 2. The Eighth Doctor — once-per-own-turn historic graveyard play/cast + LTB exile
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EighthDoctorLandPlayChoice:
    """Land-play selection carrying the granting The Eighth Doctor incarnation."""

    numeric_permission: str
    source_object_id: str
    source_logical_id: str
    source_ref: str
    turn_sequence: int


def _eighth_doctor_program_trusted(host: Any, source: Any) -> bool:
    """Return True if ``source`` carries a currently trusted Eighth Doctor static program."""
    if not hasattr(host, "semantics") or not hasattr(host, "semantic_program_is_current_trusted"):
        return False
    record = host.card_record(source)
    if record is None or record.oracle_id != EIGHTH_DOCTOR_ORACLE_ID:
        return False
    programs = host.semantics.programs_for_oracle(record.oracle_id)
    for program in programs:
        if getattr(program, "active_zone", None) != "battlefield":
            continue
        has_cap = EIGHTH_DOCTOR_CAPABILITY in (program.capability_dependencies or ())
        has_op = any(
            isinstance(e, Mapping) and e.get("op") == EIGHTH_DOCTOR_OP
            for e in (program.effects or ())
        )
        if not (has_cap or has_op):
            continue
        if host.semantic_program_is_current_trusted(program):
            return True
    return False


_EIGHTH_DOCTOR_DEFAULT_ORACLE_HASH = (
    "16306abfbf422533b9d9a8ac6dfaebfec01697a93b669acff15db6e2c4492147"
)
_EIGHTH_DOCTOR_DEFAULT_RULINGS_HASH = (
    "3dd9b19238570c27266b3f91f618709f98bfc684e1e6e45144556184c79425eb"
)


def eighth_doctor_static_program(
    *,
    trust_level: str = "trusted",
    source_oracle_hash: str | None = None,
    source_rulings_hash: str | None = None,
) -> Any:
    """Build the SemanticProgram representing The Eighth Doctor's graveyard static ability."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    oracle_hash = source_oracle_hash or _EIGHTH_DOCTOR_DEFAULT_ORACLE_HASH
    rulings_hash = source_rulings_hash or _EIGHTH_DOCTOR_DEFAULT_RULINGS_HASH
    closure = load_default_capability_registry().closure(
        EIGHTH_DOCTOR_RUNTIME_DEPS, profile="commander_review"
    ).to_dict()
    if trust_level == "trusted":
        closure["trusted"] = True
        closure["blockers"] = []
    return SemanticProgram(
        key=f"{EIGHTH_DOCTOR_ORACLE_ID}:static:front:n2",
        label="The Eighth Doctor historic graveyard play/cast",
        effects=(
            {
                "op": EIGHTH_DOCTOR_OP,
                "p2_b2_36_version": 1,
            },
        ),
        destination=None,
        requires_arbiter=False,
        oracle_id=EIGHTH_DOCTOR_ORACLE_ID,
        ability_id="static:eighth-doctor-historic-graveyard",
        active_zone="battlefield",
        event="continuous",
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-36",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_51.P2Sb51EighthDoctorTests.test_graveyard_historic_land_play_once_per_turn_and_ltb_exile_p2_sb_51",
        ),
        coverage=("p2-b2-36", "cr-305-1-land-play", "cr-400-7-zone-change-object", "cr-700-6-historic"),
        capability_dependencies=EIGHTH_DOCTOR_RUNTIME_DEPS,
        capability_closure=closure,
        trust_level=trust_level,
    )


def ensure_eighth_doctor_program(registry: Any, *, trust_level: str = "trusted") -> str:
    """Idempotently register The Eighth Doctor's static SemanticProgram."""
    key = f"{EIGHTH_DOCTOR_ORACLE_ID}:static:front:n2"
    if registry.get(key) is None:
        sibling_oracle_hash: str | None = None
        sibling_rulings_hash: str | None = None
        for sibling in registry.programs_for_oracle(EIGHTH_DOCTOR_ORACLE_ID):
            prov = getattr(sibling, "provenance", None) or {}
            if prov.get("source_oracle_hash"):
                sibling_oracle_hash = str(prov["source_oracle_hash"])
            if prov.get("source_rulings_hash"):
                sibling_rulings_hash = str(prov["source_rulings_hash"])
            if sibling_oracle_hash and sibling_rulings_hash:
                break
        registry.put(
            eighth_doctor_static_program(
                trust_level=trust_level,
                source_oracle_hash=sibling_oracle_hash,
                source_rulings_hash=sibling_rulings_hash,
            )
        )
    return key


def _eighth_doctor_source_used_this_turn(source: Any, turn_sequence: int) -> bool:
    used = source.annotations.get(EIGHTH_DOCTOR_USAGE_ANNOTATION)
    return (
        isinstance(used, Mapping)
        and used.get("logical_object_id") == source.logical_object_id
        and used.get("turn_sequence") == turn_sequence
    )


def _mark_eighth_doctor_source_used(source: Any, turn_sequence: int) -> None:
    source.annotations[EIGHTH_DOCTOR_USAGE_ANNOTATION] = {
        "logical_object_id": source.logical_object_id,
        "turn_sequence": turn_sequence,
    }


def eighth_doctor_sources(host: Any, seat: str) -> tuple[Any, ...]:
    """Return active, unused battlefield incarnations of The Eighth Doctor for ``seat`` on own turn."""
    if host.state.active_player != seat:
        return ()
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    turn_seq = host.state.turn_sequence
    result: list[Any] = []
    for object_id in player.zones["battlefield"]:
        source = host.state.cards.get(object_id)
        if (
            source is None
            or source.zone != "battlefield"
            or source.phased_out
            or source.controller != seat
            or source.oracle_id != EIGHTH_DOCTOR_ORACLE_ID
        ):
            continue
        if _eighth_doctor_source_used_this_turn(source, turn_seq):
            continue
        if _eighth_doctor_program_trusted(host, source):
            result.append(source)
    return tuple(result)


def _card_effective_type_line(host: Any, card: Any, *, face: Mapping[str, Any] | None = None) -> str:
    if face is not None:
        return str(face.get("type_line") or "")
    effective = host._effective_card_data(card)
    return str(effective.get("type_line") or "")


def eighth_doctor_land_play_permission(
    host: Any,
    seat: str,
    card: Any,
    *,
    land_face: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if The Eighth Doctor permits ``seat`` to play ``card`` as a historic land from graveyard."""
    if card.zone != "graveyard" or card.owner != seat or not card.is_card_object:
        return False
    if not eighth_doctor_sources(host, seat):
        return False
    record = host.card_record(card)
    if record is None:
        return False
    if land_face is not None:
        return is_historic_land_type_line(_card_effective_type_line(host, card, face=land_face))
    faces = host._land_play_faces(record) if hasattr(host, "_land_play_faces") else (None,)
    if not faces:
        return is_historic_land_type_line(_card_effective_type_line(host, card))
    return any(
        is_historic_land_type_line(_card_effective_type_line(host, card, face=face))
        for face in faces
    )


def eighth_doctor_spell_cast_permission(
    host: Any,
    seat: str,
    card: Any,
) -> bool:
    """Return True if The Eighth Doctor permits ``seat`` to cast ``card`` as a historic permanent spell from graveyard."""
    if card.zone != "graveyard" or card.owner != seat or not card.is_card_object:
        return False
    if not eighth_doctor_sources(host, seat):
        return False
    record = host.card_record(card)
    if record is None:
        return False
    # Check effective card type line (and active/castable faces for DFCs/split cards if present).
    if is_historic_permanent_spell_type_line(_card_effective_type_line(host, card)):
        return True
    faces = getattr(record, "faces", None) or ()
    for face in faces:
        if isinstance(face, Mapping) and is_historic_permanent_spell_type_line(str(face.get("type_line") or "")):
            return True
    return False


def eighth_doctor_land_play_selection(
    host: Any,
    player: str,
    card: Any,
    *,
    face_name: str | None = None,
    requested: str = "",
) -> EighthDoctorLandPlayChoice | None:
    """Build an ``EighthDoctorLandPlayChoice`` when ``card`` is a graveyard historic land authorized by The Eighth Doctor."""
    if card.zone != "graveyard" or card.owner != player or not card.is_card_object:
        return None
    from ..semantic_runtime.action_permissions import land_play_permission_options

    numeric = land_play_permission_options(host, player)
    if not numeric:
        return None
    sources = eighth_doctor_sources(host, player)
    if not sources:
        return None
    record = host.card_record(card)
    if record is None:
        return None
    face = None
    if face_name:
        face = next(
            (
                candidate
                for candidate in host._land_play_faces(record)
                if candidate and str(candidate.get("name") or "").casefold() == str(face_name).casefold()
            ),
            None,
        )
        if face is None:
            return None
    if not eighth_doctor_land_play_permission(host, player, card, land_face=face):
        return None
    if requested and requested not in numeric and not requested.startswith("eighth-doctor:"):
        return None
    source = sources[0]
    return EighthDoctorLandPlayChoice(
        numeric_permission=numeric[0],
        source_object_id=source.object_id,
        source_logical_id=source.logical_object_id,
        source_ref=source.ref,
        turn_sequence=host.state.turn_sequence,
    )


def commit_eighth_doctor_land_play(
    host: Any,
    player: str,
    choice: EighthDoctorLandPlayChoice,
    *,
    played_card: Any = None,
) -> bool:
    """Consume The Eighth Doctor's once-per-turn use and attach LTB exile to the played land."""
    source = host.state.cards.get(choice.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != player
        or source.logical_object_id != choice.source_logical_id
        or host.state.turn_sequence != choice.turn_sequence
        or _eighth_doctor_source_used_this_turn(source, choice.turn_sequence)
    ):
        raise ValueError("The Eighth Doctor graveyard land-play permission is stale")
    _mark_eighth_doctor_source_used(source, choice.turn_sequence)
    if played_card is not None and played_card.zone == "battlefield":
        entry = {
            "source_ref": choice.source_ref,
            "battlefield_logical_id": played_card.logical_object_id,
            "battlefield_zcc": played_card.zone_change_counter,
        }
        played_card.annotations[EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION] = entry
        player_state = host.state.players.get(player)
        if player_state is not None:
            ledger = player_state.stats.setdefault(EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION, {})
            if isinstance(ledger, dict):
                ledger[played_card.object_id] = entry
    return True


def _option_uses_other_permission(selected_option: Mapping[str, Any]) -> bool:
    """Return True if a cast option is already paid for by another explicit cast permission."""
    for key in (
        "source_cast_grant",
        "fixed_cast_lifecycle",
        "granted_escape_use",
        "locker_escape_use",
        "loyalty_graveyard_cast",
        "opponents_graveyard_exile_cast",
        "temporary_cast_permission",
    ):
        if key in selected_option and selected_option[key] is not None:
            return True
    option_id = str(selected_option.get("id") or "").casefold()
    for token in (
        "flashback",
        "harmonize",
        "disturb",
        "escape",
        "mayhem",
        "jump_start",
        "jump-start",
        "retrace",
        "aftermath",
    ):
        if token in option_id:
            return True
    return False


def commit_eighth_doctor_spell_cast(
    host: Any,
    proposal: Any,
    card: Any,
    selected_option: Mapping[str, Any],
) -> bool:
    """If ``proposal`` cast a historic permanent spell from graveyard via The Eighth Doctor,
    consume the once-per-turn use and mark the spell for CR 400.7 LTB exile upon entering.
    """
    if getattr(proposal, "origin", None) != "graveyard":
        return False
    seat = getattr(proposal, "seat", None)
    if not seat or card.owner != seat or not card.is_card_object:
        return False
    if _option_uses_other_permission(selected_option):
        return False
    sources = eighth_doctor_sources(host, seat)
    if not sources:
        return False
    effective = host._effective_card_data(card)
    if not is_historic_permanent_spell_type_line(str(effective.get("type_line") or "")):
        return False
    source = sources[0]
    _mark_eighth_doctor_source_used(source, host.state.turn_sequence)
    entry = {
        "source_ref": source.ref,
        "stack_logical_id": card.logical_object_id,
        "stack_zcc": card.zone_change_counter,
    }
    card.annotations[EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION] = entry
    # Store on PlayerState.stats as well so the CR 400.7 rider survives
    # zone_transitions.py pruning unknown card.annotations on stack -> battlefield.
    player_state = host.state.players.get(seat)
    if player_state is not None:
        ledger = player_state.stats.setdefault(EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION, {})
        if isinstance(ledger, dict):
            ledger[card.object_id] = entry
    return True


def eighth_doctor_ltb_exile_replacements(state: Any) -> tuple[ReplacementEffect, ...]:
    """Yield LTB exile replacement effects for permanents put onto the battlefield via The Eighth Doctor."""
    candidates: list[tuple[Any, Mapping[str, Any]]] = []
    seen_object_ids: set[str] = set()
    for player_state in state.players.values():
        ledger = player_state.stats.get(EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION)
        if not isinstance(ledger, Mapping):
            continue
        for object_id, entry in ledger.items():
            if not isinstance(entry, Mapping):
                continue
            card = state.cards.get(object_id)
            if card is not None:
                candidates.append((card, entry))
                seen_object_ids.add(object_id)
    for card in state.cards.values():
        if card.object_id in seen_object_ids:
            continue
        entry = card.annotations.get(EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION)
        if isinstance(entry, Mapping):
            candidates.append((card, entry))

    effects: list[ReplacementEffect] = []
    for card, entry in candidates:
        if card.zone != "battlefield" or card.phased_out:
            continue
        source_ref = entry.get("source_ref")
        if type(source_ref) is not str or not source_ref:
            continue
        matched = False
        if (
            entry.get("battlefield_logical_id") is not None
            and entry.get("battlefield_zcc") is not None
        ):
            matched = (
                card.logical_object_id == entry["battlefield_logical_id"]
                and card.zone_change_counter == entry["battlefield_zcc"]
            )
        elif (
            entry.get("stack_logical_id") is not None
            and entry.get("stack_zcc") is not None
        ):
            # CR 400.7: a permanent spell that resolved from stack onto the battlefield
            # incremented zone_change_counter by exactly 1. Countered spells go to graveyard
            # and never enter battlefield with this zcc. Subsequent blink/re-entry increments
            # zcc further and creates a brand-new object without this effect.
            matched = card.zone_change_counter == int(entry["stack_zcc"]) + 1
        if not matched:
            continue
        effects.append(
            ReplacementEffect(
                effect_id=f"p2-b2-36:eighth-doctor-ltb-exile:{card.logical_object_id}",
                source_id=source_ref,
                event_kind="zone.change",
                replacement_class=ReplacementClass.OTHER,
                conditions={
                    "origin": {"eq": "battlefield"},
                    "destination": {"not_in": ["exile"]},
                    "object_ref": {"eq": card.ref},
                    "logical_object_id": {"eq": card.logical_object_id},
                },
                operations=(SetField("destination", "exile"),),
                label=(
                    f"{source_ref}: if this permanent would leave the battlefield, "
                    "exile it instead of putting it anywhere else"
                ),
            )
        )
    return tuple(effects)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EighthDoctorStaticNoopHandler:
    """Registers The Eighth Doctor's static op for SemanticProgram validation."""

    operation: str = EIGHTH_DOCTOR_OP
    handler_id: str = EIGHTH_DOCTOR_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.permission.source_once_per_turn"
    rule_references: tuple[str, ...] = ("305.1", "400.7", "601.2", "614.1a", "614.6", "700.6")
    capability_dependencies: tuple[str, ...] = EIGHTH_DOCTOR_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


P2_B2_36_HANDLERS: tuple[Any, ...] = (
    GallifreyWinCheckHandler(),
    EighthDoctorStaticNoopHandler(),
)

P2_B2_36_INTENT_TYPES = (
    GallifreyUpkeepPutIntent,
    GallifreyWinCheckIntent,
)


def execute_p2_b2_36_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GallifreyUpkeepPutIntent):
        return intent.actor, execute_gallifrey_upkeep_put_intent(sink, intent)
    if isinstance(intent, GallifreyWinCheckIntent):
        return intent.actor, execute_gallifrey_win_check_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_36 intent {type(intent).__name__}")


def bind_p2_b2_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == GALLIFREY_PUT_OP:
        return bind_gallifrey_upkeep_put(host, item, raw_effect)
    if op == GALLIFREY_WIN_OP:
        return bind_gallifrey_win_check(host, item, raw_effect)
    return None


__all__ = [
    "EIGHTH_DOCTOR_CAPABILITY",
    "EIGHTH_DOCTOR_HANDLER_ID",
    "EIGHTH_DOCTOR_LTB_EXILE_ANNOTATION",
    "EIGHTH_DOCTOR_NAME",
    "EIGHTH_DOCTOR_OP",
    "EIGHTH_DOCTOR_ORACLE_ID",
    "EIGHTH_DOCTOR_RUNTIME_DEPS",
    "EIGHTH_DOCTOR_TEMPLATE_ID",
    "EIGHTH_DOCTOR_USAGE_ANNOTATION",
    "EighthDoctorLandPlayChoice",
    "EighthDoctorStaticNoopHandler",
    "GALLIFREY_CAPABILITY",
    "GALLIFREY_DOCTOR_WIN_THRESHOLD",
    "GALLIFREY_NAME",
    "GALLIFREY_ORACLE_ID",
    "GALLIFREY_PUT_HANDLER_ID",
    "GALLIFREY_PUT_OP",
    "GALLIFREY_RUNTIME_DEPS",
    "GALLIFREY_TEMPLATE_ID",
    "GALLIFREY_WIN_HANDLER_ID",
    "GALLIFREY_WIN_OP",
    "GallifreyUpkeepPutIntent",
    "GallifreyWinCheckHandler",
    "GallifreyWinCheckIntent",
    "P2_B2_36_CAPABILITIES",
    "P2_B2_36_HANDLERS",
    "P2_B2_36_INTENT_TYPES",
    "P2_B2_36_OPS",
    "P2_B2_36_ORACLE_IDS",
    "bind_gallifrey_upkeep_put",
    "bind_gallifrey_win_check",
    "bind_p2_b2_36_effect",
    "commit_eighth_doctor_land_play",
    "commit_eighth_doctor_spell_cast",
    "count_controlled_doctors",
    "eighth_doctor_land_play_permission",
    "eighth_doctor_land_play_selection",
    "eighth_doctor_ltb_exile_replacements",
    "eighth_doctor_sources",
    "eighth_doctor_spell_cast_permission",
    "eighth_doctor_static_program",
    "ensure_eighth_doctor_program",
    "execute_gallifrey_upkeep_put_intent",
    "execute_gallifrey_win_check_intent",
    "execute_p2_b2_36_intent",
    "is_historic_land_type_line",
    "is_historic_permanent_spell_type_line",
    "is_historic_type_line",
]
