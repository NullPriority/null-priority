"""Real-engine E2E catalog-action suite for fixed modal closed-effect programs.

Primary cards:
- Avengers Disassembled (34493cf5-7586-48ef-806d-57273b2ab034)
  * Choose one or both —
    • Avengers Disassembled deals 3 damage to each creature.
    • Destroy target land. Its controller may search their library for a basic
      land card, put it onto the battlefield tapped, then shuffle.
- Impossible Choice (e277ed07-2113-4465-a45c-a64490814c1d)
  * Choose one —
    • Surgical Separation — Destroy target creature. Its controller creates
      two 1/1 red Officer creature tokens.
    • Remain Fused — You draw two cards and each player loses 2 life.

Zero new capabilities are added; both cards compile solely through existing
trusted rules capabilities.
"""

from __future__ import annotations

from copy import deepcopy
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.closed_effect_program_shapes import (
    closed_effect_program_runtime_dependencies,
)
from quorune.rules.modal_node_capabilities import (
    fixed_modal_capability_dependencies,
)
from quorune.turn_step_owner import TURN_STEPS


AVENGERS_NAME = "Avengers Disassembled"
AVENGERS_ORACLE_ID = "34493cf5-7586-48ef-806d-57273b2ab034"
IMPOSSIBLE_CHOICE_NAME = "Impossible Choice"
IMPOSSIBLE_CHOICE_ORACLE_ID = "e277ed07-2113-4465-a45c-a64490814c1d"
TARGET_CONTROLLER_CAP = "resolution.target_controller_information"


def _registry_without_capability(capability_id: str) -> CapabilityRegistry:
    raw_registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    document = deepcopy(raw_registry)
    next(
        row for row in document["capabilities"] if row.get("id") == capability_id
    ).update(status="blocked", blockers=["withdrawn for negative test"])
    return CapabilityRegistry(document)


