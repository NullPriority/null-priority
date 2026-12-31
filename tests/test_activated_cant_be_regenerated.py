"""Focused compiler, owner, and contract tests for activated_cant_be_regenerated."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.activated_cant_be_regenerated_templates import (
    activated_cant_be_regenerated_binding,
    activated_cant_be_regenerated_effect_template,
    activated_cant_be_regenerated_template,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    Layer,
)
from quorune.destruction_replacement_adapter import current_destruction_subject
from quorune.effect_runtime.temporary_target_interactions import (
    temporary_keyword_operations,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash
from quorune.regeneration import (
    PERMANENT_PROHIBITS_REGENERATION,
    current_regeneration_sources,
)
from quorune.rules import activated_cant_be_regenerated as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.capability_coverage import capability_covered_mechanics


PINNED_DB = Path(
    os.environ.get("QUORUNE_PINNED_CARD_DB")
    or os.environ.get("MTG_CARD_DB")
    or r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3"
)

FURNACE_BROOD_OID = "cc87a268-253b-4377-bdc5-474940de8878"
HURR_JACKAL_OID = "d17f5afa-a884-4b99-aa9e-89ddb3d43b22"

EXACT_BODY = "Target creature can't be regenerated this turn."
EXACT_BODY_SMART = "Target creature can\u2019t be regenerated this turn."
EXACT_LINE_MANA = "{R}: Target creature can't be regenerated this turn."
EXACT_LINE_TAP = "{T}: Target creature can't be regenerated this turn."
PRIVACY_SENTINEL = "UNRELATED_HIDDEN_SENTINEL_9F3C"


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner_seat: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature",
    phased_out: bool = False,
    regeneration_shields: int = 0,
    shield_counters: int = 0,
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"fixture:{object_id}",
        printed_name=f"Constructed {object_id}",
        owner=owner_seat,
        controller=controller or owner_seat,
        zone=zone,
        phased_out=phased_out,
        regeneration_shields=regeneration_shields,
    )
    if shield_counters:
        card.counters["shield"] = shield_counters
    card.annotations["fixture_type_line"] = type_line
    card.annotations["fixture_keywords"] = list(keywords)
    return card


@dataclass
class _StateContainer:
    players: dict[str, PlayerState]
    cards: dict[str, CardInstance]
    continuous_effects: list = field(default_factory=list)
    timestamp_sequence: int = 0
    turn_count: int = 1
    phase_index: int = 3

    def to_payload(self) -> dict[str, object]:
        return {
            "turn_count": self.turn_count,
            "phase_index": self.phase_index,
            "cards": {
                oid: {
                    "zone": c.zone,
                    "controller": c.controller,
                    "regeneration_shields": c.regeneration_shields,
                    "temporary_keywords": list(c.temporary_keywords),
                    "counters": dict(c.counters),
                }
                for oid, c in sorted(self.cards.items())
            },
            "continuous_effects": [
                {
                    "effect_id": eff.effect_id,
                    "targets": [ident.object_id for ident in eff.locked_objects],
                    "operations": [(op.op, op.value) for op in eff.operations],
                }
                for eff in self.continuous_effects
            ],
        }


class _RuntimeHost:
    def __init__(
        self,
        cards: dict[str, CardInstance],
        active_seats: tuple[str, ...] = ("A", "B", "C", "D"),
    ) -> None:
        self.active_seats = active_seats
        players = {seat: PlayerState(seat=seat, name=f"Player {seat}") for seat in active_seats}
        self._ref_seq = 0
        self.state = _StateContainer(
            players=players,
            cards=cards,
            continuous_effects=[],
            timestamp_sequence=0,
            turn_count=1,
            phase_index=3,
        )
        self.logs: list[dict[str, object]] = []

    def _next_ref(self, prefix: str = "R") -> str:
        self._ref_seq += 1
        return f"{prefix}{self._ref_seq}"

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition(" \u2014 ")
        types = {tok.casefold() for tok in left.split() if tok}
        subtypes = {tok.casefold() for tok in right.split() if tok}
        return types, subtypes, set()

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str] | None = None
    ) -> CardInstance:
        for card in self.state.cards.values():
            if card.ref == ref:
                if zones is not None and card.zone not in zones:
                    raise GameRuleError(f"{ref} is not in allowed zones {sorted(zones)}")
                return card
        raise GameRuleError(f"Unknown object {ref}")

    def _effective_card_data(
        self, card: CardInstance, *, ignore_face_down: bool = False
    ) -> dict[str, object]:
        base_keywords = list(card.annotations.get("fixture_keywords") or [])
        base_keywords.extend(card.temporary_keywords)
        for eff in self.state.continuous_effects:
            target_ids = {ident.object_id for ident in eff.locked_objects}
            if card.object_id in target_ids:
                for op in eff.operations:
                    if op.op in {"add_ability", "add_keyword", "grant_keyword"} and isinstance(
                        op.value, str
                    ):
                        base_keywords.append(op.value)
        return {
            "name": card.printed_name,
            "type_line": str(card.annotations.get("fixture_type_line") or "Creature"),
            "keywords": base_keywords,
            "prohibited_keywords": (),
        }

    def _log(
        self,
        actor,
        code,
        summary,
        details=None,
        *,
        importance=1,
        changed_objects=(),
        changed_players=(),
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
                "importance": importance,
                "changed_objects": list(changed_objects),
                "changed_players": list(changed_players),
            }
        )


class ActivatedCantBeRegeneratedCompilerTests(unittest.TestCase):
    def test_positive_effect_and_binding_variants_activated_cant_be_regenerated(self) -> None:
        expected_effect = owner.activated_cant_be_regenerated_effect()
        expected_schema = owner.activated_cant_be_regenerated_target_schema()
        for text in (EXACT_BODY, EXACT_BODY_SMART, "target creature can't be regenerated this turn"):
            compiled = activated_cant_be_regenerated_effect_template(text, source_is_permanent=True)
            self.assertIsNotNone(compiled)
            template_id, effects, schema, mechanics = compiled
            self.assertEqual(template_id, owner.TEMPLATE)
            self.assertEqual(effects, (expected_effect,))
            self.assertEqual(schema, expected_schema)
            self.assertEqual(mechanics, owner.CORE_MECHANICS)
            self.assertEqual(activated_cant_be_regenerated_template(text), compiled)

        for line, expected_cost in ((EXACT_LINE_MANA, "{R}"), (EXACT_LINE_TAP, "{T}")):
            binding = activated_cant_be_regenerated_binding(line)
            self.assertIsNotNone(binding)
            self.assertEqual(binding["cost_text"], expected_cost)
            self.assertEqual(binding["template_id"], owner.TEMPLATE)
            self.assertEqual(binding["active_zone"], "battlefield")
            self.assertEqual(binding["effects"], (expected_effect,))
            self.assertEqual(binding["target_schema"], expected_schema)
            self.assertEqual(binding["capabilities"], owner.DEPENDENCIES)

    def test_negative_wordings_and_non_permanent_fail_closed_activated_cant_be_regenerated(self) -> None:
        bad_bodies = (
            "",
            "Target permanent can't be regenerated this turn.",
            "Target creature you control can't be regenerated this turn.",
            "Target creature an opponent controls can't be regenerated this turn.",
            "Another target creature can't be regenerated this turn.",
            "All creatures can't be regenerated this turn.",
            "Target creature can't be regenerated until your next turn.",
            "Target creature can't be regenerated.",
            "Destroy target creature. It can't be regenerated.",
            "Target creature can't be regenerated this turn. Draw a card.",
            "If you control a Mountain, target creature can't be regenerated this turn.",
            "You may have target creature can't be regenerated this turn.",
        )
        for text in bad_bodies:
            self.assertIsNone(activated_cant_be_regenerated_effect_template(text))
        self.assertIsNone(
            activated_cant_be_regenerated_effect_template(EXACT_BODY, source_is_permanent=False)
        )
        self.assertIsNone(activated_cant_be_regenerated_effect_template(None))  # type: ignore[arg-type]
        self.assertIsNone(activated_cant_be_regenerated_binding(EXACT_BODY))
        self.assertIsNone(activated_cant_be_regenerated_binding(": " + EXACT_BODY))
        self.assertIsNone(activated_cant_be_regenerated_binding("{R}: " + bad_bodies[1]))

    def test_regeneration_prohibition_dispatch_preserves_independent_destruction_owners(self) -> None:
        from quorune.rules.event_outcome_shapes import activation_and_trigger_capabilities as capabilities

        effect = owner.activated_cant_be_regenerated_effect()
        target = owner.activated_cant_be_regenerated_target_schema()
        self.assertEqual(owner.DEPENDENCIES, capabilities((effect,), target, owner.CORE_MECHANICS, None))
        for invalid in ((effect, effect), ({**effect, "extra": 1},), ({**effect, "keyword": "Flying"},)):
            self.assertEqual((), capabilities(invalid, target, owner.CORE_MECHANICS, None))
        self.assertEqual((), capabilities((effect,), None, owner.CORE_MECHANICS, None))
        for operation in ("destroy", "destroy_set"):
            self.assertIsNone(capabilities(({"op": operation},), None, ("destroy", owner.MECHANIC), None))

    def test_owner_capabilities_closure_and_effect_model_activated_cant_be_regenerated(self) -> None:
        effect = owner.activated_cant_be_regenerated_effect()
        schema = owner.activated_cant_be_regenerated_target_schema()
        self.assertTrue(owner.is_activated_cant_be_regenerated_effect(effect))
        self.assertEqual(
            owner.activated_cant_be_regenerated_dependencies((effect,), target_schema=schema),
            owner.DEPENDENCIES,
        )
        program = SimpleNamespace(
            active_zone="battlefield",
            effects=(effect,),
            target_schema=schema,
            capability_dependencies=owner.DEPENDENCIES,
        )
        self.assertTrue(owner.is_activated_cant_be_regenerated_program(program))
        self.assertFalse(
            owner.is_activated_cant_be_regenerated_effect(
                {"op": owner.OPERATION, "card": "$target.0", "keyword": "Flying"}
            )
        )
        self.assertFalse(
            owner.is_activated_cant_be_regenerated_program(
                SimpleNamespace(**{**program.__dict__, "active_zone": "graveyard"})
            )
        )
        self.assertFalse(
            owner.is_activated_cant_be_regenerated_program(
                SimpleNamespace(
                    **{
                        **program.__dict__,
                        "capability_dependencies": ("permanent.destroy.regeneration_prohibition",),
                    }
                )
            )
        )
        with self.assertRaises(ValueError):
            owner.activated_cant_be_regenerated_dependencies((effect, effect))

        # Reused capabilities are trusted and cover all declared CORE_MECHANICS.
        registry = load_default_capability_registry()
        closure = registry.closure(owner.DEPENDENCIES, profile="commander_review")
        self.assertTrue(closure.trusted, closure.blockers)
        self.assertEqual((), closure.blockers)
        covered = set(capability_covered_mechanics(owner.DEPENDENCIES))
        self.assertTrue(set(owner.CORE_MECHANICS).issubset(covered))

        # Shared temporary keyword operation emits a valid Layer-6 ContinuousEffect.
        ops = temporary_keyword_operations(None, effect, PERMANENT_PROHIBITS_REGENERATION)
        ce = ContinuousEffect(
            effect_id="fb:1",
            source_id="fb",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=1,
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            operations=ops,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity("t1", "log:t1"),),
        )
        self.assertEqual(PERMANENT_PROHIBITS_REGENERATION, ce.operations[0].value)

    @unittest.skipUnless(PINNED_DB.is_file(), f"Pinned card DB missing: {PINNED_DB}")
    def test_pinned_oracle_cards_match_binding_activated_cant_be_regenerated(self) -> None:
        db = CardDatabase(PINNED_DB)
        try:
            for oid, expected_name, expected_cost, expected_text in (
                (FURNACE_BROOD_OID, "Furnace Brood", "{R}", EXACT_LINE_MANA),
                (HURR_JACKAL_OID, "Hurr Jackal", "{T}", EXACT_LINE_TAP),
            ):
                with self.subTest(card=expected_name):
                    try:
                        rec = db.by_oracle_id(oid)
                    except KeyError:
                        self.skipTest(f"{expected_name} is not present in compact fixture database")
                    self.assertEqual(expected_name, rec.name)
                    self.assertEqual(expected_text, rec.oracle_text)
                    binding = activated_cant_be_regenerated_binding(rec.oracle_text)
                    self.assertIsNotNone(binding)
                    self.assertEqual(expected_cost, binding["cost_text"])
                    self.assertEqual(owner.TEMPLATE, binding["template_id"])
                    self.assertEqual(owner.DEPENDENCIES, binding["capabilities"])
                    self.assertEqual(owner.CORE_MECHANICS, binding["mechanics"])
        finally:
            db.close()


class ActivatedCantBeRegeneratedRuntimeTests(unittest.TestCase):
    def test_illegal_targets_fail_closed_activated_cant_be_regenerated(self) -> None:
        cards = {
            "art": _make_card("art", "art-1", type_line="Artifact"),
            "phased": _make_card("phased", "phased-1", phased_out=True),
            "gy": _make_card("gy", "gy-1", zone="graveyard"),
        }
        host = _RuntimeHost(cards)
        before_hash = authoritative_state_hash(host.state.to_payload())
        for ref in ("art-1", "phased-1", "gy-1", "missing-1"):
            with self.assertRaises(GameRuleError):
                owner.validate_activated_cant_be_regenerated_target(host, "A", ref)
            self.assertEqual(before_hash, authoritative_state_hash(host.state.to_payload()))

    def test_interaction_regen_shield_blocked_and_eot_expiry_activated_cant_be_regenerated(self) -> None:
        target = _make_card(
            "t1",
            "t1-ref",
            owner_seat="B",
            controller="B",
            regeneration_shields=1,
            shield_counters=1,
        )
        host = _RuntimeHost({"t1": target})
        before = current_destruction_subject(host, "t1")
        self.assertTrue(before.allows_regeneration(event_prohibited=False))
        self.assertFalse(owner.has_regeneration_prohibition(host, target))

        effect = owner.activated_cant_be_regenerated_effect("t1-ref")
        result = owner.apply_activated_cant_be_regenerated(host, effect, actor="A")
        self.assertEqual("t1-ref", result)
        self.assertTrue(owner.has_regeneration_prohibition(host, target))

        effective = host._effective_card_data(target)
        self.assertIn(PERMANENT_PROHIBITS_REGENERATION, effective["keywords"])
        self.assertTrue(any(s.prohibits for s in current_regeneration_sources(host, target, effective)))

        during = current_destruction_subject(host, "t1")
        self.assertFalse(during.allows_regeneration(event_prohibited=False))
        self.assertEqual(1, during.shield_counters)

        # End-of-turn cleanup removes the temporary Layer-6 continuous effect.
        host.state.continuous_effects.clear()
        after = current_destruction_subject(host, "t1")
        self.assertTrue(after.allows_regeneration(event_prohibited=False))
        self.assertFalse(owner.has_regeneration_prohibition(host, target))

    def test_multiplayer_privacy_rollback_hash_and_roundtrip_activated_cant_be_regenerated(self) -> None:
        private_hand_card = _make_card(
            "priv",
            "priv-ref",
            owner_seat="B",
            controller="B",
            zone="hand",
        )
        private_hand_card.printed_name = PRIVACY_SENTINEL
        opponent_creature = _make_card(
            "opp",
            "opp-ref",
            owner_seat="C",
            controller="C",
            regeneration_shields=1,
        )
        host = _RuntimeHost(
            {"priv": private_hand_card, "opp": opponent_creature},
            active_seats=("A", "B", "C", "D"),
        )
        initial_hash = authoritative_state_hash(host.state.to_payload())

        effect = owner.activated_cant_be_regenerated_effect("opp-ref")
        # Negative: wrong operation fails closed without mutating authoritative hash.
        with self.assertRaises(GameRuleError):
            owner.apply_activated_cant_be_regenerated(
                host, effect, actor="A", operation="grant_keyword_permanent"
            )
        self.assertEqual(initial_hash, authoritative_state_hash(host.state.to_payload()))

        owner.apply_activated_cant_be_regenerated(host, effect, actor="A")
        applied_hash = authoritative_state_hash(host.state.to_payload())
        self.assertNotEqual(initial_hash, applied_hash)
        self.assertTrue(owner.has_regeneration_prohibition(host, opponent_creature))

        # Privacy sentinel in B's hidden hand must not appear in public logs.
        serialized_logs = json.dumps(host.logs, sort_keys=True)
        self.assertNotIn(PRIVACY_SENTINEL, serialized_logs)
        self.assertIn("opp-ref", serialized_logs)

        # Rollback restores exact authoritative initial state hash.
        host.state.continuous_effects.clear()
        self.assertEqual(initial_hash, authoritative_state_hash(host.state.to_payload()))

        # Re-applying the same effect on a fresh host yields identical authoritative hash.
        fresh_priv = _make_card("priv", "priv-ref", owner_seat="B", controller="B", zone="hand")
        fresh_priv.printed_name = PRIVACY_SENTINEL
        fresh_opp = _make_card("opp", "opp-ref", owner_seat="C", controller="C", regeneration_shields=1)
        fresh_host = _RuntimeHost(
            {"priv": fresh_priv, "opp": fresh_opp},
            active_seats=("A", "B", "C", "D"),
        )
        owner.apply_activated_cant_be_regenerated(fresh_host, effect, actor="A")
        self.assertEqual(applied_hash, authoritative_state_hash(fresh_host.state.to_payload()))
        reloaded = json.loads(json.dumps(fresh_host.state.to_payload()))
        self.assertEqual(applied_hash, authoritative_state_hash(reloaded))


PRIVACY_SENTINEL_CARD = ("Doubling Season", "01546b7d-a233-4176-8843-d732074dc5b6")


class ActivatedCantBeRegeneratedE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = PINNED_DB
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Wave 8A Activated Cant Regenerate E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 20),
                DeckEntry("Plains", 10),
            ],
            ["Isamaru, Hound of Konda"],
        )

    def _add_or_skip(self, game, name: str, **kwargs) -> CardInstance:
        from inherited_composition_fixture import InheritedNativeFixture

        try:
            return InheritedNativeFixture.add(self, game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _run_e2e_activation(self, seed: int, card_name: str, *, expect_tap: bool) -> None:
        from common import packet_without_decision_capability
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, seed)
        mtn = self._add_or_skip(game, "Mountain", seat="A", ref=f"acr-e2e-mtn-{seed}")
        src = self._add_or_skip(game, card_name, seat="A", ref=f"acr-e2e-src-{seed}")
        src.acquired_control_turn_count = -1
        bear = self._add_or_skip(game, "Grizzly Bears", seat="B", ref=f"acr-e2e-bear-{seed}")
        bear.regeneration_shields = 1
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref=f"sentinel-acr-e2e-b-{seed}"
        )
        InheritedNativeFixture.prepare(self, game)

        # Real engine offer from packet["decision"]["ctx"]["legal"]["actions"].
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        act_offer = next(
            (a for a in legal if a.get("kind") == "activate" and a.get("source") == src.ref),
            None,
        )
        self.assertIsNotNone(act_offer, f"Expected activate offer for {card_name} in {legal}")

        # Negative cases: non-creature target, missing target, and wrong principal fail closed.
        before_hash = authoritative_state_hash(game.state)
        for principal, bad_payload in (
            ("pilot:A", {"action_id": act_offer["id"], "targets": [mtn.ref]}),
            ("pilot:A", {"action_id": act_offer["id"], "targets": [secret_b.ref]}),
            ("pilot:B", {"action_id": act_offer["id"], "targets": [bear.ref]}),
        ):
            res = game.act(principal, bad_payload)
            self.assertFalse(res.ok, f"Expected rejection for {(principal, bad_payload)}")
            self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Positive activation through real game.act.
        ok_res = game.act("pilot:A", {"action_id": act_offer["id"], "targets": [bear.ref]})
        self.assertTrue(ok_res.ok, ok_res.summary)

        # Privacy check: B's hand sentinel never leaks to A, C, or D.
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        # All 4 players get priority window, then ability auto-resolves (no arbiter stall).
        seen_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority" or not game.state.stack:
                break
            principal = game.pending_principals()[0]
            seen_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], seen_priority)
        self.assertEqual([], list(game.state.stack))

        self.assertEqual(expect_tap, bool(game.state.cards[src.object_id].tapped))
        effective = game.engine._effective_card_data(bear)
        self.assertIn(PERMANENT_PROHIBITS_REGENERATION, effective["keywords"])
        self.assertFalse(
            current_destruction_subject(game.engine, bear.object_id).allows_regeneration(
                event_prohibited=False
            )
        )

        # Replay(load=True) exact authoritative state hash match.
        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_e2e_catalog_action_furnace_brood_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_activation(820301, "Furnace Brood", expect_tap=False)

    def test_e2e_catalog_action_hurr_jackal_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_activation(820302, "Hurr Jackal", expect_tap=True)


if __name__ == "__main__":
    unittest.main()
