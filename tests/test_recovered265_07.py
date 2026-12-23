"""CR 713. Validate physical Hanweir identities across entry and departure."""

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_meld_pair as fixtures
from quorune.meld_model import MeldPairSpec
from quorune.record import authoritative_state_hash

SOURCE, PARTNER, RESULT = fixtures.SOURCE, fixtures.PARTNER, fixtures.RESULT


class MeldIntegrityTests(InheritedNativeFixture, unittest.TestCase):
    start = fixtures.MeldPairTests.start
    offers = fixtures.MeldPairTests.offers
    activate_meld = fixtures.MeldPairTests.activate_meld
    _resolved_pair = fixtures.MeldPairTests._resolved_pair

    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from scripts.build_test_database import build_fixture_database
        from scripts.compact_ci_dependencies import read_card_fixture

        fixtures.MeldPairTests.setUpClass.__func__(cls)
        directory = Path(cls.temporary.name)
        base = ROOT / "tests/fixtures"
        support = json.loads((directory / "meld-removal-cards.json").read_text(encoding="utf8"))
        pool = read_card_fixture(base / "aftermath-cards.json")
        walker, = (card for card in pool["cards"] if card["name"] == "Dauthi Voidwalker")
        support["cards"].append(walker)
        support["rulings"].extend(row for row in pool.get("rulings", ())
                                  if row["oracle_id"] == walker["oracle_id"])
        expanded = directory / "competing-replacements.json"
        expanded.write_text(json.dumps(support), encoding="utf8")
        database = directory / "meld-voidwalker.sqlite3"
        build_fixture_database([base / "hanweir-meld-cards.json",
                                base / "next-personal-turn-protection-cards.json", expanded], database)
        cls.db.close()
        cls.db = CardDatabase(database)

    def test_saved_meld_component_order_and_face_identity(self):
        game, source, partner, _, _ = self._resolved_pair(713501)
        storage = game.state.cards[source.object_id].permanent_composition
        self.assertEqual((source.object_id, partner.object_id), storage.melded_face.component_ids)
        self.assertNotIn(partner.object_id, game.state.cards)
        self.assertEqual(RESULT, storage.melded_face.characteristics["name"])
        self.assertEqual(storage, type(storage).from_dict(storage.to_dict()))
        before = authoritative_state_hash(game.state)
        for field, value in (
            ("component_ids", [partner.object_id, source.object_id]),
            ("component_ids", [source.object_id, source.object_id]),
            ("oracle_id", source.oracle_id),
            ("timestamp", 0),
        ):
            raw = storage.to_dict()
            raw["melded_face"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                type(storage).from_dict(raw)
        self.assertEqual(before, authoritative_state_hash(game.state))
        loaded = self.replay(game, load=True)
        self.assertEqual(storage, loaded.state.cards[source.object_id].permanent_composition)

    def test_meld_fronts_and_combination_ignore_face_changes(self):
        from quorune.permanent_transform import commit_transform_batch, transform_permanent
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(713502)
        source = self.add(game.engine, SOURCE)
        partner = self.add(game.engine, PARTNER)
        self.start(game, source, partner)

        def unchanged(card, name, mana_value):
            current = game.engine._effective_card_data(card)
            self.assertEqual((name, mana_value), (current["name"], current["mana_value"]))
            values = game.engine._copyable_characteristics(card)
            before = authoritative_state_hash(game.state)
            self.assertIsNone(transform_permanent(
                game.engine, card, expected_transform_count=card.transform_count, day_night_instruction=False,
            ))
            self.assertEqual((), commit_transform_batch(
                game.engine, (card,), reason="convert", day_night_instruction=False, conversion=True,
                expected_transform_counts={card.object_id: card.transform_count},
            ))
            self.assertFalse(ZoneTransitionOwner(game.engine).turn_face_down(card))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(values, game.engine._copyable_characteristics(card))
            self.assertFalse(card.face_down)

        unchanged(source, SOURCE, 0)
        unchanged(partner, PARTNER, 3)
        self.activate_meld(game, source)
        self.assertIsNone(self.resolve(game))
        unchanged(game.state.cards[source.object_id], RESULT, 3)
        self.replay(game, load=True)

    def test_hidden_meld_front_and_combined_name_selection(self):
        from quorune.entry_designations import resolve_entry_card_name

        game = self.session(713503)
        card = self.add(game.engine, PARTNER, seat="B", zone="hand")
        self.start(game, card)
        data = game.engine._effective_card_data(card)
        self.assertEqual((PARTNER, "2", "3"), (data["name"], data["power"], data["toughness"]))
        public = json.dumps(game.packet("pilot:A", full=True))
        for secret in (PARTNER, card.oracle_id, RESULT):
            self.assertNotIn(secret, public)
        self.assertIn(PARTNER, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual(RESULT, resolve_entry_card_name(self.db, RESULT, nonland=True))
        self.assertEqual(SOURCE, resolve_entry_card_name(self.db, SOURCE, nonland=False, land_only=True))
        for name, land_only in ((RESULT, True), (SOURCE, False), ("Hanweir, the Writhing", False)):
            with self.subTest(name=name), self.assertRaises(ValueError):
                resolve_entry_card_name(self.db, name, nonland=not land_only, land_only=land_only)

    def _exile_pair(self):
        from quorune.meld_entry import prepare_meld_entry

        game = self.session(713504)
        anchor, partner = (self.add(game.engine, name, zone="exile") for name in (SOURCE, PARTNER))
        result = self.db.lookup(RESULT, fuzzy=False)
        entry = prepare_meld_entry(game.engine, anchor, partner, result, actor="A")
        return game, (entry.anchor, entry.companion), entry

    def test_exile_entry_checks_actor_and_distinct_members(self):
        from quorune.errors import GameRuleError
        from quorune.meld_entry import prepare_meld_entry

        game, identities, entry = self._exile_pair()
        anchor, partner = (game.state.cards[row.object_id] for row in identities)
        result = self.db.lookup(RESULT, fuzzy=False)
        before = authoritative_state_hash(game.state)
        self.assertEqual(RESULT, entry.face_values["name"])
        for second, actor in ((partner, "B"), (anchor, "A")):
            with self.subTest(actor=actor), self.assertRaises(GameRuleError):
                prepare_meld_entry(game.engine, anchor, second, result, actor=actor)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_joint_arrival_rolls_back_after_both_cards_are_consumed(self):
        from unittest.mock import patch
        from quorune.meld_entry import commit_meld_entry
        from quorune.zone_transitions import ZoneTransitionOwner

        game, identities, entry = self._exile_pair()
        owner = ZoneTransitionOwner(game.engine)
        anchor, partner = identities
        before = authoritative_state_hash(game.state)

        def interrupt(*args, **kwargs):
            self.assertNotIn(partner.object_id, game.state.cards)
            self.assertIsNotNone(game.state.cards[anchor.object_id].permanent_composition)
            raise RuntimeError("joint entry interrupted")

        with patch.object(ZoneTransitionOwner, "_journal_move", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "joint entry interrupted"):
                commit_meld_entry(owner, entry, reason="rollback")
        self.assertEqual(before, authoritative_state_hash(game.state))
        for member in identities:
            self.assertEqual("exile", game.state.cards[member.object_id].zone)
        refs = commit_meld_entry(ZoneTransitionOwner(game.engine), entry, reason="retry")
        root = game.state.cards[anchor.object_id]
        self.assertEqual((root.ref,), refs)
        self.assertEqual(RESULT, game.engine._effective_card_data(root)["name"])
        self.assertNotIn(partner.object_id, game.state.cards)

    def test_departing_pair_uses_destination_principal_and_private_library_order(self):
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        for destination, chooser in (("library", "A"), ("graveyard", "A"), ("exile", "B")):
            for reverse in (False, True):
                with self.subTest(destination=destination, reverse=reverse):
                    game, source, partner, _, _ = self._resolved_pair(713505)
                    order = (source.object_id, partner.object_id)
                    if reverse:
                        order = order[::-1]
                    previous = list(game.state.players["A"].zones[destination])

                    def depart(seat, ids):
                        return ZoneTransitionOwner(game.engine).depart_composition(
                            source.object_id, destination, physical_order=ids, chooser=seat, actor="B",
                            position="bottom", reason="ordered meld departure",
                        )

                    before = authoritative_state_hash(game.state)
                    for seat, ids in (("A" if chooser == "B" else "B", order), (chooser, order[:1]),
                                      (chooser, (order[0], order[0]))):
                        with self.assertRaises(GameRuleError):
                            depart(seat, ids)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    depart(chooser, order)
                    first, second = (game.state.cards[oid] for oid in order)
                    self.assertIsNone(first.permanent_composition)
                    self.assertIsNone(second.permanent_composition)
                    for card, name in ((source, SOURCE), (partner, PARTNER)):
                        live = game.state.cards[card.object_id]
                        self.assertEqual(destination, live.zone)
                        self.assertEqual(name, game.engine._effective_card_data(live)["name"])
                    event, = (event for event in game.state.events if event.code == "composition.departure")
                    self.assertEqual(2, event.details["count"])
                    if destination == "exile":
                        self.assertLess(first.zone_timestamp, second.zone_timestamp)
                    elif destination == "library":
                        self.assertEqual([*order, *previous], game.state.players["A"].zones[destination])
                        self.assertNotIn("objects", event.details)
                        self.assertNotIn("order", event.details)
                        for seat in ("B", "C", "D"):
                            projected = json.dumps(game.packet("pilot:" + seat, full=True)["state"])
                            for card in (source, partner):
                                self.assertNotIn(card.ref, projected)
                    else:
                        self.assertEqual([*previous, *order], game.state.players["A"].zones[destination])

    def test_two_replacements_redirect_the_pair_once_and_exiler_orders(self):
        game, source, partner, murder, _ = self._resolved_pair(713506)
        # The caster also controls the replacement sources, so Murder itself
        # cannot be replaced. The melded creature belongs to its opponent.
        for index in range(2):
            self.add(game.engine, "Dauthi Voidwalker", seat="B", ref=f"replacer-{index}")
        self.checkpoint(game)
        self.cast_for(game, "B", murder, [source.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        choice = {"action_id": "choose", "replacement": options[1]["id"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", choice).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        selected = game.act("pilot:A", choice)
        self.assertTrue(selected.ok, selected.summary)
        self.assertEqual(["pilot:B"], list(game.pending_principals()))
        self.assertNotIn(partner.object_id, game.state.cards)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [partner.ref, source.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:B", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        for member in (partner, source):
            card = game.state.cards[member.object_id]
            self.assertEqual(("exile", 1), (card.zone, card.counters.get("void")))
        self.assertLess(game.state.cards[partner.object_id].zone_timestamp,
                        game.state.cards[source.object_id].zone_timestamp)
        self.assertEqual("graveyard", game.state.cards[murder.object_id].zone)
        self.assertEqual(1, sum(event.code == "replacement.apply" for event in game.state.events))
        self.replay(game, load=True)

    def _depart_mixed_batch(self):
        """Capture the actual facts supplied to trigger consumers without replacing dispatch."""
        from unittest.mock import patch
        from quorune import zone_trigger_processing
        from quorune.composition_departure_batch import prepare_composition_departure_batch
        from quorune.composition_departure_commit import commit_prepared_composition_departures
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, partner, _, _ = self._resolved_pair(713507)
        ordinary = self.add(game.engine, "Plains", seat="B", ref="unrelated-land")
        owner = ZoneTransitionOwner(game.engine)
        changes = ((source.object_id, "graveyard"), (ordinary.object_id, "graveyard"))
        batch = prepare_composition_departure_batch(owner, changes, actor="C", reason="mixed departure")
        self.assertEqual(1, len(batch.request.choices))
        ordered = batch.with_orders(((partner.ref, source.ref),))
        original = zone_trigger_processing.dispatch_zone_change_occurrence
        with patch.object(zone_trigger_processing, "dispatch_zone_change_occurrence", wraps=original) as publish:
            commit_prepared_composition_departures(owner, ordered)
        records = tuple((call.args[1], call.kwargs["composition_departures"])
                        for call in publish.call_args_list if "composition_departures" in call.kwargs)
        self.assertEqual(4, len(records))
        parent, parts = records[0]
        self.assertEqual(source.object_id, parent.object_id)
        self.assertEqual((partner.object_id, source.object_id), tuple(part.object_id for part in parts))
        self.assertEqual(tuple(parts), tuple(fact for fact, _ in records[1:3]))
        self.assertTrue(all(not linked for _, linked in records[1:]))
        self.assertEqual(ordinary.object_id, records[-1][0].object_id)
        return game, records

    def test_mixed_departures_count_permanents_separately_from_cards(self):
        from quorune.zone_trigger_events import normalized_zone_trigger_events

        game, records = self._depart_mixed_batch()
        before = authoritative_state_hash(game.state)
        kinds = [[event.kind for event in normalized_zone_trigger_events(fact)] for fact, _ in records]
        self.assertEqual([1, 0, 0, 1], [row.count("permanent.leave") for row in kinds])
        self.assertEqual([1, 0, 0, 1], [row.count("permanent.graveyard") for row in kinds])
        self.assertEqual([0, 1, 1, 1], [row.count("card.enter_graveyard") for row in kinds])
        self.assertEqual([1, 0, 0, 0], [row.count("creature.dies") for row in kinds])
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_committed_parts_require_complete_parent_before_filtering(self):
        from dataclasses import replace
        from quorune.event_card_return import committed_departure_arrivals
        from quorune.native_rules import native

        game, records = self._depart_mixed_batch()
        parent, parts = records[0]
        ordinary, _ = records[-1]
        first, second = parts
        before = authoritative_state_hash(game.state)
        split = (first, replace(second, destination="command"))
        self.assertEqual(split, committed_departure_arrivals(parent, split, label="Redirect"))
        self.assertEqual((first,), tuple(native.committed_death_parts(parent, split)))
        for read in (native.committed_death_parts,
                     lambda root, rows: committed_departure_arrivals(root, rows, label="Death")):
            self.assertEqual((ordinary,), tuple(read(ordinary, ())))
            for order in (parts, parts[::-1]):
                self.assertEqual(tuple(order), tuple(read(parent, order)))
            for root, rows in ((parent, (first,)), (parent, (first, ordinary)), (first, parts)):
                with self.subTest(reader=read, root=root.object_id, count=len(rows)), self.assertRaises(ValueError):
                    read(root, rows)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_death_effect_finds_both_successors_and_skips_new_incarnations(self):
        from types import SimpleNamespace
        from quorune.event_card_return import (
            DEATH_EXILE_ARRIVALS, DEATH_LAND_EXILE_CAPABILITY, apply_death_source_exile,
            death_source_exile_context, death_source_exile_effect,
        )

        # Supply only the subscription. Movement, departure and follow-up all
        # use the real engine. This does not grant a new card capability.
        program = SimpleNamespace(capability_dependencies=(DEATH_LAND_EXILE_CAPABILITY,))
        subscriber = SimpleNamespace(semantics=SimpleNamespace(programs_for_event=lambda event: (program,)))
        for stale in (False, True):
            with self.subTest(stale=stale):
                game, records = self._depart_mixed_batch()
                parent, parts = records[0]
                ordinary, _ = records[-1]
                before = authoritative_state_hash(game.state)
                with self.assertRaises(ValueError):
                    death_source_exile_context(subscriber, {}, parent, (parts[0],))
                context = death_source_exile_context(subscriber, {}, parent, parts)
                self.assertEqual(before, authoritative_state_hash(game.state))
                arrivals = context[DEATH_EXILE_ARRIVALS]
                self.assertEqual([part.object_id for part in parts], [row["object_id"] for row in arrivals])
                effect = json.loads(json.dumps({**death_source_exile_effect(), **context}))
                if stale:
                    changed = parts[0].object_id
                    game.engine.move_card(changed, "hand", log=False)
                    game.engine.move_card(changed, "graveyard", log=False)
                    self.assertNotEqual(parts[0].current_logical_object_id, game.state.cards[changed].logical_object_id)
                moved = apply_death_source_exile(game.engine, effect, actor="C", reason="death follow-up")
                expected = parts[1:] if stale else parts
                self.assertEqual(tuple(part.card_ref for part in expected), moved)
                self.assertEqual("graveyard", game.state.cards[ordinary.object_id].zone)
                for part in parts:
                    self.assertEqual("exile" if part in expected else "graveyard", game.state.cards[part.object_id].zone)
                before = authoritative_state_hash(game.state)
                self.assertEqual((), apply_death_source_exile(game.engine, effect, actor="C", reason="repeat"))
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_uncombined_front_characteristics_survive_every_ordinary_zone(self):
        from quorune.carddb_characteristics import library_reveal_printed_identity
        from quorune.rules.composition_faces import physical_card_transform_faces

        game = self.session(713510)
        source = self.add(game.engine, SOURCE, ref="ordinary-land")
        partner = self.add(game.engine, PARTNER, ref="ordinary-creature")
        self.start(game, source, partner)
        for original, name, expected, mana in (
            (source, SOURCE, "Land", 0), (partner, PARTNER, "Creature — Human Soldier", 3),
        ):
            for zone in ("battlefield", "hand", "library", "graveyard", "exile", "outside"):
                with self.subTest(zone=zone, name=name):
                    if zone != "battlefield":
                        game.engine.move_card(original.object_id, zone, log=False)
                    live = game.state.cards[original.object_id]
                    self.assertEqual(zone, live.zone)
                    before = authoritative_state_hash(game.state)
                    record = game.engine.card_record(live)
                    self.assertEqual("meld", record.layout)
                    self.assertIsNone(physical_card_transform_faces(game.engine, live, record))
                    self.assertEqual((name, expected), library_reveal_printed_identity(record))
                    for values in (game.engine._effective_card_data(live), game.engine._copyable_characteristics(live)):
                        self.assertEqual((name, expected, mana),
                                         (values["name"], values["type_line"], values["mana_value"]))
                    self.assertIsNone(live.permanent_composition)
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_meld_partner_continuation_rejects_stale_and_foreign_refs(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.meld_model import meld_pair_effects
        from quorune.replacement.immutable import FrozenMap, thaw_value
        from quorune.semantic_choices.meld_partner import (
            complete_meld_partner, prepare_meld_partner,
        )
        from quorune.semantic_choices.model import SemanticChoiceError

        rows = {
            ref: SimpleNamespace(ref=ref, object_id=ref, logical_object_id=f"{ref}@1")
            for ref in ("left", "right")
        }
        query = SimpleNamespace(object=Mock(side_effect=rows.get), choice_candidate_refs=lambda: tuple(rows))
        context = SimpleNamespace(query=query, stack_ref="meld-action")
        effect, _ = meld_pair_effects(MeldPairSpec(SOURCE, PARTNER, RESULT))
        preparation = prepare_meld_partner(effect, context)
        issued = preparation.continuation_effect
        saved = json.loads(json.dumps(thaw_value(issued)))
        continuation = SimpleNamespace(effect=FrozenMap(saved))
        chosen = {"objects": ["right"]}
        completion = complete_meld_partner(continuation, chosen, query)
        exile, = completion.prepend_effects
        self.assertEqual("exile", exile["phase"])
        self.assertEqual({"object_id": "right", "logical_object_id": "right@1"}, dict(exile["partner"]))
        for response in ({"objects": ["foreign"]}, {"objects": []},
                         {"objects": ["left", "right"]}, {**chosen, "authority": "other"}):
            with self.subTest(response=response), self.assertRaises(SemanticChoiceError):
                complete_meld_partner(continuation, response, query)
        rows["right"].logical_object_id = "right@2"
        with self.assertRaises(SemanticChoiceError):
            complete_meld_partner(continuation, chosen, query)
        self.assertEqual(saved, thaw_value(issued))

    def test_saved_exile_rejects_invalid_cardinality_and_identity(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.errors import GameRuleError
        from quorune.meld_model import meld_pair_effects
        from quorune.meld_resolution import MELD_EXILE_COMMIT, resolve_meld_instruction

        game, identities, entry = self._exile_pair()
        _, effect = meld_pair_effects(entry.pair)
        source, partner = (identity.to_dict() for identity in identities)
        state = authoritative_state_hash(game.state)
        item = SimpleNamespace(source_object_id=source["object_id"], context={})
        # Isolate the saved commitment decoder downstream of activation trust.
        # The real activation and authority checks run in the replay tests.
        with patch("quorune.meld_resolution._require_meld_program"):
            self.assertEqual((), resolve_meld_instruction(game.engine, item, effect, actor="A", reason="absent"))
            for malformed in ([], [source], [source, partner, source],
                              [source, source], [source, {**partner, "extra": True}],
                              [source, {**partner, "logical_object_id": False}]):
                item.context[MELD_EXILE_COMMIT] = malformed
                with self.subTest(commitment=malformed), self.assertRaises(GameRuleError):
                    resolve_meld_instruction(game.engine, item, effect, actor="A", reason="invalid")
                self.assertEqual(state, authoritative_state_hash(game.state))

    def test_meld_activation_without_current_program_cannot_reuse_exile_pair(self):
        from types import SimpleNamespace
        from quorune.errors import GameRuleError
        from quorune.meld_model import meld_pair_effects
        from quorune.meld_resolution import MELD_EXILE_COMMIT, resolve_meld_instruction

        game, identities, entry = self._exile_pair()
        _, effect = meld_pair_effects(entry.pair)
        context = {
            MELD_EXILE_COMMIT: [identity.to_dict() for identity in identities],
            "currently_resolving": True,
        }
        item = SimpleNamespace(controller="A", kind="activated_ability", targets=(), context=context,
                               source_object_id=identities[0].object_id, semantic_key="withdrawn:meld")
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "original resolving activation"):
            resolve_meld_instruction(game.engine, item, effect, actor="A", reason="withdrawn")
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(all(game.state.cards[member.object_id].zone == "exile" for member in identities))

    def test_front_catalogue_expansion_requires_both_records(self):
        from dataclasses import replace
        from unittest.mock import Mock
        from quorune.meld_model import related_meld_records

        source, partner, result = (self.db.lookup(name, fuzzy=False) for name in (SOURCE, PARTNER, RESULT))
        for front, other in ((source, partner), (partner, source)):
            self.assertEqual([front, other, result], list(related_meld_records(self.db, (front,))))
        for invalid in (result, replace(source, layout="normal"), replace(source, name="Unknown half")):
            self.assertEqual([invalid], list(related_meld_records(self.db, (invalid,))))
        for answer in ((partner, KeyError(RESULT)), (replace(partner, layout="normal"), result)):
            catalog = Mock()
            catalog.lookup.side_effect = answer
            self.assertEqual([source], list(related_meld_records(catalog, (source,))))

    def test_meld_masks_hide_front_and_reject_foreign_and_token_authority(self):
        from dataclasses import replace
        from quorune.manifest import physical_manifest_turn_up_spec
        from quorune.rules.morph_actions import build_turn_face_up_offer
        from quorune.zone_transitions import ZoneTransitionOwner

        for method in ("manifest", "cloak"):
            with self.subTest(method=method):
                game = self.session(713508)
                creature = self.add(game.engine, PARTNER, zone="library", ref="hidden-one")
                land = self.add(game.engine, SOURCE, zone="library", ref="hidden-two")
                for card in (land, creature):
                    self.assert_closed(game, card)
                    ZoneTransitionOwner(game.engine).move_card(
                        card.object_id, "battlefield", controller="A", semantic_events=True,
                        manifest_entry=method == "manifest", cloak_entry=method == "cloak", reason=method,
                    )
                    data = game.engine._effective_card_data(card)
                    self.assertTrue(card.face_down)
                    self.assertEqual(("", "Creature", 0), (data["name"], data["type_line"], data["mana_value"]))
                    self.assertEqual(["Ward {2}"] if method == "cloak" else [], data["keywords"])
                    self.assertEqual((2, 2), tuple(game.engine._numeric_stat(card.object_id, stat)
                                                   for stat in ("power", "toughness")))
                scenario.prepare_checkpoint(self, game, mana={"R": 1, "C": 2})
                game = self.replay(game, load=True)
                hidden = game.state.cards[creature.object_id]
                hidden_land = game.state.cards[land.object_id]
                for seat in "BCD":
                    projection = json.dumps(game.packet("pilot:" + seat, full=True))
                    for secret in (SOURCE, PARTNER, RESULT, creature.oracle_id, land.oracle_id):
                        self.assertNotIn(secret, projection)
                    self.assertIsNone(build_turn_face_up_offer(game.engine, seat, hidden, method=method))
                self.assertIsNone(build_turn_face_up_offer(game.engine, "A", hidden_land, method=method))
                token = replace(hidden, object_kind="token", is_token=True)
                self.assertIsNone(physical_manifest_turn_up_spec(game.engine, token, method=method))
