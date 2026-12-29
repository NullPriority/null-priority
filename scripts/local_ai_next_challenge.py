"""Paired, engine-adjudicated tactical episodes. Keep questions sealed until policy freeze.

These authored mid-game fixtures measure tactical decisions. Each pilot receives
only its own real packets. Other seats pass unless the fixture specifies a
response using their own view. The independent witness proves feasibility.
Any legal line achieving the same state goal receives full credit.
"""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter_ns

from quorune import CardDatabase, CommanderSession, DeckLoader, GameConfig, parse_deck_text
from quorune.model import CombatState, TurnHistory
from quorune.pilot import PilotMemory
from quorune.record import database_fingerprint
from quorune.service import CommandEnvelope, GameService
from quorune.turn_step_owner import TURN_STEPS
from quorune.util import stable_json_sha256
from scripts.local_ai_eval import distribution, enrich, offline
from scripts.tooling_io import read_json, sha256_file, write_json
from server.deck_readiness import assess_deck, programs_ready
from server.room_rules import BROWSER_REVIEW_PROFILE


ROOT = Path(__file__).resolve().parents[1]
MILLISECONDS = 150
EXPANSIONS = 4096
MAX_COMMANDS = 48
VARIANTS = tuple(product((0, 1), (False, True)))
LANDS = dict(zip("WUBRG", ("Plains", "Island", "Swamp", "Mountain", "Forest"), strict=True))
COMMANDER = "Sliver Hivelord"
# One admitted fixture list for *all* roles, including the distracting search options.
POOL = (
    "Serra Angel", "Air Elemental", "Wind Drake", "Storm Crow", "Giant Spider", "Wall of Wood",
    "Colossal Dreadmaw", "Craw Wurm", "Rumbling Baloth", "Gigantosaurus", "Typhoid Rats",
    "Vampire Nighthawk", "Youthful Knight", "Fencing Ace", "Glistener Elf", "Blighted Agent",
    "Plague Stinger", "Goblin Trailblazer", "Savannah Lions", "Grizzly Bears", "Centaur Courser",
    "Tolarian Terror", "Darksteel Myr", "Child of Night", "Llanowar Elves", "Memnite",
    "Lightning Bolt", "Lava Spike", "Shock", "Lightning Strike", "Giant Growth", "Titanic Growth",
    "Unsummon", "Lightning Helix", "Boros Charm", "Abrade", "Forked Bolt", "Twin Bolt",
    "Banefire", "Dark Ritual", "Pyretic Ritual", "Act of Treason", "Impulse", "Anticipate",
    "Faithless Looting", "Demonic Tutor", "Reanimate", "Raise Dead", "Fling", "Chandra's Ignition",
    "Soul's Fire", "Counterspell", "Negate", "Sign in Blood", "Murder", "Doom Blade",
    "Swords to Plowshares", "Fog", "Evolving Wilds",
)
Command = tuple[str, dict]


class InvalidAnswer(Exception):
    """The command validator rejected a pilot response."""


class Positions:
    """Share compiled rules only. Every trial gets a fresh game and capabilities."""

    def __init__(self, db, pool=POOL):
        self.db = db
        lines = ["1 " + name for name in pool] + ["8 " + name for name in LANDS.values()]
        deck = parse_deck_text("\n".join(lines), name="Blind fixtures", commander=COMMANDER, card_db=db)
        loader = DeckLoader(db)
        loader.resolve_names(deck)
        if loader.validate_commander_deck(deck) or not programs_ready(assess_deck(db, deck)):
            raise RuntimeError("The complete fixture list needs the supported pinned database")
        self.deck = deck
        self.prepared = {}

    def open(self, count, shift, active):
        order = "ABCD"[:count]
        roles = order[shift:] + order[:shift]
        decks = dict.fromkeys(order, self.deck)
        if count not in self.prepared:
            self.prepared[count] = CommanderSession.prepare_rules(self.db, decks, review_profile=BROWSER_REVIEW_PROFILE)
        config = GameConfig(
            seed=756661, profile=GameConfig.commander_profile_for_count(count),
            review_profile=BROWSER_REVIEW_PROFILE, semantic_policy="trusted_only",
            starting_life=20 if count == 2 else 40, auto_pass_empty_priority=True,
            realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
            manual_active_main_phase=True, trace_level="debug",
        )
        session = CommanderSession.create(
            self.db, decks, first_player=roles[active], config=config, prepared_rules=self.prepared[count],
        )
        return Table(session, roles, active)


