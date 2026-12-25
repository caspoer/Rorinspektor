import csv
import tempfile
import unittest
from pathlib import Path

from scripts.build_review_queue_manifest import ManifestBuildError, build_manifest


FIELDNAMES = [
    "review_id",
    "inspection_group",
    "observation_bundle",
    "source_path",
    "allowed_final_decisions",
    "box_rule",
    "final_decision",
    "final_boxes_yolo",
    "box_action",
    "source_boxes",
    "reviewer_note",
]


class BuildReviewQueueManifestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.images = self.root / "images"
        self.images.mkdir()
        (self.images / "a.jpg").write_bytes(b"image-a")
        (self.images / "b.jpg").write_bytes(b"image-b")
        (self.images / "c.jpg").write_bytes(b"image-c")
        self.csv_path = self.root / "queue.csv"

    def tearDown(self):
        self.temporary.cleanup()

    def write_rows(self, rows):
        with self.csv_path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)

    def test_builds_final_box_and_preserves_boxless_class_as_suggestion(self):
        self.write_rows(
            [
                {
                    "review_id": "ZAP-0001",
                    "inspection_group": "#AM0001",
                    "observation_bundle": "#AM0001::A",
                    "source_path": self.images / "a.jpg",
                    "allowed_final_decisions": "RE | EXCLUDE",
                    "box_rule": "Marker overgangen.",
                    "final_decision": "REx1",
                    "final_boxes_yolo": "RE@(0.5,0.5,0.2,0.2)",
                    "reviewer_note": "Kontrollert.",
                },
                {
                    "review_id": "ZAP-0002",
                    "inspection_group": "#AM0002",
                    "observation_bundle": "#AM0002::B",
                    "source_path": self.images / "b.jpg",
                    "allowed_final_decisions": "TKx1 | TKx2 | REx1 | EXCLUDE",
                    "box_rule": "Marker tilkoblingspunktet.",
                    "final_decision": "TKx1",
                    "final_boxes_yolo": "",
                    "reviewer_note": "Klasse avklart, boks mangler.",
                },
            ]
        )

        manifest = build_manifest(self.csv_path, self.images, "queue-v1")

        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["items"][0]["allowedDecisions"], ["REx1", "EXCLUDE"])
        self.assertEqual(manifest["items"][0]["decision"], "REx1")
        self.assertEqual(manifest["items"][0]["annotations"][0]["className"], "retningsendring")
        self.assertEqual(manifest["items"][1]["decision"], "PENDING")
        self.assertEqual(manifest["items"][1]["suggestedDecision"], "TKx1")
        self.assertEqual(manifest["items"][1]["annotations"], [])

    def test_rejects_box_that_does_not_match_final_decision(self):
        self.write_rows(
            [
                {
                    "review_id": "ZAP-0001",
                    "inspection_group": "#AM0001",
                    "observation_bundle": "#AM0001::A",
                    "source_path": self.images / "a.jpg",
                    "allowed_final_decisions": "TKx1 | REx1 | EXCLUDE",
                    "box_rule": "Marker tilkoblingspunktet.",
                    "final_decision": "TKx1",
                    "final_boxes_yolo": "RE@(0.5,0.5,0.2,0.2)",
                    "reviewer_note": "",
                }
            ]
        )

        with self.assertRaisesRegex(ManifestBuildError, "TKx1 krever nøyaktig én TK-boks"):
            build_manifest(self.csv_path, self.images, "queue-v1")

    def test_keep_reuses_only_tk_re_geometry_and_relabels_to_final_decision(self):
        self.write_rows(
            [
                {
                    "review_id": "ZAP-0001",
                    "inspection_group": "#AM0001",
                    "observation_bundle": "#AM0001::A",
                    "source_path": self.images / "a.jpg",
                    "allowed_final_decisions": "REx1 | EXCLUDE",
                    "box_rule": "Marker overgangen.",
                    "final_decision": "REx1",
                    "final_boxes_yolo": "",
                    "box_action": "KEEP",
                    "source_boxes": "TK@(0.5,0.5,0.2,0.2)",
                    "reviewer_note": "Behold geometrien, relabel til RE.",
                },
                {
                    "review_id": "ZAP-0002",
                    "inspection_group": "#AM0002",
                    "observation_bundle": "#AM0002::B",
                    "source_path": self.images / "b.jpg",
                    "allowed_final_decisions": "TKx1 | EXCLUDE",
                    "box_rule": "Marker tilkoblingspunktet.",
                    "final_decision": "TKx1",
                    "final_boxes_yolo": "",
                    "box_action": "KEEP",
                    "source_boxes": "false_positive@(0.7,0.7,0.1,0.1); TK@(0.3,0.4,0.2,0.3)",
                    "reviewer_note": "Behold bare TK-boksen.",
                },
            ]
        )

        manifest = build_manifest(self.csv_path, self.images, "queue-v1")

        self.assertEqual(manifest["items"][0]["decision"], "REx1")
        self.assertEqual(manifest["items"][0]["annotations"], [
            {"className": "retningsendring", "bbox": {"cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.2}}
        ])
        self.assertEqual(manifest["items"][1]["decision"], "TKx1")
        self.assertEqual(manifest["items"][1]["annotations"], [
            {"className": "stikkledning", "bbox": {"cx": 0.3, "cy": 0.4, "w": 0.2, "h": 0.3}}
        ])

    def test_negative_is_final_without_boxes_and_rejects_positive_box(self):
        row = {
            "review_id": "ZAP-NEGATIVE",
            "inspection_group": "#AM-NORMAL",
            "observation_bundle": "#AM-NORMAL::A",
            "source_path": self.images / "c.jpg",
            "allowed_final_decisions": "TKx1 | REx1 | NEGATIVE | EXCLUDE",
            "box_rule": "NEGATIVE krever eksplisitt kontroll av at bildet ikke inneholder TK eller RE.",
            "final_decision": "NEGATIVE",
            "final_boxes_yolo": "",
            "box_action": "",
            "source_boxes": "false_positive@(0.5,0.5,0.2,0.2)",
            "reviewer_note": "Visuelt kontrollert normalbilde.",
        }
        self.write_rows([row])

        manifest = build_manifest(self.csv_path, self.images, "queue-v1")

        self.assertEqual(manifest["items"][0]["decision"], "NEGATIVE")
        self.assertEqual(manifest["items"][0]["suggestedDecision"], "")
        self.assertEqual(manifest["items"][0]["annotations"], [])
        self.assertIn("NEGATIVE", manifest["items"][0]["allowedDecisions"])

        self.write_rows([{**row, "final_boxes_yolo": "TK@(0.5,0.5,0.2,0.2)"}])
        with self.assertRaisesRegex(ManifestBuildError, "NEGATIVE kan ikke ha final_boxes_yolo"):
            build_manifest(self.csv_path, self.images, "queue-v1")


if __name__ == "__main__":
    unittest.main()


class VideoManifestTests(unittest.TestCase):
    def test_report_identity_preserved(self):
        from scripts.build_review_queue_manifest import video_identity_fields
        values = {'video_id':'V-0000000000000001','video_sha256':'A'*64,'video_link_status':'tvetydig','report_group':'RPT-001','video_link_notes':'flere_videoer'}
        fields = video_identity_fields(values, 'SYN-1', 'PENDING')
        self.assertEqual(fields['videoSha256'], 'a'*64)
        self.assertEqual(fields['videoLinkNotes'], 'flere_videoer')
        with self.assertRaises(ManifestBuildError):
            video_identity_fields(values, 'SYN-1', 'TKx1')
        with self.assertRaises(ManifestBuildError):
            video_identity_fields({'report_group':'RPT-001'}, 'SYN-2', 'PENDING')

    def test_legacy_report_queue_remains_review_only(self):
        from scripts.build_review_queue_manifest import video_identity_fields
        for status in ("ukjent", "mangler", "entydig", "tvetydig"):
            values = {"video_link_status": status, "report_group": "RPT-0001"}
            for decision in ("PENDING", "EXCLUDE"):
                fields = video_identity_fields(values, "RTK-0001", decision)
                self.assertEqual(fields["videoLinkStatus"], status)
                self.assertEqual(fields["reportGroup"], "RPT-0001")
                self.assertNotIn("videoSha256", fields)
            for decision in ("TKx1", "REx1", "NEGATIVE"):
                with self.assertRaisesRegex(ManifestBuildError, "uavklart videoidentitet"):
                    video_identity_fields(values, "RTK-0001", decision)
        with self.assertRaisesRegex(ManifestBuildError, "ugyldig videokobling"):
            video_identity_fields({"video_link_status": "feil"}, "RTK-0001", "PENDING")
        with self.assertRaisesRegex(ManifestBuildError, "uavklart videoidentitet"):
            video_identity_fields({"video_id": "V-0000000000000001", "video_sha256": "a"*64,
                                   "video_link_status": "ukjent"}, "RTK-0001", "TKx1")
