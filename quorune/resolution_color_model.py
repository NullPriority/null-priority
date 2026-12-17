"""Versioned fixed-color operands; historical version fourteen stays intact."""
from collections.abc import Mapping

from .all_colors import ALL_COLORS
from .entry_designations import EntryDesignationKind, validate_designation
from .resolution_characteristic_model import CHARACTERISTIC_OPERATION, decode_fixed_target_color
from .target_cardinality import validate_selected_target_count

SCOPED_TARGET_COLOR_VERSION=22
TARGET_COLOR_SET_VERSION=23
TARGET_COLOR_VERSIONS=frozenset({SCOPED_TARGET_COLOR_VERSION,TARGET_COLOR_SET_VERSION})
TARGET_COLOR_SCOPE_MECHANIC='fixed-target-color-scope'
TARGET_COLOR_SCOPE_CAPABILITY='zone.object.fixed_resolution_color_scope'

TARGET_COLOR_PROMPT = "Choose a color for the target."
_COLOR_DURATIONS = ("zone_object", "until_end_of_turn")
_COLOR_NAMES = ("White", "Blue", "Black", "Red", "Green")


def targeted_color_choice(duration: str) -> dict:
    """CR 105.1, 105.4. Keep the original option IDs and branch order for replay."""
    return _color_offer(duration, "$controller", "$target.0")


def _color_offer(duration: str, player: str, card: str) -> dict:
    if type(duration) is not str or duration not in _COLOR_DURATIONS:
        raise ValueError("A target color choice requires its exact duration")
    colors = EntryDesignationKind.COLOR.values
    if colors != ALL_COLORS:
        raise ValueError("The entry and resolution color domains disagree")
    return {
        "op": "choose_option", "player": player, "prompt": TARGET_COLOR_PROMPT,
        "options": [{"id": key, "label": label} for key, label in zip(colors, _COLOR_NAMES, strict=True)],
        "then_by_choice": {key: [{
            "op": CHARACTERISTIC_OPERATION, "schema_version": SCOPED_TARGET_COLOR_VERSION,
            "card": card, "colors": [key], "color_mode": "set", "duration": duration,
        }] for key in colors},
    }


def is_targeted_color_choice(effect: Mapping) -> bool:
    """Recognize the saved choice even if its prompt was altered."""
    if effect.get("prompt") == TARGET_COLOR_PROMPT:
        return True
    branches = effect.get("then_by_choice")
    return (isinstance(branches, Mapping) and set(branches) == set(ALL_COLORS)
            and any(isinstance(row, Mapping) and row.get("op") == CHARACTERISTIC_OPERATION
                    and row.get("schema_version") == SCOPED_TARGET_COLOR_VERSION
                    for branch in branches.values() if isinstance(branch, (list, tuple)) for row in branch))


def targeted_color_response(effect: Mapping, response: Mapping, *, controller: str, targets: tuple) -> str:
    """Check the thawed continuation before recording a choice or scheduling its branch."""
    if (effect.get("_choice_actor") != controller or len(targets) != 1
            or type(targets[0]) is not str or not targets[0] or targets[0].startswith("$")):
        raise ValueError("A color choice requires the resolving controller and one announced target")
    if effect.get("_legal_values") != list(ALL_COLORS):
        raise ValueError("A color choice lost its five offered colors")
    if (response.get("action", "choose") != "choose"
            or set(response) - {"action", "choice", "option", "choice_schema"}):
        raise ValueError("Unexpected color choice response")
    supplied = [response[field] for field in ("choice", "option") if field in response]
    if len(supplied) != 1:
        raise ValueError("Submit one color for the target")
    selected = validate_designation(EntryDesignationKind.COLOR, supplied[0])
    # Colors are set by a single branch. A colorless setting is valid for a
    # fixed instruction but cannot stand for any of these five choices.
    offer = {key: value for key, value in effect.items()
             if key not in {"_choice_actor", "_source_ref", "_legal_values", "_stack_label"}}
    if not any(offer == _color_offer(duration, controller, targets[0])
               for duration in _COLOR_DURATIONS):
        raise ValueError("The color offer lost its bound target or singleton result")
    return selected


def decode_resolution_color(effect,*,materialized=False):
    if not isinstance(effect,Mapping):raise ValueError('Color instruction requires a mapping')
    version=effect.get('schema_version');grouped=version==TARGET_COLOR_SET_VERSION
    fields={'op','schema_version','colors','color_mode','duration'}
    fields|={'cards','maximum_targets'} if grouped else {'card'}
    if grouped and 'announced_target_count' in effect:fields.add('announced_target_count')
    allowed=fields|({'_runtime_source','reason'} if materialized else set())
    if (type(version) is not int or version not in TARGET_COLOR_VERSIONS or not fields<=set(effect)<=allowed):
        raise ValueError('Color instruction version or fields are unsupported')
    mode=effect['color_mode']
    if mode not in {'set','add'} or mode=='add' and not effect['colors']:
        raise ValueError('Color operation must set colors or add a printed color')
    common={k:v for k,v in effect.items() if k in {'op','colors','duration'}}
    common.update(schema_version=14,card='color-recipient' if materialized else '$target.0')
    _,colors,duration=decode_fixed_target_color(common,materialized=materialized)
    if grouped:
        maximum=effect['maximum_targets']
        if 'announced_target_count' in effect:
            if effect['announced_target_count'] is not True:raise ValueError('Selected color target count must be true')
            if not materialized:validate_selected_target_count(maximum)
            elif type(maximum) is not int or maximum<1:raise ValueError('Selected color bound must be positive')
        elif type(maximum) is not int or not 1<=maximum<=6:
            raise ValueError('Color set requires a fixed bounded count')
        cards=effect['cards']
        if not materialized:
            if cards!='$targets':raise ValueError('Color set requires its declared target set')
            refs=('$targets',)
        else:
            if (not isinstance(cards,(list,tuple)) or any(type(r) is not str or not r or r.startswith('$') for r in cards)
                    or len(cards)!=len(set(cards)) or len(cards)>maximum):raise ValueError('Resolved color targets are malformed')
            refs=tuple(cards)
    else:
        reference=effect['card']
        if type(reference) is not str or not reference or (reference.startswith('$') if materialized else reference!='$target.0'):
            raise ValueError('Color instruction requires one declared target')
        refs=(reference,)
    return refs,colors,duration,mode
