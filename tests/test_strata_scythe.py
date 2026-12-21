"""Unit, compiler-exactness, fail-closed, and ruling tests for Strata Scythe."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.entity_models import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.strata_scythe_choices import StrataScytheImprintChoiceHandler
from quorune.semantic_runtime.strata_scythe_runtime import (
    STRATA_SCYTHE_IMPRINT_ANNOTATION,
    STRATA_SCYTHE_IMPRINT_CAPABILITY,
    STRATA_SCYTHE_IMPRINT_OP,
    STRATA_SCYTHE_IMPRINT_TEMPLATE_ID,
    STRATA_SCYTHE_NAME,
    STRATA_SCYTHE_PUMP_CAPABILITY,
    STRATA_SCYTHE_PUMP_TEMPLATE_ID,
    StrataScytheImprintIntent,
    bind_strata_scythe_effect,
    execute_strata_scythe_intent,
    strata_scythe_equipped_bonus,
    strata_scythe_imprinted_name,
    strata_scythe_matching_land_count,
)
from common import resolve_pinned_card_db

STRATA_SCYTHE_ORACLE_ID = "a500b724-bf28-47a3-b434-6efdebbcc04c"

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "strata_scythe.json"
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        entry["dependencies"] = [dep for dep in entry.get("dependencies", ()) if dep not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


_TEST_TYPE_LINES: dict[str, str] = {}


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    zone: str,
    type_line: str,
    *,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    logical_id: str | None = None,
    phased_out: bool = False,
    attached_to: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        zone_change_counter=1,
        phased_out=phased_out,
        attached_to=attached_to,
    )
    _TEST_TYPE_LINES[object_id] = type_line
    return card


class _FakeQuery:
    def __init__(self, cards: dict[str, CardInstance], active_seats: tuple[str, ...]):
        self._cards = cards
        self.active_seats = active_seats

    def _row(self, card: CardInstance):
        type_line = _TEST_TYPE_LINES.get(card.object_id, "")
        front = type_line.split("—", 1)[0].split("-", 1)[0]
        types = tuple(tok.casefold() for tok in front.split() if tok)
        return SimpleNamespace(
            object_id=card.object_id,
            ref=card.ref,
            owner=card.owner,
            controller=card.controller,
            zone=card.zone,
            logical_object_id=card.logical_object_id,
            types=types,
            phased_out=card.phased_out,
        )

    def objects(self, zones=()):
        zone_set = set(zones)
        return [
            self._row(card)
            for card in self._cards.values()
            if not zone_set or card.zone in zone_set
        ]

    def object(self, ref: str, zones=()):
        zone_set = set(zones)
        for card in self._cards.values():
            if card.ref == ref and (not zone_set or card.zone in zone_set):
                return self._row(card)
        return None


class _FakeState:
    def __init__(self, cards: dict[str, CardInstance], players: dict[str, object]):
        self.cards = cards
        self.players = players


class _FakePlayer:
    def __init__(self, library: list[str], exile: list[str]):
        self.library = library
        self.exile = exile
        self.battlefield: list[str] = []


class _FakeSink:
    def __init__(self, cards: dict[str, CardInstance], players: dict[str, _FakePlayer]):
        self.state = _FakeState(cards, players)
        self.shuffles: list[tuple[str, str]] = []
        self.moves: list[tuple[str, str]] = []

    def _resolve_object(self, _actor: str, ref: str, zones=None):
        zone_set = set(zones) if zones is not None else None
        for card in self.state.cards.values():
            if card.ref == ref and (zone_set is None or card.zone in zone_set):
                return card
        return None

    def _effective_card_data(self, card: CardInstance):
        return {
            "name": card.printed_name,
            "type_line": _TEST_TYPE_LINES.get(card.object_id, ""),
        }

    def _type_parts(self, type_line: str):
        front = type_line.split("—", 1)[0].split("-", 1)[0]
        return [tok for tok in front.split() if tok], [], []


class StrataScytheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.promoted_registry = _registry_with_fragment_caps(cls.base_registry)

    def test_compile_oracle_card_exact_and_fail_closed(self) -> None:
        card = self.db.lookup(STRATA_SCYTHE_NAME)
        self.assertIsNotNone(card)
        self.assertEqual(card.oracle_id, STRATA_SCYTHE_ORACLE_ID)

        # With fragment capabilities trusted: exact, zero residuals, Equip {3} sibling exact.
        ir = compile_oracle_card(
            card,
            capability_registry=self.promoted_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual(ir.status, "exact", f"Expected exact IR, got {ir.to_dict()}")
        self.assertEqual(len(ir.faces), 1)
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.nodes[0].template_id, STRATA_SCYTHE_IMPRINT_TEMPLATE_ID)
        self.assertEqual(face.nodes[0].effects[0]["op"], STRATA_SCYTHE_IMPRINT_OP)
        self.assertEqual(face.nodes[1].template_id, STRATA_SCYTHE_PUMP_TEMPLATE_ID)
        self.assertEqual(face.nodes[2].text, "Equip {3}")
        self.assertTrue(face.nodes[2].exact)
        self.assertEqual(face.nodes[2].residual_ids, ())

        # Without fragment capabilities: fails closed.
        missing_reg = _registry_without(
            self.promoted_registry,
            STRATA_SCYTHE_IMPRINT_CAPABILITY,
            STRATA_SCYTHE_PUMP_CAPABILITY,
        )
        ir_missing = compile_oracle_card(
            card,
            capability_registry=missing_reg,
            capability_profile=PROFILE,
        )
        self.assertNotEqual(ir_missing.status, "exact")

    def test_strata_scythe_choice_handler_registered_in_defaults(self) -> None:
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(STRATA_SCYTHE_IMPRINT_OP)
        self.assertIsInstance(handler, StrataScytheImprintChoiceHandler)

    def test_imprint_etb_search_exile_shuffle_and_fail_to_find(self) -> None:
        scythe = _make_card(
            "o1", "c1", STRATA_SCYTHE_NAME, "p1", "battlefield", "Artifact — Equipment",
            oracle_id=STRATA_SCYTHE_ORACLE_ID,
        )
        plains_lib = _make_card("o2", "c2", "Plains", "p1", "library", "Basic Land — Plains")
        forest_lib = _make_card("o3", "c3", "Forest", "p1", "library", "Basic Land — Forest")
        nonland_lib = _make_card("o4", "c4", "Swords to Plowshares", "p1", "library", "Instant")
        opp_land_lib = _make_card("o5", "c5", "Swamp", "p2", "library", "Basic Land — Swamp")
        cards = {c.object_id: c for c in (scythe, plains_lib, forest_lib, nonland_lib, opp_land_lib)}
        players = {
            "p1": _FakePlayer(["o2", "o3", "o4"], []),
            "p2": _FakePlayer(["o5"], []),
        }
        query = _FakeQuery(cards, ("p1", "p2"))
        sink = _FakeSink(cards, players)
        item = SimpleNamespace(
            controller="p1",
            ref="stk1",
            source_object_id="o1",
            source_logical_object_id=scythe.logical_object_id,
            context={},
        )
        effect = bind_strata_scythe_effect(
            sink, item, {"op": STRATA_SCYTHE_IMPRINT_OP, "strata_scythe_version": 1}
        )
        self.assertIsNotNone(effect)
        handler = StrataScytheImprintChoiceHandler()
        prep = handler.prepare(effect, SimpleNamespace(actor="p1", query=query))
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("c2", "c3"))
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.visibility, "actor_private")

        cont = SimpleNamespace(effect=prep.continuation_effect)

        # Fail to find still yields shuffle intent with target_card_ref=None.
        ftf = handler.complete(cont, {"cards": []}, query)
        self.assertEqual(len(ftf.intents), 1)
        self.assertIsNone(ftf.intents[0].target_card_ref)

        # Selecting Plains yields exile+link+shuffle intent.
        done = handler.complete(cont, {"cards": ["c2"]}, query)
        self.assertEqual(len(done.intents), 1)
        intent = done.intents[0]
        self.assertIsInstance(intent, StrataScytheImprintIntent)
        self.assertEqual(intent.target_card_ref, "c2")

        from unittest.mock import patch
        from quorune.zone_transitions import ZoneTransitionOwner

        def _fake_move(self_owner, moves, **kwargs):
            for oid, dest in moves:
                sink.moves.append((oid, dest))
                sink.state.cards[oid].zone = dest

        def _fake_shuffle(self_owner, player, **kwargs):
            sink.shuffles.append((player, kwargs.get("reason", "")))

        with (
            patch.object(ZoneTransitionOwner, "move_cards_simultaneously", _fake_move),
            patch.object(ZoneTransitionOwner, "shuffle_library", _fake_shuffle),
        ):
            actor, result = execute_strata_scythe_intent(sink, intent)
            self.assertEqual(actor, "p1")
            self.assertEqual(result["exiled_ref"], "c2")
            self.assertEqual(result["exiled_name"], "Plains")
            self.assertTrue(result["shuffled"])
            self.assertEqual(plains_lib.zone, "exile")
            self.assertIn(STRATA_SCYTHE_IMPRINT_ANNOTATION, scythe.annotations)
            self.assertEqual(len(sink.shuffles), 1)
            self.assertEqual(sink.shuffles[0][0], "p1")

            # Fail-to-find execution still shuffles.
            actor2, result2 = execute_strata_scythe_intent(sink, ftf.intents[0])
            self.assertEqual(actor2, "p1")
            self.assertIsNone(result2["exiled_ref"])
            self.assertTrue(result2["shuffled"])
            self.assertEqual(len(sink.shuffles), 2)

    def test_imprint_etb_rejects_nonland_and_foreign_card(self) -> None:
        scythe = _make_card(
            "o1", "c1", STRATA_SCYTHE_NAME, "p1", "battlefield", "Artifact — Equipment",
            oracle_id=STRATA_SCYTHE_ORACLE_ID,
        )
        plains_lib = _make_card("o2", "c2", "Plains", "p1", "library", "Basic Land — Plains")
        nonland_lib = _make_card("o4", "c4", "Swords to Plowshares", "p1", "library", "Instant")
        opp_land_lib = _make_card("o5", "c5", "Swamp", "p2", "library", "Basic Land — Swamp")
        cards = {c.object_id: c for c in (scythe, plains_lib, nonland_lib, opp_land_lib)}
        players = {"p1": _FakePlayer(["o2", "o4"], []), "p2": _FakePlayer(["o5"], [])}
        query = _FakeQuery(cards, ("p1", "p2"))
        sink = _FakeSink(cards, players)
        item = SimpleNamespace(
            controller="p1", ref="stk1", source_object_id="o1",
            source_logical_object_id=scythe.logical_object_id, context={},
        )
        effect = bind_strata_scythe_effect(
            sink, item, {"op": STRATA_SCYTHE_IMPRINT_OP, "strata_scythe_version": 1}
        )
        handler = StrataScytheImprintChoiceHandler()
        prep = handler.prepare(effect, SimpleNamespace(actor="p1", query=query))
        cont = SimpleNamespace(effect=prep.continuation_effect)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"cards": ["c4"]}, query)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"cards": ["c5"]}, query)

    def test_imprint_etb_source_left_battlefield_still_shuffles(self) -> None:
        from unittest.mock import patch
        from quorune.zone_transitions import ZoneTransitionOwner

        scythe = _make_card(
            "o1", "c1", STRATA_SCYTHE_NAME, "p1", "graveyard", "Artifact — Equipment",
            oracle_id=STRATA_SCYTHE_ORACLE_ID,
        )
        plains_lib = _make_card("o2", "c2", "Plains", "p1", "library", "Basic Land — Plains")
        cards = {c.object_id: c for c in (scythe, plains_lib)}
        players = {"p1": _FakePlayer(["o2"], [])}
        sink = _FakeSink(cards, players)
        intent = StrataScytheImprintIntent(
            actor="p1",
            stack_ref="stk1",
            source_object_id="o1",
            source_logical_object_id=scythe.logical_object_id,
            source_ref="c1",
            target_card_ref="c2",
            expected_logical_object_id=plains_lib.logical_object_id,
            reason="Strata Scythe — Imprint",
        )

        def _fake_move(self_owner, moves, **kwargs):
            for oid, dest in moves:
                sink.state.cards[oid].zone = dest

        def _fake_shuffle(self_owner, player, **kwargs):
            sink.shuffles.append((player, kwargs.get("reason", "")))

        with (
            patch.object(ZoneTransitionOwner, "move_cards_simultaneously", _fake_move),
            patch.object(ZoneTransitionOwner, "shuffle_library", _fake_shuffle),
        ):
            _actor, result = execute_strata_scythe_intent(sink, intent)
            self.assertEqual(result["exiled_ref"], "c2")
            self.assertEqual(plains_lib.zone, "exile")
            self.assertTrue(result["shuffled"])
            self.assertEqual(len(sink.shuffles), 1)
            self.assertNotIn(STRATA_SCYTHE_IMPRINT_ANNOTATION, scythe.annotations)

    def test_equipped_bonus_counts_all_players_lands_multiplayer(self) -> None:
        creature = _make_card("cr1", "rcr1", "Silver Knight", "p1", "battlefield", "Creature — Human Knight")
        scythe = _make_card(
            "s1", "rs1", STRATA_SCYTHE_NAME, "p1", "battlefield", "Artifact — Equipment",
            oracle_id=STRATA_SCYTHE_ORACLE_ID, attached_to="cr1",
        )
        exiled_plains = _make_card("e1", "re1", "Plains", "p1", "exile", "Basic Land — Plains")
        scythe.annotations[STRATA_SCYTHE_IMPRINT_ANNOTATION] = {
            "source_object_id": "s1",
            "source_logical_object_id": scythe.logical_object_id,
            "exiled_object_id": "e1",
            "exiled_logical_object_id": exiled_plains.logical_object_id,
            "exiled_ref": "re1",
            "exiled_name": "Plains",
            "stack_ref": "stk1",
        }
        p1_plains = _make_card("l1", "rl1", "Plains", "p1", "battlefield", "Basic Land — Plains")
        p1_island = _make_card("l2", "rl2", "Island", "p1", "battlefield", "Basic Land — Island")
        p2_plains_a = _make_card("l3", "rl3", "Plains", "p2", "battlefield", "Basic Land — Plains")
        p2_plains_b = _make_card("l4", "rl4", "Plains", "p2", "battlefield", "Basic Land — Plains")
        p3_plains = _make_card("l5", "rl5", "Plains", "p3", "battlefield", "Basic Land — Plains")
        p3_phased = _make_card(
            "l6", "rl6", "Plains", "p3", "battlefield", "Basic Land — Plains", phased_out=True
        )
        p3_forest = _make_card("l7", "rl7", "Forest", "p3", "battlefield", "Basic Land — Forest")
        cards = {
            c.object_id: c
            for c in (
                creature, scythe, exiled_plains,
                p1_plains, p1_island, p2_plains_a, p2_plains_b, p3_plains, p3_phased, p3_forest,
            )
        }
        sink = _FakeSink(cards, {"p1": _FakePlayer([], ["e1"]), "p2": _FakePlayer([], []), "p3": _FakePlayer([], [])})

        self.assertEqual(strata_scythe_imprinted_name(sink, scythe), "Plains")
        self.assertEqual(strata_scythe_matching_land_count(sink, scythe), 4)
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (4, 4))

        # New Plains entering under opponent P3 immediately increases bonus to +5/+5.
        cards["l8"] = _make_card("l8", "rl8", "Plains", "p3", "battlefield", "Basic Land — Plains")
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (5, 5))

        # Unattached Strata Scythe grants (0, 0).
        scythe.attached_to = None
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (0, 0))

    def test_equipped_bonus_updates_on_exile_departure_and_flicker(self) -> None:
        creature = _make_card("cr1", "rcr1", "Silver Knight", "p1", "battlefield", "Creature — Human Knight")
        scythe = _make_card(
            "s1", "rs1", STRATA_SCYTHE_NAME, "p1", "battlefield", "Artifact — Equipment",
            oracle_id=STRATA_SCYTHE_ORACLE_ID, attached_to="cr1",
        )
        exiled_plains = _make_card("e1", "re1", "Plains", "p1", "exile", "Basic Land — Plains")
        scythe.annotations[STRATA_SCYTHE_IMPRINT_ANNOTATION] = {
            "source_object_id": "s1",
            "source_logical_object_id": scythe.logical_object_id,
            "exiled_object_id": "e1",
            "exiled_logical_object_id": exiled_plains.logical_object_id,
            "exiled_ref": "re1",
            "exiled_name": "Plains",
            "stack_ref": "stk1",
        }
        p1_plains = _make_card("l1", "rl1", "Plains", "p1", "battlefield", "Basic Land — Plains")
        cards = {c.object_id: c for c in (creature, scythe, exiled_plains, p1_plains)}
        sink = _FakeSink(cards, {"p1": _FakePlayer([], ["e1"])})

        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (1, 1))

        # Exiled card leaves exile -> bonus drops to (0, 0).
        exiled_plains.zone = "hand"
        self.assertIsNone(strata_scythe_imprinted_name(sink, scythe))
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (0, 0))

        # Restored to exile, then Strata Scythe flickers (new object/logical id) -> link broken.
        exiled_plains.zone = "exile"
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (1, 1))
        scythe.object_id = "s2"
        scythe.zone_change_counter = 2
        self.assertIsNone(strata_scythe_imprinted_name(sink, scythe))
        self.assertEqual(strata_scythe_equipped_bonus(sink, scythe), (0, 0))

    def test_runtime_uses_entity_models_not_model(self) -> None:
        src = Path("quorune/semantic_runtime/strata_scythe_runtime.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported_modules: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.append(node.module)
            elif isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
        self.assertIn("entity_models", imported_modules)
        self.assertNotIn("model", imported_modules)
        self.assertNotIn("quorune.model", imported_modules)


if __name__ == "__main__":
    unittest.main()
