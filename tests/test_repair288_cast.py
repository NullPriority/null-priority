from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock


class CastTests(TestCase):
    def test_repair288_cast_CastTests_station(self):
        from test_station_symbols import TEXT, source_record, compile_oracle_card, StationSymbolsHandler
        from quorune.rules.capabilities import load_default_capability_registry
        registry = load_default_capability_registry()
        for minimum, expected in ((2, (3, None)), (12, (None, 3)), (7, None)):
            ir = compile_oracle_card(source_record(TEXT.replace("at 12+", f"at {minimum}+")),
                                     capability_registry=registry)
            parents = [node for node in ir.faces[0].nodes if node.template_id == "station-symbol-scopes-v1"]
            if expected is None:
                self.assertFalse(parents)
                continue
            parent, = parents
            spec = StationSymbolsHandler().validate(parent.handlers[0])
            self.assertEqual(expected, tuple(s.power for s in spec.symbols))

    def test_prototype(self):
        from quorune.carddb_characteristics import copiable_card_characteristics
        from quorune.rules.prototype import PROTOTYPE_COPY_FIELD, CopiablePrototype, PrototypeSpec, is_prototyped
        snapshot = CopiablePrototype(PrototypeSpec("{2}{R}", 3, 2), True).to_dict()
        for zone in ("stack", "battlefield"):
            card = NS(zone=zone, face_down=False, annotations={"token_characteristics": {PROTOTYPE_COPY_FIELD: snapshot}})
            self.assertTrue(is_prototyped(card))
            values = copiable_card_characteristics(card, None, {}, host=NS())
            self.assertEqual(snapshot, values[PROTOTYPE_COPY_FIELD])
            card.annotations["copy_overrides"] = {"power": "3", "toughness": "2"}
            self.assertFalse(is_prototyped(card))
            self.assertNotIn(PROTOTYPE_COPY_FIELD, copiable_card_characteristics(card, None, {}, host=NS()))

    def test_omen(self):
        from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin
        from quorune.cast_cost_modifiers import PermanentSpellQualification
        from quorune.cast_face_offers import CURRENT_CAST_FACE_OFFERS_VERSION
        from quorune.model import CardInstance
        host = NS(card_db=Mock(), state=NS())
        record = NS(layout="adventure", name="First // Second", oracle_id="model:omen",
                    faces=({"name":"First","type_line":"Creature — Dragon"},
                           {"name":"Second","type_line":"Instant — Omen"}))
        host.card_db.lookup.return_value = host.card_db.by_oracle_id.return_value = record
        resolve = SemanticChoiceCoordinationMixin._semantic_choice_canonical_names
        for version in (None, CURRENT_CAST_FACE_OFFERS_VERSION):
            host.state.cast_face_offers_version = version
            self.assertEqual({"second":"Second"}, resolve(host, {"card_name":"Second"}))
            self.assertEqual({}, resolve(host, {"card_name":record.name}))
        for zone in ("hand", "stack", "battlefield"):
            card = CardInstance(object_id="one", ref="one", oracle_id=record.oracle_id,
                                printed_name=record.name, owner="A", controller="A", zone=zone)
            self.assertTrue(PermanentSpellQualification.OMEN.matches(host, card))
            card.annotations["copy_overrides"] = {"name":"Other"}
            self.assertFalse(PermanentSpellQualification.OMEN.matches(host, card))

    def test_kindred(self):
        from quorune.cast_timing import cast_timing_is_legal
        from quorune.carddb import _oracle_type_line
        from quorune.entry_designations import ResolvingNameRestriction
        state = NS(active_player="B", config=NS(strict_timing=True))
        line = _oracle_type_line("Tribal Instant — Shapeshifter")
        self.assertTrue(cast_timing_is_legal(state, "A", line))
        self.assertFalse(cast_timing_is_legal(state, "A", "Kindred — Shapeshifter"))
        db = Mock()
        db.lookup.return_value = NS(layout="normal", name="Nameless Inversion", type_line=line, faces=())
        rule = ResolvingNameRestriction.from_effect(dict(op="choose_card_name", required_types=["kindred"]))
        self.assertEqual("Nameless Inversion", rule.resolve(db, "Nameless Inversion"))
        db.lookup.return_value.type_line = "Tribal Instant — Shapeshifter"
        with self.assertRaises(ValueError):
            rule.resolve(db, "Nameless Inversion")

    def test_adventure(self):
        from common import load_assets
        from test_cleanup_step_rules import CleanupStepRuleTests
        from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
        fixture = CleanupStepRuleTests()
        fixture.db, fixture.mishra, fixture.zimone = load_assets()
        self.addCleanup(fixture.db.close)
        record = fixture.db.lookup("Beanstalk Giant", fuzzy=False)
        self.assertEqual("adventure", record.layout)
        for count in (1, 2):
            session = fixture.make_session(71620 + count)
            engine = session.engine
            player = engine.state.players["A"]
            player.max_hand_size = len(player.zones["hand"])
            ids = list(player.zones["library"][-count:])
            for oid in ids:
                card = engine.state.cards[oid]
                card.oracle_id, card.printed_name = record.oracle_id, record.name
                card.initial_identity = None
            self.assertEqual(count, len(engine.draw("A", count, private=True)))
            self.assertEqual(set(ids), set(player.zones["hand"]) & set(ids))
            fixture.enter_cleanup(session)
            self.assertEqual(["pilot:A"], session.pending_principals())
            self.assertEqual(count, engine.state.pending_decision.payload_by_actor["A"]["count"])
            chosen = [engine.state.cards[oid].ref for oid in ids]
            before = authoritative_state_hash(engine.state)
            self.assertFalse(session.act("pilot:A", {"a":"discard","cards":[chosen[0]] * (count + 1)}).ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            session.initial_checkpoint = checkpoint_envelope(engine.state)
            result = session.act("pilot:A", {"a":"discard","cards":chosen})
            self.assertTrue(result.ok, result.summary)
            self.assertTrue(all(engine.state.cards[oid].zone == "graveyard" for oid in ids))
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "adventure"
                session.save(path)
                replay = replay_record(path, fixture.db, verify=True)
                self.assertTrue(replay["ok"], replay)
