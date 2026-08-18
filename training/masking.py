"""Hjelpere for å maskere tapet i VLM-finjusteringen (Qwen2.5-VL chat-format).

Egen modul uten tunge avhengigheter, slik at logikken kan enhetstestes uten å
laste torch/transformers. Brukes av train.py.

BAKGRUNN — hvorfor dette finnes:
Et treningseksempel her er ~485 tokens: 109 prompt + ~334 bilde-tokens
(<|image_pad|>, ved max_pixels=512x512) + ~42 tokens svar. Beregner man tapet
over hele sekvensen (labels = input_ids.clone()) går 91 % av signalet til å
reprodusere bildeplaceholdere og en konstant prompt; på "ingen avvik"-eksempler
(8 svar-tokens) er andelen 1,8 %. Gradienten på selve oppgaven blir da skalert
ned med rundt 11x, og modellen underfitter uten at det synes på loss-kurven.
"""

# Qwen2.5-VL avslutter hver tur med <|im_end|>. Uten den i treningsmålet lærer
# modellen aldri å stoppe etter JSON-en — den fortsetter å generere til
# max_new_tokens er brukt opp, og JSON-en må regex-es ut av rablet etterpå.
EOS_TEXT = "<|im_end|>"

# Nøyaktig den headeren apply_chat_template legger inn foran assistant-svaret.
# Verifisert mot tokenizeren: den blir til ['<|im_start|>', 'assistant', '\n']
# (id 151644, 77091, 198), og svaret starter på et eget token ('{"') — BPE slår
# altså ikke sammen over grensen, så indeksen er eksakt.
ASSISTANT_HEADER = "<|im_start|>assistant\n"


def find_last_subsequence(haystack, needle):
    """Siste startindeks der needle forekommer i haystack, ellers -1."""
    m = len(needle)
    if m == 0:
        return -1
    for start in range(len(haystack) - m, -1, -1):
        if haystack[start:start + m] == needle:
            return start
    return -1


def find_answer_start(ids, header_ids):
    """Indeksen til første token i assistant-svaret.

    Alt fra 0 til denne indeksen skal maskeres bort (-100). Siden bildetokenene
    ligger i user-turen dekker den ene maskeringen både prompt og <|image_pad|>.

    Kaster ValueError heller enn å gjette hvis headeren ikke finnes — en stille
    feilmaskering her ville gitt en modell som trener på feil ting uten at noe
    ser galt ut.
    """
    start = find_last_subsequence(list(ids), list(header_ids))
    if start < 0:
        raise ValueError(
            "Fant ikke assistant-headeren i den tokeniserte sekvensen — kan ikke "
            f"maskere prompten trygt. Forventet {ASSISTANT_HEADER!r}. Har chat-malen "
            "eller tokenizeren endret seg?"
        )
    answer_start = start + len(header_ids)
    if answer_start >= len(ids):
        raise ValueError(
            "Tomt assistant-svar etter headeren — eksempelet har ingen target-tokens."
        )
    return answer_start