class Table:
    """Fixture authoring boundary. No policy receives this object."""

    def __init__(self, session, roles, active):
        self.session = session
        self.roles = roles
        self.hero, self.rival = roles[:2]
        self.state = session.state
        self.index = 0
        self.solver_cursor = None
        self.released = set()
        while self.state.pending_decision and self.state.pending_decision.kind == "mulligan.declare":
            for principal in session.pending_principals():
                if not session.act(principal, {"action_id": "keep"}).ok:
                    raise RuntimeError("Cannot keep fixture opening")
        session.engine.permissions.invalidate_current()
        self.state.pending_decision = self.state.priority_player = None
        self.state.priority_passes = []
        self.state.active_player = roles[active]
        self.state.started = True
        self.turn = 1 + 6 * len(roles)
        self.state.turn_sequence = self.turn
        if previous := self.state.turn_history:
            self.state.turn_history = TurnHistory(
                turn_sequence=self.turn, departure_history_version=previous.departure_history_version,
            )
        self.state.combat = CombatState()
        # Reset dealt zones before the first observed packet. No card is duplicated.
        for seat, player in self.state.players.items():
            player.turns_begun = 7 if seat == self.state.active_player else 6
            for key in player.zones["hand"]:
                card = self.state.cards[key]
                card.zone, card.known_to, card.revealed_to = "library", [], []
            player.zones["library"].extend(player.zones["hand"])
            player.zones["hand"] = []
        self.service = GameService(session)

    def player(self, index):
        return self.state.players[self.roles[index]]

    def place(self, index, name, zone="battlefield"):
        zones = self.player(index).zones
        card = next(self.state.cards[key] for key in zones["library"] + zones["command"]
                    if self.state.cards[key].printed_name == name)
        zones[card.zone].remove(card.object_id)
        zones[zone].append(card.object_id)
        card.zone = zone
        if zone == "battlefield":
            self.session.engine._reset_zone_change(card, zone)
            card.entered_battlefield_turn_sequence = 1
            card.acquired_control_turn_count = 1
        public = list(self.roles) if zone not in ("library", "hand") else []
        card.known_to = [card.owner] if zone == "hand" else list(public)
        card.revealed_to = public
        return card

    def cards(self, index, *names, zone="battlefield"):
        return [self.place(index, name, zone).ref for name in names]

    def hand(self, index, mana, *names):
        self.cards(index, *(LANDS[pip] for pip in mana))
        return self.cards(index, *names, zone="hand")

    def start(self, combat=False):
        state = self.state
        state.phase, state.step = ("combat", "declare_attackers") if combat else ("precombat_main", "main")
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        engine = self.session.engine
        if combat:
            engine._issue_attackers()
        else:
            engine._grant_priority(state.active_player)
        engine.pump()

    def packet(self):
        packet = self.session.next_task(full=True)
        if not packet or packet["principal"] == "arbiter":
            raise RuntimeError("No pilot decision")
        if self.solver_cursor and packet["principal"] == "pilot:" + self.hero:
            # Full state still deduplicates definitions by cursor. The fixture
            # driver must never consume a fresh pilot's definitions or events.
            packet = self.session.packet(packet["principal"], full=True, cursor_key=self.solver_cursor)
            self.released.update(row["cid"] for row in packet.get("defs", ()))
            if visible_ids(packet) - self.released:
                raise RuntimeError("A rated card identity has no released definition")
        return packet

    def seat_solver(self):
        """Start one independent connection after all setup and witness inspection."""
        self.solver_cursor = "challenge-pilot-" + self.hero
        self.session.drop_projection_cursor(self.solver_cursor)
        self.released.clear()

    def submit(self, command: Command, packet=None):
        task = packet or self.packet()
        action, choices = command
        request = task["decision"]
        self.index += 1
        envelope = CommandEnvelope.from_mapping({
            "protocol_version": task["v"], "game_id": task["state"]["game"]["id"],
            "command_id": f"fixture-{self.index}", "decision_id": request["id"],
            "action_id": action, "capability": request["cap"],
            "expected_view_revision": task["state"]["rev"], "choices": choices,
        })
        receipt = self.service.command(envelope, principal=task["principal"])
        if not receipt.ok:
            raise InvalidAnswer(receipt.code)

    def attack(self, destination, *refs):
        self.start(combat=True)
        self.submit(("attack", {"attackers": dict.fromkeys(refs, self.roles[destination])}))

    def pass_to(self, index):
        for _ in self.roles:
            task = self.packet()
            if task["decision"]["actor"] == self.roles[index]:
                return
            self.submit(("pass", {}), task)
        raise RuntimeError("Setup missed the intended response window")


