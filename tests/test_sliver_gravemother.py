"""Sliver Gravemother (CMM Sliver Swarm) end-to-end & unit tests.

Oracle text:
  The "legend rule" doesn't apply to Slivers you control.
  Each Sliver creature card in your graveyard has encore {X}, where X is its mana value.
  Encore {5} ({5}, Exile this card from your graveyard: For each opponent, create a token copy
  that attacks that opponent this turn if able. They gain haste. Sacrifice them at the
  beginning of the next end step. Activate only as a sorcery.)

Covers official Scryfall rulings (oracle_id=0d59f010-9669-4ad2-9ae9-cd88b85f282c, 2023-07-28),
positive, negative, interaction, multiplayer, privacy, replay, and mutation checks.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.combat_entry_activations import (
    ENCORE_EFFECT_OPERATION,
    FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,
    encore_attack_requirement,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.declaration_requirement_runtime import typed_attacker_requirements
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.graveyard_encore_grants import (
    GRAVEYARD_ENCORE_MV_COST_SOURCE,
    GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY,
    GRAVEYARD_ENCORE_MV_GRANT_HANDLER,
    GRAVEYARD_ENCORE_MV_TEMPLATE_ID,
    SLIVER_GRAVEYARD_CREATURE_PREDICATE,
    GraveyardEncoreGrantHandler,
    card_graveyard_encore_mana_value,
)


FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "sliver_gravemother.json"
GRAVEMOTHER_NAME = "Sliver Gravemother"
GRAVEMOTHER_ORACLE_ID = "0d59f010-9669-4ad2-9ae9-cd88b85f282c"


def _registry_with_sliver_gravemother_fragment() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_without_capability(cap_id: str) -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw_base["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw_base["capabilities"] = [
        entry for entry in raw_base["capabilities"] if entry["id"] not in removed
    ]
    reg = CapabilityRegistry(raw_base)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class SliverGravemotherTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QUORUNE_PINNED_CARD_DB", str(resolve_pinned_card_db()))
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_registry = load_default_capability_registry()
        cls.registry = _registry_with_sliver_gravemother_fragment()
        cls.deck = DeckDefinition(
            "Sliver Gravemother fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def setUp(self) -> None:
        # Ensure load_default_capability_registry returns the fragment-extended registry
        # during live sessions and replay without editing central capability-registry.json.
        self._reg_patch = patch(
            "quorune.rules.capabilities.load_default_capability_registry",
            return_value=self.registry,
        )
        self._reg_patch.start()
        self.addCleanup(self._reg_patch.stop)

    @staticmethod
    def _recheck_sbas(game):
        game.state.pending_decision = None
        game.state.priority_player = None
        game.engine.pump()

    @staticmethod
    def _graveyard_abilities(game, card):
        return tuple(
            ability
            for ability in game.engine._activated_abilities(card)
            if "graveyard" in ability.zones
        )

    @staticmethod
    def _graveyard_offers(game, player: str, card):
        return [
            action
            for action in game.engine._priority_action_hints(player)["actions"]
            if action.get("source") == card.ref and action["id"].startswith("activate:")
        ]

    @staticmethod
    def _encore_tokens_for(game, oracle_id: str, *, controller: str | None = None):
        return [
            card
            for card in game.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == oracle_id
            and (controller is None or card.controller == controller)
        ]

    def _activate_granted_encore(self, game, player: str, card):
        offers = self._graveyard_offers(game, player, card)
        self.assertTrue(offers, f"Expected graveyard Encore offer for {card.printed_name}")
        selected = offers[0]
        result = game.act(f"pilot:{player}", {"action_id": selected["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return selected

    def _advance_to_end_step_trigger(self, game):
        for _ in range(120):
            game.engine.pump()
            if any(
                "Encore" in item.label and "sacrifice" in item.label.casefold()
                for item in game.state.stack
            ):
                return
            decision = game.state.pending_decision
            self.assertIsNotNone(decision)
            principal = game.pending_principals()[0]
            if decision.kind == "priority":
                command = {"action_id": "pass"}
            elif decision.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            elif decision.kind == "combat.attackers":
                actor = decision.actors[0]
                attackers = {
                    card.ref: target
                    for card in game.state.cards.values()
                    if card.zone == "battlefield"
                    and card.controller == actor
                    and (target := encore_attack_requirement(card)) is not None
                }
                command = {"action_id": "attack", "attackers": attackers}
            elif decision.kind == "trigger.order":
                group = next(
                    group
                    for group in game.state.pending_trigger_batches[0].groups
                    if group.controller == decision.actors[0]
                )
                command = {
                    "action_id": "order",
                    "triggers": [item.ref for item in group.items],
                }
            else:
                self.fail(f"Unexpected decision while advancing to end step: {decision.kind}")
            result = game.act(principal, command)
            self.assertTrue(result.ok, result.summary)
        self.fail("Did not reach Encore delayed sacrifice trigger")

    def test_compile_sliver_gravemother_exact_with_fragment_capability(self):
        rec = self.db.lookup(GRAVEMOTHER_NAME, fuzzy=False)
        self.assertEqual(GRAVEMOTHER_ORACLE_ID, rec.oracle_id)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        nodes = {node.node_id: node for face in ir.faces for node in face.nodes}
        self.assertEqual(
            {"front:n1", "front:n2", "front:n2:granted", "front:n3"},
            set(nodes),
        )
        self.assertEqual("static-legend-rule-exemption-v1", nodes["front:n1"].template_id)
        self.assertEqual(GRAVEYARD_ENCORE_MV_TEMPLATE_ID, nodes["front:n2"].template_id)
        self.assertEqual("granted_activated_ability", nodes["front:n2:granted"].kind)
        self.assertEqual("fixed-encore-activation-v1", nodes["front:n2:granted"].template_id)
        self.assertEqual("fixed-encore-activation-v1", nodes["front:n3"].template_id)
        self.assertEqual(
            GRAVEYARD_ENCORE_MV_GRANT_HANDLER,
            nodes["front:n2"].handlers[0]["handler_id"],
        )
        self.assertEqual(
            ENCORE_EFFECT_OPERATION,
            nodes["front:n2:granted"].effects[0]["op"],
        )
        self.assertTrue(all(node.exact and node.lowerable for node in nodes.values()))

    def test_compiler_fails_closed_without_fragment_capability_or_dependency(self):
        rec = self.db.lookup(GRAVEMOTHER_NAME, fuzzy=False)
        without_grant = _registry_without_capability(GRAVEYARD_ENCORE_MV_GRANT_CAPABILITY)
        ir_no_grant = compile_oracle_card(
            rec,
            capability_registry=without_grant,
            capability_profile="commander_review",
        )
        self.assertEqual("partial", ir_no_grant.status)
        self.assertFalse(
            any(
                node.template_id == GRAVEYARD_ENCORE_MV_TEMPLATE_ID
                for face in ir_no_grant.faces
                for node in face.nodes
            )
        )
        without_encore = _registry_without_capability(FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID)
        ir_no_encore = compile_oracle_card(
            rec,
            capability_registry=without_encore,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir_no_encore.status)

    def test_legend_rule_exempt_for_controlled_slivers(self):
        game = self.session(70451001)
        gravemother = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-1")
        q1 = self.add(game.engine, "Sliver Queen", seat="A", zone="battlefield", ref="SQ-1")
        q2 = self.add(game.engine, "Sliver Queen", seat="A", zone="battlefield", ref="SQ-2")
        for card in (gravemother, q1, q2):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 5})
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("battlefield", game.state.cards[q1.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[q2.object_id].zone)
        # Also exempt for multiple copies of Sliver Gravemother itself!
        gm2 = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-2")
        self._recheck_sbas(game)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("battlefield", game.state.cards[gravemother.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[gm2.object_id].zone)

    def test_legend_rule_still_applies_to_non_slivers_and_opponents_slivers(self):
        # Non-Sliver legendaries controlled by A are still subject to the legend rule.
        game = self.session(70451002)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        dog1 = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="DOG-1")
        dog2 = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="DOG-2")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        self.assertEqual("state.legend", game.state.pending_decision.kind)
        self.assertEqual(
            {dog1.ref, dog2.ref},
            set(game.state.pending_decision.payload_by_actor["A"]["keep_one"]),
        )
        res = game.act("pilot:A", {"action_id": "choose", "card": dog1.ref})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("battlefield", game.state.cards[dog1.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[dog2.object_id].zone)

        # Opponent B's legendary Slivers are NOT exempt under A's Sliver Gravemother.
        b1 = self.add(game.engine, "Sliver Queen", seat="B", zone="battlefield", ref="B-SQ-1")
        b2 = self.add(game.engine, "Sliver Queen", seat="B", zone="battlefield", ref="B-SQ-2")
        self._recheck_sbas(game)
        self.assertEqual("state.legend", game.state.pending_decision.kind)
        self.assertIn("B", game.state.pending_decision.payload_by_actor)
        self.assertEqual(
            {b1.ref, b2.ref},
            set(game.state.pending_decision.payload_by_actor["B"]["keep_one"]),
        )

    def test_graveyard_sliver_encore_cost_equals_mana_value_including_x_as_zero(self):
        game = self.session(70451003)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        queen = self.add(game.engine, "Sliver Queen", seat="A", zone="graveyard", ref="QUEEN")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 6})
        muscle_abilities = self._graveyard_abilities(game, muscle)
        self.assertEqual(1, len(muscle_abilities))
        self.assertEqual(2, muscle_abilities[0].mana["GENERIC"])
        self.assertTrue(muscle_abilities[0].exile_source)
        self.assertTrue(muscle_abilities[0].sorcery_speed)
        queen_abilities = self._graveyard_abilities(game, queen)
        self.assertEqual(1, len(queen_abilities))
        self.assertEqual(5, queen_abilities[0].mana["GENERIC"])
        # CR 202.3e: {X} in mana cost counts as 0 while in the graveyard.
        self.assertEqual(2, card_graveyard_encore_mana_value({"mana_cost": "{X}{R}{G}"}))
        self.assertEqual(0, card_graveyard_encore_mana_value({"mana_cost": "{X}{X}"}))
        self.assertEqual(0, card_graveyard_encore_mana_value({"mana_cost": ""}))
        self.assertEqual(3, card_graveyard_encore_mana_value({"mana_value": 3.0, "mana_cost": "{X}{1}{U}{R}"}))

    def test_granted_encore_on_printed_encore_gravemother_keeps_distinct_abilities(self):
        game = self.session(70451004)
        gm1 = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-BF")
        gm2 = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="graveyard", ref="GM-GY")
        self.assert_closed(game, gm1)
        self.prepare(game, mana={"C": 6})
        abilities = self._graveyard_abilities(game, gm2)
        self.assertEqual(2, len(abilities), abilities)
        self.assertEqual(2, len({ab.ability_id for ab in abilities}))
        self.assertEqual([5, 5], sorted(ab.mana["GENERIC"] for ab in abilities))
        # When GM-BF leaves the battlefield, GM-GY only retains its printed Encore {5}.
        game.engine.move_card(gm1.object_id, "graveyard", reason="Remove grantor")
        game.engine.permissions.invalidate_current()
        remaining = self._graveyard_abilities(game, gm2)
        self.assertEqual(1, len(remaining))
        self.assertEqual("ab3", remaining[0].ability_id)

    def test_non_sliver_non_creature_opponent_graveyard_and_phased_source_excluded(self):
        game = self.session(70451005)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="BEAR")
        crib = self.add(game.engine, "Crib Swap", seat="A", zone="graveyard", ref="CRIB")
        opp_sliver = self.add(game.engine, "Muscle Sliver", seat="B", zone="graveyard", ref="OPP-SLIVER")
        own_sliver = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="OWN-SLIVER")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 5})
        self.assertEqual((), self._graveyard_abilities(game, bear))
        self.assertEqual((), self._graveyard_abilities(game, crib))
        self.assertEqual((), self._graveyard_abilities(game, opp_sliver))
        self.assertEqual(1, len(self._graveyard_abilities(game, own_sliver)))
        # Phased-out Gravemother stops granting Encore.
        gm.phased_out = True
        game.engine.permissions.invalidate_current()
        self.assertEqual((), self._graveyard_abilities(game, own_sliver))

    def test_granted_encore_recognizes_changeling_sliver_in_graveyard(self):
        game = self.session(70451006)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        changeling = self.add(game.engine, "Universal Automaton", seat="A", zone="graveyard", ref="AUTO")
        self.assert_closed(game, gm)
        self.assert_closed(game, changeling)
        self.prepare(game, mana={"C": 3})
        abilities = self._graveyard_abilities(game, changeling)
        self.assertEqual(1, len(abilities), abilities)
        self.assertEqual(1, abilities[0].mana["GENERIC"])

    def test_granted_encore_requires_sorcery_speed_and_full_mana_value(self):
        game = self.session(70451007)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        # Only 1 mana available for MV 2 Sliver -> no legal offer!
        self.prepare(game, mana={"C": 1})
        self.assertEqual([], self._graveyard_offers(game, "A", muscle))
        # Give enough mana, but move out of main phase -> cannot activate at instant speed!
        game.state.players["A"].mana_pool["C"] = 5
        game.state.phase = "combat"
        game.state.step = "declare_attackers"
        game.engine.permissions.invalidate_current()
        self.assertEqual([], self._graveyard_offers(game, "A", muscle))
        # Back to main phase with empty stack -> legal offer appears!
        game.state.phase = "precombat_main"
        game.state.step = "main"
        game.engine.permissions.invalidate_current()
        self.assertEqual(1, len(self._graveyard_offers(game, "A", muscle)))

    def test_granted_encore_survives_gravemother_removal_once_on_stack(self):
        game = self.session(70451008)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        self._activate_granted_encore(game, "A", muscle)
        # Exiled immediately as a cost.
        self.assertEqual("exile", game.state.cards[muscle.object_id].zone)
        # Remove Sliver Gravemother while Encore ability is on the stack.
        game.engine.move_card(gm.object_id, "graveyard", reason="Removal response")
        self.resolve_top(game)
        tokens = self._encore_tokens_for(game, muscle.oracle_id, controller="A")
        self.assertEqual(3, len(tokens))
        self.assertTrue(all(has_effective_haste(game.engine, tok) for tok in tokens))

    def test_encore_legendary_sliver_exempt_from_legend_rule_until_gravemother_leaves(self):
        game = self.session(70451009)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        queen = self.add(game.engine, "Sliver Queen", seat="A", zone="graveyard", ref="QUEEN")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 5})
        self._activate_granted_encore(game, "A", queen)
        self.resolve_top(game)
        tokens = self._encore_tokens_for(game, queen.oracle_id, controller="A")
        self.assertEqual(3, len(tokens))
        # No legend rule choice while Sliver Gravemother is on the battlefield!
        self.assertEqual("priority", game.state.pending_decision.kind)
        # Removing Sliver Gravemother immediately triggers legend rule choice.
        game.engine.move_card(gm.object_id, "graveyard", reason="Leave battlefield")
        self._recheck_sbas(game)
        self.assertEqual("state.legend", game.state.pending_decision.kind)
        self.assertEqual(
            {tok.ref for tok in tokens},
            set(game.state.pending_decision.payload_by_actor["A"]["keep_one"]),
        )

    def test_multiplayer_granted_encore_creates_haste_copies_with_attack_requirements_and_sacrifice(self):
        game = self.session(70451010)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        self._activate_granted_encore(game, "A", muscle)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual("exile", game.state.cards[muscle.object_id].zone)
        self.resolve_top(game)
        tokens = self._encore_tokens_for(game, muscle.oracle_id, controller="A")
        self.assertEqual(3, len(tokens))
        self.assertTrue(all(has_effective_haste(game.engine, tok) for tok in tokens))
        opponents = {encore_attack_requirement(tok) for tok in tokens}
        self.assertEqual({"B", "C", "D"}, opponents)
        # Verify declaration requirement owner emits choose_option for each token's assigned opponent.
        for tok in tokens:
            reqs = typed_attacker_requirements(
                game.engine,
                tok,
                active_seats=("A", "B", "C", "D"),
                error_type=ValueError,
            )
            encore_reqs = [r for r in reqs if ":encore:" in r.requirement_id]
            self.assertEqual(1, len(encore_reqs))
            self.assertEqual("choose_option", encore_reqs[0].kind)
            self.assertEqual(encore_attack_requirement(tok), encore_reqs[0].option)
        # Delayed trigger sacrifices both tokens at the beginning of the next end step.
        self._advance_to_end_step_trigger(game)
        self.resolve_top(game)
        self.assertEqual([], self._encore_tokens_for(game, muscle.oracle_id))

    def test_multiplayer_delayed_sacrifice_skips_token_under_opponent_control(self):
        game = self.session(70451011)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        self._activate_granted_encore(game, "A", muscle)
        self.resolve_top(game)
        tokens = self._encore_tokens_for(game, muscle.oracle_id, controller="A")
        self.assertEqual(3, len(tokens))
        stolen, *kept_tokens = sorted(tokens, key=lambda c: c.ref)
        # Move control of one token to opponent B before end step.
        game.state.players["A"].zones["battlefield"].remove(stolen.object_id)
        game.state.players["B"].zones["battlefield"].append(stolen.object_id)
        stolen.controller = "B"
        self._advance_to_end_step_trigger(game)
        self.resolve_top(game)
        # A's tokens are sacrificed; B's stolen token remains indefinitely!
        self.assertEqual("battlefield", game.state.cards[stolen.object_id].zone)
        self.assertEqual("B", game.state.cards[stolen.object_id].controller)
        for kept in kept_tokens:
            self.assertNotEqual("battlefield", game.state.cards[kept.object_id].zone)

    def test_eliminated_opponent_does_not_receive_encore_token(self):
        game = self.session(70451012)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        game.state.players["D"].in_game = False
        game.state.eliminated_players.append("D")
        self._activate_granted_encore(game, "A", muscle)
        self.resolve_top(game)
        tokens = self._encore_tokens_for(game, muscle.oracle_id, controller="A")
        self.assertEqual(2, len(tokens))
        self.assertEqual({"B", "C"}, {encore_attack_requirement(tok) for tok in tokens})

    def test_private_hand_card_not_leaked_in_encore_and_legend_rule_packets(self):
        game = self.session(70451013)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        secret = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="HIDDEN-B-CARD")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        packet_a = json.dumps(game.packet("pilot:A", full=True))
        self.assertNotIn(secret.ref, packet_a)
        self._activate_granted_encore(game, "A", muscle)
        self.resolve_top(game)
        packet_a_after = json.dumps(game.packet("pilot:A", full=True))
        self.assertNotIn(secret.ref, packet_a_after)
        self.assertIn(secret.ref, json.dumps(game.packet("pilot:B", full=True)))

    def test_granted_encore_activation_combat_and_sacrifice_replay_deterministically(self):
        game = self.session(70451014)
        gm = self.add(game.engine, GRAVEMOTHER_NAME, seat="A", zone="battlefield", ref="GM-A")
        muscle = self.add(game.engine, "Muscle Sliver", seat="A", zone="graveyard", ref="MUSCLE")
        self.assert_closed(game, gm)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self._activate_granted_encore(game, "A", muscle)
        hash_stack = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(hash_stack, authoritative_state_hash(replayed.state))
        self.resolve_top(game)
        hash_resolved = authoritative_state_hash(game.state)
        replayed_after = self.replay(game, load=True)
        self.assertEqual(hash_resolved, authoritative_state_hash(replayed_after.state))
        self._advance_to_end_step_trigger(game)
        self.resolve_top(game)
        hash_end = authoritative_state_hash(game.state)
        replayed_end = self.replay(game, load=True)
        self.assertEqual(hash_end, authoritative_state_hash(replayed_end.state))

    def test_handler_validation_and_mana_value_mutations_rejected(self):
        handler = GraveyardEncoreGrantHandler()
        valid = {
            "handler_id": GRAVEYARD_ENCORE_MV_GRANT_HANDLER,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "predicate": SLIVER_GRAVEYARD_CREATURE_PREDICATE.to_dict(),
            "cost_source": GRAVEYARD_ENCORE_MV_COST_SOURCE,
            "child_semantic_key": f"{GRAVEMOTHER_ORACLE_ID}:ability:granted:front:n2",
        }
        predicate, child_key = handler.validate(valid)
        self.assertEqual(SLIVER_GRAVEYARD_CREATURE_PREDICATE, predicate)
        self.assertEqual(valid["child_semantic_key"], child_key)
        mutations = (
            {**valid, "handler_id": "tampered.handler"},
            {**valid, "schema_version": 2},
            {**valid, "event": "activate"},
            {**valid, "cost_source": "fixed"},
            {**valid, "child_semantic_key": "bad-key"},
            {**valid, "extra": True},
            {**valid, "predicate": {**valid["predicate"], "zones": ["hand"]}},
            {**valid, "predicate": {**valid["predicate"], "subtypes_all": ["elf"]}},
        )
        for mutated in mutations:
            with self.assertRaises(SemanticNodeError, msg=str(mutated)):
                handler.validate(mutated)
        for bad_mv in (-1, 1.5, True, float("inf"), "two"):
            with self.assertRaises(SemanticNodeError, msg=str(bad_mv)):
                card_graveyard_encore_mana_value({"mana_value": bad_mv})


if __name__ == "__main__":
    unittest.main()
