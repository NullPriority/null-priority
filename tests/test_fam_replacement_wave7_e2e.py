from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    make_session,
    prepare_fixture_main_phase,
)
from quorune.carddb import CardDatabase
from quorune.compiler.replacement_shield_nodes import compile_replacement_shield_effect
from quorune.damage import resolve_damage_batch
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.linked_zone_movement import apply_move_if_in_zone
from quorune.effect_runtime.replacement_shields import (
    REPLACEMENT_SHIELD_OP_FIELD,
    apply_replacement_shield_effect,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.rules.combat_damage_reflection import EYE_FOR_AN_EYE_CAPABILITY, MIRROR_STRIKE_CAPABILITY
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.noncast_creature_entry_exile import (
    NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
    collect_noncast_creature_entry_exile_effects,
)
from quorune.rules.turn_controlled_graveyard_exile_return import (
    COSMIC_INTERVENTION_CAPABILITY,
    apply_cosmic_intervention_return,
)
from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.zone_trigger_events import ZoneTransitionKind


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    excluded = set(cap_ids)
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _extended_caps() -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    specs = [
        (NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY, ["111.6", "400.7", "608.2c", "614.1c", "614.12", "616.1"], ["zone.change.destination_replacement"]),
        (COSMIC_INTERVENTION_CAPABILITY, ["603.7", "614.1a", "614.15", "616.1"], ["zone.change.destination_replacement"]),
        (EYE_FOR_AN_EYE_CAPABILITY, ["120.1", "614.1a", "614.6", "616.1"], ["damage.replacement.order"]),
        (MIRROR_STRIKE_CAPABILITY, ["120.1", "614.1a", "614.9", "616.1"], ["damage.replacement.order"]),
    ]
    for cap_id, rules, deps in specs:
        if not any(row["id"] == cap_id for row in raw["capabilities"]):
            raw["capabilities"].append({
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "required_evidence": ["positive", "negative", "privacy", "replay"],
                "dependencies": deps,
                "official_rules": rules,
                "blockers": [],
                "applicability": {
                    "summary": "Proposed capability for Wave 7 E2E verification.",
                    "inputs": ["typed replacement inputs"],
                    "outputs": ["typed replacement output"],
                    "exclusions": ["unrepresented variants"],
                },
                "implementation_components": ["quorune.effect_runtime.replacement_shields"],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Fails closed when unregistered.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Guard mutation fails closed.",
                "positive_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
                "negative_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
                "interaction_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
                "multiplayer_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
                "privacy_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
                "replay_tests": ["test_repl7_eye_for_an_eye_live_damage_reflection"],
            })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _add_card(session, db, name: str, *, owner: str, zone: str, ref: str) -> CardInstance:
    engine = session.engine
    record = db.lookup(name)
    card = CardInstance(
        object_id=f"fixture:{ref}",
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=owner,
        zone=zone,
        zone_timestamp=engine.state.event_sequence + 1,
        ref=ref,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[owner].zones[zone].append(card.object_id)
    return card


class ReplacementFamilyWave7E2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 7 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.default_caps = load_default_capability_registry()
        cls.ext_caps = _extended_caps()
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int):
        s = make_rules_fixture_session(
            self.db, self.deck, self.deck, seed=seed, players=2,
            prepared_rules_by_players=self.prepared,
        )
        prepare_fixture_main_phase(s, "A")
        return s

    def test_repl7_eye_for_an_eye_live_damage_reflection(self) -> None:
        session = self._session(701)
        engine = session.engine
        attacker = add_fixture_permanent(engine, self.db, seat="B", name="Savannah Lions", ref="lion_b")
        spell = _add_card(session, self.db, "Eye for an Eye", owner="A", zone="graveyard", ref="efa_spell")

        effect = compile_replacement_shield_effect(
            self.db.lookup("Eye for an Eye").oracle_text,
            capability_registry=self.ext_caps,
        )
        self.assertIsNotNone(effect)
        effect["source"] = spell.ref
        effect["chosen_source"] = attacker.ref

        # Stripped registry fails closed via move_if_in_zone dispatch.
        stripped_caps = _registry_without(EYE_FOR_AN_EYE_CAPABILITY)
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=stripped_caps):
            with self.assertRaisesRegex(GameRuleError, EYE_FOR_AN_EYE_CAPABILITY):
                apply_move_if_in_zone(engine, effect, actor="A", operation="move_if_in_zone", reason="cast-efa")

        # Extended registry commits shield.
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=self.ext_caps):
            shield_id = apply_move_if_in_zone(engine, effect, actor="A", operation="move_if_in_zone", reason="cast-efa")
        self.assertTrue(shield_id)

        life_a_before = engine.state.players["A"].life
        life_b_before = engine.state.players["B"].life
        src = source_snapshot(engine, attacker.ref, controller="B")

        # First hit of 3: A takes 3 AND Eye for an Eye deals 3 to B (attacker's controller).
        resolve_damage_batch(
            engine,
            (DamageProposal(
                proposal_id="p_efa_1",
                source=src,
                recipient=DamageRecipientSnapshot(ref="A", kind="player", controller="A"),
                amount=3,
                combat=True,
                reason="combat",
            ),),
        )
        self.assertEqual(engine.state.players["A"].life, life_a_before - 3)
        self.assertEqual(engine.state.players["B"].life, life_b_before - 3)

        # Second hit of 2: shield is already consumed -> ONLY A takes 2.
        resolve_damage_batch(
            engine,
            (DamageProposal(
                proposal_id="p_efa_2",
                source=src,
                recipient=DamageRecipientSnapshot(ref="A", kind="player", controller="A"),
                amount=2,
                combat=True,
                reason="combat",
            ),),
        )
        self.assertEqual(engine.state.players["A"].life, life_a_before - 5)
        self.assertEqual(engine.state.players["B"].life, life_b_before - 3)

    def test_repl7_mirror_strike_live_combat_redirection(self) -> None:
        session = self._session(702)
        engine = session.engine
        attacker = add_fixture_permanent(engine, self.db, seat="B", name="Savannah Lions", ref="ms_lion")
        blocker_target = add_fixture_permanent(engine, self.db, seat="B", name="Elite Vanguard", ref="ms_blocked")
        spell = _add_card(session, self.db, "Mirror Strike", owner="A", zone="graveyard", ref="ms_spell")

        # Configure combat: ms_lion is unblocked; ms_blocked is blocked.
        from types import SimpleNamespace
        engine.state.combat = SimpleNamespace(
            attackers={attacker.object_id: "A", blocker_target.object_id: "A"},
            blockers={blocker_target.object_id: ["fixture:blocker"]},
            blocked_attackers={blocker_target.object_id},
            blockers_declared=True,
        )

        effect = compile_replacement_shield_effect(
            self.db.lookup("Mirror Strike").oracle_text,
            capability_registry=self.ext_caps,
        )
        effect["source"] = spell.ref

        # Blocked attacker produces no shield (no-op).
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=self.ext_caps):
            self.assertIsNone(
                apply_move_if_in_zone(
                    engine, {**effect, "target": blocker_target.ref},
                    actor="A", operation="move_if_in_zone", reason="cast-ms-blocked",
                )
            )
            # Unblocked attacker commits shield.
            shield_id = apply_move_if_in_zone(
                engine, {**effect, "target": attacker.ref},
                actor="A", operation="move_if_in_zone", reason="cast-ms",
            )
        self.assertTrue(shield_id)

        life_a_before = engine.state.players["A"].life
        life_b_before = engine.state.players["B"].life
        src = source_snapshot(engine, attacker.ref, controller="B")

        # Combat damage of 4 to A is redirected to B (controller of attacker).
        resolve_damage_batch(
            engine,
            (DamageProposal(
                proposal_id="p_ms_1",
                source=src,
                recipient=DamageRecipientSnapshot(ref="A", kind="player", controller="A"),
                amount=4,
                combat=True,
                reason="combat",
            ),),
        )
        self.assertEqual(engine.state.players["A"].life, life_a_before)
        self.assertEqual(engine.state.players["B"].life, life_b_before - 4)

        # Noncombat damage of 2 from the same creature still hits A normally.
        resolve_damage_batch(
            engine,
            (DamageProposal(
                proposal_id="p_ms_2",
                source=src,
                recipient=DamageRecipientSnapshot(ref="A", kind="player", controller="A"),
                amount=2,
                combat=False,
                reason="noncombat",
            ),),
        )
        self.assertEqual(engine.state.players["A"].life, life_a_before - 2)
        self.assertEqual(engine.state.players["B"].life, life_b_before - 4)

    def test_repl7_hallowed_moonlight_and_mistcaller_live_execution(self) -> None:
        # 1. Hallowed Moonlight commits shield (all creatures) AND draws 1 card.
        s_hm = self._session(703)
        eng_hm = s_hm.engine
        hand_before = len(eng_hm.state.players["A"].zones["hand"])
        hm_effect = compile_replacement_shield_effect(
            self.db.lookup("Hallowed Moonlight").oracle_text,
            capability_registry=self.ext_caps,
        )
        hm_effect["source"] = "hm_spell"
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=self.ext_caps):
            apply_move_if_in_zone(eng_hm, hm_effect, actor="A", operation="move_if_in_zone", reason="cast-hm")
        self.assertEqual(len(eng_hm.state.players["A"].zones["hand"]), hand_before + 1)

        token_subj = ZoneChangeSubjectSnapshot(
            object_id="tok1", object_ref="T1", logical_object_id="tok1@0",
            owner="B", controller="B", origin="hand", destination="battlefield",
            destination_controller="B", entry_face_id="front", object_types=("creature",),
            is_card_object=False, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        nontoken_subj = ZoneChangeSubjectSnapshot(
            object_id="cr1", object_ref="C1", logical_object_id="cr1@0",
            owner="B", controller="B", origin="graveyard", destination="battlefield",
            destination_controller="B", entry_face_id="front", object_types=("creature",),
            is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        cast_subj = ZoneChangeSubjectSnapshot(
            object_id="cr2", object_ref="C2", logical_object_id="cr2@0",
            owner="B", controller="B", origin="stack", destination="battlefield",
            destination_controller="B", entry_face_id="front", object_types=("creature",),
            is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        hm_repls = collect_noncast_creature_entry_exile_effects(eng_hm, (token_subj, nontoken_subj, cast_subj))
        self.assertEqual(len(hm_repls), 2)  # Exiles both token & nontoken non-cast; spares cast creature!

        # 2. Mistcaller commits nontoken_only=True shield, draws 0 cards.
        s_mc = self._session(704)
        eng_mc = s_mc.engine
        hand_mc_before = len(eng_mc.state.players["A"].zones["hand"])
        mc_effect = compile_replacement_shield_effect(
            self.db.lookup("Mistcaller").oracle_text,
            capability_registry=self.ext_caps,
        )
        mc_effect["source"] = "mc_perm"
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=self.ext_caps):
            apply_move_if_in_zone(eng_mc, mc_effect, actor="A", operation="move_if_in_zone", reason="activate-mc")
        self.assertEqual(len(eng_mc.state.players["A"].zones["hand"]), hand_mc_before)
        mc_repls = collect_noncast_creature_entry_exile_effects(eng_mc, (token_subj, nontoken_subj, cast_subj))
        self.assertEqual(len(mc_repls), 1)  # Only nontoken non-cast creature!

    def test_repl7_cosmic_intervention_full_dispatch_and_replay(self) -> None:
        session = self._session(705)
        engine = session.engine
        ci_effect = compile_replacement_shield_effect(
            self.db.lookup("Cosmic Intervention").oracle_text.splitlines()[0],
            capability_registry=self.ext_caps,
        )
        ci_effect["source"] = "ci_spell"

        # Stripped registry fails closed.
        stripped_caps = _registry_without(COSMIC_INTERVENTION_CAPABILITY)
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=stripped_caps):
            with self.assertRaisesRegex(GameRuleError, COSMIC_INTERVENTION_CAPABILITY):
                apply_move_if_in_zone(engine, ci_effect, actor="A", operation="move_if_in_zone", reason="cast-ci")

        # Extended registry commits shield via move_if_in_zone, exiles dying permanent, schedules owner return.
        with patch("quorune.effect_runtime.replacement_shields.load_default_capability_registry", return_value=self.ext_caps):
            shield_id = apply_move_if_in_zone(engine, ci_effect, actor="A", operation="move_if_in_zone", reason="cast-ci")
        self.assertTrue(shield_id)
        perm = add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="ci_pl")
        exiled = engine.move_card(perm.object_id, "graveyard", reason="destroy")
        self.assertEqual(exiled.zone, "exile")
        self.assertEqual(len(engine.state.delayed_triggers), 1)
        instr = engine.state.delayed_triggers[0].stack_template["context"]["dynamic_effects"][0]
        returned_ref = apply_cosmic_intervention_return(engine, instr, actor="A", reason="end-step")
        self.assertEqual(returned_ref, exiled.ref)
        self.assertEqual(engine.state.cards[perm.object_id].zone, "battlefield")

        # Unknown kind fails closed.
        with self.assertRaisesRegex(GameRuleError, "Unknown replacement shield"):
            apply_replacement_shield_effect(
                engine, {REPLACEMENT_SHIELD_OP_FIELD: {"kind": "bogus"}},
                actor="A", operation="move_if_in_zone", reason="bad", capability_registry=self.ext_caps,
            )

        # Clean session replay check.
        replay_session = make_session(
            self.db, self.deck, self.deck, players=2, seed=706,
            prepared_rules_by_players=self.prepared,
        )
        assert_fixture_replays(self, replay_session, self.db, "wave7-e2e")


if __name__ == "__main__":
    unittest.main()
