"""Private, JSON-safe chapter state. The authenticated store serializes these transitions."""

from __future__ import annotations

from copy import deepcopy
from typing import Literal

from . import campaign_bridge as bridge
from . import campaign_frontier as frontier
from . import campaign_rewards as rewards
from .campaign_content import check_deck, enemy_deck
from .campaign_frontier import CampaignError


SCHEMA_VERSION = 1
LOADOUTS = ("Field", "Siege", "Boss")
Outcome = Literal["win", "loss", "draw", "surrender"]
_ACTIONS = {
    "focus": {"focus"}, "buy": {"id"}, "claim": {"id", "cards"}, "present": {"id"},
    "save_loadout": {"name", "deck", "flex"}, "select_loadout": {"name"}, "restore_starter": set(),
    "mentor": {"starter"}, "recruit": {"starter"}, "lead": {"starter"},
}


def _check_version(state: dict, content: dict) -> None:
    if (state.get("schema_version") != SCHEMA_VERSION or state.get("content_version") != content["version"]
            or state.get("rules") != content["rules"]):
        raise CampaignError("This chapter was saved under different rules or content. Recovery is required.")


def _loadouts(deck: dict) -> dict:
    return {name: {"deck": deepcopy(deck), "flex": []} for name in LOADOUTS}


def new_campaign(content: dict, campaign_id: str, seed: int, starter: str) -> dict:
    if type(starter) is not str or starter not in content.get("initial_starters", content["starters"]):
        raise CampaignError("Select an available starting commander.")
    if type(seed) is not int or type(campaign_id) is not str or not campaign_id:
        raise CampaignError("A campaign requires its own identity and seed.")
    deck = content["starters"][starter]["deck"]
    state = {
        "schema_version": SCHEMA_VERSION, "campaign_id": campaign_id, "seed": seed,
        "content_version": content["version"], "chapter": content["chapter"], "rules": deepcopy(content["rules"]),
        "starter": starter, "origin": starter, "mentor": None, "recruits": [], "other_leaders": {},
        "step": 1, "gold": 60, "focus": "balanced", "towns": frontier.initial_towns(),
        "collection": rewards.starting_collection(content, starter),
        "loadouts": _loadouts(deck),
        "selected": LOADOUTS[0], "packs": [], "pending": None, "claimed": {},
        "active": None, "history": [], "last_result": None, "settled": {},
        "attempts": {"practice": 0, "boss": 0}, "complete": False, "assisted": False,
        "secured": [],
    }
    _validate_loadout(state, content, deck, [])
    state["choices"] = frontier.announce(state, content)
    state["stock"] = rewards.shop_stock(state, content)
    return state


def player_deck(state: dict) -> dict:
    return deepcopy(state["loadouts"][state["selected"]]["deck"])


def saved_decks(state: dict) -> tuple[dict, ...]:
    """Revalidate all saved decks, including those of a commander currently at the refuge."""
    return tuple(deepcopy(row["deck"]) for leader in (state, *state.get("other_leaders", {}).values())
                 for row in leader["loadouts"].values())


def _validate_loadout(state: dict, content: dict, deck: dict, flex: list[str]) -> None:
    try:
        check_deck(content, deck)
    except ValueError as error:
        raise CampaignError(str(error)) from error
    commander = content["starters"][state["starter"]]["deck"]["commander"]
    if deck["commander"] != commander or state["collection"].get(commander, 0) != 1:
        raise CampaignError("This loadout must use its own commander from your collection.")
    cards = deck["cards"]
    for card, count in cards.items():
        if content["cards"][card]["basic"] and card in content["basics"]:
            continue
        if count > state["collection"].get(card, 0):
            raise CampaignError("The loadout exceeds the copies in your collection.")
    if (type(flex) is not list or len(flex) > len(cards) or any(type(c) is not str or c not in cards for c in flex)
            or len(set(flex)) != len(flex)):
        raise CampaignError("Mark distinct cards from the current library for swapping.")


def _edit(state: dict, content: dict, action: dict) -> None:
    op = action["op"]
    if op == "restore_starter":
        start = content["starters"][state["starter"]]
        state["loadouts"][state["selected"]] = {"deck": deepcopy(start["deck"]), "flex": []}
        if state["selected"] == "Siege":
            state.get("bridges", {}).pop(state["starter"], None)
        return
    name = action["name"]
    if name not in LOADOUTS:
        raise CampaignError("Choose Field, Siege or Boss.")
    if op == "save_loadout":
        _validate_loadout(state, content, action["deck"], action["flex"])
        state["loadouts"][name] = {"deck": deepcopy(action["deck"]), "flex": list(action["flex"])}
        if name == "Siege":
            state.get("bridges", {}).pop(state["starter"], None)
    state["selected"] = name


