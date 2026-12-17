import csv
import hashlib
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts.sort_observations_report import DEFAULT_OBSERVATIONS_JS, REPO_ROOT, load_taxonomy, main


SCHEMA = REPO_ROOT / "app_server" / "schema.sql"
NOW = "2026-12-06T00:00:00Z"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SortObservationsReportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "rorinspektor.sqlite"
        self.connection = sqlite3.connect(self.db_path)
        self.connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        self.connection.execute(
            "INSERT INTO users (id, email, full_name, role, password_salt, password_hash, created_at, updated_at) "
            "VALUES ('u1', 'test@example.invalid', 'Test', 'inspector', 's', 'h', ?, ?)",
            (NOW, NOW),
        )
        self.add_job("job-a", "2026-01-01")
        self.add_segment("seg-a2", "job-a", sort_order=2, length_m=50)
        self.add_segment("seg-a1", "job-a", sort_order=1, length_m=20)
        self.counter = 0

    def tearDown(self):
        self.connection.close()
        self.temporary.cleanup()

    def add_job(self, job_id, inspection_date):
        self.connection.execute(
            "INSERT INTO jobs (id, owner_user_id, inspection_date, created_at, updated_at) VALUES (?, 'u1', ?, ?, ?)",
            (job_id, inspection_date, NOW, NOW),
        )

    def add_segment(self, segment_id, job_id, sort_order, length_m=None):
        self.connection.execute(
            "INSERT INTO segments (id, job_id, sort_order, length_m, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (segment_id, job_id, sort_order, length_m, NOW, NOW),
        )

    def add_observation(self, observation_id, observation_type, distance, segment_id="seg-a1", job_id="job-a",
                        code=None, note="", created_at=None, clock="3"):
        self.counter += 1
        taxonomy = load_taxonomy(DEFAULT_OBSERVATIONS_JS)
        if code is None:
            code = taxonomy.codes.get(observation_type, "")
        self.connection.execute(
            "INSERT INTO observations (id, job_id, segment_id, created_by_user_id, observation_type, code, severity, "
            "clock_position, note, distance_m, created_at, updated_at) VALUES (?, ?, ?, 'u1', ?, ?, 2, ?, ?, ?, ?, ?)",
            (observation_id, job_id, segment_id, observation_type, code, clock, note, distance,
             created_at or f"2026-12-06T00:00:{self.counter:02d}Z", NOW),
        )

    def run_script(self, *extra):
        self.connection.commit()
        self.connection.close()
        out_dir = self.root / "out"
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--db", str(self.db_path), "--out", str(out_dir), *extra])
        self.connection = sqlite3.connect(self.db_path)
        return code, out_dir, stderr.getvalue()

    def read_csv(self, path):
        with path.open(encoding="utf-8-sig", newline="") as source:
            return list(csv.DictReader(source))

    def sorted_ids(self, out_dir):
        return [row["observasjon_id"] for row in self.read_csv(out_dir / "sortert.csv")]

    def flags_by_id(self, out_dir):
        return {row["observasjon_id"]: row["flagg"] for row in self.read_csv(out_dir / "sortert.csv")}

    def test_taxonomy_follows_project_order_with_normal_and_materials_last(self):
        taxonomy = load_taxonomy(DEFAULT_OBSERVATIONS_JS)
        ordered = sorted(taxonomy.order, key=taxonomy.order.get)
        self.assertEqual(ordered[0], "sprekk_lang")
        self.assertEqual(ordered[taxonomy.observation_type_count - 1], "materialendring")
        self.assertEqual(ordered[taxonomy.observation_type_count], "normal")
        self.assertEqual(ordered[taxonomy.observation_type_count + 1:], list(taxonomy.material_ids))
        self.assertEqual(taxonomy.codes["sprekk_lang"], "CRL")

    def test_sorts_by_segment_then_category_then_distance_with_original_order_on_ties(self):
        self.add_observation("o-rot-5", "rotinntrenging", 5.0)
        self.add_observation("o-crl-9", "sprekk_lang", 9.0)
        self.add_observation("o-crl-2", "sprekk_lang", 2.0)
        self.add_observation("o-crl-2b", "sprekk_lang", 2.0, clock="6")
        self.add_observation("o-seg2", "sprekk_lang", 1.0, segment_id="seg-a2")
        self.add_observation("o-noseg", "sprekk_lang", 0.5, segment_id=None)
        code, out_dir, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(
            self.sorted_ids(out_dir),
            ["o-crl-2", "o-crl-2b", "o-crl-9", "o-rot-5", "o-seg2", "o-noseg"],
        )

    def test_global_scope_sorts_category_first_across_segments(self):
        self.add_observation("o-rot", "rotinntrenging", 1.0)
        self.add_observation("o-crl-seg2", "sprekk_lang", 3.0, segment_id="seg-a2")
        self.add_observation("o-crl-seg1", "sprekk_lang", 4.0)
        code, out_dir, _ = self.run_script("--scope", "global")
        self.assertEqual(code, 0)
        self.assertEqual(self.sorted_ids(out_dir), ["o-crl-seg2", "o-crl-seg1", "o-rot"])
        self.assertIn("blander avstander", (out_dir / "rapport.md").read_text(encoding="utf-8"))

    def test_missing_unknown_and_invalid_values_are_flagged_and_placed_last(self):
        self.add_observation("o-missing-distance", "sprekk_lang", None)
        self.add_observation("o-ok", "sprekk_lang", 3.0)
        self.add_observation("o-text-distance", "sprekk_lang", "12,5")
        self.add_observation("o-negative", "sprekk_lang", -1.0)
        self.add_observation("o-too-far", "sprekk_lang", 25.0)
        self.add_observation("o-wrong-code", "sprekk_lang", 4.0, code="CRC")
        self.add_observation("o-unknown", "ukjent_type", 1.0)
        self.add_observation("o-empty-type", "", 1.0)
        self.add_observation("o-normal", "normal", 1.0)
        code, out_dir, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(
            self.sorted_ids(out_dir),
            ["o-negative", "o-ok", "o-wrong-code", "o-too-far", "o-missing-distance", "o-text-distance",
             "o-normal", "o-unknown", "o-empty-type"],
        )
        flags = self.flags_by_id(out_dir)
        self.assertEqual(flags["o-missing-distance"], "F3")
        self.assertEqual(flags["o-text-distance"], "F4")
        self.assertEqual(flags["o-negative"], "F5")
        self.assertEqual(flags["o-too-far"], "F6")
        self.assertEqual(flags["o-wrong-code"], "F7")
        self.assertEqual(flags["o-unknown"], "F2")
        self.assertEqual(flags["o-empty-type"], "F1")
        self.assertEqual(flags["o-normal"], "")
        self.assertEqual(flags["o-ok"], "")

    def test_exact_duplicates_share_a_group_and_note_is_compared_but_not_exported(self):
        self.add_observation("o-dup-1", "sprekk_lang", 3.0, note="privat merknad")
        self.add_observation("o-dup-2", "sprekk_lang", 3.0, note="privat merknad")
        self.add_observation("o-other-note", "sprekk_lang", 3.0, note="annen merknad")
        code, out_dir, _ = self.run_script()
        self.assertEqual(code, 0)
        rows = {row["observasjon_id"]: row for row in self.read_csv(out_dir / "sortert.csv")}
        self.assertEqual(rows["o-dup-1"]["flagg"], "D1")
        self.assertEqual(rows["o-dup-1"]["duplikatgruppe"], rows["o-dup-2"]["duplikatgruppe"])
        self.assertEqual(rows["o-other-note"]["flagg"], "")
        for name in ("sortert.csv", "flagg.csv", "rapport.md"):
            self.assertNotIn("privat merknad", (out_dir / name).read_text(encoding="utf-8-sig"))

    def test_probable_duplicates_need_an_explicit_tolerance(self):
        self.add_observation("o-a", "sprekk_lang", 3.0, clock="2")
        self.add_observation("o-b", "sprekk_lang", 3.3, clock="4")
        self.add_observation("o-c", "sprekk_lang", 3.6, clock="5")
        self.add_observation("o-far", "sprekk_lang", 9.0)
        code, out_dir, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertNotIn("D2", "".join(self.flags_by_id(out_dir).values()))
        self.assertIn("D2 (sannsynlig duplikat) er ikke vurdert", (out_dir / "rapport.md").read_text(encoding="utf-8"))

        (out_dir / "sortert.csv").unlink()
        (out_dir / "flagg.csv").unlink()
        (out_dir / "rapport.md").unlink()
        out_dir.rmdir()
        code, out_dir, _ = self.run_script("--duplicate-tolerance-m", "0.3")
        self.assertEqual(code, 0)
        rows = {row["observasjon_id"]: row for row in self.read_csv(out_dir / "sortert.csv")}
        self.assertEqual({rows[key]["flagg"] for key in ("o-a", "o-b", "o-c")}, {"D2"})
        self.assertEqual(len({rows[key]["duplikatgruppe"] for key in ("o-a", "o-b", "o-c")}), 1)
        self.assertEqual(rows["o-far"]["flagg"], "")

    def test_exact_duplicates_are_not_repeated_as_probable_duplicates(self):
        self.add_observation("o-dup-1", "sprekk_lang", 3.0)
        self.add_observation("o-dup-2", "sprekk_lang", 3.0)
        code, out_dir, _ = self.run_script("--duplicate-tolerance-m", "0.5")
        self.assertEqual(code, 0)
        self.assertEqual(set(self.flags_by_id(out_dir).values()), {"D1"})

    def test_database_is_not_modified(self):
        self.add_observation("o-1", "sprekk_lang", 1.0)
        self.connection.commit()
        self.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        before = sha256(self.db_path)
        code, _, _ = self.run_script("--duplicate-tolerance-m", "0.1")
        self.assertEqual(code, 0)
        self.connection.close()
        self.assertEqual(sha256(self.db_path), before)
        self.connection = sqlite3.connect(self.db_path)

    def test_refuses_missing_database_existing_output_and_negative_tolerance(self):
        self.connection.commit()
        stderr = io.StringIO()
        with redirect_stderr(stderr), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--db", str(self.root / "finnes-ikke.sqlite"), "--out", str(self.root / "x")]), 2)
        self.assertIn("Fant ikke databasen", stderr.getvalue())

        (self.root / "out").mkdir()
        code, _, error = self.run_script()
        self.assertEqual(code, 2)
        self.assertIn("overskrives ikke", error)

        (self.root / "out").rmdir()
        code, _, error = self.run_script("--duplicate-tolerance-m", "-1")
        self.assertEqual(code, 2)
        self.assertFalse((self.root / "out").exists())


if __name__ == "__main__":
    unittest.main()
