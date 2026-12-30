"""Tests and live E2E catalog-action harness for Packet #4 equipped combat-damage triggers.

Covers:
  - Mask of the Schemer (oracle_id: 584f9c45-9737-47bb-8ba4-a7cd9b0b2c1f)
    * Whenever equipped creature deals combat damage to a player, it connives X,
      where X is the amount of damage it dealt to that player.
    * Equip {2}
    * Rulings 2022-04-29: departed creature still connives (no counters placed);
      atomic resolution; empty-hand/zero-discard places no counters; connive X
      draws X, discards X, and places +1/+1 counters per nonland discarded.

  - Whispersteel Dagger (oracle_id: ca59fbf4-c774-49d3-8630-108c053e01fb)
    * Equipped creature gets +2/+0.
    * Whenever equipped creature deals combat damage to a player, you may cast a
      creature spell from that player's graveyard this turn, and you may spend
      mana as though it were mana of any color to cast that spell.
    * Equip {3}
    * Rulings 2020-09-25: no card chosen on resolution; pay all costs including
      additional/alternative costs; multiplayer leave-game cleanup; normal timing.

Note on hub isolation:
  The live ``e2e_catalog_action`` tests run through unmodified
  ``legal["actions"]`` with real ``CardDatabase`` lookup, negative rollback
  assertions, opponent privacy sentinel checks, and ``replay(load=True)``.
  When the shared hub patches have not yet been wired into this worktree, the
  live E2E tests skip cleanly while all contract, gate, and runtime tests run.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.equipped_combat_damage_effects_templates import (
    equipped_combat_damage_connive_x_body,
    equipped_combat_damage_connive_x_gate,
    equipped_combat_damage_connive_x_result,
    equipped_combat_damage_connive_x_template,
    equipped_combat_damage_gy_cast_body,
    equipped_combat_damage_gy_cast_gate,
    equipped_combat_damage_gy_cast_result,
    equipped_combat_damage_gy_cast_template,
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.equipped_combat_damage_effects import (
    ACTIVE_ZONE,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_VARIANT,
    CONNIVE_X_CORE_MECHANICS,
    CONNIVE_X_DEPENDENCIES,
    CONNIVE_X_FIELD,
    CONNIVE_X_TEMPLATE,
    GY_CAST_CORE_MECHANICS,
    GY_CAST_DEPENDENCIES,
    GY_CAST_FIELD,
    GY_CAST_STATE_ANNOTATION,
    GY_CAST_TEMPLATE,
    active_damaged_player_graveyard_cast_grant,
    apply_equipped_connive_x_departure,
    consume_damaged_player_graveyard_cast_grant,
    damaged_player_gy_cast_allows_any_color,
    equipped_connive_x_effect,
    equipped_connive_x_node_capabilities,
    equipped_connive_x_program_dependencies,
    equipped_gy_cast_effect,
    equipped_gy_cast_node_capabilities,
    equipped_gy_cast_program_dependencies,
    equipped_player_combat_damage_condition,
    grant_damaged_player_graveyard_creature_cast,
    prepare_equipped_connive_x_instruction,
)


MASK_NAME = "Mask of the Schemer"
MASK_ORACLE_ID = "584f9c45-9737-47bb-8ba4-a7cd9b0b2c1f"
MASK_BODY = "it connives X, where X is the amount of damage it dealt to that player."
MASK_LINE = f"Whenever equipped creature deals combat damage to a player, {MASK_BODY}"

DAGGER_NAME = "Whispersteel Dagger"
DAGGER_ORACLE_ID = "ca59fbf4-c774-49d3-8630-108c053e01fb"
DAGGER_BODY = (
    "you may cast a creature spell from that player's graveyard this turn, "
    "and you may spend mana as though it were mana of any color to cast that spell."
)
DAGGER_LINE = f"Whenever equipped creature deals combat damage to a player, {DAGGER_BODY}"

ALL_PROFILES = ("traditional", "commander_duel", "commander_review")


def _fake_binding(body: str, *, variant: str = COMBAT_DAMAGE_VARIANT) -> SimpleNamespace:
    return SimpleNamespace(
        event=SimpleNamespace(value=COMBAT_DAMAGE_EVENT),
        active_zone=ACTIVE_ZONE,
        variant=variant,
        public_state_condition=None,
        body=body,
        event_condition=equipped_player_combat_damage_condition(),
    )


def _fake_card(
    object_id: str,
    logical_object_id: str,
    ref: str,
    *,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "battlefield",
    types: tuple[str, ...] = ("creature",),
    phased_out: bool = False,
    face_down: bool = False,
    is_card_object: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        logical_object_id=logical_object_id,
        ref=ref,
        owner=owner,
        controller=controller,
        zone=zone,
        types=types,
        phased_out=phased_out,
        face_down=face_down,
        is_card_object=is_card_object,
    )


def _fake_state(*, turn_sequence: int = 3, in_game: dict[str, bool] | None = None) -> SimpleNamespace:
    players_map = in_game or {"p1": True, "p2": True}
    return SimpleNamespace(
        config=SimpleNamespace(),
        turn_sequence=turn_sequence,
        players={seat: SimpleNamespace(in_game=alive) for seat, alive in players_map.items()},
        annotations={},
        cards={},
        stack=[],
    )


class EquippedCombatDamageContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_connive_x_template_and_mutants(self) -> None:
        compiled = equipped_combat_damage_connive_x_template(MASK_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, CONNIVE_X_TEMPLATE)
        self.assertEqual(effects, (equipped_connive_x_effect(),))
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, CONNIVE_X_CORE_MECHANICS)

        self.assertIsNone(
            equipped_combat_damage_connive_x_template(MASK_LINE, source_is_permanent=False)
        )
        mutants = (
            MASK_LINE.replace("equipped creature", "this creature"),
            MASK_LINE.replace("combat damage to a player", "damage to a player"),
            MASK_LINE.replace("it connives X", "you connive X"),
            MASK_LINE.replace("to that player.", "to a planeswalker."),
            MASK_LINE + " Draw a card.",
        )
        for mutant in mutants:
            self.assertIsNone(equipped_combat_damage_connive_x_template(mutant), mutant)
        self.assertIsNone(equipped_combat_damage_connive_x_body("it connives 2."))

    def test_gy_cast_template_and_mutants(self) -> None:
        compiled = equipped_combat_damage_gy_cast_template(DAGGER_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, GY_CAST_TEMPLATE)
        self.assertEqual(effects, (equipped_gy_cast_effect(),))
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, GY_CAST_CORE_MECHANICS)

        self.assertIsNone(
            equipped_combat_damage_gy_cast_template(DAGGER_LINE, source_is_permanent=False)
        )
        mutants = (
            DAGGER_LINE.replace("a creature spell", "a nonland spell"),
            DAGGER_LINE.replace("that player's graveyard", "your graveyard"),
            DAGGER_LINE.replace("this turn", "until end of your next turn"),
            DAGGER_LINE.replace("mana of any color", "black mana"),
            DAGGER_LINE.replace("equipped creature", "enchanted creature"),
        )
        for mutant in mutants:
            self.assertIsNone(equipped_combat_damage_gy_cast_template(mutant), mutant)
        self.assertIsNone(equipped_combat_damage_gy_cast_body("draw a card."))

    def test_result_adapters_validate_binding(self) -> None:
        connive_res = equipped_combat_damage_connive_x_result(_fake_binding(MASK_BODY), MASK_BODY)
        self.assertIsNotNone(connive_res)
        self.assertEqual(connive_res[1], False)
        self.assertIsNone(
            equipped_combat_damage_connive_x_result(
                _fake_binding(MASK_BODY, variant="other_variant"), MASK_BODY
            )
        )

        gy_res = equipped_combat_damage_gy_cast_result(_fake_binding(DAGGER_BODY), DAGGER_BODY)
        self.assertIsNotNone(gy_res)
        self.assertEqual(gy_res[1], True)
        self.assertIsNone(
            equipped_combat_damage_gy_cast_result(
                _fake_binding(DAGGER_BODY, variant="other_variant"), DAGGER_BODY
            )
        )

    def test_equipped_combat_damage_capabilities_trusted_across_all_profiles(self) -> None:
        for profile in ALL_PROFILES:
            for dep_list, gate_fn, effect, mechanics in (
                (
                    CONNIVE_X_DEPENDENCIES,
                    equipped_combat_damage_connive_x_gate,
                    equipped_connive_x_effect(),
                    CONNIVE_X_CORE_MECHANICS,
                ),
                (
                    GY_CAST_DEPENDENCIES,
                    equipped_combat_damage_gy_cast_gate,
                    equipped_gy_cast_effect(),
                    GY_CAST_CORE_MECHANICS,
                ),
            ):
                gate = gate_fn(
                    effects=(effect,),
                    target_schema=None,
                    mechanic_ids=mechanics,
                    cost_schema=None,
                    capability_registry=self.registry,
                    capability_profile=profile,
                )
                self.assertIsNotNone(gate, f"{profile}: {dep_list}")
                self.assertEqual(gate.blockers, (), f"{profile}: {gate.blockers}")

    def test_runtime_dependency_validation_fails_closed(self) -> None:
        valid_connive = SimpleNamespace(
            coverage=CONNIVE_X_CORE_MECHANICS,
            effects=(equipped_connive_x_effect(),),
            target_schema=None,
            cost_schema=None,
            active_zone=ACTIVE_ZONE,
            event=COMBAT_DAMAGE_EVENT,
            event_condition=equipped_player_combat_damage_condition(),
            provenance={"template_id": CONNIVE_X_TEMPLATE, "granted_only": False},
            capability_dependencies=CONNIVE_X_DEPENDENCIES,
            handlers=(),
        )
        self.assertEqual(
            equipped_connive_x_program_dependencies(valid_connive), CONNIVE_X_DEPENDENCIES
        )
        bad_connive = SimpleNamespace(**{**valid_connive.__dict__, "provenance": {"template_id": "wrong"}})
        with self.assertRaises(ValueError):
            equipped_connive_x_program_dependencies(bad_connive)

        valid_gy = SimpleNamespace(
            coverage=GY_CAST_CORE_MECHANICS,
            effects=(equipped_gy_cast_effect(),),
            target_schema=None,
            cost_schema=None,
            active_zone=ACTIVE_ZONE,
            event=COMBAT_DAMAGE_EVENT,
            event_condition=equipped_player_combat_damage_condition(),
            provenance={"template_id": GY_CAST_TEMPLATE, "granted_only": False},
            capability_dependencies=GY_CAST_DEPENDENCIES,
            handlers=(),
        )
        self.assertEqual(equipped_gy_cast_program_dependencies(valid_gy), GY_CAST_DEPENDENCIES)
        bad_gy = SimpleNamespace(**{**valid_gy.__dict__, "capability_dependencies": ()})
        with self.assertRaises(ValueError):
            equipped_gy_cast_program_dependencies(bad_gy)

        self.assertEqual(
            equipped_connive_x_node_capabilities(
                effects=({**equipped_connive_x_effect(), CONNIVE_X_FIELD: 99},),
                target_schema=None,
                mechanic_ids=CONNIVE_X_CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            equipped_gy_cast_node_capabilities(
                effects=({**equipped_gy_cast_effect(), GY_CAST_FIELD: 99},),
                target_schema=None,
                mechanic_ids=GY_CAST_CORE_MECHANICS,
            ),
            (),
        )


class EquippedCombatDamageRuntimeTests(unittest.TestCase):
    def test_connive_x_live_zero_and_departed_creature(self) -> None:
        creature = _fake_card("obj-1", "inc-1", "card:1", owner="p1", controller="p1")
        state = _fake_state()
        state.cards["obj-1"] = creature
        host = SimpleNamespace(
            state=state,
            semantics={"k": SimpleNamespace(coverage=CONNIVE_X_CORE_MECHANICS)},
        )
        effect = equipped_connive_x_effect()

        # Live creature deals 3 combat damage -> connive 3.
        item = SimpleNamespace(
            semantic_key="k",
            context={
                "amount": 3,
                "event_source_object": "card:1",
                "event_source_logical_object_id": "inc-1",
            },
        )
        prepared = prepare_equipped_connive_x_instruction(host, item, effect)
        self.assertIsNotNone(prepared)
        self.assertEqual(prepared["op"], "connive")
        self.assertEqual(prepared["card"], "card:1")
        self.assertEqual(prepared["player"], "p1")
        self.assertEqual(prepared["spec"]["count"], 3)
        self.assertEqual(prepared["_connive_stage"], "draw")

        # Zero damage -> no-op.
        zero_item = SimpleNamespace(semantic_key="k", context={**item.context, "amount": 0})
        self.assertIsNone(prepare_equipped_connive_x_instruction(host, zero_item, effect))

        # Departed creature (Ruling 2022-04-29) retains LKI and still connives.
        state.stack.append(item)
        apply_equipped_connive_x_departure(host, creature)
        creature.zone = "graveyard"
        creature.logical_object_id = "inc-2"
        departed_prepared = prepare_equipped_connive_x_instruction(host, item, effect)
        self.assertIsNotNone(departed_prepared)
        self.assertEqual(departed_prepared["_conniver"]["logical_object_id"], "inc-1")
        self.assertEqual(departed_prepared["_conniver"]["controller"], "p1")
        self.assertEqual(departed_prepared["spec"]["count"], 3)

        # Invalid negative amount rejects cleanly.
        bad_item = SimpleNamespace(semantic_key="k", context={**item.context, "amount": -1})
        with self.assertRaises(GameRuleError):
            prepare_equipped_connive_x_instruction(host, bad_item, effect)

    def test_gy_cast_grant_lifecycle_and_any_color_mana(self) -> None:
        state = _fake_state(turn_sequence=4, in_game={"p1": True, "p2": True})
        host = SimpleNamespace(state=state)
        effect = equipped_gy_cast_effect()

        grant1 = grant_damaged_player_graveyard_creature_cast(
            host, effect, actor="p1", damaged_player="p2", source_ref="card:dagger"
        )
        self.assertTrue(grant1.spend_mana_as_any_color)
        self.assertEqual(grant1.graveyard_owner, "p2")
        self.assertEqual(grant1.controller, "p1")
        self.assertEqual(len(state.annotations[GY_CAST_STATE_ANNOTATION]), 1)

        p2_creature = _fake_card(
            "c1", "l1", "card:c1", owner="p2", controller="p2", zone="graveyard", types=("creature",)
        )
        p2_instant = _fake_card(
            "i1", "li1", "card:i1", owner="p2", controller="p2", zone="graveyard", types=("instant",)
        )
        p1_creature = _fake_card(
            "c2", "l2", "card:c2", owner="p1", controller="p1", zone="graveyard", types=("creature",)
        )

        # Valid target creature in p2's graveyard; rejects instant and p1's graveyard.
        found = active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p2_creature)
        self.assertIsNotNone(found)
        self.assertEqual(found["permission_id"], grant1.permission_id)
        self.assertIsNone(active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p2_instant))
        self.assertIsNone(active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p1_creature))
        self.assertTrue(
            damaged_player_gy_cast_allows_any_color(state, actor="p1", permission_id=grant1.permission_id)
        )

        # Consuming marks single use; second permission remains independent.
        grant2 = grant_damaged_player_graveyard_creature_cast(
            host, effect, actor="p1", damaged_player="p2", source_ref="card:dagger"
        )
        consume_damaged_player_graveyard_cast_grant(state, grant1.permission_id, actor="p1")
        with self.assertRaises(GameRuleError):
            consume_damaged_player_graveyard_cast_grant(state, grant1.permission_id, actor="p1")
        remaining = active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p2_creature)
        self.assertIsNotNone(remaining)
        self.assertEqual(remaining["permission_id"], grant2.permission_id)

        # Leaving the game invalidates the permission (Ruling 2020-09-25).
        state.players["p2"].in_game = False
        self.assertIsNone(active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p2_creature))
        state.players["p2"].in_game = True

        # Turn expiry invalidates the permission.
        state.turn_sequence = 5
        self.assertIsNone(active_damaged_player_graveyard_cast_grant(state, actor="p1", card=p2_creature))
        self.assertFalse(
            damaged_player_gy_cast_allows_any_color(state, actor="p1", permission_id=grant2.permission_id)
        )


class EquippedCombatDamageE2ECatalogActionTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        from quorune.deck import DeckDefinition, DeckEntry

        cls.deck = DeckDefinition(
            "Equipped Combat Damage E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _pass_priority_until_prompt_or_empty(self, game, *, max_steps: int = 40):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            if dec.get("kind") == "priority":
                if not game.state.stack:
                    return principal, dec
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            return principal, dec
        self.fail("Did not settle within max_steps")

    def test_e2e_catalog_action_mask_of_the_schemer(self) -> None:
        mask = require_catalog_card(self, self.db, MASK_NAME)
        self.assertEqual(mask.oracle_id, MASK_ORACLE_ID)
        ir = compile_oracle_card(
            mask, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual(ir.status, "exact", f"{MASK_NAME} compiled as {ir.status!r}")

        game = self.session(584901)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("mask-of-the-schemer", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # Put 2 nonland cards on top of A's library for connive 2.
        for idx in range(3):
            self.add(game.engine, "Grizzly Bears", seat=p1, zone="library", ref=f"mos-lib-{idx}")
        bear = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="mos-bear")
        mask_card = self.add(game.engine, mask.name, seat=p1, zone="battlefield", ref="mos-equip")
        for idx in range(4):
            self.add(game.engine, "Swamp", seat=p1, zone="battlefield", ref=f"mos-sw-{idx}")
        bear_id = bear.object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Equip Mask of the Schemer to bear via live legal action offer.
        pkt = game.packet(f"pilot:{p1}", full=True)
        equip_act = next(
            (
                a
                for a in pkt["decision"]["ctx"]["legal"]["actions"]
                if a.get("action") == "activate" and a.get("source") == mask_card.ref
            ),
            None,
        )
        self.assertIsNotNone(equip_act, "Missing equip offer for Mask of the Schemer")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}", {"action_id": equip_act["id"], "targets": [mask_card.ref], "pay": "auto"}
            ),
        )
        res = game.act(
            f"pilot:{p1}", {"action_id": equip_act["id"], "targets": [bear.ref], "pay": "auto"}
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_prompt_or_empty(game)

        # Advance to combat attackers and attack p2 unblocked with bear (deals 2 combat damage).
        for _ in range(25):
            principal, dec = self._pass_priority_until_prompt_or_empty(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {bear.ref: p2}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blockers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                # Connive X discard prompt: discard 2 drawn nonlands -> +2/+2 counters!
                field = dec["legal_actions"][0]["form"]["fields"][0]
                opts = field["options"]
                pick = [o["value"] for o in opts if str(o["value"]).startswith("mos-lib-")][:2]
                self.assertEqual(len(pick), 2, f"Expected 2 drawn nonlands in {opts!r}")
                res = game.act(principal, {"action_id": "choose", field["name"]: pick})
                self.assertTrue(res.ok, res.summary)
                break
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self._pass_priority_until_prompt_or_empty(game)
        self.assertEqual(game.state.cards[bear_id].counters.get("+1/+1", 0), 2)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_whispersteel_dagger(self) -> None:
        dagger = require_catalog_card(self, self.db, DAGGER_NAME)
        self.assertEqual(dagger.oracle_id, DAGGER_ORACLE_ID)
        for profile in ALL_PROFILES:
            ir = compile_oracle_card(
                dagger, capability_registry=self.registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"{DAGGER_NAME} ({profile}) compiled as {ir.status!r}")

        game = self.session(584902)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("whispersteel-dagger", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # A controls a 2/2 creature, Whispersteel Dagger, and 5 Mountains (zero green mana!).
        bear = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="wd-bear")
        dagger_card = self.add(game.engine, dagger.name, seat=p1, zone="battlefield", ref="wd-dagger")
        for idx in range(5):
            self.add(game.engine, "Mountain", seat=p1, zone="battlefield", ref=f"wd-mtn-{idx}")

        # B has two creature cards ({1}{G}) and one non-creature card in B's graveyard.
        opp_bear1 = self.add(game.engine, "Grizzly Bears", seat=p2, zone="graveyard", ref="wd-b-bear-1")
        opp_bear2 = self.add(game.engine, "Grizzly Bears", seat=p2, zone="graveyard", ref="wd-b-bear-2")
        opp_sorc = self.add(game.engine, "Divination", seat=p2, zone="graveyard", ref="wd-b-noncre")
        opp_bear1_id = opp_bear1.object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Before combat damage, none of B's graveyard cards may be cast.
        pre_actions = game.packet(f"pilot:{p1}", full=True)["decision"]["ctx"]["legal"]["actions"]
        pre_cast_cards = {a.get("card") for a in pre_actions if a.get("action") == "cast"}
        self.assertNotIn(opp_bear1.ref, pre_cast_cards)
        self.assertNotIn(opp_bear2.ref, pre_cast_cards)
        self.assertNotIn(opp_sorc.ref, pre_cast_cards)

        # Equip Whispersteel Dagger onto A's bear via live activate offer.
        equip_act = next(
            (
                a
                for a in pre_actions
                if a.get("action") == "activate" and a.get("source") == dagger_card.ref
            ),
            None,
        )
        self.assertIsNotNone(equip_act, "Missing equip offer for Whispersteel Dagger")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}", {"action_id": equip_act["id"], "targets": [dagger_card.ref], "pay": "auto"}
            ),
        )
        res = game.act(
            f"pilot:{p1}", {"action_id": equip_act["id"], "targets": [bear.ref], "pay": "auto"}
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_prompt_or_empty(game)

        # Attack B unblocked; Whispersteel Dagger gives +2/+0 -> deals 4 combat damage.
        b_life_before = game.state.players[p2].life
        for _ in range(30):
            principal, dec = self._pass_priority_until_prompt_or_empty(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                if game.state.phase == "postcombat_main" and principal == f"pilot:{p1}":
                    break
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {bear.ref: p2}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blockers": {}})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self._pass_priority_until_prompt_or_empty(game)
        self.assertEqual(game.state.players[p2].life, b_life_before - 4)

        grants = game.state.players[p1].stats.get(GY_CAST_STATE_ANNOTATION, ())
        self.assertEqual(len(grants), 1)
        self.assertEqual(grants[0]["controller"], p1)
        self.assertEqual(grants[0]["graveyard_owner"], p2)
        self.assertFalse(grants[0]["used"])
        self.assertTrue(grants[0]["spend_mana_as_any_color"])

        # Legal actions offer casting both creatures from B's graveyard, NOT the non-creature.
        post_actions = game.packet(f"pilot:{p1}", full=True)["decision"]["ctx"]["legal"]["actions"]
        bear1_offer = next(
            (a for a in post_actions if a.get("action") == "cast" and a.get("card") == opp_bear1.ref),
            None,
        )
        bear2_offer = next(
            (a for a in post_actions if a.get("action") == "cast" and a.get("card") == opp_bear2.ref),
            None,
        )
        noncre_offer = next(
            (a for a in post_actions if a.get("action") == "cast" and a.get("card") == opp_sorc.ref),
            None,
        )
        self.assertIsNotNone(bear1_offer, f"Missing cast offer for {opp_bear1.ref} in {post_actions!r}")
        self.assertIsNotNone(bear2_offer, f"Missing cast offer for {opp_bear2.ref} in {post_actions!r}")
        self.assertIsNone(noncre_offer, "Must not offer casting non-creature from B's graveyard")

        # Negative rollback: bogus payment / uncastable non-creature action leaves state unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": f"cast:{opp_sorc.ref}", "pay": "auto"}),
        )

        # Cast opp_bear1 ({1}{G}) paying red mana ONLY ({R}{R}) via live cast offer!
        res = game.act(f"pilot:{p1}", {"action_id": bear1_offer["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_prompt_or_empty(game)

        # Creature entered battlefield under A's control.
        cast_card = game.state.cards[opp_bear1_id]
        self.assertEqual(cast_card.zone, "battlefield")
        self.assertEqual(cast_card.controller, p1)
        self.assertEqual(cast_card.owner, p2)

        # Grant is consumed -> cannot cast a 2nd creature from B's graveyard.
        updated_grants = game.state.players[p1].stats.get(GY_CAST_STATE_ANNOTATION, ())
        self.assertTrue(updated_grants[0]["used"])
        after_actions = game.packet(f"pilot:{p1}", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(
            any(a.get("action") == "cast" and a.get("card") == opp_bear2.ref for a in after_actions),
            "Consumed Whispersteel Dagger grant must not allow casting a second creature",
        )
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
