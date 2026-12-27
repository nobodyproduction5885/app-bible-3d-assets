"""Revision grouping contract tests: all comparison outputs mocked/inert."""
from __future__ import annotations
from pathlib import Path
from unittest.mock import patch
import unittest
from bible3d.io import Error
from bible3d.revisions import summarize_revisions


def card(i, asset='bronze-altar', hypothesis='altar-hypothesis-a', mode='build', parent=None):
    return {'index':i,'asset_id':asset,'hypothesis_id':hypothesis,'build_id':'run-'+str(i).zfill(32),
            'mode':mode,'classification':'SYNTHETIC_FIXTURE_ONLY' if mode=='fixture' else 'VALIDATED_SAVED_BUILD',
            'model_sha256':chr(97+i)*64,'review_url':f'runs/{i}/','preview_url':f'runs/{i}/renders/perspective.png',
            'parent_build_id':parent}


def comparison(cards):
    return {'schema':'bible3d.comparison/1','left':cards[0]['build_id'],'right':cards[1]['build_id'],
            'same_asset':True,'same_recipe':False,'same_model_bytes':False,
            'added_parts':['altar.extra'],'removed_parts':[],
            'geometry_changed':['altar.body'], 'geometry_unchanged':['altar.horn'],
            'visual_comparison':'NOT_RUN'}


class RevisionBrowserTests(unittest.TestCase):
    def test_empty_is_truthful_and_no_writes(self):
        r=summarize_revisions([],[])
        self.assertEqual((r['real_runs'],r['comparisons'],r['groups']),(0,0,[]))
        self.assertFalse(r['writes_performed'])

    def test_fixture_only_excluded_not_a_library_revision(self):
        with patch('bible3d.revisions.compare') as cmp:
            r=summarize_revisions([card(0,mode='fixture')],[Path('/fake')])
        self.assertEqual(r['groups'],[])
        self.assertEqual(r['fixture_comparison'],'DISALLOWED')
        cmp.assert_not_called()

    def test_single_real_is_browsable_not_a_compare_pass(self):
        with patch('bible3d.revisions.compare') as cmp:
            r=summarize_revisions([card(0)],[Path('/fake')])
        self.assertEqual(len(r['groups']),1)
        self.assertEqual(r['comparisons'],0)
        self.assertEqual(r['groups'][0]['runs'][0]['review_url'],'runs/0/')
        cmp.assert_not_called()

    def test_adjacent_selected_same_hypothesis_uses_existing_comparator(self):
        cards=[card(0),card(1,parent=card(0)['build_id'])]
        with patch('bible3d.revisions.compare',return_value=comparison(cards)) as cmp:
            r=summarize_revisions(cards,[Path('/one'),Path('/two')])
        cmp.assert_called_once_with(Path('/one'),Path('/two'))
        item=r['groups'][0]['comparisons'][0]
        self.assertEqual(r['comparisons'],1)
        self.assertEqual(item['recorded_parent_relationship'],'RIGHT_RECORDS_LEFT_AS_PARENT')
        self.assertEqual(item['geometry_changed'],['altar.body'])
        self.assertEqual(item['visual_comparison'],'NOT_RUN')
        self.assertNotIn('/one',str(r))
        self.assertNotIn('/two',str(r))

    def test_selection_order_is_not_automatically_chronology(self):
        cards=[card(0,parent=card(1)['build_id']),card(1)]
        with patch('bible3d.revisions.compare',return_value=comparison(cards)):
            r=summarize_revisions(cards,[Path('/one'),Path('/two')])
        self.assertEqual(r['order'],'EXPLICIT_SELECTION_ORDER_NOT_CHRONOLOGY')
        self.assertEqual(r['groups'][0]['comparisons'][0]['recorded_parent_relationship'],'LEFT_RECORDS_RIGHT_AS_PARENT')

    def test_distinct_hypotheses_have_no_implicit_comparison(self):
        cards=[card(0),card(1,hypothesis='alternative-b')]
        with patch('bible3d.revisions.compare') as cmp:
            r=summarize_revisions(cards,[Path('/one'),Path('/two')])
        self.assertEqual(len(r['groups']),2)
        self.assertEqual(r['comparisons'],0)
        cmp.assert_not_called()

    def test_distinct_assets_not_compared(self):
        cards=[card(0),card(1,asset='vessel')]
        with patch('bible3d.revisions.compare') as cmp:
            r=summarize_revisions(cards,[Path('/one'),Path('/two')])
        self.assertEqual(r['comparisons'],0)
        cmp.assert_not_called()

    def test_mixed_fixture_not_compared(self):
        cards=[card(0,mode='fixture'),card(1)]
        with patch('bible3d.revisions.compare') as cmp:
            r=summarize_revisions(cards,[Path('/one'),Path('/two')])
        self.assertEqual(r['real_runs'],1)
        self.assertEqual(r['comparisons'],0)
        cmp.assert_not_called()

    def test_injected_external_review_url_rejected(self):
        row=card(0);row['review_url']='https://other.invalid/exfil'
        with self.assertRaises(Error):summarize_revisions([row],[Path('/one')])

    def test_duplicate_build_id_rejected(self):
        cards=[card(0),card(1)]
        cards[1]['build_id']=cards[0]['build_id']
        with self.assertRaises(Error):summarize_revisions(cards,[Path('/one'),Path('/two')])

    def test_fake_promoted_fixture_refused(self):
        record=card(0,mode='fixture');record['classification']='VALIDATED_SAVED_BUILD'
        with self.assertRaises(Error):summarize_revisions([record],[Path('/one')])

    def test_corrupt_input_lengths_or_bounds_rejected(self):
        for cards,paths in [([card(0)],[]),([card(0)]*9,[Path('/fake')]*9)]:
            with self.subTest(count=len(cards)),self.assertRaises(Error):summarize_revisions(cards,paths)

    def test_mismatched_comparison_id_fail_closed(self):
        cards=[card(0),card(1)]
        wrong=comparison(cards);wrong['left']='another-build'
        with patch('bible3d.revisions.compare',return_value=wrong),self.assertRaises(Error):
            summarize_revisions(cards,[Path('/one'),Path('/two')])

    def test_incompatible_comparison_flag_refused(self):
        cards=[card(0),card(1)]
        wrong=comparison(cards);wrong['same_asset']=False
        with patch('bible3d.revisions.compare',return_value=wrong),self.assertRaises(Error):
            summarize_revisions(cards,[Path('/one'),Path('/two')])

    def test_contradictory_part_diff_rejected(self):
        cards=[card(0),card(1)]
        wrong=comparison(cards);wrong['geometry_unchanged']=['altar.body']
        with patch('bible3d.revisions.compare',return_value=wrong),self.assertRaises(Error):
            summarize_revisions(cards,[Path('/one'),Path('/two')])

    def test_no_file_source_code_or_studio_keys_returned(self):
        cards=[card(0)]
        r=summarize_revisions(cards,[Path('/private/one')])
        self.assertNotIn('/private/one',str(r))
        self.assertEqual(r['studio_transport'],'EXCLUDED_NOT_IMPORTED')
        self.assertNotIn('source_text',str(r))


if __name__=='__main__':unittest.main()
