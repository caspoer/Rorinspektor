"""Isolert finjustering av kopier av lineære TK/RE-hoder på fryste features.

Ingen kall gjøres ved import. Readiness er påstander fra caller, ikke bevis for
at datasettets frysegater faktisk er bestått eller at proveniens er korrekt.
Funksjonene skriver ingen filer og bruker ikke test- eller valideringsdata.
"""
from __future__ import annotations

import re
import numpy as np

_MODELS = {"dinov2", "resnet50"}
_REQUIRED_GATES = ("ready_for_full_training", "dataset_freeze_passed", "manual_overlay_approved",
                   "physical_pipe_approved", "duplicate_review_approved", "mask_box_approved")
_UNKNOWN = {"unknown", "ukjent", "uavklart", "none", "null", "n/a"}


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-fA-F0-9]{64}", value) is not None


def validate_readiness(readiness, *, source_fingerprint, preprocessing_fingerprint, allow_training=False):
    """Avvis manglende eksplisitte attestasjoner og identiteter; beviser dem ikke."""
    if allow_training is not True:
        raise ValueError("eksplisitt tillatelse til trening mangler")
    if not isinstance(readiness, dict) or any(readiness.get(gate) is not True for gate in _REQUIRED_GATES):
        raise ValueError("readiness/frysegater mangler eller er ikke godkjent")
    if readiness.get("taxonomy_version") != "fp-tk-re-v1":
        raise ValueError("feil taksonomi")
    for key, expected in (("source_fingerprint", source_fingerprint),
                          ("preprocessing_fingerprint", preprocessing_fingerprint)):
        actual = readiness.get(key)
        if not _sha(actual) or not _sha(expected) or actual.lower() != expected.lower():
            raise ValueError(f"{key} mangler eller samsvarer ikke")
    for key in ("reviewer", "approved_at"):
        if not isinstance(readiness.get(key), str) or not readiness[key].strip():
            raise ValueError(f"readiness mangler {key}")
    return True


def copy_head(head):
    """Returner frakoblet kopi av kildehodet: weights [feature, TK/RE], bias [TK/RE]."""
    if not isinstance(head, dict) or set(head) != {"weights", "bias"}:
        raise ValueError("head må inneholde weights og bias")
    w, b = np.asarray(head["weights"], dtype=np.float64), np.asarray(head["bias"], dtype=np.float64)
    if w.ndim != 2 or w.shape[0] < 1 or w.shape[1] != 2 or b.shape != (2,):
        raise ValueError("head må ha [features, 2] weights og [2] bias")
    if not np.isfinite(w).all() or not np.isfinite(b).all():
        raise ValueError("head inneholder ikke-endelige parametre")
    return {"weights": w.copy(), "bias": b.copy()}


