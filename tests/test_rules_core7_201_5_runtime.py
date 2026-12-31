"""Live runtime & replay E2E tests (Core7) for CR 201.5a / 201.5b hooks."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from common import load_assets, make_rules_fixture_session
from quorune.ability_fragments import (
    GrantedTriggeredAbilitySpec,
    ability_fragment_from_dict,
    ability_fragment_to_dict,
)
from quorune.characteristic_evaluation import (
    evaluate_card_characteristics,
    rewrite_gained_ability_fragments,
)
from quorune.continuous_effect_model import ContinuousEffectError
from quorune.granted_activation_model import GrantedActivatedAbilitySpec
from quorune.model import CardInstance
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.source_references import (
    PUBLIC_ZONES,
    bind_granted_ability_source_reference,
)
from quorune.semantic_runtime.attached_continuous import (
    GRANTED_SOURCE_REFERENCES_ANNOTATION,
    rebind_granted_source_reference,
    rebind_granted_source_references_for_card,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.token_creation import TokenCreationError, create_tokens
from quorune.token_creation_identity import token_copy_snapshot
from native_database_fixture import native_database_teardown
from engine_advance_support import reset_session_checkpoint_and_logs


def _ref_to_dict(ref) -> dict:
    return {
        "granting_source_object_id": ref.granting_source_object_id,
        "printed_name": ref.printed_name,
        "current_object_id": ref.current_object_id,
        "granted_to_object_id": ref.granted_to_object_id,
        "schema_version": ref.schema_version,
    }


class RulesCore72015RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules: dict = {}

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _new_session(self, seed: int = 2015007):
        return make_rules_fixture_session(
            self.db,
            self.mishra,
            self.zimone,
            seed=seed,
            players=2,
            prepared_rules_by_players=self._prepared_rules,
        )

    @staticmethod
    def _find_card(engine, seat: str, name: str) -> CardInstance:
        for card in engine.state.cards.values():
            if card.owner == seat and card.printed_name == name:
                return card
        raise AssertionError(f"Could not find {name!r} for seat {seat!r}")

    @staticmethod
    def _move_to_battlefield(engine, *cards: CardInstance) -> None:
        for card in cards:
            old_zone = engine.state.players[card.owner].zones.get(card.zone)
            if old_zone is not None and card.object_id in old_zone:
                old_zone.remove(card.object_id)
            card.zone = "battlefield"
            card.controller = card.owner
            card.zone_timestamp = engine._next_zone_timestamp()
            engine.state.players[card.owner].zones["battlefield"].append(card.object_id)

    def _synthetic_card(
        self,
        object_id: str,
        *,
        ref: str,
        printed_name: str,
        owner: str = "A",
        zone: str = "battlefield",
        zone_timestamp: int = 50,
    ) -> CardInstance:
        record = self.db.lookup(printed_name, fuzzy=False)
        return CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            zone_timestamp=zone_timestamp,
            known_to=["A", "B"],
            revealed_to=["A", "B"],
        )

    def test_core7_token_copy_propagates_granted_source_reference_and_rejects_impostors(self) -> None:
        session = self._new_session(201501)
        engine = session.engine

        ember_real = self._synthetic_card("ember-real@bf", ref="ER1", printed_name="Ember Rig", zone_timestamp=10)
        ember_impostor = self._synthetic_card("ember-impostor@bf", ref="ER2", printed_name="Ember Rig", zone_timestamp=11)
        holder = self._find_card(engine, "A", "Mishra, Eminent One")
        self._move_to_battlefield(engine, holder)
        for eq in (ember_real, ember_impostor):
            engine.state.cards[eq.object_id] = eq
            engine.state.players["A"].zones["battlefield"].append(eq.object_id)

        bound = bind_granted_ability_source_reference(
            granting_source_object_id=ember_real.object_id,
            printed_name="Ember Rig",
            granted_to_object_id=holder.object_id,
        )
        holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = {
            "trigger:front:n1:granted": _ref_to_dict(bound),
        }

        # Live copy_of propagation (reads holder.annotations["granted_source_references"]).
        direct_refs = create_tokens(
            engine,
            "A",
            name="",
            quantity=1,
            copy_of=holder.ref,
            reason="core7 direct copy",
        )
        self.assertEqual(1, len(direct_refs))
        token_direct = engine._resolve_object("A", direct_refs[0], zones={"battlefield"})
        propagated_direct = token_direct.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION]["trigger:front:n1:granted"]
        self.assertEqual(
            {
                "granting_source_object_id": ember_real.object_id,
                "printed_name": "Ember Rig",
                "current_object_id": ember_real.object_id,
                "granted_to_object_id": token_direct.object_id,
                "schema_version": 1,
            },
            propagated_direct,
        )
        # Re-hydrating confirms identity check matches real source even if renamed, never impostor.
        rebound_check = rebind_granted_source_reference(
            propagated_direct,
            new_object_id="ember-real@ignored",
            to_zone="graveyard",
            moved_by_granted_ability=False,
        )
        self.assertTrue(rebound_check.matches_object(ember_real.object_id, printed_name="Renamed Rig"))
        self.assertFalse(rebound_check.matches_object(ember_impostor.object_id, printed_name="Ember Rig"))

        # Explicit snapshot copy carrying a rebound reference updates granted_to_object_id without mutating source.
        snapshot = token_copy_snapshot(engine, holder)
        rebound = bound.rebind_after_public_zone_move(
            "ember-real@gy",
            to_zone="graveyard",
            moved_by_granted_ability=True,
        )
        snapshot["annotations"][GRANTED_SOURCE_REFERENCES_ANNOTATION] = {
            "trigger:front:n1:granted": _ref_to_dict(rebound),
        }
        snap_refs = create_tokens(
            engine,
            "A",
            name="",
            quantity=1,
            copy_of=holder.ref,
            copy_snapshot=snapshot,
            reason="core7 snapshot copy",
        )
        token_snap = engine._resolve_object("A", snap_refs[0], zones={"battlefield"})
        propagated_snap = token_snap.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION]["trigger:front:n1:granted"]
        self.assertEqual(ember_real.object_id, propagated_snap["granting_source_object_id"])
        self.assertEqual("ember-real@gy", propagated_snap["current_object_id"])
        self.assertEqual(token_snap.object_id, propagated_snap["granted_to_object_id"])
        self.assertEqual(
            holder.object_id,
            holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION]["trigger:front:n1:granted"]["granted_to_object_id"],
        )

        # Malformed granted_source_references fail closed.
        bad_holder = CardInstance(
            object_id="bad-holder@bf",
            ref="BH1",
            oracle_id=holder.oracle_id,
            printed_name="Bad Holder",
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=12,
            known_to=["A", "B"],
            revealed_to=["A", "B"],
            annotations={
                "object_characteristics": {
                    "name": "Bad Holder",
                    "type_line": "Creature — Construct",
                    "oracle_text": "",
                    "power": "1",
                    "toughness": "1",
                    "colors": [],
                    "keywords": [],
                    "ability_fragments": [],
                }
            },
        )
        engine.state.cards[bad_holder.object_id] = bad_holder
        engine.state.players["A"].zones["battlefield"].append(bad_holder.object_id)

        for malformed in (
            ["not-a-mapping"],
            {"": _ref_to_dict(bound)},
            {"trigger:front:n1:granted": {"granting_source_object_id": "x"}},
            {"trigger:front:n1:granted": {**_ref_to_dict(bound), "extra": True}},
        ):
            with self.subTest(malformed=malformed):
                bad_holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = malformed
                with self.assertRaises(TokenCreationError):
                    create_tokens(
                        engine,
                        "A",
                        name="",
                        quantity=1,
                        copy_of=bad_holder.ref,
                        reason="core7 malformed copy",
                    )

    def test_core7_public_zone_rebind_and_fail_closed_guards(self) -> None:
        session = self._new_session(201502)
        engine = session.engine

        holder = self._find_card(engine, "A", "Mishra, Eminent One")
        self._move_to_battlefield(engine, holder)
        ability_key = "trigger:front:n1:granted"
        bound = bind_granted_ability_source_reference(
            granting_source_object_id="ember-1@bf",
            printed_name="Ember Rig",
            granted_to_object_id=holder.object_id,
        )
        holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = {ability_key: _ref_to_dict(bound)}

        # Moving by something other than the granted ability leaves binding untouched.
        unchanged = rebind_granted_source_references_for_card(
            holder,
            ability_key=ability_key,
            old_source_object_id="ember-1@bf",
            new_source_object_id="ember-1@gy-other",
            to_zone="graveyard",
            moved_by_granted_ability=False,
        )
        self.assertEqual("ember-1@bf", unchanged.current_object_id)

        # Same-name impostor or stale incarnation never rebinds.
        ignored = rebind_granted_source_references_for_card(
            holder,
            ability_key=ability_key,
            old_source_object_id="ember-impostor@bf",
            new_source_object_id="ember-impostor@gy",
            to_zone="graveyard",
            moved_by_granted_ability=True,
        )
        self.assertEqual("ember-1@bf", ignored.current_object_id)

        # Non-public zones fail closed with SemanticNodeError.
        for private_zone in ("hand", "library", "sideboard"):
            with self.subTest(private_zone=private_zone):
                with self.assertRaises(SemanticNodeError):
                    rebind_granted_source_references_for_card(
                        holder,
                        ability_key=ability_key,
                        old_source_object_id="ember-1@bf",
                        new_source_object_id=f"ember-1@{private_zone}",
                        to_zone=private_zone,
                        moved_by_granted_ability=True,
                    )
                self.assertEqual(
                    "ember-1@bf",
                    holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION][ability_key]["current_object_id"],
                )

        # Every public zone rebinds cleanly, and a subsequent token copy preserves the rebound identity.
        current_id = "ember-1@bf"
        for zone in sorted(PUBLIC_ZONES):
            next_id = f"ember-1@{zone}"
            rebound = rebind_granted_source_references_for_card(
                holder,
                ability_key=ability_key,
                old_source_object_id=current_id,
                new_source_object_id=next_id,
                to_zone=zone,
                moved_by_granted_ability=True,
            )
            self.assertEqual("ember-1@bf", rebound.granting_source_object_id)
            self.assertEqual(next_id, rebound.current_object_id)
            current_id = next_id

        copy_refs = create_tokens(
            engine,
            "A",
            name="",
            quantity=1,
            copy_of=holder.ref,
            reason="core7 post-rebind copy",
        )
        copied_token = engine._resolve_object("A", copy_refs[0], zones={"battlefield"})
        copied_entry = copied_token.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION][ability_key]
        self.assertEqual("ember-1@bf", copied_entry["granting_source_object_id"])
        self.assertEqual(current_id, copied_entry["current_object_id"])
        self.assertEqual(copied_token.object_id, copied_entry["granted_to_object_id"])

        # Missing ability_key returns None; malformed annotations raise SemanticNodeError.
        self.assertIsNone(
            rebind_granted_source_references_for_card(
                holder,
                ability_key="trigger:missing",
                old_source_object_id=current_id,
                new_source_object_id="ember-1@exile",
                to_zone="exile",
                moved_by_granted_ability=True,
            )
        )
        with self.assertRaises(SemanticNodeError):
            rebind_granted_source_references_for_card(
                holder,
                ability_key=" ",
                old_source_object_id=current_id,
                new_source_object_id="ember-1@exile",
                to_zone="exile",
                moved_by_granted_ability=True,
            )
        holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = "corrupt"
        with self.assertRaises(SemanticNodeError):
            rebind_granted_source_references_for_card(
                holder,
                ability_key=ability_key,
                old_source_object_id=current_id,
                new_source_object_id="ember-1@exile",
                to_zone="exile",
                moved_by_granted_ability=True,
            )

    def test_core7_runtime_gained_ability_rewrites_201_5b_and_preserves_201_5a(self) -> None:
        session = self._new_session(201503)
        engine = session.engine

        recipient = self._find_card(engine, "A", "Mishra, Eminent One")
        self._move_to_battlefield(engine, recipient)

        gained_trigger = GrantedTriggeredAbilitySpec(
            ability_id="trigger:front:n1:gained",
            semantic_key="test:core7:gained-trigger",
            event="combat.attack",
            label="Whenever Skithiryx attacks, Skithiryx, the Blight Dragon deals 1 damage to a creature named Skithiryx.",
        )
        gained_activated = GrantedActivatedAbilitySpec(
            ability_id="ability:front:n1:gained",
            semantic_key="test:core7:gained-activated",
            cost_text="Sacrifice Ant",
            effect_text="Ant deals 2 damage. Ant-Man stays intact. Target named Ant stays.",
        )
        foreign_grant = GrantedTriggeredAbilitySpec(
            ability_id="trigger:front:n1:granted",
            semantic_key="test:core7:foreign-grant",
            event="combat.attack",
            label="Whenever equipped creature attacks, sacrifice Ember Rig.",
        )
        ember_ref = bind_granted_ability_source_reference(
            granting_source_object_id="ember-9@bf",
            printed_name="Ember Rig",
            granted_to_object_id=recipient.object_id,
        )

        recipient.annotations["granted_ability_fragments"] = [
            ability_fragment_to_dict(gained_trigger),
            ability_fragment_to_dict(gained_activated),
            ability_fragment_to_dict(foreign_grant),
        ]
        recipient.annotations["granted_ability_original_names"] = {
            "trigger:front:n1:gained": "Skithiryx, the Blight Dragon",
            "ability:front:n1:gained": "Ant",
            "trigger:front:n1:granted": "Ember Rig",
        }
        recipient.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = {
            "trigger:front:n1:granted": _ref_to_dict(ember_ref),
        }

        base = engine._read_compiled_base(recipient)
        evaluated = evaluate_card_characteristics(recipient, base)
        by_id = {
            ability_fragment_from_dict(entry).ability_id: ability_fragment_from_dict(entry)
            for entry in evaluated["ability_fragments"]
            if entry.get("kind") in {"granted_triggered", "granted_activated"}
        }
        self.assertEqual(
            "Whenever Mishra, Eminent One attacks, Mishra, Eminent One deals 1 damage to a creature named Skithiryx.",
            by_id["trigger:front:n1:gained"].label,
        )
        self.assertEqual(
            "Sacrifice Mishra, Eminent One",
            by_id["ability:front:n1:gained"].cost_text,
        )
        self.assertEqual(
            "Mishra, Eminent One deals 2 damage. Ant-Man stays intact. Target named Ant stays.",
            by_id["ability:front:n1:gained"].effect_text,
        )
        # CR 201.5a foreign-grantor binding prevents CR 201.5b rewrite.
        self.assertEqual(
            "Whenever equipped creature attacks, sacrifice Ember Rig.",
            by_id["trigger:front:n1:granted"].label,
        )

        # Host _declared_component_fragments matches evaluate_card_characteristics.
        declared = {
            ability_fragment_from_dict(entry).ability_id: ability_fragment_from_dict(entry)
            for entry in engine._declared_component_fragments(recipient, base)
            if isinstance(entry, dict) and entry.get("kind") in {"granted_triggered", "granted_activated"}
        }
        self.assertEqual(by_id["trigger:front:n1:gained"].label, declared["trigger:front:n1:gained"].label)
        self.assertEqual(by_id["ability:front:n1:gained"].effect_text, declared["ability:front:n1:gained"].effect_text)
        self.assertEqual(by_id["trigger:front:n1:granted"].label, declared["trigger:front:n1:granted"].label)

        # Copy override name becomes the CR 201.5b recipient name.
        recipient.annotations["copy_overrides"] = {"name": "Quicksilver Elemental"}
        renamed_eval = evaluate_card_characteristics(recipient, base)
        renamed_by_id = {
            ability_fragment_from_dict(entry).ability_id: ability_fragment_from_dict(entry)
            for entry in renamed_eval["ability_fragments"]
            if entry.get("kind") == "granted_triggered"
        }
        self.assertEqual(
            "Whenever Quicksilver Elemental attacks, Quicksilver Elemental deals 1 damage to a creature named Skithiryx.",
            renamed_by_id["trigger:front:n1:gained"].label,
        )

        # Same-name no-op (case-insensitive).
        recipient.annotations["copy_overrides"] = {"name": "skithiryx, the blight dragon"}
        same_eval = evaluate_card_characteristics(recipient, base)
        same_by_id = {
            ability_fragment_from_dict(entry).ability_id: ability_fragment_from_dict(entry)
            for entry in same_eval["ability_fragments"]
            if entry.get("kind") == "granted_triggered"
        }
        self.assertEqual(gained_trigger.label, same_by_id["trigger:front:n1:gained"].label)

        # Static component fragment map still runs without skipping cards carrying 201.5a/201.5b annotations.
        recipient.annotations.pop("copy_overrides", None)
        static_map = engine._effective_static_component_fragment_map()
        self.assertIn(recipient.object_id, static_map)

        # Malformed annotations fail closed.
        for bad_names in ("", 123, {"": "Ant"}, {"trigger:front:n1:gained": "   "}):
            with self.subTest(bad_names=bad_names):
                recipient.annotations["granted_ability_original_names"] = bad_names
                with self.assertRaises(ContinuousEffectError):
                    rewrite_gained_ability_fragments(recipient, [gained_trigger])
        recipient.annotations["granted_ability_original_names"] = "Skithiryx, the Blight Dragon"
        recipient.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = ["not-a-mapping"]
        with self.assertRaises(ContinuousEffectError):
            rewrite_gained_ability_fragments(recipient, [gained_trigger])

    def test_core7_replay_determinism_and_privacy(self) -> None:
        session = self._new_session(201504)
        engine = session.engine

        holder = self._find_card(engine, "A", "Mishra, Eminent One")
        self._move_to_battlefield(engine, holder)
        ability_key = "trigger:front:n1:granted"
        bound = bind_granted_ability_source_reference(
            granting_source_object_id="ember-42@bf",
            printed_name="Ember Rig",
            granted_to_object_id=holder.object_id,
        )
        holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = {ability_key: _ref_to_dict(bound)}
        gained = GrantedTriggeredAbilitySpec(
            ability_id="trigger:front:n1:gained",
            semantic_key="test:core7:replay-gained",
            event="combat.attack",
            label="Whenever Skithiryx attacks, Skithiryx gains flying.",
        )
        holder.annotations["granted_ability_fragments"] = [ability_fragment_to_dict(gained)]
        holder.annotations["granted_ability_original_names"] = {
            "trigger:front:n1:gained": "Skithiryx, the Blight Dragon",
        }

        rebind_granted_source_references_for_card(
            holder,
            ability_key=ability_key,
            old_source_object_id="ember-42@bf",
            new_source_object_id="ember-42@exile",
            to_zone="exile",
            moved_by_granted_ability=True,
        )
        copy_refs = create_tokens(
            engine,
            "A",
            name="",
            quantity=1,
            copy_of=holder.ref,
            reason="core7 replay copy",
        )
        copied_token = engine._resolve_object("A", copy_refs[0], zones={"battlefield"})

        # Opponent projection must not leak internal CR 201.5 annotation metadata.
        projected = json.dumps(session.projector._snapshot("pilot:B"), sort_keys=True)
        self.assertNotIn(GRANTED_SOURCE_REFERENCES_ANNOTATION, projected)
        self.assertNotIn("granted_ability_original_names", projected)

        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_path = Path(temporary) / "core7-201-5-replay"
            session.save(record_path)
            replay = replay_record(record_path, self.db, verify=True)
            resumed = type(session).load(self.db, record_path)

        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])
        self.assertEqual(expected_hash, authoritative_state_hash(resumed.state))
        replayed_token = resumed.state.cards[copied_token.object_id]
        self.assertEqual(
            holder.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION][ability_key]["current_object_id"],
            replayed_token.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION][ability_key]["current_object_id"],
        )
        self.assertEqual(
            replayed_token.object_id,
            replayed_token.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION][ability_key]["granted_to_object_id"],
        )
        replayed_holder = resumed.state.cards[holder.object_id]
        replayed_eval = evaluate_card_characteristics(
            replayed_holder, resumed.engine._read_compiled_base(replayed_holder)
        )
        gained_fragments = [
            ability_fragment_from_dict(entry)
            for entry in replayed_eval["ability_fragments"]
            if entry.get("kind") == "granted_triggered"
        ]
        self.assertEqual(1, len(gained_fragments))
        self.assertEqual(
            "Whenever Mishra, Eminent One attacks, Mishra, Eminent One gains flying.",
            gained_fragments[0].label,
        )


if __name__ == "__main__":
    unittest.main()
