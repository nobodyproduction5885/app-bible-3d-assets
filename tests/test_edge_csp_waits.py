"""Offline regression: the reviewer acceptance script must respect strict CSP."""
import ast
import inspect
import unittest
from scripts import qualify_review


class CSPWaitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls=[
            node.func.attr
            for node in ast.walk(ast.parse(inspect.getsource(qualify_review)))
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
        ]

    def test_no_page_javascript_polling(self):
        self.assertNotIn("wait_for_function",self.calls)

    def test_status_uses_web_first_locator_assertions(self):
        self.assertGreaterEqual(self.calls.count("to_contain_text"),3)

    def test_loading_uses_locators_not_arbitrary_evaluation(self):
        self.assertGreaterEqual(self.calls.count("wait_for"),2)


if __name__=="__main__":
    unittest.main()
