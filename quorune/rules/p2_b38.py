"""Shared-mechanic helpers for the ``p2-b38`` commander/utility card batch.

Cards covered:
- Merciful Mandate ({1}{W} Instant: untap all your creatures; optional end combat phase)
- Mirror Match ({4}{U}{U} Instant: declare-blockers-only; copy tokens blocking attackers; exile EOC)
- New Blood ({2}{B}{B} Sorcery: tap Vampire cost; gain control + CR 612 creature-type text replace)
- Nils, Discipline Enforcer ({2}{W} Creature: optional per-player +1/+1 counter; counter attack tax)
- O-Kagachi, Vengeful Kami ({1}{W}{U}{B}{R}{G} Creature: combat-damage exile if attacked last turn)
- Observed Stasis ({3}{U} Aura Flash: remove from combat, draw per tapped creature, blank/pacify)
- Occult Epiphany ({X}{U} Instant: draw X, discard X, 1/1 Spirit flyers per discarded card type)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any
from .p2_common import state_replay_hash


FAMILY_ID = "p2-b38"

FAMILY_CARDS = (
    "Merciful Mandate",
    "Mirror Match",
    "New Blood",
    "Nils, Discipline Enforcer",
    "O-Kagachi, Vengeful Kami",
    "Observed Stasis",
    "Occult Epiphany",
)

# CR 205.2a card types (explicitly excluding supertypes and subtypes).
CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)

SUPERTYPES: frozenset[str] = frozenset({"basic", "legendary", "snow", "world"})

COMBAT_STEPS: tuple[str, ...] = (
    "beginning_of_combat",
    "declare_attackers",
    "declare_blockers",
    "combat_damage",
    "end_of_combat",
)

DEFAULT_PHASE_SEQUENCE: tuple[str, ...] = (
    "beginning",
    "main_1",
    "combat",
    "main_2",
    "end",
    "cleanup",
)


# ---------------------------------------------------------------------------
# 1. Merciful Mandate ({1}{W} Instant)
# ---------------------------------------------------------------------------


COMBAT_ENDING_CAPABILITY = "spell.untap.all_creatures_optional_end_combat"
COMBAT_ENDING_TEMPLATE = "untap-controlled-creatures-optional-end-combat-v1"
COMBAT_ENDING_MECHANICS = ("tap-and-untap", "fixed-public-tap-state-set", "fixed-optional-effect-choice")


def optional_combat_ending(player="$controller"):
    return {"op": "offer_optional_effect", "player": player, "effects": [{"op": "end_combat"}]}


def combat_ending_node_capabilities(effects, target_schema, mechanics):
    from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import FrozenMap
    from .public_zone_move_capability_shapes import fixed_public_tap_state_set_node_capabilities

    if (len(effects) != 2 or target_schema is not None
            or not set(COMBAT_ENDING_MECHANICS).issubset(mechanics)
            or FrozenMap(effects[1]) != FrozenMap(optional_combat_ending())):
        return ()
    untap = effects[0]
    expected = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        controller_relation=PermanentControllerRelation.ACTOR,
    )
    if untap.get("tapped") is not False or FrozenMap(untap.get("set", {})) != FrozenMap(expected.to_dict()):
        return ()
    required = fixed_public_tap_state_set_node_capabilities(
        effects=(untap,), target_schema=None, mechanic_ids=mechanics,
    )
    if not required:
        return ()
    return tuple(sorted({COMBAT_ENDING_CAPABILITY, "permanent.untap.all_creatures", "turn.end_combat",
                         "effect.choice.optional_fixed", *required}))


def _offers_combat_ending(effect):
    return effect.get("op") == "offer_optional_effect" and any(
        isinstance(child, Mapping) and child.get("op") == "end_combat" for child in effect.get("effects", ())
    )


def combat_ending_dependencies(program):
    if (COMBAT_ENDING_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(_offers_combat_ending(row) for row in program.effects)):
        return ()
    required = combat_ending_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or program.event_condition is not None
            or program.provenance.get("template_id") != COMBAT_ENDING_TEMPLATE):
        raise ValueError("Ending combat requires the original controlled creature untap and optional instruction")
    return required


def unavailable_optional_combat_ending(host, item, raw_effect, effect):
    """Check the phase after untapping, without offering an impossible optional action."""
    if not _offers_combat_ending(raw_effect):
        return False
    from ..replacement.immutable import FrozenMap

    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := combat_ending_dependencies(program))
            or not set(required).issubset(program.capability_dependencies)
            or FrozenMap(raw_effect) != FrozenMap(program.effects[1])
            or FrozenMap(effect) != FrozenMap(optional_combat_ending(item.controller))):
        raise ValueError("The combat ending choice requires its current resolving spell")
    return host.state.phase != "combat"


@dataclass(frozen=True, slots=True)
class MercifulMandateResult:
    """Resolution snapshot for Merciful Mandate."""

    untapped_refs: tuple[str, ...]
    combat_ended: bool
    exiled_stack_refs: tuple[str, ...]
    stack_items_countered: bool
    removed_from_combat_refs: tuple[str, ...]
    run_state_based_actions: bool
    expire_until_end_of_combat: bool
    end_of_combat_step_skipped: bool
    next_phase: str
    queued_triggers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "untapped_refs": list(self.untapped_refs),
            "combat_ended": self.combat_ended,
            "exiled_stack_refs": list(self.exiled_stack_refs),
            "stack_items_countered": self.stack_items_countered,
            "removed_from_combat_refs": list(self.removed_from_combat_refs),
            "run_state_based_actions": self.run_state_based_actions,
            "expire_until_end_of_combat": self.expire_until_end_of_combat,
            "end_of_combat_step_skipped": self.end_of_combat_step_skipped,
            "next_phase": self.next_phase,
            "queued_triggers": list(self.queued_triggers),
        }


def _next_unskipped_phase(
    phase_sequence: Sequence[str],
    current_index: int,
    skipped_phases: frozenset[str],
) -> str:
    """Return the next non-skipped phase after ``current_index`` (cleanup can never be skipped)."""
    for idx in range(current_index + 1, len(phase_sequence)):
        candidate = phase_sequence[idx]
        if candidate == "cleanup" or candidate not in skipped_phases:
            return candidate
    return "cleanup"


def resolve_merciful_mandate(
    controller: str,
    creatures: Sequence[Mapping[str, Any]],
    *,
    current_phase: str,
    current_step: str | None = None,
    choose_end_combat: bool = False,
    stack_items: Sequence[Mapping[str, Any]] = (),
    combat_refs: Sequence[str] = (),
    phase_sequence: Sequence[str] = DEFAULT_PHASE_SEQUENCE,
    current_phase_index: int | None = None,
    skipped_phases: Iterable[str] = (),
    pending_triggers: Iterable[str] = (),
) -> MercifulMandateResult:
    """Resolve Merciful Mandate per CR 725.2 and WotC rulings.

    1. Untap all tapped creatures controlled by ``controller``.
    2. If ``current_phase == "combat"`` and ``choose_end_combat`` is True:
       - Exile all spells and abilities on the stack (including uncounterable ones
         and Merciful Mandate itself); none count as countered.
       - Mark SBAs to run immediately without giving priority.
       - Remove all attackers and blockers from combat and expire "until end of
         combat" effects.
       - Skip the end of combat step if not already in it.
       - Advance to the next non-skipped phase (cleanup cannot be skipped).
       - Defer any triggered abilities until after skipping.
    """
    untapped: list[str] = []
    for creature in creatures:
        if creature.get("controller") == controller and bool(creature.get("tapped")):
            untapped.append(str(creature["ref"]))

    in_combat = current_phase == "combat"
    if not (in_combat and choose_end_combat):
        return MercifulMandateResult(
            untapped_refs=tuple(untapped),
            combat_ended=False,
            exiled_stack_refs=(),
            stack_items_countered=False,
            removed_from_combat_refs=(),
            run_state_based_actions=False,
            expire_until_end_of_combat=False,
            end_of_combat_step_skipped=False,
            next_phase=current_phase,
            queued_triggers=(),
        )

    exiled_stack = tuple(str(item["ref"]) for item in stack_items)
    removed_combat = tuple(dict.fromkeys(str(r) for r in combat_refs))
    skipped = frozenset(str(p) for p in skipped_phases)

    if current_phase_index is None:
        try:
            idx = list(phase_sequence).index(current_phase)
        except ValueError:
            idx = -1
    else:
        idx = current_phase_index

    next_phase = _next_unskipped_phase(phase_sequence, idx, skipped)
    end_of_combat_skipped = current_step != "end_of_combat"

    return MercifulMandateResult(
        untapped_refs=tuple(untapped),
        combat_ended=True,
        exiled_stack_refs=exiled_stack,
        stack_items_countered=False,
        removed_from_combat_refs=removed_combat,
        run_state_based_actions=True,
        expire_until_end_of_combat=True,
        end_of_combat_step_skipped=end_of_combat_skipped,
        next_phase=next_phase,
        queued_triggers=tuple(str(t) for t in pending_triggers),
    )


# ---------------------------------------------------------------------------
# 2. Mirror Match ({4}{U}{U} Instant)
# ---------------------------------------------------------------------------


def can_cast_mirror_match(current_step: str) -> bool:
    """Mirror Match can only be cast during the declare blockers step."""
    return current_step == "declare_blockers"


def _is_creature_type_line(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("--", 1)[0]
    tokens = {tok.lower() for tok in left.split()}
    return "creature" in tokens


def _normalize_copiable_characteristics(attacker: Mapping[str, Any]) -> dict[str, Any]:
    """Extract only copiable values (CR 707.2) from an attacking creature snapshot.

    Uses ``copy_source`` if the attacker is copying something else, otherwise
    ``printed`` (or original token characteristics for a token). Non-copy state
    such as tapped/untapped, counters, Auras/Equipment, and P/T boosts are excluded.
    """
    source = attacker.get("copy_source") or attacker.get("printed") or {}
    if not isinstance(source, Mapping):
        raise ValueError("attacker copiable values must be a mapping")
    mana_cost = str(source.get("mana_cost", ""))
    # If copied creature has {X} in its mana cost, X is 0.
    return {
        "name": str(source.get("name", attacker.get("name", ""))),
        "type_line": str(source.get("type_line", "")),
        "mana_cost": mana_cost,
        "x_value": 0 if "{X}" in mana_cost else None,
        "power": source.get("power"),
        "toughness": source.get("toughness"),
        "colors": list(source.get("colors", ())),
        "keywords": list(source.get("keywords", ())),
        "oracle_text": str(source.get("oracle_text", "")),
    }


@dataclass(frozen=True, slots=True)
class MirrorMatchToken:
    """Token created by Mirror Match."""

    token_ref: str
    controller: str
    copied_from_ref: str
    characteristics: dict[str, Any]
    tapped: bool
    is_blocking: bool
    blocking_target_ref: str | None
    declared_as_blocker: bool
    blocking_costs_applied: bool
    etb_triggers_enabled: bool
    as_enters_applies: bool
    exile_at_end_of_combat: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_ref": self.token_ref,
            "controller": self.controller,
            "copied_from_ref": self.copied_from_ref,
            "characteristics": dict(self.characteristics),
            "tapped": self.tapped,
            "is_blocking": self.is_blocking,
            "blocking_target_ref": self.blocking_target_ref,
            "declared_as_blocker": self.declared_as_blocker,
            "blocking_costs_applied": self.blocking_costs_applied,
            "etb_triggers_enabled": self.etb_triggers_enabled,
            "as_enters_applies": self.as_enters_applies,
            "exile_at_end_of_combat": self.exile_at_end_of_combat,
        }


def resolve_mirror_match(
    controller: str,
    attackers: Sequence[Mapping[str, Any]],
    *,
    controlled_planeswalkers: Iterable[str] = (),
    token_multiplier: int = 1,
    token_prefix: str = "mirror-token",
) -> tuple[MirrorMatchToken, ...]:
    """Create blocking copy tokens for each creature attacking ``controller`` or their planeswalkers."""
    if token_multiplier < 0:
        raise ValueError("token_multiplier must be non-negative")
    pw_set = frozenset(str(pw) for pw in controlled_planeswalkers)
    created: list[MirrorMatchToken] = []
    seq = 1
    for attacker in attackers:
        defending = str(attacker.get("defending", ""))
        if defending != controller and defending not in pw_set:
            continue
        attacker_ref = str(attacker["ref"])
        chars = _normalize_copiable_characteristics(attacker)
        is_creature = _is_creature_type_line(chars["type_line"])
        for _ in range(token_multiplier):
            created.append(
                MirrorMatchToken(
                    token_ref=f"{token_prefix}-{seq}",
                    controller=controller,
                    copied_from_ref=attacker_ref,
                    characteristics=dict(chars),
                    tapped=False,
                    is_blocking=is_creature,
                    blocking_target_ref=attacker_ref if is_creature else None,
                    declared_as_blocker=False,
                    blocking_costs_applied=False,
                    etb_triggers_enabled=True,
                    as_enters_applies=True,
                    exile_at_end_of_combat=True,
                )
            )
            seq += 1
    return tuple(created)


def resolve_mirror_match_end_of_combat(
    tokens: Sequence[MirrorMatchToken],
    battlefield_refs: Iterable[str],
) -> tuple[str, ...]:
    """Return token refs that are still on the battlefield to exile at end of combat.

    Per ruling, the delayed trigger fires regardless of what happened to the original creature.
    """
    present = frozenset(str(r) for r in battlefield_refs)
    return tuple(t.token_ref for t in tokens if t.exile_at_end_of_combat and t.token_ref in present)


# ---------------------------------------------------------------------------
# 3. New Blood ({2}{B}{B} Sorcery)
# ---------------------------------------------------------------------------


def validate_new_blood_cost(
    caster: str,
    cost_creature: Mapping[str, Any] | None,
) -> bool:
    """Validate additional cost: tap an untapped Vampire you control (summoning sickness OK)."""
    if cost_creature is None:
        return False
    if cost_creature.get("controller") != caster:
        return False
    if bool(cost_creature.get("tapped")):
        return False
    subtypes = {str(s).lower() for s in cost_creature.get("subtypes", ())}
    if "vampire" not in subtypes:
        return False
    return True


def validate_new_blood_creature_type(chosen_type: str) -> str:
    """Validate that ``chosen_type`` is a single creature type (not a card type/supertype)."""
    if type(chosen_type) is not str:
        raise ValueError("chosen_type must be a string")
    cleaned = chosen_type.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError("Must choose exactly one single-word creature type")
    lowered = cleaned.lower()
    if lowered in CARD_TYPES:
        raise ValueError(f"{cleaned!r} is a card type, not a creature type")
    if lowered in SUPERTYPES:
        raise ValueError(f"{cleaned!r} is a supertype, not a creature type")
    return cleaned


def _replace_creature_type_word(
    text: str,
    old_type: str,
    new_type: str = "Vampire",
    *,
    protected_names: Iterable[str] = (),
) -> str:
    """Replace singular/plural instances of ``old_type`` with ``new_type``, protecting card names.

    Handles hyphenated prefixes like ``non-Human`` -> ``non-Vampire`` and preserves
    case (e.g., ``Rat`` -> ``Vampire``, ``Rats`` -> ``Vampires``).
    """
    placeholders: dict[str, str] = {}
    working = text
    for idx, name in enumerate(sorted(set(protected_names), key=len, reverse=True)):
        if name and name in working:
            token = f"__NB_NAME_{idx}__"
            placeholders[token] = name
            working = working.replace(name, token)

    pattern = re.compile(
        rf"(?<![A-Za-z])({re.escape(old_type)})(s?)(?![A-Za-z])",
        flags=re.IGNORECASE,
    )

    def _sub(match: re.Match[str]) -> str:
        word = match.group(1)
        plural = match.group(2)
        if word.isupper():
            base = new_type.upper()
            suffix = plural.upper()
        elif word[0].isupper():
            base = new_type[0].upper() + new_type[1:]
            suffix = plural.lower()
        else:
            base = new_type.lower()
            suffix = plural.lower()
        return base + suffix

    working = pattern.sub(_sub, working)
    for token, original in placeholders.items():
        working = working.replace(token, original)
    return working


@dataclass(frozen=True, slots=True)
class NewBloodResult:
    """Result of resolving New Blood on a target creature."""

    target_ref: str
    new_controller: str
    replaced_type: str
    name: str
    subtypes: tuple[str, ...]
    rules_text: str
    granted_abilities: tuple[str, ...]
    became_vampire: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_ref": self.target_ref,
            "new_controller": self.new_controller,
            "replaced_type": self.replaced_type,
            "name": self.name,
            "subtypes": list(self.subtypes),
            "rules_text": self.rules_text,
            "granted_abilities": list(self.granted_abilities),
            "became_vampire": self.became_vampire,
        }


def resolve_new_blood(
    caster: str,
    target_creature: Mapping[str, Any],
    chosen_type: str,
    *,
    protected_card_names: Iterable[str] = (),
) -> NewBloodResult:
    """Gain control of ``target_creature`` and replace ``chosen_type`` with Vampire in printed text."""
    old_type = validate_new_blood_creature_type(chosen_type)
    name = str(target_creature.get("name", ""))
    protected = tuple(n for n in (name, *protected_card_names) if n)

    old_lower = old_type.lower()
    raw_subtypes = tuple(str(s) for s in target_creature.get("subtypes", ()))
    new_subtypes = tuple("Vampire" if s.lower() == old_lower else s for s in raw_subtypes)

    printed_rules = str(target_creature.get("oracle_text", ""))
    new_rules = _replace_creature_type_word(
        printed_rules,
        old_type,
        "Vampire",
        protected_names=protected,
    )
    # Granted abilities are never altered by text-changing effects (CR 612 / ruling).
    granted = tuple(str(a) for a in target_creature.get("granted_abilities", ()))

    return NewBloodResult(
        target_ref=str(target_creature["ref"]),
        new_controller=caster,
        replaced_type=old_type,
        name=name,
        subtypes=new_subtypes,
        rules_text=new_rules,
        granted_abilities=granted,
        became_vampire=any(s.lower() == "vampire" for s in new_subtypes),
    )


# ---------------------------------------------------------------------------
# 4. Nils, Discipline Enforcer ({2}{W} Legendary Creature — Human Cleric)
# ---------------------------------------------------------------------------


def resolve_nils_end_step_trigger(
    players: Sequence[str],
    chosen_targets: Mapping[str, str | None],
    creatures: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """Resolve Nils's end-step trigger: +1/+1 counter on up to one target creature per player.

    Returns a mapping of ``creature_ref -> counters_added`` (always 1 for each legal target).
    """
    by_ref = {str(c["ref"]): c for c in creatures}
    added: dict[str, int] = {}
    for player in players:
        target_ref = chosen_targets.get(player)
        if target_ref is None:
            continue
        target = by_ref.get(str(target_ref))
        if target is None or target.get("controller") != player:
            continue
        added[str(target_ref)] = added.get(str(target_ref), 0) + 1
    return added


def total_counters_on(creature: Mapping[str, Any]) -> int:
    """Return the total number of ALL counters on ``creature`` (not only +1/+1 counters)."""
    counters = creature.get("counters", {})
    if isinstance(counters, Mapping):
        return sum(max(0, int(v)) for v in counters.values())
    return max(0, int(counters))


def compute_nils_attack_tax(
    creature: Mapping[str, Any],
    nils_controller: str,
    defending_target: str,
    *,
    defending_target_controller: str | None = None,
) -> int:
    """Return generic mana tax {X} required to attack ``nils_controller`` or their planeswalkers."""
    target_owner = defending_target_controller if defending_target_controller is not None else defending_target
    if target_owner != nils_controller:
        return 0
    return total_counters_on(creature)


def can_declare_attacker_with_nils_tax(
    tax_required: int,
    available_mana: int,
    *,
    chooses_to_pay: bool,
) -> bool:
    """Opponents may decline to pay even if the creature must attack if able."""
    if tax_required <= 0:
        return True
    if not chooses_to_pay:
        return False
    return available_mana >= tax_required


# ---------------------------------------------------------------------------
# 5. O-Kagachi, Vengeful Kami ({1}{W}{U}{B}{R}{G} Dragon Spirit, 6/6)
# ---------------------------------------------------------------------------


def record_declared_attack(
    history: dict[tuple[str, str], set[str]],
    *,
    attacker_player: str,
    defending_player: str,
    turn_id: str,
    declared_as_attacker: bool = True,
    target_kind: str = "player",
    reselected: bool = False,
) -> bool:
    """Record a player-attack declaration for O-Kagachi's intervening-if check.

    Only counts when a creature is *declared* as an attacker directly attacking
    a *player* (not a planeswalker, not entered attacking, not reselected).
    """
    if not declared_as_attacker or reselected or target_kind != "player":
        return False
    key = (str(attacker_player), str(defending_player))
    history.setdefault(key, set()).add(str(turn_id))
    return True


def o_kagachi_trigger_eligible(
    history: Mapping[tuple[str, str], Iterable[str]],
    *,
    damaged_player: str,
    o_kagachi_controller: str,
    last_turn_id_of_damaged_player: str | None,
    combat_damage_amount: int,
) -> bool:
    """True iff O-Kagachi dealt >0 combat damage to a player who attacked you during their last turn."""
    if combat_damage_amount <= 0 or last_turn_id_of_damaged_player is None:
        return False
    turns = history.get((str(damaged_player), str(o_kagachi_controller)), ())
    return str(last_turn_id_of_damaged_player) in set(turns)


def resolve_o_kagachi_exile_trigger(
    history: Mapping[tuple[str, str], Iterable[str]],
    *,
    damaged_player: str,
    o_kagachi_controller: str,
    last_turn_id_of_damaged_player: str | None,
    combat_damage_amount: int,
    target_permanent: Mapping[str, Any] | None,
) -> str | None:
    """Exile at most one target nonland permanent controlled by ``damaged_player`` on the battlefield."""
    if not o_kagachi_trigger_eligible(
        history,
        damaged_player=damaged_player,
        o_kagachi_controller=o_kagachi_controller,
        last_turn_id_of_damaged_player=last_turn_id_of_damaged_player,
        combat_damage_amount=combat_damage_amount,
    ):
        return None
    if target_permanent is None:
        return None
    if not bool(target_permanent.get("on_battlefield", True)):
        return None
    if target_permanent.get("controller") != damaged_player:
        return None
    types = extract_card_types(str(target_permanent.get("type_line", "")))
    if "land" in types:
        return None
    return str(target_permanent["ref"])


# ---------------------------------------------------------------------------
# 6. Observed Stasis ({3}{U} Enchantment — Aura, Flash)
# ---------------------------------------------------------------------------


def can_enchant_observed_stasis(
    target: Mapping[str, Any],
    aura_controller: str,
) -> bool:
    """Enchant creature an opponent controls."""
    if target.get("controller") == aura_controller:
        return False
    types = extract_card_types(str(target.get("type_line", "")))
    return "creature" in types


@dataclass(frozen=True, slots=True)
class ObservedStasisETBResult:
    """Result of Observed Stasis entering the battlefield."""

    enchanted_ref: str
    removed_from_combat: bool
    remained_tapped: bool
    cards_to_draw: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "enchanted_ref": self.enchanted_ref,
            "removed_from_combat": self.removed_from_combat,
            "remained_tapped": self.remained_tapped,
            "cards_to_draw": self.cards_to_draw,
        }


def resolve_observed_stasis_etb(
    enchanted_ref: str,
    creatures: Sequence[Mapping[str, Any]],
    *,
    combat_refs: Iterable[str] = (),
) -> ObservedStasisETBResult:
    """Remove enchanted creature from combat (without untapping) and draw per tapped creature."""
    by_ref = {str(c["ref"]): c for c in creatures}
    enchanted = by_ref.get(enchanted_ref)
    if enchanted is None:
        raise ValueError(f"Unknown enchanted creature ref {enchanted_ref!r}")
    opponent = enchanted.get("controller")
    in_combat = enchanted_ref in frozenset(str(r) for r in combat_refs)
    tapped_count = sum(
        1
        for c in creatures
        if c.get("controller") == opponent and bool(c.get("tapped"))
    )
    return ObservedStasisETBResult(
        enchanted_ref=enchanted_ref,
        removed_from_combat=in_combat,
        remained_tapped=bool(enchanted.get("tapped")),
        cards_to_draw=tapped_count,
    )


def apply_observed_stasis_static(creature_state: Mapping[str, Any]) -> dict[str, Any]:
    """Enchanted creature loses all abilities and can't attack or block."""
    updated = dict(creature_state)
    updated["abilities"] = ()
    updated["keywords"] = ()
    updated["loses_all_abilities"] = True
    updated["can_attack"] = False
    updated["can_block"] = False
    return updated


