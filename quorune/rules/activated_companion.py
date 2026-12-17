"""Compiled starting-deck facts and exact activated-permanent companion role."""
from _quorune_rules_native import native_activated_companion_body, native_activated_companion_deck_valid
from ..characteristic_evaluation import type_parts
from ..intrinsic_land_abilities import intrinsic_land_mana_abilities
from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

CAPABILITY='setup.commander.companion_activated_permanents'
EVENT='setup.commander.companion_role'
TEMPLATE='commander-activated-permanent-companion-v1'
ROLE_FIELD='chosen_companion_role'
ROLE_ACTION='companion_to_hand'
REQUIREMENTS={'GENERIC':3,'W':0,'U':0,'B':0,'R':0,'G':0,'C':0}


def matches_keyword(text):
    return native_activated_companion_body(' '.join(text.split()).replace('–','—'))


def runtime_dependencies(program):
    template=getattr(program,'provenance',{}).get('template_id')
    if template!=TEMPLATE and CAPABILITY not in getattr(program,'capability_dependencies',()):return ()
    if ((program.event,program.active_zone)!=(EVENT,'all') or template!=TEMPLATE or program.effects or program.handlers
            or program.destination is not None or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None):
        raise ValueError('Activated companion requires its exact non-executable setup declaration')
    return (CAPABILITY,)


def _front_face(record):
    faces=tuple(record.faces or ())
    return (str(faces[0].get('name') or ''),str(faces[0].get('type_line') or '')) if faces else ('front',record.type_line)


def starting_card_fact(record,semantics):
    from ..card_program_faces import normalized_program_face_id
    face,type_line=_front_face(record)
    types,subtypes,_=type_parts(type_line)
    permanent=bool(types & {'artifact','battle','creature','enchantment','land','planeswalker'})
    if not permanent:return False,False
    if intrinsic_land_mana_abilities(types,subtypes):return True,True
    if semantics is None:raise ValueError('Companion qualification requires compiled starting-deck ability facts')
    programs=semantics.programs_for_oracle(record.oracle_id)
    for program in programs:
        if normalized_program_face_id(record,program)!=face:continue
        if program.event!='activate' and not str(program.ability_id).startswith('ability:catalog:'):continue
        if activated_abilities_from_descriptors(tuple(program.handlers)):
            return True,True
    return True,False


def qualify_starting_deck(card_db,semantics,deck):
    facts=[]
    for entry in deck.entries:
        if entry.board not in {'mainboard','commander'}:continue
        if type(entry.quantity) is not int or entry.quantity<1:raise ValueError('Companion starting deck quantities are malformed')
        facts.append(starting_card_fact(card_db.lookup(entry.name),semantics))
    return native_activated_companion_deck_valid(facts)


def validate_role(card_db,semantics,deck):
    chosen=[entry for entry in deck.entries if entry.board=='companion']
    if not chosen:return None
    if len(chosen)!=1 or chosen[0].quantity!=1:raise ValueError('Choose exactly one companion card')
    entry=chosen[0]; record=card_db.lookup(entry.name)
    if record.legalities.get('commander')!='legal':raise ValueError('Companion must be Commander legal')
    from .commander_companion_roles import companion_starting_name_issue
    starting = (card_db.lookup(row.name) for row in deck.entries if row.board in {"commander", "mainboard"})
    if issue := companion_starting_name_issue(record, starting):
        raise ValueError(issue)

    programs=semantics.programs_for_oracle(record.oracle_id) if semantics is not None else ()
    eligible=[program for program in programs if program.provenance.get('template_id')==TEMPLATE]
    if len(eligible)!=1 or CAPABILITY not in eligible[0].capability_dependencies:
        raise ValueError('The chosen companion has no represented starting-deck requirement')
    runtime_dependencies(eligible[0])
    if not qualify_starting_deck(card_db,semantics,deck):
        raise ValueError('Every permanent card in the starting deck must have an activated ability')
    from ..designated_construction import commander_identity
    commander_names=tuple(deck.commanders) or tuple(entry.name for entry in deck.entries if entry.board=='commander')
    commander_colors=commander_identity(card_db.lookup(name) for name in commander_names)
    if not commander_colors.issuperset(record.color_identity):raise ValueError('Companion color identity exceeds the commanders')
    return entry


def register_companion(card_db,semantics,deck,player,all_seats,cards):
    """Install a separately designated, publicly revealed outside-game card."""
    import uuid
    from ..model import CardInstance
    entry=validate_role(card_db,semantics,deck)
    if entry is None:return None
    record=card_db.lookup(entry.name)
    program,=tuple(program for program in semantics.programs_for_oracle(record.oracle_id)
                   if program.provenance.get('template_id')==TEMPLATE)
    if program.trust_level!='trusted':raise ValueError('Companion setup requires current trusted source authority')
    object_id=uuid.uuid4().hex;ref=f'{player.seat}-companion'
    if any(card.ref==ref for card in cards.values()):raise ValueError('Companion reference collides with an existing object')
    card=CardInstance(object_id=object_id,ref=ref,oracle_id=record.oracle_id,printed_name=record.name,
        owner=player.seat,controller=player.seat,zone='outside',printing=entry.printing,
        known_to=list(all_seats),revealed_to=list(all_seats))
    cards[object_id] = card
    player.stats[ROLE_FIELD]={'schema_version':1,'object_id':object_id,'ref':ref,
        'outside_identity':card.logical_object_id,'program_key':program.key,'used':False}
    return card
