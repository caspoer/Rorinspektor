"""Synthetic, local API contract test; no model download or user data."""

import base64
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from fastapi import HTTPException

import main


class SeverityContractTest(unittest.TestCase):
    def test_invalid_second_frame_fails_before_model_and_reveals_no_payload(self):
        buffer = io.BytesIO()
        Image.new('RGB', (10, 10), 'black').save(buffer, format='JPEG')
        valid = base64.b64encode(buffer.getvalue()).decode('ascii')
        bad_payload = 'synthetic-invalid-sensitive-frame!'
        request = main.AnalyzeRequest(frames=[
            main.Frame(base64Jpeg=valid, timeSeconds=1, distanceMeters=0.1),
            main.Frame(base64Jpeg=bad_payload, timeSeconds=2, distanceMeters=0.2),
        ])
        with patch.object(main, 'get_model') as model, self.assertRaises(HTTPException) as raised:
            main.analyze(request)
        model.assert_not_called()
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn('Bilde 2', raised.exception.detail)
        self.assertNotIn(bad_payload, raised.exception.detail)

    def test_valid_base64_with_invalid_image_is_rejected(self):
        invalid_image = base64.b64encode(b'not a jpeg').decode('ascii')
        request = main.AnalyzeRequest(frames=[main.Frame(
            base64Jpeg=invalid_image, timeSeconds=1, distanceMeters=0.1,
        )])
        with patch.object(main, 'get_model') as model, self.assertRaises(HTTPException) as raised:
            main.analyze(request)
        model.assert_not_called()
        self.assertEqual(raised.exception.status_code, 422)
    def test_high_detection_confidence_does_not_become_defect_grade(self):
        buffer = io.BytesIO()
        Image.new('RGB', (10, 10), 'black').save(buffer, format='JPEG')

        class BoxCoordinates:
            def tolist(self):
                return [1, 1, 8, 8]

        box = SimpleNamespace(cls=[0], conf=[0.98], xyxy=[BoxCoordinates()])

        class Model:
            names = {0: 'sprekk_lang'}

            def __call__(self, _image, verbose=False):
                return [SimpleNamespace(boxes=[box])]

        request = main.AnalyzeRequest(frames=[main.Frame(
            base64Jpeg=base64.b64encode(buffer.getvalue()).decode('ascii'),
            timeSeconds=3.0, distanceMeters=0.3,
        )])
        with patch.object(main, 'get_model', return_value=Model()):
            result = main.analyze(request)
        finding = result['findings'][0]
        self.assertEqual(finding['confidence'], 98)
        self.assertIsNone(finding['grad'])
        self.assertEqual(finding['gradeSource'], 'not_assessed')
        self.assertEqual(finding['status'], 'pending')


if __name__ == '__main__':
    unittest.main()
