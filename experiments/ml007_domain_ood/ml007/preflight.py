"""Kontrakt for et manuelt kvalitetssikret ML-007-manifest.

Kontrollen validerer påstander i manifestet. Den utfører ikke OCR, bildehashing
eller pHash, og kan ikke bevise at en menneskelig attestasjon er korrekt.
"""

from __future__ import annotations

import re


def validate_manifest(records, domain_field):
    """Stopp ved ufullstendig proveniens eller mistenkt lekkasje.

    Uavklarte/ekskluderte rader må holdes utenfor manifestet for evaluering;
    de blir aldri automatisk konvertert til negative eksempler.
    """
    if domain_field not in {"camera", "material", "dimension", "company"}:
        raise ValueError("ugyldig domenefelt")
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError("manifestet er tomt")
    hashes, clusters, events = {}, {}, {}
    domains = set()
    for n, row in enumerate(records):
        if not isinstance(row, dict):
            raise ValueError(f"rad {n} må være et objekt")
        for key in ("event_id", "pipe_id", domain_field):
            value = row.get(key)
            if not isinstance(value, str) or not value.strip() or value.strip().casefold() in {"ukjent", "unknown", "uavklart", "none", "null", "n/a"}:
                raise ValueError(f"rad {n}: {key} mangler eller er ukjent")
        if row.get("qa_approved") is not True or row.get("physical_pipe_verified") is not True:
            raise ValueError(f"rad {n}: kvalitetssikring og fysisk rør må være bekreftet")
        if row.get("overlay_reviewed") is not True or row.get("duplicate_reviewed") is not True:
            raise ValueError(f"rad {n}: overlegg og duplikater må være gjennomgått")
        if row.get("label_status") not in {"positive", "confirmed_negative"}:
            raise ValueError(f"rad {n}: uavklart/ekskludert etikett er ikke evaluerbar")
        labels = row.get("labels")
        if not isinstance(labels, (list, tuple)) or len(labels) != 2 or any(type(v) is not int or v not in (0, 1) for v in labels):
            raise ValueError(f"rad {n}: TK og RE må begge være kjent binært")
        if (row["label_status"] == "confirmed_negative") != (sum(labels) == 0):
            raise ValueError(f"rad {n}: negativstatus samsvarer ikke med labels")
        digest = row.get("image_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise ValueError(f"rad {n}: ugyldig bildehash")
        pipe, event, domain = row["pipe_id"].strip(), row["event_id"].strip(), row[domain_field].strip()
        identity = (pipe, domain, tuple(labels))
        if event in events and events[event] != identity:
            raise ValueError(f"hendelse {event} har motstridende rør, domene eller etikett")
        events[event] = identity
        digest = digest.lower()
        if digest in hashes and hashes[digest] != (pipe, event):
            raise ValueError("eksakt bildehash knyttet til flere rør eller hendelser")
        hashes[digest] = (pipe, event)
        cluster = row.get("duplicate_cluster_id")
        if cluster is not None:
            if not isinstance(cluster, str) or not cluster.strip():
                raise ValueError("ugyldig duplikatklynge")
            if cluster in clusters and clusters[cluster] != (pipe, event):
                raise ValueError("duplikatklynge krysser rør eller hendelse")
            clusters[cluster] = (pipe, event)
        domains.add(domain)
    if len(domains) < 2:
        raise ValueError("LODO krever minst to dokumenterte domener")
    return {"images": len(records), "events": len(events), "pipes": len({row["pipe_id"].strip() for row in records}),
            "domains": len(domains), "domain_field": domain_field,
            "note": "Manifestpåstander må bekreftes mot kilde, duplikataudit og manuell gjennomgang."}
