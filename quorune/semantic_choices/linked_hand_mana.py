from dataclasses import dataclass

from ..rules.linked_hand_copy_cast import (
    IMPRINT_CHOICE, IMPRINT_REQUIREMENTS, IMPRINT_RULES, PAIR_FIELD, effect_pair, instant_imprint_eligible,
)
from ..rules.linked_hand_mana_model import CAPABILITY, CHOICE, PAIR, REQUIREMENTS, imprint_pair, imprintable_types
from ..replacement.immutable import FrozenMap
from ..rules.nonland_imprint_cost import (
    CHOICE as NONLAND_CHOICE, PAIR as NONLAND_PAIR, REQUIREMENTS as NONLAND_REQUIREMENTS,
    nonland_imprint_eligible, nonland_imprint_pair,
)
from .model import (AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, requested_preparation


def _eligible(query, actor, predicate):
    return tuple(sorted((row for row in query.objects(zones=("hand",), owner=actor)
                         if predicate(row)), key=lambda row: row.ref))


def _identities(rows):
    return {row.ref: row.logical_object_id for row in rows}


@dataclass(frozen=True, slots=True)
class LinkedHandImprintChoice:
    operation: str = CHOICE
    handler_id: str = "choice.hand.linked-mana-imprint.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "406.3", "607.2a", "607.3")
    capability_dependencies: tuple[str, ...] = REQUIREMENTS
    continuation_fields: tuple[str, ...] = ("op", "schema_version", "player", PAIR, "_hand")
    private_data: tuple[str, ...] = ("current eligible cards in controller hand",)
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("exile_for_linked_ability", "ZoneTransitionOwner.move_cards_simultaneously")
    replay_fixture: str = "linked-hand-mana-imprint"
    test_modules: tuple[str, ...] = ("tests.test_chrome_mox",)

    @property
    def pair_field(self):
        return PAIR

    def pair(self, effect, actor):
        return imprint_pair(effect, actor=actor)

    def eligible(self, row):
        return imprintable_types(row.types)

    @property
    def prompt(self):
        return "You may exile a nonartifact, nonland card from your hand."

    def prepare(self, effect, context):
        actor = context.actor
        try:
            self.pair(effect, actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise SemanticChoiceError("Linked hand imprint requires its resolving controller")
        rows = _eligible(context.query, actor, self.eligible)
        if not rows:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="No eligible card can be imprinted",
            )
        return requested_preparation(
            prompt=self.prompt,
            choice=ObjectChoice("cards", tuple(row.ref for row in rows), ("hand",), minimum=0, maximum=1,
                                optional=True, visibility="actor_private", owner_relation="actor"),
            public_context=FrozenMap({"stack": context.stack_ref,
                "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**effect, "_hand": _identities(rows)}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        try:
            pair = self.pair({key: value for key, value in effect.items() if key != "_hand"}, actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        current = _identities(_eligible(query, actor, self.eligible))
        refs = response.get("cards")
        if (actor not in query.active_seats or current != effect.get("_hand")
                or not isinstance(refs, (list, tuple)) or len(refs) > 1
                or any(type(ref) is not str or ref not in current for ref in refs)):
            raise SemanticChoiceError("Choose one current eligible hand card or decline")
        if not refs:
            return SemanticChoiceCompletion()
        card, = refs
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": "exile", self.pair_field: pair, "card": card, "incarnation": current[card],
            "imprint_stack": continuation.stack_ref,
        }),))


@dataclass(frozen=True, slots=True)
class TokenImprintChoice(LinkedHandImprintChoice):
    from ..rules.imprint_tokens import FIELD, REQ
    operation: str = "choose_artifact_imprint"
    handler_id: str = "choice.hand.artifact-imprint.v1"
    capability_dependencies: tuple[str, ...] = REQ
    continuation_fields: tuple[str, ...] = ("op", "schema_version", "player", FIELD, "_hand")
    replay_fixture: str = "imprint-tokens"
    test_modules: tuple[str, ...] = ("tests.test_imprint_tokens",)

    @property
    def pair_field(self):
        return self.FIELD

    def pair(self, effect, actor):
        from ..rules.imprint_tokens import pair_of
        if effect.get("op") != self.operation:
            raise ValueError("Changed imprint kind")
        return pair_of(effect, actor)

    def eligible(self, row):
        from ..rules.imprint_tokens import KINDS
        return row.physical_card and KINDS[self.operation] in row.types

    @property
    def prompt(self):
        from ..rules.imprint_tokens import KINDS
        return f"You may exile one {KINDS[self.operation]} card from your hand."


@dataclass(frozen=True, slots=True)
class LinkedInstantImprintChoice(LinkedHandImprintChoice):
    operation: str = IMPRINT_CHOICE
    handler_id: str = "choice.hand.linked-instant-imprint.v1"
    rule_references: tuple[str, ...] = IMPRINT_RULES
    capability_dependencies: tuple[str, ...] = IMPRINT_REQUIREMENTS
    continuation_fields: tuple[str, ...] = ("op", "schema_version", "player", PAIR_FIELD, "_hand")
    replay_fixture: str = "linked-instant-imprint"
    test_modules: tuple[str, ...] = ("tests.test_isochron_scepter",)

    @property
    def pair_field(self):
        return PAIR_FIELD

    def pair(self, effect, actor):
        return effect_pair(effect, self.operation, actor=actor)

    def eligible(self, row):
        return instant_imprint_eligible(row.types, row.mana_value, physical=row.physical_card)

    @property
    def prompt(self):
        return "You may exile an instant card with mana value 2 or less from your hand."


@dataclass(frozen=True, slots=True)
class LinkedNonlandImprintChoice(LinkedHandImprintChoice):
    operation: str = NONLAND_CHOICE
    handler_id: str = "choice.hand.linked-nonland-imprint.v1"
    capability_dependencies: tuple[str, ...] = NONLAND_REQUIREMENTS
    continuation_fields: tuple[str, ...] = ("op", "schema_version", "player", NONLAND_PAIR, "_hand")
    replay_fixture: str = "linked-nonland-imprint"
    test_modules: tuple[str, ...] = ("tests.test_chrome_mox",)

    @property
    def pair_field(self):
        return NONLAND_PAIR

    def pair(self, effect, actor):
        return nonland_imprint_pair(effect, actor=actor)

    def eligible(self, row):
        return nonland_imprint_eligible(row.types, physical=row.physical_card)

    @property
    def prompt(self):
        return "You may exile a nonland card from your hand."