def predict_probabilities(head, embeddings):
    """Anvend et fast hode på en features-matrise uten å endre inngangene."""
    fixed = copy_head(head)
    x = np.asarray(embeddings, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != fixed["weights"].shape[0] or not len(x) or not np.isfinite(x).all():
        raise ValueError("embeddings må være endelige [hendelser, features]")
    logits = x @ fixed["weights"] + fixed["bias"]
    if not np.isfinite(logits).all():
        raise ValueError("ikke-endelige logits")
    return 1.0 / (1.0 + np.exp(-np.clip(logits, -709, 709)))


def validate_adaptation_records(records, model, feature_dim):
    """Les bare QA-godkjente adapt-rader med én rad per selvstendig hendelse."""
    if model not in _MODELS or not isinstance(feature_dim, int) or isinstance(feature_dim, bool) or feature_dim < 1:
        raise ValueError("ugyldig modell eller feature-dimensjon")
    if not isinstance(records, (list, tuple)) or not records:
        raise ValueError("adapt-hendelser mangler")
    xs, ys, events, hashes, clusters = [], [], set(), set(), set()
    for row in records:
        if not isinstance(row, dict) or row.get("role") != "adapt":
            raise ValueError("bare eksplisitte adapt-rader kan brukes")
        if any(row.get(key) is not True for key in ("qa_approved", "physical_pipe_verified", "overlay_reviewed", "duplicate_reviewed")):
            raise ValueError("manuell kvalitetssikring mangler")
        for key in ("event_id", "pipe_id"):
            val = row.get(key)
            if not isinstance(val, str) or not val.strip() or val.strip().casefold() in _UNKNOWN:
                raise ValueError(f"ugyldig {key}")
        event = row["event_id"].strip()
        if event in events:
            raise ValueError("flere rader for samme hendelse")
        events.add(event)
        digest = row.get("image_sha256")
        if not _sha(digest) or digest.lower() in hashes:
            raise ValueError("ugyldig eller duplisert bildehash i tilpasningsutvalget")
        hashes.add(digest.lower())
        cluster = row.get("duplicate_cluster_id")
        if cluster is not None:
            if not isinstance(cluster, str) or not cluster.strip() or cluster.strip() in clusters:
                raise ValueError("ugyldig eller duplisert duplikatklynge i tilpasningsutvalget")
            clusters.add(cluster.strip())
        labels = row.get("labels")
        if not isinstance(labels, (list, tuple)) or len(labels) != 2 or any(type(v) is not int or v not in (0, 1) for v in labels):
            raise ValueError("begge klasseetiketter må være observerte binære verdier")
        if row.get("label_status") not in {"positive", "confirmed_negative"} or ((row["label_status"] == "confirmed_negative") != (sum(labels) == 0)):
            raise ValueError("uavklart, ekskludert eller motstridende etikett")
        embeddings = row.get("embeddings")
        if not isinstance(embeddings, dict) or model not in embeddings:
            raise ValueError("fryste embeddings mangler")
        x = np.asarray(embeddings[model], dtype=np.float64)
        if x.shape != (feature_dim,) or not np.isfinite(x).all():
            raise ValueError("ugyldige embeddings")
        xs.append(x.copy())
        ys.append(labels)
    return np.stack(xs), np.asarray(ys, dtype=np.float64)


def adapt_linear_head(initial_head, records, model, *, readiness, source_fingerprint,
                      preprocessing_fingerprint, allow_training=False, seed=0,
                      epochs=20, learning_rate=0.001, batch_size=16, l2=0.0):
    """Tren en ny kopi av hodet på kun adapt-features; optimaliseringsbanen er utestet.

    Caller må selv etablere at readiness og fingerprint gjelder de aktuelle
    dataene og at rør, duplikater, overlegg og testisolasjon er godkjent. Ingen
    testdata/holdout sendes inn. Trening må ikke startes før frysegatene er bestått.
    """
    validate_readiness(readiness, source_fingerprint=source_fingerprint,
                       preprocessing_fingerprint=preprocessing_fingerprint, allow_training=allow_training)
    head = copy_head(initial_head)
    x, y = validate_adaptation_records(records, model, head["weights"].shape[0])
    if type(seed) is not int or type(epochs) is not int or epochs < 1 or type(batch_size) is not int or batch_size < 1:
        raise ValueError("ugyldig seed, epochs eller batch_size")
    if isinstance(learning_rate, bool) or isinstance(l2, bool) or not np.isfinite([learning_rate, l2]).all() or learning_rate <= 0 or l2 < 0:
        raise ValueError("ugyldig learning rate eller L2")
    rng = np.random.default_rng(seed)
    w, b = head["weights"], head["bias"]
    for _ in range(epochs):
        order = rng.permutation(len(x))
        for start in range(0, len(x), batch_size):
            ids = order[start:start + batch_size]
            scores = x[ids] @ w + b
            if not np.isfinite(scores).all():
                raise ValueError("ikke-endelig logits under tilpasning")
            pred = 1.0 / (1.0 + np.exp(-np.clip(scores, -709, 709)))
            # BCE mean over samples and independent labels.
            error = (pred - y[ids]) / (len(ids) * 2)
            w -= learning_rate * (x[ids].T @ error + l2 * w)
            b -= learning_rate * error.sum(axis=0)
            if not np.isfinite(w).all() or not np.isfinite(b).all():
                raise ValueError("ikke-endelige hodeparametre under tilpasning")
    return head


def make_linear_head_factory(initial_heads, *, readiness, source_fingerprint,
                             preprocessing_fingerprint, allow_training=False,
                             epochs=20, learning_rate=0.001, batch_size=16, l2=0.0):
    """Lag en adapter for learning_curves uten å trene under konstruksjon.

    factory(adapt_rows, seed=..., budget=...) tilpasser nye hodekopier når den
    kalles. Den resulterende predict-funksjonen mottar bare event-ID/features.
    Caller er ansvarlig for kildehodenes proveniens og readiness-påstandene.
    """
    validate_readiness(readiness, source_fingerprint=source_fingerprint,
                       preprocessing_fingerprint=preprocessing_fingerprint, allow_training=allow_training)
    if not isinstance(initial_heads, dict) or set(initial_heads) != _MODELS:
        raise ValueError("to separate kildehoder kreves")
    original = {model: copy_head(initial_heads[model]) for model in _MODELS}
    # Keep our own gate copy; caller cannot flip approvals after construction.
    gate = dict(readiness)

    def predictor_for(heads):
        def predict(evaluation_inputs):
            if not isinstance(evaluation_inputs, (list, tuple)) or not evaluation_inputs:
                raise ValueError("evalueringsfeatures mangler")
            ids, matrices = [], {model: [] for model in _MODELS}
            for row in evaluation_inputs:
                if not isinstance(row, dict) or set(row) != {"event_id", "embeddings"}:
                    raise ValueError("predict mottar bare event_id og embeddings")
                event = row["event_id"]
                if not isinstance(event, str) or not event.strip() or event.strip() in ids:
                    raise ValueError("ugyldig eller duplisert event_id")
                if not isinstance(row["embeddings"], dict) or set(row["embeddings"]) != _MODELS:
                    raise ValueError("begge modellers embeddings kreves")
                ids.append(event.strip())
                for model in _MODELS:
                    matrices[model].append(row["embeddings"][model])
            predictions = {model: predict_probabilities(heads[model], matrices[model]) for model in _MODELS}
            return {event: {model: predictions[model][i].tolist() for model in sorted(_MODELS)}
                    for i, event in enumerate(ids)}

        return predict

    def factory(selected_adapt_rows, *, seed, budget):
        if type(budget) is not int or budget < 1 or not isinstance(selected_adapt_rows, (list, tuple)) or len(selected_adapt_rows) != budget:
            raise ValueError("budsjett må samsvare med antall hendelser")
        heads = {model: adapt_linear_head(original[model], selected_adapt_rows, model,
                 readiness=gate, source_fingerprint=source_fingerprint,
                 preprocessing_fingerprint=preprocessing_fingerprint, allow_training=allow_training,
                 seed=seed, epochs=epochs, learning_rate=learning_rate, batch_size=batch_size, l2=l2)
                 for model in sorted(_MODELS)}
        return predictor_for(heads)

    # Linear factories expose fixed source-head predictions so the orchestrator
    # can reject a baseline that belongs to a different model before training.
    factory.predict_baseline = predictor_for(original)
    return factory
