"""P2 auto-discovered face handlers for the 18 unwired external Suspend cards.

Preserves every already-exact node untouched (e.g. Buyback, Morph, Partner with,
Doctor's companion, Timey-Wimey, First strike, Lifelink) and strictly omits
``Kang Prime`` (already exact in ``p2_wire_sa_23.py``) and ``Doom's Time Platform``
(already exact in ``p2_wire_sa_20.py``) so zero duplicate registrations exist.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.suspend_external import (
    SUSPEND_EXT_GRANT_DEPS,
    SUSPEND_EXT_TIME_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler


@dataclass(frozen=True, slots=True)
class _SuspendExtSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    prefix: str


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _make_handler(
    face_name: str,
    specs_by_prefix: Sequence[_SuspendExtSpec],
):
    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        out: list[OracleFaceIR] = []
        for face in faces:
            if face.face_name != face_name:
                out.append(face)
                continue
            residuals = list(face.residuals)
            new_nodes: list[OracleNode] = []
            changed = False
            for node in face.nodes:
                if not node.residual_ids:
                    new_nodes.append(node)
                    continue
                line = _norm(material_line_for(node.text))
                spec = next(
                    (s for s in specs_by_prefix if line.startswith(_norm(s.prefix))),
                    None,
                )
                if spec is None:
                    new_nodes.append(node)
                    continue
                changed = True
                old_ids = set(node.residual_ids)
                residuals = [r for r in residuals if r.residual_id not in old_ids]
                gate = explicit_capabilities_gate(
                    spec.dependencies,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                closure = gate.closure
                span = SourceSpan(node.span.start, node.span.end, node.span.line)
                text = face.oracle_text[span.start:span.end]
                blocked = (
                    (
                        append_residual(
                            residuals,
                            kind="dependency_contract",
                            text=text,
                            span=span,
                            reason=spec.reason,
                            blockers=gate.blockers,
                        ),
                    )
                    if gate.blockers
                    else ()
                )
                new_nodes.append(
                    OracleNode(
                        node_id=node.node_id,
                        kind=spec.kind,
                        text=text,
                        span=span,
                        active_zone=spec.active_zone,
                        event=spec.event,
                        lowerable=not blocked,
                        exact=not blocked,
                        template_id=spec.template_id,
                        cost=node.cost,
                        effects=(dict(spec.effect),),
                        mechanics=spec.mechanics,
                        residual_ids=blocked,
                        capability_dependencies=gate.capabilities,
                        capability_closure=closure.reachable if closure else (),
                        capability_profile=closure.profile if closure else None,
                        capability_fingerprint=closure.fingerprint if closure else None,
                    )
                )
            if not changed:
                out.append(face)
                continue
            out.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(new_nodes),
                    residuals=tuple(residuals),
                )
            )
        return tuple(out)

    return _compile


_TIME_MANIP_CARDS: dict[str, tuple[_SuspendExtSpec, ...]] = {
    "Clockspinning": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-clockspinning-v1",
            effect={"op": "kw2_suspend_add_or_remove_counter", "target": "permanent_or_suspended"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Clockspinning requires trusted external Suspend time-counter manipulation",
            prefix="Choose a counter on target permanent or suspended card.",
        ),
    ),
    "Fury Charm": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 3},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm modal header requires external Suspend time-counter manipulation",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m1-v1",
            effect={"op": "destroy", "target": "artifact"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 1",
            prefix="• Destroy target artifact.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m2-v1",
            effect={"op": "pump_and_grant", "power": 1, "toughness": 1, "keyword": "trample"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 2",
            prefix="• Target creature gets +1/+1 and gains trample",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-fury-charm-m3-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": -2, "target": "permanent_or_suspended"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Fury Charm mode 3 removes two time counters",
            prefix="• Remove two time counters from target permanent or suspended card.",
        ),
    ),
    "Dust of Moments": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments modal header",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-m1-v1",
            effect={"op": "kw2_suspend_adjust_all_time_counters", "delta": -2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments mode 1 removes two time counters from each",
            prefix="• Remove two time counters from each permanent and each suspended card.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-dust-of-moments-m2-v1",
            effect={"op": "kw2_suspend_adjust_all_time_counters", "delta": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Dust of Moments mode 2 puts two time counters on each",
            prefix="• Put two time counters on each permanent with a time counter on it and each suspended card.",
        ),
    ),
    "Timecrafting": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting modal header",
            prefix="Choose one",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-m1-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": "-X"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting mode 1 removes X time counters",
            prefix="• Remove X time counters from target permanent or suspended card.",
        ),
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-timecrafting-m2-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": "+X"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timecrafting mode 2 puts X time counters",
            prefix="• Put X time counters on target permanent with a time counter on it or suspended card.",
        ),
    ),
    "Timebender": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-header-v1",
            effect={"op": "kw2_modal_choose_one", "modes": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender turn-face-up modal trigger",
            prefix="When this creature is turned face up, choose one",
        ),
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-m1-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": -2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender mode 1 removes two time counters",
            prefix="• Remove two time counters from target permanent or suspended card.",
        ),
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            template_id="kw2-suspend-timebender-m2-v1",
            effect={"op": "kw2_suspend_adjust_time_counters", "delta": 2},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Timebender mode 2 puts two time counters",
            prefix="• Put two time counters on target permanent with a time counter on it or suspended card.",
        ),
    ),
    "Rift Elemental": (
        _SuspendExtSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="kw2-suspend-rift-elemental-v1",
            effect={"op": "kw2_suspend_remove_time_counter_cost_pump", "power": 2, "toughness": 0},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Rift Elemental removes a time counter from permanent or suspended card as cost",
            prefix="{1}{R}, Remove a time counter from a permanent you control or suspended card you own:",
        ),
    ),
    "Amy Pond": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="damage.dealt",
            template_id="kw2-suspend-amy-pond-v1",
            effect={"op": "kw2_suspend_remove_damage_time_counters"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Amy Pond removes combat-damage count of time counters from a suspended card",
            prefix="Whenever Amy Pond deals combat damage to a player,",
        ),
    ),
    "Jhoira's Timebug": (
        _SuspendExtSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="kw2-suspend-jhoiras-timebug-v1",
            effect={"op": "kw2_suspend_add_or_remove_counter", "counter": "time", "target": "own_permanent_or_suspended"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Jhoira's Timebug adds or removes a time counter on permanent or suspended card",
            prefix="{T}: Choose target permanent you control or suspended card you own.",
        ),
    ),
    "Venser's Diffusion": (
        _SuspendExtSpec(
            kind="spell_effect",
            active_zone="stack",
            event="resolve",
            template_id="kw2-suspend-vensers-diffusion-v1",
            effect={"op": "kw2_suspend_return_nonland_or_suspended"},
            mechanics=("suspend-time-counter-manipulation",),
            dependencies=SUSPEND_EXT_TIME_DEPS,
            reason="Venser's Diffusion returns target nonland permanent or suspended card to hand",
            prefix="Return target nonland permanent or suspended card to its owner's hand.",
        ),
    ),
}

_GRANT_CARDS: dict[str, tuple[_SuspendExtSpec, ...]] = {
    "Jhoira of the Ghitu": (
        _SuspendExtSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="kw2-suspend-jhoira-ghitu-v1",
            effect={"op": "kw2_suspend_grant_exiled", "time_counters": 4, "origin": "hand"},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Jhoira of the Ghitu exiles a nonland card from hand with 4 time counters and suspend",
            prefix="{2}, Exile a nonland card from your hand:",
        ),
    ),
    "The Tenth Doctor": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="combat.attackers_declared",
            template_id="kw2-suspend-tenth-doctor-allonsy-v1",
            effect={"op": "kw2_suspend_exile_top_nonland_grant", "time_counters": 3},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="The Tenth Doctor exiles top nonland card with 3 time counters and suspend",
            prefix="Allons-y! — Whenever you attack,",
        ),
    ),
    "The Face of Boe": (
        _SuspendExtSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="kw2-suspend-face-of-boe-v1",
            effect={"op": "kw2_suspend_cast_from_hand_for_suspend_cost", "timing": "sorcery"},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="The Face of Boe casts a spell with suspend from hand paying its suspend cost",
            prefix="{T}: You may cast a spell with suspend from your hand.",
        ),
    ),
    "Rory Williams": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="stack",
            event="spell.cast",
            template_id="kw2-suspend-rory-williams-v1",
            effect={"op": "kw2_suspend_exile_self_grant_and_investigate", "time_counters": 3},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Rory Williams exiles self when cast from anywhere other than exile with 3 time counters and suspend",
            prefix="The Last Centurion — When you cast this spell from anywhere other than exile,",
        ),
    ),
    "Sinister Concierge": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="zone.change",
            template_id="kw2-suspend-sinister-concierge-v1",
            effect={"op": "kw2_suspend_dies_exile_self_and_creature_grant", "time_counters": 3},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Sinister Concierge exiles self and up to one target creature with 3 time counters and suspend",
            prefix="When this creature dies, you may exile it and put three time counters on it.",
        ),
    ),
    "Gandalf of the Secret Fire": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="spell.cast",
            template_id="kw2-suspend-gandalf-secret-fire-v1",
            effect={"op": "kw2_suspend_exile_resolving_spell_grant", "time_counters": 3},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Gandalf of the Secret Fire exiles instant/sorcery cast from hand on opponent's turn with 3 time counters and suspend",
            prefix="Whenever you cast an instant or sorcery spell from your hand during an opponent's turn,",
        ),
    ),
    "Alaundo the Seer": (
        _SuspendExtSpec(
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="kw2-suspend-alaundo-seer-v1",
            effect={"op": "kw2_suspend_alaundo_exile_and_tick", "grants_keyword_suspend": False},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Alaundo the Seer exiles card from hand with MV time counters, grants cast trigger, removes 1 time counter from each other exiled card",
            prefix="{T}: Draw a card, then exile a card from your hand and put a number of time counters on it equal to its mana value.",
        ),
    ),
    "The Eleventh Doctor": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="damage.dealt",
            template_id="kw2-suspend-eleventh-doctor-v1",
            effect={"op": "kw2_suspend_exile_hand_mv_grant"},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="The Eleventh Doctor may exile a card from hand with MV time counters and suspend",
            prefix="I. AM. TALKING! — Whenever The Eleventh Doctor deals combat damage to a player,",
        ),
    ),
    "Sibylline Soothsayer": (
        _SuspendExtSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="zone.change",
            template_id="kw2-suspend-sibylline-soothsayer-v1",
            effect={"op": "kw2_suspend_reveal_until_nonland_mv3_grant", "time_counters": 3},
            mechanics=("suspend-external-grant",),
            dependencies=SUSPEND_EXT_GRANT_DEPS,
            reason="Sibylline Soothsayer reveals until nonland MV >= 3 and exiles it with 3 time counters and suspend",
            prefix="Temporal Foresight — When this creature enters,",
        ),
    ),
}


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    *(
        P2FaceHandler(
            face_names=frozenset({name}),
            compile_fn=_make_handler(name, specs),
            source="p2_wire_kw2_suspend",
            required_capabilities=SUSPEND_EXT_TIME_DEPS,
        )
        for name, specs in _TIME_MANIP_CARDS.items()
    ),
    *(
        P2FaceHandler(
            face_names=frozenset({name}),
            compile_fn=_make_handler(name, specs),
            source="p2_wire_kw2_suspend",
            required_capabilities=SUSPEND_EXT_GRANT_DEPS,
        )
        for name, specs in _GRANT_CARDS.items()
    ),
)
