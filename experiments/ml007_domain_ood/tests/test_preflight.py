import unittest

from ml007.preflight import validate_manifest


def row(event, pipe, domain, digest):
    return {"event_id": event, "pipe_id": pipe, "camera": domain, "image_sha256": digest * 64,
            "labels": [1, 0], "label_status": "positive", "qa_approved": True,
            "physical_pipe_verified": True, "overlay_reviewed": True, "duplicate_reviewed": True}


class PreflightTests(unittest.TestCase):
    def test_valid_manifest(self):
        self.assertEqual(validate_manifest([row("a", "p", "A", "a"), row("b", "q", "B", "b")], "camera")["events"], 2)

    def test_same_image_or_duplicate_cluster_across_pipes_blocks(self):
        a, b = row("a", "p", "A", "a"), row("b", "q", "B", "a")
        with self.assertRaises(ValueError):
            validate_manifest([a, b], "camera")
        b["image_sha256"] = "b" * 64
        a["duplicate_cluster_id"] = b["duplicate_cluster_id"] = "c"
        with self.assertRaises(ValueError):
            validate_manifest([a, b], "camera")

    def test_same_exact_image_cannot_count_as_two_events_within_pipe(self):
        a, b = row("a", "p", "A", "a"), row("b", "p", "A", "a")
        with self.assertRaises(ValueError):
            validate_manifest([a, b, row("c", "q", "B", "c")], "camera")
        b["image_sha256"] = "b" * 64
        a["duplicate_cluster_id"] = b["duplicate_cluster_id"] = "cluster"
        with self.assertRaises(ValueError):
            validate_manifest([a, b, row("c", "q", "B", "c")], "camera")

    def test_no_unknown_or_automatically_negative(self):
        a, b = row("a", "p", "A", "a"), row("b", "q", "B", "b")
        for change in ({"labels": [0, 0]}, {"label_status": "EXCLUDE"}, {"overlay_reviewed": False}, {"camera": "unknown"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_manifest([a, {**b, **change}], "camera")


if __name__ == "__main__":
    unittest.main()