# ---------------------------------------------------------------------------
# 7. Occult Epiphany ({X}{U} Instant)
# ---------------------------------------------------------------------------

OCCULT_EPIPHANY_SPIRIT_TOKEN: dict[str, Any] = {
    "name": "Spirit",
    "characteristics": {
        "type_line": "Token Creature — Spirit",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": ["flying"],
    },
}


def extract_card_types(type_line: str) -> frozenset[str]:
    """Extract only recognized CR 205.2a card types (ignoring supertypes and subtypes)."""
    left = type_line.split("—", 1)[0].split("--", 1)[0]
    return frozenset(tok.lower() for tok in left.split() if tok.lower() in CARD_TYPES)


@dataclass(frozen=True, slots=True)
class OccultEpiphanyResult:
    """Result of resolving Occult Epiphany for a given X."""

    x_value: int
    drawn_refs: tuple[str, ...]
    discarded_refs: tuple[str, ...]
    discarded_card_types: tuple[str, ...]
    spirit_token_count: int
    spirit_token_definition: dict[str, Any]
    empty_library_draw: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "x_value": self.x_value,
            "drawn_refs": list(self.drawn_refs),
            "discarded_refs": list(self.discarded_refs),
            "discarded_card_types": list(self.discarded_card_types),
            "spirit_token_count": self.spirit_token_count,
            "spirit_token_definition": dict(self.spirit_token_definition),
            "empty_library_draw": self.empty_library_draw,
        }


