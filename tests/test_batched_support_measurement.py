from __future__ import annotations
import native_database_fixture as native_fixture
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import gzip
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.rules.capabilities import load_default_capability_registry, CapabilityRegistry
from scripts.batched_support_measurement import PROBE_ID
from scripts.work_selection_cohort_measurements import _measurement
from native_database_fixture import native_database_teardown


class BatchedSupportMeasurementTests(unittest.TestCase):
    def test_current_delivery_identity_is_distinct_and_keeps_the_landed_policy(self):
        from scripts.harvest_outcome_history import validated_semantic_transition_declaration
        from quorune.work_selection_bundles import validate_bundle_policy
        from quorune.oracle_ir import ORACLE_COMPILER_VERSION
        policy=json.loads((ROOT/'platform/rules-subsystems.json').read_text(encoding='utf-8'))['work_selection']
        declaration=validated_semantic_transition_declaration(policy['semantic_transition_declaration'])
        self.assertEqual(ORACLE_COMPILER_VERSION,declaration['compiler_version'])
        self.assertEqual(500,policy['coverage_family']['minimum_pr_complete_card_gain'])
        bundles,_weights=validate_bundle_policy(policy['coverage_family'])
        by_id={row['bundle_id']:row for row in bundles}
        self.assertIn('bundle:batched-card-support',by_id)
        versioned=[row for key,row in by_id.items() if key.startswith('bundle:batched-card-support-v')]
        self.assertTrue(versioned)
        self.assertTrue(all(row['measurement_probe_id']==PROBE_ID for row in versioned))
        if declaration['bundle_id'] is None:
            self.assertEqual([],declaration['candidate_ids'])
            self.assertEqual([],declaration['family_ids'])
            self.assertEqual([],declaration['capability_ids'])
            self.assertIsNone(declaration['expected_complete_card_gain'])
            self.assertGreaterEqual(len(declaration['non_harvest_reason'].strip()),20)
        elif declaration["bundle_id"] in by_id:
            delivery = by_id[declaration["bundle_id"]]
            if delivery["measurement_probe_id"] == PROBE_ID:
                self.assertEqual("generated_probe", delivery["measurement_status"])
                self.assertEqual(declaration["family_ids"], list(delivery["member_family_ids"]))
                self.assertEqual(
                    ["capability:" + cap for cap in declaration["capability_ids"]],
                    list(delivery["canonical_owner_ids"]),
                )
                self.assertEqual([delivery["bundle_id"]], declaration["candidate_ids"])
                self.assertNotIn("expected_complete_card_gain", declaration)
                self.assertIn("measurement_id", declaration)
            if "measurement_id" in declaration:
                self.assertEqual(
                    "measurement:" + declaration["bundle_id"].split(":", 1)[1], declaration["measurement_id"],
                )
            if declaration["bundle_id"].startswith("bundle:batched-card-support-v"):
                self.assertEqual(PROBE_ID, by_id[declaration["bundle_id"]]["measurement_probe_id"])
        else:
            # A completed legacy delivery can be identified by its sealed outcome.
            # Pending and scheduled deliveries still need a registered candidate.
            self.assertNotIn("measurement_id", declaration)
            history = json.loads((ROOT / "coverage/harvest-outcome-history.json").read_bytes())
            outcome, = (
                row for row in history["entries"]
                if (row.get("transition_id"), row["bundle_id"]) == (declaration["transition_id"], declaration["bundle_id"])
            )
            for key in ("candidate_ids", "family_ids", "capability_ids"):
                self.assertEqual(declaration[key], outcome[key])
            # Completed receipts report actual gains, including smaller deliveries.
            base, head = outcome["base_receipt"], outcome["head_receipt"]
            self.assertEqual(declaration["compiler_version"], head["compiler_version"])
            self.assertEqual(head["trusted_programs"] - base["trusted_programs"],
                             outcome["actual_complete_card_gain"])
            self.assertEqual(head["capability_closed_programs"] - base["capability_closed_programs"],
                             outcome["actual_capability_closed_card_gain"])
    setUpClass = native_fixture.native_database_setup(
        filename='cards.sqlite3',
        sources=('fading-cards.json', 'vanishing-cards.json', 'umbra-armor-cards.json'),
    )

    tearDownClass = native_database_teardown()

    def fixture(self):
        records={record.oracle_id:record for record in (self.db.lookup(name) for name in ('Skyshroud Ridgeback','Calciderm','Hyena Umbra'))}
        rows=[{'oracle_id':ident,'card_program_trust_basis':'unresolved','abilities':[]} for ident in records]
        base={'card_data_snapshot':{'pinned_fixture':'same'},'cards':rows}
        current={'card_data_snapshot':base['card_data_snapshot'],'cards':[{**row,'card_program_trust_basis':'capability_closed'} for row in rows],
                 'capability_registry_fingerprint':self.registry.fingerprint,'capability_evidence_fingerprint':self.registry.evidence_fingerprint,
                 'limited':False,'commander_legal_only':True}
        return base,current,records

    def run_probe(self,base,current,records):
        path=Path(self.temporary.name)/'frontier.json.gz'
        path.write_bytes(gzip.compress(json.dumps(current).encode(),mtime=0))
        with patch('scripts.batched_support_measurement.FRONTIER',path):
            return _measurement(frontier=base,bundle={'bundle_id':'bundle:batch','measurement_probe_id':PROBE_ID},
                cards_by_oracle_id=records,coverage={'minimum_complete_card_gain':2,'minimum_exact_ability_gain':999,'minimum_material_residual_reduction':999},
                cohort_fingerprint='typed-fixture',database=self.db)

    def test_versioned_delivery_probe_rebinds_real_distinct_whole_cards(self):
        base,current,records=self.fixture()
        current['cards'].append(deepcopy(current['cards'][0]))
        measured=self.run_probe(base,current,records)
        self.assertEqual(3,measured['complete_card_gain'])
        self.assertEqual(3,measured['affected_commander_cards'])
        self.assertEqual('bounded_executable',measured['decision'])
        self.assertFalse(measured['grants_gameplay_trust'])
        base['cards'][0]['card_program_trust_basis']='capability_closed'
        self.assertEqual(2,self.run_probe(base,current,records)['complete_card_gain'])

    def test_stale_snapshot_and_untrusted_candidate_never_become_a_positive_hand_count(self):
        base,current,records=self.fixture()
        stale=deepcopy(current);stale['card_data_snapshot']={'pinned_fixture':'different'}
        with self.assertRaises(ValueError):self.run_probe(base,stale,records)
        stale=deepcopy(current);stale['capability_registry_fingerprint']='unrelated'
        with self.assertRaises(ValueError):self.run_probe(base,stale,records)
        cap=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for row in cap['capabilities']:
            if row['id']=='permanent.destroy.umbra_armor':row.update(status='blocked',blockers=['independent owner unavailable'])
        blocked=CapabilityRegistry(cap)
        current['capability_registry_fingerprint']=blocked.fingerprint
        current['capability_evidence_fingerprint']=blocked.evidence_fingerprint
        with patch('scripts.batched_support_measurement.load_default_capability_registry',return_value=blocked):
            measured=self.run_probe(base,current,records)
            self.assertEqual(0,measured['complete_card_gain'])
            self.assertEqual('retired_below_harvest_floor',measured['decision'])
