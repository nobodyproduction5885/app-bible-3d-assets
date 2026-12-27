"""Offline regression: Blender selection must not enumerate stale view-layer entries."""
import unittest
from types import SimpleNamespace
from worker.run_asset import select_export_objects
from bible3d.io import Error


class GeneratedObject:
    def __init__(self, name):
        self.name=name
        self.calls=[]
    def select_set(self, value, *, view_layer=None):
        self.calls.append((value,view_layer))


class RefuseStaleIteration:
    """Simulate a Blender 5.2.2 view-layer iterator containing stale None."""
    def __init__(self):
        self.active=None
    def __iter__(self):
        raise AssertionError("Must not enumerate stale view-layer objects")


class Layer:
    def __init__(self):
        self.objects=RefuseStaleIteration()
        self.update_count=0
    def update(self):
        self.update_count+=1


class WorkerSelectionTests(unittest.TestCase):
    def test_selects_only_newly_constructed_objects_without_stale_iteration(self):
        layer=Layer()
        a,b=GeneratedObject('one'),GeneratedObject('two')
        select_export_objects(layer,[a,b])
        self.assertEqual(layer.update_count,1)
        self.assertEqual(a.calls,[(True,layer)])
        self.assertEqual(b.calls,[(True,layer)])
        self.assertIs(layer.objects.active,a)

    def test_empty_list_fails_before_layer_mutation(self):
        layer=Layer()
        with self.assertRaisesRegex(Error,"empty or incomplete"):
            select_export_objects(layer,[])
        self.assertEqual(layer.update_count,0)
        self.assertIsNone(layer.objects.active)

    def test_missing_source_object_fails_before_selection(self):
        layer=Layer()
        a=GeneratedObject('one')
        with self.assertRaisesRegex(Error,"empty or incomplete"):
            select_export_objects(layer,[a,None])
        self.assertEqual(layer.update_count,0)
        self.assertEqual(a.calls,[])


if __name__=="__main__":
    unittest.main()
