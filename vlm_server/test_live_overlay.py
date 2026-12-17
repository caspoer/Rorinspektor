import unittest
from unittest.mock import patch
from PIL import Image
from vlm_server.live_overlay import interpret_readings, read_overlay

class OverlayTests(unittest.TestCase):
    def test_signed_negative_dvr_requires_reference(self):
        result = interpret_readings(["02-01-2024 −8,30 M 19:00:57", "02-01-2024 -8.30 m"])
        self.assertEqual(result["ocrMeter"], -8.3)
        self.assertEqual(result["ocrDate"], "2024-01-02")
        self.assertIsNone(result["avstand"])
        self.assertEqual(result["distanceSource"], "manual_required")

    def test_zero_and_positive(self):
        for text, expected in [("0,00 M", 0), ("+24.5 m", 24.5)]:
            with self.subTest(text=text):
                result = interpret_readings([text, text])
                self.assertEqual(result["avstand"], expected)
                self.assertEqual(result["ocrStatus"], "read")

    def test_missing_or_conflicting_sign(self):
        for readings in [[], ["8.3 M"], ["-8.30 M", "8.30 M", "-8.30 M"]]:
            self.assertIsNone(interpret_readings(readings)["avstand"])
        self.assertEqual(interpret_readings(["-8.30 M", "8.30 M"])["ocrStatus"], "conflict")

    def test_invalid_date_and_time_are_not_meter(self):
        result = interpret_readings(["2025-02-30 19:00:57"] * 3)
        self.assertIsNone(result["ocrDate"])
        self.assertIsNone(result["ocrMeter"])

    def test_tesseract_not_installed(self):
        with patch("vlm_server.live_overlay._executable", return_value=None):
            result = read_overlay(Image.new("RGB", (640, 480)))
        self.assertEqual(result["ocrStatus"], "unavailable")
        self.assertIsNone(result["avstand"])

if __name__ == "__main__":
    unittest.main()