def _colors(content: dict, leader: str) -> frozenset[str]:
    commander = content["starters"][leader]["deck"]["commander"]
    return frozenset(content["cards"][commander]["colors"])


def _open_origin(state: dict, content: dict, step: int) -> str | None:
    if state["step"] < step or state["complete"] or state["active"] or state["pending"]:
        return None
    origin = state.get("origin", state["starter"])
    return origin if len(_colors(content, origin)) == 1 else None


def mentor_choices(state: dict, content: dict) -> list[str]:
    """A single peer of the starting color can join after the first expedition."""
    origin = _open_origin(state, content, 2)
    if origin is None or state.get("mentor") is not None:
        return []
    color = _colors(content, origin)
    commander = content["starters"][origin]["deck"]["commander"]
    return [key for key in content.get("initial_starters", ())
            if _colors(content, key) == color and content["starters"][key]["deck"]["commander"] != commander]


def alliance_choices(state: dict, content: dict) -> list[str]:
    """Each alliance adds a different color to the original mono identity."""
    recruits = state.get("recruits", [])
    origin = _open_origin(state, content, 6 if recruits else 3)
    if origin is None or len(recruits) >= 2:
        return []
    color = _colors(content, origin)
    allies = content.get("allies", {})
    origins = {origin}
    # Older catalogs list one starter per color. Preserve explicit restrictions
    # whenever this origin already has its own registered alliances.
    if not any(origin in kit["origins"] for kit in allies.values()):
        origins = {key for key in content["starters"] if _colors(content, key) == color}
    taken = {_colors(content, key) for key in recruits}
    return [key for key, kit in allies.items()
            if origins.intersection(kit["origins"]) and key not in recruits
            and len(pair := _colors(content, key)) == 2 and color < pair and pair not in taken]


def _collection_with_kit(state: dict, content: dict, target: str) -> dict:
    """Leaders share owned copies. Joining never converts overlap to currency."""
    collection = dict(state["collection"])
    for card, count in rewards.starting_collection(content, target).items():
        collection[card] = max(count, collection.get(card, 0))
    return collection


def _recruitment(state: dict, content: dict, target: str) -> tuple[dict, dict, dict]:
    # Preview and commitment share the same collection and substitution checks.
    collection = _collection_with_kit(state, content, target)
    loadouts = _loadouts(content["starters"][target]["deck"])
    source = state["loadouts"][state["selected"]]
    try:
        _validate_loadout(state, content, source["deck"], source["flex"])
        siege, info = bridge.prepare(state, content, target, collection)
        if siege is not None:
            proposed = {**state, "starter": target, "collection": collection}
            _validate_loadout(proposed, content, siege["deck"], siege["flex"])
            loadouts["Siege"] = siege
    except CampaignError:
        info = bridge.unavailable(state["selected"], "The active deck needs a manual adjustment for this alliance.")
    return collection, loadouts, info


def _active_bridge(state: dict) -> dict | None:
    leader = state["starter"]
    info = state.get("bridges", {}).get(leader)
    return info if leader in state.get("recruits", ()) and info and info["available"] else None


def recruited_siege(state: dict) -> dict | None:
    """An additional deck requiring the server's trusted review before saving recruitment."""
    return deepcopy(state["loadouts"]["Siege"]["deck"]) if _active_bridge(state) else None


def drop_bridge(state: dict, content: dict) -> None:
    """Discard only the optional proposal if the match owner cannot certify it."""
    if state["active"] is not None:
        raise CampaignError("Finish the current duel before changing your preparation.")
    info = _active_bridge(state)
    if info is None:
        return
    ally = state["starter"]
    state["loadouts"]["Siege"] = {"deck": deepcopy(content["starters"][ally]["deck"]), "flex": []}
    state["bridges"][ally] = bridge.unavailable(
        info["origin_slot"],
        "The adapted deck did not pass the match review. The full ally deck is ready.",
    )


