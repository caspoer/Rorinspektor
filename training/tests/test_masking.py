"""Enhetstester for tapsmaskeringen i masking.py.

Kjør:  python tests/test_masking.py

De rene testene krever ingenting. Tokenizer-testen krever `transformers` og at
Qwen-tokenizeren kan lastes (fra HF-cache eller nett) — den hoppes over med en
tydelig melding hvis den ikke er tilgjengelig, i stedet for å feile.

Hvorfor disse finnes: hvis maskeringsgrensen bommer med ett token trener
modellen på nesten riktig ting, og ingenting i loggen ser galt ut.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from masking import (  # noqa: E402
    ASSISTANT_HEADER, EOS_TEXT, find_answer_start, find_last_subsequence,
)

SVAR = [
    '{"observasjoner": []}',
    '{"observasjoner": [{"kode": "CRL", "grad": 3, "klokke": "12", "merknad": "", "confidence": 50}]}',
    '{"observasjoner": [{"kode": "RSA", "grad": 5, "klokke": "6", '
    '"merknad": "Kraftig rotinntrenging i skjøt", "confidence": 90}]}',
    '{"observasjoner": [{"kode": "DEB", "grad": 2, "klokke": "12", "merknad": "", "confidence": 50}, '
    '{"kode": "CRL", "grad": 4, "klokke": "3", "merknad": "", "confidence": 70}]}',
]

PROMPT = ("Identifiser avvik i rørveggen. Svar KUN med gyldig JSON på formen "
          "{\"observasjoner\": [{\"kode\", \"grad\" (1-5), \"klokke\" (12,1-11), "
          "\"merknad\", \"confidence\" (0-100)}]}. Returner {\"observasjoner\": []} hvis ingen avvik.")


def test_find_last_subsequence():
    assert find_last_subsequence([1, 2, 3, 4, 2, 3, 9], [2, 3]) == 4   # siste, ikke første
    assert find_last_subsequence([1, 2, 3], [1, 2, 3]) == 0
    assert find_last_subsequence([1, 2, 3], [9]) == -1
    assert find_last_subsequence([], [1]) == -1
    assert find_last_subsequence([5, 5, 5], [5, 5]) == 1
    assert find_last_subsequence([1, 2], []) == -1                     # tom needle er ikke et treff


def test_find_answer_start():
    header = [151644, 77091, 198]
    ids = [1, 2, 3] + header + [40, 41]
    assert find_answer_start(ids, header) == 6

    # header finnes ikke -> skal kaste, ikke gjette
    try:
        find_answer_start([1, 2, 3], header)
    except ValueError as e:
        assert "assistant-headeren" in str(e)
    else:
        raise AssertionError("skulle kastet ValueError når headeren mangler")

    # header helt til slutt = tomt svar -> skal kaste
    try:
        find_answer_start([1, 2] + header, header)
    except ValueError as e:
        assert "Tomt assistant-svar" in str(e)
    else:
        raise AssertionError("skulle kastet ValueError på tomt svar")


def test_mot_ekte_tokenizer():
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-VL-3B-Instruct")
    except Exception as e:
        print(f"  HOPPET OVER  test_mot_ekte_tokenizer ({type(e).__name__}: {e})")
        return

    header_ids = tok(ASSISTANT_HEADER, add_special_tokens=False)["input_ids"]
    assert header_ids == [151644, 77091, 198], header_ids

    for svar in SVAR:
        msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
        prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        ids = tok(prompt + svar + EOS_TEXT, add_special_tokens=False)["input_ids"]

        start = find_answer_start(ids, header_ids)
        # Den umaskerte delen skal være NØYAKTIG svaret pluss EOS — ikke ett
        # token for mye eller for lite.
        assert tok.decode(ids[start:]) == svar + EOS_TEXT
        assert ids[-1] == tok.eos_token_id, "modellen lærer ikke å stoppe"
        assert start > 0 and start < len(ids)

    # Prompt-prefikset må tokenisere likt med og uten svaret bak seg — ellers
    # kunne BPE slått sammen over grensen og flyttet indeksen.
    msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    for svar in SVAR:
        f_ids = tok(prompt + svar + EOS_TEXT, add_special_tokens=False)["input_ids"]
        assert f_ids[:len(p_ids)] == p_ids, "BPE slo sammen over prompt/svar-grensen"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tests)} maskeringstester OK")