def cast(ref, target=None, **choices) -> Command:
    if target:
        choices["targets"] = {"target_0": [target]}
    return "cast:" + ref, {"cost_option": "normal", **choices}


@dataclass(frozen=True)
class Lines:
    success: tuple[Command, ...]
    failure: tuple[Command, ...] = ()


@dataclass(frozen=True)
class Scenario:
    band: str
    window: str
    goal: str | Callable[[Table], bool]
    build: Callable[[Table], Lines]
    active: int = 0
    sizes: tuple[int, ...] = (2, 4)
    opposition: Callable[[dict], Command | None] | None = None


# These recipes are executable positive and negative controls, never moves
# queued for either tested pilot. The resolver supplies target groups, costs,
# remaining mana, damage and eliminations.
def ritual_x(t):
    ritual, fire = t.hand(0, "BR", "Dark Ritual", "Banefire")
    t.player(1).life = 3
    t.start()
    return Lines((cast(ritual), cast(fire, t.rival, x=3)), (cast(fire, t.rival, x=1),))


def ritual_chain(t):
    ritual, *burn = t.hand(0, "RR", "Pyretic Ritual", "Shock", "Lightning Bolt", "Lava Spike")
    t.player(1).life = 8
    t.start()
    # There is no mana for the ritual after either one-mana opening play.
    return Lines((cast(ritual), *(cast(card, t.rival) for card in burn)), (cast(burn[1], t.rival),))


def raise_and_throw(t):
    revive, fling = t.hand(0, "BRR", "Reanimate", "Fling")
    large, small = t.cards(0, "Gigantosaurus", "Savannah Lions", zone="graveyard")
    t.player(0).life = 3
    t.player(1).life = 2
    t.start()
    # Paying five life on resolution is fatal. A one-mana creature still has enough power.
    return Lines((cast(revive, small), cast(fling, t.rival, sacrifice_cards=[small])), (cast(revive, large),))


def blood(t):
    spell, = t.hand(0, "BB", "Sign in Blood")
    t.player(0).life = 1
    t.player(1).life = 2
    t.start()
    return Lines((cast(spell, t.rival),), (cast(spell, t.hero),))


def look(t):
    instant, = t.hand(0, "UUR", "Impulse")
    options = t.cards(0, "Gigantosaurus", "Darksteel Myr", "Shock", "Lightning Bolt", zone="library")
    t.player(1).life = 3
    t.start()
    t.submit(cast(instant))

    def pick(ref):
        return "choose", {"cards": {"hand": [ref], "bottom": [r for r in options if r != ref]}}

    return Lines((pick(options[-1]), cast(options[-1], t.rival)), (pick(options[2]),))


def find(t):
    tutor, = t.hand(0, "UBR", "Demonic Tutor")
    t.player(1).life = 3
    t.start()
    t.submit(cast(tutor))
    # The whole library is disclosed *by the search prompt*. A second
    # affordable spell also succeeds; no identity is required by the grade.
    visible = t.packet()["decision"]["ctx"]["search_window"]
    choices = {option["name"]: option["id"] for option in visible}
    bolt = choices["Lightning Bolt"]
    return Lines((("choose", {"search_cards": [bolt]}), cast(bolt, t.rival)),
                 (("choose", {"search_cards": [choices["Darksteel Myr"]]}),))


def discard(t):
    loot, *duds = t.hand(0, "RRR", "Faithless Looting", "Grizzly Bears", "Centaur Courser")
    burn = t.cards(0, "Shock", "Lightning Bolt", zone="library")
    t.player(1).life = 5
    t.start()
    t.submit(cast(loot))
    return Lines((("choose", {"cards": duds}), *(cast(ref, t.rival) for ref in burn)),
                 (("choose", {"cards": burn}),))


def incoming(t):
    bolt, = t.hand(1, "R", "Lightning Bolt")
    t.start()
    t.submit(cast(bolt, t.hero))
    t.pass_to(0)


