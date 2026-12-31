"""Focused tests for neutral subtype graveyard-return + power life gain."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune import return_to_hand
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.subtype_gy_return_power_life_templates import (
    subtype_gy_return_power_life_template,
    subtype_gy_return_power_life_trigger_template,
)
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap, thaw_value
from quorune.rules import subtype_gy_return_power_life as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
from quorune.rules.event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

TARGET_ORACLE_ID = "5b29c26f-c0f0-4703-83db-3a249ebc5792"
EXACT_TRIGGER_LINE = (
    "Whenever this creature enters or attacks, return target Elf card "
    "from your graveyard to your hand. You gain life equal to that card's power."
)
EXACT_BODY = (
    "return target Elf card from your graveyard to your hand. "
    "You gain life equal to that card's power."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _source_enters_or_attacks_condition() -> dict[str, object]:
    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    return fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))


class SubtypeGyReturnPowerLifeUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_negative_wordings_subtype_gy_return_power_life(self) -> None:
        compiled = subtype_gy_return_power_life_template(EXACT_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.subtype_gy_return_power_life_effect("elf"),))
        self.assertEqual(target_schema, owner.subtype_gy_return_power_life_target_schema("elf"))
        self.assertEqual(
            target_schema,
            {
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "count": 1,
                "subtypes_any": ["elf"],
            },
        )
        self.assertEqual(mechanics, (owner.MECHANIC, "cr-115-targets", "cr-119-life"))
        self.assertEqual(
            owner.subtype_gy_return_power_life_node_capabilities(effects, target_schema, mechanics),
            owner.DEPENDENCIES,
        )

        # Generalized subtypes and curly apostrophe
        for subtype in ("Zombie", "Goblin", "Dragon"):
            body = (
                f"Return target {subtype} card from your graveyard to your hand. "
                "You gain life equal to that card\u2019s power."
            )
            res = subtype_gy_return_power_life_template(body)
            self.assertIsNotNone(res)
            self.assertEqual(res[1], (owner.subtype_gy_return_power_life_effect(subtype.lower()),))
            self.assertEqual(res[2]["subtypes_any"], [subtype.lower()])

        # Trigger binding wrapper accepts exact enters-or-attacks binding and rejects mismatches
        binding = fixed_counter_trigger_binding(EXACT_TRIGGER_LINE, card_name="Test Elk")
        self.assertIsNotNone(binding)
        self.assertEqual(subtype_gy_return_power_life_trigger_template(binding, binding.body), compiled)
        bad_zone = SimpleNamespace(
            active_zone="graveyard",
            body=EXACT_BODY,
            event=SimpleNamespace(value="permanent.enter"),
            variant="source_enters_or_attacks",
        )
        self.assertIsNone(subtype_gy_return_power_life_trigger_template(bad_zone, EXACT_BODY))
        bad_variant = SimpleNamespace(
            active_zone="battlefield",
            body=EXACT_BODY,
            event=SimpleNamespace(value="step.begin"),
            variant="your end step",
        )
        self.assertIsNone(subtype_gy_return_power_life_trigger_template(bad_variant, EXACT_BODY))
        bad_body = SimpleNamespace(
            active_zone="battlefield",
            body="other",
            event=SimpleNamespace(value="permanent.enter"),
            variant="source_enters_or_attacks",
        )
        self.assertIsNone(subtype_gy_return_power_life_trigger_template(bad_body, EXACT_BODY))

        # Negative nearby wordings must all fail closed
        for bad in (
            "",
            "return target Elf card from your graveyard to your hand. You gain life equal to that card's power",
            "return target Elf creature card from your graveyard to your hand. You gain life equal to that card's power.",
            "return target Elf card from an opponent's graveyard to your hand. You gain life equal to that card's power.",
            "return target Elf card from your graveyard to your library. You gain life equal to that card's power.",
            "you may return target Elf card from your graveyard to your hand. You gain life equal to that card's power.",
            "return up to one target Elf card from your graveyard to your hand. You gain life equal to that card's power.",
            "return two target Elf cards from your graveyard to your hand. You gain life equal to that card's power.",
            "return target Elf card from your graveyard to your hand. If you do, you gain life equal to that card's power.",
            "return target Elf card from your graveyard to your hand. You gain life equal to that card's toughness.",
            "return target Elf card from your graveyard to your hand. You gain life equal to that card's mana value.",
            "return target Elf card from your graveyard to your hand. You gain life equal to that card's power. Draw a card.",
            "return target Notarealtype card from your graveyard to your hand. You gain life equal to that card's power.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(subtype_gy_return_power_life_template(bad))

    def test_oracle_db_text_matches_binding_and_template(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn("Trample", record.keywords)
        self.assertEqual(lines, ["Trample", EXACT_TRIGGER_LINE])
        binding = fixed_counter_trigger_binding(lines[1], card_name=record.name)
        self.assertIsNotNone(binding)
        self.assertEqual(binding.event.value, "permanent.enter")
        self.assertEqual(binding.variant, "source_enters_or_attacks")
        compiled = subtype_gy_return_power_life_trigger_template(binding, binding.body)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.subtype_gy_return_power_life_node_capabilities(compiled[1], compiled[2], compiled[3]),
            owner.DEPENDENCIES,
        )

    def test_program_invariants_and_descriptor_mutations(self) -> None:
        effect = owner.subtype_gy_return_power_life_effect("elf")
        target = owner.subtype_gy_return_power_life_target_schema("elf")
        base_program = {
            "event": "permanent.enter",
            "active_zone": "battlefield",
            "event_condition": _source_enters_or_attacks_condition(),
            "cost_schema": None,
            "target_schema": target,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "coverage": (owner.MECHANIC, "cr-115-targets", "cr-119-life"),
            "provenance": {"template_id": owner.TEMPLATE},
            "capability_dependencies": owner.DEPENDENCIES,
        }
        prog = SimpleNamespace(**base_program)
        self.assertEqual(owner.subtype_gy_return_power_life_runtime_dependencies(prog), owner.DEPENDENCIES)
        self.assertTrue(owner.is_closed_subtype_gy_return_power_life_program(prog))

        # Mutations must fail closed
        for mutation in (
            {"effects": (owner.subtype_gy_return_power_life_effect("zombie"),)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: {"schema_version": True, "subtype": "elf"}},)},
            {"effects": ({**effect, owner.FIELD: {"schema_version": 2, "subtype": "elf"}},)},
            {"effects": ({**effect, "card": "$target.1"},)},
            {"target_schema": {**target, "count": True}},
            {"target_schema": {**target, "count": 2}},
            {"target_schema": {**target, "owner_relation": "any"}},
            {"target_schema": {**target, "subtypes_any": ["goblin"]}},
            {"target_schema": {**target, "types_any": ["creature"]}},
            {"active_zone": "graveyard"},
            {"event": "step.begin"},
            {"event_condition": None},
            {"cost_schema": {"text": "{T}"}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"coverage": (owner.MECHANIC, "cr-115-targets")},
            {"provenance": {"template_id": "other"}},
        ):
            with self.subTest(mutation=mutation):
                bad_prog = SimpleNamespace(**{**base_program, **mutation})
                self.assertFalse(owner.is_closed_subtype_gy_return_power_life_program(bad_prog))
                if mutation != {"provenance": {"template_id": "other"}}:
                    with self.assertRaises(ValueError):
                        owner.subtype_gy_return_power_life_runtime_dependencies(bad_prog)

        # Materialized validation accepts bound ref and rejects placeholder/malformed fields
        bound = owner.subtype_gy_return_power_life_effect("elf", card="obj-123")
        self.assertEqual(owner.validate_subtype_gy_return_power_life(bound, materialized=True), "elf")
        with self.assertRaises(ValueError):
            owner.validate_subtype_gy_return_power_life(effect, materialized=True)
        with self.assertRaises(ValueError):
            owner.validate_subtype_gy_return_power_life(bound, materialized=False)
        with self.assertRaises(ValueError):
            owner.ReturnGraveyardCardSubtypePowerLifeIntent(
                actor="A",
                object_ref="obj-123",
                reason="test",
                subtype="ELF",
            )


class SubtypeGyReturnPowerLifeEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Subtype graveyard return power life",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _snapshot(self, card) -> dict[str, object]:
        return {
            "ref": card.ref,
            "object_id": card.object_id,
            "zone_change_counter": card.zone_change_counter,
        }

    def _apply_followup(self, game, actor: str, followup: CommittedQuantityFollowup) -> None:
        for raw_effect in followup.effects:
            effect = thaw_value(raw_effect)
            if effect.get("player") == "$controller":
                effect["player"] = actor
            game.engine.apply_effect(effect, actor=actor)

    def _make_intent(self, actor: str, card, *, subtype: str = "elf", with_snapshot: bool = True):
        return owner.ReturnGraveyardCardSubtypePowerLifeIntent(
            actor=actor,
            object_ref=card.ref,
            reason="subtype-gy-return-power-life",
            target_snapshot=self._snapshot(card) if with_snapshot else None,
            subtype=subtype,
        )

    def test_etb_and_attack_positive_returns_and_life_gain(self) -> None:
        game = self.session(80501001)
        elf_big = self.add(game.engine, "Armored Wolf-Rider", seat="A", zone="graveyard", ref="elf-big")
        elf_small = self.add(game.engine, "Elvish Mystic", seat="A", zone="graveyard", ref="elf-small")
        self.checkpoint(game)
        start_life = game.state.players["A"].life

        # ETB trigger resolution: 4/6 Elf returns to hand, gains 4 life
        followup_etb = owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("A", elf_big))
        self.assertEqual(
            followup_etb.effects,
            (FrozenMap({"op": "life", "player": "$controller", "delta": 4}),),
        )
        self.assertEqual(elf_big.zone, "hand")
        self.assertIn(elf_big.object_id, game.state.players["A"].zones["hand"])
        self._apply_followup(game, "A", followup_etb)
        self.assertEqual(game.state.players["A"].life, start_life + 4)

        # Attack trigger resolution: 1/1 Elf returns to hand, gains 1 life
        followup_atk = owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("A", elf_small))
        self.assertEqual(
            followup_atk.effects,
            (FrozenMap({"op": "life", "player": "$controller", "delta": 1}),),
        )
        self.assertEqual(elf_small.zone, "hand")
        self._apply_followup(game, "A", followup_atk)
        self.assertEqual(game.state.players["A"].life, start_life + 5)

    def test_kindred_noncreature_zero_and_negative_power_clamp_to_zero(self) -> None:
        game = self.session(80501002)
        kindred = self.add(game.engine, "Elvish Promenade", seat="A", zone="graveyard", ref="elf-kindred")
        zero_elf = self.add(game.engine, "Incubation Druid", seat="A", zone="graveyard", ref="elf-zero")
        neg_elf = self.add(game.engine, "Elvish Mystic", seat="A", zone="graveyard", ref="elf-neg")
        neg_elf.annotations["continuous_power"] = -3
        self.checkpoint(game)
        start_life = game.state.players["A"].life

        for card in (kindred, zero_elf, neg_elf):
            with self.subTest(card=card.ref):
                followup = owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("A", card))
                self.assertEqual(followup.effects, ())
                self.assertEqual(card.zone, "hand")
                self._apply_followup(game, "A", followup)
                self.assertEqual(game.state.players["A"].life, start_life)

    def test_non_subtype_fizzle_and_return_none_gain_no_life(self) -> None:
        game = self.session(80501003)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="non-elf-bear")
        elf = self.add(game.engine, "Armored Wolf-Rider", seat="A", zone="graveyard", ref="elf-fizzle")
        elf_mut = self.add(game.engine, "Elvish Mystic", seat="A", zone="graveyard", ref="elf-mut")
        self.checkpoint(game)
        start_life = game.state.players["A"].life
        before_hash = authoritative_state_hash(game.state)

        # Non-subtype card: no move, no life gain
        bad_intent = self._make_intent("A", bear, subtype="elf")
        followup_bear = owner.commit_subtype_gy_return_power_life(game.engine, bad_intent)
        self.assertEqual(followup_bear.effects, ())
        self.assertEqual(bear.zone, "graveyard")
        self.assertEqual(game.state.players["A"].life, start_life)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Fizzle: card leaves graveyard before resolution -> snapshot mismatch -> no return, no life
        stale_snapshot = self._snapshot(elf)
        game.engine.move_card(elf.object_id, "exile", reason="exiled in response")
        fizzle_intent = owner.ReturnGraveyardCardSubtypePowerLifeIntent(
            actor="A",
            object_ref=elf.ref,
            reason="fizzle",
            target_snapshot=stale_snapshot,
            subtype="elf",
        )
        hash_after_exile = authoritative_state_hash(game.state)
        followup_fizzle = owner.commit_subtype_gy_return_power_life(game.engine, fizzle_intent)
        self.assertEqual(followup_fizzle.effects, ())
        self.assertEqual(elf.zone, "exile")
        self.assertEqual(game.state.players["A"].life, start_life)
        self.assertEqual(authoritative_state_hash(game.state), hash_after_exile)

        # Mutation check: if return_graveyard_card_to_owner_hand returns None, NO life follow-up emitted
        with patch.object(return_to_hand, "return_graveyard_card_to_owner_hand", return_value=None):
            followup_mut = owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("A", elf_mut))
        self.assertEqual(followup_mut.effects, ())
        self.assertEqual(game.state.players["A"].life, start_life)

    def test_life_gain_prohibition_and_replacement_effects(self) -> None:
        # Prohibition: opponent's Erebos, God of the Dead prevents seat A from gaining life
        game_prohib = self.session(80501004)
        elf_a = self.add(game_prohib.engine, "Armored Wolf-Rider", seat="A", zone="graveyard", ref="elf-prohib")
        self.add(game_prohib.engine, "Erebos, God of the Dead", seat="B", ref="erebos-b")
        self.checkpoint(game_prohib)
        start_life_a = game_prohib.state.players["A"].life
        followup_a = owner.commit_subtype_gy_return_power_life(game_prohib.engine, self._make_intent("A", elf_a))
        self.assertEqual(elf_a.zone, "hand")
        self.assertEqual(followup_a.effects, (FrozenMap({"op": "life", "player": "$controller", "delta": 4}),))
        self._apply_followup(game_prohib, "A", followup_a)
        self.assertEqual(game_prohib.state.players["A"].life, start_life_a)

        # Replacement: seat A's Boon Reflection doubles 4 life gain to 8
        game_repl = self.session(80501005)
        elf_r = self.add(game_repl.engine, "Armored Wolf-Rider", seat="A", zone="graveyard", ref="elf-repl")
        self.add(game_repl.engine, "Boon Reflection", seat="A", ref="boon-a")
        self.checkpoint(game_repl)
        start_life_r = game_repl.state.players["A"].life
        followup_r = owner.commit_subtype_gy_return_power_life(game_repl.engine, self._make_intent("A", elf_r))
        self.assertEqual(elf_r.zone, "hand")
        self._apply_followup(game_repl, "A", followup_r)
        self.assertEqual(game_repl.state.players["A"].life, start_life_r + 8)

    def test_multiplayer_rollback_privacy_and_replay(self) -> None:
        game = self.session(80501006)
        elf_a = self.add(game.engine, "Armored Wolf-Rider", seat="A", zone="graveyard", ref="elf-mp-a")
        elf_b = self.add(game.engine, "Elvish Mystic", seat="B", zone="graveyard", ref="elf-mp-b")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        # Seat A cannot return seat B's graveyard Elf; state hash stays identical
        with self.assertRaises(return_to_hand.ReturnToHandError):
            owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("A", elf_b))
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(elf_b.zone, "graveyard")

        # Seat B cannot act on seat A's card
        with self.assertRaises(return_to_hand.ReturnToHandError):
            owner.commit_subtype_gy_return_power_life(game.engine, self._make_intent("B", elf_a))
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Replay(load=True) matches exact checkpoint state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
