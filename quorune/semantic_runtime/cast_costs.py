from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..cast_cost_modifiers import (
    CastCostAffectedController,
    CastCostModifierError,
    CastCostOrdinal,
    CastCostTurnRelation,
    PublicCastCostModifierSpec,
    PublicCastCostModifierV2Spec,
    SPELL_MANA_FLOOR_CAPABILITY, SPELL_MANA_FLOOR_HANDLER_ID, FixedSpellManaFloorSpec,
)
from ..continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionError
from ..card_program_faces import program_matches_face
from ..casting_payment_keywords import (
    ASSIST_CAPABILITY,
    AffinitySpec,
    AssistSpec,
    CastingPaymentKeywordError,
    DelveSpec,
    ImproviseSpec,
)
from ..convoke import ConvokeError, ConvokeSpec
from ..impending_model import FixedManaImpendingSpec
from ..evoke import (
    EVOKE_CAPABILITY_ID,
    EVOKE_HANDLER_ID,
    EVOKE_RUNTIME_EVENT,
    EvokeError,
    FixedManaEvokeSpec,
)
from ..hand_exile_evoke_model import (
    HandExileEvokeSpec, HAND_EXILE_EVOKE_CAPABILITY, HAND_EXILE_EVOKE_HANDLER_ID,
    HAND_EXILE_EVOKE_DEPENDENCIES,
)
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_query import object_matches_query, object_query_result
from ..self_cast_reductions import (
    CastReductionMetric,
    cast_reduction_multiplier,
    SelfCastReductionError,
    SelfSpellCostReductionSpec,
)
from ..rules.capabilities import load_default_capability_registry
from ..multikicker_model import FixedManaMultikickerSpec
from ..emerge_model import FixedManaEmergeSpec
from ..offering_model import OfferingSpec
from ..disturb_model import FixedManaDisturbSpec
from ..replicate_model import ArtifactReplicateGrant, FixedManaReplicateSpec
from ..conspire_model import FixedConspireSpec
from ..casualty_model import FixedCasualtySpec
from .component_registry import RuntimeComponentRegistry, exact_fields
from .spell_payment_grants import SPELL_PAYMENT_GRANT_HANDLERS, SpellPaymentGrantHandler, SpellPaymentGrantSpec
from .context import SemanticNodeError
from .paid_entry_copy import PaidEntryCopyCostHandler
from .multikicker import FixedManaMultikickerHandler
from .emerge import FixedManaEmergeHandler
from .disturb import FixedManaDisturbHandler, MoreThanMeetsTheEyeHandler
from .replicate import ArtifactReplicateGrantHandler, FixedManaReplicateHandler
from .conspire import FixedConspireHandler
from .casualty import FixedCasualtyHandler
from .bargain import BargainCostHandler
from ..bargain_model import FixedBargainSpec
from ..rules.splice import SpliceSpec
from ..declared_cost_reductions import DeclaredCostReductionSpec
from .declared_cost_reductions import DeclaredCostReductionHandler
from .targeted_spell_costs import TargetedSpellCostHandler
from .activation_costs import FixedActivationCostModifierHandler, TargetedActivationCostModifierHandler, PublicQuantityActivationCostModifierHandler
from ..activation_cost_modifiers import FixedActivationCostModifierSpec
from ..next_spell_costs import active_next_spell_cost_reductions


CONVOKE_ACTIVE_ZONE = "stack"
CONVOKE_COST_EVENT = "cast.cost"
CONVOKE_HANDLER_ID = "casting.payment.convoke.v1"
AFFINITY_HANDLER_ID = "casting.payment.affinity-artifacts.v1"
TYPED_AFFINITY_HANDLER_ID = "casting.payment.affinity.v2"
ASSIST_HANDLER_ID = "casting.payment.assist.v1"
DELVE_HANDLER_ID = "casting.payment.delve.v1"
IMPROVISE_HANDLER_ID = "casting.payment.improvise.v1"
FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID = (
    "casting.cost.modifier.fixed_query"
)
FIXED_SPELL_COST_REDUCTION_EVENT = "cast.cost.modify"
FIXED_SPELL_COST_REDUCTION_HANDLER_ID = (
    "modification.cast-cost.fixed-query.v1"
)
SELF_SPELL_COST_REDUCTION_CAPABILITY_ID = (
    "casting.cost.self_public_reduction"
)
SELF_SPELL_COST_REDUCTION_HANDLER_ID = (
    "modification.cast-cost.self-public.v1"
)
CONDITIONAL_SPELL_COST_HANDLER_ID = 'modification.cast-cost.public-state.v1'


FixedSpellCostReductionSpec = (
    PublicCastCostModifierSpec | PublicCastCostModifierV2Spec
)


