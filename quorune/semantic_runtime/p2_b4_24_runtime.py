"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-144`` (``p2-b4-24``).

Cards covered:
1. Zaffai, Thunder Conductor (``02d529df-6299-4e8f-9794-70c8061efdc4``, C21)
   - ``Magecraft — Whenever you cast or copy an instant or sorcery spell,
     scry 1. If that spell's mana value is 5 or greater, create a 4/4 blue
     and red Elemental creature token. If that spell's mana value is 10 or
     greater, Zaffai deals 10 damage to an opponent chosen at random.``

2. Niko Defies Destiny (``e79bf038-071e-448e-ad95-234c207a9575``, KHM)
   - ``I — You gain 2 life for each foretold card you own in exile.``
   - ``II — Add {W}{U}. Spend this mana only to foretell cards or cast
     spells that have foretell.``
   - ``III — Return target card with foretell from your graveyard to your
     hand.``
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ZAFFAI_ORACLE_ID = "02d529df-6299-4e8f-9794-70c8061efdc4"
ZAFFAI_NAME = "Zaffai, Thunder Conductor"
ZAFFAI_CAPABILITY = "trigger.zaffai.magecraft_scry_token_random_damage"
ZAFFAI_TEMPLATE_ID = "p2-b4-24-zaffai-magecraft-v1"
ZAFFAI_OP = "p2_b4_24_zaffai_magecraft"
ZAFFAI_HANDLER_ID = "choice.p2_b4_24.zaffai_magecraft.v1"
ZAFFAI_EVENT = "p2.b4_24.zaffai.magecraft_resolved"
ZAFFAI_TOKEN_NAME = "Elemental"
ZAFFAI_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Elemental",
    "colors": ["U", "R"],
    "power": "4",
    "toughness": "4",
    "keywords": [],
}

NIKO_DEFIES_DESTINY_ORACLE_ID = "e79bf038-071e-448e-ad95-234c207a9575"
NIKO_DEFIES_DESTINY_NAME = "Niko Defies Destiny"

NIKO_CHAPTER_1_CAPABILITY = (
    "saga.niko_defies_destiny.chapter_1_gain_life_per_foretold"
)
NIKO_CHAPTER_1_TEMPLATE_ID = "p2-b4-24-niko-chapter-1-v1"
NIKO_CHAPTER_1_OP = "p2_b4_24_niko_chapter_1"
NIKO_CHAPTER_1_HANDLER_ID = "choice.p2_b4_24.niko_chapter_1.v1"
NIKO_CHAPTER_1_EVENT = "p2.b4_24.niko_defies_destiny.chapter_1_resolved"

NIKO_CHAPTER_2_CAPABILITY = "saga.niko_defies_destiny.chapter_2_add_restricted_wu"
NIKO_CHAPTER_2_TEMPLATE_ID = "p2-b4-24-niko-chapter-2-v1"
NIKO_CHAPTER_2_OP = "p2_b4_24_niko_chapter_2"
NIKO_CHAPTER_2_HANDLER_ID = "choice.p2_b4_24.niko_chapter_2.v1"
NIKO_CHAPTER_2_EVENT = "p2.b4_24.niko_defies_destiny.chapter_2_resolved"
NIKO_RESTRICTED_MANA_STATS_KEY = "p2_b4_24_niko_restricted_mana"

NIKO_CHAPTER_3_CAPABILITY = (
    "saga.niko_defies_destiny.chapter_3_return_foretell_from_graveyard"
)
NIKO_CHAPTER_3_TEMPLATE_ID = "p2-b4-24-niko-chapter-3-v1"
NIKO_CHAPTER_3_OP = "p2_b4_24_niko_chapter_3"
NIKO_CHAPTER_3_HANDLER_ID = "choice.p2_b4_24.niko_chapter_3.v1"
NIKO_CHAPTER_3_EVENT = "p2.b4_24.niko_defies_destiny.chapter_3_resolved"

P2_B4_24_ORACLE_IDS: dict[str, str] = {
    ZAFFAI_NAME: ZAFFAI_ORACLE_ID,
    NIKO_DEFIES_DESTINY_NAME: NIKO_DEFIES_DESTINY_ORACLE_ID,
}

