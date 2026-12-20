"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-111`` (``p2-b3-51``).

Cards covered:
1. Vivien's Stampede (``b0700c79-f948-4235-ad87-f8c6079a368a``, NCC)
   - ``Each creature you control gains vigilance, trample, and melee until end
     of turn.``
   - ``At the beginning of the next main phase this turn, draw a card for each
     player who was dealt combat damage this turn.``

2. Zndrsplt's Judgment (``7aacfc42-be6c-46a8-b474-f43a1b6b2ef8``, BBD)
   - ``For each player, choose friend or foe. Each friend creates a token
     that's a copy of a creature they control. Each foe returns a creature they
     control to its owner's hand.``
   - Scryfall ruling (2018-06-08): Friends perform their specified actions
     before foes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VIVIEN_STAMPEDE_ORACLE_ID = "b0700c79-f948-4235-ad87-f8c6079a368a"
VIVIEN_STAMPEDE_NAME = "Vivien's Stampede"
VIVIEN_STAMPEDE_GRANT_CAPABILITY = "spell.viviens_stampede.grant_keywords_and_melee_eot"
VIVIEN_STAMPEDE_DELAYED_DRAW_CAPABILITY = (
    "trigger.viviens_stampede.next_main_phase_draw_combat_damaged_players"
)
VIVIEN_STAMPEDE_GRANT_TEMPLATE_ID = "p2-b3-51-viviens-stampede-grant-v1"
VIVIEN_STAMPEDE_DELAYED_DRAW_TEMPLATE_ID = "p2-b3-51-viviens-stampede-delayed-draw-v1"
VIVIEN_STAMPEDE_GRANT_OP = "p2_b3_51_viviens_stampede_grant"
VIVIEN_STAMPEDE_DELAYED_DRAW_OP = "p2_b3_51_viviens_stampede_delayed_draw"
VIVIEN_STAMPEDE_GRANT_HANDLER_ID = "choice.p2_b3_51.viviens_stampede_grant.v1"
VIVIEN_STAMPEDE_DELAYED_DRAW_HANDLER_ID = (
    "choice.p2_b3_51.viviens_stampede_delayed_draw.v1"
)
VIVIEN_STAMPEDE_GRANTED_KEYWORDS: tuple[str, ...] = ("vigilance", "trample", "melee")
VIVIEN_STAMPEDE_GRANT_EVENT = "p2.b3_51.viviens_stampede.keywords_granted"
VIVIEN_STAMPEDE_MELEE_EVENT = "p2.b3_51.viviens_stampede.melee_triggered"
VIVIEN_STAMPEDE_DELAYED_DRAW_EVENT = "p2.b3_51.viviens_stampede.delayed_draw"
VIVIEN_STAMPEDE_GRANT_ANNOTATION_KIND = "p2_b3_51_granted_keywords_eot"
VIVIEN_STAMPEDE_DELAYED_DRAW_ANNOTATION_KIND = "p2_b3_51_delayed_draw"

ZNDRSPLTS_JUDGMENT_ORACLE_ID = "7aacfc42-be6c-46a8-b474-f43a1b6b2ef8"
ZNDRSPLTS_JUDGMENT_NAME = "Zndrsplt's Judgment"
ZNDRSPLTS_JUDGMENT_CAPABILITY = "spell.zndrsplts_judgment.friend_or_foe_copy_or_bounce"
ZNDRSPLTS_JUDGMENT_TEMPLATE_ID = "p2-b3-51-zndrsplts-judgment-v1"
ZNDRSPLTS_JUDGMENT_OP = "p2_b3_51_zndrsplts_judgment"
ZNDRSPLTS_JUDGMENT_HANDLER_ID = "choice.p2_b3_51.zndrsplts_judgment.v1"
ZNDRSPLTS_JUDGMENT_EVENT = "p2.b3_51.zndrsplts_judgment.resolved"
FRIEND_OR_FOE_CHOICES: tuple[str, ...] = ("friend", "foe")

P2_B3_51_ORACLE_IDS: dict[str, str] = {
    VIVIEN_STAMPEDE_NAME: VIVIEN_STAMPEDE_ORACLE_ID,
    ZNDRSPLTS_JUDGMENT_NAME: ZNDRSPLTS_JUDGMENT_ORACLE_ID,
}

