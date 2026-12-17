import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml007.splits import lodo_folds, lodo_split


class AllDomainsTests(unittest.TestCase):
    def test_one_fold_per_domain_with_group_isolation(self):
        rows = [{"event_id": f"e-{domain}-{i}", "pipe_id": f"p-{domain}-{i}", "camera": domain}
                for domain in ("A", "B", "C") for i in range(4)]
        folds = lodo_folds(rows, "camera", seed=3)
        self.assertEqual(set(folds), {"A", "B", "C"})
        for domain, fold in folds.items():
            self.assertEqual({row["camera"] for role in ("adapt", "test") for row in fold[role]}, {domain})
            self.assertNotIn(domain, {row["camera"] for role in ("train", "validation") for row in fold[role]})

    def test_single_domain_stops(self):
        rows = [{"event_id": f"e{i}", "pipe_id": f"p{i}", "camera": "A"} for i in range(4)]
        with self.assertRaises(ValueError):
            lodo_folds(rows, "camera")


def sample():
    rows = []
    for domain in ("old", "new"):
        for pipe in range(6):
            for event in range(2):
                for frame in range(2):
                    rows.append({"event_id": f"{domain}-{pipe}-{event}", "pipe_id": f"{domain}-{pipe}", "camera": domain, "frame": frame})
    return rows


class LodoSplitTests(unittest.TestCase):
    def test_physical_pipes_and_events_never_cross_roles(self):
        rows = sample()
        before = copy.deepcopy(rows)
        split = lodo_split(rows, "camera", "new", seed=7)
        self.assertEqual(rows, before)
        self.assertEqual(sum(map(len, split.values())), len(rows))
        pipe_sets = [{r["pipe_id"] for r in role} for role in split.values()]
        event_sets = [{r["event_id"] for r in role} for role in split.values()]
        for sets in (pipe_sets, event_sets):
            for i, left in enumerate(sets):
                for right in sets[i + 1:]:
                    self.assertTrue(left.isdisjoint(right))
        for role in ("train", "validation"):
            self.assertEqual({r["camera"] for r in split[role]}, {"old"})
        for role in ("adapt", "test"):
            self.assertEqual({r["camera"] for r in split[role]}, {"new"})

    def test_seed_deterministic_and_independent_of_row_order(self):
        rows = sample()
        a = lodo_split(rows, "camera", "new", seed=8)
        b = lodo_split(list(reversed(rows)), "camera", "new", seed=8)
        self.assertEqual({k: {r["pipe_id"] for r in v} for k, v in a.items()},
                         {k: {r["pipe_id"] for r in v} for k, v in b.items()})

    def test_group_fraction_is_not_distorted_by_frame_count(self):
        rows = sample()
        extra = copy.deepcopy(rows[0])
        rows.extend([extra] * 500)
        split = lodo_split(rows, "camera", "new", seed=7, validation_fraction=0.5)
        self.assertEqual(len({r["pipe_id"] for r in split["validation"]}), 3)
        self.assertEqual(len({r["pipe_id"] for r in split["train"]}), 3)

    def test_same_pipe_crossing_holdout_rejected(self):
        rows = sample()
        rows.append({"event_id": "extra", "pipe_id": "new-0", "camera": "old"})
        with self.assertRaisesRegex(ValueError, "physical pipes cross"):
            lodo_split(rows, "camera", "new")

    def test_event_cannot_change_pipe_or_domain(self):
        rows = sample()
        rows[1]["pipe_id"] = "old-1"
        with self.assertRaisesRegex(ValueError, "event .* multiple"):
            lodo_split(rows, "camera", "new")

    def test_unknown_or_absent_values_fail_closed(self):
        for key, value in (("event_id", ""), ("pipe_id", "Ukjent"), ("camera", None)):
            with self.subTest(key=key):
                rows = sample()
                rows[0][key] = value
                with self.assertRaises(ValueError):
                    lodo_split(rows, "camera", "new")

    def test_missing_domain_or_too_few_pipes_rejected(self):
        with self.assertRaises(ValueError):
            lodo_split(sample(), "camera", "missing")
        rows = [r for r in sample() if r["pipe_id"] == "old-0" or r["camera"] == "new"]
        with self.assertRaises(ValueError):
            lodo_split(rows, "camera", "new")

    def test_invalid_split_configuration_fails(self):
        for kwargs in ({"test_fraction": 0}, {"validation_fraction": 1}, {"test_fraction": float("nan")}, {"seed": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                lodo_split(sample(), "camera", "new", **kwargs)


if __name__ == "__main__":
    unittest.main()
