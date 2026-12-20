from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler, fail-closed, live CommanderSession, and replay tests for Eye for an Eye (#107) and Mirror Strike (#133)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement_shield_model import (
    EYE_FOR_AN_EYE_CAPABILITY,
    MIRROR_STRIKE_CAPABILITY,
    ResolvedNextSourceDamageReflect,
    ResolvedUnblockedAttackerRedirect,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.combat_damage_reflection import EYE_FOR_AN_EYE_CHOICE_OP
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _registry_without(base: CapabilityRegistry, *missing_ids: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    blocked = set(missing_ids)
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in blocked]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _export_real_cards_json(db: CardDatabase, names: tuple[str, ...], dest: Path, *, exclude_oracle_ids: set[str] = frozenset()) -> Path:
    entries = []
    for name in names:
        rec = db.lookup(name, fuzzy=False)
        if rec.oracle_id in exclude_oracle_ids:
            continue
        entries.append(
            {
                "oracle_id": rec.oracle_id,
                "name": rec.name,
                "mana_cost": rec.mana_cost,
                "cmc": rec.mana_value,
                "type_line": rec.type_line,
                "oracle_text": rec.oracle_text,
                "power": rec.power,
                "toughness": rec.toughness,
                "loyalty": rec.loyalty,
                "defense": rec.defense,
                "colors": list(rec.colors),
                "color_identity": list(rec.color_identity),
                "keywords": list(rec.keywords),
                "produced_mana": list(rec.produced_mana),
                "layout": rec.layout,
                "released_at": rec.released_at,
                "legalities": dict(rec.legalities),
            }
        )
    dest.write_text(json.dumps({"schema_version": 1, "cards": entries}, indent=2), encoding="utf-8")
    return dest


class EyeForAnEyeAndMirrorStrikeCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.eye_record = cls.db.lookup("Eye for an Eye", fuzzy=False)
        cls.mirror_record = cls.db.lookup("Mirror Strike", fuzzy=False)

    def test_p1_w2_eye_mirror_compile_exact_and_bind_capability_closed(self) -> None:
        for record, expected_cap in (
            (self.eye_record, EYE_FOR_AN_EYE_CAPABILITY),
            (self.mirror_record, MIRROR_STRIKE_CAPABILITY),
        ):
            with self.subTest(card=record.name):
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual(1, len(ir.faces[0].nodes))
                node = ir.faces[0].nodes[0]
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)
                self.assertIn(expected_cap, node.capability_closure)

                cp = compile_best_available_card_program(
                    self.db,
                    record,
                    semantic_registry=SemanticRegistry(include_builtin_packs=False),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(
                    cp,
                    capability_registry=self.registry,
                    profile="commander_review",
                )
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])

        eye_node = compile_oracle_card(
            self.eye_record, capability_registry=self.registry, capability_profile="commander_review"
        ).faces[0].nodes[0]
        self.assertIsNone(eye_node.target_schema)
        self.assertEqual(EYE_FOR_AN_EYE_CHOICE_OP, eye_node.effects[0]["op"])

        mirror_node = compile_oracle_card(
            self.mirror_record, capability_registry=self.registry, capability_profile="commander_review"
        ).faces[0].nodes[0]
        self.assertEqual("unblocked_attacking", mirror_node.target_schema["combat_state"])
        self.assertEqual(1, mirror_node.target_schema["count"])

    def test_p1_w2_eye_mirror_missing_capability_fails_closed(self) -> None:
        for record, cap in (
            (self.eye_record, EYE_FOR_AN_EYE_CAPABILITY),
            (self.mirror_record, MIRROR_STRIKE_CAPABILITY),
        ):
            with self.subTest(card=record.name, stripped=cap):
                stripped = _registry_without(self.registry, cap)
                ir = compile_oracle_card(
                    record,
                    capability_registry=stripped,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status, ir.material_residuals)

    def test_p1_w2_eye_mirror_adjacent_wordings_remain_unsupported(self) -> None:
        for record, old, new in (
            (self.eye_record, "source of your choice", "creature of your choice"),
            (self.eye_record, "to you this turn", "to target player this turn"),
            (self.mirror_record, "target unblocked creature", "target attacking creature"),
            (self.mirror_record, "All combat damage", "All damage"),
        ):
            with self.subTest(card=record.name, new=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                ir = compile_oracle_card(
                    mut,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status, f"Expected non-exact for {new!r}")

    def test_p1_w2_direct_target_parses_unblocked_attacking_creature(self) -> None:
        unblocked = direct_permanent_target_spec("target unblocked creature")
        self.assertIsNotNone(unblocked)
        self.assertEqual("unblocked_attacking", unblocked.combat_state)
        self.assertEqual("unblocked_attacking", unblocked.to_target_schema()["combat_state"])

        blocked = direct_permanent_target_spec("target blocked creature")
        self.assertIsNotNone(blocked)
        self.assertEqual("blocked_attacking", blocked.combat_state)


class EyeForAnEyeAndMirrorStrikeLiveTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        base_fixture = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        existing_ids = {
            row["oracle_id"] for row in json.loads(base_fixture.read_text(encoding="utf-8"))["cards"]
        }
        pinned = CardDatabase(PINNED_DB)
        try:
            extra_json = _export_real_cards_json(
                pinned,
                ("Eye for an Eye", "Mirror Strike", "Hill Giant", "Grizzly Bears", "Savannah Lions"),
                Path(cls.temporary.name) / "p1-w2-eye-mirror-cards.json",
                exclude_oracle_ids=existing_ids,
            )
        finally:
            pinned.close()
        database = Path(cls.temporary.name) / "p1-w2-eye-mirror.sqlite3"
        build_fixture_database(
            [
                base_fixture,
                extra_json,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Eye Mirror Live",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def _advance_to_declare_blockers_with_attackers(self, session, *, attacker_refs: list[str], blocker_pairs: dict[str, str]):
        """Advance from A's turn into B's combat declare_blockers step with chosen attackers/blockers."""
        start_turn = session.state.turn_sequence
        for _ in range(200):
            session.engine.pump()
            decision = session.state.pending_decision
            if decision is None:
                continue
            principal = session.pending_principals()[0]
            if decision.kind == "priority":
                if (
                    session.state.active_player == "B"
                    and session.state.step == "declare_blockers"
                    and decision.actors == ["A"]
                ):
                    return
                self.assertTrue(session.act(principal, {"action_id": "pass"}).ok)
            elif decision.kind == "cleanup.discard":
                actor = decision.actors[0]
                hand = session.state.players[actor].zones["hand"]
                refs = [session.state.cards[oid].ref for oid in hand[: len(hand) - 7]]
                self.assertTrue(session.act(principal, {"action_id": "discard", "cards": refs}).ok)
            elif decision.kind == "combat.attackers":
                if session.state.turn_sequence > start_turn and session.state.active_player == "B":
                    attackers_map = {ref: "A" for ref in attacker_refs}
                    res = session.act(principal, {"action_id": "attack", "attackers": attackers_map})
                    self.assertTrue(res.ok, res.summary)
                else:
                    res = session.act(principal, {"action_id": "attack", "attackers": {}})
                    self.assertTrue(res.ok, res.summary)
            elif decision.kind == "combat.blockers":
                res = session.act(principal, {"action_id": "block", "blocks": blocker_pairs})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing to declare_blockers: {decision.kind}")
        self.fail("Did not reach B's declare_blockers priority for A")

    def test_p1_w2_eye_for_an_eye_live_semantic_choice_reflects_next_damage_once(self) -> None:
        session = self.session(2026_1219_81)
        spell = self.add(session.engine, "Eye for an Eye", seat="A", zone="hand", ref="eye-spell")
        self.assert_closed(session, spell)
        chosen_src = self.add(session.engine, "Hill Giant", seat="B", ref="b-giant")
        other_src = self.add(session.engine, "Grizzly Bears", seat="B", ref="b-bear")

        self.prepare(session, mana={"W": 2})
        self.checkpoint(session)
        self.cast(session, "A", spell)

        # Resolution emits the semantic.choice prompt to choose a damage source.
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        payload = pending.payload_by_actor["A"]
        self.assertEqual(EYE_FOR_AN_EYE_CHOICE_OP, payload.get("operation"))
        legal_refs = payload["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIn(chosen_src.ref, legal_refs)

        # Replay mid-prompt restores the pending semantic choice faithfully.
        session = self.replay(session, load=True)

        # Negative: non-offered/bogus ref is rejected.
        bad = session.act("pilot:A", {"action_id": "choose", "source": "nonexistent-source"})
        self.assertFalse(bad.ok)

        # Positive: choose b-giant as the source.
        ok = session.act("pilot:A", {"action_id": "choose", "source": chosen_src.ref})
        self.assertTrue(ok.ok, ok.summary)
        self.assertIsNone(self.resolve(session))

        shields = [
            eff for eff in (session.state.continuous_effects or ())
            if isinstance(eff, ResolvedNextSourceDamageReflect)
        ]
        self.assertEqual(1, len(shields))
        self.assertEqual(chosen_src.object_id, shields[0].chosen_source_id)
        self.assertEqual(chosen_src.logical_object_id, shields[0].chosen_source_logical_id)
        self.assertFalse(shields[0].consumed)

        # Genuine Game Record v3 replay after shield commit.
        self.replay(session)

        life_a = session.state.players["A"].life
        life_b = session.state.players["B"].life

        # Interaction: damage from a DIFFERENT source does NOT reflect and does NOT consume the shield.
        resolve_damage_batch(
            session.engine,
            (
                damage_proposal(
                    session.engine,
                    proposal_id="dp-eye-other",
                    actor="B",
                    source_ref=other_src.ref,
                    target="A",
                    amount=2,
                    combat=False,
                    reason="non-chosen-source",
                ),
            ),
        )
        self.assertEqual(life_a - 2, session.state.players["A"].life)
        self.assertEqual(life_b, session.state.players["B"].life)

        # Positive: first damage from chosen source deals 3 to A AND 3 to B (its controller).
        resolve_damage_batch(
            session.engine,
            (
                damage_proposal(
                    session.engine,
                    proposal_id="dp-eye-hit1",
                    actor="B",
                    source_ref=chosen_src.ref,
                    target="A",
                    amount=3,
                    combat=False,
                    reason="chosen-source-first",
                ),
            ),
        )
        self.assertEqual(life_a - 5, session.state.players["A"].life)
        self.assertEqual(life_b - 3, session.state.players["B"].life)

        # Negative: second damage from chosen source does NOT reflect (shield already consumed).
        resolve_damage_batch(
            session.engine,
            (
                damage_proposal(
                    session.engine,
                    proposal_id="dp-eye-hit2",
                    actor="B",
                    source_ref=chosen_src.ref,
                    target="A",
                    amount=2,
                    combat=False,
                    reason="chosen-source-second",
                ),
            ),
        )
        self.assertEqual(life_a - 7, session.state.players["A"].life)
        self.assertEqual(life_b - 3, session.state.players["B"].life)

    def test_p1_w2_mirror_strike_live_targets_unblocked_attacker_and_redirects_combat_damage(self) -> None:
        session = self.session(2026_1219_82)
        spell = self.add(session.engine, "Mirror Strike", seat="A", zone="hand", ref="mirror-spell")
        unblocked = self.add(session.engine, "Hill Giant", seat="B", ref="b-unblocked")
        blocked = self.add(session.engine, "Grizzly Bears", seat="B", ref="b-blocked")
        blocker = self.add(session.engine, "Savannah Lions", seat="A", ref="a-blocker")
        self.assert_closed(session, spell)

        self._advance_to_declare_blockers_with_attackers(
            session,
            attacker_refs=[unblocked.ref, blocked.ref],
            blocker_pairs={blocker.ref: blocked.ref},
        )
        session.engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.players["A"].mana_pool.update({"C": 3, "W": 1})
        session.engine._grant_priority("A")
        session.engine.pump()
        self.checkpoint(session)

        self.assertIn(unblocked.object_id, session.state.combat.attackers)
        self.assertIn(blocked.object_id, session.state.combat.attackers)
        self.assertTrue(
            session.state.combat.blockers.get(blocked.object_id),
            f"Expected {blocked.ref} to be blocked; combat={session.state.combat}",
        )
        # Negative: cannot target a blocked attacker or non-attacking creature.
        bad_blocked = session.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [blocked.ref], "pay": "auto"},
        )
        self.assertFalse(bad_blocked.ok)
        bad_blocker = session.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [blocker.ref], "pay": "auto"},
        )
        self.assertFalse(bad_blocker.ok)

        # Positive: cast Mirror Strike targeting the unblocked attacking creature.
        ok = session.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [unblocked.ref], "pay": "auto"},
        )
        self.assertTrue(ok.ok, ok.summary)
        self.assertIsNone(self.resolve(session))

        shields = [
            eff for eff in (session.state.continuous_effects or ())
            if isinstance(eff, ResolvedUnblockedAttackerRedirect)
        ]
        self.assertEqual(1, len(shields))
        self.assertEqual(unblocked.object_id, shields[0].attacker_object_id)
        self.assertEqual(unblocked.logical_object_id, shields[0].attacker_logical_object_id)

        # Replay verification right after Mirror Strike resolution.
        self.replay(session)

        life_a = session.state.players["A"].life
        life_b = session.state.players["B"].life

        # Pass priority out of declare_blockers so combat damage resolves naturally.
        for _ in range(20):
            session.engine.pump()
            if session.state.step != "declare_blockers":
                break
            decision = session.state.pending_decision
            if decision is None:
                continue
            principal = session.pending_principals()[0]
            if decision.kind == "priority":
                self.assertTrue(session.act(principal, {"action_id": "pass"}).ok)

        # Hill Giant (3/3) combat damage to A is redirected to B; A takes 0!
        self.assertEqual(life_a, session.state.players["A"].life)
        self.assertEqual(life_b - 3, session.state.players["B"].life)

        # Interaction: noncombat damage from the same creature still hits A normally.
        resolve_damage_batch(
            session.engine,
            (
                damage_proposal(
                    session.engine,
                    proposal_id="dp-mirror-noncombat",
                    actor="B",
                    source_ref=unblocked.ref,
                    target="A",
                    amount=2,
                    combat=False,
                    reason="noncombat-check",
                ),
            ),
        )
        self.assertEqual(life_a - 2, session.state.players["A"].life)
        self.assertEqual(life_b - 3, session.state.players["B"].life)