def resolve_occult_epiphany(
    x_value: int,
    library: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    discard_refs: Sequence[str],
) -> OccultEpiphanyResult:
    """Draw X cards, then discard X cards, creating one 1/1 white Spirit flyer per card type."""
    if x_value < 0:
        raise ValueError("x_value must be non-negative")
    draw_count = min(x_value, len(library))
    drawn = list(library[:draw_count])
    empty_library_draw = x_value > len(library)

    combined_hand = list(hand) + drawn
    by_ref = {str(c["ref"]): c for c in combined_hand}

    discarded: list[Mapping[str, Any]] = []
    seen: set[str] = set()
    for ref in discard_refs:
        if len(discarded) >= x_value:
            break
        key = str(ref)
        if key in seen or key not in by_ref:
            continue
        seen.add(key)
        discarded.append(by_ref[key])

    types_found: set[str] = set()
    for card in discarded:
        types_found.update(extract_card_types(str(card.get("type_line", ""))))
    sorted_types = tuple(sorted(types_found))

    return OccultEpiphanyResult(
        x_value=x_value,
        drawn_refs=tuple(str(c["ref"]) for c in drawn),
        discarded_refs=tuple(str(c["ref"]) for c in discarded),
        discarded_card_types=sorted_types,
        spirit_token_count=len(sorted_types),
        spirit_token_definition=dict(OCCULT_EPIPHANY_SPIRIT_TOKEN),
        empty_library_draw=empty_library_draw,
    )
