import torch
from transformers import AutoModelForCausalLM, BitsAndBytesConfig

print("Loading a small model in 4-bit (NF4) on GPU to verify bitsandbytes works on this card...")

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16,
    bnb_4bit_use_double_quant=True,
)

model_name = "Qwen/Qwen2.5-0.5B-Instruct"  # tiny model, just to exercise the 4-bit path
model = AutoModelForCausalLM.from_pretrained(
    model_name,
    quantization_config=bnb_config,
    device_map="cuda:0",
)

print(f"Model loaded. Device: {next(model.parameters()).device}")
print(f"Peak GPU memory: {torch.cuda.max_memory_allocated() / 1024**2:.1f} MB")

from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(model_name)
inputs = tok("Hello, this is a 4-bit inference smoke test.", return_tensors="pt").to("cuda:0")
with torch.no_grad():
    out = model.generate(**inputs, max_new_tokens=10)
print("Generated:", tok.decode(out[0], skip_special_tokens=True))
print("BNB 4-BIT SMOKE TEST PASSED")
