import sys
import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig
from peft import PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
PROMPT = "Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen {\"observasjoner\": [{\"kode\", \"grad\" (1-5), \"klokke\" (12,1-11), \"merknad\", \"confidence\" (0-100)}]}. Returner {\"observasjoner\": []} hvis ingen avvik."

args = sys.argv[1:]
if args and args[0] == "--adapter":
    ADAPTER = args[1]
    image_paths = args[2:]
else:
    ADAPTER = r"C:\rorinspektor-training\output\final_lora_adapter"
    image_paths = args

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True, bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True,
)
processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=512 * 512)
model = AutoModelForImageTextToText.from_pretrained(
    MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
)
model = PeftModel.from_pretrained(model, ADAPTER)
model.eval()

for img_path in image_paths:
    img = Image.open(img_path).convert("RGB")
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[prompt], images=[img], return_tensors="pt").to("cuda:0")
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=150, do_sample=False)
    gen = out[:, inputs["input_ids"].shape[1]:]
    text = processor.batch_decode(gen, skip_special_tokens=True)[0]
    print(f"\n=== {img_path} ===")
    print(text)
