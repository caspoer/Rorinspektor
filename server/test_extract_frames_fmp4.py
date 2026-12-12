"""Syntetisk test av /extract-frames med MPEG-4 Part 2 (FMP4/mp4v); ingen brukerdata."""

import asyncio
import base64
import io
import os
import tempfile
import unittest

import cv2
import numpy as np
from fastapi import UploadFile

import main

FPS = 25
W, H = 320, 240


def synthetic_mp4v(sharp_frames, total=75):
    """Video i MP4-beholder med MPEG-4 Part 2, samme codec som kamerafilene på 800x608."""
    fd, path = tempfile.mkstemp(suffix='.mp4')
    os.close(fd)
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
    flat = np.full((H, W, 3), 128, np.uint8)
    board = (np.indices((H, W)).sum(axis=0) // 8 % 2 * 255).astype(np.uint8)
    sharp = cv2.cvtColor(board, cv2.COLOR_GRAY2BGR)
    for i in range(total):
        writer.write(sharp if i in sharp_frames else flat)
    writer.release()
    with open(path, 'rb') as f:
        data = f.read()
    os.unlink(path)
    return data


def extract(data, filename, interval=1.0, hastighet=0.1):
    upload = UploadFile(file=io.BytesIO(data), filename=filename)
    return asyncio.run(main.extract_frames_endpoint(file=upload, interval_seconds=interval, hastighet=hastighet))


class ExtractFramesTest(unittest.TestCase):
    def test_mp4v_named_avi_is_decoded_with_time_of_selected_frame(self):
        # Kandidater per 1 s-intervall (25 bilder): 0, 8, 16, 24. Bilde 16 er skarpt.
        data = synthetic_mp4v({16, 41, 66})
        self.assertEqual(data[4:8], b'ftyp')  # MP4-beholder, som feltfilene som heter .avi
        result = extract(data, 'kamera.avi')
        self.assertNotIn('error', result)
        frames = result['frames']
        self.assertEqual(len(frames), 3)
        self.assertEqual([f['timeSeconds'] for f in frames], [0.64, 1.64, 2.64])
        self.assertEqual([f['distanceMeters'] for f in frames], [0.06, 0.16, 0.26])
        jpeg = base64.b64decode(frames[0]['base64Jpeg'], validate=True)
        self.assertEqual(jpeg[:2], b'\xff\xd8')

    def test_unreadable_file_gives_error_and_leaves_no_temp_file(self):
        before = set(os.listdir(tempfile.gettempdir()))
        result = extract(b'not a video at all', 'skadet.mp4')
        self.assertIn('error', result)
        after = set(os.listdir(tempfile.gettempdir()))
        self.assertFalse([n for n in after - before if n.endswith('.mp4')])


class AnalyzeRequestTest(unittest.TestCase):
    def test_numeric_dim_is_accepted(self):
        # Jobber med dim som tall (f.eks. fra sikkerhetskopi) ga 422 før modellen kjørte.
        self.assertEqual(main.AnalyzeRequest(frames=[], dim=150).dim, 150)
        self.assertEqual(main.AnalyzeRequest(frames=[], dim='150').dim, '150')


if __name__ == '__main__':
    unittest.main()
