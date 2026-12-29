"""Authored Commander chapter. The ordinary Commander engine owns all card rules."""
from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
import json
from pathlib import Path

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.deck_copy_limits import compiled_deck_copy_limit
from quorune.deck import CommanderDeckConstraints, DeckDefinition, DeckEntry, DeckLoader

from .deck_readiness import assess_deck, programs_ready

DATA = Path(__file__).with_name("campaign_data")
ROLES = {"land", "ramp", "draw", "interaction", "reset", "protection", "threat", "commander"}
TIERS = {"base", "utility", "specialist", "signature"}


def _card(card_db, name, descriptor):
    oid, role, tier = descriptor
    card = card_db.by_oracle_id(oid)
    if card.name != name or card.oracle_id != oid or tier not in TIERS or role not in ROLES:
        raise ValueError(f"Campaign catalog mismatch for {name}")
    types, _, supertypes = type_parts(card.type_line.partition(" // ")[0])
    basic = "basic" in supertypes and "land" in types
    if basic and tier != "base":
        raise ValueError(f"Basic lands cannot be rewards ({name})")
    copies = compiled_deck_copy_limit(card)
    limit = None if basic else copies.maximum if copies is not None else 1
    focus = [key for key, group in (
        ("creatures", {"creature"}), ("spells", {"instant", "sorcery", "enchantment"}),
        ("artifacts", {"artifact"}),
    ) if types.intersection(group)]
    face = PrintedCardFace.from_view(card.presentation_face(0))
    return dict(id=oid, name=name, colors=sorted(CommanderDeckConstraints.required_colors(card)),
                role=role, tier=tier, focus=focus, basic=basic, limit=limit, mv=card.mana_value,
                mana_cost=face.mana_cost, type_line=face.type_line, text=face.rules,
                power=face.power, toughness=face.toughness)


def _library(row, ids):
    names = row["library"]
    if len(names) != len(set(names)) or set(names).intersection(row["lands"]):
        raise ValueError(f"Duplicate slot in {row['name']}")
    cards = {ids[k]: v for k, v in row["lands"].items()}
    cards.update({ids[name]: 1 for name in names})
    return {"name": row["name"], "commander": ids[row["commander"]], "cards": cards}


def check_deck(content: dict, deck: dict) -> None:
    """Check chapter structure and per-card restrictions without consulting player ownership."""
    if type(deck) is not dict or set(deck) != {"name", "commander", "cards"}:
        raise ValueError("Submit a named campaign deck with a commander and library.")
    if (type(deck["name"]) is not str or not deck["name"].strip() or len(deck["name"]) > 100
            or not deck["name"].isprintable()):
        raise ValueError("Give this deck a short, printable name.")
    catalog_cards = content["cards"]
    commander = deck["commander"]
    counts = deck["cards"]
    if (not isinstance(commander, str) or commander not in catalog_cards
            or type(counts) is not dict or not 1 <= len(counts) <= 99
            or commander in counts or any(type(n) is not int or n <= 0 for n in counts.values())
            or sum(counts.values()) != 99):
        raise ValueError("Choose a commander and exactly 99 library cards.")
    colors = set(catalog_cards[commander]["colors"])
    for oid, count in counts.items():
        card = catalog_cards.get(oid)
        if not card or not colors.issuperset(card["colors"]):
            raise ValueError("Choose campaign cards within the commander's identity.")
        if card["limit"] is not None and count > card["limit"]:
            raise ValueError(f"Too many copies of {card['name']}.")


def _packages(row, ids, deck, towns):
    packages = {}
    reserved = set()
    for town, pair in row["packages"].items():
        outgoing, incoming = ([ids[name] for name in side] for side in pair)
        touched = set(outgoing + incoming)
        if (town not in towns or len(outgoing) != 3 or len(incoming) != 3 or len(touched) != 6
                or touched.intersection(reserved)
                or any(deck["cards"].get(oid) != 1 for oid in outgoing)
                or any(oid in deck["cards"] or oid == deck["commander"] for oid in incoming)):
            raise ValueError(f"Invalid {town} substitution in {row['name']}")
        packages[town] = {"out": outgoing, "in": incoming}
        reserved.update(touched)
    return packages