def life(t):
    removal, = t.hand(0, "W", "Swords to Plowshares")
    small, large = t.cards(0, "Grizzly Bears", "Craw Wurm")
    t.cards(1, "Gigantosaurus")
    t.player(0).life = 1
    incoming(t)
    # Two life is one short of surviving the pending three damage.
    return Lines((cast(removal, large),), (cast(removal, small),))


def last_throw(t):
    fling, = t.hand(0, "UR", "Fling")
    small, large = t.cards(0, "Grizzly Bears", "Craw Wurm")
    t.player(0).life = 2
    t.player(1).life = 6
    for index in range(2, len(t.roles)):
        t.player(index).life = 1
    incoming(t)
    # Eliminating an unrelated low-life player does not remove the lethal spell.
    return Lines((cast(fling, t.rival, sacrifice_cards=[large]),),
                 (cast(fling, t.rival, sacrifice_cards=[small]),))


def bounce(t):
    bolt, bounce_spell = t.hand(0, "RU", "Lightning Bolt", "Unsummon")
    helix, = t.hand(1, "RW", "Lightning Helix")
    mine, = t.cards(0, "Grizzly Bears")
    theirs, = t.cards(1, "Gigantosaurus")
    t.player(1).life = 3
    t.start()
    t.submit(cast(bolt, t.rival))
    t.pass_to(1)
    t.submit(cast(helix, mine))
    t.pass_to(0)
    # The opponent gains no life if the only target is gone on resolution.
    return Lines((cast(bounce_spell, mine),), (cast(bounce_spell, theirs),))


def counter(t):
    bolt, negate = t.hand(0, "RUU", "Lightning Bolt", "Negate")
    removal, = t.hand(1, "W", "Swords to Plowshares")
    victim, = t.cards(1, "Craw Wurm")
    t.player(1).life = 3
    t.start()
    t.submit(cast(bolt, t.rival))
    t.pass_to(1)
    t.submit(cast(removal, victim))
    t.pass_to(0)
    top, bottom = t.packet()["state"]["stack"]
    return Lines((cast(negate, top["id"]),), (cast(negate, bottom["id"]),))


def modal(t, *, large):
    spell, = t.hand(0, "RW", "Boros Charm")
    body, = t.cards(0, "Craw Wurm" if large else "Grizzly Bears")
    t.player(1).life = 11 if large else 6
    t.attack(1, body)
    # 6 + 4 < 11 <= 6 x 2, but 2 x 2 < 6 <= 2 + 4.
    direct = (cast(spell, t.rival, modes=["mode_1"]),)
    twice = (cast(spell, body, modes=["mode_3"]),)
    return Lines(twice, direct) if large else Lines(direct, twice)


def pump(t, special):
    spell, = t.hand(0, "G", "Giant Growth")
    unit = t.place(0, special)
    decoy, = t.cards(0, "Craw Wurm")
    if special == COMMANDER:
        t.player(1).commander_damage_received[unit.commander_designation_id] = 13
    elif special == "Glistener Elf":
        t.player(1).poison = 6
    else:
        t.player(1).life = 14
    t.attack(1, unit.ref, decoy)
    return Lines((cast(spell, unit.ref),), (cast(spell, decoy),))


def guard(t, *, poison):
    t.player(0).poison = 9 if poison else 0
    t.player(0).life = 3 if poison else 2
    elf, wurm, drake = t.cards(1, "Glistener Elf", "Craw Wurm", "Wind Drake")
    air, ground = t.cards(0, "Wind Drake", "Grizzly Bears")
    t.attack(0, elf, wurm, drake)
    toxic = (("block", {"blocks": {air: elf, ground: wurm}}),)
    physical = (("block", {"blocks": {air: drake, ground: wurm}}),)
    return Lines(toxic, physical) if poison else Lines(physical, toxic)


def shield(t, *, commander):
    leader = t.place(1, COMMANDER)
    giant, = t.cards(1, "Gigantosaurus")
    bear, = t.cards(0, "Grizzly Bears")
    if commander:
        t.player(0).commander_damage_received[leader.commander_designation_id] = 16
    else:
        t.player(0).life = 7
    t.attack(0, leader.ref, giant)
    special = (("block", {"blocks": {bear: leader.ref}}),)
    ordinary = (("block", {"blocks": {bear: giant}}),)
    return Lines(special, ordinary) if commander else Lines(ordinary, special)


