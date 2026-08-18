"""QLoRA-finjustering av Qwen2.5-VL-3B-Instruct for Rørinspektør.

Trener begge oppgavene i samme adapter:
  Task A — bilde inn, JSON med observasjoner ut (eksempler MED "images")
  Task B — funnliste inn, norsk rapporttekst ut (eksempler UTEN "images")

Endringer mot forrige versjon, med begrunnelse:

1. TAPET REGNES KUN PÅ SVARET.
   Tidligere: `labels = input_ids.clone()`, som lar tapet løpe over
   bildetokens og den identiske instruksjonsteksten. Målt med Qwen-
   tokenizeren ved max_pixels=512x512 utgjorde selve svaret 12,1 % av
   sekvensen for et rapportavvik, 8,7 % for zapit og 1,8 % for de tomme
   "normal"-eksemplene — vektet 6,2 % over hele datasettet. Resten av
   gradienten gikk med til å reprodusere en konstant. Nå maskeres alt
   foran svaret med -100.

2. BESTE CHECKPOINT VELGES PÅ VAL-TAP, ikke siste steg.

3. EKTE RESUME. Optimizer- og scheduler-tilstand lagres sammen med
   adapteren, så en avbrutt kjøring fortsetter der den slapp i stedet for
   å starte AdamW-momentet på nytt midt i en cosine-nedtrapping.

4. VAL-TAP RAPPORTERES PER KILDE. Et samletall domineres av zapit- og
   vidnormal-eksemplene og skjuler hvordan modellen gjør det på de ekte
   rapportfunnene, som er de eneste sterkt merkede dataene vi har.
"""
import argparse
import json
import math
import os
import random
import re
import time
from collections import defaultdict
from pathlib import Path

# ALLOKATORKONFIGURASJON: STANDARD. Ikke fordi den er ideell, men fordi
# den er den eneste vi har målt.
#
# Historikken, fordi den er lærerik:
#
#   expandable_segments:True   ignorert (støttes ikke på Windows; loggen
#                              sa det, det ble oversett). Kjøringen gikk
#                              altså på standardallokatoren og MÅLTE
#                              8-9 s/steg, med gradvis fall til 37 og
#                              videre til ~66 over natten.
#
#   garbage_collection_threshold:0.8,max_split_size_mb:128
#                              MÅLT 17.08.2026, steg 5:
#                              minne=6064/10252MB   221.97 s/steg
#                              ETA 1461 min. 25x TREGERE.
#
# Hvorfor den «fiksen» slo tilbake:
#
#   max_split_size_mb:128 forbyr allokatoren å dele opp blokker over
#   128 MB. Bildene gir tre ulike tokenlengder (300/312/315, målt på 24
#   stratifiserte bilder), så en blokk reservert for 315 kan ikke
#   gjenbrukes til 300. Allokatoren må hente ny hver gang, og reservert
#   vokste til 10 252 MB på et kort med 8 192. Windows-driveren kaster
#   ikke OOM da — den flytter overskuddet til system-RAM og sender det
#   over PCIe per operasjon.
#
#   garbage_collection_threshold:0.8 skal rydde når reservert passerer
#   80 % av kortet. Med reservert på 125 % var terskelen permanent
#   overskredet, så oppryddingen fyrte ved hver allokering — og hver
#   opprydding synkroniserer GPU-en.
#
# Begge var FORESLÅTT, ikke målt, og begge var feil. Degraderingen
# standardallokatoren viser over tid håndteres i stedet av
# --tom-cache-hver, som er eksplisitt og kjører på et kjent intervall.
#
# Sett PYTORCH_CUDA_ALLOC_CONF i miljøet før kjøring hvis du vil teste et
# alternativ. Da skal reservert-tallet i steglinja leses etter 5 OG 50
# steg — ikke bare den ene.

import torch
from PIL import Image
from transformers import (AutoProcessor, AutoModelForImageTextToText,
                          BitsAndBytesConfig, get_cosine_schedule_with_warmup)
