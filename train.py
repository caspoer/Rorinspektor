"""Real QLoRA fine-tuning run for Qwen2.5-VL-3B-Instruct on the prepared
Rørinspektør dataset. Checkpoints periodically so a crash/OOM/interrupt
doesn't lose progress — resume with --resume <checkpoint dir>.
"""
import argparse
import json
import os
import random
import time
from pathlib import Path

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForImageTextToText, BitsAndBytesConfig, get_cosine_schedule_with_warmup
from peft import LoraConfig, get_peft_model, PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
# Cap image resolution fed to the vision tower — real photos (unlike the
# toy test's fixed 448x448 synthetic images) vary wildly in size, and
# Qwen2-VL's token count scales with pixel count. Uncapped, a large photo
# can blow past 8GB on its own.
MAX_PIXELS = 512 * 512


def load_examples(jsonl_path):
    with open(jsonl_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def build_inputs(ex, data_root, processor):
    img_path = Path(data_root) / ex["images"][0]
    img = Image.open(img_path).convert("RGB")
    user_text = ex["messages"][0]["content"].replace("<image>", "")
    assistant_text = ex["messages"][1]["content"]
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": user_text}]}]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    full_text = prompt + assistant_text
    inputs = processor(text=[full_text], images=[img], return_tensors="pt").to("cuda:0")
    inputs["labels"] = inputs["input_ids"].clone()
    return inputs


@torch.no_grad()
def evaluate(model, processor, val_examples, data_root, max_examples=60):
    if not val_examples:
        return None
    model.eval()
    losses = []
    for ex in val_examples[:max_examples]:
        try:
            inputs = build_inputs(ex, data_root, processor)
        except Exception:
            continue
        out = model(**inputs)
        losses.append(out.loss.item())
    model.train()
    return sum(losses) / len(losses) if losses else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"C:\rorinspektor-training\data\vlm_sft.jsonl")
    ap.add_argument("--val-data", default=r"C:\rorinspektor-training\data\vlm_val.jsonl",
                     help="Holdt-ut valideringssett fra prepare_dataset.py. Tom streng for å slå av.")
    ap.add_argument("--data-root", default=r"C:\rorinspektor-training\data")
    ap.add_argument("--out", default=r"C:\rorinspektor-training\output")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--save-every", type=int, default=250)
    ap.add_argument("--max-steps", type=int, default=None, help="stop after N optimizer steps (for timed test runs)")
    ap.add_argument("--resume", default=None)
    # Målt: uten checkpointing er dette ~6x raskere (5.4s/steg mot 33s/steg)
    # og bruker fortsatt trygt under 8GB (6.2GB) med q/k/v/o_proj LoRA-mål og
    # 512x512-cap på bilder. Slå PÅ kun om en fremtidig, tyngre konfigurasjon
    # (flere LoRA-moduler, større bilder) faktisk trenger minnet det frigjør.
    ap.add_argument("--grad-checkpoint", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    processor = AutoProcessor.from_pretrained(MODEL_NAME, max_pixels=MAX_PIXELS)
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL_NAME, quantization_config=bnb_config, device_map="cuda:0", dtype=torch.bfloat16,
    )
    if args.grad_checkpoint:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
        model.config.use_cache = False

    if args.resume:
        model = PeftModel.from_pretrained(model, args.resume, is_trainable=True)
        print(f"Resumed LoRA from {args.resume}")
    else:
        # Holdt til q/k/v/o_proj (samme som den validerte toy-testen) — la
        # gate/up/down_proj stå igjen til vi vet vi har minnemargin til det.
        lora_config = LoraConfig(
            r=16, lora_alpha=32,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            lora_dropout=0.05, task_type="CAUSAL_LM",
        )
        model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    examples = load_examples(args.data)
    val_examples = load_examples(args.val_data) if args.val_data and Path(args.val_data).exists() else []
    print(f"Loaded {len(examples)} examples, {len(val_examples)} val examples, {args.epochs} epoch(s), grad_accum={args.grad_accum}")

    if val_examples:
        val_loss0 = evaluate(model, processor, val_examples, args.data_root)
        print(f"Val loss FØR trening: {val_loss0:.4f}" if val_loss0 is not None else "Val loss FØR trening: (ingen gyldige eksempler)")

    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=args.lr)
    total_steps = (len(examples) * args.epochs) // args.grad_accum
    if args.max_steps:
        total_steps = min(total_steps, args.max_steps)
    scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=max(5, total_steps // 20), num_training_steps=total_steps)

    model.train()
    global_step = 0
    micro_step = 0
    loss_accum = 0.0
    t0 = time.time()
    stop = False

    for epoch in range(args.epochs):
        if stop:
            break
        random.seed(epoch)
        order = list(range(len(examples)))
        random.shuffle(order)
        for idx in order:
            ex = examples[idx]
            img_path = Path(args.data_root) / ex["images"][0]
            try:
                img = Image.open(img_path).convert("RGB")
            except Exception as e:
                print(f"Hoppet over {img_path}: {e}")
                continue

            user_text = ex["messages"][0]["content"].replace("<image>", "")
            assistant_text = ex["messages"][1]["content"]
            messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": user_text}]}]
            prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            full_text = prompt + assistant_text

            inputs = processor(text=[full_text], images=[img], return_tensors="pt").to("cuda:0")
            inputs["labels"] = inputs["input_ids"].clone()

            out = model(**inputs)
            loss = out.loss / args.grad_accum
            loss.backward()
            loss_accum += loss.item()
            micro_step += 1

            if micro_step % args.grad_accum == 0:
                torch.nn.utils.clip_grad_norm_(trainable, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad()
                global_step += 1

                if global_step % 5 == 0:
                    elapsed = time.time() - t0
                    rate = elapsed / global_step
                    eta_min = rate * (total_steps - global_step) / 60
                    print(f"epoch={epoch} step={global_step}/{total_steps} loss={loss_accum:.4f} "
                          f"mem={torch.cuda.max_memory_allocated()/1024**2:.0f}MB "
                          f"{rate:.2f}s/step eta={eta_min:.1f}min", flush=True)
                loss_accum = 0.0

                if global_step % args.save_every == 0:
                    ckpt_dir = out_dir / f"checkpoint-{global_step}"
                    model.save_pretrained(ckpt_dir)
                    print(f"Lagret checkpoint: {ckpt_dir}", flush=True)
                    if val_examples:
                        vloss = evaluate(model, processor, val_examples, args.data_root)
                        print(f"  val_loss={vloss:.4f}" if vloss is not None else "  val_loss=(ingen gyldige eksempler)", flush=True)

                if args.max_steps and global_step >= args.max_steps:
                    stop = True
                    break

    final_dir = out_dir / "final_lora_adapter"
    model.save_pretrained(final_dir)
    if val_examples:
        vloss_final = evaluate(model, processor, val_examples, args.data_root)
        print(f"Val loss ETTER trening: {vloss_final:.4f}" if vloss_final is not None else "Val loss ETTER trening: (ingen gyldige eksempler)")
    print(f"TRENING FERDIG. Endelig adapter lagret til {final_dir}")


if __name__ == "__main__":
    main()
