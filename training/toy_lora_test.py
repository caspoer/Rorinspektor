"""Toy QLoRA training smoke test.

Not real training — proves the backward pass (gradients, optimizer step,
checkpointing) works on this 8GB card with the chosen model/toolchain,
using a handful of synthetic examples. Real training comes later, after
the mapping table is corrected and a real dataset is prepared.
"""
import io
import json
import time

import torch
from PIL import Image, ImageDraw
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import LoraConfig, get_peft_model

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"

print(f"Loading {MODEL_NAME} in 4-bit...")
t0 = time.time()

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16,
    bnb_4bit_use_double_quant=True,
)

processor = AutoProcessor.from_pretrained(MODEL_NAME)
model = AutoModelForImageTextToText.from_pretrained(
    MODEL_NAME,
    quantization_config=bnb_config,
    device_map="cuda:0",
    torch_dtype=torch.bfloat16,
)
print(f"Loaded in {time.time() - t0:.1f}s")
print(f"GPU memory after load: {torch.cuda.memory_allocated() / 1024**2:.1f} MB")

lora_config = LoraConfig(
    r=16,
    lora_alpha=32,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    lora_dropout=0.05,
    task_type="CAUSAL_LM",
)
model = get_peft_model(model, lora_config)
model.print_trainable_parameters()

# --- Build a tiny synthetic dataset -----------------------------------
def synthetic_image(color):
    img = Image.new("RGB", (448, 448), color=color)
    d = ImageDraw.Draw(img)
    d.ellipse((150, 150, 300, 300), outline=(0, 0, 0), width=6)
    return img

examples = []
for color, kode, navn in [((120, 80, 60), "RB", "Rørbrudd"), ((80, 100, 130), "RSA", "Rotinntrenging")]:
    img = synthetic_image(color)
    target = json.dumps({"observasjoner": [{"kode": kode, "navn": navn, "grad": 3, "klokke": "12", "confidence": 50}]}, ensure_ascii=False)
    examples.append({"image": img, "text": target})

print(f"Built {len(examples)} synthetic examples")

# --- One training step per example ------------------------------------
optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
model.train()

for step, ex in enumerate(examples):
    messages = [
        {"role": "user", "content": [
            {"type": "image"},
            {"type": "text", "text": "Identifiser avvik i rørveggen. Svar med JSON."},
        ]},
    ]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    full_text = prompt + ex["text"]

    inputs = processor(text=[full_text], images=[ex["image"]], return_tensors="pt").to("cuda:0")
    labels = inputs["input_ids"].clone()
    inputs["labels"] = labels

    out = model(**inputs)
    loss = out.loss
    loss.backward()
    optimizer.step()
    optimizer.zero_grad()

    print(f"step {step}: loss={loss.item():.4f}  peak_mem={torch.cuda.max_memory_allocated() / 1024**2:.1f} MB")

print("Saving LoRA adapter to C:/rorinspektor-training/output/toy_lora_adapter ...")
model.save_pretrained("C:/rorinspektor-training/output/toy_lora_adapter")

print("TOY LORA TRAINING SMOKE TEST PASSED")
