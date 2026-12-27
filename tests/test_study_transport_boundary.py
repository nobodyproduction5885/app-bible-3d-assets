"""Read-only candidate export regression, not an implemented Reader adapter."""
from pathlib import Path
import tempfile
import unittest
import zipfile
from bible3d.fixture import create
from bible3d.build import ROOT, pack
from bible3d.io import Error, load


class StudyBoundaryTests(unittest.TestCase):
    def test_bronze_altar_locator_is_not_exact_scripture(self):
        recipe = load(ROOT / 'recipes/bronze-altar.json')
        self.assertEqual(recipe['interpretation']['status'], 'unreviewed_reconstruction')
        self.assertEqual(len(recipe['source_references']), 1)
        source = recipe['source_references'][0]
        self.assertEqual(source['kind'], 'scripture_locator')
        self.assertEqual(source['status'], 'unverified_locator')
        self.assertIsNone(source['edition'])
        self.assertEqual(source['locator'], 'Exodus 27:1–8')

    def test_synthetic_review_pack_has_no_readable_scripts_or_study_authority(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            create(root / 'run')
            result = pack(root / 'run', root / 'review.zip', profile='review')
            self.assertEqual(result['profile'], 'review')
            with zipfile.ZipFile(root / 'review.zip') as archive:
                names = set(archive.namelist())
                self.assertEqual(names, {'pack.json', 'exports/model.glb', 'exports/parts.json'})
                import json
                manifest = json.loads(archive.read('pack.json'))
            self.assertIs(manifest['scripture_quote_authority'], False)
            self.assertEqual(manifest['study_adapter_status'], 'PROPOSED_DATA_CONTRACT_NOT_IMPLEMENTED_IN_READER')
            self.assertEqual(manifest['status'], 'SYNTHETIC_REVIEW_FIXTURE')
            self.assertIsNone(manifest['review'])

    def test_synthetic_fixture_cannot_export_study_pack(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            create(root / 'run')
            with self.assertRaises(Error):
                pack(root / 'run', root / 'study.zip', profile='study')
            self.assertFalse((root / 'study.zip').exists())


if __name__ == '__main__':
    unittest.main()
