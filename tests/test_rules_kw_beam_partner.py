"""Live 4P & compiler tests for CR 702.196a/b (Beam me up) and CR 702.124n (Partner).

Every test method is uniquely prefixed ``test_kw_bp_``.
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase

from common import (
    add_fixture_permanent,
    keep_all,
    load_assets,
    make_session,
    register_current_fixture_programs,
)
from quorune.beam_me_up import (
    BEAM_ME_UP_CAPABILITY_ID,
    BEAM_ME_UP_OPTION_ID,
    BEAM_ME_UP_STACK_ANNOTATION,
    CANT_BE_BEAMED_UP_ANNOTATION,
    MAROONED_NAME,
    SCOTTY_NAME,
    BeamMeUpError,
    BeamMeUpSpec,
    active_cant_be_beamed_up_effects,
    beam_me_up_leave_stack_destination,
    beam_me_up_stack_replacement,
    build_beam_me_up_option,
    commit_beam_me_up_return,
    compile_beam_me_up,
    compile_cant_be_beamed_up_clause,
    creature_can_be_beamed_up,
    eligible_beam_me_up_creatures,
    is_admitted_beam_me_up_option,
    is_beam_me_up_stack_item,
    mark_beam_me_up_stack_item,
    redirect_beam_me_up_stack_departure,
    remove_and_move_stack_item,
    scotty_granted_beam_me_up_spec,
    validate_beam_me_up_commit,
)
from quorune.cast_lifecycles import (
    fixed_cast_lifecycle_resolution_destination,
    fixed_cast_lifecycle_subject_replacements,
)
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    TAGGED_PARTNER_KINDS,
    CommanderPairingDeclaration,
    CommanderPairingKind,
    PartnerReference,
)
from quorune.compiler.p2_wire_kw_beam_partner import BEAM_ME_UP_CARDS
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.additional_tap_costs import reject_unbound_cast_declarations
from quorune.rules.casting.beam_me_up import (
    beam_me_up_base_options,
    beam_me_up_stack_context,
    commit_beam_me_up_cast_payment,
    compiled_beam_me_up_spec,
    mark_card_beamed_up,
    validate_beam_me_up_proposal,
)
from quorune.rules.partner_references import (
    AKROMA_IXIDOR_NAME,
    AN_UNEARTHLY_CHILD_NAME,
    PARTNER_REFERENCE_DECLARATIONS_ANNOTATION,
    PARTNER_REFERENCE_TEMPLATE_ID,
    ROSE_NOBLE_NAME,
    PartnerReferenceSpec,
    akroma_has_partner_bonus,
    compile_partner_reference_effect,
    live_card_partner_effect_matches,
    lower_partner_reference_clause,
    parse_partner_reference_phrase,
    rose_noble_cast_triggers,
    unearthly_child_reveal_matches,
)
from quorune.zone_transitions import ZoneTransitionOwner


def _trusted_beam_gate():
    """Return a synthetic trusted DependencyGate simulating Hub capability registration."""
    from quorune.compiler.dependency_gate import DependencyGate
    from quorune.rules.capabilities import CapabilityClosure

    closure = CapabilityClosure(
        requested=(BEAM_ME_UP_CAPABILITY_ID,),
        reachable=(BEAM_ME_UP_CAPABILITY_ID, "zone.change.destination_replacement"),
        profile="commander_review",
        trusted=True,
        blockers=(),
        registry_fingerprint="0" * 64,
        evidence_fingerprint="0" * 64,
        fingerprint="0" * 64,
    )
    return DependencyGate(
        blockers=(),
        capabilities=(BEAM_ME_UP_CAPABILITY_ID,),
        closure=closure,
    )


def _db_card(engine, db, name: str, *, ref: str, seat: str = "A", zone: str = "battlefield") -> CardInstance:
    record = db.lookup(name)
    register_current_fixture_programs(
        db, engine.semantics, (record,), profile=engine.state.config.review_profile
    )
    card = CardInstance(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _decl(kind: CommanderPairingKind, partner_name: str | None = None, key: str | None = None):
    return CommanderPairingDeclaration(
        kind=kind,
        capability_id=PAIRING_CAPABILITY_BY_KIND[kind],
        program_key=key or f"prog:{kind.value}:{partner_name or ''}",
        partner_name=partner_name,
    )


class RulesKwBeamMeUpTests(unittest.TestCase):
    """CR 702.196a & 702.196b — compiler, proposal/commit, redirects, and continuous effects."""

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

    def test_kw_bp_all_printed_beam_me_up_sorceries_compile_and_gate(self):
        from unittest import mock
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        from pathlib import Path

        base_reg = load_default_capability_registry()
        raw_without = read_capability_registry_document(Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json")
        raw_without["capabilities"] = [c for c in raw_without["capabilities"] if c["id"] != BEAM_ME_UP_CAPABILITY_ID]
        reg_without = CapabilityRegistry(raw_without, _owns_document=True)
        reg_without.mark_evidence_verified(base_reg._evidence_fingerprint)
        trusted_gate = _trusted_beam_gate()
        for name in BEAM_ME_UP_CARDS:
            rec = self.db.lookup(name)
            with self.subTest(card=name):
                # Without capability registered: lowered node MUST fail closed.
                ir_blocked = compile_oracle_card(
                    rec, capability_registry=reg_without, capability_profile="commander_review"
                )
                bmu_nodes_blocked = [
                    n for n in ir_blocked.faces[0].nodes if n.template_id == "beam-me-up-fixed-mana-v1"
                ]
                self.assertEqual(1, len(bmu_nodes_blocked))
                self.assertFalse(bmu_nodes_blocked[0].exact)
                self.assertTrue(bmu_nodes_blocked[0].residual_ids)

                # With capability trusted: the Beam me up node itself becomes exact!
                with (
                    mock.patch(
                        "quorune.compiler.p2_wire_kw_beam_partner.explicit_capabilities_gate",
                        return_value=trusted_gate,
                    ),
                    mock.patch(
                        "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                        return_value=trusted_gate,
                    ),
                ):
                    ir_ok = compile_oracle_card(
                        rec, capability_registry=base_reg, capability_profile="commander_review"
                    )
                bmu_nodes_ok = [
                    n for n in ir_ok.faces[0].nodes if n.template_id == "beam-me-up-fixed-mana-v1"
                ]
                self.assertEqual(1, len(bmu_nodes_ok))
                self.assertTrue(bmu_nodes_ok[0].exact)
                self.assertEqual((), bmu_nodes_ok[0].residual_ids)

    def test_kw_bp_marooned_and_scotty_clauses_compile_and_gate(self):
        from unittest import mock
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        from pathlib import Path

        base_reg = load_default_capability_registry()
        raw_without = read_capability_registry_document(Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json")
        raw_without["capabilities"] = [c for c in raw_without["capabilities"] if c["id"] != BEAM_ME_UP_CAPABILITY_ID]
        reg_without = CapabilityRegistry(raw_without, _owns_document=True)
        reg_without.mark_evidence_verified(base_reg._evidence_fingerprint)
        trusted_gate = _trusted_beam_gate()

        self.assertEqual(
            "enchanted_permanent",
            compile_cant_be_beamed_up_clause(
                "Enchanted permanent doesn't untap during its controller's untap step and can't be beamed up."
            )["scope"],
        )
        self.assertEqual(
            "self_grant",
            compile_cant_be_beamed_up_clause(
                "Scotty can't be beamed up to cast a spell this way."
            )["grant_source"],
        )

        for name, expected_tmpl, expect_exact_when_trusted in (
            (MAROONED_NAME, "cant-be-beamed-up-continuous-v1", True),
            (SCOTTY_NAME, "beam-me-up-graveyard-grant-v1", True),
        ):
            rec = self.db.lookup(name)
            with self.subTest(card=name):
                ir_blocked = compile_oracle_card(
                    rec, capability_registry=reg_without, capability_profile="commander_review"
                )
                nodes_blocked = [n for n in ir_blocked.faces[0].nodes if n.template_id == expected_tmpl]
                self.assertEqual(1, len(nodes_blocked))
                self.assertFalse(nodes_blocked[0].exact)

                with (
                    mock.patch(
                        "quorune.compiler.p2_wire_kw_beam_partner.explicit_capabilities_gate",
                        return_value=trusted_gate,
                    ),
                    mock.patch(
                        "quorune.compiler.p2_face_registry.explicit_capabilities_gate",
                        return_value=trusted_gate,
                    ),
                ):
                    ir_ok = compile_oracle_card(
                        rec, capability_registry=base_reg, capability_profile="commander_review"
                    )
                nodes_ok = [n for n in ir_ok.faces[0].nodes if n.template_id == expected_tmpl]
                self.assertEqual(1, len(nodes_ok))
                self.assertEqual(expect_exact_when_trusted, nodes_ok[0].exact)

    def test_kw_bp_beam_me_up_proposal_commit_and_security_guard_4p(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=702196801, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine

        # Put a real printed Beam me up sorcery in A's graveyard.
        spell = _db_card(engine, self.db, "Open Communications", ref="kwbp-open-comm", seat="A", zone="graveyard")
        stolen = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="kwbp-stolen")
        stolen.controller = "A"

        # Unbound imitation dicts MUST remain strictly rejected!
        for unbound in (
            {"id": "cast+beam_me_up"},
            {"payment": "beam_me_up_return"},
            {"id": BEAM_ME_UP_OPTION_ID},
            {"id": BEAM_ME_UP_OPTION_ID, "kind": "alternate", "source_zone": "graveyard"},
        ):
            with self.subTest(unbound=unbound):
                self.assertFalse(is_admitted_beam_me_up_option(unbound))
                with self.assertRaisesRegex(ValueError, "Beam me up"):
                    reject_unbound_cast_declarations(unbound)

        # Admitted option builds from the graveyard spell and passes the guard.
        options = beam_me_up_base_options(engine, "A", spell)
        self.assertEqual(1, len(options))
        opt = options[0]
        self.assertTrue(is_admitted_beam_me_up_option(opt))
        reject_unbound_cast_declarations(opt)
        self.assertEqual("beam_me_up", opt["id"])
        self.assertEqual(2, opt["requirements"]["GENERIC"])
        self.assertEqual(1, opt["requirements"]["U"])

        # Revalidate and commit payment -> stolen creature bounces to OWNER B's hand!
        spec, creature, grant_source = validate_beam_me_up_proposal(engine, "A", spell, opt)
        self.assertIsNone(grant_source)
        self.assertIs(creature, stolen)
        self.assertEqual(BeamMeUpSpec.from_cost("{2}{U}"), spec)
        commit_beam_me_up_cast_payment(engine, "A", spell, opt)
        self.assertEqual("hand", engine.state.cards[stolen.object_id].zone)
        self.assertIn(stolen.object_id, engine.state.players["B"].zones["hand"])
        self.assertNotIn(stolen.object_id, engine.state.players["A"].zones["hand"])

        # Stack context and annotation are populated cleanly.
        ctx = beam_me_up_stack_context(opt)
        self.assertIn("beam_me_up_cast", ctx)
        mark_card_beamed_up(spell, opt)
        self.assertIn(BEAM_ME_UP_STACK_ANNOTATION, spell.annotations)

        # Stale receipt fails closed.
        with self.assertRaises(BeamMeUpError):
            validate_beam_me_up_proposal(engine, "A", spell, opt)

    def test_kw_bp_marooned_aura_continuous_effect_4p(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=702196802, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine

        spell = _db_card(engine, self.db, "Energize", ref="kwbp-energize", seat="A", zone="graveyard")
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kwbp-bear")
        marooned = _db_card(engine, self.db, MAROONED_NAME, ref="kwbp-marooned", seat="B", zone="battlefield")
        marooned.attached_to = bear.object_id
        bear.attachments.append(marooned.object_id)

        # While Marooned is attached on battlefield, bear can't be beamed up (CR 702.196b).
        effects = active_cant_be_beamed_up_effects(engine, bear)
        self.assertEqual(1, len(effects))
        self.assertIsNone(effects[0].grant_source)
        self.assertFalse(creature_can_be_beamed_up(bear, host=engine))
        self.assertNotIn(bear.object_id, {c.object_id for c in eligible_beam_me_up_creatures(engine, "A")})
        self.assertEqual([], beam_me_up_base_options(engine, "A", spell))
        with self.assertRaises(BeamMeUpError):
            commit_beam_me_up_return(engine, "A", bear)

        # Removing Marooned immediately restores eligibility (continuous effect ends).
        ZoneTransitionOwner(engine).move_card(marooned.object_id, "graveyard", reason="kwbp_destroy_aura")
        self.assertEqual((), active_cant_be_beamed_up_effects(engine, bear))
        self.assertTrue(creature_can_be_beamed_up(bear, host=engine))
        self.assertIn(bear.object_id, {c.object_id for c in eligible_beam_me_up_creatures(engine, "A")})
        self.assertEqual(1, len(beam_me_up_base_options(engine, "A", spell)))

    def test_kw_bp_scotty_grant_and_self_exclusion_ruling_4p(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=702196803, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine

        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"

        scotty = _db_card(engine, self.db, SCOTTY_NAME, ref="kwbp-scotty", seat="A", zone="battlefield")
        ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kwbp-ally")
        # Plain sorcery with NO printed Beam me up: gets granted by Scotty!
        plain_sorcery = _db_card(engine, self.db, "Divination", ref="kwbp-divination", seat="A", zone="graveyard")
        # Printed Beam me up sorcery: keeps its own printed cost (Scotty IS eligible to pay it!).
        printed_bmu = _db_card(engine, self.db, "Open Communications", ref="kwbp-open-scotty", seat="A", zone="graveyard")
        # Creature in graveyard: NOT granted Beam me up (Scotty ruling: instant/sorcery only!).
        creature_gy = _db_card(engine, self.db, "Grizzly Bears", ref="kwbp-gy-bear", seat="A", zone="graveyard")

        self.assertIsNone(scotty_granted_beam_me_up_spec(engine, "A", creature_gy))
        granted = scotty_granted_beam_me_up_spec(engine, "A", plain_sorcery)
        self.assertIsNotNone(granted)
        spec, grant_source = granted
        self.assertEqual(BeamMeUpSpec.from_cost("{2}{U}"), spec)
        self.assertEqual(scotty.logical_object_id, grant_source)

        # Scotty CANNOT be beamed up to pay his own granted cost!
        self.assertFalse(creature_can_be_beamed_up(scotty, host=engine, grant_source=grant_source))
        self.assertTrue(creature_can_be_beamed_up(ally, host=engine, grant_source=grant_source))
        with self.assertRaises(BeamMeUpError):
            build_beam_me_up_option(
                engine,
                "A",
                plain_sorcery,
                spec,
                return_creature_id=scotty.object_id,
                grant_source=grant_source,
            )

        # Scotty CAN be beamed up to pay Open Communications' OWN printed Beam me up cost!
        printed_spec, printed_grant = compiled_beam_me_up_spec(engine, "A", printed_bmu)
        self.assertIsNone(printed_grant)
        self.assertTrue(creature_can_be_beamed_up(scotty, host=engine, grant_source=None))
        printed_opt = build_beam_me_up_option(
            engine,
            "A",
            printed_bmu,
            printed_spec,
            return_creature_id=scotty.object_id,
            grant_source=None,
        )
        validated = validate_beam_me_up_commit(
            engine, "A", printed_bmu, printed_spec, printed_opt, grant_source=None
        )
        self.assertIs(validated, scotty)

        # Outside A's main phase, Scotty's graveyard grant disappears.
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        self.assertIsNone(scotty_granted_beam_me_up_spec(engine, "A", plain_sorcery))

    def test_kw_bp_non_counter_stack_departure_redirects_to_exile_4p(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=702196804, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        spec = BeamMeUpSpec.from_cost("{2}{U}")

        for idx, dest in enumerate(("hand", "library", "graveyard", "battlefield")):
            with self.subTest(destination=dest):
                card = _db_card(engine, self.db, "Open Communications", ref=f"kwbp-dep-{idx}", seat="A", zone="stack")
                item = StackItem(
                    stack_id=f"stack-kwbp-{idx}",
                    ref=f"S-KWBP-{idx}",
                    kind="spell",
                    controller="A",
                    label="Open Communications",
                    source_object_id=card.object_id,
                    card_object_id=card.object_id,
                    visibility=["A", "B", "C", "D"],
                )
                mark_beam_me_up_stack_item(item, spec, card=card)
                self.assertTrue(is_beam_me_up_stack_item(item))
                self.assertEqual("exile", beam_me_up_leave_stack_destination(item, dest))
                self.assertEqual("exile", fixed_cast_lifecycle_resolution_destination(item, dest))

                # Self-replacement effect is registered on the stack card incarnation.
                repl = beam_me_up_stack_replacement(card)
                self.assertIsNotNone(repl)
                self.assertIn(
                    repl.effect_id,
                    {r.effect_id for r in fixed_cast_lifecycle_subject_replacements(engine.state.cards, (card.object_id,))},
                )

                engine.state.stack.append(item)
                zone, moved = remove_and_move_stack_item(
                    engine,
                    item,
                    dest,
                    reason=f"kwbp_non_counter_{dest}",
                    position="top" if dest == "library" else None,
                )
                self.assertEqual("exile", zone)
                self.assertEqual("exile", moved.zone)
                self.assertNotIn(item, engine.state.stack)
                self.assertNotIn(BEAM_ME_UP_STACK_ANNOTATION, moved.annotations)


class RulesKwPartnerReferenceTests(unittest.TestCase):
    """CR 702.124n — compiler lowering and live 4P predicates across all 8 pairing kinds."""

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

    def test_kw_bp_partner_reference_lowering_all_eight_kinds(self):
        k = CommanderPairingKind
        cases = (
            ("partner", None, None, True),
            ("partner with Pir, Imaginative Rascal", k.PARTNER_WITH, "Pir, Imaginative Rascal", False),
            ("partner with", k.PARTNER_WITH, None, False),
            ("choose a background", k.CHOOSE_A_BACKGROUND, None, False),
            ("doctor's companion", k.DOCTORS_COMPANION, None, False),
            ("partner—character select", k.PARTNER_CHARACTER_SELECT, None, False),
            ("partner—father & son", k.PARTNER_FATHER_AND_SON, None, False),
            ("partner—friends forever", k.PARTNER_FRIENDS_FOREVER, None, False),
            ("friends forever", k.PARTNER_FRIENDS_FOREVER, None, False),
            ("partner—survivors", k.PARTNER_SURVIVORS, None, False),
        )
        for phrase, expected_kind, expected_name, expected_agg in cases:
            with self.subTest(phrase=phrase):
                parsed = parse_partner_reference_phrase(phrase)
                self.assertIsNotNone(parsed)
                self.assertEqual(expected_kind, parsed.kind)
                self.assertEqual(expected_name, parsed.partner_name)

                effect = compile_partner_reference_effect(phrase, mode="trigger_filter")
                self.assertIsNotNone(effect)
                self.assertEqual("match_partner_ability", effect["op"])
                self.assertEqual(expected_agg, effect["reference"]["aggregate"])
                spec = PartnerReferenceSpec.from_dict(effect["reference"])
                self.assertEqual(parsed, spec.to_partner_reference())

        self.assertEqual(
            k.DOCTORS_COMPANION,
            lower_partner_reference_clause("a card with doctor's companion").kind,
        )
        self.assertIsNone(
            lower_partner_reference_clause("creature spell with partner").kind
        )
        self.assertIsNone(parse_partner_reference_phrase("partner with itself"))

    def test_kw_bp_partner_reference_cards_compile_via_p2_registry(self):
        reg = load_default_capability_registry()
        for name, expect_exact in (
            (ROSE_NOBLE_NAME, True),
            (AN_UNEARTHLY_CHILD_NAME, True),
            (AKROMA_IXIDOR_NAME, False),  # multi-keyword pump stays honestly non-exact
        ):
            rec = self.db.lookup(name)
            with self.subTest(card=name):
                ir = compile_oracle_card(
                    rec, capability_registry=reg, capability_profile="commander_review"
                )
                ref_nodes = [
                    n
                    for n in ir.faces[0].nodes
                    if n.template_id == PARTNER_REFERENCE_TEMPLATE_ID
                    or any(
                        isinstance(h, dict) and h.get("handler_id") == PARTNER_REFERENCE_TEMPLATE_ID
                        for h in n.handlers
                    )
                ]
                self.assertEqual(1, len(ref_nodes))
                self.assertEqual(expect_exact, ref_nodes[0].exact)

    def test_kw_bp_partner_reference_live_4p_matrix(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=702124801, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        k = CommanderPairingKind
        generic_kinds = {k.PARTNER, k.PARTNER_WITH, *TAGGED_PARTNER_KINDS}

        rose = _db_card(engine, self.db, ROSE_NOBLE_NAME, ref="kwbp-rose", seat="A", zone="battlefield")
        # Non-creature card with doctor's companion: Unearthly Child matches, Rose Noble does NOT!
        noncreature_dc = add_fixture_permanent(engine, self.db, seat="A", name="Sol Ring", ref="kwbp-nc-dc")
        noncreature_dc.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = (_decl(k.DOCTORS_COMPANION),)
        self.assertFalse(rose_noble_cast_triggers(engine, noncreature_dc, caster="A", rose_noble_card=rose))
        self.assertTrue(unearthly_child_reveal_matches(engine, noncreature_dc))

        for actual in k:
            with self.subTest(actual=actual):
                bear = add_fixture_permanent(
                    engine, self.db, seat="A", name="Grizzly Bears", ref=f"kwbp-pr-{actual.name}"
                )
                pw_name = "Pir, Imaginative Rascal" if actual is k.PARTNER_WITH else None
                bear.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = (_decl(actual, pw_name),)

                # Akroma's unqualified "partner" matches the 6 partner-named kinds only!
                self.assertEqual(actual in generic_kinds, akroma_has_partner_bonus(engine, bear))
                # Exact kind matching across all 8 variants:
                for requested in k:
                    self.assertEqual(
                        actual is requested,
                        live_card_partner_effect_matches(engine, bear, PartnerReference(requested)),
                    )
                # Rose Noble & An Unearthly Child match ONLY Doctor's companion (not other partner kinds).
                self.assertEqual(
                    actual is k.DOCTORS_COMPANION,
                    rose_noble_cast_triggers(engine, bear, caster="A", rose_noble_card=rose),
                )
                self.assertEqual(
                    actual is k.DOCTORS_COMPANION,
                    unearthly_child_reveal_matches(engine, bear),
                )

        # Case-insensitive Partner with name matching on live card:
        pw_card = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="kwbp-pw-name")
        pw_card.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = (
            _decl(k.PARTNER_WITH, "Pir, Imaginative Rascal"),
        )
        self.assertTrue(
            live_card_partner_effect_matches(
                engine, pw_card, PartnerReference(k.PARTNER_WITH, "pir, imaginative rascal")
            )
        )
        self.assertFalse(
            live_card_partner_effect_matches(
                engine, pw_card, PartnerReference(k.PARTNER_WITH, "Toothy, Imaginary Friend")
            )
        )
        # Fail closed when explicit snapshot is empty or malformed.
        pw_card.annotations[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION] = ()
        self.assertFalse(live_card_partner_effect_matches(engine, pw_card, PartnerReference()))


if __name__ == "__main__":
    unittest.main()