class FixedModalClosedProgramsE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Fixed Modal Closed Programs E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 15),
                DeckEntry("Swamp", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _grant_main_priority(
        self,
        game,
        seat: str,
        *,
        mana: dict[str, int] | None = None,
    ) -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        if mana is not None:
            player = engine.state.players[seat]
            for color in ("W", "U", "B", "R", "G", "C"):
                player.mana_pool[color] = 0
            player.mana_pool.update(mana)
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _add_hidden_sentinel(self, game, seat: str, card_name: str, zone: str, slug: str, tag: str) -> str:
        sentinel_ref = make_unique_sentinel(slug, tag)
        card = self.add(game.engine, card_name, seat=seat, zone=zone, ref=sentinel_ref)
        card.known_to = [seat] if zone == "hand" else []
        card.revealed_to = []
        return sentinel_ref

    def _assert_sentinel_private(self, game, owner: str, sentinel_ref: str, *, hide_from_owner: bool = False) -> None:
        principals = [
            f"pilot:{seat}"
            for seat in game.engine.seats
            if hide_from_owner or seat != owner
        ]
        principals.append("spectator")
        assert_sentinel_hidden(self, game, sentinel_ref, principals)

    def _assert_replay_hash(self, game) -> None:
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )

    def _cast_modal_from_legal_actions(
        self,
        game,
        seat: str,
        card_ref: str,
        *,
        modes: list[str],
        targets: list[str] | None = None,
    ) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == card_ref,
        )
        self.assertIsNotNone(action, f"Expected legal cast action for {card_ref!r}")
        payload: dict = {
            "action_id": action["id"],
            "modes": modes,
            "pay": "auto",
        }
        if targets is not None:
            payload["targets"] = targets
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, res.summary)
        return action

    def _pass_priority_until_prompt_or_empty(self, game, *, max_steps: int = 40) -> tuple[str | None, dict | None]:
        for _ in range(max_steps):
            if not game.state.stack and not game.state.pending_decision:
                return None, None
            principals = list(game.pending_principals())
            self.assertTrue(principals, "Game stalled with non-empty stack and no pending principals")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            if decision.get("kind") == "priority":
                if not game.state.stack:
                    return None, None
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            return principal, decision
        self.fail("Stack did not settle or prompt within max_steps")

    def _battlefield_refs(self, game, *, controller: str | None = None) -> list[str]:
        return [
            card.ref
            for card in game.state.cards.values()
            if card.zone == "battlefield" and (controller is None or card.controller == controller)
        ]

    def test_fixed_modal_closed_programs_compile_exact_and_fail_closed(self) -> None:
        avengers = require_catalog_card(self, self.db, AVENGERS_NAME)
        impossible = require_catalog_card(self, self.db, IMPOSSIBLE_CHOICE_NAME)
        self.assertEqual(avengers.oracle_id, AVENGERS_ORACLE_ID)
        self.assertEqual(impossible.oracle_id, IMPOSSIBLE_CHOICE_ORACLE_ID)

        for record in (avengers, impossible):
            for profile in ("traditional", "commander_duel", "commander_review"):
                with self.subTest(card=record.name, profile=profile):
                    ir = compile_oracle_card(
                        record,
                        capability_registry=self.registry,
                        capability_profile=profile,
                    )
                    self.assertEqual(ir.status, "exact", ir.material_residuals)
                    self.assertEqual(ir.material_residuals, ())
                    self.assertTrue(ir.faces[0].nodes[0].exact)
                    self.assertIn(
                        TARGET_CONTROLLER_CAP,
                        ir.faces[0].nodes[0].capability_dependencies,
                    )

                    program = compile_card_program(
                        self.db,
                        record,
                        capability_registry=self.registry,
                        capability_profile=profile,
                        trust_level="trusted",
                    )
                    self.assertEqual(program.residuals, ())
                    self.assertTrue(program.trust_closure["trusted"])
                    self.assertTrue(program.trust_closure["strict_capability_ready"])
                    self.assertEqual(program.trust_closure["blockers"], [])
                    for ability in program.abilities:
                        sp = ability.semantic_program if hasattr(ability, "semantic_program") else ability
                        runtime_deps = closed_effect_program_runtime_dependencies(sp)
                        self.assertEqual(
                            set(sp.capability_dependencies),
                            set(runtime_deps),
                        )

        # Negative: withdrawing resolution.target_controller_information fails closed.
        reduced = _registry_without_capability(TARGET_CONTROLLER_CAP)
        for record in (avengers, impossible):
            with self.subTest(withdrawn=record.name):
                ir = compile_oracle_card(
                    record,
                    capability_registry=reduced,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")

        # Negative: preceding targeted branch in a nonrepeating modal schema must fail closed
        # because unrebased target_controller_information indices would point at target 0.
        av_ir = compile_oracle_card(
            avengers,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        bad_nonrepeating = deepcopy(dict(av_ir.faces[0].nodes[0].target_schema))
        bad_nonrepeating["modes"]["mode_1"]["groups"] = [
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "id": "mode_1_target_1",
            }
        ]
        self.assertEqual(
            (),
            fixed_modal_capability_dependencies(
                effects=(),
                target_schema=bad_nonrepeating,
                mechanics=av_ir.faces[0].nodes[0].mechanics,
            ),
        )

        # Negative: replacing create_token with draw in Impossible Choice mode_1 fails closed.
        ic_ir = compile_oracle_card(
            impossible,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        bad_choice = deepcopy(dict(ic_ir.faces[0].nodes[0].target_schema))
        bad_choice["modes"]["mode_1"]["effects"][1] = {
            "op": "draw",
            "player": {"kind": "target_controller_information", "schema_version": 1, "index": 0},
            "count": 1,
            "private": True,
        }
        self.assertEqual(
            (),
            fixed_modal_capability_dependencies(
                effects=(),
                target_schema=bad_choice,
                mechanics=ic_ir.faces[0].nodes[0].mechanics,
            ),
        )

        # Negative: mutated wording fails closed.
        for record, old, new in (
            (
                avengers,
                "Its controller may search their library for a basic land card, put it onto the battlefield tapped, then shuffle.",
                "Its controller may search their library for a basic land card, put it onto the battlefield tapped with a shield counter on it, then shuffle.",
            ),
            (
                impossible,
                "Its controller creates two 1/1 red Officer creature tokens.",
                "Its controller creates two 1/1 red Officer creature tokens with double strike and horsemanship.",
            ),
        ):
            with self.subTest(mutated=record.name):
                mutated = deepcopy(record)
                object.__setattr__(mutated, "oracle_text", record.oracle_text.replace(old, new))
                ir = compile_oracle_card(
                    mutated,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")

    def test_avengers_disassembled_mode_1_damage_and_rollback(self) -> None:
        require_catalog_card(self, self.db, AVENGERS_NAME)
        small = require_catalog_card(self, self.db, "Isamaru, Hound of Konda")
        tough = require_catalog_card(self, self.db, "Stingerfling Spider")
        game = self.session(94829001)

        spell = self.add(game.engine, AVENGERS_NAME, seat="A", zone="hand", ref="ad-m1")
        hound = self.add(game.engine, small.name, seat="B", zone="battlefield", ref="b-hound")
        giant = self.add(game.engine, tough.name, seat="B", zone="battlefield", ref="b-giant")
        b_land = self.add(game.engine, "Mountain", seat="B", zone="battlefield", ref="b-land-m1")
        sentinel = self._add_hidden_sentinel(game, "B", "Swamp", "hand", "avengers-m1", "opp-hand")

        packet = self._grant_main_priority(game, "A", mana={"C": 1, "R": 2})
        cast_action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
        )
        self.assertIsNotNone(cast_action)

        # Negative rollback control: empty modes list is rejected without mutating state.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": cast_action["id"], "modes": [], "pay": "auto"}),
        )

        self._cast_modal_from_legal_actions(game, "A", spell.ref, modes=["mode_1"])
        principal, decision = self._pass_priority_until_prompt_or_empty(game)
        self.assertIsNone(principal, f"Unexpected prompt: {decision!r}")

        self.assertEqual(game.state.cards[hound.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[giant.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[giant.object_id].marked_damage, 3)
        self.assertEqual(game.state.cards[b_land.object_id].zone, "battlefield")
        self._assert_sentinel_private(game, "B", sentinel)
        self._assert_replay_hash(game)

    def test_avengers_disassembled_both_modes_search_accept_and_decline(self) -> None:
        require_catalog_card(self, self.db, AVENGERS_NAME)
        small = require_catalog_card(self, self.db, "Isamaru, Hound of Konda")
        for accept in (True, False):
            with self.subTest(accept=accept):
                game = self.session(94829010 + int(accept))
                spell = self.add(game.engine, AVENGERS_NAME, seat="A", zone="hand", ref="ad-both")
                hound = self.add(game.engine, small.name, seat="B", zone="battlefield", ref="b-hound")
                b_land = self.add(game.engine, "Mountain", seat="B", zone="battlefield", ref="b-land-target")
                basic_in_lib = self._add_hidden_sentinel(
                    game,
                    "B",
                    "Swamp",
                    "library",
                    f"avengers-both-{int(accept)}",
                    "opp-lib",
                )
                hand_sentinel = self._add_hidden_sentinel(
                    game,
                    "B",
                    "Mountain",
                    "hand",
                    f"avengers-both-{int(accept)}",
                    "opp-hand",
                )

                self._grant_main_priority(game, "A", mana={"C": 1, "R": 2})
                self._cast_modal_from_legal_actions(
                    game,
                    "A",
                    spell.ref,
                    modes=["mode_1", "mode_2"],
                    targets=[b_land.ref],
                )

                principal, decision = self._pass_priority_until_prompt_or_empty(game)
                self.assertEqual(principal, "pilot:B", f"Optional search must be offered to B, got {principal!r} ({decision!r})")
                self._assert_sentinel_private(game, "B", basic_in_lib, hide_from_owner=True)
                self._assert_sentinel_private(game, "B", hand_sentinel)

                # Negative rollback control: caster A cannot answer opponent B's optional prompt.
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act("pilot:A", {"action_id": "choose", "choice": "apply"}),
                )

                if accept:
                    res = game.act("pilot:B", {"action_id": "choose", "choice": "apply"})
                    self.assertTrue(res.ok, res.summary)
                    principal, decision = self._pass_priority_until_prompt_or_empty(game)
                    self.assertEqual(principal, "pilot:B", f"Library search must be offered to B, got {principal!r} ({decision!r})")
                    self._assert_sentinel_private(game, "B", basic_in_lib)
                    search_actions = list(decision.get("legal_actions") or ())
                    self.assertTrue(
                        any(row.get("id") == "choose" for row in search_actions),
                        f"Expected legal search choose action in {decision!r}",
                    )
                    res = game.act("pilot:B", {"action_id": "choose", "search_cards": [basic_in_lib]})
                    self.assertTrue(res.ok, res.summary)
                    principal, decision = self._pass_priority_until_prompt_or_empty(game)
                    self.assertIsNone(principal, f"Unexpected trailing prompt: {decision!r}")

                    searched = next(c for c in game.state.cards.values() if c.ref == basic_in_lib)
                    self.assertEqual(searched.zone, "battlefield")
                    self.assertEqual(searched.controller, "B")
                    self.assertTrue(searched.tapped)
                else:
                    res = game.act("pilot:B", {"action_id": "choose", "choice": "decline"})
                    self.assertTrue(res.ok, res.summary)
                    principal, decision = self._pass_priority_until_prompt_or_empty(game)
                    self.assertIsNone(principal, f"Unexpected trailing prompt: {decision!r}")

                    searched = next(c for c in game.state.cards.values() if c.ref == basic_in_lib)
                    self.assertEqual(searched.zone, "library")
                    self._assert_sentinel_private(game, "B", basic_in_lib, hide_from_owner=True)

                self.assertEqual(game.state.cards[hound.object_id].zone, "graveyard")
                self.assertEqual(game.state.cards[b_land.object_id].zone, "graveyard")
                self._assert_sentinel_private(game, "B", hand_sentinel)
                self._assert_replay_hash(game)

    def test_impossible_choice_mode_1_destroys_creature_and_grants_tokens_to_controller(self) -> None:
        require_catalog_card(self, self.db, IMPOSSIBLE_CHOICE_NAME)
        creature = require_catalog_card(self, self.db, "Isamaru, Hound of Konda")
        game = self.session(94829020)

        spell = self.add(game.engine, IMPOSSIBLE_CHOICE_NAME, seat="A", zone="hand", ref="ic-m1")
        target = self.add(game.engine, creature.name, seat="B", zone="battlefield", ref="b-target")
        land = self.add(game.engine, "Mountain", seat="B", zone="battlefield", ref="b-land-illegal")
        sentinel = self._add_hidden_sentinel(game, "B", "Swamp", "hand", "impossible-m1", "opp-hand")

        packet = self._grant_main_priority(game, "A", mana={"C": 2, "B": 1})
        cast_action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
        )
        self.assertIsNotNone(cast_action)

        # Negative rollback control: land is not a legal target for mode_1.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": cast_action["id"],
                    "modes": ["mode_1"],
                    "targets": [land.ref],
                    "pay": "auto",
                },
            ),
        )

        self._cast_modal_from_legal_actions(
            game,
            "A",
            spell.ref,
            modes=["mode_1"],
            targets=[target.ref],
        )
        principal, decision = self._pass_priority_until_prompt_or_empty(game)
        self.assertIsNone(principal, f"Unexpected prompt: {decision!r}")

        self.assertEqual(game.state.cards[target.object_id].zone, "graveyard")
        tokens_b = [
            card
            for card in game.state.cards.values()
            if card.zone == "battlefield" and card.controller == "B" and card.is_token
        ]
        tokens_a = [
            card
            for card in game.state.cards.values()
            if card.zone == "battlefield" and card.controller == "A" and card.is_token
        ]
        self.assertEqual(len(tokens_b), 2, tokens_b)
        self.assertEqual(len(tokens_a), 0, tokens_a)
        for token in tokens_b:
            data = game.engine._effective_card_data(token)
            self.assertEqual(str(data.get("power")), "1")
            self.assertEqual(str(data.get("toughness")), "1")
            self.assertEqual(list(data.get("colors") or ()), ["R"])
            self.assertIn("Officer", str(data.get("type_line") or ""))
        self._assert_sentinel_private(game, "B", sentinel)
        self._assert_replay_hash(game)

    def test_impossible_choice_mode_2_draws_two_and_each_player_loses_two_life(self) -> None:
        require_catalog_card(self, self.db, IMPOSSIBLE_CHOICE_NAME)
        game = self.session(94829030)

        spell = self.add(game.engine, IMPOSSIBLE_CHOICE_NAME, seat="A", zone="hand", ref="ic-m2")
        draw_sentinel_1 = self._add_hidden_sentinel(game, "A", "Swamp", "library", "impossible-m2", "draw-1")
        draw_sentinel_2 = self._add_hidden_sentinel(game, "A", "Mountain", "library", "impossible-m2", "draw-2")
        # Ensure both sentinels are on top of seat A's library.
        lib_a = game.state.players["A"].zones["library"]
        oid_1 = next(c.object_id for c in game.state.cards.values() if c.ref == draw_sentinel_1)
        oid_2 = next(c.object_id for c in game.state.cards.values() if c.ref == draw_sentinel_2)
        lib_a.remove(oid_1)
        lib_a.remove(oid_2)
        lib_a.append(oid_1)
        lib_a.append(oid_2)

        life_before = {seat: game.state.players[seat].life for seat in game.engine.seats}
        hand_before_a = len(game.state.players["A"].zones["hand"])

        self._grant_main_priority(game, "A", mana={"C": 2, "B": 1})
        self._cast_modal_from_legal_actions(game, "A", spell.ref, modes=["mode_2"])
        principal, decision = self._pass_priority_until_prompt_or_empty(game)
        self.assertIsNone(principal, f"Unexpected prompt: {decision!r}")

        # Spell left hand (-1) and caster drew two (+2) => net +1.
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before_a + 1)
        for seat in game.engine.seats:
            self.assertEqual(game.state.players[seat].life, life_before[seat] - 2)
        self._assert_sentinel_private(game, "A", draw_sentinel_1)
        self._assert_sentinel_private(game, "A", draw_sentinel_2)
        self._assert_replay_hash(game)


if __name__ == "__main__":
    unittest.main()
