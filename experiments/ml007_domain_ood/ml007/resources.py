"""Eksplisitt, frivillig måling av tid og peak minne for én prosess."""

from __future__ import annotations

import time


class ResourceMonitor:
    """Mål én avgrenset fase; CUDA aktiveres bare ved eksplisitt device.

    GPU-målingen er PyTorchs allokerte peak for denne prosessen, ikke total
    GPU-bruk eller strømforbruk. Bruk separate faser for embedding/inferens.
    """

    def __init__(self, phase, device="cpu"):
        if not isinstance(phase, str) or not phase.strip():
            raise ValueError("phase må navngis")
        if device != "cpu" and not (isinstance(device, str) and (device == "cuda" or device.startswith("cuda:"))):
            raise ValueError("device må være cpu eller cuda[:indeks]")
        self.phase, self.device = phase, device
        self.result = None
        self._torch = None

    def __enter__(self):
        if self.device != "cpu":
            import torch
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA er ikke tilgjengelig i dette miljøet")
            self._torch = torch
            torch.cuda.synchronize(self.device)
            torch.cuda.reset_peak_memory_stats(self.device)
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._torch is not None:
            self._torch.cuda.synchronize(self.device)
        self.result = {"phase": self.phase, "device": self.device,
                       "seconds": time.perf_counter() - self._start,
                       "gpu_peak_allocated_bytes": int(self._torch.cuda.max_memory_allocated(self.device)) if self._torch else None,
                       "gpu_name": self._torch.cuda.get_device_name(self.device) if self._torch else None,
                       "success": exc_type is None}
        return False
