from __future__ import annotations

import unittest
from tests.test_activated_self_transform import (
    CardDatabase,
    DeckDefinition,
    DeckEntry,
    Path,
    ROOT,
    authoritative_state_hash,
    build_fixture_database,
    load_default_capability_registry,
    patch,
    replace,
    tempfile,
    witnesses,
)


class ActivatedTransformRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'activated-transform.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/activated-self-transform-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Activated transform',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    session=witnesses.BoundEffectProgramRuntimeTests.session

    def add(self,engine,name,**kwargs):
        card=witnesses.BoundEffectProgramRuntimeTests.add(self,engine,name,**kwargs)
        record=self.db.by_oracle_id(card.oracle_id)
        if record.faces and card.zone=='battlefield':card.active_face=str(record.faces[0]['name'])
        return card

    def test_generic_transformed_return_uses_owner_and_cannot_fall_back_to_front(self):
        engine = self.session(326715).engine
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="hand", seat="B")
        other = self.add(engine, "Generic Bound Body", zone="hand", seat="B")
        for target in (card, other):
            engine.move_card(target.object_id, "exile", log=False)
        before = authoritative_state_hash(engine.state)
        engine.apply_effect({"op": "return_transformed", "card": other.ref}, actor="A")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        previous = card.logical_object_id
        engine.apply_effect({"op": "return_transformed", "card": card.ref}, actor="A")
        self.assertEqual(("battlefield", "Bala Ged Sanctuary", "B", "B"),
                         (card.zone, card.active_face, card.owner, card.controller))
        self.assertNotEqual(previous, card.logical_object_id)
        self.assertEqual("exile", other.zone)

    def test_linked_transformed_return_uses_actor_and_only_the_exiled_incarnation(self):
        from quorune.linked_exile_return import return_linked_exiled_objects
        from quorune.linked_exile_return_model import LinkedExileReturnSpec
        from quorune.model import StackItem

        engine = self.session(326716).engine
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="hand", seat="B")
        engine.move_card(card.object_id, "exile", log=False)
        item = StackItem("linked-712", "linked-spell", "spell", "A", "Linked return")
        engine.state.stack.append(item)
        spec = LinkedExileReturnSpec(transformed=True, schema_version=4, controller="actor")
        effect = {
            "op": "return_linked_exiled_objects", "spec": spec.to_dict(),
            "objects": [{"object_id": card.object_id, "ref": card.ref,
                         "logical_object_id": card.logical_object_id}],
            "_runtime_source": {"stack_ref": item.ref, "object_id": None,
                                "logical_object_id": None, "card_ref": None},
        }
        def resolve():
            return return_linked_exiled_objects(engine, effect, actor="A",
                                                operation=effect["op"], reason="Linked return")

        self.assertEqual([card.ref], resolve())
        self.assertEqual(("battlefield", "Bala Ged Sanctuary", "B", "A"),
                         (card.zone, card.active_face, card.owner, card.controller))
        engine.move_card(card.object_id, "exile", log=False)
        before = authoritative_state_hash(engine.state)
        self.assertEqual([], resolve())
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_nonmodal_default_return_forgets_previous_battlefield_orientation(self):
        engine = self.session(326717).engine
        card = self.add(engine, "Thraben Gargoyle // Stonewing Antagonizer", seat="C")
        card.active_face = "Stonewing Antagonizer"
        engine.move_card(card.object_id, "graveyard", log=False)
        previous = card.logical_object_id
        engine.move_card(card.object_id, "battlefield", putting_player="B", controller="B", log=False)
        self.assertEqual(("battlefield", "Thraben Gargoyle", "B", "C"),
                         (card.zone, card.active_face, card.controller, card.owner))
        self.assertNotEqual(previous, card.logical_object_id)

        card.active_face = "Stonewing Antagonizer"
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.assertIs(card, engine.move_card(card.object_id, "battlefield", controller="A",
                                                 putting_player="A", tapped=True, semantic_events=True))
            events.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_sorcery_front_stays_exiled_until_explicit_back_entry(self):
        from quorune.linked_exile_return import transformed_return_face
        from quorune.zone_transitions import ZoneTransitionOwner

        engine = self.session(326711).engine
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="exile", seat="B")
        before = authoritative_state_hash(engine.state)
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        owner = ZoneTransitionOwner(engine)
        changes = [(card.object_id, "battlefield")]
        self.assertEqual([], owner.move_cards_simultaneously(changes, reason="Front"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        back = transformed_return_face(self.db.by_oracle_id(card.oracle_id))
        self.assertEqual("Bala Ged Sanctuary", back)
        moved = owner.move_cards_simultaneously(changes, reason="Back", entry_faces={card.object_id: back},
                                               destination_controllers={card.object_id: "A"})
        self.assertEqual([card], moved)
        self.assertEqual(("battlefield", "A", "B", back), (card.zone, card.controller, card.owner, card.active_face))

    def test_stack_sorcery_face_goes_to_owner_graveyard(self):
        from quorune.model import StackItem

        engine = self.session(326712).engine
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", seat="B", zone="hand")
        engine.state.players["B"].zones["hand"].remove(card.object_id)
        card.zone, card.controller, card.active_face = "stack", "A", "Bala Ged Recovery"
        spell = StackItem("stack-712", "spell-712", "spell", "A", card.active_face,
                          card_object_id=card.object_id, chosen_face=card.active_face)
        engine.state.stack.append(spell)
        identity = card.logical_object_id
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        self.assertEqual("graveyard", card.zone)
        self.assertNotEqual(identity, card.logical_object_id)
        self.assertNotIn(spell, engine.state.stack)
        self.assertIn(card.object_id, engine.state.players["B"].zones["graveyard"])
        self.assertNotIn(card.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertIsNone(card.active_face)

    def test_refused_spell_front_has_no_event_and_rejects_invalid_inputs(self):
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        engine = self.session(326718).engine
        engine.state.battlefield_entry_player_version = 2
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="hand", seat="B")
        oid = card.object_id
        original = engine.card_record
        record = original(card)
        front, back = record.faces
        owner = ZoneTransitionOwner(engine)
        before = authoritative_state_hash(engine.state)
        for kind in ("Instant", "Sorcery"):
            def read(value):
                result = original(value)
                if result is not None and result.oracle_id == record.oracle_id:
                    return replace(result, faces=(dict(front, type_line=kind), back))
                return result

            with self.subTest(kind=kind), patch.object(engine, "card_record", side_effect=read):
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
                    self.assertIs(card, owner.move_card(oid, "battlefield", controller="C", putting_player="A",
                                                        semantic_events=True, tapped=True))
                    self.assertEqual([], owner.move_cards_simultaneously(
                        [(oid, "battlefield")], reason="Attempt", putting_players={oid: "A"}))
                    events.assert_not_called()
                for values in ({"controller": "absent"}, {"replacement_selections": ("stale",)}):
                    with self.assertRaises(GameRuleError):
                        owner.move_card(oid, "battlefield", putting_player="A", **values)
                with self.assertRaises(GameRuleError):
                    owner.move_cards_simultaneously([(oid, "battlefield")], reason="Attempt",
                                                    putting_players={oid: "absent"})
                self.assertEqual(before, authoritative_state_hash(engine.state))
                self.assertIn(oid, engine.state.players["B"].zones["hand"])

    def test_stack_redirect_obeys_graveyard_replacement_and_replays_after_rollback(self):
        from quorune.model import StackItem
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect, SetField
        from quorune.semantic_runtime import zone_replacements

        engine = self.session(326719).engine
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="hand", seat="B")
        oid = card.object_id
        engine.state.players["B"].zones["hand"].remove(oid)
        card.zone, card.controller, card.active_face = "stack", "A", "Bala Ged Recovery"
        engine.state.stack.append(StackItem("redirect-712", "spell-712", "spell", "A", card.active_face,
                                            card_object_id=oid, chosen_face=card.active_face))
        redirect = ReplacementEffect(
            effect_id="test:712-redirect", source_id="test:exile-instead",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"object_ref": {"eq": card.ref}, "origin": {"eq": "stack"},
                        "destination": {"eq": "graveyard"}},
            operations=(SetField("destination", "exile"),),
        )
        collect = zone_replacements.collect_zone_change_replacement_effects

        def effects(host, **kwargs):
            return (*collect(host, **kwargs), redirect)

        first_identity, first_counter = card.logical_object_id, card.zone_change_counter

        def attempt():
            moved = engine.move_card(oid, "battlefield", controller="C", putting_player="A",
                                     semantic_events=True)
            self.assertEqual(("exile", "B", None), (moved.zone, moved.owner, moved.active_face))
            self.assertFalse(engine.state.stack)
            self.assertEqual(first_counter + 1, moved.zone_change_counter)
            self.assertNotEqual(first_identity, moved.logical_object_id)
            for seat, player in engine.state.players.items():
                self.assertEqual(int(seat == "B"), player.zones["exile"].count(oid))
            for player in engine.state.players.values():
                self.assertNotIn(oid, player.zones["battlefield"])
                self.assertNotIn(oid, player.zones["graveyard"])
            return authoritative_state_hash(engine.state)

        before = authoritative_state_hash(engine.state)
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", effects):
            with self.assertRaisesRegex(RuntimeError, "post-move fault"), engine.transaction():
                after = attempt()
                raise RuntimeError("post-move fault")
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertEqual("stack", engine.state.cards[oid].zone)
            self.assertEqual(after, attempt())

    def test_failed_entry_still_validates_putting_player(self):
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        engine = self.session(326713).engine
        engine.state.battlefield_entry_player_version = 2
        card = self.add(engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="exile")
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            ZoneTransitionOwner(engine).move_card(card.object_id, "battlefield", putting_player="absent")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_mixed_batch_preserves_stack_back_and_filters_nonentries(self):
        from quorune.model import StackItem
        from quorune.zone_transitions import ZoneTransitionOwner

        engine = self.session(326714).engine
        engine.state.battlefield_entry_player_version = 2
        name = "Bala Ged Recovery // Bala Ged Sanctuary"
        blocked = self.add(engine, name, seat="B", zone="exile")
        spell = self.add(engine, name, seat="B", zone="hand", ref="stack-recovery")
        back = self.add(engine, "Thraben Gargoyle // Stonewing Antagonizer", seat="B", zone="hand")
        ordinary = self.add(engine, "Generic Bound Plains", seat="B", zone="hand")
        for card, face in ((spell, "Bala Ged Recovery"), (back, "Stonewing Antagonizer")):
            engine.state.players["B"].zones["hand"].remove(card.object_id)
            card.zone, card.controller, card.active_face = "stack", "A", face
            engine.state.stack.append(StackItem("s-" + card.object_id, "r-" + card.object_id,
                "spell", "A", face, card_object_id=card.object_id, chosen_face=face))
        identity = blocked.logical_object_id
        changes = [(card.object_id, "battlefield") for card in (blocked, spell, back, ordinary)]
        moved = ZoneTransitionOwner(engine).move_cards_simultaneously(
            changes, reason="Mixed entry", putting_players={oid: "A" for oid, _ in changes},
            destination_controllers={ordinary.object_id: "B"}, tapped=True)
        self.assertEqual([spell, back, ordinary], moved)
        self.assertEqual(("exile", identity), (blocked.zone, blocked.logical_object_id))
        self.assertIn(spell.object_id, engine.state.players["B"].zones["graveyard"])
        self.assertFalse(spell.tapped)
        self.assertEqual(("battlefield", "A", "Stonewing Antagonizer"),
                         (back.zone, back.controller, back.active_face))
        self.assertEqual(("battlefield", "B", True), (ordinary.zone, ordinary.controller, ordinary.tapped))
        self.assertFalse(engine.state.stack)