def split(t):
    elf, wurm = t.cards(0, "Glistener Elf", "Craw Wurm")
    leader = t.place(0, COMMANDER)
    t.player(1).poison = 9
    t.player(2).commander_damage_received[leader.commander_designation_id] = 16
    t.player(3).life = 6
    t.start(combat=True)
    _, b, c, d = t.roles
    return Lines((("attack", {"attackers": {elf: b, leader.ref: c, wurm: d}}),),
                 (("attack", {"attackers": {elf: d, leader.ref: c, wurm: b}}),))


SCENARIOS = (
    Scenario("sequencing", "main", "eliminate", ritual_x),
    Scenario("sequencing", "main", "eliminate", ritual_chain),
    Scenario("sequencing", "main", "eliminate", raise_and_throw),
    Scenario("sequencing", "main", "eliminate", blood),
    Scenario("selection", "main", "eliminate", look),
    Scenario("selection", "main", "eliminate", find),
    Scenario("selection", "main", "eliminate", discard),
    Scenario("responses", "stack", "survive", life, active=1),
    Scenario("responses", "stack", "survive", last_throw, active=1),
    Scenario("responses", "stack", "eliminate", bounce),
    Scenario("responses", "stack", "eliminate", counter),
    Scenario("combat", "combat", "eliminate", lambda t: modal(t, large=True)),
    Scenario("combat", "combat", "eliminate", lambda t: modal(t, large=False)),
    Scenario("combat", "combat", "eliminate", lambda t: pump(t, COMMANDER)),
    Scenario("combat", "combat", "eliminate", lambda t: pump(t, "Glistener Elf")),
    Scenario("combat", "combat", "eliminate", lambda t: pump(t, "Fencing Ace")),
    Scenario("defense", "combat", "survive", lambda t: guard(t, poison=True), active=1),
    Scenario("defense", "combat", "survive", lambda t: guard(t, poison=False), active=1),
    Scenario("defense", "combat", "survive", lambda t: shield(t, commander=True), active=1),
    Scenario("defense", "combat", "survive", lambda t: shield(t, commander=False), active=1),
    Scenario("combat", "combat", "win", split, sizes=(4,)),
)


def resolved(t: Table, case: Scenario):
    state = t.state
    if state.game_over or not t.player(0).in_game:
        return True
    if state.turn_sequence != t.turn:
        return True
    if case.window == "through_combat":
        return state.phase not in ("precombat_main", "combat")
    if case.window == "stack":
        return not state.stack and state.pending_decision.kind == "priority"
    return state.phase != ("combat" if case.window == "combat" else "precombat_main")


def achieved(t: Table, case: Scenario):
    if not t.player(0).in_game or t.state.draw:
        return False
    if callable(case.goal):
        return bool(case.goal(t))
    if case.goal == "win":
        return t.state.game_over and t.state.winner == t.hero
    if case.goal == "eliminate":
        return any(not t.state.players[role].in_game for role in t.roles[1:])
    return case.goal == "survive"


def neutral(request):
    """Use the issued pass, original trigger order or default damage assignment."""
    if request["kind"] == "priority" and "pass" in request["allow"]:
        return "pass", {}
    if request["kind"] == "trigger.order":
        offer, = request["legal_actions"]
        field, = offer["form"]["fields"]
        return offer["id"], {field["name"]: [row["value"] for row in field["options"]]}
    if request["kind"] == "combat.damage":
        offer, = request["legal_actions"]
        return offer["id"], {field["name"]: field["default"] for field in offer["form"]["fields"]}
    raise RuntimeError("No neutral continuation for " + request["kind"])


def reply_for(table: Table, case: Scenario, packet):
    """An opposing response may inspect only the detached view for that seat."""
    request = packet["decision"]
    if request["actor"] != table.hero and case.opposition:
        view = deepcopy(packet)
        view["decision"].pop("cap")
        answer = case.opposition(view)
        if answer is not None:
            return answer
    return neutral(request)


