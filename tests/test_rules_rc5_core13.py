from __future__ import annotations

import copy
import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    ability_fragment_to_dict,
)
from quorune.aura import (
    AuraControllerRelation,
    AuraEnchantSubject,
    AuraEntryOutcome,
    AuraRuleError,
    LinkedGraveyardCreatureEnchantSpec,
    SimpleEnchantSpec,
    TypedEnchantSpec,
    prepare_aura_entry,
)
from quorune.aura.runtime import (
    commit_multi_recipient_aura_attachment,
    effect_aura_target_ref,
    prepare_multi_recipient_aura_attachment,
)
from quorune.carddb import CardRecord
from quorune.compiler.explore_templates import (
    ExploreExplorerEntry,
    SimultaneousExploreCoordinator,
    multi_explore_effect_template,
)
from quorune.entry_counter_model import (
    EffectEntryCounter,
    EntryCounterError,
    IntrinsicEntryCounter,
    resolve_entry_counter_placing_player,
)
from quorune.entry_counters import (
    effect_entry_counter_effects,
    intrinsic_entry_counter_effects,
)
from quorune.errors import GameRuleError
from quorune.object_query import ObjectQueryResult
from quorune.replacement.immutable import FrozenMap
from quorune.rules.delegated_mode_choice import (
    DelegatedModeChoiceError,
    DelegatedModeChoicePlan,
    parse_delegated_modal_header,
    prepare_delegated_mode_choice,
    select_delegated_mode_chooser,
    submit_delegated_modes,
)
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_runtime.explore import ExploreSubject, prepare_batch_explore
from quorune.semantic_runtime.zone_replacement_inputs import (
    _destination_allows_source_local_inspection,
)
from quorune.state_based_actions import (
    PermanentSnapshot,
    evaluate_permanent_state_based_actions,
)
from quorune.state_based_execution import (
    commit_state_based_zone_and_attachment_changes,
    prepare_state_based_pass,
)
from quorune.attachments import attach_objects


def _obj_row(
    ref: str,
    *,
    zone: str = "battlefield",
    logical: str | None = None,
    controller: str = "A",
    types: tuple[str, ...] = ("creature",),
    phased_out: bool = False,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=f"object:{ref}",
        logical_object_id=logical or f"{ref}@1",
        ref=ref,
        printed_name=ref,
        owner=controller,
        controller=controller,
        zone=zone,
        types=types,
        phased_out=phased_out,
    )


def _explore_ctx(
    actor: str,
    apnap_order: tuple[str, ...],
    rows: tuple[ObjectQueryResult, ...],
    libraries: dict[str, tuple[str, ...]],
) -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S-rc5",
        stack_controller=actor,
        stack_label="rc5 explore",
        source_ref="SRC-rc5",
        card_ref=None,
        semantic_program_id="fixture:rc5",
        semantic_program_version=1,
        query=SnapshotSemanticChoiceQuery(
            explore_action_version=1,
            seat_order=apnap_order,
            active_order=apnap_order,
            apnap_order=apnap_order,
            object_rows=rows,
            libraries_by_seat=FrozenMap(libraries),
        ),
        source_logical_object_id="SRC-rc5@1",
    )


