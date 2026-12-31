"""Seat-local projection adapter. No GameState, record, deck list or live RNG."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .protocol import apply_json_patch
from .triggered_mana_model import FIXED_TRIGGERED_MANA_EVENT, fixed_triggered_mana_spec
from .util import parse_mana_symbols
from .rules.effect_shape_walkers import nested_effects


def _summarize(values, effects):
    for effect in nested_effects(effects):
        amount = effect.get("amount", effect.get("power", effect.get("count")))
        if isinstance(amount, Mapping):
            amount = amount.get("coefficient")
        values[effect["op"]] = amount if type(amount) is int else 0
        if effect.get("restriction") == "unblockable":
            values["unblockable"] = 1
        if effect["op"] in {"damage_fixed_set", "move_public_zone_set"}:
            specs = effect.get("groups") or [effect.get("set") or {}]
            for spec in specs:
                query = spec.get("query") or {}
                types = set(query.get("types_any", ())) | set(query.get("types_all", ()))
                if types == {"creature"} and spec.get("origin", "battlefield") == "battlefield":
                    values["_creature_sweep"] = 1
                    if spec.get("controller_relation", spec.get("seat_relation")) == "opponents":
                        values["_opponents_only"] = 1


def _abilities(features, program):
    values = features.setdefault(program.ability_id, {})
    _summarize(values, program.effects)
    if program.event == FIXED_TRIGGERED_MANA_EVENT:
        # Production happens in the mana transaction, outside ordinary effects.
        # Its recipient is the controller of the tapped permanent.
        production = fixed_triggered_mana_spec(program)
        if production and production.scope == "attached":
            values["attached_mana"] = 1
    modes = (program.target_schema or {}).get("modes")
    if isinstance(modes, Mapping):
        for mode, spec in modes.items():
            if isinstance(spec, Mapping):
                summary = values.setdefault("_modes", {}).setdefault(mode, {})
                _summarize(summary, spec.get("effects", ()))
    if program.active_zone == "battlefield" and program.event not in ("resolve", "activate"):
        for operation in ("draw", "create_token", "create_treasure", "place_counters", "damage_each_opponent"):
            if operation in values:
                values["_engine"] = 1
                break
    for handler in program.handlers:
        ability = handler.get("ability") or {}
        if handler.get("handler_id") == "activation.catalog.pinned.v1" and ability.get("builtin_semantic_key") == "builtin:equip":
            features.setdefault(ability["ability_id"], {})["attach"] = 1
        _attachment(values, handler)


def _attachment(values, handler):
    kind = handler.get("handler_id")
    if kind == "continuous.attached.fixed-characteristics.v1":
        modifier = handler.get("modifier") or {}
        stats = sum(number(modifier.get(k)) for k in ("power", "toughness", "quantity_power", "quantity_toughness"))
        if modifier.get("remove_all_abilities"):
            values["_hostile_attachment"] = 1
        elif any(f.get("kind") == "granted_activated" and (f.get("value") or {}).get("mana_ability")
                 for f in modifier.get("add_ability_fragments", ())):
            values["attached_mana"] = 1
        elif stats > 0 or modifier.get("add_abilities"):
            values["attach"] = 1
        elif stats < 0:
            values["modify_stats_until_end_of_turn"] = stats
    elif kind == "ability.static.declaration-restriction-component.v1":
        fragment = (handler.get("fragment") or {}).get("value") or {}
        if fragment.get("scope") == "attached" and fragment.get("mode") == "prohibit":
            values["restrict_attached"] = 1
    elif kind == "continuous.control.attached-source.v1" and handler.get("controller") == "source_controller":
        values["_hostile_attachment"] = 1
    elif (kind == "continuous.basic_land_type.fixed-setting.v1"
          and (handler.get("setting") or {}).get("scope") == "attached_land"):
        values["_hostile_attachment"] = 1


def enrich_observation(observation, card_db, semantics):
    """Trusted boundary: query only identities the projector just disclosed.

    Do not iterate the session program registry: its membership is private.
    Export operation names and literal amounts, never executable descriptors.
    """
    for row in observation.get("defs", ()):
        if not row.get("n") or not row.get("cid"):
            continue
        try:
            record = card_db.lookup(row["n"], fuzzy=False)
        except KeyError:
            continue
        if record.oracle_id[:8] != row["cid"]:
            continue
        features = {}
        for program in semantics.programs_for_oracle(record.oracle_id):
            _abilities(features, program)
        row["effects"] = features


def number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def keywords(card):
    return {str(k).lower() for k in card.get("k", ())}


def power(card):
    return max(0, number(card.get("p"))) * (2 if "double strike" in keywords(card) else 1)


def value(card):
    abilities = keywords(card)
    return (number(card.get("mv"), 1) + power(card) * 1.6 + number(card.get("q")) * .65
            + 2 * len(abilities & {"flying", "lifelink", "deathtouch", "indestructible", "trample"})
            + 2 * bool(card.get("cmd")) + 1.5 * bool(card.get("produced_mana")))


@dataclass
class SeatHistory:
    identity: tuple = ()
    state: dict = field(default_factory=dict)
    definitions: dict = field(default_factory=dict)
    activity: Counter = field(default_factory=Counter)
    event: int = 0
    turn: int = -1
    activations: Counter = field(default_factory=Counter)
    last_view: str | None = None
    last_offer: tuple | None = None
    rejected: set = field(default_factory=set)

    def read(self, observation, decision, enhanced):
        state = observation.get("state")
        principal = observation.get("principal")
        if state is None:
            if not self.identity or principal != self.identity[0] or observation.get("base") != self.last_view:
                raise ValueError("Local AI needs a fresh seat projection")
            state = apply_json_patch(self.state, observation["patch"])
        identity = principal, state.get("game", {}).get("id")
        if self.identity != identity:
            self.__init__(identity)
        self.state = state
        self.last_view = observation.get("view")
        for row in observation.get("defs", ()):
            self.definitions[row["cid"]] = {key: row[key] for key in (
                "cid", "n", "t", "mv", "m", "colors", "produced_mana", "k", "p", "q", "effects", "forecast"
            ) if key in row}
        turn = state.get("turn", {}).get("seq", 0)
        if turn != self.turn:
            self.activations.clear()
            self.rejected.clear()
            self.last_offer = None
            self.activity = Counter({s: n * .85 for s, n in self.activity.items()})
            self.turn = turn
        for event in observation.get("events", ()):
            if event.get("id", 0) > self.event:
                self.event = event["id"]
                if event.get("c") in {"spell.cast", "ability.activate", "combat.attackers", "land.play"}:
                    self.activity[event.get("a")] += 1
        return Position(self, decision, enhanced)


class Position:
    version = 1

    def __init__(self, history, decision, enhanced):
        self.seat = decision["actor"]
        self.enhanced = enhanced
        self.kind = decision["kind"]
        self.context = decision.get("ctx") or {}
        self.difficulty = 3 if enhanced else 2
        self.mana_sources = {a.get("source") for a in decision["legal_actions"]
                             if a.get("mana_ability") and a.get("source")}
        state = history.state
        self.turn = state.get("turn", {})
        self.stack = state.get("stack", [])
        self.combat = state.get("combat", {})
        self.players = {s: row for s, row in state["players"].items() if row.get("in", True)}
        self.me = self.players[self.seat]
        self.cards: dict[str, dict[str, Any]] = {}
        self.controller = {}
        self.boards = {}
        self.activations = history.activations
        self.threat = {}
        for seat, player in self.players.items():
            for zone in ("bf", "cmd", "gy", "ex", "hand"):
                if zone == "hand" and seat != self.seat:
                    continue
                for row in player.get(zone, ()):
                    if row.get("id"):
                        self._add(row, seat, history, zone)
            self.boards[seat] = [self.cards[row["id"]] for row in player.get("bf", ())]
            board = sum(value(card) for card in self.boards[seat])
            self.threat[seat] = board + player.get("hand_n", 0) * 1.4 + player.get("life", 0) * .14
            if enhanced:
                self.threat[seat] += min(5, history.activity[seat]) + 2 * (seat == self.turn.get("next_player"))
        for row in self.stack:
            self._add(row, row.get("ctl"), history)
        for row in self.context.get("preview_cards", ()):
            if isinstance(row, dict) and "id" in row:
                self._add(row, self.seat, history)
        self.hand = [self.cards[r["id"]] for r in self.me.get("hand", ()) if r.get("id")]
        self.colors = Counter(c for card in self.hand for c in card.get("colors", ()))
        self.sources = Counter(c for card in self.boards[self.seat] for c in card.get("produced_mana", ()))
        self.lands = sum("Land" in c.get("t", "") for c in self.boards[self.seat])
        self.shortage = Counter()
        for card in self.hand:
            if number(card.get("mv")) <= self.lands + 2:
                pips = Counter(s for s in parse_mana_symbols(card.get("m")) if s in {"W", "U", "B", "R", "G", "C"})
                self.shortage.update(pips - self.sources)
        self.available = sum(number(n) for n in self.me.get("mana", {}).values()) + len(self.mana_sources)
        self.future_damage = {s: sum(power(c) for c in cards if "defender" not in keywords(c))
                              for s, cards in self.boards.items()}

    def _add(self, row, seat, history, zone=None):
        ref = row["id"]
        self.cards[ref] = {**history.definitions.get(row.get("cid"), {}), **row, "zone": zone}
        self.controller[ref] = row.get("ctl", seat)

    def effects(self, action):
        source = action.get("source") or action.get("card") or self.context.get("source") or self.context.get("stack")
        if not isinstance(source, str):
            return {}
        features = self.cards.get(source, {}).get("effects", {})
        ability = action.get("ability")
        if ability and features.get(ability):
            return features[ability]
        if features.get("spell:front") and action.get("kind") == "cast" and "Aura" not in self.cards[source].get("t", ""):
            return features["spell:front"]
        return {key: amount for ops in features.values() for key, amount in ops.items()}

    def color_need(self, color):
        need = self.shortage[color] * 3 if self.difficulty >= 2 else 0
        return need + (self.colors[color] + 1) / (1 + self.sources[color] * 3)

    def keep_value(self, ref):
        card = self.cards.get(ref, {})
        if "Land" in card.get("t", ""):
            return max(0, 10 - self.lands * 2) + sum(self.color_need(c) for c in card.get("produced_mana", ()))
        return value(card) * .45 + (4 if number(card.get("mv")) <= self.lands + 2 else 0)

    def pressure(self, seat):
        player = self.players.get(seat, {})
        return self.threat.get(seat, 0) * .22 + 40 / max(1, player.get("life", 40)) + player.get("poison", 0) * .3
