from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune import object_query
from quorune.champion_model import ChampionSpec, champion_candidates
from quorune.compiler.champion_templates import champion_spec
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.damage_source import DamageSourceSnapshot
from quorune.errors import GameRuleError
from quorune.mana_undo import ReversibleManaActivation
from quorune.model import GameConfig, GameState, PlayerState, StackItem
from quorune.object_query import ObjectDescription, ObjectQuerySpec, query_objects
from quorune.public_zone_moves import (
    PublicZoneDestination,
    PublicZoneMoveSetSpec,
    PublicZoneOrigin,
    PublicZoneRelationAxis,
    select_public_zone_move_objects,
)
from quorune.stack_spell_targeting import StackSpellTargetPredicate
from quorune.target_source import (
    TARGETING_SOURCE_CONTEXT,
    capture_targeting_source,
    stack_targeting_source,
)
from tests.test_object_domains import card, facts


class LiveDescriptionTests(TestCase):
    def test_stack_predicate_requires_live_item_and_matching_category(self):
        mixed = StackSpellTargetPredicate.STACK_CONTROLLED_PERMANENT
        spells = StackSpellTargetPredicate.CREATURE
        for kind, category in (
            ("activated_ability", "ability"), ("triggered_ability", "ability"),
            ("spell", "spell"), ("spell_copy", "spell"),
        ):
            with self.subTest(kind=kind):
                item = StackItem(
                    "s", "S", kind, "B", "Namesake",
                    card_object_id="spell" if category == "spell" else None,
                )
                replay = StackItem.from_dict(item.to_dict())
                self.assertTrue(mixed.accepts_item(item, category, stack=[item]))
                self.assertTrue(mixed.accepts_item(replay, category, stack=[replay]))
                self.assertFalse(mixed.accepts_item(item, category, stack=[replay]))
                self.assertFalse(mixed.accepts_item(item, category, stack=[]))
                other = "ability" if category == "spell" else "spell"
                self.assertFalse(mixed.accepts_item(item, other, stack=[item]))
                self.assertEqual(spells.accepts_item(item, category, stack=[item]), category == "spell")
        for foreign in (PlayerState("C", "Namesake"), card("c", "battlefield"),
                        StackItem("s", "S", "special_action", "C", "Namesake")):
            self.assertFalse(mixed.accepts_item(foreign, "ability", stack=[foreign]))

    def test_graveyard_card_selection_filters_before_apnap_and_rechecks_zone(self):
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",)),
            origin=PublicZoneOrigin.GRAVEYARD,
            destination=PublicZoneDestination.EXILE,
            relation_axis=PublicZoneRelationAxis.OWNER,
        )
        cards = [card(str(i), "graveyard", seat=seat) for i, seat in enumerate("ABCDABCD")]
        excluded = (
            facts(card("t", "graveyard", "token")),
            facts(card("c", "graveyard", "card_copy")),
            facts(card("h", "graveyard", seat="A"), known=False),
            facts(card("g", "hand", seat="B")),
        )

        def selected():
            rows = (*excluded, *(facts(value) for value in reversed(cards)))
            result = select_public_zone_move_objects(
                rows, spec, actor="A", active_seats="ABCD", apnap_order="CDAB",
            )
            return tuple(row.object_id for row in result)

        order = ("2", "6", "3", "7", "0", "4", "1", "5")
        self.assertEqual(selected(), order)
        with patch.object(object_query, "_quorune_rules_native", None):
            self.assertEqual(selected(), order)
        checkpoint = cards[2].to_dict()
        cards[2].zone = "exile"
        cards[2].zone_change_counter += 1
        self.assertEqual(selected(), order[1:])
        cards[2] = type(cards[2]).from_dict(checkpoint)
        self.assertEqual(selected(), order)

    def test_graveyard_filter_does_not_remove_battlefield_tokens(self):
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            origin=PublicZoneOrigin.BATTLEFIELD,
            destination=PublicZoneDestination.EXILE,
        )
        token = facts(card("elf", "battlefield", "token", "D"))
        self.assertEqual(select_public_zone_move_objects(
            [facts(card("x", "graveyard")), token], spec, actor="B",
            active_seats="ABCD", apnap_order="ABCD",
        ), (token,))

    def test_graveyard_ability_uses_captured_identity_without_reading_namesake(self):
        source = card("origin", "graveyard", seat="C")
        namesake = card("other", "graveyard", seat="D")
        reads = []

        def characteristics(value):
            reads.append(value.object_id)
            return {"type_line": "Creature — Elf"}

        host = SimpleNamespace(
            state=SimpleNamespace(cards={source.object_id: source, namesake.object_id: namesake}),
            _effective_card_data=characteristics,
        )
        item = StackItem(
            "s", "S", "activated_ability", "B", "Namesake", source_object_id=source.object_id,
            context={"source_logical_object_id": source.logical_object_id},
        )
        original = stack_targeting_source(host, item)
        self.assertEqual(original.source_controller, "C")
        self.assertEqual(original.logical_object_id, source.logical_object_id)
        self.assertEqual(reads, ["origin"])
        binding = capture_targeting_source(host, source)
        reads.clear()
        host.state.cards[source.object_id] = namesake
        self.assertIsNone(stack_targeting_source(host, item).card_types)
        host.state.cards[source.object_id] = source
        source.zone = "exile"
        source.zone_change_counter += 1
        self.assertIsNone(stack_targeting_source(host, item).card_types)
        item.context[TARGETING_SOURCE_CONTEXT] = binding.to_dict()
        replay = StackItem.from_dict(item.to_dict())
        self.assertEqual(stack_targeting_source(host, replay), original)
        legacy = StackItem.from_dict(item.to_dict())
        legacy.context.pop("source_logical_object_id")
        self.assertEqual(stack_targeting_source(host, legacy), original)
        replay.context["source_logical_object_id"] = source.logical_object_id
        with self.assertRaises(GameRuleError):
            stack_targeting_source(host, replay)
        self.assertEqual(reads, [])

    def test_champion_lowers_unqualified_descriptions_before_choice_and_replay(self):
        source = facts(card("origin", "battlefield"))
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        elf = facts(card("elf", "battlefield", "token"))
        dwarf = facts(card("dwarf", "battlefield"), subtype="dwarf")
        rows = (
            source, elf, dwarf, facts(card("private", "hand"), known=False),
            facts(card("other", "battlefield", seat="B")), facts(card("dead", "graveyard")),
        )
        for subject, expected in (
            ("an Elf", (elf,)), ("a creature", (dwarf, elf)), ("an Elf or Dwarf", (dwarf, elf)),
        ):
            with self.subTest(subject=subject):
                compiled = champion_spec("Champion " + subject)
                self.assertEqual(compiled.predicate.zones, ("battlefield",))
                restored = ChampionSpec.from_dict(compiled.to_dict())
                for spec in (compiled, restored):
                    self.assertEqual(champion_candidates(
                        rows, spec=spec, actor="A", source=identity,
                    ), expected)
        self.assertIsNone(champion_spec("Champion an Elf card in your graveyard"))

    def test_stack_rollback_rejects_stale_item_and_preserves_private_hands(self):
        seats = list("ABCD")
        players = {seat: PlayerState(seat, seat) for seat in seats}
        cards = {seat: card(seat, "hand", seat=seat) for seat in seats}
        for seat in seats:
            players[seat].zones["hand"].append(seat)
        state = GameState("stack-rollback", GameConfig(), players, cards, {}, {}, seats, None, None)
        item = StackItem("s", "S", "triggered_ability", "C", "Namesake")
        state.stack.append(item)
        predicate = StackSpellTargetPredicate.STACK_CONTROLLED_PERMANENT
        checkpoint = item.to_dict()
        private = {seat: cards[seat].to_dict() for seat in seats}
        with state.rollback_snapshot() as rollback:
            state.stack.clear()
            self.assertFalse(predicate.accepts_item(item, "ability", stack=state.stack))
            restored = rollback.stack[0]
            self.assertEqual(restored.to_dict(), checkpoint)
            self.assertTrue(predicate.accepts_item(restored, "ability", stack=rollback.stack))
            replay = rollback.transaction_snapshot()
            replay.stack[0] = StackItem.from_dict(checkpoint)
            self.assertFalse(predicate.accepts_item(restored, "ability", stack=replay.stack))
            self.assertTrue(predicate.accepts_item(replay.stack[0], "ability", stack=replay.stack))
            for snapshot in (state, rollback, replay):
                for seat in seats:
                    self.assertEqual(snapshot.players[seat].zones["hand"], [seat])
                    self.assertEqual(snapshot.cards[seat].to_dict(), private[seat])

    def test_damage_and_mana_record_replay_pins_the_original_source(self):
        damage = card("original", "exile", seat="D")
        activation = card("mana", "battlefield", seat="C")
        records = (
            (damage, DamageSourceSnapshot(
                damage.ref, damage.object_id, damage.logical_object_id, "B", damage.owner,
                zone=damage.zone, types=("creature",),
            )),
            (activation, ReversibleManaActivation(
                activation.object_id, activation.logical_object_id, activation.ref,
                "produce", (("G", 1),), 1, "main", "main", 0,
            )),
        )
        for source, record in records:
            with self.subTest(origin=type(record).__name__):
                original = facts(source)
                private = facts(source, known=False)
                namesake = facts(card("other", source.zone))
                source.zone_change_counter += 1
                rows = (private, namesake, facts(source), original)
                replay = type(record).from_dict(record.to_dict())
                for captured in (record, replay):
                    description = ObjectDescription.for_source(
                        ObjectQuerySpec(types_all=("creature",)), captured,
                    )
                    self.assertEqual(query_objects(rows, description), (original,))
                    self.assertEqual(query_objects(rows[:-1], description), ())