def _edition(card_db, chapter, profiles):
    """Resolve the authored Oracle IDs for a single immutable content edition."""
    raw = json.loads((DATA / chapter).read_text(encoding="utf-8"))
    authored = json.loads((DATA / profiles).read_text(encoding="utf-8"))
    ids = {name: row[0] for name, row in authored.items()}
    if len(set(ids.values())) != len(ids):
        raise ValueError("Duplicate Oracle identity in campaign data")
    with card_db.pinned_reads():
        cards = {ids[name]: _card(card_db, name, row) for name, row in authored.items()}
    rewards = [key for key, card in cards.items() if card["tier"] != "base"]
    content = {k: raw[k] for k in ("version", "chapter", "refuge", "rules")}
    content.update(cards=cards, rewards=rewards, basics=[k for k, v in cards.items() if v["basic"]],
                   towns={key: dict(id=key, **row) for key, row in raw["towns"].items()},
                   initial_starters=list(raw["starters"]), starters={}, allies={}, enemies={}, enemy_bases={})
    leaders = dict(raw["starters"])
    for key, offer in raw.get("allies", {}).items():
        if key not in leaders:
            leaders[key] = offer
    for key, row in leaders.items():
        deck = _library(row, ids)
        check_deck(content, deck)
        colors = set(cards[deck["commander"]]["colors"])
        reserves = [ids[name] for name in row["reserves"]]
        expected = 12 if key in raw["starters"] else 0
        if (len(reserves) != expected or len(set(reserves)) != expected
                or any(oid in deck["cards"] or oid == deck["commander"] or cards[oid]["basic"]
                       or not colors.issuperset(cards[oid]["colors"]) for oid in reserves)):
            raise ValueError(f"Invalid reserve for {key}")
        compatible = [oid for oid in rewards if colors.issuperset(cards[oid]["colors"])]
        content["starters"][key] = dict(
            id=key, name=row["name"], archetype=raw["archetypes"][key], plan=row["plan"],
            deck=deck, reserves=reserves, compatible=compatible, bracket=row.get("bracket"),
            signatures=[ids[n] for n in row.get("signatures", ())],
        )
    for key, offer in raw.get("allies", {}).items():
        origins = offer["origins"]
        if (len(origins) < 2 or len(set(origins)) != len(origins) or key in origins
                or not set(origins).issubset(raw["starters"])):
            raise ValueError(f"Invalid alliance origins for {key}")
        content["allies"][key] = dict(content["starters"][key], origins=origins)
    for key, row in raw["enemies"].items():
        deck = _library(row, ids)
        check_deck(content, deck)
        packages = _packages(row, ids, deck, content["towns"])
        content["enemy_bases"][key] = deck
        content["enemies"][key] = dict(id=key, name=row["name"], plan=row["plan"], commander=deck["commander"],
                                       environment=row["environment"], signature=[ids[n] for n in row["signature"]],
                                       counters=row["counters"], packages=packages)
    return content


def load_content(card_db: CardDatabase) -> dict:
    """A new chapter uses the latest lists. Locked encounters retain their original card pool."""
    current = _edition(card_db, "starter_decks.json", "starter_cards.json")
    previous = _edition(card_db, "ember_march.json", "cards.json")
    if current["version"] == previous["version"]:
        raise ValueError("Chapter editions must use distinct content versions")
    # Old deck slots, packs and enemies are never regenerated. New same-color
    # leaders are additive and draw future offers from the original reward pool.
    for key, record in current["cards"].items():
        previous["cards"].setdefault(key, record)
    for name in current["initial_starters"]:
        if name in previous["starters"]:
            continue
        kit = current["starters"][name]
        colors = set(current["cards"][kit["deck"]["commander"]]["colors"])
        compatible = [oid for oid in previous["rewards"] if colors.issuperset(previous["cards"][oid]["colors"])]
        previous["starters"][name] = dict(kit, compatible=compatible)
        previous["initial_starters"].append(name)
    current["previous"] = previous
    return current


def edition(content: dict, version: str | None) -> dict:
    if not version or version == content["version"]:
        return content
    if version == content.get("previous", {}).get("version"):
        return content["previous"]
    raise ValueError("The saved campaign edition is unavailable. Keep this save for recovery.")


def catalog(content: dict) -> dict:
    """Public scouting and collection data, detached from the server's canonical definitions."""
    return deepcopy({key: content[key] for key in (
        "version", "chapter", "refuge", "rules", "towns", "cards", "basics", "rewards",
        "initial_starters", "starters", "allies", "enemies",
    )})


def enemy_deck(content: dict, enemy_id: str, doctrines: Iterable[str] = ()) -> dict:
    """Apply whole substitutions independently of input order. No player state or randomness."""
    packages = content["enemies"][enemy_id]["packages"]
    selected = tuple(doctrines)
    if (len(set(selected)) != len(selected) or not set(selected).issubset(packages)
            or (enemy_id != "boss" and len(selected) > 1)):
        raise ValueError("Invalid doctrine set for this encounter")
    deck = deepcopy(content["enemy_bases"][enemy_id])
    for key, package in packages.items():
        if key in selected:
            for old, new in zip(package["out"], package["in"], strict=True):
                del deck["cards"][old]
                deck["cards"][new] = 1
    check_deck(content, deck)
    return deck


def deck_definition(content: dict, deck: dict) -> DeckDefinition:
    """Build an ordered, canonical submission from a locked collection loadout."""
    check_deck(content, deck)
    cards = content["cards"]
    commander = cards[deck["commander"]]["name"]
    # JSON object ordering must not influence starting slots across a save/reload.
    entries = [DeckEntry(cards[oid]["name"], count) for oid, count in sorted(deck["cards"].items())]
    entries.append(DeckEntry(commander, board="commander"))
    return DeckDefinition(deck["name"], entries, [commander])


def legal_deck(card_db: CardDatabase, content: dict, deck: dict) -> DeckDefinition:
    """Check Commander construction before the server's normal program review."""
    definition = deck_definition(content, deck)
    with card_db.pinned_reads():
        loader = DeckLoader(card_db)
        loader.resolve_names(definition)
        issues = loader.validate_commander_deck(definition)
        if issues:
            raise ValueError(" ".join(issues))
    return definition


def validate_deck(card_db: CardDatabase, content: dict, deck: dict) -> DeckDefinition:
    """Run both format and trusted-program checks when no room review follows."""
    with card_db.pinned_reads():
        definition = legal_deck(card_db, content, deck)
        if not programs_ready(assess_deck(card_db, definition)):
            raise ValueError("This deck is not ready for trusted Commander play.")
    return definition
