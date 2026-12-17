import unittest

from ml007.resources import ResourceMonitor


class ResourceTests(unittest.TestCase):
    def test_cpu_scope(self):
        with ResourceMonitor("synthetic", "cpu") as monitor:
            sum(range(10))
        self.assertTrue(monitor.result["success"])
        self.assertGreaterEqual(monitor.result["seconds"], 0)
        self.assertIsNone(monitor.result["gpu_peak_allocated_bytes"])

    def test_error_propagates(self):
        monitor = ResourceMonitor("phase")
        with self.assertRaises(RuntimeError):
            with monitor:
                raise RuntimeError("failure")
        self.assertFalse(monitor.result["success"])


if __name__ == "__main__":
    unittest.main()
