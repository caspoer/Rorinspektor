import unittest

from ml007.adaptation import select_nested_events


class AdaptationTests(unittest.TestCase):
    def test_counts_events_not_frames_and_returns_nested_budgets(self):
        rows = [{"event_id": f"e{i}", "pipe_id": f"p{i}", "qa_approved": True, "role": "adapt"} for i in range(30)]
        rows.append(dict(rows[0]))
        result = select_nested_events(rows, (25, 30, 50), seed=7)
        self.assertEqual(len(result[25]), 25)
        self.assertEqual(result[25], result[30][:25])
        self.assertIsNone(result[50])
        self.assertEqual(result, select_nested_events(rows[::-1], (25, 30, 50), seed=7))

    def test_fail_closed_on_unreviewed_or_wrong_role(self):
        for changes in ({"qa_approved": False}, {"role": "test"}, {"pipe_id": ""}):
            row = {"event_id": "e1", "pipe_id": "p1", "qa_approved": True, "role": "adapt"}
            row.update(changes)
            with self.assertRaises(ValueError):
                select_nested_events([row], (1,))

    def test_conflicting_event_group(self):
        rows = [{"event_id": "e", "pipe_id": p, "qa_approved": True, "role": "adapt"} for p in ("a", "b")]
        with self.assertRaises(ValueError):
            select_nested_events(rows, (1,))


if __name__ == "__main__":
    unittest.main()
