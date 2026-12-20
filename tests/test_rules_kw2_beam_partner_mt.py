"""Hub test suite for KW2 closure: Beam me up, Partner (Akroma), Mentor & Training.

Covers:
1. CR 702.196a: Possibility Storm routes stack spell removal through
   ``remove_and_move_stack_item`` (Beam me up leave-stack redirect).
2. CR 702.196b: Marooned lowers its untap-step restriction clause to
   ``untap-step-prohibit-enchanted-permanent-v1`` alongside ``cant-be-beamed-up-continuous-v1``.
3. CR 702.124n: Akroma, Vision of Ixidor multi-keyword pump trigger (deduplication,
   protection/hexproof variants, CR 702.124n partner matching, resolution-time lock,
   fail-closed compiler gate).
4. CR 702.134c & 702.149c: Cross-controller stack-copy acceptance in
   ``attack_transition_engine_adapter.py``, ``mentor.py``, and ``attack_counter_triggers.py``,
   while non-copy controller tampering still fails closed.
5. CR 702.134c: Aegis of the Legion equipped-creature Mentor listener (resolution-time
   attachment check + shield counter via canonical ``place_counters``).
6. CR 702.149c: Savior of Ollenbock Training linked exile (battlefield + graveyard,
   self-exclusion, up-to-one no-op, CR 607.2a/610.3 pre-resolution LTB separation,
   owner-control LTB return).

Every test method is uniquely prefixed ``test_kw2_``.
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import os
from pathlib import Path
import unittest
from unittest import mock

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune.attack_counter_triggers import (
    ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY,
    TRAINING_PLACED_COUNTERS_FIELD,
    AttackCounterTriggerOccurrence,
    TrainingResolvedOccurrence,
    record_training_placed_counters,
)
from quorune.attack_transition_engine_adapter import (
    prepare_attack_keyword_trigger_resolution,
)
from quorune.attack_transition_model import (
    AttackObjectIdentity,
    AttackTransitionError,
)
from quorune.ability_fragments import CombatKeywordTriggerKind
from quorune.beam_me_up import (
    BEAM_ME_UP_CAPABILITY_ID,
    BEAM_ME_UP_STACK_ANNOTATION,
    MAROONED_NAME,
    remove_and_move_stack_item,
)
from quorune.carddb import CardDatabase
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    CommanderPairingDeclaration,
    CommanderPairingKind,
)
from quorune.compiler.dependency_gate import DependencyGate
from quorune.mentor import (
    MENTOR_TRIGGER_SEMANTIC_KEY,
    MentorResolvedOccurrence,
    MentorTriggerOccurrence,
)
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.akroma_vision_of_ixidor import (
    AKROMA_COMBAT_PUMP_CAPABILITY_ID,
    AKROMA_COMBAT_PUMP_TEMPLATE_ID,
    AKROMA_IXIDOR_NAME,
    count_akroma_keywords,
    resolve_akroma_combat_trigger,
)
from quorune.rules.capabilities import CapabilityClosure, load_default_capability_registry
from quorune.rules.kw_mentor_training_cards import (
    AEGIS_MENTOR_SHIELD_CAPABILITY_ID,
    AEGIS_MENTOR_SHIELD_TEMPLATE_ID,
    AEGIS_OF_THE_LEGION_NAME,
    SAVIOR_EXILE_TEMPLATE_ID,
    SAVIOR_OF_OLLENBOCK_NAME,
    SAVIOR_RETURN_TEMPLATE_ID,
    SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID,
    aegis_should_trigger_on_mentor,
    is_valid_savior_exile_target,
    resolve_aegis_mentor_shield_trigger,
    resolve_savior_ltb_return,
    resolve_savior_training_exile,
)
from quorune.rules.partner_references import PARTNER_REFERENCE_DECLARATIONS_ANNOTATION
from quorune.rules.possibility_storm import (
    PossibilityStormTriggerBinding,
    resolve_possibility_storm_trigger,
)
from quorune.rules.possibility_storm import PossibilityStormSource
from quorune.errors import StateInvariantError


def _synthetic_gate(
    caps: tuple[str, ...],
    profile: str = "commander_review",
    blockers: tuple[str, ...] = (),
) -> DependencyGate:
    closure = CapabilityClosure(
        requested=caps,
        reachable=caps,
        profile=profile,
        trusted=not blockers,
        blockers=blockers,
        registry_fingerprint="0" * 64,
        evidence_fingerprint="0" * 64,
        fingerprint="0" * 64,
    )
    return DependencyGate(blockers=blockers, capabilities=caps, closure=closure)


def _decl(kind: CommanderPairingKind, partner_name: str | None = None, key: str | None = None):
    return CommanderPairingDeclaration(
        kind=kind,
        capability_id=PAIRING_CAPABILITY_BY_KIND[kind],
        program_key=key or f"prog:{kind.value}:{partner_name or ''}",
        partner_name=partner_name,
    )


class _FakeCounterResult:
    def __init__(self, subject_id: str, placed: int, incarnation: str):
        self.subject_kind = "permanent"
        self.subject_id = subject_id
        self.counter_name = "+1/+1"
        self.placed = placed
        self.committed_transition = type("T", (), {"incarnation": incarnation})()


class Kw2BeamPartnerMtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ci_db, cls.mishra, cls.zimone = load_assets()
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if pinned and Path(pinned).exists():
            cls.db = CardDatabase(pinned)
        else:
            cls.db = cls._ci_db

    @classmethod
    def tearDownClass(cls):
        if cls.db is not cls._ci_db:
            cls.db.close()
        cls._ci_db.close()

    def _new_4p(self, seed: int):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=seed, auto_pass_empty=False
        )
        keep_all(session)
        return session.engine

    def test_kw2_marooned_lowers_untap_step_restriction_and_gates_beam_me_up(self):
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        from pathlib import Path
        base_reg = load_default_capability_registry()
        raw_without = read_capability_registry_document(Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json")
        raw_without["capabilities"] = [c for c in raw_without["capabilities"] if c["id"] != BEAM_ME_UP_CAPABILITY_ID]
        reg_without = CapabilityRegistry(raw_without, _owns_document=True)
        reg_without.mark_evidence_verified(base_reg._evidence_fingerprint)
        rec = self.db.lookup(MAROONED_NAME)
        ir_blocked = compile_oracle_card(
            rec, capability_registry=reg_without, capability_profile="commander_review"
        )
        untap_nodes = [
            n
            for n in ir_blocked.faces[0].nodes
            if n.template_id == "untap-step-prohibit-enchanted-permanent-v1"
        ]
        beam_nodes_blocked = [
            n for n in ir_blocked.faces[0].nodes if n.template_id == "cant-be-beamed-up-continuous-v1"
        ]
        self.assertEqual(1, len(untap_nodes))
        self.assertTrue(untap_nodes[0].exact)
        self.assertEqual(1, len(beam_nodes_blocked))
        self.assertFalse(beam_nodes_blocked[0].exact)

        gate = _synthetic_gate((BEAM_ME_UP_CAPABILITY_ID,))
        with (
            mock.patch(
                "quorune.compiler.p2_wire_kw_beam_partner.explicit_capabilities_gate",
                side_effect=lambda caps, **kw: gate
                if caps == (BEAM_ME_UP_CAPABILITY_ID,)
                else _synthetic_gate(tuple(caps)),
            ),
            mock.patch(
                "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                side_effect=lambda caps, **kw: gate
                if caps == (BEAM_ME_UP_CAPABILITY_ID,)
                else _synthetic_gate(tuple(caps)),
            ),
        ):
            ir_ok = compile_oracle_card(
                rec, capability_registry=base_reg, capability_profile="commander_review"
            )
        beam_nodes_ok = [
            n for n in ir_ok.faces[0].nodes if n.template_id == "cant-be-beamed-up-continuous-v1"
        ]
        self.assertEqual(1, len(beam_nodes_ok))
        self.assertTrue(beam_nodes_ok[0].exact)
        self.assertTrue(beam_nodes_ok[0].lowerable)

    def test_kw2_possibility_storm_routes_through_remove_and_move_stack_item(self):
        engine = self._new_4p(702196901)
        storm = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="kw2-ps")
        energize_rec = self.db.lookup("Energize")
        spell_card = CardInstance(
            object_id="fixture:kw2-bmu-spell",
            ref="kw2-bmu-spell",
            oracle_id=energize_rec.oracle_id,
            printed_name=energize_rec.name,
            owner="A",
            controller="A",
            zone="stack",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
            annotations={BEAM_ME_UP_STACK_ANNOTATION: {"cost": "{1}{U}"}},
        )
        engine.state.cards[spell_card.object_id] = spell_card
        stack_item = StackItem(
            stack_id="stack:kw2-bmu",
            ref="S-kw2-bmu",
            kind="spell",
            controller="A",
            label="Energize",
            card_object_id=spell_card.object_id,
            visibility=list(engine.seats),
            context={"beam_me_up_cast": True},
        )
        engine.state.stack.append(stack_item)
        binding = PossibilityStormTriggerBinding(
            source=PossibilityStormSource(
                source_object_id=storm.object_id,
                source_logical_object_id=storm.logical_object_id,
                source_ref=storm.ref,
                controller="A",
            ),
            caster="A",
            spell_stack_id=stack_item.stack_id,
            spell_object_id=spell_card.object_id,
            spell_ref=spell_card.ref,
            spell_logical_object_id=spell_card.logical_object_id,
            spell_types=("sorcery",),
        )
        with mock.patch(
            "quorune.beam_me_up.remove_and_move_stack_item",
            wraps=remove_and_move_stack_item,
        ) as spy:
            res = resolve_possibility_storm_trigger(engine, binding, choose_cast=False, rng_seed=3)
        self.assertTrue(spy.called)
        self.assertTrue(res.spell_exiled)
        self.assertNotIn(stack_item, engine.state.stack)

    def test_kw2_akroma_multi_keyword_pump_and_partner_variants_4p(self):
        engine = self._new_4p(702124901)
        akroma = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-akroma")
        ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-ally")
        other_no_kw = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-plain")
        bg_ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-bg")

        # Duplicate flying + two protection variants + hexproof from blue + partner with -> count = 4!
        ally.annotations["copy_overrides"] = {
            "type_line": "Creature — Angel",
            "keywords": [
                "Flying",
                "flying",
                "Protection from black",
                "Protection from red",
                "Hexproof from blue",
            ],
        }
        ally.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = (
            _decl(CommanderPairingKind.PARTNER_WITH, "Pir, Imaginative Rascal"),
        )
        # choose a Background must NOT count as 'partner' under CR 702.124n.
        bg_ally.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = (
            _decl(CommanderPairingKind.CHOOSE_A_BACKGROUND),
        )
        akroma.annotations["copy_overrides"] = {
            "type_line": "Legendary Creature — Angel",
            "keywords": ["Flying", "First strike", "Vigilance", "Trample"],
        }
        matched = count_akroma_keywords(engine, ally)
        self.assertEqual(("flying", "hexproof", "protection", "partner"), matched)
        self.assertEqual((), count_akroma_keywords(engine, bg_ally))

        applied = resolve_akroma_combat_trigger(
            engine, akroma, controller="A", stack_ref="S-kw2-akroma"
        )
        self.assertEqual({ally.object_id: 4}, applied)
        self.assertNotIn(akroma.object_id, applied)
        self.assertNotIn(other_no_kw.object_id, applied)

        # Compiler gate is exact with trusted default registry, and fails closed when absent.
        base_reg = load_default_capability_registry()
        rec = self.db.lookup(AKROMA_IXIDOR_NAME)
        ir_default = compile_oracle_card(
            rec, capability_registry=base_reg, capability_profile="commander_review"
        )
        nodes_d = [n for n in ir_default.faces[0].nodes if n.template_id == AKROMA_COMBAT_PUMP_TEMPLATE_ID]
        self.assertEqual(1, len(nodes_d))
        self.assertTrue(nodes_d[0].exact)
        with (
            mock.patch(
                "quorune.compiler.p2_wire_kw_beam_partner.explicit_capabilities_gate",
                return_value=_synthetic_gate((), blockers=("synthetic:missing",)),
            ),
            mock.patch(
                "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                return_value=_synthetic_gate((), blockers=("synthetic:missing",)),
            ),
        ):
            ir_blocked = compile_oracle_card(
                rec, capability_registry=base_reg, capability_profile="commander_review"
            )
        nodes_b = [n for n in ir_blocked.faces[0].nodes if n.template_id == AKROMA_COMBAT_PUMP_TEMPLATE_ID]
        self.assertEqual(1, len(nodes_b))
        self.assertFalse(nodes_b[0].exact)
        with (
            mock.patch(
                "quorune.compiler.p2_wire_kw_beam_partner.explicit_capabilities_gate",
                return_value=_synthetic_gate(("format.commander.pairing.partner", AKROMA_COMBAT_PUMP_CAPABILITY_ID)),
            ),
            mock.patch(
                "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                return_value=_synthetic_gate(("format.commander.pairing.partner", AKROMA_COMBAT_PUMP_CAPABILITY_ID)),
            ),
        ):
            ir_ok = compile_oracle_card(
                rec, capability_registry=base_reg, capability_profile="commander_review"
            )
        nodes_ok = [n for n in ir_ok.faces[0].nodes if n.template_id == AKROMA_COMBAT_PUMP_TEMPLATE_ID]
        self.assertEqual(1, len(nodes_ok))
        self.assertTrue(nodes_ok[0].exact)

    def test_kw2_cross_controller_stack_copy_mentor_and_training_4p(self):
        engine = self._new_4p(702134901)
        src = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-src")
        tgt = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-tgt")
        src_ident = AttackObjectIdentity(src.object_id, src.logical_object_id, src.ref)
        other_ident = AttackObjectIdentity(tgt.object_id, tgt.logical_object_id, tgt.ref)

        # Mentor occurrence controlled originally by A, copied by B.
        m_occ = MentorTriggerOccurrence.create(
            transition_id="atk-1",
            controller="A",
            source=src_ident,
            source_power=3,
            instance_index=0,
        )
        m_tampered = StackItem(
            stack_id="st-m-bad",
            ref="S-m-bad",
            kind="triggered_ability",
            controller="B",
            label="Mentor tampered",
            source_object_id=src.object_id,
            semantic_key=MENTOR_TRIGGER_SEMANTIC_KEY,
            visibility=list(engine.seats),
            context={"event": "combat.attack_transition", "mentor_trigger": m_occ.to_dict()},
            targets=[tgt.ref],
        )
        with self.assertRaises(StateInvariantError):
            prepare_attack_keyword_trigger_resolution(engine, m_tampered)
        with self.assertRaises(AttackTransitionError):
            MentorResolvedOccurrence.from_stack_item(m_tampered)

        m_copy = StackItem(
            stack_id="st-m-copy",
            ref="S-m-copy",
            kind="triggered_ability_copy",
            controller="B",
            label="Mentor copy",
            source_object_id=src.object_id,
            semantic_key=MENTOR_TRIGGER_SEMANTIC_KEY,
            visibility=list(engine.seats),
            context={
                "event": "combat.attack_transition",
                "mentor_trigger": m_occ.to_dict(),
                "copied_from_stack": "S-m-orig",
            },
            targets=[tgt.ref],
        )
        engine.state.stack.append(m_copy)
        with mock.patch.object(engine, "_begin_resolve_item") as begin_m:
            self.assertTrue(prepare_attack_keyword_trigger_resolution(engine, m_copy))
        self.assertTrue(begin_m.called)
        engine.state.stack.pop()
        m_resolved = MentorResolvedOccurrence.from_stack_item(m_copy)
        self.assertEqual("B", m_resolved.controller)
        self.assertEqual(src.ref, m_resolved.source_ref)

        # Training occurrence controlled originally by A, copied by B.
        from quorune.attack_counter_triggers import AttackerPowerSnapshot, TrainingQualification

        t_qual = TrainingQualification(
            source=src_ident,
            attacker_powers=(
                AttackerPowerSnapshot(src_ident, 1),
                AttackerPowerSnapshot(other_ident, 3),
            ),
        )
        t_occ = AttackCounterTriggerOccurrence.create(
            transition_id="atk-2",
            kind=CombatKeywordTriggerKind.TRAINING,
            controller="A",
            source=src_ident,
            instance_index=0,
            qualification=t_qual,
        )
        t_tampered = StackItem(
            stack_id="st-t-bad",
            ref="S-t-bad",
            kind="triggered_ability",
            controller="B",
            label="Training tampered",
            source_object_id=src.object_id,
            semantic_key=ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY,
            visibility=list(engine.seats),
            context={"event": "combat.attack_transition", "attack_counter_trigger": t_occ.to_dict()},
        )
        with self.assertRaises(StateInvariantError):
            prepare_attack_keyword_trigger_resolution(engine, t_tampered)
        with self.assertRaises(AttackTransitionError):
            TrainingResolvedOccurrence.from_stack_item(t_tampered)

        t_copy = StackItem(
            stack_id="st-t-copy",
            ref="S-t-copy",
            kind="triggered_ability_copy",
            controller="B",
            label="Training copy",
            source_object_id=src.object_id,
            semantic_key=ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY,
            visibility=list(engine.seats),
            context={
                "event": "combat.attack_transition",
                "attack_counter_trigger": t_occ.to_dict(),
                "copied_from_stack": "S-t-orig",
                "currently_resolving": True,
            },
        )
        engine.state.stack.append(t_copy)
        with mock.patch.object(engine, "_begin_resolve_item") as begin_t:
            self.assertTrue(prepare_attack_keyword_trigger_resolution(engine, t_copy))
        self.assertTrue(begin_t.called)
        record_training_placed_counters(
            engine, (_FakeCounterResult(src.object_id, 1, src.logical_object_id),)
        )
        self.assertEqual(1, t_copy.context.get(TRAINING_PLACED_COUNTERS_FIELD, 0))
        t_resolved = TrainingResolvedOccurrence.from_stack_item(t_copy)
        self.assertEqual("B", t_resolved.controller)

    def test_kw2_aegis_of_the_legion_and_savior_of_ollenbock_4p(self):
        engine = self._new_4p(702149901)
        # Aegis of the Legion: checks attachment at mentor resolution time!
        aegis = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="kw2-aegis")
        mentor_c = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-mentor")
        mentee = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-mentee")
        resolved = MentorResolvedOccurrence(
            source_ref=mentor_c.ref,
            source_logical_object_id=mentor_c.logical_object_id,
            target_ref=mentee.ref,
            controller="A",
            resolved_ability="S-m1",
        )
        # Unattached -> False; attached -> True + places 1 shield counter.
        self.assertFalse(aegis_should_trigger_on_mentor(engine, aegis, resolved))
        aegis.attached_to = mentor_c.object_id
        self.assertTrue(aegis_should_trigger_on_mentor(engine, aegis, resolved))
        placed = resolve_aegis_mentor_shield_trigger(
            engine, aegis, target_object_id=mentee.object_id, target_logical_object_id=mentee.logical_object_id
        )
        self.assertEqual(1, placed)
        self.assertEqual(1, engine.state.cards[mentee.object_id].counters.get("shield", 0))

        # Savior of Ollenbock: self-exclusion, up-to-one no-op, linked exile, owner return, pre-res LTB!
        savior = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kw2-savior")
        stolen_opp = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="kw2-opp")
        stolen_opp.controller = "A"
        self.assertFalse(is_valid_savior_exile_target(engine, savior, savior))
        self.assertTrue(is_valid_savior_exile_target(engine, savior, stolen_opp))
        self.assertEqual(
            {"exiled": False, "linked": False, "object_id": None},
            resolve_savior_training_exile(
                engine, savior, savior_logical_object_id=savior.logical_object_id, target_card=None
            ),
        )
        old_inc = savior.logical_object_id
        res_exile = resolve_savior_training_exile(
            engine, savior, savior_logical_object_id=old_inc, target_card=stolen_opp
        )
        self.assertTrue(res_exile["exiled"])
        self.assertTrue(res_exile["linked"])
        self.assertEqual("exile", engine.state.cards[stolen_opp.object_id].zone)
        returned = resolve_savior_ltb_return(engine, savior, departed_logical_object_id=old_inc)
        self.assertEqual((stolen_opp.object_id,), returned)
        self.assertEqual("battlefield", engine.state.cards[stolen_opp.object_id].zone)
        self.assertEqual("B", engine.state.cards[stolen_opp.object_id].controller)

        # Pre-resolution LTB (CR 607.2a / 610.3): exiled card is NOT linked for return.
        victim2 = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="kw2-v2")
        res_unlinked = resolve_savior_training_exile(
            engine, savior, savior_logical_object_id="stale-incarnation-id", target_card=victim2
        )
        self.assertTrue(res_unlinked["exiled"])
        self.assertFalse(res_unlinked["linked"])
        self.assertEqual((), resolve_savior_ltb_return(engine, savior, departed_logical_object_id="stale-incarnation-id"))
        self.assertEqual("exile", engine.state.cards[victim2.object_id].zone)

        # Compiler exact (trusted default registry) & fail-closed check for Aegis & Savior.
        base_reg = load_default_capability_registry()
        for name, expected_templates in (
            (AEGIS_OF_THE_LEGION_NAME, (AEGIS_MENTOR_SHIELD_TEMPLATE_ID,)),
            (SAVIOR_OF_OLLENBOCK_NAME, (SAVIOR_EXILE_TEMPLATE_ID, SAVIOR_RETURN_TEMPLATE_ID)),
        ):
            rec = self.db.lookup(name)
            ir_d = compile_oracle_card(rec, capability_registry=base_reg, capability_profile="commander_review")
            for tmpl in expected_templates:
                nodes = [n for n in ir_d.faces[0].nodes if n.template_id == tmpl]
                self.assertEqual(1, len(nodes))
                self.assertTrue(nodes[0].exact)
            with (
                mock.patch(
                    "quorune.compiler.p2_wire_kw_mentor_training.explicit_capabilities_gate",
                    return_value=_synthetic_gate((), blockers=("synthetic:missing",)),
                ),
                mock.patch(
                    "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                    return_value=_synthetic_gate((), blockers=("synthetic:missing",)),
                ),
            ):
                ir_b = compile_oracle_card(rec, capability_registry=base_reg, capability_profile="commander_review")
            for tmpl in expected_templates:
                nodes = [n for n in ir_b.faces[0].nodes if n.template_id == tmpl]
                self.assertEqual(1, len(nodes))
                self.assertFalse(nodes[0].exact)
