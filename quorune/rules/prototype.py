from __future__ import annotations

"""Current trusted Prototype selection and immutable prospective cast views."""

from dataclasses import dataclass, replace
from ..card_programs.admission import program_has_complete_card_program_admission
from ..prototype_model import PrototypeSpec,PROTOTYPE_ANNOTATION,PROTOTYPE_HANDLER
from ..semantic_runtime.prototype import PrototypeAbilityHandler


def compiled_prototype_spec(host, card, *, record=None):
    result=[]
    if record is None:
        record=host.card_record(card)
    if record is None or record.layout not in {'normal','prototype'} or record.faces:return None
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,active_zone='all',event='characteristics.evaluate'):
        if not host.semantic_program_is_current_trusted(program) or not program_has_complete_card_program_admission(program):continue
        for descriptor in program.handlers:
            if descriptor.get('handler_id')==PROTOTYPE_HANDLER:result.append(PrototypeAbilityHandler().validate(descriptor))
    return result[0] if len(result)==1 else None


PROTOTYPE_COPY_FIELD = "copiable_prototype"


@dataclass(frozen=True, slots=True)
class CopiablePrototype:
    """A printed option and the separate status of this spell or permanent."""

    definition: PrototypeSpec
    selected: bool

    def to_dict(self):
        return {"definition": self.definition.to_dict(), "selected": self.selected}

    @classmethod
    def from_dict(cls, value):
        if (type(value) is not dict or set(value) != {"definition", "selected"}
                or type(value["selected"]) is not bool):
            raise ValueError("Malformed copiable Prototype status")
        return cls(PrototypeSpec.from_dict(value["definition"]), value["selected"])


def _copied_prototype(overrides) -> CopiablePrototype | None:
    # Legacy copies have only the individual characteristics. Neither
    # matching stats nor the underlying physical card prove selection.
    if PROTOTYPE_COPY_FIELD not in overrides:
        return None
    return CopiablePrototype.from_dict(overrides[PROTOTYPE_COPY_FIELD])


def _prototype_overrides(card, overrides):
    # A later copy effect takes precedence over a token's creation snapshot.
    if overrides or card.annotations.get("copy_overrides") is not None:
        return overrides
    return card.annotations.get("token_characteristics")


def prototype_copy_fields(host, card, record, overrides):
    # Only trusted declarations can seed an option. Recopies carry a snapshot,
    # never a live reference to the original or permission to cast a new spell.
    if card.face_down:
        return {}
    overrides = _prototype_overrides(card, overrides)
    if overrides is not None:
        snapshot = _copied_prototype(overrides)
        if snapshot is None:
            return {}
    else:
        if record is None or (record.layout != "prototype" and "Prototype" not in record.keywords):
            return {}
        definition = compiled_prototype_spec(host, card, record=record)
        if definition is None:
            return {}
        raw = card.annotations.get(PROTOTYPE_ANNOTATION)
        selected = is_prototyped(card)
        if selected and definition != PrototypeSpec.from_dict(raw):
            raise ValueError("Prototype selection differs from its trusted definition")
        snapshot = CopiablePrototype(definition, selected)
    return {PROTOTYPE_COPY_FIELD: snapshot.to_dict()}


def is_prototyped(card) -> bool:
    if card.zone not in {"stack", "battlefield"} or card.face_down:
        return False
    return bool(prototype_characteristic_values(card))


def prototype_cast_view(host,card,record,cast_method):
    if cast_method!='prototype':return card,record
    from .casting.model import CastProposalError
    spec=compiled_prototype_spec(host,card)
    if spec is None:raise CastProposalError('This card lacks a current trusted Prototype contract',reason='prototype_contract_unavailable')
    view=replace(card,annotations={**card.annotations,PROTOTYPE_ANNOTATION:spec.to_dict(),'prospective_cast_prototype':True})
    values=spec.characteristic_values()
    values["colors"] = tuple(values["colors"])
    return view, replace(record, **values)


def prototype_characteristic_values(card):
    overrides = _prototype_overrides(card, card.annotations.get("copy_overrides"))
    if overrides is not None:
        # A copy effect replaces any prior selection of the copier itself.
        # Supply the selected base before copy exceptions (e.g. fixed P/T)
        # are applied. Never infer a status for an old stat-only snapshot.
        if card.zone not in {"stack", "battlefield"} or card.face_down:
            return {}
        snapshot = _copied_prototype(overrides)
        return snapshot.definition.characteristic_values() if snapshot and snapshot.selected else {}
    raw=card.annotations.get(PROTOTYPE_ANNOTATION)
    if raw is None or (card.zone not in {'stack','battlefield'} and card.annotations.get('prospective_cast_prototype') is not True):return {}
    return PrototypeSpec.from_dict(raw).characteristic_values()


def commit_prototype_cast(card,raw):
    if raw is not None:card.annotations[PROTOTYPE_ANNOTATION]=PrototypeSpec.from_dict(raw).to_dict()


def revalidate_prototype_cast(host,card,details):
    raw=details.get('prototype')
    if details.get('cast_method')!='prototype':
        if raw is not None:raise ValueError('Ordinary casting cannot carry Prototype characteristics')
        return
    proposed=PrototypeSpec.from_dict(raw)
    if proposed!=compiled_prototype_spec(host,card):raise ValueError('Prototype contract changed before commit')