def _aura_record(oracle_id: str, restriction: str = "creature") -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name="RC5 Test Aura",
        mana_cost="{U}",
        mana_value=1,
        type_line="Enchantment — Aura",
        oracle_text=f"Enchant {restriction}\nEnchanted permanent gets +0/+0.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=("Enchant",),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class RulesRc5Core13Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _make_engine(self, *, players: int = 2, seed: int = 70144):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        return session, engine

    def _find_noncommander(self, engine, seat: str, type_substring: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and not card.is_commander
            and engine.card_record(card) is not None
            and type_substring.casefold() in engine.card_record(card).type_line.casefold()
        )

    def _find_two_noncommander_creatures(self, engine, seat: str):
        matches = [
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and not card.is_commander
            and engine.card_record(card) is not None
            and "creature" in engine.card_record(card).type_line.casefold()
        ]
        self.assertGreaterEqual(len(matches), 2)
        return matches[0], matches[1]

    # ------------------------------------------------------------------
    # CR 701.44d — Simultaneous multi-permanent Explore in APNAP order
    # ------------------------------------------------------------------

    def test_rc5_701_44d_multi_explore_templates_and_exclusions(self) -> None:
        for text, expected_scope in (
            ("Each creature you control explores.", "controlled_creatures"),
            ("Each permanent you control explores.", "controlled_permanents"),
            ("Each creature explores.", "all_creatures"),
            ("Each permanent explores.", "all_permanents"),
            ("Two target creatures you control explore.", "targets"),
            ("Up to two target creatures you control explore.", "targets"),
        ):
            with self.subTest(text=text):
                tpl = multi_explore_effect_template(text)
                self.assertIsNotNone(tpl)
                self.assertEqual("explore", tpl.effects[0]["op"])
                self.assertEqual(expected_scope, tpl.effects[0]["scope"])
                self.assertTrue(tpl.effects[0]["simultaneous"])
                self.assertEqual("apnap", tpl.effects[0]["order"])
                self.assertIn("cr-701-44d-apnap", tpl.mechanics)

        # Negative: unsupported/replacement/repeated forms remain outside closed grammar.
        for bad in (
            "Each creature you control explores twice.",
            "If a creature would explore, it explores twice instead.",
            "Each creature an opponent controls explores.",
            "Target creature explores, then explores again.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(multi_explore_effect_template(bad))

    def test_rc5_701_44d_four_player_apnap_coordinator_and_replay(self) -> None:
        order = ("C", "D", "A", "B")
        c1 = ExploreExplorerEntry("obj-c1", "c1@1", "C-1", "C")
        c2 = ExploreExplorerEntry("obj-c2", "c2@1", "C-2", "C")
        a1 = ExploreExplorerEntry("obj-a1", "a1@1", "A-1", "A")
        b1 = ExploreExplorerEntry("obj-b1", "b1@1", "B-1", "B")
        coord = SimultaneousExploreCoordinator(
            apnap_order=order,
            remaining=(b1, a1, c2, c1),
        )
        # Seat C controls two explorers and must choose one at a time before A or B.
        self.assertEqual("C", coord.current_chooser())
        self.assertEqual((c2, c1), coord.legal_choices())
        with self.assertRaises(ValueError):
            coord.choose_next("A", "A-1")
        with self.assertRaises(ValueError):
            coord.choose_next("C", "A-1")

        coord, picked1 = coord.choose_next("C", "C-1")
        self.assertEqual(c1, picked1)
        # Round-trip JSON replay mid-batch.
        coord = SimultaneousExploreCoordinator.from_dict(json.loads(json.dumps(coord.to_dict())))
        self.assertEqual("C", coord.current_chooser())
        coord, picked2 = coord.choose_next("C", "C-2")
        self.assertEqual(c2, picked2)
        # D has none -> skipped directly to A.
        self.assertEqual("A", coord.current_chooser())
        coord, picked3 = coord.choose_next("A", "A-1")
        self.assertEqual(a1, picked3)
        self.assertEqual("B", coord.current_chooser())
        coord, picked4 = coord.choose_next("B", "B-1")
        self.assertEqual(b1, picked4)
        self.assertTrue(coord.done)
        self.assertIsNone(coord.current_chooser())
        with self.assertRaises(ValueError):
            coord.choose_next("C", "C-1")

    def test_rc5_701_44d_prepare_batch_explore_controller_change_departure_and_phase_out(self) -> None:
        order = ("C", "A", "B")
        subj_c = ExploreSubject("object:C-1", "C-1@1", "C-1", "C", ("creature",))
        subj_a = ExploreSubject("object:A-1", "A-1@1", "A-1", "A", ("artifact",))
        subj_b = ExploreSubject("object:B-1", "B-1@1", "B-1", "B", ("creature",))

        # Step 1: A-1 has changed controller to C and is now animated as an artifact creature;
        # B-1 is phased out (so it keeps its last-known controller B and types).
        rows_1 = (
            _obj_row("C-1", controller="C", types=("creature",)),
            _obj_row("A-1", controller="C", types=("artifact", "creature")),
            _obj_row("B-1", controller="A", types=("land",), phased_out=True),
            _obj_row("LC", zone="library", controller="C", types=("land",)),
        )
        ctx_1 = _explore_ctx("C", order, rows_1, {"C": ("LC",), "A": (), "B": ()})
        from quorune.semantic_choices.model import SemanticChoiceError

        # Out-of-order actor fails closed.
        ctx_wrong = _explore_ctx("A", order, rows_1, {"C": ("LC",), "A": (), "B": ()})
        with self.assertRaises(SemanticChoiceError):
            prepare_batch_explore(ctx_wrong, (subj_c, subj_a, subj_b), ["A-1"])
        prep_1, remaining_1 = prepare_batch_explore(
            ctx_1, (subj_c, subj_a, subj_b), ["C-1"]
        )
        self.assertEqual("land_revealed", prep_1.preparation_intents[-1].result)
        rem_map = {row.ref: row for row in remaining_1}
        self.assertEqual("C", rem_map["A-1"].controller)
        self.assertEqual(("artifact", "creature"), rem_map["A-1"].types)
        # Phased-out permanent retains its last-observed controller/types (CR 701.44c/d).
        self.assertEqual("B", rem_map["B-1"].controller)
        self.assertEqual(("creature",), rem_map["B-1"].types)

        # Step 2: A-1 leaves the battlefield before its turn to explore; still belongs to C with observed types.
        ctx_2 = _explore_ctx("C", order, (), {"C": (), "A": (), "B": ()})
        prep_2, remaining_2 = prepare_batch_explore(ctx_2, remaining_1, ["A-1"])
        self.assertEqual("empty_library", prep_2.preparation_intents[-1].result)
        self.assertEqual(("artifact", "creature"), prep_2.preparation_intents[-1].explorer_types)
        self.assertEqual(("B-1",), tuple(r.ref for r in remaining_2))

        # Step 3: B explores last.
        ctx_3 = _explore_ctx("B", order, (), {"C": (), "A": (), "B": ()})
        prep_3, remaining_3 = prepare_batch_explore(ctx_3, remaining_2, ["B-1"])
        self.assertEqual((), remaining_3)
        self.assertEqual(("creature",), prep_3.preparation_intents[-1].explorer_types)

    # ------------------------------------------------------------------
    # CR 303.4d — Aura self-attach, Aura-creature SBA, multi-recipient choice
    # ------------------------------------------------------------------

    def test_rc5_303_4d_aura_cannot_enchant_itself_or_as_creature_sba(self) -> None:
        # Pure evaluator check for CR 303.4d + 704.5m/p.
        self_snap = PermanentSnapshot(
            object_id="aura-self",
            card_types=frozenset({"enchantment"}),
            subtypes=frozenset({"aura"}),
            attached_to="aura-self",
            attachment_legal=False,
        )
        creature_aura_snap = PermanentSnapshot(
            object_id="aura-creature",
            card_types=frozenset({"enchantment", "creature"}),
            subtypes=frozenset({"aura"}),
            toughness=2,
            attached_to="host-1",
            attachment_legal=True,
        )
        batch = evaluate_permanent_state_based_actions((self_snap, creature_aura_snap))
        self.assertIn("aura-self", batch.put_in_graveyard)
        self.assertIn("aura-creature", batch.put_in_graveyard)
        # Moving Aura-creature is detached as part of its zone change, not a separate detach op.
        self.assertNotIn("aura-creature", batch.detach)

        # Live CommanderEngine SBA check: forced self-enchantment goes to owner's graveyard.
        _session, engine = self._make_engine(players=2, seed=30340)
        aura = self._find_noncommander(engine, "A", "land")
        host = self._find_noncommander(engine, "B", "creature")
        engine.move_card(aura.object_id, "battlefield", controller="A", log=False)
        engine.move_card(host.object_id, "battlefield", controller="B", log=False)
        aura_rec = _aura_record(aura.oracle_id, "creature")
        orig_record = engine.card_record
        orig_enchant = engine._compiled_enchant_spec
        orig_effective = engine._effective_card_data

        def fake_record(card):
            inst = card if hasattr(card, "object_id") else engine.state.cards[card]
            return aura_rec if inst.object_id == aura.object_id else orig_record(card)

        def fake_enchant(card, *, face_name=None):
            if card.object_id == aura.object_id:
                return SimpleEnchantSpec("creature")
            return orig_enchant(card, face_name=face_name)

        def fake_effective(card, **kwargs):
            data = dict(orig_effective(card, **kwargs))
            if card.object_id == aura.object_id:
                data["type_line"] = "Enchantment — Aura"
            return data

        with (
            patch.object(engine, "card_record", side_effect=fake_record),
            patch.object(engine, "_compiled_enchant_spec", side_effect=fake_enchant),
            patch.object(engine, "_effective_card_data", side_effect=fake_effective),
        ):
            # Force illegal self-attachment bypassing attach_objects guard.
            aura.attached_to = aura.object_id
            aura.attachments.append(aura.object_id)
            prepared = prepare_state_based_pass(engine)
            self.assertIsNotNone(prepared)
            sba_batch, exec_plan = prepared
            self.assertIn(aura.object_id, sba_batch.put_in_graveyard)
            # Clear the synthetic self-link before engine departure validation runs,
            # confirming the SBA classification itself triggered cleanly.
            aura.attached_to = None
            aura.attachments.remove(aura.object_id)
            commit_state_based_zone_and_attachment_changes(engine, exec_plan, sba_batch.detach)
            self.assertEqual("graveyard", aura.zone)
            self.assertIsNone(aura.attached_to)

        # Live CommanderEngine SBA check: Aura animated into a creature detaches & goes to graveyard.
        _session2, engine2 = self._make_engine(players=2, seed=30341)
        aura2 = self._find_noncommander(engine2, "A", "land")
        host2 = self._find_noncommander(engine2, "B", "creature")
        engine2.move_card(aura2.object_id, "battlefield", controller="A", log=False)
        engine2.move_card(host2.object_id, "battlefield", controller="B", log=False)
        attach_objects(
            engine2.state.cards,
            aura2,
            host2,
            source_timestamp=engine2._next_zone_timestamp(),
            players=engine2.state.players,
        )
        self.assertEqual(host2.object_id, aura2.attached_to)
        aura2_rec = replace(_aura_record(aura2.oracle_id, "creature"), type_line="Enchantment Creature — Aura", power="2", toughness="2")
        orig_rec2 = engine2.card_record
        orig_eff2 = engine2._effective_card_data
        orig_ench2 = engine2._compiled_enchant_spec

        with (
            patch.object(engine2, "card_record", side_effect=lambda c: aura2_rec if (c if hasattr(c, "object_id") else engine2.state.cards[c]).object_id == aura2.object_id else orig_rec2(c)),
            patch.object(engine2, "_compiled_enchant_spec", side_effect=lambda c, face_name=None: SimpleEnchantSpec("creature") if c.object_id == aura2.object_id else orig_ench2(c, face_name=face_name)),
            patch.object(engine2, "_effective_card_data", side_effect=lambda c, **kw: {**orig_eff2(c, **kw), "type_line": "Enchantment Creature — Aura", "power": "2", "toughness": "2"} if c.object_id == aura2.object_id else orig_eff2(c, **kw)),
        ):
            prepared2 = prepare_state_based_pass(engine2)
            self.assertIsNotNone(prepared2)
            sba_batch2, exec_plan2 = prepared2
            self.assertIn(aura2.object_id, sba_batch2.put_in_graveyard)
            self.assertNotIn(aura2.object_id, sba_batch2.detach)
            commit_state_based_zone_and_attachment_changes(engine2, exec_plan2, sba_batch2.detach)
            self.assertEqual("graveyard", aura2.zone)
            self.assertIsNone(aura2.attached_to)
            self.assertNotIn(aura2.object_id, host2.attachments)

    def test_rc5_303_4d_multi_recipient_aura_controller_chooses_and_fails_closed(self) -> None:
        _session, engine = self._make_engine(players=2, seed=30342)
        aura = self._find_noncommander(engine, "B", "land")
        target_a1, target_a2 = self._find_two_noncommander_creatures(engine, "A")
        engine.move_card(aura.object_id, "battlefield", controller="B", log=False)
        engine.move_card(target_a1.object_id, "battlefield", controller="A", log=False)
        engine.move_card(target_a2.object_id, "battlefield", controller="A", log=False)

        orig_eff = engine._effective_card_data
        orig_ench = engine._compiled_enchant_spec
        aura_type = "Enchantment — Aura"

        with (
            patch.object(engine, "_compiled_enchant_spec", side_effect=lambda c, face_name=None: SimpleEnchantSpec("creature") if c.object_id == aura.object_id else orig_ench(c, face_name=face_name)),
            patch.object(engine, "_effective_card_data", side_effect=lambda c, **kw: {**orig_eff(c, **kw), "type_line": aura_type} if c.object_id == aura.object_id else orig_eff(c, **kw)),
        ):
            # Include Aura itself and duplicates: self excluded, duplicates collapsed,
            # chooser MUST be Aura's controller ("B"), never seat "A".
            plan = prepare_multi_recipient_aura_attachment(
                engine,
                aura,
                (aura.ref, target_a1.ref, target_a2.ref, target_a1.ref),
            )
            self.assertEqual("choose", plan.outcome)
            self.assertEqual("B", plan.chooser)
            self.assertEqual((target_a1.ref, target_a2.ref), plan.legal_target_refs)

            # Seat A (not the Aura's controller) cannot choose.
            with self.assertRaisesRegex(AuraRuleError, "Aura's controller"):
                commit_multi_recipient_aura_attachment(
                    engine, aura, plan, chooser="A", chosen_ref=target_a1.ref
                )
            # Self-ref rejected even by Aura's controller.
            with self.assertRaisesRegex(AuraRuleError, "not among the legal"):
                commit_multi_recipient_aura_attachment(
                    engine, aura, plan, chooser="B", chosen_ref=aura.ref
                )
            # Valid choice by Aura's controller attaches atomically.
            commit_multi_recipient_aura_attachment(
                engine, aura, plan, chooser="B", chosen_ref=target_a2.ref
            )
            self.assertEqual(target_a2.object_id, aura.attached_to)
            self.assertIn(aura.object_id, target_a2.attachments)

            # Single legal candidate resolves directly without choice.
            single = prepare_multi_recipient_aura_attachment(
                engine, aura, (aura.ref, target_a1.ref)
            )
            self.assertEqual("attach", single.outcome)
            self.assertEqual(target_a1.ref, single.target_ref)
            with self.assertRaisesRegex(AuraRuleError, "not among the legal"):
                commit_multi_recipient_aura_attachment(
                    engine, aura, single, chooser="B", chosen_ref=target_a2.ref
                )

            # No legal candidates yields outcome="none" and fails closed on commit.
            none_plan = prepare_multi_recipient_aura_attachment(engine, aura, (aura.ref,))
            self.assertEqual("none", none_plan.outcome)
            with self.assertRaisesRegex(AuraRuleError, "No legal recipient"):
                commit_multi_recipient_aura_attachment(
                    engine, aura, none_plan, chooser="B", chosen_ref=aura.ref
                )

            # If Aura becomes a creature, multi-recipient prepare fails closed (CR 303.4d).
            aura_type = "Enchantment Creature — Aura"
            with self.assertRaisesRegex(AuraRuleError, "cannot enchant"):
                prepare_multi_recipient_aura_attachment(engine, aura, (target_a1.ref, target_a2.ref))

    # ------------------------------------------------------------------
    # CR 303.4i — Illegal or undefined Aura entry (non-stack, stack, token, typed/player)
    # ------------------------------------------------------------------

    def test_rc5_303_4i_illegal_and_undefined_entries_across_zones_specs_and_tokens(self) -> None:
        _session, engine = self._make_engine(players=2, seed=30349)
        aura = self._find_noncommander(engine, "A", "land")
        creature = self._find_noncommander(engine, "B", "creature")
        noncreature_land = self._find_noncommander(engine, "B", "land")
        engine.move_card(creature.object_id, "battlefield", controller="B", log=False)
        engine.move_card(noncreature_land.object_id, "battlefield", controller="B", log=False)

        orig_eff = engine._effective_card_data
        orig_ench = engine._compiled_enchant_spec
        active_spec = TypedEnchantSpec(
            subject=AuraEnchantSubject.PLAYER,
            player_relation=AuraControllerRelation.OPPONENT,
        )

        with (
            patch.object(engine, "_compiled_enchant_spec", side_effect=lambda c, face_name=None: active_spec if c.object_id == aura.object_id else orig_ench(c, face_name=face_name)),
            patch.object(engine, "_effective_card_data", side_effect=lambda c, **kw: {**orig_eff(c, **kw), "type_line": "Enchantment — Aura"} if c.object_id == aura.object_id else orig_eff(c, **kw)),
        ):
            # 1. Explicit null target_ref becomes "" (undefined per CR 303.4i).
            undefined_ref = effect_aura_target_ref({"_aura_target_ref": None})
            self.assertEqual("", undefined_ref)

            # 2. Non-stack origin (graveyard): illegal target (self "A" for Enchant opponent) & undefined -> REMAIN_IN_ZONE.
            engine.move_card(aura.object_id, "graveyard", log=False)
            for bad_ref in ("A", noncreature_land.ref, undefined_ref):
                plan = prepare_aura_entry(
                    engine, aura, spec=active_spec, controller="A", target_ref=bad_ref, resolving_as_spell=False
                )
                self.assertEqual(AuraEntryOutcome.REMAIN_IN_ZONE, plan.outcome)

            # 3. Stack origin: illegal target & undefined -> MOVE_TO_GRAVEYARD.
            prev_zone = aura.zone
            aura.zone = "stack"
            try:
                for bad_ref in ("A", noncreature_land.ref, undefined_ref):
                    plan = prepare_aura_entry(
                        engine, aura, spec=active_spec, controller="A", target_ref=bad_ref, resolving_as_spell=False
                    )
                    self.assertEqual(AuraEntryOutcome.MOVE_TO_GRAVEYARD, plan.outcome)

                # 4. Legal player target ("B") -> ENTER_ATTACHED.
                legal_plan = prepare_aura_entry(
                    engine, aura, spec=active_spec, controller="A", target_ref="B", resolving_as_spell=False
                )
                self.assertEqual(AuraEntryOutcome.ENTER_ATTACHED, legal_plan.outcome)
                self.assertEqual("B", legal_plan.target_ref)
            finally:
                aura.zone = prev_zone

            # 5. Aura token with TypedEnchantSpec(Enchant opponent): illegal or undefined target is NOT created.
            player_aura_chars = {
                "type_line": "Token Enchantment — Aura",
                "oracle_text": "Enchant opponent",
                "colors": ["U"],
                "ability_fragments": [ability_fragment_to_dict(active_spec)],
            }
            self.assertEqual(
                [],
                engine.create_token("A", name="Curse Token", characteristics=player_aura_chars, aura_target_ref="A"),
            )
            self.assertEqual(
                [],
                engine.create_token("A", name="Curse Token", characteristics=player_aura_chars, aura_target_ref=""),
            )
            created = engine.create_token(
                "A", name="Curse Token", characteristics=player_aura_chars, aura_target_ref="B"
            )
            self.assertEqual(1, len(created))
            tok = engine._resolve_object("A", created[0], zones={"battlefield"})
            self.assertEqual("player:B", tok.attached_to)

            # 6. TypedEnchantSpec(Enchant creature without flying) and LinkedGraveyardCreatureEnchantSpec reject illegal refs.
            nofly_spec = TypedEnchantSpec(
                subject=AuraEnchantSubject.PERMANENT,
                types_all=("creature",),
                keywords_none=("flying",),
                schema_version=3,
            )
            engine.move_card(aura.object_id, "hand", log=False)
            bad_nofly = prepare_aura_entry(
                engine, aura, spec=nofly_spec, controller="A", target_ref=noncreature_land.ref, resolving_as_spell=False
            )
            self.assertEqual(AuraEntryOutcome.REMAIN_IN_ZONE, bad_nofly.outcome)

            linked_spec = LinkedGraveyardCreatureEnchantSpec("linked_target")
            aura.annotations["linked_target"] = {"object_id": "missing", "logical_object_id": "missing@1"}
            bad_linked = prepare_aura_entry(
                engine, aura, spec=linked_spec, controller="A", target_ref=creature.ref, resolving_as_spell=False
            )
            self.assertEqual(AuraEntryOutcome.REMAIN_IN_ZONE, bad_linked.outcome)

    # ------------------------------------------------------------------
    # CR 700.2e — Delegated mode choice by a player other than controller
    # ------------------------------------------------------------------

    def test_rc5_700_2e_header_parser_and_two_player_direct_delegation(self) -> None:
        hdr = parse_delegated_modal_header("An opponent chooses one —")
        self.assertIsNotNone(hdr)
        self.assertEqual("opponent", hdr.chooser_kind)
        self.assertEqual((1, 1), (hdr.min_modes, hdr.max_modes))

        hdr_both = parse_delegated_modal_header("Target opponent chooses one or both -")
        self.assertIsNotNone(hdr_both)
        self.assertEqual("target_opponent", hdr_both.chooser_kind)
        self.assertEqual((1, 2), (hdr_both.min_modes, hdr_both.max_modes))

        self.assertIsNone(parse_delegated_modal_header("Choose one —"))
        self.assertIsNone(parse_delegated_modal_header("Choose two —"))

        # 2-player game (Misfortune shape): single eligible opponent skips chooser selection.
        plan = prepare_delegated_mode_choice(
            controller="A",
            seats_in_order=("A", "B"),
            active_seats=("A", "B"),
            mode_ids=("mode_1", "mode_2"),
            chooser_kind="opponent",
            min_modes=hdr.min_modes,
            max_modes=hdr.max_modes,
        )
        self.assertEqual("choose_mode", plan.stage)
        self.assertEqual("B", plan.delegated_chooser)
        self.assertEqual("B", plan.current_actor)

        # Controller cannot spoof the delegated opponent's mode choice.
        with self.assertRaises(DelegatedModeChoiceError):
            submit_delegated_modes(plan, actor="A", chosen_modes=("mode_1",))
        with self.assertRaises(DelegatedModeChoiceError):
            submit_delegated_modes(plan, actor="B", chosen_modes=("mode_9",))
        with self.assertRaises(DelegatedModeChoiceError):
            submit_delegated_modes(plan, actor="B", chosen_modes=("mode_1", "mode_2"))

        done = submit_delegated_modes(plan, actor="B", chosen_modes=("mode_2",))
        self.assertEqual("complete", done.stage)
        self.assertEqual(("mode_2",), done.chosen_modes)
        self.assertIsNone(done.current_actor)

    def test_rc5_700_2e_multiplayer_controller_selects_chooser_and_replay(self) -> None:
        # 4-player game: controller A selects which of B, C, D chooses the mode(s).
        plan = prepare_delegated_mode_choice(
            controller="A",
            seats_in_order=("A", "B", "C", "D"),
            active_seats=("A", "B", "C", "D"),
            mode_ids=("mode_1", "mode_2", "mode_3"),
            chooser_kind="opponent",
            min_modes=1,
            max_modes=2,
        )
        self.assertEqual("select_chooser", plan.stage)
        self.assertEqual("A", plan.current_actor)
        self.assertEqual(("B", "C", "D"), plan.eligible_choosers)

        # Non-controller cannot pick who chooses; controller cannot pick self.
        with self.assertRaises(DelegatedModeChoiceError):
            select_delegated_mode_chooser(plan, actor="B", chosen_player="C")
        with self.assertRaises(DelegatedModeChoiceError):
            select_delegated_mode_chooser(plan, actor="A", chosen_player="A")

        # JSON replay round-trip mid-protocol.
        reloaded = DelegatedModeChoicePlan.from_dict(json.loads(json.dumps(plan.to_dict())))
        self.assertEqual(plan, reloaded)

        choosing = select_delegated_mode_chooser(reloaded, actor="A", chosen_player="C")
        self.assertEqual("choose_mode", choosing.stage)
        self.assertEqual("C", choosing.delegated_chooser)
        with self.assertRaises(DelegatedModeChoiceError):
            submit_delegated_modes(choosing, actor="B", chosen_modes=("mode_1",))
        with self.assertRaises(DelegatedModeChoiceError):
            submit_delegated_modes(choosing, actor="C", chosen_modes=("mode_1", "mode_1"))

        finished = submit_delegated_modes(choosing, actor="C", chosen_modes=("mode_1", "mode_3"))
        self.assertEqual("complete", finished.stage)
        self.assertEqual(("mode_1", "mode_3"), finished.chosen_modes)
        self.assertEqual(finished, DelegatedModeChoicePlan.from_dict(json.loads(json.dumps(finished.to_dict()))))

        # Team format: teammate excluded via opponent_seats.
        thg = prepare_delegated_mode_choice(
            controller="A",
            seats_in_order=("A", "B", "C", "D"),
            active_seats=("A", "B", "C", "D"),
            mode_ids=("mode_1", "mode_2"),
            chooser_kind="opponent",
            opponent_seats=("C", "D"),
        )
        self.assertEqual(("C", "D"), thg.eligible_choosers)

        # Zero eligible players -> unavailable (fails closed).
        solo = prepare_delegated_mode_choice(
            controller="A",
            seats_in_order=("A",),
            active_seats=("A",),
            mode_ids=("mode_1", "mode_2"),
            chooser_kind="opponent",
        )
        self.assertEqual("unavailable", solo.stage)
        self.assertIsNone(solo.current_actor)

        # Malformed serialized snapshot rejected.
        bad = {**plan.to_dict(), "extra": True}
        with self.assertRaises(DelegatedModeChoiceError):
            DelegatedModeChoicePlan.from_dict(bad)

    # ------------------------------------------------------------------
    # CR 122.6a — Enters-with-counters placing player derivation
    # ------------------------------------------------------------------

    def test_rc5_122_6a_placing_player_defaults_to_entering_controller_and_allows_override(self) -> None:
        # Unspecified placing player defaults to the object's prospective controller.
        self.assertEqual(
            "B",
            resolve_entry_counter_placing_player(None, destination_controller="B"),
        )
        # Explicit placing player overrides the default (e.g., effect specifies seat A).
        self.assertEqual(
            "A",
            resolve_entry_counter_placing_player("A", destination_controller="B"),
        )
        for bad_ctrl in ("", " ", " B"):
            with self.subTest(bad_ctrl=bad_ctrl), self.assertRaises(EntryCounterError):
                resolve_entry_counter_placing_player(None, destination_controller=bad_ctrl)
        for bad_spec in ("", " ", " A"):
            with self.subTest(bad_spec=bad_spec), self.assertRaises(EntryCounterError):
                resolve_entry_counter_placing_player(bad_spec, destination_controller="B")

        # Intrinsic entry counters use destination_controller ("B"), not owner ("A").
        intrinsic = intrinsic_entry_counter_effects(
            object_ref="PW1",
            destination_controller="B",
            counters=(IntrinsicEntryCounter("loyalty", 3, "planeswalker", "306.5b"),),
        )
        self.assertEqual("B", intrinsic[0].operations[0].placing_player)

        # Effect entry counters preserve an explicitly specified placing player ("A").
        explicit_effect = effect_entry_counter_effects(
            object_ref="C1",
            counters=(EffectEntryCounter("+1/+1", 2, "A", "S1", "122.6a"),),
        )
        self.assertEqual("A", explicit_effect[0].operations[0].placing_player)

    # ------------------------------------------------------------------
    # Honest boundary smoke checks for remaining blocked rules (400.6, etc.)
    # ------------------------------------------------------------------

    def test_rc5_400_6_source_local_inspection_visibility_gates(self) -> None:
        face_up_card = SimpleNamespace(face_down=False)
        face_down_card = SimpleNamespace(face_down=True, annotations={})
        host = SimpleNamespace(state=None)

        # Public zone + face-up -> owner can inspect.
        subj_bf = SimpleNamespace(
            destination="battlefield", owner="A", destination_controller="B", origin="hand"
        )
        self.assertTrue(_destination_allows_source_local_inspection(host, face_up_card, subj_bf))

        # Face-down battlefield -> destination controller only, not non-controlling owner.
        self.assertFalse(_destination_allows_source_local_inspection(host, face_down_card, subj_bf))
        subj_bf_own = SimpleNamespace(
            destination="battlefield", owner="A", destination_controller="A", origin="hand"
        )
        self.assertTrue(_destination_allows_source_local_inspection(host, face_down_card, subj_bf_own))

        # Private destination (hand/library) -> cannot inspect.
        subj_hand = SimpleNamespace(
            destination="hand", owner="A", destination_controller="A", origin="battlefield"
        )
        self.assertFalse(_destination_allows_source_local_inspection(host, face_up_card, subj_hand))

        # Face-down exile without live viewer grant -> cannot inspect.
        subj_exile = SimpleNamespace(
            destination="exile", owner="A", destination_controller="A", origin="library"
        )
        self.assertFalse(_destination_allows_source_local_inspection(host, face_down_card, subj_exile))


if __name__ == "__main__":
    unittest.main()
