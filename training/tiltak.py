"""Tiltaksforslag fra observasjonskode og alvorlighetsgrad.

VIKTIG — dette er et FAGLIG UTKAST som du må gå gjennom og godkjenne før
det brukes mot kunde. Tabellen er satt opp etter vanlig norsk praksis for
rørfornying, men jeg er ikke sertifisert rørinspektør, og det er du som
sitter med fagansvaret. Se på den som et strukturert utgangspunkt: rett
opp det som er feil, og legg til det firmaet deres faktisk tilbyr.

Hvorfor dette er en regeltabell og ikke noe modellen skal finne på:
tiltaket styrer hva kunden faktisk betaler for. En språkmodell som
improviserer kan foreslå spyling på et grad 4-rørbrudd. Modellen skal
kjenne igjen HVA den ser (kode, grad, klokke) — hva man så gjør med det
er en forretningsregel som skal være lik hver gang, kunne revideres, og
kunne endres uten å trene modellen på nytt.

Brukes to steder:
  1. Appen: bygg "Anbefalt tiltak" i rapporten fra observasjonslisten.
  2. distill_reports.py: legg tiltaket inn i prompten, så de genererte
     Task B-eksemplene blir konsistente i stedet for at hver rapport
     formulerer sin egen anbefaling.

    from tiltak import foreslaa_tiltak
    for t in foreslaa_tiltak(observasjoner):
        print(t["prioritet"], t["tiltak"], t["begrunnelse"])
"""
from __future__ import annotations

# Hastegrad. Styrer rekkefølgen i rapporten og hvor sterkt tiltaket ordlegges.
STRAKS = 1      # utbedres nå
PLANLEGG = 2    # utbedres i planlagt runde
OVERVAAK = 3    # følges opp ved neste inspeksjon
INFO = 4        # ikke et tiltak — kun grunnlag for oppmåling

