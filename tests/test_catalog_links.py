"""Exact candidate links are evidence references, not catalog approval."""
from __future__ import annotations
import copy
import unittest
from unittest.mock import patch
from bible3d.catalog_links import selected_candidate_links
from bible3d.io import Error

RECIPE = '4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf'


def card(n=0, *, mode='build', asset='bronze-altar', hypothesis='altar-hypothesis-a', recipe=RECIPE):
    return {'index':n,'asset_id':asset,'hypothesis_id':hypothesis,
            'recipe_sha256':recipe, 'model_sha256':'a'*64,
            'build_id':'run-'+format(n,'032x'), 'mode':mode,
            'classification':'SYNTHETIC_FIXTURE_ONLY' if mode=='fixture' else 'VALIDATED_SAVED_BUILD',
            'review_url':f'runs/{n}/'}

class CandidateLinksTests(unittest.TestCase):
    def test_empty_is_read_only(self):
        r=selected_candidate_links([])
        self.assertEqual(r['linked_planning_records'],0)
        self.assertEqual(r['links'],[])
        self.assertFalse(r['writes_performed'])
    def test_single_real_exact_altar_unreviewed_and_backlog(self):
        r=selected_candidate_links([card()])
        self.assertEqual(r['linked_planning_records'],1)
        link=r['links'][0]
        self.assertEqual(link['catalog_id'],'B3D-TAB-001')
        self.assertEqual(link['catalog_status'],'Backlog')
        self.assertEqual(link['disposition'],'CANDIDATE_UNREVIEWED')
        self.assertEqual(link['selected_runs'][0]['review_url'],'runs/0/')
        self.assertEqual(link['editorial_review'],'NOT_ESTABLISHED')
        self.assertEqual(link['rights_review'],'NOT_ESTABLISHED')
        self.assertEqual(link['publication'],'NOT_PERFORMED')
        self.assertTrue(r['planning_statuses_unchanged'])
    def test_nonmatching_recipe_unlinked(self):
        self.assertEqual(selected_candidate_links([card(recipe='0'*64)])['links'],[])
    def test_nonmatching_hypothesis_unlinked(self):
        self.assertEqual(selected_candidate_links([card(hypothesis='alternative-b')])['links'],[])
    def test_nonmatching_asset_unlinked(self):
        self.assertEqual(selected_candidate_links([card(asset='vessel')])['links'],[])
    def test_fixture_same_metadata_excluded(self):
        self.assertEqual(selected_candidate_links([card(mode='fixture')])['links'],[])
    def test_fixture_then_real_preserves_exact_selected_index(self):
        r=selected_candidate_links([card(0,mode='fixture'),card(1)])
        self.assertEqual(r['links'][0]['selected_runs'][0]['review_url'],'runs/1/')
    def test_two_exact_real_runs_one_whole_altar_binding(self):
        r=selected_candidate_links([card(0),card(1)])
        self.assertEqual(r['linked_planning_records'],1)
        self.assertEqual([v['index'] for v in r['links'][0]['selected_runs']],[0,1])
    def test_component_planning_records_not_promoted(self):
        r=selected_candidate_links([card()])
        self.assertEqual([p['catalog_id'] for p in r['links']],['B3D-TAB-001'])
    def test_bad_selected_index_rejected(self):
        value=card();value['index']=1
        with self.assertRaises(Error):selected_candidate_links([value])
    def test_bad_review_url_refused(self):
        value=card();value['review_url']='https://untrusted.invalid/'
        with self.assertRaises(Error):selected_candidate_links([value])
    def test_duplicate_build_identity_rejected(self):
        a,b=card(0),card(1);b['build_id']=a['build_id']
        with self.assertRaises(Error):selected_candidate_links([a,b])
    def test_forged_fixture_classification_rejected(self):
        a=card(mode='fixture');a['classification']='VALIDATED_SAVED_BUILD'
        with self.assertRaises(Error):selected_candidate_links([a])
    def test_real_promoted_approval_rejected(self):
        a=card();a['classification']='APPROVED'
        with self.assertRaises(Error):selected_candidate_links([a])
    def test_ambiguous_matching_binding_rejected(self):
        from bible3d import catalog_links
        baseline=catalog_links.catalog_snapshot()[0]
        original=catalog_links.candidate_bindings(baseline)
        first=copy.deepcopy(original['B3D-TAB-001'])
        second={**first,'catalog_id':'B3D-TAB-002'}
        with patch('bible3d.catalog_links.candidate_bindings',return_value={'B3D-TAB-001':first,'B3D-TAB-002':second}), self.assertRaises(Error):
            selected_candidate_links([card()])
    def test_overlimit_rejected(self):
        with self.assertRaises(Error):selected_candidate_links([card(i) for i in range(9)])
    def test_non_list_rejected(self):
        with self.assertRaises(Error):selected_candidate_links({'foo':1})
    def test_wrong_mode_rejected(self):
        with self.assertRaises(Error):selected_candidate_links([card(mode='source-patch')])
    def test_no_private_path_or_source_text(self):
        r=selected_candidate_links([card()])
        self.assertNotIn('C:\\Users',str(r))
        self.assertNotIn('research_locator_seed',str(r))
        self.assertNotIn('Bible-language',str(r))
    def test_missing_or_malformed_hash_rejected(self):
        for hashValue in (None,'notsha','A'*64):
            a=card();a['model_sha256']=hashValue
            with self.subTest(hashValue=hashValue),self.assertRaises(Error):selected_candidate_links([a])

if __name__=='__main__':unittest.main()
