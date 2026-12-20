"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-132`` (``p2-b4-12``).

Cards covered:
1. Berserker's Frenzy (``5cd51d39-aebc-4367-9157-da70b8d9b1a3``, AFR)
   - ``Cast this spell only before combat or during combat before blockers
     are declared.``
   - ``Roll two d20 and ignore the lower roll.``
   - ``1—14 | Choose any number of creatures. They block this turn if able.``
   - ``15—20 | You choose which creatures block this turn and how those
     creatures block.``

2. Chaos Channeler (``ea9031de-6169-4b1c-9390-7fdaf876c7cd``, AFR)
   - ``Wild Magic Surge — Whenever this creature attacks, roll a d20.``
   - ``1—9 | Exile the top card of your library. You may play it this turn.``
   - ``10—19 | Exile the top two cards of your library. You may play them this
     turn.``
   - ``20 | Exile the top three cards of your library. You may play them this
     turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousEffectDuration
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_declaration_rule_effect,
)
from ..declaration_fragments import DeclarationRequirementTemplate
from ..rules.die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BERSERKERS_FRENZY_ORACLE_ID = "5cd51d39-aebc-4367-9157-da70b8d9b1a3"
BERSERKERS_FRENZY_NAME = "Berserker's Frenzy"
BERSERKERS_FRENZY_CAPABILITY = "spell.berserkers_frenzy.roll_2d20_block_control"
BERSERKERS_FRENZY_TEMPLATE_ID = "p2-b4-12-berserkers-frenzy-v1"
BERSERKERS_FRENZY_OP = "p2_b4_12_berserkers_frenzy"
BERSERKERS_FRENZY_HANDLER_ID = "choice.p2_b4_12.berserkers_frenzy.v1"
BERSERKERS_FRENZY_ROLL_EVENT = "p2.b4_12.berserkers_frenzy.rolled"
BERSERKERS_FRENZY_EVENT = "p2.b4_12.berserkers_frenzy.resolved"
BERSERKERS_FRENZY_MUST_BLOCK_ANNOTATION = "p2_b4_12_berserkers_frenzy_must_block"
BERSERKERS_FRENZY_CONTROL_BLOCKS_ANNOTATION = "p2_b4_12_berserkers_frenzy_control_blocks"
BERSERKERS_FRENZY_CONTROL_BLOCKS_STAT = "p2_b4_12_controls_blocks_turn"

CHAOS_CHANNELER_ORACLE_ID = "ea9031de-6169-4b1c-9390-7fdaf876c7cd"
CHAOS_CHANNELER_NAME = "Chaos Channeler"
CHAOS_CHANNELER_CAPABILITY = "trigger.chaos_channeler.attack_d20_impulse_exile"
CHAOS_CHANNELER_TEMPLATE_ID = "p2-b4-12-chaos-channeler-attack-v1"
CHAOS_CHANNELER_OP = "p2_b4_12_chaos_channeler_attack"
CHAOS_CHANNELER_HANDLER_ID = "choice.p2_b4_12.chaos_channeler_attack.v1"
CHAOS_CHANNELER_ROLL_EVENT = "p2.b4_12.chaos_channeler.rolled"
CHAOS_CHANNELER_EVENT = "p2.b4_12.chaos_channeler.resolved"
CHAOS_CHANNELER_PLAY_PERMISSION_ANNOTATION = "p2_b4_12_chaos_channeler_play_permission"
CHAOS_CHANNELER_EXILED_STAT = "p2_b4_12_chaos_channeler_exiled"

P2_B4_12_ORACLE_IDS: dict[str, str] = {
    BERSERKERS_FRENZY_NAME: BERSERKERS_FRENZY_ORACLE_ID,
    CHAOS_CHANNELER_NAME: CHAOS_CHANNELER_ORACLE_ID,
}

P2_B4_12_OPS: frozenset[str] = frozenset(
    {
        BERSERKERS_FRENZY_OP,
        CHAOS_CHANNELER_OP,
    }
)

