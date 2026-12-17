import unittest

from ml007.curves_dry_run import run_synthetic_curves


class CurvesDryRunTests(unittest.TestCase):
    def test_all_budgets_without_training_or_weights(self):
        result = run_synthetic_curves()
        self.assertTrue(result["synthetic"])
        self.assertFalse(result["training"])
        self.assertFalse(result["weights_loaded"])
        self.assertFalse(result["images_read"])
        self.assertEqual(result["budgets"], [0, 25, 50, 100, 200, 500])
        self.assertEqual(len(result["scenarios"]), 12)
        for row in result["scenarios"]:
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["selected_events"], row["budget"])


if __name__ == "__main__":
    unittest.main()
