"""Stage B real CommanderEngine E2E tests for P2 Spoke ``p2-sb-57``
(``p2-b2-47`` Ashcloud Phoenix + ``p2-b2-48`` Everything Comes to Dust).

Covers:
1. Ashcloud Phoenix (``fb2d7c3d-b68f-410e-9a73-cfcbfe702ade``, ``{2}{R}{R}``)
   - Node 0: Flying (native ``printed-keyword-list-v1``).
   - Node 1: When this creature dies, return it to the battlefield face down
     under your control. (wired in ``p2_b2_47.json`` + ``p2_b2_47_runtime.py``).
   - Node 2: Morph ``{4}{R}{R}`` (native ``morph-fixed-mana-face-down-special-action-v1``).
   - Node 3: When this creature is turned face up, it deals 2 damage to each player.
2. Everything Comes to Dust (``39acc3d0-85fc-4814-93f2-e709c3b2c86b``, ``{7}{W}{W}{W}``)
   - Node 0: Convoke (native ``ordinary-convoke-payment-v1``).
   - Node 1: Exile all creatures except those that share a creature type with a
     creature that convoked this spell, all artifacts, and all enchantments.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.intents import ResolutionEffectSource
from quorune.semantic_runtime.p2_b2_47_runtime import (
    ASHCLOUD_PHOENIX_CAPABILITY,
    ASHCLOUD_PHOENIX_HANDLER_ID,
    ASHCLOUD_PHOENIX_NAME,
    ASHCLOUD_PHOENIX_OP,
    ASHCLOUD_PHOENIX_ORACLE_ID,
    ASHCLOUD_PHOENIX_RUNTIME_DEPS,
    ASHCLOUD_PHOENIX_TEMPLATE_ID,
    AshcloudPhoenixReturnFaceDownIntent,
    EVERYTHING_COMES_TO_DUST_CAPABILITY,
    EVERYTHING_COMES_TO_DUST_HANDLER_ID,
    EVERYTHING_COMES_TO_DUST_NAME,
    EVERYTHING_COMES_TO_DUST_OP,
    EVERYTHING_COMES_TO_DUST_ORACLE_ID,
    EVERYTHING_COMES_TO_DUST_RUNTIME_DEPS,
    EVERYTHING_COMES_TO_DUST_TEMPLATE_ID,
    EverythingComesToDustIntent,
    P2_B2_47_CAPABILITIES,
    P2_B2_47_OPS,
    bind_p2_b2_47_effect,
    execute_p2_b2_47_intent,
)
from quorune.zone_object_state import turn_card_face_up

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_57.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_47.json"

_ASHCLOUD_ORACLE_HASH = "e86de88f21435ecb437e45ee31d57dea93d5c81ba2de80ce979cd9117094243e"
_DUST_ORACLE_HASH = "a66d9b4c428e2ed7035f73d0126fdf2a89757c435094a70740594790f8b61b3e"


def _cloned_registry_with_sb57_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "permanent.exile.effect")
    for cap_id, deps in (
        (ASHCLOUD_PHOENIX_CAPABILITY, list(ASHCLOUD_PHOENIX_RUNTIME_DEPS)),
        (EVERYTHING_COMES_TO_DUST_CAPABILITY, list(EVERYTHING_COMES_TO_DUST_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _make_engine(db: CardDatabase, *, seed: int = 5701) -> CommanderEngine:
    deck_a = DeckDefinition(
        "Deck A",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 40)],
        ["Isamaru, Hound of Konda"],
    )
    deck_b = DeckDefinition(
        "Deck B",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck_a, "B": deck_b, "C": deck_b, "D": deck_b}
    config = GameConfig(seed=seed)
    return CommanderEngine.create(db, decks, first_player="A", config=config)


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    object_id: str | None = None,
    logical_object_id: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    rec = db.lookup(name)
    ctrl = controller or owner
    oid = object_id or f"{owner}-{name.lower().replace(' ', '-')}-{len(engine.state.cards) + 1}"
    lid = logical_object_id or oid
    card = CardInstance(
        object_id=oid,
        logical_object_id=lid,
        oracle_id=rec.oracle_id,
        name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=tapped,
        zone_timestamp=engine._next_zone_timestamp(),
    )
    engine.state.cards[card.object_id] = card
    if zone in engine.state.players[owner].zones and zone != "battlefield":
        engine.state.players[owner].zones[zone].append(card.object_id)
    elif zone == "battlefield":
        engine.state.players[ctrl].zones["battlefield"].append(card.object_id)
    return card


def _push_resolving_stack_item(
    engine: CommanderEngine,
    *,
    kind: str,
    controller: str,
    card_object_id: str | None,
    source_object_id: str,
    source_logical_object_id: str,
    ref: str,
    context: dict | None = None,
) -> StackItem:
    ctx = {
        "currently_resolving": True,
        "source_object_id": source_object_id,
        "source_logical_object_id": source_logical_object_id,
        **(context or {}),
    }
    item = StackItem(
        ref=ref,
        kind=kind,
        controller=controller,
        card_object_id=card_object_id,
        source_object_id=source_object_id,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


class P2Sb57SpecAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_oracle_hashes_match_catalog_p2_sb_57(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {ASHCLOUD_PHOENIX_NAME, EVERYTHING_COMES_TO_DUST_NAME})

        phoenix = self.db.by_oracle_id(ASHCLOUD_PHOENIX_ORACLE_ID)
        dust = self.db.by_oracle_id(EVERYTHING_COMES_TO_DUST_ORACLE_ID)
        self.assertEqual(
            hashlib.sha256(phoenix.oracle_text.encode("utf-8")).hexdigest(),
            _ASHCLOUD_ORACLE_HASH,
        )
        self.assertEqual(
            hashlib.sha256(dust.oracle_text.encode("utf-8")).hexdigest(),
            _DUST_ORACLE_HASH,
        )

        # Verify compiled IR picks up both wire spec nodes cleanly
        compiled_phoenix = compile_oracle_card(phoenix)
        p_node1 = compiled_phoenix.faces[0].nodes[1]
        self.assertEqual(p_node1.template_id, ASHCLOUD_PHOENIX_TEMPLATE_ID)
        self.assertTrue(p_node1.lowerable)
        self.assertEqual(p_node1.effects[0]["op"], ASHCLOUD_PHOENIX_OP)

        compiled_dust = compile_oracle_card(dust)
        d_node1 = compiled_dust.faces[0].nodes[1]
        self.assertEqual(d_node1.template_id, EVERYTHING_COMES_TO_DUST_TEMPLATE_ID)
        self.assertTrue(d_node1.lowerable)
        self.assertEqual(d_node1.effects[0]["op"], EVERYTHING_COMES_TO_DUST_OP)

    def test_handlers_registered_in_default_registry_p2_sb_57(self) -> None:
        reg = default_semantic_handler_registry()
        for op, handler_id in (
            (ASHCLOUD_PHOENIX_OP, ASHCLOUD_PHOENIX_HANDLER_ID),
            (EVERYTHING_COMES_TO_DUST_OP, EVERYTHING_COMES_TO_DUST_HANDLER_ID),
        ):
            desc = reg.describe(op)
            self.assertIsNotNone(desc)
            self.assertEqual(desc["handler_id"], handler_id)

    def test_cap_fragment_validates_against_rule_index_p2_sb_57(self) -> None:
        if not _FRAGMENT_PATH.exists():
            raise unittest.SkipTest("gitignored local/cap-fragments/p2_sb_57.json not present on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_idx = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_idx["rules"]}
        cap_ids = [c["id"] for c in frag["capabilities"]]
        self.assertEqual(set(cap_ids), set(P2_B2_47_CAPABILITIES))
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            self.assertTrue(cap["dependencies"])
            for rule in cap["official_rules"]:
                self.assertIn(rule, valid_rules, f"Unknown CR rule {rule} in {cap['id']}")

    def test_fail_closed_when_capabilities_not_trusted_p2_sb_57(self) -> None:
        default_reg = load_default_capability_registry()
        for cap_id in P2_B2_47_CAPABILITIES:
            row = default_reg.capability(cap_id)
            self.assertTrue(row is None or row.get("status") != "trusted")
        trusted_reg = _cloned_registry_with_sb57_trusted()
        for cap_id in P2_B2_47_CAPABILITIES:
            row = trusted_reg.capability(cap_id)
            self.assertIsNotNone(row)
            self.assertEqual(row.get("status"), "trusted")


class P2Sb57AshcloudPhoenixEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ashcloud_phoenix_returns_face_down_publicly_known_p2_sb_57(self) -> None:
        engine = _make_engine(self.db, seed=5710)
        phoenix = _spawn_card(engine, self.db, ASHCLOUD_PHOENIX_NAME, owner="A", zone="graveyard")
        item = _push_resolving_stack_item(
            engine,
            kind="triggered_ability",
            controller="A",
            card_object_id=None,
            source_object_id=phoenix.object_id,
            source_logical_object_id=phoenix.logical_object_id,
            ref="stk-phoenix-dies-1",
        )
        bound = bind_p2_b2_47_effect(
            engine,
            item,
            {"op": ASHCLOUD_PHOENIX_OP, "p2_b2_47_version": 1},
        )
        self.assertIsNotNone(bound)
        src = ResolutionEffectSource(
            object_id=phoenix.object_id,
            logical_object_id=phoenix.logical_object_id,
            stack_ref=item.ref,
        )
        self.assertEqual(src.object_id, phoenix.object_id)
        self.assertEqual(src.logical_object_id, phoenix.logical_object_id)

        intent = AshcloudPhoenixReturnFaceDownIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=phoenix.object_id,
            source_logical_object_id=phoenix.logical_object_id,
            reason="Ashcloud Phoenix dies trigger",
        )
        actor, moved_ref = execute_p2_b2_47_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertIsNotNone(moved_ref)

        returned = engine.state.cards[phoenix.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertTrue(returned.face_down)
        # Ruling 2014-09-20: each player knows which face-down creature it is
        self.assertEqual(sorted(returned.known_to), sorted(engine.state.players.keys()))

        # Turning face up restores characteristics without changing incarnation
        old_lid = returned.logical_object_id
        turn_card_face_up(
            returned,
            viewers=tuple(sorted(engine.state.players.keys())),
            timestamp=engine._next_zone_timestamp(),
        )
        self.assertFalse(returned.face_down)
        self.assertEqual(returned.logical_object_id, old_lid)

    def test_ashcloud_phoenix_leaves_graveyard_does_not_return_p2_sb_57(self) -> None:
        """Scryfall ruling 2014-09-20: if it leaves graveyard before resolution, no return."""
        engine = _make_engine(self.db, seed=5711)
        phoenix = _spawn_card(engine, self.db, ASHCLOUD_PHOENIX_NAME, owner="A", zone="exile")
        item = _push_resolving_stack_item(
            engine,
            kind="triggered_ability",
            controller="A",
            card_object_id=None,
            source_object_id=phoenix.object_id,
            source_logical_object_id=phoenix.logical_object_id,
            ref="stk-phoenix-dies-2",
        )
        intent = AshcloudPhoenixReturnFaceDownIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=phoenix.object_id,
            source_logical_object_id=phoenix.logical_object_id,
            reason="Ashcloud Phoenix dies trigger",
        )
        _, result = execute_p2_b2_47_intent(engine, intent)
        self.assertIsNone(result)
        self.assertEqual(engine.state.cards[phoenix.object_id].zone, "exile")


class P2Sb57EverythingComesToDustEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_exiles_non_convoker_creatures_plus_all_artifacts_and_enchantments_p2_sb_57(self) -> None:
        engine = _make_engine(self.db, seed=5720)
        # Convoker: a Human creature (Grizzly Bears is a Bear; pick a Phoenix / Bear / etc.)
        convoker = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield", tapped=True)
        other_bear = _spawn_card(engine, self.db, "Runeclaw Bear", owner="B", zone="battlefield")
        phoenix = _spawn_card(engine, self.db, ASHCLOUD_PHOENIX_NAME, owner="B", zone="battlefield")
        artifact = _spawn_card(engine, self.db, "Sol Ring", owner="B", zone="battlefield")
        enchantment = _spawn_card(engine, self.db, "Pacifism", owner="B", zone="battlefield")
        dust = _spawn_card(engine, self.db, EVERYTHING_COMES_TO_DUST_NAME, owner="A", zone="stack")

        item = _push_resolving_stack_item(
            engine,
            kind="spell",
            controller="A",
            card_object_id=dust.object_id,
            source_object_id=dust.object_id,
            source_logical_object_id=dust.logical_object_id,
            ref="stk-dust-1",
            context={
                "actual_convoked_creature_receipt": {
                    "schema_version": 1,
                    "rows": [
                        {
                            "object_id": convoker.object_id,
                            "logical_object_id": convoker.logical_object_id,
                            "ref": convoker.ref,
                            "controller": "A",
                        }
                    ],
                }
            },
        )
        bound = bind_p2_b2_47_effect(
            engine,
            item,
            {"op": EVERYTHING_COMES_TO_DUST_OP, "p2_b2_47_version": 1},
        )
        self.assertIsNotNone(bound)

        intent = EverythingComesToDustIntent(
            actor="A",
            stack_ref=item.ref,
            reason="Everything Comes to Dust resolution",
        )
        actor, result = execute_p2_b2_47_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertIn("bear", result["convoker_creature_types"])

        # Bears survive because convoker is a Bear
        self.assertEqual(engine.state.cards[convoker.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[other_bear.object_id].zone, "battlefield")
        # Non-Bear creature, artifact, and enchantment are exiled
        self.assertEqual(engine.state.cards[phoenix.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[artifact.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[enchantment.object_id].zone, "exile")

    def test_no_convoker_exiles_all_creatures_and_replay_hash_deterministic_p2_sb_57(self) -> None:
        engine = _make_engine(self.db, seed=5721)
        _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        _spawn_card(engine, self.db, "Sol Ring", owner="B", zone="battlefield")
        dust = _spawn_card(engine, self.db, EVERYTHING_COMES_TO_DUST_NAME, owner="A", zone="stack")
        item = _push_resolving_stack_item(
            engine,
            kind="spell",
            controller="A",
            card_object_id=dust.object_id,
            source_object_id=dust.object_id,
            source_logical_object_id=dust.logical_object_id,
            ref="stk-dust-2",
        )
        snap = copy.deepcopy(engine.state)
        intent = EverythingComesToDustIntent(
            actor="A",
            stack_ref=item.ref,
            reason="Everything Comes to Dust resolution",
        )
        execute_p2_b2_47_intent(engine, intent)
        hash_a = authoritative_state_hash(engine.state)
        for c in engine.state.cards.values():
            if c.name in {"Grizzly Bears", "Sol Ring"}:
                self.assertEqual(c.zone, "exile")

        # Restore snapshot and rebind CapabilityManager per Golden API Cheat Sheet v3
        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_p2_b2_47_intent(engine, intent)
        hash_b = authoritative_state_hash(engine.state)
        self.assertEqual(hash_a, hash_b)


if __name__ == "__main__":
    unittest.main()