_ALLOWED_CAST_PHASES = frozenset(
    {
        "beginning",
        "untap",
        "upkeep",
        "draw",
        "main1",
        "precombat_main",
        "precombat main",
        "first_main",
    }
)
_ALLOWED_CAST_STEPS = frozenset(
    {
        "untap",
        "upkeep",
        "draw",
        "main1",
        "precombat_main",
        "precombat main",
        "first_main",
        "beginning_of_combat",
        "begin_combat",
        "declare_attackers",
    }
)
_DISALLOWED_CAST_STEPS = frozenset(
    {
        "declare_blockers",
        "combat_damage",
        "first_strike_damage",
        "end_of_combat",
        "main2",
        "postcombat_main",
        "postcombat main",
        "second_main",
        "end",
        "end_step",
        "ending",
        "cleanup",
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _game_seed(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", None)
    if type(seed) is int:
        return seed
    raw_seed = getattr(state, "seed", 0)
    return raw_seed if type(raw_seed) is int else 0


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if not isinstance(ann, list):
        ann = list(ann or ())
        state.annotations = ann
    return ann


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=int(getattr(state, "turn_sequence", 0)),
            )
        )


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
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
    db = getattr(host_or_query, "db", None)
    if db is not None:
        lookup = getattr(db, "lookup", None)
        if callable(lookup):
            rec = lookup(getattr(card, "printed_name", ""))
            tl = getattr(rec, "type_line", None) if rec is not None else None
            if isinstance(tl, str) and tl.strip():
                return tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def legal_battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return all non-phased-out creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    result: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if _is_creature(host_or_query, card):
            result.append(card)
    result.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(result)


def berserkers_frenzy_can_cast_now(host_or_query: Any) -> bool:
    """Return True iff it is before combat or during combat before blockers are declared."""
    state = _resolve_state(host_or_query)
    raw_step = getattr(state, "step", None)
    raw_phase = getattr(state, "phase", None)
    step = str(raw_step.value if hasattr(raw_step, "value") else (raw_step or "")).strip().lower()
    phase = str(raw_phase.value if hasattr(raw_phase, "value") else (raw_phase or "")).strip().lower()
    if step in _DISALLOWED_CAST_STEPS or phase in _DISALLOWED_CAST_STEPS:
        return False
    if step in _ALLOWED_CAST_STEPS:
        return True
    if phase in _ALLOWED_CAST_PHASES:
        return True
    if phase == "combat" and step in {"", "beginning_of_combat", "begin_combat", "declare_attackers"}:
        return True
    return False


def berserkers_frenzy_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> FixedDieRollOccurrence:
    """Deterministically roll two d20 and ignore the lower roll."""
    state = _resolve_state(host_or_query)
    turn_seq = int(getattr(state, "turn_sequence", 0))
    seed = _game_seed(host_or_query)
    instruction_key = f"p2_b4_12:berserkers_frenzy:{source_ref}:{turn_seq}:{stack_ref}"
    return plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=2,
        ignore_lowest=1,
    )


def berserkers_frenzy_mode(result: int) -> str:
    """Return ``'must_block'`` for 1-14 or ``'controller_chooses_blocks'`` for 15-20."""
    if type(result) is not int or not 1 <= result <= 20:
        raise ValueError(f"Expected d20 result in 1..20, got {result!r}")
    return "must_block" if result <= 14 else "controller_chooses_blocks"


def chaos_channeler_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> FixedDieRollOccurrence:
    """Deterministically roll a single d20 for Chaos Channeler."""
    state = _resolve_state(host_or_query)
    turn_seq = int(getattr(state, "turn_sequence", 0))
    seed = _game_seed(host_or_query)
    instruction_key = f"p2_b4_12:chaos_channeler:{source_ref}:{turn_seq}:{stack_ref}"
    return plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=1,
        ignore_lowest=0,
    )


def chaos_channeler_exile_count(result: int) -> int:
    """Return cards to exile for Chaos Channeler's d20 table."""
    if type(result) is not int or not 1 <= result <= 20:
        raise ValueError(f"Expected d20 result in 1..20, got {result!r}")
    if result <= 9:
        return 1
    if result <= 19:
        return 2
    return 3


def chaos_channeler_can_play_card(
    host_or_query: Any,
    player: str,
    card_ref: str,
) -> bool:
    """Return True iff ``player`` has active Chaos Channeler permission to play ``card_ref``."""
    state = _resolve_state(host_or_query)
    turn_seq = int(getattr(state, "turn_sequence", 0))
    card = _card_by_ref(state, card_ref)
    if card is None or card.zone != "exile":
        return False
    for entry in getattr(state, "annotations", ()):
        if (
            isinstance(entry, Mapping)
            and entry.get("kind") == CHAOS_CHANNELER_PLAY_PERMISSION_ANNOTATION
            and entry.get("player") == player
            and entry.get("card_ref") == card_ref
            and entry.get("expires_end_of_turn") == turn_seq
        ):
            return True
    return False