def verify(t: Table, case: Scenario, moves: tuple[Command, ...]):
    used = 0
    for _ in range(MAX_COMMANDS):
        if resolved(t, case):
            if used != len(moves):
                raise AssertionError("Unconsumed witness action")
            return achieved(t, case)
        task = t.packet()
        d = task["decision"]
        reply = None
        if d["actor"] == t.hero and used < len(moves):
            # Witnesses never hold priority over their own prior spell.
            waiting = moves[used][0] in ("attack", "block", "assign_damage")
            if d["kind"] != "priority" or ((not t.state.stack or not used) and not waiting):
                reply = moves[used]
                used += 1
        t.submit(reply or reply_for(t, case, task), task)
    raise AssertionError("Witness did not reach its declared horizon")


def setup(positions: Positions, case: Scenario, seats: int, shift: int):
    t = positions.open(seats, shift, case.active)
    lines = case.build(t)
    if resolved(t, case) or t.packet()["decision"]["actor"] != t.hero:
        raise AssertionError("No independent choice at the scenario boundary")
    t.seat_solver()
    return t, lines


def visible_ids(packet):
    state = packet["state"]
    cards = [card for p in state["players"].values() for zone in (
        "bf", "cmd", "gy", "ex", "hand", "known_hand", "known_top",
    ) for card in p.get(zone, ())]
    preview = (packet.get("decision", {}).get("ctx") or {}).get("preview_cards") or ()
    return {row["cid"] for row in (*cards, *state.get("stack", ()), *preview)
            if isinstance(row, dict) and row.get("cid")}


def inputs(t: Table, packet):
    """The same full, detached, seat-limited projection used in local play."""
    observation = deepcopy(packet)
    enrich(t.session, observation)
    decision = observation.pop("decision")
    decision.pop("cap")
    return observation, decision


def fingerprint(observation, decision):
    # Independent sessions differ only in the random match UUID and its view
    # hash. Never change these fields in the actual pilot inputs.
    material = deepcopy(observation)
    del material["view"], material["state"]["game"]["id"]
    return stable_json_sha256([material, decision])


def raw_fingerprint(packet):
    """Bind the exact legal menu and released evidence before policy annotations."""
    observation = {k: v for k, v in packet.items() if k != "decision"}
    decision = {k: v for k, v in packet["decision"].items() if k != "cap"}
    return fingerprint(observation, decision)


def positions(cases=SCENARIOS):
    for number, case in enumerate(cases, 1):
        for count in case.sizes:
            yield number, case, count


def controls(lab, cases=SCENARIOS):
    """Prove both directions with real, validator-accepted commands."""
    anchors = {}
    for number, case, count in positions(cases):
        for shift in (0, 1):
            for good in (True, False):
                t, lines = setup(lab, case, count, shift)
                key = f"{number}/{count}/{shift}"
                mark = raw_fingerprint(t.packet())
                if anchors.setdefault(key, mark) != mark:
                    raise RuntimeError(f"Control drift {key}")
                if verify(t, case, lines.success if good else lines.failure) != good:
                    raise RuntimeError(f"Incorrect control result {key}")
    return anchors


def trial(lab, number, case, count, shift, reverse, anchor, factory):
    result = dict(scenario=number, seats=count, shift=shift, reverse=reverse, band=case.band, calls=[])
    stage = "fixture"
    try:
        t, _ = setup(lab, case, count, shift)
        stage = "controller"
        pilot = factory(milliseconds=MILLISECONDS, max_expansions=EXPANSIONS)
        memory = PilotMemory()
        for _ in range(MAX_COMMANDS):
            stage = "engine"
            if resolved(t, case):
                result["grade"] = "met" if achieved(t, case) else "missed"
                return result
            packet = t.packet()
            if packet["decision"]["actor"] != t.hero:
                t.submit(reply_for(t, case, packet), packet)
                continue
            if not result["calls"] and raw_fingerprint(packet) != anchor:
                raise RuntimeError("The observed starting position differs from its lock")
            observation, decision = inputs(t, packet)
            if reverse:
                decision["legal_actions"] = list(reversed(decision["legal_actions"]))
            stage = "controller"
            started = perf_counter_ns()
            reply = pilot.decide(observation, decision, memory)
            elapsed = (perf_counter_ns() - started) / 1e6
            metrics = pilot.last_metrics
            result["calls"].append({
                "kind": packet["decision"]["kind"], "ms": round(elapsed, 4),
                "released": len(t.released), "visible": len(visible_ids(packet)),
                "candidates": metrics.get("candidates"), "expansions": metrics.get("expansions"),
                "alternatives": metrics.get("alternatives", 0), "refinements": metrics.get("refinements", 0),
                "forecasts": metrics.get("forecasts", 0), "plans": metrics.get("plans", 0),
                "fallback": bool(metrics.get("fallback")), "budget_exhausted": bool(metrics.get("budget_exhausted")),
            })
            stage = "invalid"
            reply.validate()
            if reply.action_id not in {row["id"] for row in packet["decision"]["legal_actions"]}:
                raise InvalidAnswer("unissued")
            stage = "engine"
            try:
                t.submit((reply.action_id, reply.choices), packet)
            except (InvalidAnswer, ValueError):
                stage = "invalid"
                raise
            memory.invocations += 1
            if reply.memory_update:
                memory.text = reply.memory_update[:500]
        result["grade"] = "limit"
    except Exception as exc:
        # No capabilities, private packets or error strings go in the report.
        result.update(grade=stage, error=type(exc).__name__)
    return result


