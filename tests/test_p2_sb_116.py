"""Stage B unit tests for ``p2-sb-116`` (``p2-b3-56``):
- Krark's Thumb (``a97c8482-775c-4f11-9872-25b4f9bfcb1a``)
- Mirror March (``945eaa8b-0ba5-45a6-a02a-763e5bfe3af8``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.rules.random_selection import flip_fixed_coin
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.p2_b3_56_choices import (
    KrarksThumbFlipReplacementChoiceHandler,
    MirrorMarchEtbTriggerChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b3_56_runtime import (
    KRARKS_THUMB_NAME,
    KRARKS_THUMB_OP,
    KRARKS_THUMB_ORACLE_ID,
    KRARKS_THUMB_REPLACED_EVENT,
    MIRROR_MARCH_DELAYED_EXILE_KIND,
    MIRROR_MARCH_EXILED_EVENT,
    MIRROR_MARCH_NAME,
    MIRROR_MARCH_OP,
    MIRROR_MARCH_ORACLE_ID,
    MIRROR_MARCH_RESOLVED_EVENT,
    KrarksThumbFlipReplacementIntent,
    MirrorMarchEtbTriggerIntent,
    bind_p2_b3_56_effect,
    count_krarks_thumbs,
    execute_mirror_march_end_step_exile,
    execute_p2_b3_56_intent,
    is_nontoken_creature_controlled_by,
    krarks_thumb_flip_count,
    resolve_krarks_thumb_choice,
    sample_coins_with_krarks_thumb,
    simulate_mirror_march_flips,
)

# Real DB oracle_ids
BEAR_NAME = "Grizzly Bears"
BEAR_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"


class _FakeZonePlayer:
    def __init__(self) -> None:
        self.zones: dict[str, list[int]] = {
            "battlefield": [],
            "exile": [],
            "graveyard": [],
            "hand": [],
            "library": [],
        }


class _FakeCard:
    def __init__(
        self,
        *,
        object_id: int,
        ref: str,
        oracle_id: str,
        printed_name: str,
        controller: str,
        owner: str | None = None,
        zone: str = "battlefield",
        type_line: str = "",
        is_token: bool = False,
        power: int | None = None,
        toughness: int | None = None,
        keywords: list[str] | None = None,
        colors: list[str] | None = None,
    ) -> None:
        self.object_id = object_id
        self.ref = ref
        self.oracle_id = oracle_id
        self.printed_name = printed_name
        self.controller = controller
        self.owner = owner or controller
        self.zone = zone
        self.type_line = type_line
        self.is_token = is_token
        self.counters: dict[str, int] = {}
        self.annotations: dict[str, object] = {}
        if type_line:
            self.annotations["type_line"] = type_line
        if is_token:
            self.annotations["is_token"] = True
        if power is not None:
            self.annotations["power"] = power
        if toughness is not None:
            self.annotations["toughness"] = toughness
        if keywords is not None:
            self.annotations["keywords"] = list(keywords)
        if colors is not None:
            self.annotations["colors"] = list(colors)


class _FakeSink:
    def __init__(self, *, seed: int = 42, players: tuple[str, ...] = ("p1", "p2")) -> None:
        self.events: list[tuple[str, str, str, dict[str, object]]] = []
        self._next_oid = 100
        self.state = SimpleNamespace(
            cards={},
            players={p: _FakeZonePlayer() for p in players},
            annotations=[],
            turn_sequence=1,
            config=SimpleNamespace(seed=seed),
        )
        self.db = None

    def add_card(self, card: _FakeCard) -> _FakeCard:
        self.state.cards[card.object_id] = card
        zone_list = self.state.players[card.controller].zones.setdefault(card.zone, [])
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
        return card

    def move_card(self, object_id: int, dest_zone: str, *, controller: str | None = None) -> None:
        card = self.state.cards[object_id]
        old_ctrl = card.controller
        old_list = self.state.players[old_ctrl].zones.get(card.zone, [])
        if object_id in old_list:
            old_list.remove(object_id)
        new_ctrl = controller or old_ctrl
        card.zone = dest_zone
        card.controller = new_ctrl
        dest_list = self.state.players[new_ctrl].zones.setdefault(dest_zone, [])
        if object_id not in dest_list:
            dest_list.append(object_id)

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, object],
        *,
        importance: int = 2,
    ) -> None:
        self.events.append((actor, code, summary, dict(details)))

    def make_fake_create_tokens(self):
        def _create(sink, actor, *, name, quantity, tapped=False, characteristics=None, reason=""):
            refs: list[str] = []
            chars = dict(characteristics or {})
            for idx in range(quantity):
                oid = self._next_oid
                self._next_oid += 1
                ref = f"tok-{oid}"
                tok = _FakeCard(
                    object_id=oid,
                    ref=ref,
                    oracle_id=str(chars.get("oracle_id") or ""),
                    printed_name=str(chars.get("name") or name),
                    controller=actor,
                    zone="battlefield",
                    type_line=str(chars.get("type_line") or f"Token Creature"),
                    is_token=True,
                    power=chars.get("power"),
                    toughness=chars.get("toughness"),
                    keywords=list(chars.get("keywords") or []),
                    colors=list(chars.get("colors") or []),
                )
                self.add_card(tok)
                refs.append(ref)
            return refs

        return _create


class TestP2SB116WiringAndSpec(unittest.TestCase):
    def test_wire_spec_loads_without_oracle_id_p2_sb_116(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b3_56.json")
        self.assertTrue(spec_path.is_file())
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        names = {h["card_name"] for h in raw["handlers"]}
        self.assertEqual(names, {KRARKS_THUMB_NAME, MIRROR_MARCH_NAME})
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
        loaded = load_p2_wire_spec_handlers()
        loaded_faces = {fn for h in loaded for fn in h.face_names}
        self.assertIn(KRARKS_THUMB_NAME, loaded_faces)
        self.assertIn(MIRROR_MARCH_NAME, loaded_faces)

    def test_registry_and_creation_hooks_p2_sb_116(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIsInstance(
            registry.handler_for_operation(KRARKS_THUMB_OP),
            KrarksThumbFlipReplacementChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(MIRROR_MARCH_OP),
            MirrorMarchEtbTriggerChoiceHandler,
        )
        self.assertIn(KrarksThumbFlipReplacementIntent, CREATION_INTENT_TYPES)
        self.assertIn(MirrorMarchEtbTriggerIntent, CREATION_INTENT_TYPES)

    def test_bind_p2_b3_56_effect_p2_sb_116(self) -> None:
        sink = _FakeSink()
        bear = sink.add_card(
            _FakeCard(
                object_id=10,
                ref="obj-bear",
                oracle_id=BEAR_ORACLE_ID,
                printed_name=BEAR_NAME,
                controller="p1",
                type_line="Creature — Bear",
                power=2,
                toughness=2,
                colors=["G"],
            )
        )
        item = SimpleNamespace(
            controller="p1",
            source_ref="obj-mm",
            ref="stk-1",
            context={"target_ref": bear.ref},
        )
        bound = bind_p2_b3_56_effect(
            sink,
            item,
            {"op": MIRROR_MARCH_OP, "p2_b3_56_version": 1},
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_target_ref"], bear.ref)
        self.assertIn("_token_characteristics", bound)
        chars = dict(bound["_token_characteristics"])
        self.assertIn("Haste", chars["keywords"])


class TestKrarksThumbP2SB116(unittest.TestCase):
    def test_count_and_exponential_flip_scaling_p2_sb_116(self) -> None:
        sink = _FakeSink()
        self.assertEqual(count_krarks_thumbs(sink.state, "p1"), 0)
        self.assertEqual(krarks_thumb_flip_count(sink.state, "p1"), 1)

        sink.add_card(
            _FakeCard(
                object_id=1,
                ref="thumb-1",
                oracle_id=KRARKS_THUMB_ORACLE_ID,
                printed_name=KRARKS_THUMB_NAME,
                controller="p1",
                type_line="Legendary Artifact",
            )
        )
        self.assertEqual(count_krarks_thumbs(sink.state, "p1"), 1)
        self.assertEqual(krarks_thumb_flip_count(sink.state, "p1"), 2)
        self.assertEqual(count_krarks_thumbs(sink.state, "p2"), 0)
        self.assertEqual(krarks_thumb_flip_count(sink.state, "p2"), 1)

        # Second Thumb (e.g. non-legendary copy) doubles to 4 coins.
        sink.add_card(
            _FakeCard(
                object_id=2,
                ref="thumb-2",
                oracle_id=KRARKS_THUMB_ORACLE_ID,
                printed_name=KRARKS_THUMB_NAME,
                controller="p1",
                type_line="Artifact",
            )
        )
        # Graveyard Thumb must not count.
        sink.add_card(
            _FakeCard(
                object_id=3,
                ref="thumb-gy",
                oracle_id=KRARKS_THUMB_ORACLE_ID,
                printed_name=KRARKS_THUMB_NAME,
                controller="p1",
                zone="graveyard",
                type_line="Legendary Artifact",
            )
        )
        self.assertEqual(count_krarks_thumbs(sink.state, "p1"), 2)
        self.assertEqual(krarks_thumb_flip_count(sink.state, "p1"), 4)

    def test_sample_and_resolve_choice_p2_sb_116(self) -> None:
        coins = sample_coins_with_krarks_thumb(
            seed=7, instruction_key="k1", seat="p1", thumb_count=2
        )
        self.assertEqual(len(coins), 4)
        kept, ignored = resolve_krarks_thumb_choice((False, True, False), 1)
        self.assertTrue(kept)
        self.assertEqual(ignored, (0, 2))

    def test_auto_continue_when_flips_match_p2_sb_116(self) -> None:
        sink = _FakeSink()
        handler = KrarksThumbFlipReplacementChoiceHandler()
        prep = handler.prepare(
            {
                "op": KRARKS_THUMB_OP,
                "p2_b3_56_version": 1,
                "_actor": "p1",
                "_source_ref": "thumb-1",
                "_flips": (True, True),
            },
            sink,
        )
        self.assertIsNotNone(prep.auto_continue)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        intent = prep.auto_continue.prepend_effects[0]
        actor, res = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(res["won"])
        self.assertEqual(res["ignored_indices"], [1])

    def test_prompt_and_complete_when_flips_mixed_p2_sb_116(self) -> None:
        sink = _FakeSink()
        handler = KrarksThumbFlipReplacementChoiceHandler()
        prep = handler.prepare(
            {
                "op": KRARKS_THUMB_OP,
                "p2_b3_56_version": 1,
                "_actor": "p1",
                "_source_ref": "thumb-1",
                "_flips": (False, True),
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, ("0", "1"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation, {"kept_index": "9"}, sink)

        comp = handler.complete(prep.continuation, {"kept_index": "1"}, sink)
        intent = comp.prepend_effects[0]
        actor, res = execute_p2_b3_56_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(res["won"])
        self.assertEqual(res["kept_index"], 1)
        self.assertEqual(res["ignored_indices"], [0])
        codes = [e[1] for e in sink.events]
        self.assertIn(KRARKS_THUMB_REPLACED_EVENT, codes)
        self.assertIn("coin.flip", codes)


class TestMirrorMarchP2SB116(unittest.TestCase):
    def test_trigger_filter_p2_sb_116(self) -> None:
        sink = _FakeSink()
        nontoken = _FakeCard(
            object_id=1,
            ref="c1",
            oracle_id=BEAR_ORACLE_ID,
            printed_name=BEAR_NAME,
            controller="p1",
            type_line="Creature — Bear",
        )
        token = _FakeCard(
            object_id=2,
            ref="c2",
            oracle_id=BEAR_ORACLE_ID,
            printed_name=BEAR_NAME,
            controller="p1",
            type_line="Token Creature — Bear",
            is_token=True,
        )
        noncreature = _FakeCard(
            object_id=3,
            ref="c3",
            oracle_id=KRARKS_THUMB_ORACLE_ID,
            printed_name=KRARKS_THUMB_NAME,
            controller="p1",
            type_line="Legendary Artifact",
        )
        opp_creature = _FakeCard(
            object_id=4,
            ref="c4",
            oracle_id=BEAR_ORACLE_ID,
            printed_name=BEAR_NAME,
            controller="p2",
            type_line="Creature — Bear",
        )
        self.assertTrue(is_nontoken_creature_controlled_by(sink, nontoken, "p1"))
        self.assertFalse(is_nontoken_creature_controlled_by(sink, token, "p1"))
        self.assertFalse(is_nontoken_creature_controlled_by(sink, noncreature, "p1"))
        self.assertFalse(is_nontoken_creature_controlled_by(sink, opp_creature, "p1"))

    def test_creates_hasty_token_copies_and_exiles_at_end_step_p2_sb_116(self) -> None:
        # Find a deterministic seed where the first 2 flips win and the 3rd loses.
        seed = 0
        for candidate in range(200):
            wins, _ = simulate_mirror_march_flips(
                seed=candidate,
                instruction_key="p2_b3_56:mirror_march:mm-1:bear-1",
                seat="p1",
                thumb_count=0,
            )
            if wins == 2:
                seed = candidate
                break

        sink = _FakeSink(seed=seed)
        sink.add_card(
            _FakeCard(
                object_id=10,
                ref="mm-1",
                oracle_id=MIRROR_MARCH_ORACLE_ID,
                printed_name=MIRROR_MARCH_NAME,
                controller="p1",
                type_line="Enchantment",
            )
        )
        sink.add_card(
            _FakeCard(
                object_id=11,
                ref="bear-1",
                oracle_id=BEAR_ORACLE_ID,
                printed_name=BEAR_NAME,
                controller="p1",
                type_line="Creature — Bear",
                power=2,
                toughness=2,
                colors=["G"],
            )
        )

        handler = MirrorMarchEtbTriggerChoiceHandler()
        prep = handler.prepare(
            {
                "op": MIRROR_MARCH_OP,
                "p2_b3_56_version": 1,
                "_actor": "p1",
                "_source_ref": "mm-1",
                "_target_ref": "bear-1",
                "_instruction_key": "p2_b3_56:mirror_march:mm-1:bear-1",
            },
            sink,
        )
        self.assertIsNotNone(prep.auto_continue)
        intent = prep.auto_continue.prepend_effects[0]
        self.assertEqual(intent.won_count, 2)

        with patch("quorune.token_creation.create_tokens", sink.make_fake_create_tokens()):
            actor, res = execute_creation_intent(sink, intent)

        self.assertEqual(actor, "p1")
        self.assertEqual(len(res["token_refs"]), 2)
        self.assertIsNotNone(res["delayed_exile_id"])
        self.assertIn(MIRROR_MARCH_RESOLVED_EVENT, [e[1] for e in sink.events])

        # Verify copied token characteristics + haste
        for ref in res["token_refs"]:
            tok = next(c for c in sink.state.cards.values() if c.ref == ref)
            self.assertEqual(tok.printed_name, BEAR_NAME)
            self.assertTrue(tok.is_token)
            self.assertTrue(tok.annotations["has_haste"])
            self.assertFalse(tok.annotations["summoning_sick"])
            self.assertIn("Haste", tok.annotations["keywords"])
            self.assertEqual(tok.annotations["power"], 2)
            self.assertEqual(tok.annotations["toughness"], 2)

        # Delayed exile annotation exists and is unresolved
        delayed = [
            a for a in sink.state.annotations if a.get("kind") == MIRROR_MARCH_DELAYED_EXILE_KIND
        ]
        self.assertEqual(len(delayed), 1)
        self.assertFalse(delayed[0]["resolved"])

        # Remove one token before end step; only the remaining token should be exiled.
        first_ref, second_ref = res["token_refs"]
        first_tok = next(c for c in sink.state.cards.values() if c.ref == first_ref)
        sink.move_card(first_tok.object_id, "graveyard")

        exile_res = execute_mirror_march_end_step_exile(sink)
        self.assertEqual(exile_res["exiled_refs"], [second_ref])
        self.assertEqual(exile_res["skipped_refs"], [first_ref])
        self.assertTrue(delayed[0]["resolved"])
        self.assertIn(MIRROR_MARCH_EXILED_EVENT, [e[1] for e in sink.events])

        second_tok = next(c for c in sink.state.cards.values() if c.ref == second_ref)
        self.assertEqual(second_tok.zone, "exile")
        # Calling again is a no-op because the delayed trigger is marked resolved.
        self.assertEqual(execute_mirror_march_end_step_exile(sink)["exiled_refs"], [])

    def test_mirror_march_with_krarks_thumb_mixed_choice_p2_sb_116(self) -> None:
        sink = _FakeSink(seed=1)
        sink.add_card(
            _FakeCard(
                object_id=1,
                ref="thumb-1",
                oracle_id=KRARKS_THUMB_ORACLE_ID,
                printed_name=KRARKS_THUMB_NAME,
                controller="p1",
                type_line="Legendary Artifact",
            )
        )
        sink.add_card(
            _FakeCard(
                object_id=10,
                ref="mm-1",
                oracle_id=MIRROR_MARCH_ORACLE_ID,
                printed_name=MIRROR_MARCH_NAME,
                controller="p1",
                type_line="Enchantment",
            )
        )
        sink.add_card(
            _FakeCard(
                object_id=11,
                ref="bear-1",
                oracle_id=BEAR_ORACLE_ID,
                printed_name=BEAR_NAME,
                controller="p1",
                type_line="Creature — Bear",
                power=2,
                toughness=2,
            )
        )

        # Sequence: flip 0 -> (False, True) mixed; flip 1 -> (True, False) mixed.
        seq = iter([(False, True), (True, False)])

        def _fake_sample_coins(*, seed, instruction_key, seat, thumb_count=0):
            return next(seq)

        handler = MirrorMarchEtbTriggerChoiceHandler()
        effect = {
            "op": MIRROR_MARCH_OP,
            "p2_b3_56_version": 1,
            "_actor": "p1",
            "_source_ref": "mm-1",
            "_target_ref": "bear-1",
            "_instruction_key": "mm-thumb-test",
        }
        with patch(
            "quorune.semantic_choices.p2_b3_56_choices.sample_coins_with_krarks_thumb",
            side_effect=_fake_sample_coins,
        ):
            prep1 = handler.prepare(effect, sink)
            self.assertIsNotNone(prep1.request)
            self.assertIsInstance(prep1.request.choice, ScalarChoice)
            self.assertEqual(prep1.request.choice.legal_values, ("win", "lose"))

            # Choose to keep the WIN on flip 0 -> continues to flip 1.
            comp1 = handler.complete(prep1.continuation, {"keep_outcome": "win"}, sink)
            next_effect = comp1.prepend_effects[0]
            self.assertIsInstance(next_effect, dict)
            self.assertEqual(next_effect["_won_count"], 1)

            prep2 = handler.prepare(next_effect, sink)
            self.assertIsNotNone(prep2.request)
            # Choose to keep the LOSE on flip 1 -> terminates with won_count == 1.
            comp2 = handler.complete(prep2.continuation, {"keep_outcome": "lose"}, sink)
            final_intent = comp2.prepend_effects[0]
            self.assertIsInstance(final_intent, MirrorMarchEtbTriggerIntent)
            self.assertEqual(final_intent.won_count, 1)
            self.assertEqual(final_intent.thumb_count, 1)


if __name__ == "__main__":
    unittest.main()
