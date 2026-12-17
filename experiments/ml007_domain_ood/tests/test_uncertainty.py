import unittest

from ml007.uncertainty import _draw, _prepare, paired_pipe_bootstrap


def make_events(prefix):
    rows = []
    for pipe, labels in enumerate(([1, 0], [0, 1], [0, 0])):
        # Several correlated events per pipe must travel together on each draw.
        for frame in range(3):
            rows.append({"event_id": f"{prefix}-{pipe}-{frame}", "pipe_id": f"{prefix}-{pipe}",
                         "labels": labels, "baseline_probabilities": [0.2, 0.2],
                         "adapted_probabilities": [0.8 if labels[0] else 0.2, 0.8 if labels[1] else 0.2]})
    return rows


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.id = make_events("id")
        self.ood = make_events("ood")
        self.kwargs = {"baseline_thresholds": [0.5, 0.5], "adapted_thresholds": [0.5, 0.5], "replicates": 200, "seed": 42}

    def test_paired_delta_and_undefined_replicates_are_reported(self):
        result = paired_pipe_bootstrap(self.id, self.ood, **self.kwargs)
        self.assertEqual(result, paired_pipe_bootstrap(self.id, self.ood, **self.kwargs))
        self.assertEqual(result["support"]["id"]["events"], 9)
        self.assertEqual(result["support"]["id"]["pipes"], 3)
        self.assertEqual(result["support"]["id"]["classes"]["TK"], {"positive": 3, "negative": 6})
        self.assertEqual(result["metrics"]["id_delta"]["estimate"], 1.0)
        self.assertEqual(result["metrics"]["id_delta"]["ci"], [1.0, 1.0])
        self.assertGreater(result["metrics"]["id_delta"]["undefined_replicates"], 0)
        self.assertEqual(sum(result["metrics"]["id_delta"][x] for x in ("defined_replicates", "undefined_replicates")), 200)

    def test_identical_predictions_have_exact_zero_paired_delta(self):
        for row in self.id + self.ood:
            row["adapted_probabilities"] = row["baseline_probabilities"][:]
        result = paired_pipe_bootstrap(self.id, self.ood, **self.kwargs)
        for key in ("id_delta", "ood_delta", "gap_delta"):
            self.assertEqual(result["metrics"][key]["estimate"], 0)
            self.assertEqual(result["metrics"][key]["ci"], [0, 0])

    def test_draw_resamples_whole_pipe_with_all_correlated_events(self):
        class FixedRng:
            def integers(self, low, high, size):
                self.assertions = (low, high, size)
                return [0, 0, 2]
        data = _prepare(self.id, [0.5, 0.5], [0.5, 0.5], "id")
        indices = _draw(data, FixedRng()).tolist()
        self.assertEqual(indices, [0, 1, 2, 0, 1, 2, 6, 7, 8])

    def test_undefined_point_and_interval_when_class_absent(self):
        for row in self.ood:
            row["labels"] = [0, 0]
        result = paired_pipe_bootstrap(self.id, self.ood, **self.kwargs)
        self.assertIsNone(result["metrics"]["ood_delta"]["estimate"])
        self.assertIsNone(result["metrics"]["ood_delta"]["ci"])
        self.assertEqual(result["metrics"]["ood_delta"]["defined_replicates"], 0)

    def test_rejects_leaking_pipes_or_events_and_bad_data(self):
        cases = [
            [{**r, "pipe_id": "id-0"} for r in self.ood],
            [{**self.ood[0], "event_id": self.id[0]["event_id"]}] + self.ood[1:],
            [{**r, "pipe_id": "unknown"} for r in self.ood],
            [{**r, "pipe_id": "single"} for r in self.ood],
            [{**self.ood[0], "labels": [None, 0]}] + self.ood[1:],
            self.ood + [dict(self.ood[0])],
        ]
        for ood in cases:
            with self.subTest(ood=ood), self.assertRaises(ValueError):
                paired_pipe_bootstrap(self.id, ood, **self.kwargs)


if __name__ == "__main__":
    unittest.main()
