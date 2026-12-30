"""E2E catalog action tests for Combat Calligrapher (attacker_declared_defender_token).

Covers ``Combat Calligrapher`` (``ee7ebbc1-2f9e-4867-a522-424869b6d772``):
- Exact Oracle IR compilation and ``strict=True, blockers=[]`` bindings for all
  three programs (Flying, Inkling attack restriction, and direct-player-attack
  Inkling token trigger).
- Real unmodified ``legal["actions"]`` ``cast:`` of Combat Calligrapher from hand
  by seat ``A``.
- When opponent ``B`` attacks another opponent ``C`` (not ``A``), the triggered
  ability resolves so ``B`` (that attacking player) creates a tapped 2/1 white
  and black Inkling creature token with flying that's attacking ``C``.
- Inklings can't attack ``A`` (Combat Calligrapher's controller) or planeswalkers
  ``A`` controls; rejected declarations leave ``authoritative_state_hash`` unchanged.
- Unique privacy sentinel stays hidden from non-owning principals.
- ``replay(load=True)`` produces the exact same ``authoritative_state_hash``.
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from mechanic_suite_support import (
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.semantics import SemanticRegistry
from quorune.turn_step_owner import TURN_STEPS


_COMBAT_CALLIGRAPHER_NAME = "Combat Calligrapher"
_COMBAT_CALLIGRAPHER_ORACLE_ID = "ee7ebbc1-2f9e-4867-a522-424869b6d772"
_ATTACKER_NAME = "Grizzly Bears"
_PLANESWALKER_NAME = "Jace Beleren"


class AttackerDeclaredDefenderTokenE2ETests(SelectedCatalogFixture, unittest.TestCase):
    """Real e2e_catalog_action suite for Combat Calligrapher."""

    def setUp(self) -> None:
        super().setUp()
        self.use_selected_catalog()

    def _require_card(self):
        card = require_catalog_card(self, self.db, _COMBAT_CALLIGRAPHER_NAME)
        self.assertEqual(_COMBAT_CALLIGRAPHER_ORACLE_ID, card.oracle_id)
        return card

    def _enter_seat_combat_attackers(self, session, seat: str) -> None:
        """Advance to ``seat``'s declare attackers decision via natural priority passing."""
        from dataclasses import replace

        self.prepare(session, mana={})
        session.engine.permissions.invalidate_current()
        state = session.state
        state.pending_decision = None
        state.active_player = state.last_normal_turn_player = seat
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=seat)
        state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        state.phase, state.step = "combat", "beginning_combat"
        state.priority_passes = []
        session.engine._grant_priority(seat)
        session.engine.pump()
        self.checkpoint(session)
        self.until(
            session,
            lambda s: (
                s.state.pending_decision is not None
                and s.state.pending_decision.kind == "combat.attackers"
                and seat in s.state.pending_decision.actors
            ),
        )

    def _resolve_triggers(self, session) -> None:
        """Order pending trigger batches (if any) and resolve the stack."""
        while (
            session.state.pending_decision is not None
            and session.state.pending_decision.kind == "trigger.order"
        ):
            refs = [
                item.ref
                for batch in session.state.pending_trigger_batches
                for item in batch.items
            ]
            scenario.accepted_action(
                self,
                session.act,
                session.pending_principals()[0],
                {"action_id": "order", "triggers": refs},
            )
        self.settle(session)

    def test_combat_calligrapher_compiles_exact_with_strict_bindings(self) -> None:
        card = self._require_card()
        compiled = compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        semantics = SemanticRegistry()
        register_generated_programs(
            self.db,
            semantics,
            (card,),
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_trigger_programs=True,
        )
        programs = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(3, len(programs))
        for prog in programs:
            binding = bind_semantic_program_runtime(
                prog,
                capability_registry=self.registry,
                profile="commander_review",
            )
            self.assertTrue(binding["strict"], (prog.ability_id, binding["blockers"]))
            self.assertEqual([], binding["blockers"], prog.ability_id)

    def test_combat_calligrapher_cast_attack_trigger_restriction_privacy_rollback_replay(
        self,
    ) -> None:
        calligrapher_rec = self._require_card()
        require_catalog_card(self, self.db, _ATTACKER_NAME)
        require_catalog_card(self, self.db, _PLANESWALKER_NAME)

        session = self.session(20260728)
        engine = session.engine

        # Unique privacy sentinel in opponent D's hand.
        sentinel = make_unique_sentinel("combat-calligrapher", "hand")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)
        assert_sentinel_hidden(self, session, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        # Add Combat Calligrapher to A's hand and cast via unmodified legal["actions"].
        calligrapher = self.add(engine, _COMBAT_CALLIGRAPHER_NAME, seat="A", zone="hand")
        attacker_b = self.add(engine, _ATTACKER_NAME, seat="B", zone="battlefield")
        attacker_b.acquired_control_turn_count = -1
        pw_a = self.add(engine, _PLANESWALKER_NAME, seat="A", zone="battlefield")
        self.prepare(session, mana={"W": 1, "C": 3})

        packet_a = session.packet("pilot:A", full=True)
        cast_offer = find_legal_action(
            packet_a,
            prefix="cast:",
            predicate=lambda act: act.get("card") == calligrapher.ref
            or f"cast:{calligrapher.ref}" in str(act.get("id", "")),
        )
        self.assertIsNotNone(cast_offer, f"No legal cast offer for {calligrapher.ref}")
        scenario.accepted_action(
            self,
            session.act,
            "pilot:A",
            {"action_id": cast_offer["id"], "pay": "auto"},
        )
        self.settle(session)
        self.assertEqual("battlefield", calligrapher.zone)
        self.assertEqual("A", calligrapher.controller)
        self.assertEqual(calligrapher_rec.oracle_id, calligrapher.oracle_id)

        # Enter B's declare attackers step.
        self._enter_seat_combat_attackers(session, "B")

        # Negative rollback: wrong seat cannot submit B's attackers.
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act(
                "pilot:D",
                {"action_id": "attack", "attackers": {attacker_b.ref: "C"}},
            ),
        )

        # B attacks opponent C (one of A's opponents) -> trigger creates tapped attacking
        # 2/1 white and black Inkling token with flying under B's control attacking C.
        tokens_before = {
            c.object_id
            for c in engine.state.cards.values()
            if c.zone == "battlefield" and getattr(c, "object_kind", "") == "token"
        }
        scenario.accepted_action(
            self,
            session.act,
            "pilot:B",
            {"action_id": "attack", "attackers": {attacker_b.ref: "C"}},
        )
        self._resolve_triggers(session)

        new_tokens = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield"
            and getattr(c, "object_kind", "") == "token"
            and c.object_id not in tokens_before
        ]
        self.assertEqual(1, len(new_tokens), f"Expected 1 Inkling token, got {new_tokens!r}")
        inkling = new_tokens[0]
        self.assertEqual("B", inkling.controller)
        self.assertTrue(inkling.tapped)
        self.assertEqual(
            "C",
            engine.state.combat.attackers.get(inkling.object_id)
            or engine.state.combat.attackers.get(inkling.ref),
        )
        self.assertEqual(2, engine._numeric_stat(inkling.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(inkling.object_id, "toughness"))
        self.assertIn("flying", engine._combat_keywords(inkling))
        copy_chars = engine._copyable_characteristics(inkling)
        self.assertIn("Inkling", str(copy_chars.get("type_line", "")))
        self.assertEqual({"W", "B"}, set(copy_chars.get("colors", ())))

        # Negative restriction test: next combat, Inkling cannot attack A or A's planeswalker.
        inkling.tapped = False
        inkling.acquired_control_turn_count = -1
        self._enter_seat_combat_attackers(session, "B")
        hash_before_illegal = authoritative_state_hash(session.state)
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": {inkling.ref: "A"}},
            ),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act(
                "pilot:B",
                {"action_id": "attack", "attackers": {inkling.ref: pw_a.ref}},
            ),
        )
        self.assertEqual(hash_before_illegal, authoritative_state_hash(session.state))

        # Legal: Inkling attacking another opponent C is accepted.
        scenario.accepted_action(
            self,
            session.act,
            "pilot:B",
            {"action_id": "attack", "attackers": {inkling.ref: "C"}},
        )
        self._resolve_triggers(session)

        assert_sentinel_hidden(self, session, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, session)


if __name__ == "__main__":
    unittest.main()