@dataclass(frozen=True, slots=True)
class ConvokeCostHandler:
    handler_id: str = CONVOKE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.payment.convoke"
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "601.2i",
        "702.51",
        "702.51a",
        "702.51b",
        "702.51c",
        "702.51d",
    )
    capability_dependencies: tuple[str, ...] = ("casting.payment.convoke",)

    def validate(self, descriptor: Mapping[str, Any]) -> ConvokeSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "payment"},
            field="Convoke cost handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Convoke cost handler ID mismatch")
        if (
            type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Unsupported Convoke cost handler version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"Convoke cost handler must use {self.event}"
            )
        payment = descriptor["payment"]
        if not isinstance(payment, Mapping):
            raise SemanticNodeError("Convoke payment descriptor must be an object")
        try:
            return ConvokeSpec.from_dict(payment)
        except ConvokeError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[ConvokeSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class AffinityCostHandler:
    handler_id: str = AFFINITY_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.payment.affinity_artifacts"
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "702.41",
        "702.41a",
        "702.41b",
    )
    capability_dependencies: tuple[str, ...] = (
        "casting.payment.affinity_artifacts",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> AffinitySpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "payment"},
            field="Affinity cost handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Affinity cost handler ID mismatch")
        if (
            type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Unsupported Affinity cost handler version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"Affinity cost handler must use {self.event}"
            )
        payment = descriptor["payment"]
        if not isinstance(payment, Mapping):
            raise SemanticNodeError("Affinity payment descriptor must be an object")
        exact_fields(
            payment,
            {"schema_version", "kind", "card_type"},
            field="Affinity payment descriptor",
        )
        if (
            type(payment["schema_version"]) is not int
            or payment["schema_version"] != 1
        ):
            raise SemanticNodeError("Unsupported Affinity payment version")
        if payment["kind"] != "affinity" or payment["card_type"] != "artifact":
            raise SemanticNodeError(
                "Affinity payment must be the closed artifact-count family"
            )
        return AffinitySpec.for_quality("artifacts")

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[AffinitySpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class TypedAffinityCostHandler:
    handler_id: str = TYPED_AFFINITY_HANDLER_ID
    schema_version: int = 2
    family: str = "casting.payment.affinity"
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "702.41",
        "702.41a",
        "702.41b",
    )
    capability_dependencies: tuple[str, ...] = ("casting.payment.affinity",)

    def validate(self, descriptor: Mapping[str, Any]) -> AffinitySpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "payment"},
            field="typed Affinity cost handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Typed Affinity handler ID mismatch")
        if (
            type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Unsupported typed Affinity handler version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"Typed Affinity handler must use {self.event}"
            )
        try:
            return AffinitySpec.from_dict(descriptor["payment"])
        except (CastingPaymentKeywordError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[AffinitySpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ImproviseCostHandler:
    handler_id: str = IMPROVISE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.payment.improvise"
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "601.2i",
        "702.126",
        "702.126a",
        "702.126b",
    )
    capability_dependencies: tuple[str, ...] = ("casting.payment.improvise",)

    def validate(self, descriptor: Mapping[str, Any]) -> ImproviseSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "payment"},
            field="Improvise cost handler",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError(
                "Improvise handler identity, version, or event changed"
            )
        try:
            return ImproviseSpec.from_dict(descriptor["payment"])
        except (CastingPaymentKeywordError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self, descriptor: Mapping[str, Any], context: object
    ) -> tuple[ImproviseSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DelveCostHandler:
    handler_id: str = DELVE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.payment.delve"
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "702.66",
        "702.66a",
        "702.66b",
    )
    capability_dependencies: tuple[str, ...] = ("casting.payment.delve",)

    def validate(self, descriptor: Mapping[str, Any]) -> DelveSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "payment"},
            field="Delve cost handler",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError(
                "Delve handler identity, version, or event changed"
            )
        try:
            return DelveSpec.from_dict(descriptor["payment"])
        except (CastingPaymentKeywordError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self, descriptor: Mapping[str, Any], context: object
    ) -> tuple[DelveSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class AssistCostHandler:
    handler_id: str = ASSIST_HANDLER_ID
    schema_version: int = 1
    family: str = ASSIST_CAPABILITY
    event: str = CONVOKE_COST_EVENT
    rule_references: tuple[str, ...] = ("601.2f", "601.2g", "601.2h", "702.132a")
    capability_dependencies: tuple[str, ...] = (ASSIST_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> AssistSpec:
        exact_fields(descriptor, {"handler_id", "schema_version", "event", "payment"},
                     field="Assist cost handler")
        if (descriptor["handler_id"] != self.handler_id or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != self.schema_version or descriptor["event"] != self.event):
            raise SemanticNodeError("Assist handler identity, version, or event changed")
        try:
            return AssistSpec.from_dict(descriptor["payment"])
        except (CastingPaymentKeywordError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[AssistSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class EvokeCostHandler:
    handler_id: str = EVOKE_HANDLER_ID
    schema_version: int = 1
    family: str = EVOKE_CAPABILITY_ID
    event: str = EVOKE_RUNTIME_EVENT
    rule_references: tuple[str, ...] = (
        "601.2f",
        "601.2g",
        "601.2h",
        "702.74",
        "702.74a",
    )
    capability_dependencies: tuple[str, ...] = (EVOKE_CAPABILITY_ID,)

    def validate(self, descriptor: Mapping[str, Any]) -> FixedManaEvokeSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "evoke"},
            field="fixed-mana Evoke handler",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError(
                "Evoke handler identity, version, or event changed"
            )
        try:
            return FixedManaEvokeSpec.from_dict(descriptor["evoke"])
        except (EvokeError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self, descriptor: Mapping[str, Any], context: object
    ) -> tuple[FixedManaEvokeSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class HandExileEvokeCostHandler:
    handler_id: str = HAND_EXILE_EVOKE_HANDLER_ID
    schema_version: int = 1
    family: str = HAND_EXILE_EVOKE_CAPABILITY
    event: str = EVOKE_RUNTIME_EVENT
    rule_references: tuple[str, ...] = ("118.9", "601.2b", "601.2f", "601.2h", "701.13a", "702.74a")
    capability_dependencies: tuple[str, ...] = HAND_EXILE_EVOKE_DEPENDENCIES

    def validate(self, descriptor):
        exact_fields(descriptor, {"handler_id","schema_version","event","evoke",REQUIRES_COMPLETE_CARD_PROGRAM_FIELD},
            field="fixed hand-exile Evoke handler")
        if (descriptor["handler_id"] != self.handler_id or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != 1 or descriptor["event"] != self.event
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError("Hand-exile Evoke identity, version or complete-program boundary changed")
        try:return HandExileEvokeSpec.from_dict(descriptor["evoke"])
        except (TypeError, ValueError) as exc:raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class UntappedSpellManaFloorHandler:
    handler_id: str = SPELL_MANA_FLOOR_HANDLER_ID
    schema_version: int = 1
    family: str = SPELL_MANA_FLOOR_CAPABILITY
    event: str = FIXED_SPELL_COST_REDUCTION_EVENT
    rule_references: tuple[str, ...] = ("601.2f", "601.2g", "601.2h")
    capability_dependencies: tuple[str, ...] = (SPELL_MANA_FLOOR_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> FixedSpellManaFloorSpec:
        exact_fields(descriptor, {"handler_id", "schema_version", "event", "floor", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD},
                     field="untapped final spell mana floor")
        if (descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
                or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError("The spell mana floor requires its exact static descriptor")
        try:
            return FixedSpellManaFloorSpec.from_dict(descriptor["floor"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[FixedSpellManaFloorSpec, ...]:
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class FixedSpellCostReductionHandler:
    handler_id: str = FIXED_SPELL_COST_REDUCTION_HANDLER_ID
    schema_version: int = 3
    family: str = "casting.cost.modifier.fixed_query"
    event: str = FIXED_SPELL_COST_REDUCTION_EVENT
    rule_references: tuple[str, ...] = ("601.2f", "601.2h")
    capability_dependencies: tuple[str, ...] = (
        FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
    )

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> FixedSpellCostReductionSpec:
        version = descriptor.get("schema_version")
        if (
            descriptor.get("handler_id") != self.handler_id
            or type(version) is not int
            or version not in {1, 2, self.schema_version}
            or descriptor.get("event") != self.event
        ):
            raise SemanticNodeError(
                "Spell-cost reduction identity, version, or event changed"
            )
        if version in {2, self.schema_version}:
            exact_fields(
                descriptor,
                {"handler_id", "schema_version", "event", "modifier"},
                field="public fixed spell-cost modifier handler",
            )
            try:
                return (
                    PublicCastCostModifierV2Spec.from_dict(descriptor["modifier"])
                    if version == self.schema_version
                    else PublicCastCostModifierSpec.from_dict(
                        descriptor["modifier"]
                    )
                )
            except (CastCostModifierError, TypeError) as exc:
                raise SemanticNodeError(str(exc)) from exc
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "affected_controller",
                "predicate",
                "generic_reduction",
            },
            field="legacy fixed spell-cost reduction handler",
        )
        if descriptor["affected_controller"] != "source_controller":
            raise SemanticNodeError(
                "Legacy spell-cost reductions support only the source controller"
            )
        amount = descriptor["generic_reduction"]
        if type(amount) is not int or amount < 1:
            raise SemanticNodeError(
                "Spell-cost reduction must be a positive generic amount"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(descriptor["predicate"])
        except (ObjectQueryError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        try:
            return PublicCastCostModifierSpec(
                affected_controller=(
                    CastCostAffectedController.SOURCE_CONTROLLER
                ),
                predicates_any=(predicate,),
                generic_adjustment=-amount,
            )
        except CastCostModifierError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[FixedSpellCostReductionSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ConditionalSpellCostModifierHandler(FixedSpellCostReductionHandler):
    """Gate the existing typed modifier with one shared public-state condition."""
    handler_id: str = CONDITIONAL_SPELL_COST_HANDLER_ID
    schema_version: int = 4
    capability_dependencies: tuple[str, ...] = (
        FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID, 'continuous.characteristics.fixed_public_state',
    )

    def validate(self, descriptor):
        exact_fields(descriptor, {'handler_id','schema_version','event','modifier','source_condition'},
            field='conditional public spell-cost modifier')
        if (descriptor['handler_id'] != self.handler_id or type(descriptor['schema_version']) is not int
                or descriptor['schema_version'] != self.schema_version or descriptor['event'] != self.event):
            raise SemanticNodeError('Conditional spell-cost modifier identity changed')
        try:
            FixedPublicStateConditionSpec.from_dict(descriptor['source_condition'])
        except (FixedPublicStateConditionError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return FixedSpellCostReductionHandler().validate({
            'handler_id':FIXED_SPELL_COST_REDUCTION_HANDLER_ID, 'schema_version':3,
            'event':self.event, 'modifier':descriptor['modifier'],
        })


@dataclass(frozen=True, slots=True)
class SelfSpellCostReductionHandler:
    handler_id: str = SELF_SPELL_COST_REDUCTION_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.cost.modifier.self_public"
    event: str = FIXED_SPELL_COST_REDUCTION_EVENT
    rule_references: tuple[str, ...] = ("601.2f", "601.2h")
    capability_dependencies: tuple[str, ...] = (
        SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
    )

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> SelfSpellCostReductionSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "reduction"},
            field="self spell-cost reduction handler",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError(
                "Self spell-cost reduction identity, version, or event changed"
            )
        try:
            return SelfSpellCostReductionSpec.from_dict(
                descriptor["reduction"]
            )
        except (SelfCastReductionError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[SelfSpellCostReductionSpec, ...]:
        del context
        return (self.validate(descriptor),)


from ..rules.plot_cost_reduction import PlotCostReduction


class CastCostComponentRegistry(
    RuntimeComponentRegistry[
        object,
        ConvokeSpec
        | AffinitySpec
        | ImproviseSpec
        | DelveSpec
        | FixedManaEvokeSpec
        | HandExileEvokeSpec
        | FixedManaImpendingSpec
        | FixedSpellCostReductionSpec
        | FixedSpellManaFloorSpec
        | SelfSpellCostReductionSpec
        | FixedManaMultikickerSpec
        | FixedManaEmergeSpec
        | OfferingSpec
        | FixedManaDisturbSpec
        | FixedManaReplicateSpec
        | ArtifactReplicateGrant
        | FixedConspireSpec
        | FixedCasualtySpec
        | FixedBargainSpec
        | SpellPaymentGrantSpec
        | SpliceSpec
        | DeclaredCostReductionSpec
        | FixedActivationCostModifierSpec
        | PlotCostReduction,
    ]
):
    pass


@lru_cache(maxsize=1)
def default_cast_cost_component_registry() -> CastCostComponentRegistry:
    from ..rules.eminence_dragon_cost import EminenceDragonCostHandler
    from ..rules.eminence_sphinx_cost import EminenceSphinxCostHandler
    from ..rules.plot_cost_reduction import ControllerPlotCostReductionHandler
    from .chosen_type_cast_costs import (
        ChosenTypeSpellCostModifierHandler, LinkedCardTypeSpellCostModifierHandler, NonlandImprintSpellCostModifierHandler,
    )
    from .chosen_name_cast_costs import (
        CHOSEN_NAME_CAST_COST_CAPABILITY,
        ChosenNameSpellCostIncreaseHandler,
    )
    from .global_alternative_costs import GlobalAlternativeCostHandler
    from .offering import OfferingCostHandler
    from .splice_costs import SpliceCostHandler
    from .impending import FixedManaImpendingHandler
    from .target_count_costs import FixedManaPerTargetCostHandler
    from .optional_life_costs import OptionalLifeColorReductionHandler
    from .turn_cast_grants import GrantedEscapeHandler, TurnCastGrantHandler, turn_cast_rider_handlers, qualified_turn_grant_handlers
    registry = CastCostComponentRegistry(
        (
            AffinityCostHandler(),
            AssistCostHandler(),
            ConvokeCostHandler(),
            DelveCostHandler(),
            EvokeCostHandler(),
            HandExileEvokeCostHandler(),
            FixedManaImpendingHandler(),
            FixedSpellCostReductionHandler(),
            UntappedSpellManaFloorHandler(),
            ControllerPlotCostReductionHandler(),
            EminenceSphinxCostHandler(),
            EminenceDragonCostHandler(),
            TargetedSpellCostHandler(),
            ConditionalSpellCostModifierHandler(),
            ChosenTypeSpellCostModifierHandler(),
            LinkedCardTypeSpellCostModifierHandler(),
            NonlandImprintSpellCostModifierHandler(),
            ImproviseCostHandler(),
            SelfSpellCostReductionHandler(),
            TypedAffinityCostHandler(),
            PaidEntryCopyCostHandler(),
            FixedManaMultikickerHandler(),
            FixedManaEmergeHandler(),
            OfferingCostHandler(),
            FixedManaDisturbHandler(),
            MoreThanMeetsTheEyeHandler(),
            FixedManaReplicateHandler(),
            ArtifactReplicateGrantHandler(),
            SpliceCostHandler(),
            FixedConspireHandler(),
            FixedCasualtyHandler(),
            BargainCostHandler(),
            DeclaredCostReductionHandler(),
            FixedActivationCostModifierHandler(),
            TargetedActivationCostModifierHandler(),
            PublicQuantityActivationCostModifierHandler(),
            GlobalAlternativeCostHandler(),
            FixedManaPerTargetCostHandler(),
            OptionalLifeColorReductionHandler(),
            TurnCastGrantHandler(),
            GrantedEscapeHandler(),
            *turn_cast_rider_handlers(),
            *qualified_turn_grant_handlers(),
            *(SpellPaymentGrantHandler(kind) for kind in SPELL_PAYMENT_GRANT_HANDLERS),
        )
    )
    capabilities = load_default_capability_registry()
    if capabilities.capability(CHOSEN_NAME_CAST_COST_CAPABILITY) is not None:
        registry.register(ChosenNameSpellCostIncreaseHandler())
    from ..rules.turn_cast_grant_model import TURN_CAST_SERRA_CAPABILITY
    if capabilities.capability(TURN_CAST_SERRA_CAPABILITY) is not None:
        from .turn_cast_grants import death_exile_life_turn_grant_handler

        registry.register(death_exile_life_turn_grant_handler())
    from ..rules.turn_cast_grant_model import TURN_CAST_SUBTYPE_RETRACE_CAPABILITY
    if capabilities.capability(TURN_CAST_SUBTYPE_RETRACE_CAPABILITY) is not None:
        from .turn_cast_grants import subtype_retrace_turn_grant_handler

        registry.register(subtype_retrace_turn_grant_handler())
    from ..rules.optional_life_cost_model import BLACK_PHYREXIAN_LIFE_CAPABILITY
    if capabilities.capability(BLACK_PHYREXIAN_LIFE_CAPABILITY) is not None:
        from .optional_life_costs import BlackToPhyrexianLifeHandler

        registry.register(BlackToPhyrexianLifeHandler())
    from ..rules.creature_type_cost_reduction import (
        CAPABILITY_ID as CREATURE_TYPE_COST_REDUCTION_CAPABILITY,
        CreatureTypeCostReductionStaticHandler,
    )
    if capabilities.capability(CREATURE_TYPE_COST_REDUCTION_CAPABILITY) is not None:
        registry.register(CreatureTypeCostReductionStaticHandler())
    return registry.freeze_with_capabilities(capabilities)


def convoke_handler_descriptor() -> dict[str, Any]:
    return {
        "handler_id": CONVOKE_HANDLER_ID,
        "schema_version": 1,
        "event": CONVOKE_COST_EVENT,
        "payment": ConvokeSpec().to_dict(),
    }


def affinity_handler_descriptor(
    spec: AffinitySpec | None = None,
) -> dict[str, Any]:
    if spec is not None:
        return {
            "handler_id": TYPED_AFFINITY_HANDLER_ID,
            "schema_version": 2,
            "event": CONVOKE_COST_EVENT,
            "payment": spec.to_dict(),
        }
    return {
        "handler_id": AFFINITY_HANDLER_ID,
        "schema_version": 1,
        "event": CONVOKE_COST_EVENT,
        "payment": {
            "schema_version": 1,
            "kind": "affinity",
            "card_type": "artifact",
        },
    }


def improvise_handler_descriptor() -> dict[str, Any]:
    return {
        "handler_id": IMPROVISE_HANDLER_ID,
        "schema_version": 1,
        "event": CONVOKE_COST_EVENT,
        "payment": ImproviseSpec().to_dict(),
    }


def delve_handler_descriptor() -> dict[str, Any]:
    return {
        "handler_id": DELVE_HANDLER_ID,
        "schema_version": 1,
        "event": CONVOKE_COST_EVENT,
        "payment": DelveSpec().to_dict(),
    }


def assist_handler_descriptor() -> dict[str, Any]:
    return {"handler_id": ASSIST_HANDLER_ID, "schema_version": 1,
            "event": CONVOKE_COST_EVENT, "payment": AssistSpec().to_dict()}


def evoke_handler_descriptor(spec: FixedManaEvokeSpec) -> dict[str, Any]:
    return {
        "handler_id": EVOKE_HANDLER_ID,
        "schema_version": 1,
        "event": EVOKE_RUNTIME_EVENT,
        "evoke": spec.to_dict(),
    }


def hand_exile_evoke_handler_descriptor(spec: HandExileEvokeSpec) -> dict[str, Any]:
    return {"handler_id":HAND_EXILE_EVOKE_HANDLER_ID,"schema_version":1,"event":EVOKE_RUNTIME_EVENT,
        "evoke":spec.to_dict(),REQUIRES_COMPLETE_CARD_PROGRAM_FIELD:True}


class FixedSpellCostReductionHost(Protocol):
    semantics: Any
    card_db: Any
    state: Any
    active_seats: Sequence[str]

    def _semantic_event_sources(
        self,
        *,
        zones: set[str] | None = None,
    ) -> Sequence[Any]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self,
        type_line: str,
    ) -> tuple[set[str], set[str], set[str]]: ...

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _current_turn_history(self, kind: str) -> Sequence[Any]: ...

    def _effective_static_component_key_map(
        self,
    ) -> Mapping[str, Sequence[str]]: ...

    def _fixed_public_state_condition_holds(
        self, source: Any, condition: FixedPublicStateConditionSpec, *, require_available: bool = False,
    ) -> bool: ...


def _modifier_controller_applies(
    spec: FixedSpellCostReductionSpec,
    *,
    source_controller: str,
    caster: str,
) -> bool:
    if spec.affected_controller is CastCostAffectedController.ALL_PLAYERS:
        return True
    if spec.affected_controller is CastCostAffectedController.SOURCE_CONTROLLER:
        return caster == source_controller
    return caster != source_controller


def _modifier_context_applies(
    host: FixedSpellCostReductionHost,
    spec: FixedSpellCostReductionSpec,
    *,
    source_controller: str,
    caster: str,
    origin: str,
    spell_mana_cost: str | None = None,
) -> bool:
    if not _modifier_controller_applies(
        spec,
        source_controller=source_controller,
        caster=caster,
    ):
        return False
    active_player = str(host.state.active_player or "")
    if (
        spec.turn_relation is CastCostTurnRelation.SOURCE_CONTROLLER_TURN
        and active_player != source_controller
    ) or (
        spec.turn_relation
        is CastCostTurnRelation.NOT_SOURCE_CONTROLLER_TURN
        and active_player == source_controller
    ) or (
        spec.turn_relation is CastCostTurnRelation.NOT_CASTER_TURN
        and active_player == caster
    ):
        return False
    if spec.cast_origin_zones and origin not in spec.cast_origin_zones:
        return False
    if spec.excluded_cast_origin_zones and origin in spec.excluded_cast_origin_zones:
        return False
    if isinstance(spec, PublicCastCostModifierV2Spec) and spec.requires_x_cost:
        from ..rules.x_cost_spell_history import mana_cost_contains_x, x_cost_spells_cast_this_turn

        return (
            mana_cost_contains_x(spell_mana_cost)
            and x_cost_spells_cast_this_turn(host.state, caster) == 0
        )
    prior_casts = sum(
        getattr(event, "actor", None) == caster
        and any(
            _turn_history_types_match(event, predicate)
            for predicate in spec.predicates_any
        )
        for event in host._current_turn_history("spell_cast")
    )
    if spec.ordinal is CastCostOrdinal.FIRST and prior_casts != 0:
        return False
    if spec.ordinal is CastCostOrdinal.SECOND and prior_casts != 1:
        return False
    return True


def _turn_history_types_match(
    event: Any,
    predicate: ObjectQuerySpec,
) -> bool:
    types = {str(value).casefold() for value in getattr(event, "types", ())}
    return bool(
        set(predicate.types_all) <= types
        and (
            not predicate.types_any
            or bool(set(predicate.types_any).intersection(types))
        )
        and not set(predicate.excluded_types).intersection(types)
    )


def _current_public_cost_programs(host: FixedSpellCostReductionHost):
    """Return live, face-correct public cost programs whose abilities still apply."""
    static_component_key_map: Mapping[str, Sequence[str]] | None = None
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if (
            source.zone != "battlefield"
            or source.phased_out
            or source.controller not in host.active_seats
        ):
            continue
        record = host.card_record(source)
        if record is None:
            continue
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id,
            active_zone="battlefield",
            event=FIXED_SPELL_COST_REDUCTION_EVENT,
        ):
            if (
                not host.semantic_program_is_current_trusted(program)
                or not program_matches_face(record, program, source)
            ):
                continue
            from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

            if CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage:
                if static_component_key_map is None:
                    static_component_key_map = (
                        host._effective_static_component_key_map()
                    )
                if program.key not in set(
                    static_component_key_map.get(source.object_id, ())
                ):
                    continue
            yield source, program


def spell_mana_floor_program_dependencies(program) -> tuple[str, ...]:
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    marked = tuple(row for row in program.handlers if row.get("handler_id") == SPELL_MANA_FLOOR_HANDLER_ID)
    if not marked and SPELL_MANA_FLOOR_CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != (FIXED_SPELL_COST_REDUCTION_EVENT, "battlefield")
            or len(marked) != 1 or tuple(program.handlers) != marked or program.effects
            or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None
            or not {"static_ability", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("The final spell mana floor requires its complete current battlefield static ability")
    return (SPELL_MANA_FLOOR_CAPABILITY,)


def active_spell_mana_floor(host: FixedSpellCostReductionHost) -> int:
    """Read the active floor before the chosen price starts being paid."""
    semantics = getattr(host, "semantics", None)
    if semantics is None or not any(
        SPELL_MANA_FLOOR_CAPABILITY in program.capability_dependencies
        for program in semantics.programs_for_event(FIXED_SPELL_COST_REDUCTION_EVENT)
    ):
        return 0
    registry = default_cast_cost_component_registry()
    floor = 0
    for source, program in _current_public_cost_programs(host):
        if source.tapped:
            continue
        for descriptor in program.handlers:
            if descriptor.get("handler_id") == SPELL_MANA_FLOOR_HANDLER_ID:
                spec, = registry.lower(descriptor, source)
                floor = max(floor, spec.minimum_mana)
    return floor


def apply_final_spell_mana_floor(option: dict[str, Any], minimum_mana: int) -> None:
    """Add only the final generic shortfall before tap or other payment methods."""
    if not minimum_mana:
        return
    requirements = option["requirements"]
    shortfall = minimum_mana - sum(requirements.values())
    if shortfall > 0:
        requirements["GENERIC"] += shortfall
        option.setdefault("cost_increases", []).append({"kind": "minimum_total_mana", "count": shortfall})


def _nonland_imprint_cast_types(host, source, descriptor):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..rules.nonland_imprint_cost import nonland_imprint_cost_pair

    pair = nonland_imprint_cost_pair(descriptor)
    source_identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    types = set()
    for identity in current_linked_ability_exile(host, source=source_identity, ability_pair=pair):
        card = host.state.cards[identity.object_id]
        if not card.face_down:
            data = host._effective_card_data(card)
            types.update(host._type_parts(str(data.get("type_line") or ""))[0])
    return tuple(sorted(types))


def active_fixed_spell_cost_reductions(
    host: FixedSpellCostReductionHost,
    seat: str,
    card: Any,
    *,
    cast_type_line: str | None = None,
    face_down_method: str | None = None,
) -> tuple[FixedSpellCostReductionSpec, ...]:
    """Collect applicable trusted reducers at the casting boundary."""

    from ..cast_cost_modifiers import CHOSEN_TYPE_CAST_COST_HANDLER_ID
    from ..compiled_cast_timing import prospective_conditional_flash_spell_data
    from ..linked_card_type import COST_HANDLER as LINKED_CARD_TYPE_COST_HANDLER, bound_card_type
    from ..rules.casting.source_placement import prospective_cost_spell_row
    from ..rules.nonland_imprint_cost import COST_HANDLER as NONLAND_IMPRINT_COST_HANDLER
    from .chosen_name_cast_costs import CHOSEN_NAME_CAST_COST_HANDLER_ID

    prospective_row = None
    effective = dict(prospective_conditional_flash_spell_data(host,card,seat,face_down_method=face_down_method))
    if cast_type_line is not None:
        effective["type_line"] = cast_type_line
    row = object_query_result(
        card,
        effective,
        type_parts=host._type_parts(str(effective.get("type_line") or "")),
        known_to_actor=True,
        attached_to_ref=None,
    )
    registry = default_cast_cost_component_registry()
    reductions: list[FixedSpellCostReductionSpec] = []
    chosen_handlers = {
        CHOSEN_TYPE_CAST_COST_HANDLER_ID,
        CHOSEN_NAME_CAST_COST_HANDLER_ID,
        LINKED_CARD_TYPE_COST_HANDLER,
        NONLAND_IMPRINT_COST_HANDLER,
    }
    for source, program in _current_public_cost_programs(host):
        for descriptor in program.handlers:
            handler_id = descriptor.get("handler_id")
            if handler_id not in chosen_handlers | {
                FIXED_SPELL_COST_REDUCTION_HANDLER_ID, CONDITIONAL_SPELL_COST_HANDLER_ID,
            }:
                continue
            if handler_id == CONDITIONAL_SPELL_COST_HANDLER_ID:
                condition = FixedPublicStateConditionSpec.from_dict(descriptor['source_condition'])
                if not host._fixed_public_state_condition_holds(source, condition, require_available=True):
                    continue
            if handler_id == NONLAND_IMPRINT_COST_HANDLER:
                if source.controller != seat:
                    continue
                operand = _nonland_imprint_cast_types(host, source, descriptor)
            elif handler_id == LINKED_CARD_TYPE_COST_HANDLER:
                operand = bound_card_type(source, program.key)
            elif handler_id == CHOSEN_NAME_CAST_COST_HANDLER_ID:
                operand = (source, str(effective.get("name") or card.printed_name))
            else:
                operand = source
            lowered = registry.lower(descriptor, operand)
            if not lowered:
                continue
            spec, = lowered
            assert isinstance(spec, FixedSpellCostReductionSpec)
            spell_row = row
            power_bound = spec.minimum_spell_power if isinstance(spec, PublicCastCostModifierV2Spec) else None
            if handler_id in chosen_handlers or power_bound is not None:
                if prospective_row is None:
                    prospective_row = prospective_cost_spell_row(
                        host, seat, card, cast_type_line=cast_type_line, face_down_method=face_down_method,
                    )
                spell_row = prospective_row
            if power_bound is not None and (spell_row.effective_power is None or spell_row.effective_power < power_bound):
                continue
            if (
                _modifier_context_applies(
                    host,
                    spec,
                    source_controller=source.controller,
                    caster=seat,
                    origin=card.zone,
                    spell_mana_cost=str(effective.get("mana_cost") or ""),
                )
                and any(
                    object_matches_query(spell_row, predicate)
                    for predicate in spec.predicates_any
                )
            ):
                # Do not inspect an inset for a different caster or spell type.
                qualification = spec.qualification if isinstance(spec, PublicCastCostModifierV2Spec) else None
                if qualification is not None and (
                    face_down_method is not None or not qualification.matches(host, card)
                ):
                    continue
                if isinstance(spec, PublicCastCostModifierV2Spec) and (
                    (
                        spec.minimum_mana_value is not None
                        and row.mana_value < spec.minimum_mana_value
                    )
                    or (
                        spec.maximum_mana_value is not None
                        and row.mana_value > spec.maximum_mana_value
                    )
                ):
                    continue
                if (
                    isinstance(spec, PublicCastCostModifierV2Spec)
                    and spec.multiplier is not None
                ):
                    multiplier = cast_reduction_multiplier(
                        host,
                        seat,
                        CastReductionMetric.from_dict(spec.multiplier),
                        source=source,
                    )
                    if not multiplier:
                        continue
                    resolved_fields = {
                        "mana_adjustment": tuple(
                            (key, amount * multiplier)
                            for key, amount in spec.mana_adjustment
                        ),
                        "multiplier": None,
                    }
                    if spec.requires_x_cost:
                        resolved_fields.update(schema_version=2, requires_x_cost=False)
                    spec = replace(spec, **resolved_fields)
                reductions.append(spec)
    from ..rules.eminence_subtype_costs import active_reductions as active_eminence_reductions
    from ..rules.first_face_down_cast_discount import active_first_face_down_cast_discounts
    from .mana_casting_obscuring_panoptic_runtime import active_p2_b2_06_face_down_cost_reductions
    from .static_cast_rules import active_first_creature_cost_reductions

    return (
        tuple(reductions)
        + active_eminence_reductions(host, seat, card, row, face_down_method=face_down_method)
        + active_next_spell_cost_reductions(host, seat, card, cast_type_line, face_down_method)
        + active_first_creature_cost_reductions(host, seat, row)
        + active_p2_b2_06_face_down_cost_reductions(
            host, seat, card, cast_type_line=cast_type_line, face_down_method=face_down_method,
        )
        + active_first_face_down_cast_discounts(
            host, seat, card, cast_type_line=cast_type_line, face_down_method=face_down_method,
        )
    )


__all__ = [
    "AFFINITY_HANDLER_ID",
    "AffinityCostHandler",
    "AffinitySpec",
    "CONVOKE_ACTIVE_ZONE",
    "CONVOKE_COST_EVENT",
    "CONVOKE_HANDLER_ID",
    "CastCostComponentRegistry",
    "ConvokeCostHandler",
    "ASSIST_HANDLER_ID",
    "DELVE_HANDLER_ID",
    "DelveCostHandler",
    "DelveSpec",
    "EvokeCostHandler",
    "FixedManaEvokeSpec",
    "FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID",
    "FIXED_SPELL_COST_REDUCTION_EVENT",
    "FIXED_SPELL_COST_REDUCTION_HANDLER_ID",
    "FixedSpellCostReductionHandler",
    "FixedSpellCostReductionSpec",
    "SELF_SPELL_COST_REDUCTION_CAPABILITY_ID",
    "SELF_SPELL_COST_REDUCTION_HANDLER_ID",
    "SelfSpellCostReductionHandler",
    "IMPROVISE_HANDLER_ID",
    "ImproviseCostHandler",
    "ImproviseSpec",
    "TYPED_AFFINITY_HANDLER_ID",
    "TypedAffinityCostHandler",
    "active_fixed_spell_cost_reductions",
    "affinity_handler_descriptor",
    "assist_handler_descriptor",
    "convoke_handler_descriptor",
    "delve_handler_descriptor",
    "default_cast_cost_component_registry",
    "evoke_handler_descriptor",
    "improvise_handler_descriptor",
]