P2_B3_51_OPS: frozenset[str] = frozenset(
    {
        VIVIEN_STAMPEDE_GRANT_OP,
        VIVIEN_STAMPEDE_DELAYED_DRAW_OP,
        ZNDRSPLTS_JUDGMENT_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _is_on_battlefield(sink: Any, card: Any) -> bool:
    if getattr(card, "zone", None) == "battlefield":
        return True
    ctrl = getattr(card, "controller", None)
    if isinstance(ctrl, str) and ctrl in sink.state.players:
        bf = sink.state.players[ctrl].zones.get("battlefield", ())
        return card.object_id in bf
    return False


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host, "db", None)
    oid = getattr(card, "oracle_id", None)
    if db is not None and isinstance(oid, str) and oid:
        try:
            rec = db.by_oracle_id(oid)
            tl = getattr(rec, "type_line", None)
            if isinstance(tl, str) and tl.strip():
                return tl
        except Exception:
            pass
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_creature_row(row: Any) -> bool:
    tl = getattr(row, "type_line", None)
    if not isinstance(tl, str) or not tl.strip():
        ann = getattr(row, "annotations", None)
        if isinstance(ann, Mapping):
            tl = ann.get("type_line")
    if not isinstance(tl, str) or not tl.strip():
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def _ensure_state_annotations(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def melee_pump_amount(opponents_attacked_this_combat: int) -> int:
    """CR 702.121: melee gives +N/+N where N is opponents attacked this combat."""
    return max(0, int(opponents_attacked_this_combat))


def card_has_melee(card: Any, turn_sequence: int) -> bool:
    """Return True if ``card`` currently has melee (granted EOT this turn or innate)."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("p2_b3_51_melee_eot_turn") == turn_sequence:
            return True
        granted = ann.get("granted_keywords_eot")
        if isinstance(granted, (list, tuple, set)) and "melee" in granted:
            if ann.get("p2_b3_51_stampede_turn", turn_sequence) == turn_sequence:
                return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set)) and any(
            str(k).lower() == "melee" for k in kws
        ):
            return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set)) and any(
        str(k).lower() == "melee" for k in kws_attr
    ):
        return True
    return False


def apply_melee_trigger_bonus(
    sink: Any,
    attacker_ref: str,
    opponents_attacked_this_combat: int,
) -> dict[str, Any]:
    """Apply CR 702.121 melee attack trigger bonus (+N/+N until end of turn)."""
    card = _card_by_ref(sink, attacker_ref)
    if card is None or not _is_on_battlefield(sink, card):
        return {"applied": False, "bonus": 0, "skipped_reason": "attacker_missing"}
    current_turn = int(getattr(sink.state, "turn_sequence", 0))
    if not card_has_melee(card, current_turn):
        return {"applied": False, "bonus": 0, "skipped_reason": "no_melee"}
    bonus = melee_pump_amount(opponents_attacked_this_combat)
    if not isinstance(getattr(card, "annotations", None), dict):
        card.annotations = {}
    if bonus > 0:
        prev_p = int(card.annotations.get("melee_power_bonus_eot", 0))
        prev_t = int(card.annotations.get("melee_toughness_bonus_eot", 0))
        card.annotations["melee_power_bonus_eot"] = prev_p + bonus
        card.annotations["melee_toughness_bonus_eot"] = prev_t + bonus
        card.annotations["melee_bonus_turn"] = current_turn
    _emit_event(
        sink,
        VIVIEN_STAMPEDE_MELEE_EVENT,
        f"{card.printed_name} melee trigger gives +{bonus}/+{bonus} until end of turn.",
        {
            "controller": card.controller,
            "attacker_ref": attacker_ref,
            "opponents_attacked": int(opponents_attacked_this_combat),
            "bonus": bonus,
        },
        changed_players=[card.controller],
        actor=card.controller,
    )
    return {
        "applied": bonus > 0,
        "attacker_ref": attacker_ref,
        "bonus": bonus,
    }


def players_dealt_combat_damage_this_turn(
    state: Any,
    *,
    damaged_player_ids: tuple[str, ...] | list[str] = (),
) -> tuple[str, ...]:
    """Return distinct player IDs in ``state.players`` who were dealt combat damage this turn."""
    valid_players = set(getattr(state, "players", {}).keys())
    current_turn = getattr(state, "turn_sequence", None)
    found: set[str] = set()

    for pid in damaged_player_ids:
        if isinstance(pid, str) and pid in valid_players:
            found.add(pid)

    direct_set = getattr(state, "combat_damaged_players_this_turn", None)
    if isinstance(direct_set, (list, tuple, set, frozenset)):
        for pid in direct_set:
            if isinstance(pid, str) and pid in valid_players:
                found.add(pid)

    for ann in getattr(state, "annotations", ()):
        if not isinstance(ann, Mapping):
            continue
        ann_turn = ann.get("turn_sequence")
        if current_turn is not None and ann_turn is not None and ann_turn != current_turn:
            continue
        code = str(ann.get("code") or ann.get("kind") or "")
        is_combat_dmg = (
            code in ("combat_damage_dealt", "damage.dealt", "combat_damage")
            and ann.get("combat", True) is True
            and (ann.get("target_kind") in (None, "player"))
        )
        if not is_combat_dmg:
            continue
        amt = ann.get("amount", 1)
        try:
            if int(amt) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        target_player = (
            ann.get("damaged_player")
            or ann.get("target_player")
            or ann.get("player")
            or ann.get("target")
        )
        if isinstance(target_player, str) and target_player in valid_players:
            found.add(target_player)

    history = getattr(state, "turn_history", None)
    if history is not None:
        h_turn = getattr(history, "turn_sequence", None)
        if current_turn is None or h_turn is None or h_turn == current_turn:
            for ev in getattr(history, "events", ()):
                ev_turn = getattr(ev, "turn_sequence", None)
                if current_turn is not None and ev_turn is not None and ev_turn != current_turn:
                    continue
                ev_kind = str(getattr(ev, "kind", "") or getattr(ev, "event", "") or "")
                if ev_kind not in ("combat_damage_dealt", "damage_dealt", "damage.dealt"):
                    continue
                ev_combat = getattr(ev, "combat", ev_kind == "combat_damage_dealt")
                if not ev_combat:
                    continue
                target_kind = getattr(ev, "target_kind", "player")
                if target_kind not in (None, "player"):
                    continue
                target_player = (
                    getattr(ev, "damaged_player", None)
                    or getattr(ev, "target_player", None)
                    or getattr(ev, "player", None)
                    or getattr(ev, "target", None)
                )
                if isinstance(target_player, str) and target_player in valid_players:
                    found.add(target_player)

    return tuple(sorted(found))


def _draw_cards_for_player(sink: Any, player_id: str, count: int, reason: str) -> int:
    if count <= 0:
        return 0
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            result = draw_fn(player_id, count, reason=reason)
        except TypeError:
            result = draw_fn(player_id, count)
        if isinstance(result, int):
            return result
        if isinstance(result, (list, tuple)):
            return len(result)
        return count

    player = sink.state.players.get(player_id)
    if player is None:
        return 0
    drawn = 0
    lib = player.zones.setdefault("library", [])
    hand = player.zones.setdefault("hand", [])
    for _ in range(count):
        if not lib:
            break
        oid = lib.pop(0)
        card = sink.state.cards.get(oid)
        if card is not None:
            card.zone = "hand"
        hand.append(oid)
        drawn += 1
    return drawn


def _copy_token_characteristics(host: Any, card: Any) -> dict[str, Any]:
    tl = _card_type_line(host, card) or "Creature"
    types, subtypes, supertypes = type_parts(tl)
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else {}

    eff = getattr(host, "_effective_card_data", None)
    eff_data = eff(card) if callable(eff) else None
    eff_map = eff_data if isinstance(eff_data, Mapping) else {}

    db_rec = None
    db = getattr(host, "db", None)
    oid = getattr(card, "oracle_id", None)
    if db is not None and isinstance(oid, str) and oid:
        try:
            db_rec = db.by_oracle_id(oid)
        except Exception:
            db_rec = None

    power = (
        eff_map.get("power")
        if eff_map.get("power") is not None
        else ann_map.get("power", getattr(db_rec, "power", None))
    )
    toughness = (
        eff_map.get("toughness")
        if eff_map.get("toughness") is not None
        else ann_map.get("toughness", getattr(db_rec, "toughness", None))
    )
    colors = list(
        eff_map.get("colors")
        or ann_map.get("colors")
        or getattr(db_rec, "colors", None)
        or []
    )
    keywords = list(
        eff_map.get("keywords")
        or ann_map.get("keywords")
        or getattr(db_rec, "keywords", None)
        or []
    )
    mana_cost = (
        eff_map.get("mana_cost")
        or ann_map.get("mana_cost")
        or getattr(db_rec, "mana_cost", "")
        or ""
    )
    mana_value = (
        eff_map.get("mana_value")
        if eff_map.get("mana_value") is not None
        else ann_map.get("mana_value", getattr(db_rec, "mana_value", 0))
    )
    oracle_text = (
        eff_map.get("oracle_text")
        or ann_map.get("oracle_text")
        or getattr(db_rec, "oracle_text", "")
        or ""
    )
    name = getattr(card, "printed_name", None) or "Creature"
    token_tl = tl if tl.lower().startswith("token ") else f"Token {tl}"

    return {
        "name": name,
        "type_line": token_tl,
        "types": [t.title() for t in types],
        "subtypes": [s.title() for s in subtypes],
        "supertypes": [s.title() for s in supertypes],
        "colors": colors,
        "power": power if power is not None else 0,
        "toughness": toughness if toughness is not None else 0,
        "mana_cost": mana_cost,
        "mana_value": mana_value if mana_value is not None else 0,
        "keywords": keywords,
        "oracle_text": oracle_text,
    }


def _player_order(state: Any, actor: str) -> tuple[str, ...]:
    players = list(getattr(state, "players", {}).keys())
    if not players:
        return (actor,)
    try:
        ordered = list(apnap_order(state, actor))
        if ordered:
            return tuple(ordered)
    except Exception:
        pass
    if actor in players:
        idx = players.index(actor)
        return tuple(players[idx:] + players[:idx])
    return tuple(players)


def controlled_creature_refs(query: Any, player_id: str) -> tuple[str, ...]:
    """Return sorted refs of creatures on the battlefield controlled by ``player_id``."""
    refs: list[str] = []
    rows = query.objects(zones=("battlefield",), controller=player_id)
    for row in rows:
        if getattr(row, "controller", None) != player_id:
            continue
        if not is_creature_row(row):
            continue
        ref = getattr(row, "ref", None) or getattr(row, "object_id", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ViviensStampedeGrantIntent:
    actor: str
    source_ref: str = ""
    reason: str = "Vivien's Stampede keyword grant and delayed draw setup"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ViviensStampedeGrantIntent requires actor")


@dataclass(frozen=True, slots=True)
class ViviensStampedeDelayedDrawIntent:
    actor: str
    source_ref: str = ""
    turn_sequence: int | None = None
    damaged_player_ids: tuple[str, ...] = ()
    reason: str = "Vivien's Stampede next main phase delayed draw"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ViviensStampedeDelayedDrawIntent requires actor")
        for pid in self.damaged_player_ids:
            if not isinstance(pid, str) or not pid:
                raise SemanticNodeError(
                    f"ViviensStampedeDelayedDrawIntent invalid player id: {pid!r}"
                )


@dataclass(frozen=True, slots=True)
class ZndrspltsJudgmentIntent:
    actor: str
    friends: tuple[str, ...] = ()
    foes: tuple[str, ...] = ()
    copy_choices: tuple[tuple[str, str], ...] = ()
    bounce_choices: tuple[tuple[str, str], ...] = ()
    reason: str = "Zndrsplt's Judgment resolution"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ZndrspltsJudgmentIntent requires actor")
        for pair in self.copy_choices:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not all(isinstance(x, str) and x for x in pair)
            ):
                raise SemanticNodeError(
                    f"ZndrspltsJudgmentIntent invalid copy_choices entry: {pair!r}"
                )
        for pair in self.bounce_choices:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not all(isinstance(x, str) and x for x in pair)
            ):
                raise SemanticNodeError(
                    f"ZndrspltsJudgmentIntent invalid bounce_choices entry: {pair!r}"
                )


P2_B3_51_INTENT_TYPES = (
    ViviensStampedeGrantIntent,
    ViviensStampedeDelayedDrawIntent,
    ZndrspltsJudgmentIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_51_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ViviensStampedeGrantIntent):
        return intent.actor, _execute_viviens_stampede_grant(sink, intent)
    if isinstance(intent, ViviensStampedeDelayedDrawIntent):
        return intent.actor, _execute_viviens_stampede_delayed_draw(sink, intent)
    if isinstance(intent, ZndrspltsJudgmentIntent):
        return intent.actor, _execute_zndrsplts_judgment(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_51 intent: {type(intent).__name__}")


def _execute_viviens_stampede_grant(
    sink: Any, intent: ViviensStampedeGrantIntent
) -> dict[str, Any]:
    current_turn = int(getattr(sink.state, "turn_sequence", 0))
    affected_refs: list[str] = []

    for card in sink.state.cards.values():
        if getattr(card, "controller", None) != intent.actor:
            continue
        if not _is_on_battlefield(sink, card):
            continue
        if not is_creature_card(sink, card):
            continue
        if not isinstance(getattr(card, "annotations", None), dict):
            card.annotations = {}
        existing = list(card.annotations.get("granted_keywords_eot", ()))
        for kw in VIVIEN_STAMPEDE_GRANTED_KEYWORDS:
            if kw not in existing:
                existing.append(kw)
        card.annotations["granted_keywords_eot"] = existing
        card.annotations["p2_b3_51_melee_eot_turn"] = current_turn
        card.annotations["p2_b3_51_stampede_turn"] = current_turn
        affected_refs.append(card.ref)

    state_anns = _ensure_state_annotations(sink.state)
    state_anns.append(
        {
            "kind": VIVIEN_STAMPEDE_GRANT_ANNOTATION_KIND,
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "turn_sequence": current_turn,
            "affected_refs": tuple(affected_refs),
            "keywords": VIVIEN_STAMPEDE_GRANTED_KEYWORDS,
        }
    )
    state_anns.append(
        {
            "kind": VIVIEN_STAMPEDE_DELAYED_DRAW_ANNOTATION_KIND,
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "turn_sequence": current_turn,
            "fired": False,
        }
    )

    _emit_event(
        sink,
        VIVIEN_STAMPEDE_GRANT_EVENT,
        (
            f"{VIVIEN_STAMPEDE_NAME} granted vigilance, trample, and melee "
            f"until end of turn to {len(affected_refs)} creature(s)."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "affected_refs": tuple(affected_refs),
            "keywords": VIVIEN_STAMPEDE_GRANTED_KEYWORDS,
            "turn_sequence": current_turn,
            "delayed_draw_scheduled": True,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "affected_refs": tuple(affected_refs),
        "keywords": VIVIEN_STAMPEDE_GRANTED_KEYWORDS,
        "turn_sequence": current_turn,
        "delayed_draw_scheduled": True,
    }


def _execute_viviens_stampede_delayed_draw(
    sink: Any, intent: ViviensStampedeDelayedDrawIntent
) -> dict[str, Any]:
    current_turn = int(getattr(sink.state, "turn_sequence", 0))
    if intent.turn_sequence is not None and int(intent.turn_sequence) != current_turn:
        _emit_event(
            sink,
            VIVIEN_STAMPEDE_DELAYED_DRAW_EVENT,
            f"{VIVIEN_STAMPEDE_NAME} delayed draw expired (turn mismatch).",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "drawn": 0,
                "damaged_players": (),
                "fired": False,
                "skipped_reason": "expired_turn",
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {
            "drawn": 0,
            "damaged_players": (),
            "fired": False,
            "skipped_reason": "expired_turn",
        }

    # Prevent firing more than once for the same scheduled delayed trigger on this turn.
    state_anns = _ensure_state_annotations(sink.state)
    matching_entry = None
    for ann in state_anns:
        if (
            isinstance(ann, dict)
            and ann.get("kind") == VIVIEN_STAMPEDE_DELAYED_DRAW_ANNOTATION_KIND
            and ann.get("controller") == intent.actor
            and ann.get("turn_sequence") == current_turn
            and (not intent.source_ref or ann.get("source_ref") == intent.source_ref)
        ):
            if ann.get("fired") is False:
                matching_entry = ann
                break
            else:
                matching_entry = ann

    if matching_entry is not None and matching_entry.get("fired") is True:
        return {
            "drawn": 0,
            "damaged_players": (),
            "fired": False,
            "skipped_reason": "already_fired",
        }

    damaged_players = players_dealt_combat_damage_this_turn(
        sink.state,
        damaged_player_ids=intent.damaged_player_ids,
    )
    drawn = _draw_cards_for_player(sink, intent.actor, len(damaged_players), intent.reason)
    if matching_entry is not None:
        matching_entry["fired"] = True

    _emit_event(
        sink,
        VIVIEN_STAMPEDE_DELAYED_DRAW_EVENT,
        (
            f"{VIVIEN_STAMPEDE_NAME} delayed draw: {intent.actor} drew {drawn} "
            f"card(s) for {len(damaged_players)} combat-damaged player(s)."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "drawn": drawn,
            "damaged_players": damaged_players,
            "turn_sequence": current_turn,
            "fired": True,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "drawn": drawn,
        "damaged_players": damaged_players,
        "turn_sequence": current_turn,
        "fired": True,
    }


def _execute_zndrsplts_judgment(
    sink: Any, intent: ZndrspltsJudgmentIntent
) -> dict[str, Any]:
    from ..token_creation import create_tokens

    created_tokens: list[dict[str, str]] = []
    bounced_refs: list[dict[str, str]] = []
    changed_players: set[str] = {intent.actor}

    # CR / Scryfall 2018-06-08 ruling: Friends perform their actions BEFORE foes.
    for friend, chosen_ref in intent.copy_choices:
        changed_players.add(friend)
        source_card = _card_by_ref(sink, chosen_ref)
        if source_card is None or not _is_on_battlefield(sink, source_card):
            continue
        if getattr(source_card, "controller", None) != friend:
            continue
        if not is_creature_card(sink, source_card):
            continue
        chars = _copy_token_characteristics(sink, source_card)
        refs = create_tokens(
            sink,
            friend,
            name=f"{chars['name']} Token",
            quantity=1,
            tapped=False,
            characteristics=chars,
            reason=intent.reason,
        )
        for tok_ref in refs:
            tok = _card_by_ref(sink, str(tok_ref))
            if tok is not None:
                if not isinstance(getattr(tok, "annotations", None), dict):
                    tok.annotations = {}
                tok.annotations["copy_of_ref"] = chosen_ref
                tok.annotations["is_token"] = True
            created_tokens.append(
                {
                    "player": friend,
                    "copy_of_ref": chosen_ref,
                    "token_ref": str(tok_ref),
                }
            )

    for foe, chosen_ref in intent.bounce_choices:
        changed_players.add(foe)
        target_card = _card_by_ref(sink, chosen_ref)
        if target_card is None or not _is_on_battlefield(sink, target_card):
            continue
        if getattr(target_card, "controller", None) != foe:
            continue
        if not is_creature_card(sink, target_card):
            continue
        owner = getattr(target_card, "owner", foe)
        changed_players.add(owner)
        move_fn = getattr(sink, "move_card", None)
        if callable(move_fn):
            move_fn(target_card.object_id, "hand", controller=owner, reason=intent.reason)
        else:
            bf = sink.state.players[foe].zones.get("battlefield", [])
            if target_card.object_id in bf:
                bf.remove(target_card.object_id)
            target_card.zone = "hand"
            target_card.controller = owner
            sink.state.players[owner].zones.setdefault("hand", []).append(
                target_card.object_id
            )
        bounced_refs.append(
            {
                "player": foe,
                "owner": owner,
                "bounced_ref": chosen_ref,
            }
        )

    _emit_event(
        sink,
        ZNDRSPLTS_JUDGMENT_EVENT,
        (
            f"{ZNDRSPLTS_JUDGMENT_NAME}: created {len(created_tokens)} token copy/copies "
            f"for friend(s), then bounced {len(bounced_refs)} creature(s) for foe(s)."
        ),
        {
            "controller": intent.actor,
            "friends": intent.friends,
            "foes": intent.foes,
            "created_tokens": tuple(created_tokens),
            "bounced_refs": tuple(bounced_refs),
            "resolution_order": "friends_then_foes",
        },
        changed_players=sorted(changed_players),
        actor=intent.actor,
    )
    return {
        "friends": intent.friends,
        "foes": intent.foes,
        "created_tokens": tuple(created_tokens),
        "bounced_refs": tuple(bounced_refs),
        "resolution_order": "friends_then_foes",
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_51_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_51_OPS:
        return None
    if raw_effect.get("p2_b3_51_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_51_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    state = getattr(host, "state", None)
    if op == VIVIEN_STAMPEDE_DELAYED_DRAW_OP and state is not None:
        if "_turn_sequence" not in bound:
            bound["_turn_sequence"] = int(getattr(state, "turn_sequence", 0))

    if op == ZNDRSPLTS_JUDGMENT_OP and state is not None and isinstance(actor, str) and actor:
        if not bound.get("_players"):
            bound["_players"] = list(_player_order(state, actor))

    return bound