# --- Tiltakstabell ------------------------------------------------------
# Nøkkel: WRc-kode. Verdi: liste av (min_grad, maks_grad, tiltak, begrunnelse).
# Første treff på grad vinner. Grad None (ukjent) faller til laveste regel.
TABELL = {
    # --- Strukturelle skader: rørfornying ------------------------------
    "CRL": [(4, 5, "Strømpeforing (rørfornying uten graving)",
             "Langsgående sprekk med fare for videre oppsprekking og innsig."),
            (3, 3, "Strømpeforing (rørfornying uten graving)",
             "Langsgående sprekk som bør tettes før den utvikler seg."),
            (1, 2, "Overvåkes ved neste inspeksjon",
             "Begynnende sprekkdannelse uten akutt funksjonstap.")],
    "CRC": [(4, 5, "Strømpeforing (rørfornying uten graving)",
             "Tverrgående sprekk som svekker rørets bæreevne."),
            (3, 3, "Strømpeforing (rørfornying uten graving)",
             "Tverrgående sprekk som bør tettes."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Begynnende sprekkdannelse.")],
    "BAB": [(5, 5, "Utgraving og utskifting av rørstrekk",
             "Rørbrudd med fare for kollaps og masseinntrengning."),
            (3, 4, "Strømpeforing (rørfornying uten graving)",
             "Rørbrudd som må tettes for å hindre utvasking rundt røret."),
            (1, 2, "Strømpeforing vurderes", "Begynnende bruddskade.")],
    "BAH": [(4, 5, "Utgraving og utskifting av rørstrekk",
             "Hull i rørveggen med masseinntrengning."),
            (1, 3, "Strømpeforing (rørfornying uten graving)",
             "Hull i rørveggen som må tettes.")],
    "BGA": [(3, 5, "Strømpeforing (rørfornying uten graving)",
             "Avskalling som eksponerer armering og reduserer veggtykkelsen."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Overflateavskalling.")],
    "CCF": [(3, 5, "Strømpeforing (rørfornying uten graving)",
             "Korrosjon som har redusert rørveggens tykkelse."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Begynnende korrosjon.")],
    "CCB": [(3, 5, "Strømpeforing (rørfornying uten graving)",
             "Overflateskade/forvitring som svekker rørveggen."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Lett overflateforvitring.")],
    "CCG": [(3, 5, "Strømpeforing vurderes", "Korrugering som reduserer selvrensing."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Lett korrugering.")],

    # --- Deformasjon ----------------------------------------------------
    "DAF": [(4, 5, "Utgraving og utskifting av rørstrekk",
             "Deformasjonen er for stor til at strømpe kan installeres forsvarlig."),
            (2, 3, "Strømpeforing (rørfornying uten graving)",
             "Deformasjon som reduserer tverrsnittet."),
            (1, 1, "Overvåkes ved neste inspeksjon", "Lett deformasjon.")],
    "DAG": [(4, 5, "Utgraving og utskifting av rørstrekk", "Vertikal deformasjon over tålegrense."),
            (1, 3, "Strømpeforing (rørfornying uten graving)", "Vertikal deformasjon.")],
    "DAH": [(4, 5, "Utgraving og utskifting av rørstrekk", "Horisontal deformasjon over tålegrense."),
            (1, 3, "Strømpeforing (rørfornying uten graving)", "Horisontal deformasjon.")],

    # --- Skjøter --------------------------------------------------------
    "DJO": [(4, 5, "Utgraving og utskifting av skjøt",
             "Forskyvningen er så stor at strømpe ikke gir tett resultat."),
            (2, 3, "Kortrørsforing (partiell strømpe) over skjøt",
             "Forskjøvet skjøt med fare for innlekking og rotinntrengning."),
            (1, 1, "Overvåkes ved neste inspeksjon", "Liten forskyvning.")],
    "DJL": [(3, 5, "Kortrørsforing (partiell strømpe) over skjøt",
             "Åpen skjøt slipper inn vann og røtter."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Lett åpen skjøt.")],
    "JAB": [(1, 5, "Kortrørsforing (partiell strømpe) over skjøt", "Pakning mangler i skjøt.")],
    # Synlig pakning betyr at skjøten har åpnet seg og pakningen er presset
    # ut av sporet. Den må skjæres bort før foring, ellers hindrer den at
    # strømpa legger seg tett mot rørveggen i skjøten.
    "BAJ": [(3, 5, "Fresing av utstikkende pakning, deretter kortrørsforing over skjøt",
             "Pakningen er presset ut av sporet og hindrer tett anlegg ved foring."),
            (1, 2, "Kortrørsforing (partiell strømpe) over skjøt",
             "Synlig pakning viser at skjøten har åpnet seg.")],
    "JAC": [(1, 5, "Tetting/injisering av skjøt", "Infiltrasjon gjennom skjøt.")],
    "IAA": [(3, 5, "Strømpeforing (rørfornying uten graving)",
             "Vedvarende innlekking som tilfører fremmedvann."),
            (1, 2, "Tetting/injisering", "Lokal innlekking.")],

    # --- Driftsavvik: spyling og fresing --------------------------------
    "DEB": [(4, 5, "Høytrykksspyling med rotordyse",
             "Betydelig avleiring som reduserer kapasiteten merkbart."),
            (1, 3, "Høytrykksspyling", "Avleiring/belegg som bør fjernes for full kapasitet.")],
    "DEH": [(1, 5, "Høytrykksspyling med freseverktøy",
             "Fast avleiring som ikke løsner med vann alene.")],
    "DBC": [(1, 5, "Fresing av mørtel-/sementutstikk",
             "Utstikk reduserer tverrsnittet og samler avleiring.")],
    "BAC": [(1, 5, "Høytrykksspyling med freseverktøy", "Gjengroing av tverrsnittet.")],
    "OBA": [(4, 5, "Fresing og fjerning, deretter ny inspeksjon",
             "Fastsittende hinder som blokkerer gjennomstrømningen."),
            (1, 3, "Høytrykksspyling, deretter ny inspeksjon", "Fastsittende hinder.")],
    "OBB": [(1, 5, "Høytrykksspyling", "Avleiret hinder.")],
    "OBC": [(1, 5, "Fjerning av fremmedlegeme, deretter ny inspeksjon",
             "Fremmedlegeme i røret.")],
    "RSA": [(4, 5, "Rotskjæring og spyling, deretter strømpeforing",
             "Omfattende rotinntrengning kommer tilbake om inngangsveien ikke tettes."),
            (3, 3, "Rotskjæring og spyling, deretter kortrørsforing over skjøt",
             "Rotinntrengning gjennom utett skjøt."),
            (1, 2, "Rotskjæring og spyling", "Begynnende rotinntrengning.")],

    # --- Fall og profil -------------------------------------------------
    "VAA": [(4, 5, "Omlegging av rørstrekk for å rette fallet",
             "Vannstanden viser motfall som gir varig oppstuvning."),
            (3, 3, "Kontrollmåling av fall, deretter vurdering av omlegging",
             "Stående vann tyder på for lite eller negativt fall."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Noe stående vann.")],
    "SAA": [(3, 5, "Omlegging av rørstrekk for å rette fallet",
             "Svanke som samler vann og avleiring."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Liten svanke.")],
    "MSA": [(3, 5, "Utgraving og retting av feilstilling", "Feilstilling i rørtraseen."),
            (1, 2, "Overvåkes ved neste inspeksjon", "Mindre feilstilling.")],

    # --- Stikkledninger -------------------------------------------------
    "LCD": [(1, 5, "Topphatt (hatteprofil) i tilkoblingspunkt",
             "Skadet stikkledningstilkobling må tettes i overgangen.")],
    "LCB": [(1, 5, "Topphatt (hatteprofil) i tilkoblingspunkt",
             "Forskjøvet stikkledningstilkobling.")],
}

# Posisjonsmarkører — ingen skade, men de styrer oppmålingen: hvor mange
# meter strømpe som trengs, og hvilke grenrør som må åpnes igjen etterpå.
INFO_TILTAK = {
    "LCA": "Tilkobling registreres — må fresas opp igjen etter strømpeforing.",
    "BDB": "Retningsendring registreres — påvirker valg av foringsmetode.",
    "BCA": "Materialendring registreres — angir skjøtepunkt mellom rørtyper.",
}

STANDARD = ("Vurderes av inspektør", "Koden har ingen regel i tiltakstabellen ennå.")


def slaa_opp(kode: str, grad):
    """Tiltak og begrunnelse for én observasjon."""
    if kode in INFO_TILTAK:
        return INFO_TILTAK[kode], "Informasjonspunkt, ikke en skade.", INFO
    regler = TABELL.get(kode)
    if not regler:
        return STANDARD[0], STANDARD[1], PLANLEGG
    g = grad if isinstance(grad, (int, float)) else min(r[0] for r in regler)
    for lav, hoy, tiltak, begrunnelse in regler:
        if lav <= g <= hoy:
            if g >= 4:
                prioritet = STRAKS
            elif g == 3:
                prioritet = PLANLEGG
            else:
                prioritet = OVERVAAK
            return tiltak, begrunnelse, prioritet
    tiltak, begrunnelse = regler[-1][2], regler[-1][3]
    return tiltak, begrunnelse, OVERVAAK


def foreslaa_tiltak(observasjoner):
    """Samlet, prioritert tiltaksliste for en hel inspeksjon.

    Like tiltak slås sammen, og det mest alvorlige funnet bestemmer
    hastegraden — en rapport skal ikke liste "strømpeforing" seks ganger.
    """
    samlet = {}
    for o in observasjoner:
        kode = o.get("kode")
        if not kode:
            continue
        tiltak, begrunnelse, prioritet = slaa_opp(kode, o.get("grad"))
        post = samlet.setdefault(tiltak, {
            "tiltak": tiltak, "begrunnelse": begrunnelse,
            "prioritet": prioritet, "koder": [], "hoyeste_grad": 0,
        })
        post["koder"].append(kode)
        post["prioritet"] = min(post["prioritet"], prioritet)
        g = o.get("grad")
        if isinstance(g, (int, float)):
            if g > post["hoyeste_grad"]:
                post["hoyeste_grad"] = int(g)
                post["begrunnelse"] = begrunnelse
    ut = sorted(samlet.values(), key=lambda p: (p["prioritet"], -p["hoyeste_grad"]))
    for p in ut:
        p["koder"] = sorted(set(p["koder"]))
    return ut


NAVN = {STRAKS: "Strakstiltak", PLANLEGG: "Planlagt utbedring",
        OVERVAAK: "Overvåkes", INFO: "Til oppmåling"}


def tiltakstekst(observasjoner) -> str:
    """Ferdig 'Anbefalt tiltak'-avsnitt til rapporten."""
    forslag = foreslaa_tiltak(observasjoner)
    if not forslag:
        return "Ingen tiltak nødvendig. Ledningen fremstår uten avvik."
    linjer = []
    forrige = None
    for p in forslag:
        if p["prioritet"] != forrige:
            linjer.append(f"\n{NAVN[p['prioritet']]}:")
            forrige = p["prioritet"]
        grad = f", grad {p['hoyeste_grad']}/5" if p["hoyeste_grad"] else ""
        linjer.append(f"  - {p['tiltak']} ({', '.join(p['koder'])}{grad}). {p['begrunnelse']}")
    return "\n".join(linjer).strip()


if __name__ == "__main__":
    demo = [
        {"kode": "CRL", "grad": 4}, {"kode": "DEB", "grad": 2},
        {"kode": "RSA", "grad": 3}, {"kode": "LCA", "grad": None},
        {"kode": "BAB", "grad": 5}, {"kode": "CRL", "grad": 3},
    ]
    print(tiltakstekst(demo))
