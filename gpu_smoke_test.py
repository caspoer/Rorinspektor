import torch

print(f"torch version: {torch.__version__}")
print(f"cuda available: {torch.cuda.is_available()}")

if not torch.cuda.is_available():
    raise SystemExit("CUDA not available - stopping here.")

print(f"device name: {torch.cuda.get_device_name(0)}")
print(f"capability: {torch.cuda.get_device_capability(0)}")
print(f"cuda build version (torch): {torch.version.cuda}")

device = torch.device("cuda")
a = torch.randn(4096, 4096, device=device, dtype=torch.float16)
b = torch.randn(4096, 4096, device=device, dtype=torch.float16)

torch.cuda.synchronize()
import time
start = time.time()
for _ in range(20):
    c = a @ b
torch.cuda.synchronize()
elapsed = time.time() - start

print(f"matmul ok, result checksum: {c.sum().item():.2f}")
print(f"20x 4096x4096 fp16 matmul took {elapsed:.3f}s")
print(f"peak memory allocated: {torch.cuda.max_memory_allocated(device) / 1024**2:.1f} MB")
print("SMOKE TEST PASSED")