def _change_leader(state: dict, content: dict, action: dict) -> None:
    if state["pending"] is not None:
        raise CampaignError("Claim your current card choices before changing commanders.")
    target = action["starter"]
    if type(target) is not str:
        raise CampaignError("Select an available commander.")
    current = state["starter"]
    origin = state.get("origin", current)
    recruits = state.get("recruits", [])
    others = dict(state.get("other_leaders", {}))
    collection = state["collection"]
    if action["op"] == "mentor":
        if target not in mentor_choices(state, content):
            raise CampaignError("That mentor is not available for this chapter.")
        collection = _collection_with_kit(state, content, target)
        next_leader = {"selected": "Field", "loadouts": _loadouts(content["starters"][target]["deck"])}
    elif action["op"] == "recruit":
        if target not in alliance_choices(state, content):
            raise CampaignError("That alliance is not available for this chapter.")
        collection, slots, info = _recruitment(state, content, target)
        selected = action.get("loadout", "Field")
        if selected not in ("Field", "Siege"):
            raise CampaignError("Choose the full Field kit or the adapted Siege deck.")
        if selected == "Siege" and not info["available"]:
            raise CampaignError("This deck cannot be adapted. Review the full Field kit before recruiting.")
        next_leader = {"selected": selected, "loadouts": slots}
        recruits = [*recruits, target]
    else:
        if target == current:
            return
        if target not in (origin, state.get("mentor"), *recruits) or target not in others:
            raise CampaignError("That commander has not joined this chapter.")
        next_leader = others.pop(target)
    candidate = {**state, "starter": target, "collection": collection}
    for row in next_leader["loadouts"].values():
        _validate_loadout(candidate, content, row["deck"], row["flex"])
    others[current] = {"loadouts": state["loadouts"], "selected": state["selected"]}
    state.update(starter=target, origin=origin, recruits=recruits, other_leaders=others,
                 collection=collection, **next_leader)
    if action["op"] == "mentor":
        state["mentor"] = target
    elif action["op"] == "recruit":
        state["bridges"] = {**state.get("bridges", {}), target: info}


def apply_action(state: dict, content: dict, action: dict) -> None:
    """Handle non-match actions. All price and eligibility decisions are server-owned."""
    _check_version(state, content)
    op = action.get("op") if type(action) is dict else None
    header = {"op", "loadout"} if op == "recruit" else {"op"}
    if type(op) is not str or op not in _ACTIONS or set(action) - header != _ACTIONS[op]:
        raise CampaignError("Invalid campaign action.")
    if op == "present":
        pack = next((p for p in state["packs"] if p["id"] == action["id"]), None)
        if pack is None:
            raise CampaignError("That pack is not part of this campaign.")
        pack["presented"] = True
        return
    if state["active"] is not None:
        raise CampaignError("Finish the current duel before changing your preparation.")
    if op == "focus":
        if action["focus"] not in rewards.FOCUS:
            raise CampaignError("Choose an available reward focus.")
        state["focus"] = action["focus"]
    elif op == "claim":
        rewards.claim(state, content, action["id"], action["cards"])
    elif op == "buy":
        rewards.buy(state, content, action["id"])
    elif op in ("mentor", "recruit", "lead"):
        _change_leader(state, content, action)
    else:
        _edit(state, content, action)


def _selected_choice(state: dict, content: dict, choice_id: str, assisted: bool) -> dict:
    if type(choice_id) is not str or type(assisted) is not bool or (assisted and choice_id != "boss"):
        raise CampaignError("Assistance is available only for the final assault.")
    if choice_id == "practice":
        return frontier.practice(state, content)
    if state["pending"] is not None:
        raise CampaignError("Claim the pending card choice before your next expedition.")
    offer = next((choice for choice in state["choices"] if choice["id"] == choice_id), None)
    if offer is None:
        raise CampaignError("That expedition is not available at this step.")
    return frontier.boss(state, content, assisted=True) if assisted else deepcopy(offer)


def commit_encounter(state: dict, content: dict, choice_id: str, *, assisted: bool = False) -> dict:
    """Freeze the pre-duel checkpoint. A retry after interruption reuses this exact lock."""
    _check_version(state, content)
    if state["active"] is not None:
        raise CampaignError("Resume the committed duel.")
    choice = _selected_choice(state, content, choice_id, assisted)
    kind = choice["kind"]
    player = player_deck(state)
    _validate_loadout(state, content, player, state["loadouts"][state["selected"]]["flex"])
    enemy = enemy_deck(content, choice["enemy"], choice["doctrines"])
    attempt = state["attempts"].get(kind, 0) + 1
    lock = {
        **choice, "choice_id": choice_id, "id": f"{state['campaign_id']}-{choice_id}-{attempt}",
        "step": state["step"], "starter": state["starter"], "focus": state["focus"], "rules": deepcopy(state["rules"]),
        "decks": {"A": player, "B": deepcopy(enemy)}, "teams": {"A": "A", "B": "B"},
        "seed": frontier.stream(state["seed"], "duel", state["step"], choice_id, attempt).randrange(1, 2**31),
        "fronts": [c["town"] for c in state["choices"]] if frontier.phase(state) == "crisis" else [],
    }
    if kind in state["attempts"]:
        state["attempts"][kind] = attempt
    state["active"] = lock
    return deepcopy(lock)