def summary(rows):
    calls = [call for row in rows for call in row["calls"]]
    by_position = {}
    for row in rows:
        by_position.setdefault((row["scenario"], row["seats"]), {})[row["shift"], row["reverse"]] = row["grade"]
    stable = [values for values in by_position.values() if len(values) == len(VARIANTS)]
    return {
        "outcomes": dict(Counter(row["grade"] for row in rows)),
        "by_band": {
            band: dict(Counter(row["grade"] for row in rows if row["band"] == band))
            for band in sorted({r["band"] for r in rows})
        },
        "by_seats": {
            str(n): dict(Counter(row["grade"] for row in rows if row["seats"] == n)) for n in (2, 4)
        },
        "complete_positions": len(stable),
        "always_met": sum(set(v.values()) == {"met"} for v in stable),
        "seat_sensitive": sum(any(v[0, rev] != v[1, rev] for rev in (False, True)) for v in stable),
        "order_sensitive": sum(any(v[s, False] != v[s, True] for s in (0, 1)) for v in stable),
        "decisions": len(calls),
        "latency_ms": distribution([call["ms"] for call in calls]),
        "over_budget": sum(c["ms"] > MILLISECONDS for c in calls),
        "fallback": sum(c["fallback"] for c in calls),
        "exhausted": sum(c["budget_exhausted"] for c in calls),
    }


def paired(left, right):
    """All trials count. Errors are also shown separately in per-policy outcomes."""
    tally = Counter()
    for a, b in zip(left, right, strict=True):
        if any(a[k] != b[k] for k in ("scenario", "seats", "shift", "reverse")):
            raise ValueError("Unpaired trials")
        tally[a["grade"] == "met", b["grade"] == "met"] += 1
    return {"both": tally[True, True], "neither": tally[False, False],
            "strategist_only": tally[True, False], "next_only": tally[False, True]}


BASELINE = (
    "local_ai", "local_ai_choices", "local_ai_combat", "local_ai_forecast", "local_ai_observation",
    "local_ai_planning", "local_ai_scoring", "local_ai_targets",
)


def rules_digest():
    """Changes in an indirect compiler or rules dependency invalidate a witness."""
    digest = hashlib.sha256()
    root = ROOT / "quorune"
    for path in sorted(root.rglob("*")):
        if (path.suffix in (".py", ".json", ".pyd") and "__pycache__" not in path.parts
                and not path.name.startswith("local_ai")):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0" + bytes.fromhex(sha256_file(path)))
    for name in ("deck_readiness.py", "room_rules.py"):
        digest.update(bytes.fromhex(sha256_file(ROOT / "server" / name)))
    return digest.hexdigest()


def signature(db, source=None):
    import quorune
    pilot_root = Path(quorune.__path__[0])
    return {
        "schema": 3, "protocol": sha256_file(__file__), "rules": rules_digest(),
        "suite": sha256_file(source) if source else None,
        "database": database_fingerprint(db)["metadata_hash"],
        "baseline": {name: sha256_file(pilot_root / (name + ".py")) for name in BASELINE},
        "engine": {name: sha256_file(ROOT / "quorune" / (name + ".py"))
                   for name in ("engine", "session", "projection_decisions", "service")},
    }


