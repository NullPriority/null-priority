"""B7-w8 live verification tests for CR 609 (Effects) and CR 407 (Ante)."""
from __future__ import annotations

from dataclasses import replace
import unittest
from unittest.mock import patch

from common import load_assets, make_session
from quorune.block_as_though_model import (
    BlockAsThoughAssumptions,
    BlockAsThoughPermission,
)
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.errors import GameRuleError
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
from quorune.model import CardInstance, GameConfig
from quorune.object_query import (
    ObjectDescription,
    ObjectQueryResult,
    ObjectQuerySpec,
    query_objects,
)
from quorune.record import authoritative_state_hash
from quorune.rules.block_as_though import (
    _BlockGrant,
    _resolve_block_grants,
    blocker_tap_allows_block,
    current_block_as_though_assumptions,
)
from quorune.session import CommanderSession
from session_fixture_support import teardown_prepared_rules_cls


def _combatant(*keywords: str) -> CombatantEvasionCharacteristics:
    return CombatantEvasionCharacteristics(
        frozenset(keywords),
        frozenset(),
        frozenset({"creature"}),
        2,
    )


def _evasion_allowed(
    assumptions: BlockAsThoughAssumptions,
    attacker_keywords: frozenset[str] = frozenset(),
    blocker_keywords: frozenset[str] = frozenset(),
) -> bool:
    attack_kw, block_kw = assumptions.keywords(attacker_keywords, blocker_keywords)
    return combat_evasion_verdict(_combatant(*attack_kw), _combatant(*block_kw), frozenset()).allowed


