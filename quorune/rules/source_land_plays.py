from __future__ import annotations

"""Source-zone land permissions sharing an existing casting-grant allowance."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib

from ..replacement.immutable import FrozenMap,thaw_value
from ..semantic_runtime.action_permissions import land_play_permission_options
from .turn_cast_grant_model import TURN_CAST_GRANT_FIELD,validate_turn_cast_grant_use


@dataclass(frozen=True,slots=True)
class SourceLandPlayChoice:
    permission_id: str
    numeric_permission: str
    source_use: FrozenMap

    def __post_init__(self):
        if not isinstance(self.source_use,FrozenMap):object.__setattr__(self,'source_use',FrozenMap(self.source_use))
        spec=validate_turn_cast_grant_use(self.source_use)
        if (not spec.allow_land_play or not self.permission_id or not self.numeric_permission
                or spec.per_permanent_type and self.source_use.get("permanent_type") != "land"):
            raise ValueError('Source land choice requires a shared land grant and numeric allowance')


def source_land_play_choices(host, player, card, *, face_name=None):
    from .zone_action_permissions import compiled_land_play_permission
    from .casting.turn_cast_grants import current_turn_cast_grants,finalize_turn_cast_grant_option
    numeric=land_play_permission_options(host,player)
    if not numeric:return ()
    # A grant for one face cannot pay for another face's play.
    face = None
    if face_name:
        record = host.card_record(card)
        if record is None:
            return ()
        face = next((candidate for candidate in host._land_play_faces(record)
                     if candidate and candidate.get("name", "").casefold() == str(face_name).casefold()), None)
        if face is None:
            return ()
    independent = compiled_land_play_permission(
        host, player, card, include_source_grants=False, land_face=face,
    )
    grants=current_turn_cast_grants(host,player,card,for_land=True)
    result=[]
    from .share_the_spoils import has_share_the_spoils_play_permission
    if independent or has_share_the_spoils_play_permission(host, player, card):
        result.append(numeric[0])
    for use in grants:
        for permission in numeric[:1]:
            price={'id':'land-play:'+permission,TURN_CAST_GRANT_FIELD:deepcopy(use)}
            finalize_turn_cast_grant_option(price)
            result.append(SourceLandPlayChoice(price['id'],permission,FrozenMap(price[TURN_CAST_GRANT_FIELD])))
    return tuple(result)


def source_land_offer_variants(host,player,card,offer):
    variants=[]
    for index,choice in enumerate(source_land_play_choices(host, player, card, face_name=offer.get("face"))):
        row=deepcopy(offer)
        identity=choice.permission_id if isinstance(choice,SourceLandPlayChoice) else choice
        row['land_play_permission']=identity
        if index:row['id']+=':permission-'+hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]
        if isinstance(choice,SourceLandPlayChoice):
            row['permission_source']=choice.source_use['source_ref']
            row['label']+=' using '+choice.source_use['source_label']
        variants.append(row)
    if not variants and card.zone == "graveyard":
        from ..semantic_runtime.static_control_07_runtime import eighth_doctor_land_play_selection
        eighth = eighth_doctor_land_play_selection(host, player, card, face_name=offer.get("face"))
        if eighth is not None:
            row = deepcopy(offer)
            row["land_play_permission"] = eighth.numeric_permission
            row["permission_source"] = eighth.source_ref
            row["label"] += f" using {eighth.source_ref}"
            variants.append(row)
    return variants


def commit_source_land_choice(host,player,choice,*,played_card=None):
    from .casting.turn_cast_grants import commit_turn_cast_grant_use,underlying_cast_cost_option_id
    use=thaw_value(choice.source_use)
    option={'id':choice.permission_id,TURN_CAST_GRANT_FIELD:use}
    underlying_cast_cost_option_id(option)
    if host.state.active_player!=player:
        raise ValueError('Shared land allowance must be used during its controller turn')
    commit_turn_cast_grant_use(host,option,caster=player,permanent=played_card)


def reserve_land_origin(host, seat, card, *, resolving):
    """Capture the source incarnation before the land moves and its temporary grants expire."""
    from ..opponent_library_exile import consume_free_one_batch
    from .share_the_spoils import capture_play
    from ..zone_object_state import reveal_exiled_card

    shared = capture_play(host, seat, card) if resolving is None else None
    consume_free_one_batch(host.state, seat, card)
    card.annotations.pop("temporary_play_permission", None)
    if resolving is None and card.zone == "exile" and card.face_down:
        reveal_exiled_card(card, viewers=host.seats)
    return shared
