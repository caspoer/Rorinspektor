"""Velg kvalitetssikrede, unike hendelser fra en allerede isolert tilpasningspool."""

from __future__ import annotations

import random


def select_nested_events(records, budgets=(25, 50, 100, 200, 500), *, seed=0):
    """Returner nestede hendelsesutvalg; utilstrekkelig budsjett blir None.

    Records må allerede være valgt utelukkende fra adapt-rollen og manuelt
    kvalitetssikret. Flere bilder for én hendelse gir ikke flere hendelser.
    Denne funksjonen tilpasser ingen modell og ser ikke testsettet.
    """
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed må være et heltall")
    if not budgets or any(not isinstance(n, int) or isinstance(n, bool) or n <= 0 for n in budgets):
        raise ValueError("budsjett må være positive heltall")
    if len(set(budgets)) != len(budgets):
        raise ValueError("dupliserte budsjetter")
    events = {}
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("hver rad må være et objekt")
        event, pipe = row.get("event_id"), row.get("pipe_id")
        if not isinstance(event, str) or not event.strip() or not isinstance(pipe, str) or not pipe.strip():
            raise ValueError("hendelses- og rør-ID må være ikke-tomme strenger")
        if row.get("qa_approved") is not True:
            raise ValueError("alle tilpasningshendelser må være kvalitetssikret")
        if row.get("role") != "adapt":
            raise ValueError("bare adapt-rader kan velges")
        if event in events and events[event] != pipe:
            raise ValueError("hendelse har motstridende rør-ID")
        events[event] = pipe
    ordered = sorted(events)
    random.Random(seed).shuffle(ordered)
    return {n: ordered[:n] if len(ordered) >= n else None for n in budgets}
