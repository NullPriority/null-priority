"""Stage B real CommanderEngine E2E tests for P2 spoke ``p2-sb-58``.

Covers two single-card bundles sharing predefined Junk tokens:
1. ``Veronica, Dissident Scribe`` (``p2-b2-49``, ``5bf01e86-d5f2-4639-9a07-f442fd1c3bb4``)
   - Menace (native ``combat.block.menace``).
   - Whenever Veronica attacks, you may discard a card. If you do, draw a card.
   - Whenever you discard one or more nonland cards for the first time each turn,
     create a Junk token. (Scryfall 2024-03-08 #29244-#29246).
2. ``Rose, Cutthroat Raider`` (``p2-b2-50``, ``5a721c27-3e02-4f60-995e-b29d678d93b3``)
   - First strike (native ``combat.damage.participation.strike_steps``).
   - Raid — At end of combat on your turn, if you attacked this turn, create a Junk
     token for each opponent you attacked. (Scryfall 2024-11-08 #28756, #28757).
   - Whenever you sacrifice a Junk, add {R}. (CR 605.1b; Scryfall 2024-03-08 #28753).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import GameConfig, StackItem
from quorune.permissions import CapabilityManager
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantics import SemanticRegistry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from quorune.semantic_choices.tokens_counters_14_choices import VeronicaAttackLootChoiceHandler
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.tokens_counters_veronica_rose_runtime import (
    P2_B2_49_CAPABILITIES,
    P2_B2_49_HANDLERS,
    P2_B2_49_INTENT_TYPES,
    P2_B2_49_OPS,
    ROSE_NAME,
    ROSE_ORACLE_ID,
    ROSE_ORACLE_TEXT_HASH,
    ROSE_RAID_HANDLER_ID,
    ROSE_RAID_OP,
    ROSE_RAID_TEMPLATE_ID,
    ROSE_SAC_HANDLER_ID,
    ROSE_SAC_OP,
    ROSE_SAC_TEMPLATE_ID,
    RoseRaidJunkIntent,
    RoseSacrificeJunkManaIntent,
    VERONICA_ATTACK_HANDLER_ID,
    VERONICA_ATTACK_OP,
    VERONICA_DISCARD_HANDLER_ID,
    VERONICA_DISCARD_OP,
    VERONICA_DISCARD_TEMPLATE_ID,
    VERONICA_NAME,
    VERONICA_ORACLE_ID,
    VERONICA_ORACLE_TEXT_HASH,
    VeronicaAttackLootIntent,
    VeronicaFirstNonlandDiscardIntent,
    bind_p2_b2_49_effect,
    enqueue_rose_raid_trigger,
    enqueue_rose_sacrifice_junk_trigger,
    enqueue_veronica_first_nonland_discard_trigger,
    execute_p2_b2_49_intent,
    is_junk_permanent,
    is_land_type_line,
    junk_token_characteristics,
    rose_attacked_opponent_seats,
    veronica_should_trigger_on_discard,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b2_49.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_58.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _make_fake_engine() -> CommanderEngine:
    """Build a minimal live CommanderEngine using the pinned card DB."""
    db_path = resolve_pinned_card_db()
    if not db_path.exists():
        raise unittest.SkipTest(f"Pinned card DB unavailable: {db_path}")
    db = CardDatabase(db_path)
    deck = DeckDefinition(
        "P2 SB58 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 40)],
        ["Isamaru, Hound of Konda"],
    )
    cfg = GameConfig(seed=58001)
    engine = CommanderEngine.create(
        db,
        {"A": deck, "B": deck},
        first_player="A",
        config=cfg,
        semantics=SemanticRegistry(),
    )
    return engine


def _attach_resolving_trigger(
    engine: CommanderEngine,
    *,
    ref: str,
    controller: str,
    source_object_id: str,
    source_logical_object_id: str,
    template_id: str,
    context_extra: dict | None = None,
) -> StackItem:
    ctx = {
        "currently_resolving": True,
        "template_id": template_id,
        "source_logical_object_id": source_logical_object_id,
    }
    if context_extra:
        ctx.update(context_extra)
    item = StackItem(
        stack_id=ref,
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=template_id,
        card_object_id=None,
        source_object_id=source_object_id,
        semantic_key=template_id,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


@dataclass(frozen=True)
class _FakeRow:
    ref: str
    controller: str
    zone: str = "hand"


class _FakeQuery:
    def __init__(self, rows: list[_FakeRow], active_seats: tuple[str, ...] = ("A", "B")) -> None:
        self._rows = rows
        self.active_seats = active_seats

    def objects(self, *, zones=(), controller=None):
        return [
            r
            for r in self._rows
            if (not zones or r.zone in zones) and (controller is None or r.controller == controller)
        ]


class P2Sb58Tests(unittest.TestCase):
    def test_spec_and_registry_wiring_p2_sb_58(self) -> None:
        handlers = load_p2_wire_spec_handlers(_SPEC_PATH.parent)
        handler_sources = {h.source for h in handlers}
        self.assertTrue(
            {
                "p2_wire_specs.p2_b2_49:p2-b2-49-veronica-dissident-scribe",
                "p2_wire_specs.p2_b2_49:p2-b2-50-rose-cutthroat-raider",
            }.issubset(handler_sources)
        )
        self.assertRegex(VERONICA_ORACLE_TEXT_HASH, _HEX64_RE)
        self.assertRegex(ROSE_ORACLE_TEXT_HASH, _HEX64_RE)

        runtime_reg = default_semantic_handler_registry()
        for h in P2_B2_49_HANDLERS:
            self.assertIn(h.operation, P2_B2_49_OPS)
            self.assertIsNotNone(runtime_reg.describe(h.operation))

        choice_reg = default_semantic_choice_registry()
        self.assertIsNotNone(choice_reg.describe(VERONICA_ATTACK_OP))

        for intent_cls in P2_B2_49_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_cap_fragment_validation_p2_sb_58(self) -> None:
        if not _FRAGMENT_PATH.exists():
            raise unittest.SkipTest("Local gitignored cap fragment absent (expected on Linux CI)")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["dependency_fail_closed_status"], "passed")
        self.assertEqual(len(frag["capabilities"]), 4)

        rules_doc = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rules_doc["rules"]}

        reg = load_default_capability_registry()
        seen_ids = set()
        for cap in frag["capabilities"]:
            seen_ids.add(cap["id"])
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, known_rules, f"Unknown CR rule {rule_id}")
            for dep in cap["dependencies"]:
                self.assertIsNotNone(reg.capability(dep), f"Unknown dependency {dep}")
        self.assertEqual(seen_ids, set(P2_B2_49_CAPABILITIES))

    def test_veronica_first_nonland_discard_rules_p2_sb_58(self) -> None:
        # Land-only discards do not trigger and do not consume the turn window.
        self.assertTrue(is_land_type_line("Basic Land — Mountain"))
        self.assertTrue(is_land_type_line("Artifact Land — Seat of the Synod"))
        self.assertFalse(is_land_type_line("Artifact Creature — Robot"))
        self.assertFalse(veronica_should_trigger_on_discard(["Basic Land — Mountain"], prior_nonland_discards_this_turn=0))
        # First nonland discard (single or multiple simultaneously) triggers once.
        self.assertTrue(veronica_should_trigger_on_discard(["Instant"], prior_nonland_discards_this_turn=0))
        self.assertTrue(
            veronica_should_trigger_on_discard(
                ["Basic Land — Plains", "Creature — Human"],
                prior_nonland_discards_this_turn=0,
            )
        )
        # Subsequent nonland discard in the same turn does not trigger again.
        self.assertFalse(veronica_should_trigger_on_discard(["Sorcery"], prior_nonland_discards_this_turn=1))

    def test_veronica_attack_optional_discard_draw_p2_sb_58(self) -> None:
        engine = _make_fake_engine()
        player = engine.state.players["A"]
        self.assertTrue(player.zones["hand"], "Opening hand must contain cards")
        chosen_ref = player.zones["hand"][0]
        hand_before = len(player.zones["hand"])
        gy_before = len(player.zones["graveyard"])
        lib_before = len(player.zones["library"])

        handler = VeronicaAttackLootChoiceHandler()
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            query=_FakeQuery([_FakeRow(ref=r, controller="A") for r in player.zones["hand"]]),
        )
        effect = {
            "controller": "A",
            "stack_ref": "stack-v-atk-1",
            "source_object_id": "obj-veronica",
            "source_logical_object_id": "log-veronica",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Opponent cannot respond.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                SimpleNamespace(selected_refs=(chosen_ref,)),
                prep.continuation_effect,
                SimpleNamespace(actor="B", query=ctx.query),
            )

        completion = handler.complete(
            SimpleNamespace(selected_refs=(chosen_ref,)),
            prep.continuation_effect,
            ctx,
        )
        (intent,) = completion.intents
        self.assertIsInstance(intent, VeronicaAttackLootIntent)

        _attach_resolving_trigger(
            engine,
            ref="stack-v-atk-1",
            controller="A",
            source_object_id="obj-veronica",
            source_logical_object_id="log-veronica",
            template_id="p2-b2-49-veronica-attacks-loot-v1",
        )
        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(result["discarded_ref"], chosen_ref)
        self.assertEqual(result["drew"], 1)
        self.assertNotIn(chosen_ref, player.zones["hand"])
        self.assertIn(chosen_ref, player.zones["graveyard"])
        self.assertEqual(len(player.zones["hand"]), hand_before)
        self.assertEqual(len(player.zones["graveyard"]), gy_before + 1)
        self.assertEqual(len(player.zones["library"]), lib_before - 1)

    def test_veronica_attack_decline_or_empty_hand_p2_sb_58(self) -> None:
        engine = _make_fake_engine()
        player = engine.state.players["A"]
        lib_before = len(player.zones["library"])
        handler = VeronicaAttackLootChoiceHandler()

        # Empty hand auto-continues with card_ref=None.
        empty_ctx = SimpleNamespace(actor="A", stack_controller="A", query=_FakeQuery([]))
        effect = {
            "controller": "A",
            "stack_ref": "stack-v-atk-2",
            "source_object_id": "obj-veronica",
            "source_logical_object_id": "log-veronica",
        }
        prep = handler.prepare(effect, empty_ctx)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        (intent,) = prep.preparation_intents
        self.assertIsNone(intent.card_ref)

        _attach_resolving_trigger(
            engine,
            ref="stack-v-atk-2",
            controller="A",
            source_object_id="obj-veronica",
            source_logical_object_id="log-veronica",
            template_id="p2-b2-49-veronica-attacks-loot-v1",
        )
        _, result = execute_p2_b2_49_intent(engine, intent)
        self.assertIsNone(result["discarded_ref"])
        self.assertEqual(result["drew"], 0)
        self.assertEqual(len(player.zones["library"]), lib_before)

    def test_veronica_creates_predefined_junk_token_p2_sb_58(self) -> None:
        engine = _make_fake_engine()
        source = SimpleNamespace(
            controller="A",
            object_id="obj-veronica-2",
            logical_object_id="log-veronica-2",
        )
        item = enqueue_veronica_first_nonland_discard_trigger(
            engine,
            source_card=source,
            discarded_type_lines=["Enchantment"],
            prior_nonland_discards_this_turn=0,
        )
        self.assertIsNotNone(item)
        self.assertIsNone(item.card_object_id)
        self.assertEqual(len(engine.state.pending_trigger_batches), 1)

        # Land-only does not enqueue.
        self.assertIsNone(
            enqueue_veronica_first_nonland_discard_trigger(
                engine,
                source_card=source,
                discarded_type_lines=["Basic Land — Mountain"],
                prior_nonland_discards_this_turn=0,
            )
        )

        # Resolve and verify predefined Junk token characteristics.
        item.context["currently_resolving"] = True
        engine.state.stack.append(item)
        intent = VeronicaFirstNonlandDiscardIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
            reason=VERONICA_NAME,
        )
        _, res = execute_creation_intent(engine, intent)
        self.assertEqual(len(res["created_tokens"]), 1)
        tok_ref = res["created_tokens"][0]
        tok = next(c for c in engine.state.cards.values() if c.ref == tok_ref)
        self.assertEqual(tok.zone, "battlefield")
        self.assertTrue(is_junk_permanent(engine._effective_card_data(tok)["type_line"]))
        self.assertEqual(junk_token_characteristics()["activated_ability_profile"], "tap_sac_impulse_one_v1")

    def test_rose_raid_dedupes_and_handles_departed_p2_sb_58(self) -> None:
        # 2 creatures attacking B + 1 creature attacking departed seat C => 2 Junk tokens.
        opps = rose_attacked_opponent_seats("A", ["B", "B", "C", "A"])
        self.assertEqual(opps, ("B", "C"))
        self.assertEqual(rose_attacked_opponent_seats("A", []), ())

    def test_rose_raid_creates_junk_tokens_per_opponent_p2_sb_58(self) -> None:
        engine = _make_fake_engine()
        source = SimpleNamespace(
            controller="A",
            object_id="obj-rose-1",
            logical_object_id="log-rose-1",
        )
        # Not controller's turn => no trigger.
        self.assertIsNone(
            enqueue_rose_raid_trigger(
                engine,
                source_card=source,
                attacked_defending_seats=["B"],
                is_controllers_turn=False,
            )
        )
        item = enqueue_rose_raid_trigger(
            engine,
            source_card=source,
            attacked_defending_seats=["B", "C", "B"],
            is_controllers_turn=True,
        )
        self.assertIsNotNone(item)
        self.assertIsNone(item.card_object_id)

        item.context["currently_resolving"] = True
        engine.state.stack.append(item)
        bound = bind_p2_b2_49_effect(
            engine,
            item,
            {"op": ROSE_RAID_OP, "p2_b2_50_version": 1, "controller": "$controller"},
        )
        self.assertEqual(bound["attacked_opponents"], ["B", "C"])

        intent = RoseRaidJunkIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
            attacked_opponent_count=len(bound["attacked_opponents"]),
            reason=ROSE_NAME,
        )
        _, res = execute_creation_intent(engine, intent)
        self.assertEqual(len(res["created_tokens"]), 2)
        for tref in res["created_tokens"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == tref)
            self.assertEqual(tok.zone, "battlefield")
            self.assertTrue(is_junk_permanent(engine._effective_card_data(tok)["type_line"]))

    def test_rose_sacrifice_junk_adds_red_via_stack_p2_sb_58(self) -> None:
        engine = _make_fake_engine()
        source = SimpleNamespace(
            controller="A",
            object_id="obj-rose-2",
            logical_object_id="log-rose-2",
        )
        # Non-Junk sacrifice does not trigger.
        self.assertIsNone(
            enqueue_rose_sacrifice_junk_trigger(
                engine,
                source_card=source,
                sacrificed_type_line="Token Artifact — Treasure",
                sacrificed_by="A",
            )
        )
        # Opponent sacrificing a Junk does not trigger your Rose.
        self.assertIsNone(
            enqueue_rose_sacrifice_junk_trigger(
                engine,
                source_card=source,
                sacrificed_type_line="Token Artifact — Junk",
                sacrificed_by="B",
            )
        )
        # Controller sacrificing a Junk (for any reason, Scryfall 2024-03-08 #28753) enqueues stack trigger (CR 605.1b).
        item = enqueue_rose_sacrifice_junk_trigger(
            engine,
            source_card=source,
            sacrificed_type_line="Token Artifact — Junk",
            sacrificed_by="A",
        )
        self.assertIsNotNone(item)
        self.assertEqual(item.kind, "triggered_ability")
        self.assertIsNone(item.card_object_id)

        item.context["currently_resolving"] = True
        engine.state.stack.append(item)
        red_before = engine.state.players["A"].mana_pool["R"]
        intent = RoseSacrificeJunkManaIntent(
            actor="A",
            stack_ref=item.ref,
            source_object_id=source.object_id,
            source_logical_object_id=source.logical_object_id,
            reason=ROSE_NAME,
        )
        _, res = execute_creation_intent(engine, intent)
        self.assertEqual(res["added_mana"], {"R": 1})
        self.assertEqual(engine.state.players["A"].mana_pool["R"], red_before + 1)
        self.assertNotIn("GENERIC", engine.state.players["A"].mana_pool)

        # Snapshot/replay determinism check with CapabilityManager rebind.
        snap = copy.deepcopy(engine.state)
        h1 = authoritative_state_hash(engine.state)
        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)