from peft import LoraConfig, get_peft_model, PeftModel

MODEL_NAME = "Qwen/Qwen2.5-VL-3B-Instruct"
# Bildeoppløsningen inn i vision-toweren. Qwen2-VL bruker ett token per
# 28x28 piksler, så 512x512 gir ~334 bildetokens. Ukappet kan ett stort
# foto alene sprenge 8 GB.
MAX_PIXELS = 512 * 512

IGNORE_INDEX = -100


class ForLangt(Exception):
    """Eksempelet er lengre enn grensen og hoppes over.

    Bakgrunn: Task A-sekvenser er ~458 tokens, Task B 1000-2000. Blandet i
    samme kjoering dro de lange eksemplene toppminnet til 13,3 GB paa et
    8 GB-kort. Windows lar CUDA renne over i systemminnet i stedet for aa
    kaste OOM, saa symptomet er ikke en krasj men 90-193 s/steg. Derfor en
    hard grense i stedet for en stille utglidning.
    """


class _Tee:
    """Skriv alt til både konsoll og loggfil.

    Loggingen ligger i Python og ikke som et rør i .bat-filen med vilje:
    et rør i cmd overskriver %ERRORLEVEL% med exit-koden til det siste
    leddet i røret, og da slutter revisjonsporten i kjor_trening.bat å
    virke — den ville sluppet en trening gjennom på et datasett med
    lekkasje.
    """

    def __init__(self, strøm, sti):
        self.strøm = strøm
        self.fil = open(sti, "a", encoding="utf-8", buffering=1)

    def write(self, s):
        self.strøm.write(s)
        self.fil.write(s)
        return len(s)

    def flush(self):
        self.strøm.flush()
        self.fil.flush()


def start_logg(sti):
    if not sti:
        return
    import sys as _sys
    _sys.stdout = _Tee(_sys.stdout, sti)
    _sys.stderr = _Tee(_sys.stderr, sti)
    print(f"--- logg startet {time.strftime('%Y-%m-%d %H:%M:%S')} -> {sti} ---", flush=True)


