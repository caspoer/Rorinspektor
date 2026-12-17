"""Fail-closed, physical-pipe-grouped leave-one-domain-out splits.

Rows may represent frames of an event. Every row sharing an event or a pipe
stays together. Proportions refer to pipe counts, never frame counts.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict


_UNKNOWN = {"unknown", "ukjent", "uavklart", "unresolved", "none", "null", "n/a", "na"}


def _identity(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty, documented string")
    value = value.strip()
    if value.casefold() in _UNKNOWN:
        raise ValueError(f"{name} is unknown: {value!r}")
    return value


def _fraction(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value < 1:
        raise ValueError(f"{name} must be strictly between 0 and 1")
    return float(value)


def _partition(groups, fraction, rng):
    groups = sorted(groups)
    if len(groups) < 2:
        raise ValueError("At least two independent pipes are required on each side of a LODO fold")
    rng.shuffle(groups)
    count = max(1, min(len(groups) - 1, int(round(len(groups) * fraction))))
    return set(groups[count:]), set(groups[:count])


def lodo_split(records, domain_field, holdout_domain, *, seed=0, validation_fraction=0.2, test_fraction=0.5):
    """Return train/validation/adapt/test rows, disjoint by physical pipe.

    The target domain is divided into an adaptation pool and a *separate* test
    pool. This function selects no adaptation budget and uses no labels. A
    pipe spanning the holdout and source domains cannot form a valid fold.
    Group IDs must already be verified physical-pipe IDs; this function cannot
    establish provenance or detect duplicate pipes assigned different IDs.
    """
    domain_field = _identity(domain_field, "domain_field")
    holdout_domain = _identity(holdout_domain, "holdout_domain")
    validation_fraction = _fraction(validation_fraction, "validation_fraction")
    test_fraction = _fraction(test_fraction, "test_fraction")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError("records must be a nonempty list or tuple")

    pipe_domains = defaultdict(set)
    event_identities = {}
    normalized = []
    for i, row in enumerate(records):
        if not isinstance(row, dict):
            raise ValueError(f"record {i} must be a mapping")
        event = _identity(row.get("event_id"), f"record {i} event_id")
        pipe = _identity(row.get("pipe_id"), f"record {i} pipe_id")
        domain = _identity(row.get(domain_field), f"record {i} {domain_field}")
        identity = (pipe, domain)
        if event in event_identities and event_identities[event] != identity:
            raise ValueError(f"event {event!r} maps to multiple pipes or domains")
        event_identities[event] = identity
        pipe_domains[pipe].add(domain)
        normalized.append((row, pipe))

    mixed = sorted(pipe for pipe, domains in pipe_domains.items() if holdout_domain in domains and len(domains) > 1)
    if mixed:
        raise ValueError(f"physical pipes cross source and holdout domain: {mixed}")
    target = {pipe for pipe, domains in pipe_domains.items() if holdout_domain in domains}
    source = set(pipe_domains) - target
    rng = random.Random(seed)
    train, validation = _partition(source, validation_fraction, rng)
    adapt, test = _partition(target, test_fraction, rng)
    role_by_pipe = {pipe: role for role, pipes in (("train", train), ("validation", validation), ("adapt", adapt), ("test", test)) for pipe in pipes}
    result = {role: [] for role in ("train", "validation", "adapt", "test")}
    for row, pipe in normalized:
        result[role_by_pipe[pipe]].append(row)
    return result


def lodo_folds(records, domain_field, *, seed=0, validation_fraction=0.2, test_fraction=0.5):
    """Lag én gruppeisolert fold for hver dokumentert domeneverdi.

    En ugyldig fold gir feil for hele forespørselen. Caller må eksplisitt
    rapportere og begrunne domener som er for små eller krysser rørgrenser.
    """
    domain_field = _identity(domain_field, "domain_field")
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError("records must be a nonempty list or tuple")
    domains = sorted({_identity(row.get(domain_field), domain_field) if isinstance(row, dict)
                      else _identity(None, "record") for row in records})
    if len(domains) < 2:
        raise ValueError("LODO requires at least two distinct domains")
    return {domain: lodo_split(records, domain_field, domain, seed=seed,
                               validation_fraction=validation_fraction,
                               test_fraction=test_fraction)
            for domain in domains}