P2_B4_24_OPS: frozenset[str] = frozenset(
    {
        ZAFFAI_OP,
        NIKO_CHAPTER_1_OP,
        NIKO_CHAPTER_2_OP,
        NIKO_CHAPTER_3_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats


def _turn_seed(state: Any) -> Any:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    return getattr(state, "seed", 0)


def _current_turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def _active_opponents(state: Any, actor: str) -> tuple[str, ...]:
    """Return sorted seats of opponents currently in the game."""
    opponents: list[str] = []
    for seat, player in state.players.items():
        if seat == actor:
            continue
        if not bool(getattr(player, "in_game", True)):
            continue
        opponents.append(str(seat))
    return tuple(sorted(opponents))


def select_zaffai_random_opponent(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    spell_ref: str = "",
    ordinal: int = 1,
) -> str | None:
    """Deterministically choose an opponent at random for Zaffai's 10+ MV clause."""
    state = _resolve_state(host_or_query)
    opponents = _active_opponents(state, actor)
    if not opponents:
        return None
    if len(opponents) == 1:
        return opponents[0]
    turn_seq = _current_turn_sequence(state)
    seed = _turn_seed(state)
    material = f"{seed}:p2_b4_24:zaffai:{source_ref}:t{turn_seq}:{spell_ref}:r{ordinal}"
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    index = int.from_bytes(digest[:8], "big") % len(opponents)
    return opponents[index]


def top_n_library_cards(
    host_or_query: Any,
    player: str,
    count: int,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``player``'s library, top-first."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-count:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def _card_effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "db", None)
    if db is not None:
        lookup = getattr(db, "get_by_oracle_id", None) or getattr(db, "get", None)
        if callable(lookup):
            oid = getattr(card, "oracle_id", None)
            if oid:
                rec = lookup(oid)
                if rec is not None:
                    if isinstance(rec, Mapping):
                        return rec
                    raw = {
                        "mana_value": getattr(rec, "mana_value", None),
                        "oracle_text": getattr(rec, "oracle_text", None),
                        "keywords": getattr(rec, "keywords", None),
                    }
                    return raw
    return {}


def is_card_foretold_in_exile(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently a foretold card in exile."""
    if getattr(card, "zone", None) != "exile":
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("foretold") is True or ann.get("is_foretold") is True:
            return True
        if str(ann.get("exile_reason", "")).lower() == "foretell":
            return True
    if bool(getattr(card, "foretold", False)):
        return True
    return False


def count_owned_foretold_cards_in_exile(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of foretold cards owned by ``owner_seat`` in exile."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "owner", None) != owner_seat:
            continue
        if is_card_foretold_in_exile(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def card_has_foretell(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has the foretell keyword ability."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("has_foretell") is True:
            return True
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "foretell" for k in ann_kw):
                return True
        ann_text = ann.get("oracle_text")
        if isinstance(ann_text, str) and "foretell" in ann_text.lower():
            return True

    data = _card_effective_data(host_or_query, card)
    keywords = data.get("keywords")
    if isinstance(keywords, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "foretell" for k in keywords):
            return True
    oracle_text = data.get("oracle_text")
    if isinstance(oracle_text, str) and "foretell" in oracle_text.lower():
        return True

    card_kw = getattr(card, "keywords", None)
    if isinstance(card_kw, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "foretell" for k in card_kw):
            return True
    return False


def legal_graveyard_foretell_cards(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of cards with foretell in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(owner_seat)
    if player_state is None:
        return ()
    graveyard = player_state.zones.get("graveyard", ())
    refs: list[str] = []
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None:
            continue
        if card.zone != "graveyard":
            continue
        if card_has_foretell(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def niko_restricted_mana_entries(
    state_or_host: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return recorded Niko Defies Destiny chapter II restricted mana entries."""
    state = _resolve_state(state_or_host)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    entries = stats.get(NIKO_RESTRICTED_MANA_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in entries if isinstance(entry, Mapping))


def niko_can_spend_restricted_mana_for(action_kind: str) -> bool:
    """Return True if ``action_kind`` is allowed by Niko chapter II's mana restriction."""
    return action_kind in {"foretell", "cast_foretell_spell"}


def _resolve_spell_mana_value(
    host_or_query: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> int:
    for key in ("spell_mana_value", "mana_value"):
        val = raw_effect.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return max(0, int(val))
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("spell_mana_value", "mana_value"):
            val = context.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return max(0, int(val))
        spell_ref = context.get("spell_ref")
        if isinstance(spell_ref, str) and spell_ref:
            card = _card_by_ref(host_or_query, spell_ref)
            if card is not None:
                data = _card_effective_data(host_or_query, card)
                mv = data.get("mana_value")
                if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                    return max(0, int(mv))
                ann = getattr(card, "annotations", None)
                if isinstance(ann, Mapping):
                    mv = ann.get("mana_value")
                    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                        return max(0, int(mv))
    return 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZaffaiMagecraftIntent:
    """Resolve Zaffai's Magecraft trigger: scry 1, token if MV >= 5, 10 dmg if MV >= 10."""

    actor: str
    source_ref: str
    spell_mana_value: int
    top_refs: tuple[str, ...]
    bottom_refs: tuple[str, ...]
    spell_ref: str = ""
    spell_is_copy: bool = False
    ordinal: int = 1

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ZaffaiMagecraftIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ZaffaiMagecraftIntent requires a valid source_ref")
        if type(self.spell_mana_value) is not int or self.spell_mana_value < 0:
            raise SemanticNodeError(
                "ZaffaiMagecraftIntent spell_mana_value must be an int >= 0"
            )
        if not isinstance(self.top_refs, tuple) or not all(
            type(r) is str and r for r in self.top_refs
        ):
            raise SemanticNodeError("ZaffaiMagecraftIntent top_refs must be tuple[str, ...]")
        if not isinstance(self.bottom_refs, tuple) or not all(
            type(r) is str and r for r in self.bottom_refs
        ):
            raise SemanticNodeError(
                "ZaffaiMagecraftIntent bottom_refs must be tuple[str, ...]"
            )
        if type(self.ordinal) is not int or self.ordinal < 1:
            raise SemanticNodeError("ZaffaiMagecraftIntent ordinal must be an int >= 1")


@dataclass(frozen=True, slots=True)
class NikoChapter1Intent:
    """Gain 2 life for each foretold card you own in exile."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter1Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter1Intent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class NikoChapter2Intent:
    """Add {W}{U} restricted to foretelling cards or casting spells with foretell."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter2Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter2Intent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class NikoChapter3Intent:
    """Return target card with foretell from your graveyard to your hand."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter3Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter3Intent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("NikoChapter3Intent requires a valid target_ref")


P2_B4_24_INTENT_TYPES: tuple[type, ...] = (
    ZaffaiMagecraftIntent,
    NikoChapter1Intent,
    NikoChapter2Intent,
    NikoChapter3Intent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_24_OPS:
        return None
    if raw_effect.get("p2_b4_24_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_24_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == ZAFFAI_OP:
        bound["_spell_mana_value"] = _resolve_spell_mana_value(host, item, raw_effect)
        context = getattr(item, "context", None)
        if isinstance(context, Mapping):
            if "spell_ref" in context and context["spell_ref"]:
                bound["_spell_ref"] = str(context["spell_ref"])
            if "spell_is_copy" in context:
                bound["_spell_is_copy"] = bool(context["spell_is_copy"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_zaffai_magecraft(
    sink: Any,
    intent: ZaffaiMagecraftIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.actor)

    # 1. Scry 1
    moved_to_bottom: list[str] = []
    kept_on_top: list[str] = []
    if player_state is not None:
        library = list(player_state.zones.get("library", ()))
        if library and (intent.top_refs or intent.bottom_refs):
            ref_to_oid = {
                card.ref: oid
                for oid in library
                if (card := state.cards.get(oid)) is not None
            }
            bottom_oids = [ref_to_oid[r] for r in intent.bottom_refs if r in ref_to_oid]
            top_oids = [ref_to_oid[r] for r in intent.top_refs if r in ref_to_oid]
            scry_set = set(bottom_oids) | set(top_oids)
            remaining = [oid for oid in library if oid not in scry_set]
            # library[-1] is the top of library; index 0 is the bottom.
            player_state.zones["library"] = (
                list(reversed(bottom_oids)) + remaining + list(reversed(top_oids))
            )
            moved_to_bottom = list(intent.bottom_refs)
            kept_on_top = list(intent.top_refs)

    # 2. If spell's mana value is 5 or greater, create a 4/4 blue and red Elemental token.
    created_token_refs: list[str] = []
    if intent.spell_mana_value >= 5:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name=ZAFFAI_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=dict(ZAFFAI_TOKEN_CHARACTERISTICS),
            reason=ZAFFAI_NAME,
        )
        created_token_refs = list(refs)

    # 3. If spell's mana value is 10 or greater, Zaffai deals 10 damage to a random opponent.
    damaged_opponent: str | None = None
    damage_dealt = 0
    if intent.spell_mana_value >= 10:
        opponent = select_zaffai_random_opponent(
            sink,
            actor=intent.actor,
            source_ref=intent.source_ref,
            spell_ref=intent.spell_ref,
            ordinal=intent.ordinal,
        )
        if opponent is not None and opponent in state.players:
            state.players[opponent].life -= 10
            damaged_opponent = opponent
            damage_dealt = 10

    details: dict[str, Any] = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "spell_is_copy": intent.spell_is_copy,
        "spell_mana_value": intent.spell_mana_value,
        "kept_on_top": kept_on_top,
        "moved_to_bottom": moved_to_bottom,
        "created_token_refs": created_token_refs,
        "damaged_opponent": damaged_opponent,
        "damage_dealt": damage_dealt,
    }
    _log_event(
        sink,
        intent.actor,
        ZAFFAI_EVENT,
        f"{ZAFFAI_NAME}: magecraft resolved (mv={intent.spell_mana_value}, "
        f"tokens={len(created_token_refs)}, dmg={damage_dealt}"
        + (f" to {damaged_opponent}" if damaged_opponent else "")
        + ")",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_1(
    sink: Any,
    intent: NikoChapter1Intent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    foretold_refs = count_owned_foretold_cards_in_exile(sink, intent.actor)
    foretold_count = len(foretold_refs)
    life_gained = foretold_count * 2
    if life_gained > 0:
        state.players[intent.actor].life += life_gained

    details: dict[str, Any] = {
        "outcome": "life_gained" if life_gained > 0 else "no_foretold_cards",
        "source_ref": intent.source_ref,
        "foretold_count": foretold_count,
        "foretold_refs": list(foretold_refs),
        "life_gained": life_gained,
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_1_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} I: {intent.actor} gained {life_gained} life "
        f"({foretold_count} foretold card(s) owned in exile)",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_2(
    sink: Any,
    intent: NikoChapter2Intent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players[intent.actor]
    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict):
        mana_pool["W"] = int(mana_pool.get("W", 0)) + 1
        mana_pool["U"] = int(mana_pool.get("U", 0)) + 1

    restriction_record: dict[str, Any] = {
        "kind": NIKO_RESTRICTED_MANA_STATS_KEY,
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "mana": {"W": 1, "U": 1},
        "restriction": "foretell_or_cast_foretell_only",
        "allowed_actions": ["foretell", "cast_foretell_spell"],
        "turn_sequence": _current_turn_sequence(state),
    }
    stats = _player_stats(state, intent.actor)
    existing = list(stats.get(NIKO_RESTRICTED_MANA_STATS_KEY, ()))
    existing.append(restriction_record)
    stats[NIKO_RESTRICTED_MANA_STATS_KEY] = existing
    _ensure_annotations_list(state).append(dict(restriction_record))

    details: dict[str, Any] = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "mana_added": {"W": 1, "U": 1},
        "restriction": "foretell_or_cast_foretell_only",
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_2_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} II: {intent.actor} added {{W}}{{U}} "
        "(spend only to foretell cards or cast spells with foretell)",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_3(
    sink: Any,
    intent: NikoChapter3Intent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or target.zone != "graveyard"
        or getattr(target, "owner", None) != intent.actor
    ):
        details = {
            "outcome": "fizzled",
            "reason": "target_missing",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            NIKO_CHAPTER_3_EVENT,
            f"{NIKO_DEFIES_DESTINY_NAME} III: fizzled (target missing from graveyard)",
            details,
        )
        return intent.actor, details

    if not card_has_foretell(sink, target):
        details = {
            "outcome": "fizzled",
            "reason": "target_lacks_foretell",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            NIKO_CHAPTER_3_EVENT,
            f"{NIKO_DEFIES_DESTINY_NAME} III: fizzled (target does not have foretell)",
            details,
        )
        return intent.actor, details

    card_name = target.printed_name
    from ..zone_transitions import ZoneTransitionOwner

    moved = ZoneTransitionOwner(sink).move_card(
        target.object_id,
        "hand",
        controller=intent.actor,
        reason=NIKO_DEFIES_DESTINY_NAME,
    )
    moved_ref = getattr(moved, "ref", intent.target_ref)
    details = {
        "outcome": "returned_to_hand",
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "returned_card_ref": moved_ref,
        "card_name": card_name,
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_3_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} III: returned {card_name} from graveyard to hand",
        details,
    )
    return intent.actor, details


def execute_p2_b4_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ZaffaiMagecraftIntent):
        return _execute_zaffai_magecraft(sink, intent)
    if isinstance(intent, NikoChapter1Intent):
        return _execute_niko_chapter_1(sink, intent)
    if isinstance(intent, NikoChapter2Intent):
        return _execute_niko_chapter_2(sink, intent)
    if isinstance(intent, NikoChapter3Intent):
        return _execute_niko_chapter_3(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_24 intent: {type(intent).__name__}")