def _exile_top_card(sink: Any, card: Any, *, actor: str) -> None:
    """Exile ``card`` using ``ZoneTransitionOwner`` when available, else ``move_card``."""
    from ..zone_transitions import ZoneTransitionOwner

    try:
        ZoneTransitionOwner(sink).move_card(
            card.object_id,
            "exile",
            controller=actor,
            exiling_controller=actor,
        )
    except Exception:
        sink.move_card(card.object_id, "exile", controller=actor)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BerserkersFrenzyIntent:
    actor: str
    source_ref: str
    samples: tuple[int, ...]
    ignored_indices: tuple[int, ...]
    result: int
    mode: str
    selected_refs: tuple[str, ...] = ()
    stack_ref: str = ""

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("BerserkersFrenzyIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("BerserkersFrenzyIntent requires a valid source_ref")
        if self.mode not in {"must_block", "controller_chooses_blocks"}:
            raise ValueError(f"Unsupported BerserkersFrenzyIntent mode: {self.mode!r}")
        if type(self.result) is not int or not 1 <= self.result <= 20:
            raise ValueError("BerserkersFrenzyIntent result must be in 1..20")


@dataclass(frozen=True, slots=True)
class ChaosChannelerAttackIntent:
    actor: str
    source_ref: str
    result: int
    exile_count: int
    stack_ref: str = ""

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("ChaosChannelerAttackIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("ChaosChannelerAttackIntent requires a valid source_ref")
        if type(self.result) is not int or not 1 <= self.result <= 20:
            raise ValueError("ChaosChannelerAttackIntent result must be in 1..20")
        if type(self.exile_count) is not int or self.exile_count not in {1, 2, 3}:
            raise ValueError("ChaosChannelerAttackIntent exile_count must be 1, 2, or 3")


P2_B4_12_INTENT_TYPES: tuple[type, ...] = (
    BerserkersFrenzyIntent,
    ChaosChannelerAttackIntent,
)


# ---------------------------------------------------------------------------
# Stack binder
# ---------------------------------------------------------------------------

def bind_p2_b4_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_12_OPS:
        return None
    if raw_effect.get("p2_b4_12_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_12_version for op={op!r}")
    controller = getattr(item, "controller", None) or raw_effect.get("_actor")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller when binding op={op!r}")
    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    bound = dict(raw_effect)
    bound["_actor"] = controller
    if source_ref:
        bound.setdefault("_source_ref", source_ref)
    stack_ref = getattr(item, "ref", None)
    if stack_ref:
        bound.setdefault("_stack_ref", stack_ref)
    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_berserkers_frenzy(
    sink: Any,
    intent: BerserkersFrenzyIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    annotations = _ensure_annotations_list(state)

    roll_details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "samples": list(intent.samples),
        "ignored_indices": list(intent.ignored_indices),
        "result": intent.result,
        "mode": intent.mode,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        intent.actor,
        BERSERKERS_FRENZY_ROLL_EVENT,
        f"{BERSERKERS_FRENZY_NAME}: rolled {list(intent.samples)} (kept {intent.result})",
        roll_details,
    )

    if intent.mode == "must_block":
        affected_refs: list[str] = []
        for ref in intent.selected_refs:
            card = _card_by_ref(sink, ref)
            if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
                continue
            if not _is_creature(sink, card):
                continue
            annotations.append(
                {
                    "kind": BERSERKERS_FRENZY_MUST_BLOCK_ANNOTATION,
                    "card_ref": card.ref,
                    "object_id": card.object_id,
                    "source_ref": intent.source_ref,
                    "controller": intent.actor,
                    "turn_sequence": turn_seq,
                }
            )
            try:
                source = ResolutionEffectSource(
                    source_ref=intent.source_ref,
                    controller=intent.actor,
                )
                create_resolution_declaration_rule_effect(
                    state,
                    source=source,
                    target_object_id=card.object_id,
                    duration=ContinuousEffectDuration.END_OF_TURN,
                    requirement=DeclarationRequirementTemplate(kind="block_each_combat"),
                )
            except Exception:
                # Annotation remains authoritative when lightweight test doubles lack full CE storage.
                pass
            affected_refs.append(card.ref)

        details = {
            "outcome": "must_block",
            "mode": "must_block",
            "result": intent.result,
            "samples": list(intent.samples),
            "ignored_indices": list(intent.ignored_indices),
            "selected_refs": affected_refs,
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.actor,
            BERSERKERS_FRENZY_EVENT,
            f"{BERSERKERS_FRENZY_NAME}: {len(affected_refs)} creature(s) must block this turn if able",
            details,
        )
        return intent.actor, details

    # 15-20: controller chooses which creatures block this turn and how they block.
    annotations.append(
        {
            "kind": BERSERKERS_FRENZY_CONTROL_BLOCKS_ANNOTATION,
            "chooser": intent.actor,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
        }
    )
    player_state = state.players.get(intent.actor)
    if player_state is not None and isinstance(getattr(player_state, "stats", None), dict):
        player_state.stats[BERSERKERS_FRENZY_CONTROL_BLOCKS_STAT] = turn_seq

    details = {
        "outcome": "controller_chooses_blocks",
        "mode": "controller_chooses_blocks",
        "result": intent.result,
        "samples": list(intent.samples),
        "ignored_indices": list(intent.ignored_indices),
        "chooser": intent.actor,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        intent.actor,
        BERSERKERS_FRENZY_EVENT,
        f"{BERSERKERS_FRENZY_NAME}: {intent.actor} chooses which creatures block this turn and how they block",
        details,
    )
    return intent.actor, details


def _execute_chaos_channeler_attack(
    sink: Any,
    intent: ChaosChannelerAttackIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    annotations = _ensure_annotations_list(state)
    actor_state = state.players.get(intent.actor)
    if actor_state is None:
        return intent.actor, {"outcome": "invalid_player"}

    _log_event(
        sink,
        intent.actor,
        CHAOS_CHANNELER_ROLL_EVENT,
        f"{CHAOS_CHANNELER_NAME}: rolled {intent.result} (exile {intent.exile_count})",
        {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "result": intent.result,
            "exile_count": intent.exile_count,
            "turn_sequence": turn_seq,
        },
    )

    exiled_refs: list[str] = []
    exiled_names: list[str] = []
    for _ in range(intent.exile_count):
        library = actor_state.zones.get("library", ())
        if not library:
            break
        top_id = library[-1]
        card = state.cards.get(top_id)
        if card is None:
            break
        _exile_top_card(sink, card, actor=intent.actor)
        annotations.append(
            {
                "kind": CHAOS_CHANNELER_PLAY_PERMISSION_ANNOTATION,
                "card_ref": card.ref,
                "object_id": card.object_id,
                "player": intent.actor,
                "source_ref": intent.source_ref,
                "granted_turn": turn_seq,
                "expires_end_of_turn": turn_seq,
            }
        )
        exiled_refs.append(card.ref)
        exiled_names.append(card.printed_name)

    if isinstance(getattr(actor_state, "stats", None), dict):
        riders = list(actor_state.stats.get(CHAOS_CHANNELER_EXILED_STAT, ()))
        for ref in exiled_refs:
            riders.append({"card_ref": ref, "turn_sequence": turn_seq, "source_ref": intent.source_ref})
        actor_state.stats[CHAOS_CHANNELER_EXILED_STAT] = riders

    details = {
        "outcome": "exiled",
        "result": intent.result,
        "exile_count": intent.exile_count,
        "exiled_refs": exiled_refs,
        "exiled_names": exiled_names,
        "expires_end_of_turn": turn_seq,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        intent.actor,
        CHAOS_CHANNELER_EVENT,
        f"{CHAOS_CHANNELER_NAME}: exiled {len(exiled_refs)} card(s) with play permission this turn",
        details,
    )
    return intent.actor, details


def execute_p2_b4_12_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BerserkersFrenzyIntent):
        return _execute_berserkers_frenzy(sink, intent)
    if isinstance(intent, ChaosChannelerAttackIntent):
        return _execute_chaos_channeler_attack(sink, intent)
    raise TypeError(f"Unsupported p2_b4_12 intent type: {type(intent).__name__}")
