import unittest
from unittest.mock import patch

from src.runtime import mock_plan


class MockPlanTests(unittest.TestCase):
    def test_resolver_order_and_required_dependency(self):
        plan = mock_plan.example_plan(["example.hello"])
        self.assertEqual(plan["status"], "plan_valid")
        self.assertEqual(plan["load_order"], ["example.core", "example.hello"])
        self.assertEqual(plan["plugins"][1]["requires"], ["example.core"])
        self.assertFalse(plan["runtime_allowed"])

    def test_missing_package_blocks_descriptor(self):
        plan = mock_plan.example_plan(["absent"])
        self.assertEqual(plan["status"], "plan_blocked")
        self.assertEqual(plan["plugins"], [])
        self.assertFalse(plan["runtime_allowed"])

    def test_configuration_copy(self):
        config = {"example.hello": {"greeting": "SBSE", "nested": {"a": 1}}}
        plan = mock_plan.example_plan(["example.hello"], config)
        config["example.hello"]["nested"]["a"] = 99
        self.assertEqual(plan["plugins"][1]["config"]["nested"]["a"], 1)
        self.assertEqual(plan["plugins"][0]["config"], {})

    def test_invalid_declared_configuration_blocks_mock_plan(self):
        plan = mock_plan.example_plan(["example.hello"], {"example.hello": {"notice_count": 100}})
        self.assertEqual(plan["status"], "plan_blocked")
        self.assertEqual(plan["plugins"], [])

    def test_empty_request(self):
        plan = mock_plan.example_plan([])
        self.assertEqual(plan["status"], "plan_valid")
        self.assertEqual(plan["plugins"], [])

    def test_no_unmapped_modules(self):
        with patch.object(mock_plan, "TRUSTED_IDS", frozenset({"example.core"})):
            plan = mock_plan.example_plan(["example.hello"])
        self.assertEqual(plan["status"], "plan_blocked")
        self.assertEqual(plan["load_order"], [])
        self.assertEqual(plan["plugins"], [])