def _settle(state: dict, content: dict, lock: dict, outcome: Outcome) -> dict:
    kind = lock["kind"]
    won = outcome == "win"
    reward = lock["reward"]
    gold = reward["gold"] if won else reward["defeat_gold"]
    state["gold"] += gold
    pack_ids = []
    if won:
        for index in range(reward["packs"]):
            pack_id = f"{lock['id']}-pack-{index + 1}"
            rewards.grant_pack(state, content, lock, pack_id, lock["focus"])
            pack_ids.append(pack_id)
        if reward["choose"]:
            rewards.offer_cards(state, content, lock, f"{lock['id']}-choice", lock["focus"])
    changes = []
    if kind == "boss" and won:
        state["complete"] = True
        state["assisted"] = lock["assisted"]
        state["secured"].append(state["chapter"])
        changes = [{"town": town, "occupied": False} for town in frontier.occupied(state["towns"])]
        state["towns"] = frontier.initial_towns()
    elif kind not in ("practice", "boss"):
        changes = frontier.resolve_towns(
            state["towns"], lock["step"], kind, lock["town"], won, lock["fronts"],
        )
        state["step"] += 1
    receipt = {
        "id": lock["id"], "kind": kind, "title": lock["title"], "town": lock["town"],
        "outcome": outcome, "gold": gold, "packs": pack_ids, "assisted": lock["assisted"],
        "changes": changes, "step": lock["step"], "doctrines": lock["doctrines"],
    }
    if kind != "practice" and (kind != "boss" or won):
        state["history"].append(receipt)
        state["choices"] = frontier.announce(state, content)
        state["stock"] = rewards.shop_stock(state, content)
    state["last_result"] = receipt
    state["active"] = None
    return receipt


def settle_encounter(
    state: dict, content: dict, encounter_id: str, result_id: str, outcome: Outcome,
) -> dict:
    """Apply one authoritative terminal result. Technical failures leave the lock intact."""
    _check_version(state, content)
    if (type(encounter_id) is not str or type(result_id) is not str or not result_id
            or outcome not in ("win", "loss", "draw", "surrender")):
        raise CampaignError("A verified terminal result is required.")
    previous = state["settled"].get(encounter_id)
    if previous is not None:
        if previous["result_id"] != result_id or previous["receipt"]["outcome"] != outcome:
            raise CampaignError("This encounter already has a different result.")
        return deepcopy(previous["receipt"])
    lock = state["active"]
    if (not lock or lock["id"] != encounter_id or lock["step"] != state["step"]
            or lock.get("starter", state["starter"]) != state["starter"]):
        raise CampaignError("The result does not belong to this encounter.")
    if any(row["result_id"] == result_id for row in state["settled"].values()):
        raise CampaignError("This result already settled another encounter.")
    # A malformed catalog or interrupted reward construction cannot leave a half-applied result.
    updated = deepcopy(state)
    receipt = _settle(updated, content, updated["active"], outcome)
    # Only the latest non-progress result needs a retry receipt. Older practice or failed
    # attempts have no active lock and cannot acquire rewards, even after a long chapter.
    retained = {item["id"] for item in updated["history"]}
    updated["settled"] = {k: v for k, v in updated["settled"].items() if k in retained}
    updated["settled"][encounter_id] = {"result_id": result_id, "receipt": receipt}
    state.update(updated)
    return deepcopy(receipt)


def view(state: dict, content: dict) -> dict:
    """Allow-list presentation fields. The locked decks, seeds and result identities stay private."""
    _check_version(state, content)
    public = {key: state[key] for key in (
        "content_version", "starter", "step", "gold", "focus", "towns", "collection", "loadouts", "selected", "choices",
        "packs", "pending", "claimed", "history", "last_result", "complete", "assisted", "secured",
    )}
    active = None
    if lock := state["active"]:
        active = {key: lock[key] for key in (
            "kind", "title", "town", "enemy", "environment", "doctrines", "assisted", "reward",
        )}
        active["id"] = lock["choice_id"]
    offers = alliance_choices(state, content)
    bridges = dict(state.get("bridges", {}))
    for target in offers:
        _, _, bridges[target] = _recruitment(state, content, target)
    public.update(
        phase=frontier.phase(state), boss=frontier.boss(state, content), practice=frontier.practice(state, content),
        shop=rewards.available_stock(state, content), active=active,
        origin=state.get("origin", state["starter"]), recruits=state.get("recruits", []),
        mentor=state.get("mentor"), mentor_choices=mentor_choices(state, content),
        alliance_choices=offers, bridges=bridges,
    )
    return deepcopy(public)
