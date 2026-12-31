"""Interactive 2-step create-then-choose resolution handler for dies multi-token Aura entry.

CR 111.1, 303.4f, 603.6c, 614.1a (ruling 2023-09-01):
1. Creates each token definition first via ``CreateTokenIntent`` (so replacement
   effects such as Doubling Season apply natively), capturing every actually
   created token ref via ``IntentResultObjects(0, 0)``.
2. After all tokens exist on the battlefield, prompts the controller once per
   created token with a private ``semantic.choice`` offering unused, legally
   attachable Aura cards from their hand and/or graveyard.
3. Commits each chosen Aura through ``DomainEffectIntent`` (``_stage="attach_commit"``)
   dispatched to the already-wired ``execute_dies_multi_token_aura_attach`` hub
   entry — zero extra hub operations required.

This handler MUST remain excluded from ``DOMAIN_EFFECT_HANDLERS`` in
``quorune/semantic_runtime/effect_handlers.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.dies_create_token_triggers import (
    MULTI_TOKEN_AURA_DEPENDENCIES,
    MULTI_TOKEN_AURA_FIELD,
    MULTI_TOKEN_AURA_OP,
    SEARCH_ZONES,
    _find_card_by_ref,
    _validate_multi_token_spec,
    legal_aura_for_token,
)
from .context import shared_host_from_context_29cd3880
from .model import (
    AutoContinue,
    IntentResultObjects,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    automatic_preparation,
)


HANDLER_ID = "choice.attachment.dies-create-tokens-optional-aura.v1"


def _eligible_auras_for_token(
    host: Any,
    actor: str,
    token_card: Any,
    *,
    excluded: set[str],
) -> tuple[tuple[str, str, str], ...]:
    """Return sorted ``(ref, origin, logical_object_id)`` for unused legal Auras in hand/GY."""
    found: list[tuple[str, str, str]] = []
    for card in host.state.cards.values():
        if card.owner != actor or card.zone not in SEARCH_ZONES:
            continue
        if card.ref in excluded:
            continue
        if legal_aura_for_token(host, card, token_card, controller=actor):
            found.append((card.ref, card.zone, card.logical_object_id))
    found.sort(key=lambda row: (row[1], row[0]))
    return tuple(found)


def _token_creation_intent(token_def: Mapping[str, Any], *, actor: str, reason: str) -> Any:
    from ..semantic_runtime.token_creation_intent import CreateTokenIntent

    raw_chars = token_def.get("characteristics") or {}
    return CreateTokenIntent(
        actor=actor,
        controller=actor,
        name=str(token_def.get("name") or "Token"),
        quantity=int(token_def.get("quantity", 1)),
        tapped=bool(token_def.get("tapped", False)),
        characteristics=FrozenMap(thaw_value(raw_chars)),
        reason=reason,
    )


@dataclass(frozen=True, slots=True)
class DiesCreateTokenTriggersAuraChoiceHandler:
    """Create the token batch first, then offer one optional Aura choice per created token."""

    operation: str = MULTI_TOKEN_AURA_OP
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 303.4f", "CR 603.6c", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = MULTI_TOKEN_AURA_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "controller",
        "tokens",
        MULTI_TOKEN_AURA_FIELD,
        "_stage",
        "token_index",
        "created_cards",
        "prior_cards",
        "cards",
        "index",
        "used_auras",
        "_choice_actor",
        "_candidate_origins",
        "_candidate_identities",
        "_recipient_ref",
        "_recipient_logical_id",
    )
    private_data: tuple[str, ...] = ("hand Aura cards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "operation",
        "recipient",
    )
    mutation_path: tuple[str, ...] = (
        "CreateTokenIntent",
        "DomainEffectIntent",
        "commit_single_aura_attach",
    )
    replay_fixture: str = "dies-create-token-triggers"
    test_modules: tuple[str, ...] = ("tests.test_dies_create_token_triggers",)

    def _validate_base(self, effect: Mapping[str, Any], actor: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        clean = thaw_value(effect)
        if not isinstance(clean, Mapping) or clean.get("op") != self.operation:
            raise SemanticChoiceError("Dies multi-token Aura choice effect is malformed")
        try:
            _validate_multi_token_spec(clean.get(MULTI_TOKEN_AURA_FIELD))
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        raw_controller = clean.get("controller")
        controller = actor if not raw_controller or raw_controller == "$controller" else str(raw_controller)
        if controller != actor:
            raise SemanticChoiceError("Only the trigger's controller may choose Auras to attach")
        tokens = clean.get("tokens")
        if not isinstance(tokens, (list, tuple)) or not 2 <= len(tokens) <= 3:
            raise SemanticChoiceError("Dies multi-token Aura choice requires 2 or 3 fixed tokens")
        return controller, [dict(t) for t in tokens], dict(clean[MULTI_TOKEN_AURA_FIELD])

    def _prepare_create_stage(
        self,
        clean: Mapping[str, Any],
        *,
        actor: str,
        controller: str,
        tokens: list[dict[str, Any]],
        spec: dict[str, Any],
        reason: str,
    ) -> SemanticChoicePreparation:
        token_index = int(clean.get("token_index", 0))
        prior = tuple(clean.get("created_cards") or ())
        just_created = tuple(clean.get("cards") or ())
        accumulated = (*prior, *just_created)
        creation = _token_creation_intent(tokens[token_index], actor=actor, reason=reason)
        if token_index + 1 < len(tokens):
            follow = FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "tokens": tokens,
                    MULTI_TOKEN_AURA_FIELD: spec,
                    "_stage": "create_token",
                    "token_index": token_index + 1,
                    "created_cards": list(accumulated),
                    "cards": [],
                }
            )
        else:
            follow = FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "tokens": tokens,
                    MULTI_TOKEN_AURA_FIELD: spec,
                    "_stage": "attach_choose",
                    "prior_cards": list(accumulated),
                    "cards": [],
                    "index": 0,
                    "used_auras": [],
                }
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(clean),
            preparation_intents=(creation,),
            auto_continue=AutoContinue(
                reason=f"Create token batch entry {token_index + 1} of {len(tokens)} before Aura selection.",
                prepend_effects=(follow,),
                objects_from_result=IntentResultObjects(0, 0),
            ),
        )

    def _advance_attach_effect(
        self,
        *,
        controller: str,
        tokens: list[dict[str, Any]],
        spec: dict[str, Any],
        all_tokens: tuple[str, ...],
        next_index: int,
        used_auras: tuple[str, ...],
    ) -> tuple[FrozenMap, ...]:
        if next_index >= len(all_tokens):
            return ()
        return (
            FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "tokens": tokens,
                    MULTI_TOKEN_AURA_FIELD: spec,
                    "_stage": "attach_choose",
                    "cards": list(all_tokens),
                    "index": next_index,
                    "used_auras": list(used_auras),
                }
            ),
        )

    def _prepare_attach_stage(
        self,
        host: Any,
        clean: Mapping[str, Any],
        *,
        actor: str,
        controller: str,
        tokens: list[dict[str, Any]],
        spec: dict[str, Any],
    ) -> SemanticChoicePreparation:
        prior = tuple(clean.get("prior_cards") or ())
        current = tuple(clean.get("cards") or ())
        all_tokens = (*prior, *current) if "prior_cards" in clean else current
        index = int(clean.get("index", 0))
        used_auras = tuple(str(ref) for ref in (clean.get("used_auras") or ()))
        if index >= len(all_tokens):
            return automatic_preparation(
                continuation_effect=FrozenMap(clean),
                reason="Finished optional Aura attachment for all created tokens.",
            )
        token_ref = all_tokens[index]
        token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
        if token_card is None:
            return automatic_preparation(
                continuation_effect=FrozenMap(clean),
                reason="Created token is no longer on the battlefield.",
                prepend_effects=self._advance_attach_effect(
                    controller=controller,
                    tokens=tokens,
                    spec=spec,
                    all_tokens=all_tokens,
                    next_index=index + 1,
                    used_auras=used_auras,
                ),
            )
        candidates = _eligible_auras_for_token(
            host,
            actor,
            token_card,
            excluded=set(used_auras),
        )
        if not candidates:
            return automatic_preparation(
                continuation_effect=FrozenMap(clean),
                reason="No legal unused Aura card in controller hand or graveyard for this token.",
                prepend_effects=self._advance_attach_effect(
                    controller=controller,
                    tokens=tokens,
                    spec=spec,
                    all_tokens=all_tokens,
                    next_index=index + 1,
                    used_auras=used_auras,
                ),
            )
        legal_refs = tuple(ref for ref, _origin, _lid in candidates)
        candidate_origins = {ref: origin for ref, origin, _lid in candidates}
        candidate_identities = {ref: lid for ref, _origin, lid in candidates}
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may put an Aura card from your hand or graveyard onto the "
                    f"battlefield attached to token {token_ref} ({index + 1} of {len(all_tokens)})."
                ),
                choice=ObjectChoice(
                    field_name="cards",
                    zones=SEARCH_ZONES,
                    legal_refs=legal_refs,
                    minimum=0,
                    maximum=1,
                    optional=True,
                    distinct=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "operation": self.operation,
                        "recipient": token_ref,
                        "token_index": index,
                        "token_count": len(all_tokens),
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "tokens": tokens,
                    MULTI_TOKEN_AURA_FIELD: spec,
                    "_stage": "attach_choose",
                    "cards": list(all_tokens),
                    "index": index,
                    "used_auras": list(used_auras),
                    "_choice_actor": actor,
                    "_candidate_origins": candidate_origins,
                    "_candidate_identities": candidate_identities,
                    "_recipient_ref": token_ref,
                    "_recipient_logical_id": token_card.logical_object_id,
                }
            ),
        )

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        actor = context.actor
        controller, tokens, spec = self._validate_base(effect, actor)
        clean = thaw_value(effect)
        stage = clean.get("_stage", "create_token")
        reason = getattr(context, "stack_label", None) or self.operation
        if stage == "create_token":
            return self._prepare_create_stage(
                clean,
                actor=actor,
                controller=controller,
                tokens=tokens,
                spec=spec,
                reason=str(reason),
            )
        if stage == "attach_choose":
            return self._prepare_attach_stage(
                host,
                clean,
                actor=actor,
                controller=controller,
                tokens=tokens,
                spec=spec,
            )
        raise SemanticChoiceError(f"Unknown dies multi-token Aura stage: {stage!r}")

    def complete_with_host(
        self,
        host: Any,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        del host
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Dies multi-token Aura response must be a mapping")
        eff = continuation.effect
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("Dies multi-token Aura chooser is no longer active")
        candidate_origins = eff["_candidate_origins"]
        candidate_identities = eff["_candidate_identities"]
        used_auras = tuple(str(ref) for ref in eff["used_auras"])
        all_tokens = tuple(str(ref) for ref in eff["cards"])
        index = int(eff["index"])
        token_ref = str(eff["_recipient_ref"])
        token_logical_id = str(eff["_recipient_logical_id"])

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            selected: tuple[str, ...] = ()
        elif isinstance(raw_selected, (list, tuple)):
            if len(raw_selected) > 1:
                raise SemanticChoiceError("Choose at most one Aura card per created token")
            for ref in raw_selected:
                if type(ref) is not str or ref not in candidate_origins or ref in used_auras:
                    raise SemanticChoiceError(
                        "Chosen Aura card is not an eligible unused Aura in your hand or graveyard"
                    )
            selected = tuple(raw_selected)
        else:
            raise SemanticChoiceError("cards must be a list or tuple containing at most one Aura ref")

        intents: tuple[Any, ...] = ()
        next_used = used_auras
        if selected:
            aura_ref = selected[0]
            next_used = (*used_auras, aura_ref)
            intents = (
                DomainEffectIntent(
                    operation=self.operation,
                    actor=actor,
                    effect={
                        "op": self.operation,
                        "_stage": "attach_commit",
                        "token_ref": token_ref,
                        "token_logical_id": token_logical_id,
                        "aura_ref": aura_ref,
                        "aura_logical_id": str(candidate_identities[aura_ref]),
                        "origin": str(candidate_origins[aura_ref]),
                    },
                    reason=self.operation,
                ),
            )
        prepend = self._advance_attach_effect(
            controller=str(eff["controller"]),
            tokens=[dict(t) for t in thaw_value(eff["tokens"])],
            spec=dict(thaw_value(eff[MULTI_TOKEN_AURA_FIELD])),
            all_tokens=all_tokens,
            next_index=index + 1,
            used_auras=next_used,
        )
        return SemanticChoiceCompletion(intents=intents, prepend_effects=prepend)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Dies multi-token Aura choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Dies multi-token Aura choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


__all__ = ["DiesCreateTokenTriggersAuraChoiceHandler", "HANDLER_ID"]
