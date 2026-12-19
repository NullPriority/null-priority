"""Status-layer copy snapshots and private-source-free creation identity."""
from copy import deepcopy
from .ability_fragments import canonical_ability_fragment_dicts
from .entry_copy import COPIABLE_ORACLE_FIELD,COPIABLE_FACE_FIELD
from .errors import GameRuleError
from .face_down_characteristics_model import face_down_characteristics_mode
from .morph import MorphError, validated_face_down_mask

ANONYMOUS_FACE_DOWN_SOURCE='custom-copy:face-down'


def _status_mask(card) -> dict:
    try:
        return validated_face_down_mask(card)
    except MorphError as exc:
        raise GameRuleError(str(exc)) from exc


def revealed_face_down_characteristics(host, card) -> dict:
    """CR 708.12 information for an authorized reveal instruction, never a public projection."""
    return _printed_face(host, card, refusal=False)


def _printed_face(host, card, *, refusal):
    from dataclasses import replace
    from .carddb_characteristics import base_card_characteristics
    from .model import CardInstance
    from .rules.composition_faces import _physical_turn_up_face

    if (face_down_characteristics_mode(host) != 1 or not isinstance(card, CardInstance)
            or host.state.cards.get(card.object_id) is not card or card.zone != "battlefield"
            or not card.face_down or card.phased_out is not False
            or card.permanent_composition is not None):
        raise GameRuleError("Reveal requires a current single face-down physical permanent")
    _status_mask(card)
    from .morph import physical_face_down_record
    record = physical_face_down_record(host, card)
    if record is None:
        raise GameRuleError("Missing physical reveal record")
    if record.layout not in {"normal", "transform", "modal_dfc", "flip"}:
        if refusal:
            return {"type_line": _physical_turn_up_face(host, card, is_token=False, record=record)[1]}
        raise GameRuleError("Reveal requires a represented physical face")
    try:
        from .rules.composition_faces import retained_flip_status
        flipped = retained_flip_status(host, card) if record.layout == "flip" else None
        face, _ = _physical_turn_up_face(host, card, is_token=False, record=record, flipped=flipped)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    # Even a layer-1a copy is continuous. Read the isolated printed face,
    # leaving status, disclosed seats, copy history and timestamps untouched.
    physical = replace(card, face_down=False, active_face=face, annotations={})
    return deepcopy(base_card_characteristics(physical, record))


def physical_refusal_type_line(host, card) -> str:
    """Use the identical printed face for refusal and disclosure (CR 708.12)."""
    if face_down_characteristics_mode(host) == 1:
        return _printed_face(host, card, refusal=True)["type_line"]
    from .rules.composition_faces import _physical_turn_up_face
    return _physical_turn_up_face(host, card, is_token=False)[1]


def current_face_down_copy_values(host, card) -> dict | None:
    if face_down_characteristics_mode(host) != 1 or card.face_down is False:
        return None
    mask = _status_mask(card)
    # These methods replace every characteristic at 1b. Do not consult a
    # renderer that also has access to the concealed physical or copied face.
    result = {
        "name": mask["name"], "mana_cost": mask["mana_cost"], "mana_value": mask["mana_value"],
        "type_line": " ".join(mask["card_types"]), "power": str(mask["power"]),
        "toughness": str(mask["toughness"]), "colors": mask["colors"],
        "keywords": mask["abilities"],
        "ability_fragments": canonical_ability_fragment_dicts(mask.get("ability_fragments", [])),
    }
    result.update(oracle_text=mask["text"], executable_oracle_text=mask["text"],
                  loyalty=None, defense=None, produced_mana=[], activated_abilities=[])
    result[COPIABLE_ORACLE_FIELD]=ANONYMOUS_FACE_DOWN_SOURCE
    result[COPIABLE_FACE_FIELD]='front'
    return result


def anonymous_face_down_values(host,values):
    return face_down_characteristics_mode(host)==1 and values.get(COPIABLE_ORACLE_FIELD)==ANONYMOUS_FACE_DOWN_SOURCE


def _anonymous_name(values):
    if type(values.get("name")) is not str:
        raise ValueError("Copied name must retain its exact characteristic string")
    return values["name"]


def copy_object_identity(host,source,values,ref):
    if anonymous_face_down_values(host,values):
        return _anonymous_name(values),'custom-copy:'+host._stable_runtime_id('copy-oracle',ref),None
    return (str(values.get('name') or (source.printed_name if source is not None else 'Copy')),
        source.oracle_id if source is not None else 'custom-copy:'+host._stable_runtime_id('copy-oracle',ref),
        source.active_face if source is not None else None)


def token_snapshot_identity(host,source,values):
    if anonymous_face_down_values(host,values):
        return ANONYMOUS_FACE_DOWN_SOURCE, _anonymous_name(values)
    return source.oracle_id,source.printed_name