class RulesB7W8Cr609And407Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        teardown_prepared_rules_cls(cls)

    def _make_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        return session.engine

    def test_b7w8_609_4_block_as_though_preserves_state_and_rejects_invalid_scopes(self) -> None:
        shadow_only = _combatant("shadow")
        ignore_shadow = BlockAsThoughAssumptions(attacker_without_shadow=True)
        pretend_shadow = BlockAsThoughAssumptions(blocker_with_shadow=True)

        # Positive: each assumption allows blocking a shadow attacker under its own wording.
        self.assertTrue(_evasion_allowed(ignore_shadow, frozenset({"shadow"})))
        self.assertTrue(_evasion_allowed(pretend_shadow, frozenset({"shadow"})))

        # Negative: real blocker shadow prevents blocking non-shadow; ignore_shadow does not remove blocker's shadow.
        self.assertFalse(_evasion_allowed(ignore_shadow, frozenset({"shadow"}), frozenset({"shadow"})))
        self.assertFalse(_evasion_allowed(pretend_shadow, frozenset(), frozenset({"shadow"})))
        self.assertTrue(_evasion_allowed(pretend_shadow, frozenset({"shadow"}), frozenset({"shadow"})))

        # Interaction: underlying combatant facts are unchanged by hypothetical evaluation.
        self.assertEqual(frozenset({"shadow"}), shadow_only.keywords)
        self.assertFalse(_evasion_allowed(BlockAsThoughAssumptions(), frozenset({"shadow"})))

        # Negative: closed schema/scope/assumption validation fails closed.
        for scope, assumption in (
            ("global", "attacker_without_shadow"),
            ("self", "flying"),
            ("attached_blocker", "untapped"),
        ):
            with self.assertRaises(ValueError):
                BlockAsThoughPermission(scope, assumption)
        with self.assertRaises(ValueError):
            BlockAsThoughPermission("self", "attacker_without_shadow", schema_version=2)
        with self.assertRaises(ValueError):
            BlockAsThoughAssumptions(untapped=1)  # type: ignore[arg-type]

    def test_b7w8_609_4_current_block_assumptions_gate_on_zone_phasing_and_attachment(self) -> None:
        engine = self._make_engine(6094001, players=2)
        aura = CardInstance("b7w8-aura", "B7A", "m-aura", "Web", "A", "A", "battlefield")
        blocker = CardInstance("b7w8-blk", "B7B", "m-blk", "Bear", "A", "A", "battlefield")
        dragon = CardInstance("b7w8-drg", "B7D", "m-drg", "Dragon", "B", "B", "battlefield")
        aura.attached_to = blocker.object_id
        blocker.attachments.append(aura.object_id)
        for card in (aura, blocker, dragon):
            engine.state.cards[card.object_id] = card

        fragments = {
            aura.object_id: (BlockAsThoughPermission("attached_blocker", "attacker_without_shadow"),),
            blocker.object_id: (BlockAsThoughPermission("self", "reach_against_dragons"),),
        }
        dragon_data = {"type_line": "Creature — Dragon"}
        before = authoritative_state_hash(engine.state)

        with (
            patch.object(
                engine,
                "_effective_ability_fragments",
                side_effect=lambda card: fragments.get(card.object_id, ()),
            ),
            patch.object(engine, "_effective_card_data", return_value=dragon_data),
        ):
            # Positive: attached aura + self Dragon-reach apply simultaneously without mutating state.
            observed = current_block_as_though_assumptions(engine, blocker, dragon)
            self.assertEqual(
                BlockAsThoughAssumptions(attacker_without_shadow=True, reach_against_dragons=True),
                observed,
            )
            self.assertEqual(before, authoritative_state_hash(engine.state))

            # Negative: non-Dragon attacker does not grant reach_against_dragons.
            dragon_data["type_line"] = "Creature — Drake"
            self.assertEqual(
                BlockAsThoughAssumptions(attacker_without_shadow=True, reach_against_dragons=False),
                current_block_as_though_assumptions(engine, blocker, dragon),
            )
            dragon_data["type_line"] = "Creature — Dragon"

            # Negative: phased-out source contributes nothing.
            aura.phased_out = True
            self.assertFalse(current_block_as_though_assumptions(engine, blocker, dragon).attacker_without_shadow)
            aura.phased_out = False

            # Negative: broken reciprocal attachment contributes nothing.
            blocker.attachments.clear()
            self.assertFalse(current_block_as_though_assumptions(engine, blocker, dragon).attacker_without_shadow)
            blocker.attachments.append(aura.object_id)

            # Negative: off-battlefield source contributes nothing.
            aura.zone = "graveyard"
            self.assertFalse(current_block_as_though_assumptions(engine, blocker, dragon).attacker_without_shadow)

    def test_b7w8_609_4_mana_spending_permission_keeps_cost_and_actual_spend_separate(self) -> None:
        ordinary = ManaSpendingPolicy(frozenset())
        any_color = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_COLOR}))
        white_as_red = ManaSpendingPolicy(frozenset({ManaSpendingMode.WHITE_AS_RED}))
        pool = {"W": 2, "C": 1}
        cost = {"R": 2}

        # Negative: ordinary policy rejects paying red with white.
        with self.assertRaises(ValueError):
            ordinary.pay(pool, cost, {"W": 2})

        # Positive: WHITE_AS_RED pays cost using W, leaves C intact, and preserves declared cost and actual spent units.
        remaining, spent = white_as_red.pay(pool, cost, {"W": 2})
        self.assertEqual({"C": 1}, {k: v for k, v in remaining.items() if v})
        self.assertEqual({"W": 2}, {k: v for k, v in spent.items() if v})
        self.assertEqual({"R": 2}, cost)
        self.assertEqual({"W": 2, "C": 1}, pool)

        # Negative: ANY_COLOR does not allow spending colored mana G for a colorless C requirement.
        with self.assertRaises(ValueError):
            any_color.pay({"G": 2}, {"C": 2}, {"G": 2})
        # Positive: ANY_COLOR does allow spending C for a colored requirement G while keeping actual spend as C.
        rem_ac, spent_ac = any_color.pay({"C": 2}, {"G": 2}, {"C": 2})
        self.assertEqual({}, {k: v for k, v in rem_ac.items() if v})
        self.assertEqual({"C": 2}, {k: v for k, v in spent_ac.items() if v})

    def test_b7w8_609_4a_block_grant_least_closure_composes_and_rejects_cycles(self) -> None:
        tap_grant = BlockAsThoughPermission("controlled_tapped_blocker", "untapped")
        shadow_grant = BlockAsThoughPermission("self", "blocker_with_shadow")
        cycle = [
            _BlockGrant(tap_grant, requires="blocker_with_shadow"),
            _BlockGrant(shadow_grant, requires="untapped"),
        ]

        # Negative: mutual cycle with no independent seed yields nothing regardless of order.
        for ordered in (cycle, list(reversed(cycle))):
            self.assertEqual(BlockAsThoughAssumptions(), _resolve_block_grants(ordered))
            # Positive: adding one independent seed unlocks both conditions via least closure.
            self.assertEqual(
                BlockAsThoughAssumptions(untapped=True, blocker_with_shadow=True),
                _resolve_block_grants([*ordered, _BlockGrant(tap_grant)]),
            )

        # Interaction: two hypothetical conditions compose without hiding flying.
        both = BlockAsThoughAssumptions(attacker_without_shadow=True, blocker_with_shadow=True)
        self.assertTrue(_evasion_allowed(both, frozenset({"shadow"})))
        self.assertFalse(_evasion_allowed(both, frozenset({"shadow", "flying"})))
        self.assertTrue(
            _evasion_allowed(
                BlockAsThoughAssumptions(attacker_without_shadow=True, reach_against_dragons=True),
                frozenset({"shadow", "flying"}),
            )
        )

    def test_b7w8_609_4a_composed_shadow_and_tap_permissions_on_live_engine_state(self) -> None:
        engine = self._make_engine(6094002, players=3)
        giver = CardInstance("b7w8-giver", "B7G", "m-giver", "Masako Proxy", "A", "A", "battlefield")
        blocker = CardInstance("b7w8-dryad", "B7Y", "m-dryad", "Dryad Proxy", "A", "A", "battlefield")
        blocker.tapped = True
        other = CardInstance("b7w8-other", "B7O", "m-other", "Other Dryad", "C", "C", "battlefield")
        other.tapped = True
        attacker = CardInstance("b7w8-atk", "B7K", "m-atk", "Shadow Attacker", "B", "B", "battlefield")
        for card in (giver, blocker, other, attacker):
            engine.state.cards[card.object_id] = card

        fragments = {
            giver.object_id: (BlockAsThoughPermission("controlled_tapped_blocker", "untapped"),),
            blocker.object_id: (BlockAsThoughPermission("self", "blocker_with_shadow"),),
            other.object_id: (BlockAsThoughPermission("self", "blocker_with_shadow"),),
        }
        before = authoritative_state_hash(engine.state)

        with patch.object(
            engine,
            "_effective_ability_fragments",
            side_effect=lambda card: fragments.get(card.object_id, ()),
        ):
            # Positive: A's tapped blocker satisfies `untapped` via giver, enabling `blocker_with_shadow` too.
            self.assertTrue(blocker_tap_allows_block(engine, blocker))
            self.assertEqual(
                BlockAsThoughAssumptions(untapped=True, blocker_with_shadow=True),
                current_block_as_though_assumptions(engine, blocker, attacker),
            )
            # Negative: C's tapped blocker cannot borrow A's giver, so neither grant activates.
            self.assertFalse(blocker_tap_allows_block(engine, other))
            self.assertEqual(
                BlockAsThoughAssumptions(),
                current_block_as_though_assumptions(engine, other, attacker),
            )
            # Replay/non-mutation: actual tapped state and authoritative state hash are unchanged.
            self.assertTrue(blocker.tapped)
            self.assertTrue(other.tapped)
            self.assertEqual(before, authoritative_state_hash(engine.state))

            # Interaction: removing the seed revokes both grants cleanly.
            giver.phased_out = True
            self.assertEqual(
                BlockAsThoughAssumptions(),
                current_block_as_though_assumptions(engine, blocker, attacker),
            )

    def test_b7w8_609_2_object_description_for_effect_defaults_to_battlefield_and_hides_unknown(self) -> None:
        perm = ObjectQueryResult(
            object_id="p1",
            ref="p1",
            printed_name="Perm",
            owner="A",
            controller="A",
            zone="battlefield",
            colors=("R",),
            known_to_actor=True,
        )
        grave = replace(perm, object_id="g1", ref="g1", zone="graveyard", controller=None)
        hidden = replace(perm, object_id="h1", ref="h1", zone="battlefield", known_to_actor=False)

        spec = ObjectQuerySpec(colors_any=("R",))
        default_desc = ObjectDescription.for_effect(spec)
        explicit_desc = ObjectDescription.for_effect(replace(spec, zones=("graveyard",)))

        # Default scope selects only known battlefield objects; explicit zone overrides default.
        self.assertEqual((perm,), query_objects((perm, grave, hidden), default_desc))
        self.assertEqual((grave,), query_objects((perm, grave, hidden), explicit_desc))

    def test_b7w8_407_ante_profile_and_move_fail_closed_without_state_mutation(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile 'ante'"):
            CommanderSession.create(
                self.db,
                {"A": self.mishra, "B": self.zimone},
                first_player="A",
                config=GameConfig(profile="ante", seed=40799),
            )

        engine = self._make_engine(40798, players=2)
        self.assertTrue(all("ante" not in p.zones for p in engine.state.players.values()))
        card = next(c for c in engine.state.cards.values() if c.owner == "A" and c.zone == "library")
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "Unsupported destination ante"):
            engine.move_card(card.object_id, "ante")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("library", card.zone)


if __name__ == "__main__":
    unittest.main()
