"""Native and contract tests for neutral self-ETB controlled attachment sets."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT, minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_native_database, native_database_teardown
from quorune.attachments import attach_objects, attach_to_player
from quorune.carddb import CardDatabase
import quorune.compiler.source_self_effect_templates as source_self_templates
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_attachment_batch import (
    CAPABILITY,
    COMMIT_FIELD,
    MECHANIC,
    OPERATION,
    SELF_ENTRY_TEMPLATE,
    SELF_TARGET,
    SELF_VERSION,
    VERSION,
    attachment_set_choice,
    controlled_attachment_set_entry_result,
    controlled_attachment_set_node_capabilities,
    controlled_attachment_set_runtime_dependencies,
    decode_attachment_set_choice,
    decode_attachment_set_choice_with_version,
)
from quorune.effect_runtime.controlled_attachment_batch import apply_attachment_set
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database


COMPACT_DB = Path(r"F:\NullPriority-development\pr617-integration-evidence\arc29\compact-f6.sqlite3")
COMPACT_SHA = "82fea06c8e6eb8cff3802932de383faba59bc8a067e022e359fe1df36c032f93"
PINNED_DB = Path(r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3")
PINNED_SHA = "0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813"

SELF_ENTRY_TEXT = (
    "When this creature enters, you may attach any number of Auras and Equipment you control to it."
)
SELF_ENTRY_WITH_ANTHEM = (
    "Flying, double strike\n"
    f"{SELF_ENTRY_TEXT}\n"
    "Other creatures you control get +1/+1 for each Aura and Equipment attached to this creature."
)


def _oracle_source_sha(db_path: Path) -> str | None:
    if not db_path.is_file():
        return None
    con = sqlite3.connect(str(db_path))
    try:
        row = con.execute(
            "SELECT value FROM metadata WHERE key = 'oracle_source_sha256'"
        ).fetchone()
        return row[0] if row else None
    finally:
        con.close()


@contextmanager
def _with_self_entry_hook():
    """Apply the minimal coordinator hub hook in-process for E2E verification."""
    original = source_self_templates._entry_target_effect

    def hooked(body, *, card_name):
        entry = controlled_attachment_set_entry_result(body, event_phrase="enters")
        if entry is not None:
            return entry
        return original(body, card_name=card_name)

    with patch.object(source_self_templates, "_entry_target_effect", side_effect=hooked):
        yield


def _synthetic_fixture_cards() -> dict:
    return {
        "schema_version": 1,
        "fixture_kind": "synthetic_self_entry_attachment_set",
        "cards": [
            {
                "oracle_id": "11111111-1111-4111-8111-111111111101",
                "name": "Self Attach Bearer",
                "mana_cost": "{1}{W}",
                "cmc": 2.0,
                "colors": ["W"],
                "color_identity": ["W"],
                "type_line": "Creature — Human Soldier",
                "oracle_text": SELF_ENTRY_WITH_ANTHEM,
                "power": "3",
                "toughness": "6",
                "keywords": ["Flying", "Double strike"],
                "layout": "normal",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "produced_mana": [],
                "released_at": "2020-01-01",
            },
            {
                "oracle_id": "11111111-1111-4111-8111-111111111102",
                "name": "Plain Utility Relic",
                "mana_cost": "{2}",
                "cmc": 2.0,
                "colors": [],
                "color_identity": [],
                "type_line": "Artifact",
                "oracle_text": "",
                "keywords": [],
                "layout": "normal",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "produced_mana": [],
                "released_at": "2020-01-01",
            },
        ],
        "rulings": [],
    }


def _make_program(registry, **overrides) -> SemanticProgram:
    defaults = {
        "key": "test:self-entry-attachment-set",
        "label": "Self-entry attachment set",
        "oracle_id": "11111111-1111-4111-8111-111111111199",
        "ability_id": "front:n1",
        "version": 1,
        "event": "permanent.enter.self",
        "active_zone": "battlefield",
        "event_condition": None,
        "effects": (attachment_set_choice(SELF_TARGET, version=SELF_VERSION),),
        "handlers": (),
        "target_schema": None,
        "cost_schema": None,
        "trigger_limit": None,
        "coverage": (MECHANIC,),
        "capability_dependencies": (
            CAPABILITY,
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "attachment.action.fixed_source",
            "attachment.aura.typed_restriction",
        ),
        "trust_level": "trusted",
        "tests": ("tests.test_controlled_attach_self_etb",),
        "provenance": {
            "authored_by": "test",
            "review_status": "approved",
            "source_oracle_hash": "a" * 64,
            "source_rulings_hash": "b" * 64,
        },
    }
    defaults.update(overrides)
    if "capability_closure" not in defaults:
        defaults["capability_closure"] = registry.closure(
            defaults["capability_dependencies"], profile="commander_review"
        ).to_dict()
    return SemanticProgram(**defaults)


class ControlledAttachmentSelfEntryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_entry_result_matches_exact_wording_and_rejects_nearby_variants(self):
        result = controlled_attachment_set_entry_result(
            "You may attach any number of Auras and Equipment you control to it.",
            event_phrase="enters",
        )
        self.assertIsNotNone(result)
        template, effects, target_schema, mechanics, event_condition = result
        self.assertEqual(SELF_ENTRY_TEMPLATE, template)
        self.assertEqual(
            ({"op": OPERATION, "schema_version": SELF_VERSION, "target": SELF_TARGET},),
            effects,
        )
        self.assertIsNone(target_schema)
        self.assertEqual((MECHANIC,), mechanics)
        self.assertIsNone(event_condition)

        negative_bodies = (
            "you may attach up to one Aura or Equipment you control to it.",
            "you may attach any number of Equipment you control to it.",
            "you may attach any number of Auras you control to it.",
            "you may attach any number of Auras and Equipment you control to target creature.",
            "attach any number of Auras and Equipment you control to it.",
            "you may attach any number of Auras and Equipment from your graveyard to it.",
            "you may attach any number of Auras and Equipment you control to another creature.",
            "you may attach any number of Auras and Equipment you control to target permanent or player.",
            "you may attach any number of Auras and Equipment you control to it, then draw a card.",
        )
        for body in negative_bodies:
            with self.subTest(body=body):
                self.assertIsNone(
                    controlled_attachment_set_entry_result(body, event_phrase="enters")
                )

        for event_phrase in ("dies", "leaves the battlefield", "attacks"):
            with self.subTest(event_phrase=event_phrase):
                self.assertIsNone(
                    controlled_attachment_set_entry_result(
                        "you may attach any number of Auras and Equipment you control to it.",
                        event_phrase=event_phrase,
                    )
                )

    def test_decode_and_runtime_dependencies_fail_closed_on_mismatched_variants(self):
        targeted = attachment_set_choice()
        self.assertEqual(("$target.0", VERSION), decode_attachment_set_choice_with_version(targeted))
        self.assertEqual("$target.0", decode_attachment_set_choice(targeted))

        self_entry = attachment_set_choice(SELF_TARGET, version=SELF_VERSION)
        self.assertEqual((SELF_TARGET, SELF_VERSION), decode_attachment_set_choice_with_version(self_entry))
        self.assertEqual(SELF_TARGET, decode_attachment_set_choice(self_entry))

        for bad in (
            {"op": OPERATION, "schema_version": VERSION, "target": SELF_TARGET},
            {"op": OPERATION, "schema_version": SELF_VERSION, "target": "$target.0"},
            {"op": OPERATION, "schema_version": 3, "target": SELF_TARGET},
            {"op": OPERATION, "schema_version": True, "target": SELF_TARGET},
            {"op": OPERATION, "schema_version": SELF_VERSION, "target": SELF_TARGET, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    decode_attachment_set_choice_with_version(bad)

        targeted_schema = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "count": 1}
        self.assertEqual((), controlled_attachment_set_node_capabilities(
            effects=(self_entry,), target_schema=targeted_schema, mechanic_ids=(MECHANIC,),
        ))
        self.assertEqual((), controlled_attachment_set_node_capabilities(
            effects=(targeted,), target_schema=None, mechanic_ids=(MECHANIC,),
        ))
        self.assertIn(CAPABILITY, controlled_attachment_set_node_capabilities(
            effects=(self_entry,), target_schema=None, mechanic_ids=(MECHANIC,),
        ))

        valid_program = _make_program(self.registry)
        self.assertIn(CAPABILITY, controlled_attachment_set_runtime_dependencies(valid_program))

        bad_programs = (
            _make_program(self.registry, event="step.begin"),
            _make_program(self.registry, event="creature.dies.self"),
            _make_program(self.registry, active_zone="graveyard"),
            _make_program(self.registry, event_condition={"field": "step", "op": "eq", "value": "beginning_combat"}),
            _make_program(self.registry, target_schema=targeted_schema),
            _make_program(self.registry, effects=(attachment_set_choice("$target.0", version=SELF_VERSION),)),
            _make_program(self.registry, effects=(attachment_set_choice(SELF_TARGET, version=VERSION),)),
        )
        for bad_program in bad_programs:
            with self.subTest(event=bad_program.event, zone=bad_program.active_zone, cond=bad_program.event_condition):
                with self.assertRaises(ValueError):
                    controlled_attachment_set_runtime_dependencies(bad_program)

    def test_synthetic_compile_exact_with_hook_and_residual_without_hook(self):
        record = minimal_card_record(
            oracle_id="11111111-1111-4111-8111-111111111103",
            name="Neutral Entry Attachment Bearer",
            mana_cost="{4}{W}",
            mana_value=5.0,
            type_line="Creature — Angel",
            oracle_text=SELF_ENTRY_TEXT,
            power="3",
            toughness="6",
        )
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        with patch(
            "quorune.rules.controlled_attachment_batch.controlled_attachment_set_entry_result",
            return_value=None,
        ):
            without_hook = compile_oracle_card(record, **profile)
        self.assertTrue(without_hook.material_residuals)
        with_hook = compile_oracle_card(record, **profile)
        self.assertEqual("exact", with_hook.status, with_hook.material_residuals)
        self.assertEqual((), with_hook.material_residuals)
        node, = with_hook.faces[0].nodes
        self.assertEqual("permanent.enter.self", node.event)
        self.assertEqual("battlefield", node.active_zone)
        self.assertIsNone(node.target_schema)
        self.assertIsNone(node.event_condition)
        self.assertEqual(SELF_ENTRY_TEMPLATE, node.template_id)

    def test_compact_and_pinned_catalog_checks(self):
        if COMPACT_DB.is_file():
            self.assertEqual(COMPACT_SHA, _oracle_source_sha(COMPACT_DB))
            compact = CardDatabase(COMPACT_DB, expected_oracle_sha256=COMPACT_SHA)
            try:
                ardenn = compact.lookup("Ardenn, Intrepid Archaeologist", fuzzy=False)
                compiled = compile_oracle_card(
                    ardenn, capability_registry=self.registry, capability_profile="commander_review"
                )
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
            except KeyError:
                pass
            finally:
                compact.close()

        if PINNED_DB.is_file():
            self.assertEqual(PINNED_SHA, _oracle_source_sha(PINNED_DB))
            pinned = CardDatabase(PINNED_DB, expected_oracle_sha256=PINNED_SHA)
            try:
                card = pinned.lookup("Heavenly Blademaster", fuzzy=False)
                profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                with patch(
                    "quorune.rules.controlled_attachment_batch.controlled_attachment_set_entry_result",
                    return_value=None,
                ):
                    without_hook = compile_oracle_card(card, **profile)
                self.assertTrue(without_hook.material_residuals)
                with_hook = compile_oracle_card(card, **profile)
                self.assertEqual("exact", with_hook.status, with_hook.material_residuals)
                self.assertEqual((), with_hook.material_residuals)
            finally:
                pinned.close()


class ControlledAttachmentSelfEntryNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "self-entry-attachment-set.sqlite3"
        synth_path = Path(cls.temporary.name) / "self-entry-synthetic.json"
        synth_path.write_text(json.dumps(_synthetic_fixture_cards()), encoding="utf-8")
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/controlled-attachment-batch-cards.json",
                synth_path,
            ],
            path,
        )
        finish_native_database(
            cls,
            path,
            deck_name="Self-entry attachment set witness",
            commander="Generic Bound Commander",
            land="Generic Bound Plains",
        )

    tearDownClass = native_database_teardown()

    def attach_fixture(self, session, card, target):
        attach_objects(
            session.state.cards,
            card,
            target,
            source_timestamp=session.engine._next_zone_timestamp(),
            players=session.state.players,
        )

    def choose(self, session, cards, seat="A"):
        return session.act("pilot:" + seat, {"action_id": "choose", "cards": [card.ref for card in cards]})

    def cast_bearer(self, session, bearer):
        self.prepare(session)
        self.assert_closed(session, bearer)
        self.checkpoint(session)
        self.cast(session, "A", bearer)
        self.resolve_top(session)  # resolve creature spell -> enters -> triggers ETB
        self.assertEqual("battlefield", session.state.cards[bearer.object_id].zone)
        self.assertTrue(session.state.stack, "Expected ETB trigger on the stack")

    def test_etb_attaches_chosen_subset_and_rejects_illegal_or_foreign_choices(self):
        with _with_self_entry_hook():
            session = self.session(628101)
            engine = session.engine
            bearer = self.add(engine, "Self Attach Bearer", zone="hand", ref="etb-bearer")
            self.add(engine, "Generic Bound Plains", ref="mana-w1")
            self.add(engine, "Generic Bound Plains", ref="mana-w2")
            former = self.add(engine, "Generic Bound Body", ref="former-host")
            other_ally = self.add(engine, "Generic Bound Body", ref="ally-host")
            land_host = self.add(engine, "Generic Bound Plains", ref="land-host")
            foreign_host = self.add(engine, "Generic Bound Body", seat="C", ref="foreign-host")

            equip = self.add(engine, "Bonesplitter", ref="own-equipment")
            aura = self.add(engine, "Pacifism", ref="own-aura")
            second_equip = self.add(engine, "Bonesplitter", ref="own-second-equipment")
            land_aura = self.add(engine, "Wild Growth", ref="own-land-aura")
            curse = self.add(engine, "Curse of the Pierced Heart", ref="own-player-aura")
            relic = self.add(engine, "Plain Utility Relic", ref="own-non-attachment-artifact")
            foreign_equip = self.add(engine, "Bonesplitter", seat="C", ref="foreign-equipment")
            hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="hidden-sentinel-d")

            self.attach_fixture(session, equip, former)
            self.attach_fixture(session, aura, former)
            self.attach_fixture(session, second_equip, other_ally)
            self.attach_fixture(session, land_aura, land_host)
            self.attach_fixture(session, foreign_equip, foreign_host)
            attach_to_player(
                session.state.cards,
                session.state.players,
                curse,
                "B",
                source_timestamp=engine._next_zone_timestamp(),
            )

            self.cast_bearer(session, bearer)
            self.resolve(session)  # begin resolving ETB trigger -> offers choice

            self.assertEqual(["pilot:A"], list(session.pending_principals()))
            packet = session.packet("pilot:A", full=True)
            self.assertNotIn(hidden.ref, json.dumps(packet))
            legal_refs = set(packet["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"])
            self.assertEqual({equip.ref, aura.ref, second_equip.ref}, legal_refs)

            resumed = self.replay(session, load=True)
            before = authoritative_state_hash(resumed.state)
            for bad_cards, seat in (
                ((equip,), "B"),
                ((foreign_equip,), "A"),
                ((land_aura,), "A"),
                ((curse,), "A"),
                ((relic,), "A"),
                ((aura, aura), "A"),
            ):
                with self.subTest(bad_cards=[c.ref for c in bad_cards], seat=seat):
                    self.assertFalse(self.choose(resumed, bad_cards, seat=seat).ok)
                    self.assertEqual(before, authoritative_state_hash(resumed.state))

            # Accept only a strict subset (aura, then equip); second_equip stays on other_ally.
            scenario.accepted_action(self, self.choose, resumed, (aura, equip))
            aura_now = resumed.state.cards[aura.object_id]
            equip_now = resumed.state.cards[equip.object_id]
            second_now = resumed.state.cards[second_equip.object_id]
            foreign_now = resumed.state.cards[foreign_equip.object_id]
            land_aura_now = resumed.state.cards[land_aura.object_id]
            self.assertEqual(bearer.object_id, aura_now.attached_to)
            self.assertEqual(bearer.object_id, equip_now.attached_to)
            self.assertEqual(other_ally.object_id, second_now.attached_to)
            self.assertEqual(foreign_host.object_id, foreign_now.attached_to)
            self.assertEqual(land_host.object_id, land_aura_now.attached_to)
            self.assertEqual(("A", "A"), (aura_now.controller, equip_now.controller))
            self.assertLess(aura_now.zone_timestamp, equip_now.zone_timestamp)
            self.assertEqual(2, sum(1 for c in resumed.state.cards.values() if c.attached_to == bearer.object_id))

            # Verify commit version mismatch fails closed.
            with self.assertRaises(GameRuleError):
                apply_attachment_set(
                    resumed.engine,
                    {
                        "op": "attach",
                        COMMIT_FIELD: VERSION,
                        "stack": "missing-stack",
                        "target": bearer.ref,
                        "selected": ((equip.ref, equip.logical_object_id),),
                    },
                    actor="A",
                    reason="mismatch check",
                )

            self.replay(resumed, load=True)

    def test_etb_decline_leaves_all_attachments_unchanged(self):
        with _with_self_entry_hook():
            session = self.session(628102)
            engine = session.engine
            bearer = self.add(engine, "Self Attach Bearer", zone="hand", ref="etb-bearer")
            self.add(engine, "Generic Bound Plains", ref="mana-w1")
            self.add(engine, "Generic Bound Plains", ref="mana-w2")
            former = self.add(engine, "Generic Bound Body", ref="former-host")
            equip = self.add(engine, "Bonesplitter", ref="own-equipment")
            aura = self.add(engine, "Pacifism", ref="own-aura")
            self.attach_fixture(session, equip, former)
            self.attach_fixture(session, aura, former)

            self.cast_bearer(session, bearer)
            self.resolve(session)
            self.assertEqual(["pilot:A"], list(session.pending_principals()))

            scenario.accepted_action(self, self.choose, session, ())
            self.assertEqual(former.object_id, session.state.cards[equip.object_id].attached_to)
            self.assertEqual(former.object_id, session.state.cards[aura.object_id].attached_to)
            self.assertEqual("priority", session.state.pending_decision.kind)
            self.replay(session, load=True)

    def test_etb_source_leaves_before_resolution_is_clean_noop(self):
        with _with_self_entry_hook():
            session = self.session(628103)
            engine = session.engine
            bearer = self.add(engine, "Self Attach Bearer", zone="hand", ref="etb-bearer")
            self.add(engine, "Generic Bound Plains", ref="mana-w1")
            self.add(engine, "Generic Bound Plains", ref="mana-w2")
            former = self.add(engine, "Generic Bound Body", ref="former-host")
            equip = self.add(engine, "Bonesplitter", ref="own-equipment")
            bounce = self.add(engine, "Unsummon", seat="B", zone="hand", ref="opp-bounce")
            self.add(engine, "Island", seat="B", ref="opp-island")
            self.attach_fixture(session, equip, former)

            self.cast_bearer(session, bearer)
            # Opponent bounces the entering source before its ETB trigger resolves.
            self.cast(session, "B", bounce, (bearer.ref,))
            self.resolve(session)

            self.assertEqual("hand", session.state.cards[bearer.object_id].zone)
            self.assertEqual(former.object_id, session.state.cards[equip.object_id].attached_to)
            self.assertEqual("priority", session.state.pending_decision.kind)
            self.replay(session, load=True)

    def test_etb_no_eligible_attachments_resolves_without_prompt(self):
        with _with_self_entry_hook():
            session = self.session(628104)
            engine = session.engine
            bearer = self.add(engine, "Self Attach Bearer", zone="hand", ref="etb-bearer")
            self.add(engine, "Generic Bound Plains", ref="mana-w1")
            self.add(engine, "Generic Bound Plains", ref="mana-w2")
            foreign_host = self.add(engine, "Generic Bound Body", seat="C", ref="foreign-host")
            foreign_equip = self.add(engine, "Bonesplitter", seat="C", ref="foreign-equipment")
            self.attach_fixture(session, foreign_equip, foreign_host)

            self.cast_bearer(session, bearer)
            self.resolve(session)
            self.assertEqual("battlefield", session.state.cards[bearer.object_id].zone)
            self.assertEqual(foreign_host.object_id, session.state.cards[foreign_equip.object_id].attached_to)
            self.assertEqual("priority", session.state.pending_decision.kind)
            self.replay(session, load=True)

    def test_targeted_beginning_of_combat_variant_remains_intact(self):
        with _with_self_entry_hook():
            session = self.session(628105)
            engine = session.engine
            ardenn = self.add(engine, "Ardenn, Intrepid Archaeologist", ref="ardenn-source")
            former = self.add(engine, "Generic Bound Body", ref="former-host")
            target = self.add(engine, "Generic Bound Body", seat="B", ref="opposing-recipient")
            equip = self.add(engine, "Bonesplitter", ref="own-equipment")
            self.attach_fixture(session, equip, former)

            self.prepare(session)
            self.assert_closed(session, ardenn)
            self.checkpoint(session)
            for _ in range(8):
                if session.state.pending_decision.kind == "semantic.target":
                    break
                self.assertEqual("priority", session.state.pending_decision.kind)
                self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
            else:
                self.fail("Beginning-of-combat trigger did not request a target")
            scenario.accepted_action(
                self, session.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]}
            )
            self.resolve(session)
            scenario.accepted_action(self, self.choose, session, (equip,))
            self.assertEqual(target.object_id, session.state.cards[equip.object_id].attached_to)
            self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