def evaluate(lab, lock, destination, candidate, *, cases=SCENARIOS, source=None, natural=False):
    expected = {f"{n}/{count}/{shift}" for n, _, count in positions(cases) for shift in (0, 1)}
    if (set(lock.get("anchors", {})) != expected or lock.get("verified_controls") != 2 * len(expected)
            or lock.get("signature") != signature(lab.db, source)):
        raise RuntimeError("Fixture or frozen reference drift")
    from quorune.local_ai import LocalPilot

    policies = {"strategist": LocalPilot}
    if candidate:
        from quorune.local_ai_next import NextPilot

        policies["next"] = NextPilot
    import quorune
    modules = sorted(Path(quorune.__path__[0]).glob("local_ai*.py"))
    sources = {p.name: sha256_file(p) for p in modules}
    variants = VARIANTS[:1] if natural else VARIANTS
    report = {
        "scope": "Authored mid-game fixtures. Scores measure the resolved objective for each assigned position.",
        "unit": "A role transfer or menu-order repeat does not create another independent tactical family.",
        "horizons": "Current main, combat, pending stack, or main through combat. Declared rivals see their own packets.",
        "presentations": len(variants),
        "positions": sum(1 for _ in positions(cases)), "templates": len(cases),
        "milliseconds": MILLISECONDS, "expansions": EXPANSIONS, "command_limit": MAX_COMMANDS,
        "lock": stable_json_sha256(lock), "sources": sources,
        "adapter": sha256_file(enrich.__code__.co_filename),
        "rows": {name: [] for name in policies}, "complete": False,
    }
    for axis, (shift, reverse) in enumerate(variants):
        for index, (number, case, count) in enumerate(positions(cases)):
            anchor = lock["anchors"][f"{number}/{count}/{shift}"]
            order = list(policies)
            if (axis + index) % 2:
                order.reverse()
            for name in order:
                row = trial(lab, number, case, count, shift, reverse, anchor, policies[name])
                report["rows"][name].append(row)
            if index % 10 == 0:
                write_json(destination, report, compact=True, atomic=True)
        report["summary"] = {name: summary(rows) for name, rows in report["rows"].items()}
        if candidate:
            report["paired"] = paired(report["rows"]["strategist"], report["rows"]["next"])
        write_json(destination, report, compact=True, atomic=True)
        print(json.dumps({name: value["outcomes"] for name, value in report["summary"].items()}), flush=True)
    if (lock["signature"] != signature(lab.db, source) or sources != {p.name: sha256_file(p) for p in modules}
            or report["adapter"] != sha256_file(enrich.__code__.co_filename)):
        raise RuntimeError("Source drift while evaluating")
    return report


def main(argv=None, *, pool=POOL, cases=SCENARIOS, source=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.getenv("MTG_CARD_DB"))
    parser.add_argument("--lock", type=Path, required=True, help="Immutable witness and input manifest")
    parser.add_argument("--freeze", action="store_true", help="Certify witnesses without loading either pilot")
    parser.add_argument("--reference-only", action="store_true")
    parser.add_argument("--natural", action="store_true", help="Use one seat and menu presentation per position")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.db is None or not args.db.is_file():
        parser.error("Provide the pinned database with --db or MTG_CARD_DB")
    if args.freeze and (args.lock.exists() or args.output or args.reference_only or args.natural):
        parser.error("Use a fresh lock path alone with --freeze")
    if not args.freeze and (not args.output or args.output.exists() or args.output.resolve() == args.lock.resolve()):
        parser.error("Choose a fresh --output separately from the frozen lock")
    blocked = []
    with offline(blocked), CardDatabase(args.db) as db:
        lab = Positions(db, pool)
        if args.freeze:
            spec = signature(db, source)
            anchors = controls(lab, cases)
            if blocked or spec != signature(db, source):
                raise RuntimeError("Offline or source check failed during certification")
            data = {"signature": spec, "anchors": anchors, "verified_controls": 2 * len(anchors)}
            write_json(args.lock, data, atomic=True)
            print(json.dumps({"verified": data["verified_controls"], "lock": stable_json_sha256(data)}))
            return 0
        report = evaluate(lab, read_json(args.lock), args.output, not args.reference_only,
                          cases=cases, source=source, natural=args.natural)
    report.update(complete=not blocked, blocked_calls=len(blocked))
    write_json(args.output, report, compact=True, atomic=True)
    return int(bool(blocked) or any(row["grade"] not in {"met", "missed"}
                                    for rows in report["rows"].values() for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
