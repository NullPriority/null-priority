"""Choose and return an original owned exile card through the zone owner."""
from ..commander_learn_model import COMMANDER_LEARN_RULES_PROFILES
from ..discover_model import discover_zone_counter
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.silver_exile_loyalty import (
    ARTIFACT_EXILE_RETURN_CANDIDATES, ARTIFACT_EXILE_RETURN_FIELD, is_artifact_return,
    SILVER_EXILE_RETURN_CANDIDATES, is_silver_return,
)
from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _candidates(query, actor, *, artifact):
    rows = query.objects(zones=("exile",), owner=actor)
    if artifact:
        rows = sorted((row for row in rows if not row.face_down and "artifact" in row.types),
                      key=lambda row: row.ref)
    else:
        rows = (row for row in rows if row.counters.get("silver", 0) > 0)
    return {
        row.ref: (row, LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref))
        for row in rows if row.physical_card and not row.token
    }


def _owned_exile_scope(effect, query, actor, *, continuation=False):
    artifact = ARTIFACT_EXILE_RETURN_FIELD in effect
    saved_field = ARTIFACT_EXILE_RETURN_CANDIDATES if artifact else SILVER_EXILE_RETURN_CANDIDATES
    if continuation and saved_field not in effect:
        raise SemanticChoiceError("The owned exile return lost its prospective identities")
    exact = is_artifact_return if artifact else is_silver_return
    instruction = {key: value for key, value in effect.items() if not continuation or key != saved_field}
    if (actor not in query.active_seats or not exact(instruction, player=actor)
            or artifact and query.rules_profile not in COMMANDER_LEARN_RULES_PROFILES):
        raise SemanticChoiceError("The owned exile return changed its resolving controller or rules scope")
    return artifact, saved_field


def prepare_silver_exile_return(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("The owned exile return belongs to its resolving controller")
    artifact, saved_field = _owned_exile_scope(effect, context.query, actor)
    candidates = _candidates(context.query, actor, artifact=artifact)
    if not candidates:
        reason = "No eligible owned face-up artifact card." if artifact else "No owned exile card has a silver counter."
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason=reason)
    prompt = ("You may choose a face-up artifact card you own in exile." if artifact
              else "Choose a card you own in exile with a silver counter.")
    return requested_preparation(
        prompt=prompt,
        choice=ObjectChoice(field_name="objects", legal_refs=tuple(candidates), zones=("exile",),
                            owner_relation="you", minimum=0 if artifact else 1, optional=artifact),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
            "objects": [{"id": row.ref, "name": row.printed_name if row.known_to_actor else "Exiled card"}
                        for row, _ in candidates.values()]}),
        continuation_effect=FrozenMap({**effect, saved_field: tuple(identity.to_dict() for _, identity in candidates.values())}),
    )


def complete_silver_exile_return(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    artifact, saved_field = _owned_exile_scope(effect, query, actor, continuation=True)
    choice = response.get("objects")
    allowed_counts = (0, 1) if artifact else (1,)
    if (set(response) - {"action", "action_id", "choice_schema"} != {"objects"}
            or not isinstance(choice, (list, tuple)) or len(choice) not in allowed_counts
            or any(type(ref) is not str for ref in choice)):
        raise SemanticChoiceError("Choose an offered, owned exile card or decline if allowed")
    if not choice:
        return SemanticChoiceCompletion()
    try:
        saved = tuple(LibrarySelectionObjectIdentity.from_dict(raw) for raw in effect[saved_field])
    except (ValueError, KeyError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    current = _candidates(query, actor, artifact=artifact).get(choice[0])
    if current is None or current[1] not in saved:
        raise SemanticChoiceError("The selected card or its exact exile incarnation is unavailable")
    identity = current[1]
    reason = "Return owned face-up artifact card" if artifact else "Return owned card with a silver counter"
    return intent_completion(
        intent=ZoneMoveIntent(
            actor, identity.ref, ("exile",), "hand", reason,
            owned_only=True, expected_zone_change_counter=discover_zone_counter(identity)),
    )