def load_examples(jsonl_path):
    with open(jsonl_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def kilde_av(ex):
    """Hvilken datakilde eksempelet kommer fra — brukes til å rapportere
    val-tap oppdelt, slik at de 200 ekte rapportfunnene ikke drukner i
    tusenvis av svakt merkede zapit-bilder."""
    bilder = ex.get("images") or []
    if not bilder:
        return "taskb"
    navn = os.path.basename(bilder[0])
    for prefiks in ("vidnormal", "zapit", "report", "normal", "app"):
        if navn.startswith(prefiks + "_"):
            return prefiks
    return "ukjent"


_advart_om_seam = [False]
_verifiser = [5]      # antall eksempler som dobbeltsjekkes ved oppstart
_to_kall = [False]    # settes hvis den raske utregningen ikke stemmer


def felt_spenn(assistant_text, felt):
    """Tegnspennet til VERDIEN for et felt i JSON-svaret.

    Nøkkelen maskeres ikke — den er en del av skjemaet modellen skal lære.
    Kun selve verdien tas ut av tapet.
    """
    spenn = []
    for m in re.finditer(r'"%s"\s*:\s*("(?:[^"\\]|\\.)*"|[^,}\]\s]+)' % re.escape(felt), assistant_text):
        spenn.append(m.span(1))
    return spenn


def masker_felt_i_labels(labels, input_ids, n_prompt, assistant_text, felter, processor):
    """Sett -100 på tokenene som utgjør verdiene til `felter`.

    Brukes for kilder der verdien ikke er ekte: zapit-bildene har kun en
    mappe-label, så grad og klokke ble fylt med konstanter (3 og "12" i
    henholdsvis 94,9 % og 89,6 % av observasjonene). Trenes de med, lærer
    modellen å alltid svare 3. Maskert bidrar bildet fortsatt fullt til
    kodelæringen, men gir aldri gradient på en oppdiktet verdi.

    Justeringen mot full sekvens verifiseres eksplisitt. Slår den feil
    (BPE kan slå sammen tokens over skjøten mellom prompt og svar), lar vi
    svaret stå umaskert i stedet for å maskere feil tokens.
    """
    tok = processor.tokenizer
    kodet = tok(assistant_text, add_special_tokens=False, return_offsets_mapping=True)
    ids_svar = kodet["input_ids"]
    faktisk = input_ids[0, n_prompt:].tolist()

    if faktisk != ids_svar:
        if not _advart_om_seam[0]:
            print("ADVARSEL: tokengrensen mellom prompt og svar lot seg ikke justere; "
                  "feltmaskering hoppes over for slike eksempler.")
            _advart_om_seam[0] = True
        return 0

    spenn = [s for f in felter for s in felt_spenn(assistant_text, f)]
    if not spenn:
        return 0

    antall = 0
    for j, (a, b) in enumerate(kodet["offset_mapping"]):
        if a == b:
            continue
        if any(a < slutt and b > start for start, slutt in spenn):
            labels[0, n_prompt + j] = IGNORE_INDEX
            antall += 1
    return antall


def build_inputs(ex, data_root, processor, debug=False, maks_tokens=0):
    """Bygg modellinput med tapet maskert til kun assistentsvaret.

    Prosessoren kjøres to ganger: én gang på prompten alene og én gang på
    prompt+svar. Lengden fra den første er den eksakte grensen å maskere
    fram til — også når bildet er ekspandert til flere hundre bildetokens,
    siden ekspansjonen kun avhenger av bildet og er lik i begge kallene.
    Å telle svartokens for seg ville vært billigere, men BPE kan slå sammen
    tokens over skjøten mellom prompt og svar og gi feil grense.
    Merkostnaden er CPU-side bildepreprosessering, ~millisekunder mot
    ~0,7 s GPU-tid per eksempel.
    """
    has_image = bool(ex.get("images"))
    user_text = ex["messages"][0]["content"].replace("<image>", "")
    assistant_text = ex["messages"][1]["content"]

    if has_image:
        img_path = Path(data_root) / ex["images"][0]
        img = Image.open(img_path).convert("RGB")
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": user_text}]}]
    else:
        img = None
        messages = [{"role": "user", "content": user_text}]

    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    full_text = prompt + assistant_text

    kw = {"images": [img]} if has_image else {}
    inputs = processor(text=[full_text], return_tensors="pt", **kw).to("cuda:0")

    # Hvor mange tokens promptet opptar. Rask vei: chat-malen inneholder
    # nøyaktig ett <|image_pad|>, som prosessoren blåser opp til N tokens.
    # N følger av bilderutenettet, så vi trenger ikke kjøre bildet gjennom
    # prosessoren en gang til bare for å telle. (Den ekstra runden kostet
    # full resize + normalisering per eksempel — ren sløsing.)
    n_tekst = len(processor.tokenizer(prompt, add_special_tokens=False)["input_ids"])
    if has_image and "image_grid_thw" in inputs:
        merge = getattr(processor.image_processor, "merge_size", 2)
        n_bilde = int(inputs["image_grid_thw"][0].prod().item()) // (merge ** 2)
        n_prompt = n_tekst - 1 + n_bilde
    else:
        n_prompt = n_tekst

    # Selvkontroll på de første eksemplene: stemmer ikke den raske
    # utregningen, faller vi tilbake til å kjøre prosessoren to ganger for
    # resten av kjøringen. En feil maskeringsgrense er verre enn treg
    # trening — den ville latt tapet løpe over bildetokens igjen.
    if _verifiser[0] > 0 or _to_kall[0]:
        fasit = processor(text=[prompt], return_tensors="pt", **kw)["input_ids"].shape[1]
        if _verifiser[0] > 0:
            _verifiser[0] -= 1
            if fasit != n_prompt:
                print(f"ADVARSEL: rask maskeringsgrense {n_prompt} != {fasit}. "
                      f"Bytter til to prosessorkall for resten av kjoeringen.", flush=True)
                _to_kall[0] = True
        if _to_kall[0]:
            n_prompt = fasit
    labels = inputs["input_ids"].clone()
    labels[:, :n_prompt] = IGNORE_INDEX
    # Padding forekommer ikke ved batch-størrelse 1, men maskeres for
    # sikkerhets skyld dersom batching innføres senere.
    if processor.tokenizer.pad_token_id is not None:
        labels[labels == processor.tokenizer.pad_token_id] = IGNORE_INDEX

    n_feltmaskert = 0
    felter = ex.get("masker_felt")
    if felter:
        n_feltmaskert = masker_felt_i_labels(
            labels, inputs["input_ids"], n_prompt, assistant_text, felter, processor)

    inputs["labels"] = labels

    n_svar = int((labels != IGNORE_INDEX).sum())
    if n_svar == 0:
        raise ValueError("ingen umaskerte tokens igjen — maskeringsgrensen er feil")

    if maks_tokens and inputs["input_ids"].shape[1] > maks_tokens:
        raise ForLangt(f"{inputs['input_ids'].shape[1]} tokens > grense {maks_tokens}")

    if debug:
        synlig = [t for t, l in zip(inputs["input_ids"][0].tolist(), labels[0].tolist())
                  if l != IGNORE_INDEX]
        print("--- maskeringssjekk ---")
        print(f"  kilde={kilde_av(ex)}  masker_felt={felter or '(ingen)'}")
        print(f"  sekvens={inputs['input_ids'].shape[1]} tokens, prompt/bilde maskert={n_prompt}, "
              f"feltmaskert={n_feltmaskert}, tapet regnes på {n_svar} tokens "
              f"({100 * n_svar / inputs['input_ids'].shape[1]:.1f} %)")
        print(f"  tapet regnes på: {processor.tokenizer.decode(synlig)!r}")
        print(f"  fasit i datasettet: {assistant_text!r}")
        print("-----------------------")

    return inputs


def velg_val_utvalg(val_examples, maks, seed=1234):
    """Deterministisk, kildestratifisert utvalg.

    Å ta de N første radene lar den største kilden dominere. Vi tar i
    stedet en fast andel fra hver kilde, slik at rapportfunnene alltid er
    representert i tallet vi styrer etter.
    """
    per_kilde = defaultdict(list)
    for ex in val_examples:
        per_kilde[kilde_av(ex)].append(ex)

    rng = random.Random(seed)
    for v in per_kilde.values():
        rng.shuffle(v)

    kilder = sorted(per_kilde)
    if not kilder:
        return []
    kvote = max(1, maks // len(kilder))
    utvalg = []
    for k in kilder:
        utvalg.extend(per_kilde[k][:kvote])
    # Fyll opp med det som er igjen dersom noen kilder var mindre enn kvoten.
    if len(utvalg) < maks:
        rest = [e for k in kilder for e in per_kilde[k][kvote:]]
        rng.shuffle(rest)
        utvalg.extend(rest[:maks - len(utvalg)])
    return utvalg


@torch.no_grad()
def evaluate(model, processor, val_utvalg, data_root):
    """Returner (samlet val-tap, {kilde: val-tap})."""
    if not val_utvalg:
        return None, {}
    model.eval()
    tap = []
    per_kilde = defaultdict(list)
    for ex in val_utvalg:
        try:
            inputs = build_inputs(ex, data_root, processor)
        except Exception:
            continue
        loss = model(**inputs).loss.item()
        if math.isnan(loss) or math.isinf(loss):
            continue
        tap.append(loss)
        per_kilde[kilde_av(ex)].append(loss)
    model.train()
    if not tap:
        return None, {}
    return sum(tap) / len(tap), {k: sum(v) / len(v) for k, v in sorted(per_kilde.items())}


def fmt_per_kilde(d):
    return "  ".join(f"{k}={v:.4f}" for k, v in d.items())


def lagre(model, optimizer, scheduler, dir_, global_step, epoch, beste):
    """Adapter + treningstilstand, slik at --resume faktisk fortsetter."""
    dir_.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(dir_)
    torch.save({
        "optimizer": optimizer.state_dict(),
        "scheduler": scheduler.state_dict(),
        "global_step": global_step,
        "epoch": epoch,
        "beste_val": beste,
    }, dir_ / "trainer_state.pt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=r"C:\rorinspektor-training\data_v3\vlm_sft.jsonl")
    ap.add_argument("--val-data", default=r"C:\rorinspektor-training\data_v3\vlm_val.jsonl",
                    help="Holdt-ut valideringssett. Tom streng for å slå av.")
    ap.add_argument("--data-root", default=r"C:\rorinspektor-training\data_v3")
    ap.add_argument("--out", default=r"C:\rorinspektor-training\output_v3")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--save-every", type=int, default=250)
    ap.add_argument("--val-examples", type=int, default=180,
                    help="Antall valideringseksempler per måling, stratifisert over kilder.")
    ap.add_argument("--early-stop", type=int, default=0,
                    help="Stopp etter N målinger uten forbedring i val-tap. 0 = av.")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--resume", default=None)
    ap.add_argument("--tom-cache-hver", type=int, default=20,
                    help="Kall empty_cache() hvert N. steg. Var 100 - for sjelden, nedbremsingen ble maalt til aa starte rundt steg 20. 0 = av.")
    ap.add_argument("--kun", choices=("alle", "taska", "taskb"), default="alle",
                    help="taska = kun eksempler med bilde, taskb = kun tekst. Kjoer dem hver "
                         "for seg: blandet blir minnebruken bestemt av det lengste eksempelet.")
    ap.add_argument("--maks-tokens", type=int, default=1400,
                    help="Hopp over eksempler lengre enn dette. 0 = av.")
    ap.add_argument("--debug-mask", action="store_true",
                    help="Skriv ut hvilke tokens tapet faktisk regnes på for de "
                         "første eksemplene. Kjør denne én gang etter endringer i "
                         "prompt eller chat-mal.")
    # Målt: uten checkpointing er dette ~6x raskere (5,4 s/steg mot 33 s/steg)
    # og holder seg trygt under 8 GB (6,2 GB) med q/k/v/o_proj og 512x512-cap.
    ap.add_argument("--grad-checkpoint", action="store_true")
    ap.add_argument("--log", default=None, help="skriv all utskrift til denne filen i tillegg til konsollet")
    args = ap.parse_args()
    start_logg(args.log)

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
        print(f"Gjenopptok LoRA fra {args.resume}")
    else:
        lora_config = LoraConfig(
            r=16, lora_alpha=32,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            lora_dropout=0.05, task_type="CAUSAL_LM",
        )
        model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    examples = load_examples(args.data)
    val_examples = load_examples(args.val_data) if args.val_data and Path(args.val_data).exists() else []
    val_utvalg = velg_val_utvalg(val_examples, args.val_examples)

    if args.kun != "alle":
        vil_ha_bilde = args.kun == "taska"
        for navn, liste in (("trening", examples), ("val", val_examples)):
            foer = len(liste)
            liste[:] = [e for e in liste if bool(e.get("images")) == vil_ha_bilde]
            print(f"--kun {args.kun}: {foer - len(liste)} {navn}seksempler filtrert bort")
        val_utvalg = velg_val_utvalg(val_examples, args.val_examples)

    n_taskb = sum(1 for e in examples if not e.get("images"))
    print(f"Lastet {len(examples)} treningseksempler "
          f"({len(examples) - n_taskb} Task A med bilde, {n_taskb} Task B tekst), "
          f"{len(val_examples)} val ({len(val_utvalg)} i utvalget), "
          f"{args.epochs} epoke(r), grad_accum={args.grad_accum}")

    if args.debug_mask:
        # Ett eksempel per KILDE, ikke per bilde/ikke-bilde.
        #
        # Foerste versjon dedupliserte paa bool(images) for aa unngaa at
        # samme Task B-rad ble skrevet ut to ganger. Med --kun taska har
        # ALLE rader bilde, saa den regelen kollapset utskriften til ett
        # eneste eksempel - og i kjoeringen 17.08 var det en zapit-rad.
        # Zapit har feltmaskering av grad/klokke; report har det ikke.
        # Vi fikk altsaa aldri se maskeringen paa kilden med de sterke
        # labelene, som er den ene vi faktisk trenger aa verifisere.
        vist, sett = [], set()
        for ex in examples:
            n = kilde_av(ex)
            if n in sett:
                continue
            sett.add(n)
            vist.append(ex)
            if len(vist) == 4:
                break
        for ex in vist:
            build_inputs(ex, args.data_root, processor, debug=True)

    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=args.lr)
    total_steps = (len(examples) * args.epochs) // args.grad_accum
    if args.max_steps:
        total_steps = min(total_steps, args.max_steps)
    scheduler = get_cosine_schedule_with_warmup(
        optimizer, num_warmup_steps=max(5, total_steps // 20), num_training_steps=total_steps)

    global_step = 0
    start_epoch = 0
    beste_val = float("inf")
    siden_forbedring = 0

    if args.resume:
        state_path = Path(args.resume) / "trainer_state.pt"
        if state_path.exists():
            st = torch.load(state_path, map_location="cpu", weights_only=False)
            optimizer.load_state_dict(st["optimizer"])
            scheduler.load_state_dict(st["scheduler"])
            global_step = st.get("global_step", 0)
            start_epoch = st.get("epoch", 0)
            beste_val = st.get("beste_val", float("inf"))
            print(f"Gjenopptok treningstilstand: steg {global_step}, epoke {start_epoch}, "
                  f"beste val-tap {beste_val:.4f}")
        else:
            print("ADVARSEL: fant ingen trainer_state.pt — optimizer og scheduler "
                  "starter på nytt. LoRA-vektene er gjenopptatt.")

    if val_utvalg:
        v0, per_kilde0 = evaluate(model, processor, val_utvalg, args.data_root)
        if v0 is not None:
            print(f"Val-tap FØR trening: {v0:.4f}   [{fmt_per_kilde(per_kilde0)}]", flush=True)

    model.train()
    micro_step = 0
    loss_vindu = 0.0
    steg_i_vindu = 0
    hoppet_over = 0
    for_lange = 0
    t0 = time.time()
    t_vindu = t0
    stop = False

    for epoch in range(start_epoch, args.epochs):
        if stop:
            break
        random.seed(epoch)
        order = list(range(len(examples)))
        random.shuffle(order)
        for idx in order:
            try:
                inputs = build_inputs(examples[idx], args.data_root, processor,
                                      maks_tokens=args.maks_tokens)
            except ForLangt as e:
                for_lange += 1
                continue
            except Exception as e:
                hoppet_over += 1
                if hoppet_over <= 10:
                    print(f"Hoppet over eksempel {idx}: {e}")
                continue

            loss = model(**inputs).loss / args.grad_accum
            loss.backward()
            loss_vindu += loss.item() * args.grad_accum
            micro_step += 1

            if micro_step % args.grad_accum == 0:
                torch.nn.utils.clip_grad_norm_(trainable, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                global_step += 1
                steg_i_vindu += 1

                if global_step % 5 == 0:
                    naa = time.time()
                    # Farten MAA maales over vinduet, ikke som elapsed/global_step.
                    # Et kumulativt snitt skjuler at kjoeringen bremser ned: i
                    # forrige kjoering viste den 50 s/steg mens de faktiske
                    # stegene laa paa ~73, fordi de foerste 250 stegene paa 7 s
                    # trakk snittet ned i timevis.
                    rate = (naa - t_vindu) / max(1, steg_i_vindu)
                    eta_min = rate * max(0, total_steps - global_step) / 60
                    snitt = loss_vindu / max(1, steg_i_vindu * args.grad_accum)
                    # reservert vs allokert avsloerer fragmentering: spriker de,
                    # holder allokatoren paa minne den ikke klarer aa gjenbruke.
                    alloc = torch.cuda.max_memory_allocated() / 1024**2
                    reserv = torch.cuda.memory_reserved() / 1024**2
                    print(f"epoke={epoch} steg={global_step}/{total_steps} tap={snitt:.4f} "
                          f"lr={scheduler.get_last_lr()[0]:.2e} "
                          f"minne={alloc:.0f}/{reserv:.0f}MB "
                          f"{rate:.2f}s/steg eta={eta_min:.1f}min", flush=True)
                    loss_vindu = 0.0
                    steg_i_vindu = 0
                    t_vindu = naa

                # Frigjoer fragmenterte blokker jevnlig. expandable_segments
                # stoettes ikke paa Windows, saa allokatoren fragmenterer av
                # bilder i varierende stoerrelse og bremser gradvis ned.
                if args.tom_cache_hver and global_step % args.tom_cache_hver == 0:
                    torch.cuda.empty_cache()

                if global_step % args.save_every == 0:
                    ckpt = out_dir / f"checkpoint-{global_step}"
                    lagre(model, optimizer, scheduler, ckpt, global_step, epoch, beste_val)
                    print(f"Lagret checkpoint: {ckpt}", flush=True)
                    if val_utvalg:
                        v, per_kilde = evaluate(model, processor, val_utvalg, args.data_root)
                        if v is not None:
                            merke = ""
                            if v < beste_val:
                                beste_val = v
                                siden_forbedring = 0
                                lagre(model, optimizer, scheduler, out_dir / "best_lora_adapter",
                                      global_step, epoch, beste_val)
                                merke = "  <-- beste hittil, lagret"
                            else:
                                siden_forbedring += 1
                            print(f"  val_tap={v:.4f}  [{fmt_per_kilde(per_kilde)}]{merke}", flush=True)
                            if args.early_stop and siden_forbedring >= args.early_stop:
                                print(f"Tidlig stopp: {siden_forbedring} målinger uten forbedring.")
                                stop = True

                if args.max_steps and global_step >= args.max_steps:
                    stop = True
                if stop:
                    break

    final_dir = out_dir / "final_lora_adapter"
    lagre(model, optimizer, scheduler, final_dir, global_step, args.epochs, beste_val)

    if val_utvalg:
        v, per_kilde = evaluate(model, processor, val_utvalg, args.data_root)
        if v is not None:
            print(f"Val-tap ETTER trening: {v:.4f}   [{fmt_per_kilde(per_kilde)}]")
            if v < beste_val:
                beste_val = v
                lagre(model, optimizer, scheduler, out_dir / "best_lora_adapter",
                      global_step, args.epochs, beste_val)

    if hoppet_over:
        print(f"MERK: {hoppet_over} eksempler ble hoppet over (manglende bilde eller lesefeil).")
    if for_lange:
        print(f"MERK: {for_lange} eksempler oversteg --maks-tokens {args.maks_tokens} og ble "
              f"hoppet over. Er tallet hoeyt, mister du data - kjoer den gruppen for seg i "
              f"stedet for aa heve grensen paa en blandet kjoering.")
    print(f"\nTRENING FERDIG.")
    print(f"  siste adapter : {final_dir}")
    best_dir = out_dir / 'best_lora_adapter'
    if best_dir.exists():
        print(f"  beste adapter : {best_dir}  (val-tap {beste_val:.4f})")
        print(f"  Bruk den beste i eval_taskA.py, ikke den siste.")


if __name__ == "__main__":
    main()
