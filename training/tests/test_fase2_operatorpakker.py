"""Tester for fase2_operatorpakker. Alle koder (ZZ9xxx) og stier er oppdiktet."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("fase2", ROOT / "training" / "fase2_operatorpakker.py")
fase2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fase2)

UR_COLUMNS = ["run", "review_id", "group", "origin", "path", "orig_cx", "orig_cy", "orig_w", "orig_h",
              "initial_decision", "verify_verdict_v1", "post_check_decision", "post_check_reason",
              "proposed_new_class", "proposed_new_bbox", "user_final_decision", "user_new_class", "user_new_bbox",
              "user_note"]
BOX_COLUMNS = ["review_id", "inspection_group", "source_path", "origin", "cx", "cy", "w", "h", "area",
               "neighbor_paths"]


def write(path: Path, columns: list[str], rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})
    return path


def image(path: Path, shade: int) -> None:
    data = np.full((120, 160, 3), shade, dtype=np.uint8)
    cv2.rectangle(data, (10 + shade % 40, 10), (60, 60), (255 - shade, 30, 90), -1)
    assert cv2.imwrite(str(path), data)


@pytest.fixture()
def sources(tmp_path):
    images = tmp_path / "bilder"
    images.mkdir()
    stems = {
        "a1": "ZZ9001_aa_01", "a2": "ZZ9002_aa_02", "d1": "ZZ9003_aa_03", "d2": "ZZ9004_aa_04",
        "d3": "ZZ9005_aa_05", "n1": "ZZ9006_aa_06", "n2": "ZZ9007_aa_07", "n3": "ZZ9008_aa_08",
        "nb": "ZZ9004_aa_09",
    }
    for i, stem in enumerate(stems.values()):
        image(images / f"{stem}.jpg", 40 + 20 * i)
    win = "D:\\oppdiktet\\images\\"  # finnes ikke; bildet må finnes via --bilderot

    def box(stem, idx, group, cx=0.5, cy=0.5, w=0.2, h=0.2, neighbors=""):
        return {"review_id": f"{stem}#B{idx}", "inspection_group": group, "source_path": f"{win}{stem}.jpg",
                "origin": "oppdiktet", "cx": cx, "cy": cy, "w": w, "h": h, "area": w * h,
                "neighbor_paths": neighbors}

    tk_boxes = [box(stems["a1"], 1, "ZZ9001"), box(stems["a2"], 1, "ZZ9002"), box(stems["d1"], 1, "ZZ9003")]
    re_boxes = [box(stems["d2"], 1, "ZZ9004", neighbors=f"{win}{stems['nb']}.jpg"),
                box(stems["d2"], 2, "ZZ9004", cx=0.2, cy=0.2, w=0.1, h=0.1),
                box(stems["d3"], 1, "ZZ9005", w=0.95)]

    def ur(run, stem, reason="OTHER: oppdiktet"):
        return {"run": run, "review_id": f"{stem}#B1", "group": stem[:6], "origin": "oppdiktet",
                "path": f"{win}{stem}.jpg", "post_check_decision": "USER_REVIEW", "post_check_reason": reason}

    files = {
        "user_review": write(tmp_path / "ur.csv", UR_COLUMNS, [
            ur("TK", stems["a1"]), ur("TK", stems["a2"]), ur("TK", stems["d1"]),
            ur("RE", stems["d2"], "TEMPORAL_CONTEXT_NEEDED: oppdiktet"), ur("RE", stems["d3"])]),
        "tk_boxes": write(tmp_path / "tk.csv", BOX_COLUMNS, tk_boxes),
        "re_boxes": write(tmp_path / "re.csv", BOX_COLUMNS, re_boxes),
        "claude_tk": write(tmp_path / "claude.csv", ["run", "review_id", "group", "claude_forslag",
                                                     "claude_begrunnelse", "claude_ny_bbox_cx_cy_w_h"], [
            {"run": "TK", "review_id": f"{stems['a1']}#B1", "group": "ZZ9001", "claude_forslag": "USER_REVIEW + ADJUST",
             "claude_begrunnelse": "oppdiktet", "claude_ny_bbox_cx_cy_w_h": "0.4;0.4;0.1;0.1"},
            {"run": "TK", "review_id": f"{stems['a2']}#B1", "group": "ZZ9002", "claude_forslag": "EXCLUDE",
             "claude_begrunnelse": "oppdiktet", "claude_ny_bbox_cx_cy_w_h": ""}]),
        "tk_priority": write(tmp_path / "prio.csv", ["prioritet", "review_id"],
                             [{"prioritet": "1", "review_id": f"{stems['d1']}#B1"}]),
        "candidate_negative": write(tmp_path / "neg.csv", ["stem", "group", "run", "origin", "image_path", "status",
                                                           "evidence"], [
            {"stem": stems[k], "group": stems[k][:6], "run": "TK", "origin": "oppdiktet",
             "image_path": f"{win}{stems[k]}.jpg", "status": "CANDIDATE_NEGATIVE", "evidence": "oppdiktet"}
            for k in ("n1", "n2", "n3")]),
        "negative_round1": write(tmp_path / "runde1.csv", ["review_id_or_stem", "group"],
                                 [{"review_id_or_stem": stems["n2"], "group": "ZZ9007"}]),
    }
    baseline = tmp_path / "grunnlinje.json"
    baseline.write_text(json.dumps({
        "class_counts": {"stikkledning": 3, "retningsendring": 48}, "confirmed_negatives_in_gate": 0,
        "splits": {"train": {"negatives": 0, "classes": {"stikkledning": 3, "retningsendring": 36}},
                   "val": {"negatives": 0, "classes": {"stikkledning": 0, "retningsendring": 10}},
                   "test": {"negatives": 0, "classes": {"stikkledning": 0, "retningsendring": 2}}}}),
        encoding="utf-8")
    return {"files": files, "images": images, "baseline": baseline, "stems": stems, "tmp": tmp_path}


def build(sources, out_name="pakker"):
    out = sources["tmp"] / out_name
    argv = ["bygg", "--ut", str(out), "--bilderot", str(sources["images"])]
    for name, path in sources["files"].items():
        argv += ["--kilde", f"{name}={path}"]
    assert fase2.main(argv) == 0
    return out


def tell(sources, out):
    return fase2.main(["tell", "--pakker", str(out), "--grunnlinje", str(sources["baseline"])])


def rows(out, package):
    return fase2.read_csv(out / fase2.PACKAGES[package] / fase2.DECISION_FILE)


def fill(out, package, updates: dict[str, dict], delimiter=","):
    path = out / fase2.PACKAGES[package] / fase2.DECISION_FILE
    data = fase2.read_csv(path)
    for row in data:
        row.update(updates.get(row["nr"], {}))
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(data[0]), delimiter=delimiter)
        writer.writeheader()
        writer.writerows(data)


def signed(**values):
    return {"vurdert_av": "operatør", "dato": "2026-12-22", **values}


def report(out):
    return json.loads((out / "telling.json").read_text(encoding="utf-8"))


def test_build_orders_packages_and_leaves_decisions_empty(sources):
    out = build(sources)
    a, c, d = rows(out, "A"), rows(out, "C"), rows(out, "D")
    assert [r["review_id"].split("#")[0] for r in a] == [sources["stems"]["a1"], sources["stems"]["a2"]]
    assert [(r["run"], r["stem"]) for r in d] == [("TK", "ZZ9003_aa_03"), ("RE", "ZZ9004_aa_04"),
                                                  ("RE", "ZZ9005_aa_05")]
    assert [(r["stem"], r["runde"]) for r in c] == [("ZZ9007_aa_07", "1"), ("ZZ9006_aa_06", "2"),
                                                    ("ZZ9008_aa_08", "2")]
    for row in a + d:
        assert all(row[col] == "" for col in fase2.BOX_DECISION_COLUMNS)
    for row in c:
        assert all(row[col] == "" for col in fase2.IMAGE_DECISION_COLUMNS)
    assert a[0]["forslag_boks"] == "0.400000;0.400000;0.100000;0.100000"
    assert d[1]["andre_bokser"] == "ZZ9004_aa_04#B2" and d[1]["naboer"] == "1"
    assert d[1]["kategori"] == "TEMPORAL_CONTEXT_NEEDED"
    for row in a + c + d:
        assert row["bilde_funnet"] == "JA"
        assert (out / fase2.PACKAGES[row["pakke"]] / row["kontaktark"]).is_file()
    manifest = json.loads((out / fase2.MANIFEST_FILE).read_text(encoding="utf-8"))
    assert all(len(e["bildeSha256"]) == 64 for p in manifest["pakker"].values() for e in p["rader"])
    assert set(manifest["kilder"]) == set(fase2.DEFAULT_SOURCES)


def test_build_refuses_non_empty_output_and_tracked_repo_path(sources, tmp_path):
    taken = tmp_path / "opptatt"
    taken.mkdir()
    (taken / "x.txt").write_text("x", encoding="utf-8")
    with pytest.raises(fase2.PackageError, match="ikke tom"):
        fase2.ensure_output_allowed(taken)
    with pytest.raises(fase2.PackageError, match="ignorerer den ikke"):
        fase2.ensure_output_allowed(ROOT / "training" / "fase2_test_ut_finnes_ikke")
    fase2.ensure_output_allowed(ROOT / ".codex_review" / "fase2_test_ut_finnes_ikke.local")


def test_build_rejects_proposal_outside_user_review(sources):
    path = sources["files"]["claude_tk"]
    path.write_text(path.read_text(encoding="utf-8").replace("ZZ9002_aa_02#B1", "ZZ9099_aa_99#B1"), encoding="utf-8")
    with pytest.raises(fase2.PackageError, match="finnes ikke i USER_REVIEW"):
        fase2.plan_rows(fase2.load_sources(sources["files"]))


def test_untouched_package_reproduces_baseline(sources):
    out = build(sources)
    assert tell(sources, out) == 0
    r = report(out)
    assert r["bilder"] == {"IKKE_VURDERT": 8}
    assert r["fpTkReV1"]["klasser"] == {"stikkledning": 3, "retningsendring": 48}
    assert r["fpTkReV1"]["mangler"]["TK_for_minimum"] == 17
    assert not r["fpTkReV1"]["bestatt"]


def test_decisions_are_counted_per_image_and_scope(sources):
    out = build(sources)
    fill(out, "A", {"1": signed(beslutning="CLAUDE_BOKS"),
                    "2": signed(beslutning="NO_FINDING", annen_tk_i_bildet="NEI", annen_re_i_bildet="NEI")})
    fill(out, "D", {"1": signed(beslutning="ADJUST", ny_boks="TEGNES"),
                    "2": signed(beslutning="KEEP", annen_tk_i_bildet="NEI"),
                    "3": signed(beslutning="NO_FINDING")})
    fill(out, "C", {"1": signed(beslutning="NEGATIVE", vurdert_for_tk="JA"),
                    "2": signed(beslutning="FUNN", bokser="TK:TEGNES|RB:0,3;0,3;0,1;0,1"),
                    "3": signed(beslutning="EXCLUDE")})
    assert tell(sources, out) == 0
    r = report(out)
    assert r["bilder"] == {"POSITIV": 2, "NEGATIV": 2, "VENTER_PA_BOKS": 2, "KANDIDAT_NEGATIV": 1, "EXCLUDE": 1}
    assert r["nyeBokserKlare"] == {"TK": 1, "RE": 1}
    assert r["nyeBokserVenterPaTegning"] == {"TK": 2}
    assert r["rbFsRegistrert"] == {"RB": 1}
    assert r["negative"] == {"fp-tk-re-v1": 1, "bareFpTkV1": 1, "reBilderVurdertForTk": 1}
    assert r["uavklartForTk"] == 0
    gate = r["fpTkReV1"]
    assert gate["klasser"] == {"stikkledning": 4, "retningsendring": 49} and gate["negative"] == 1
    assert r["fpTkV1"]["tkTotalt"] == 4 and r["fpTkV1"]["tkNegativeTotalt"] == 3


def test_projection_uses_server_split_rule(sources):
    out = build(sources)
    fill(out, "A", {"1": signed(beslutning="CLAUDE_BOKS")})
    assert tell(sources, out) == 0
    split = fase2.load_simulator().split_for_group("ZZ9001", fase2.BASELINE_SEED)
    baseline = {"train": 3, "val": 0, "test": 0}
    tk = {s: d["classes"]["stikkledning"] for s, d in report(out)["fpTkReV1"]["splitter"].items()}
    assert tk == {s: n + (1 if s == split else 0) for s, n in baseline.items()}


def test_no_finding_alone_is_never_negative(sources):
    out = build(sources)
    fill(out, "D", {"3": signed(beslutning="NO_FINDING", annen_tk_i_bildet="", annen_re_i_bildet="NEI")})
    assert tell(sources, out) == 0
    r = report(out)
    assert r["bilder"]["KANDIDAT_NEGATIV"] == 1 and r["fpTkReV1"]["negative"] == 0


def test_re_image_without_tk_check_is_unresolved_for_tk(sources):
    out = build(sources)
    fill(out, "D", {"2": signed(beslutning="KEEP")})
    assert tell(sources, out) == 0
    r = report(out)
    assert r["uavklartForTk"] == 1 and r["negative"]["reBilderVurdertForTk"] == 0


@pytest.mark.parametrize("package,update,message", [
    ("A", {"beslutning": "KEEP", "dato": "2026-12-22"}, "vurdert_av mangler"),
    ("A", signed(beslutning="KEEP", dato="22.12.2026"), "ÅÅÅÅ-MM-DD"),
    ("A", signed(beslutning="KEEP", ny_boks="0.5;0.5;0.1;0.1"), "skal være tomme"),
    ("A", signed(beslutning="GODKJENT"), "ukjent beslutning"),
    ("D", signed(beslutning="KEEP"), None),  # rad 3 har for bred originalboks
    ("A", signed(beslutning="ADJUST", ny_boks="0.5;0.5;0.95;0.2"), "boksporten"),
    ("A", signed(beslutning="RECLASS", ny_klasse="TK", ny_boks="TEGNES"), "annen enn TK"),
    ("C", signed(beslutning="NEGATIVE", vurdert_for_re="JA"), "vurdert_for_tk=JA"),
    ("C", signed(beslutning="FUNN", bokser="XX:TEGNES"), "KLASSE:cx"),
    ("A", {"annen_tk_i_bildet": "NEI"}, "beslutning mangler"),
])
def test_invalid_rows_are_rejected(sources, package, update, message):
    out = build(sources)
    target = "3" if (package == "D" and message is None) else "1"
    fill(out, package, {target: update})
    assert tell(sources, out) == 1
    text = (out / "telling.md").read_text(encoding="utf-8")
    assert "Telling avvist" in text
    assert (message or "boksporten") in text
    assert report(out)["gyldig"] is False


def test_claude_box_requires_a_proposal(sources):
    out = build(sources)
    fill(out, "A", {"2": signed(beslutning="CLAUDE_BOKS")})
    assert tell(sources, out) == 1
    assert "foreslått boks" in (out / "telling.md").read_text(encoding="utf-8")


def test_changed_identity_or_row_count_stops_the_count(sources):
    out = build(sources)
    fill(out, "D", {"1": {"gruppe": "ZZ9999"}})
    assert tell(sources, out) == 2
    out2 = build(sources, "pakker2")
    path = out2 / fase2.PACKAGES["C"] / fase2.DECISION_FILE
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    assert tell(sources, out2) == 2


def test_semicolon_csv_from_excel_is_read(sources):
    out = build(sources)
    fill(out, "A", {"1": signed(beslutning="CLAUDE_BOKS")}, delimiter=";")
    assert tell(sources, out) == 0
    assert report(out)["nyeBokserKlare"] == {"TK": 1}


def test_decision_on_row_without_image_is_rejected(sources):
    (sources["images"] / f"{sources['stems']['n1']}.jpg").unlink()
    out = build(sources)
    c = {r["stem"]: r for r in rows(out, "C")}
    assert c[sources["stems"]["n1"]]["bilde_funnet"] == "NEI"
    fill(out, "C", {c[sources["stems"]["n1"]]["nr"]: signed(beslutning="NEGATIVE", vurdert_for_tk="JA")})
    assert tell(sources, out) == 1
    assert "ble ikke funnet" in (out / "telling.md").read_text(encoding="utf-8")


def test_duplicate_images_fail_the_projection(sources):
    stems = sources["stems"]
    original = (sources["images"] / f"{stems['n1']}.jpg").read_bytes()
    (sources["images"] / f"{stems['n3']}.jpg").write_bytes(original)
    out = build(sources)
    fill(out, "C", {"2": signed(beslutning="NEGATIVE", vurdert_for_tk="JA", vurdert_for_re="JA"),
                    "3": signed(beslutning="NEGATIVE", vurdert_for_tk="JA", vurdert_for_re="JA")})
    assert tell(sources, out) == 0
    r = report(out)
    assert r["duplikater"] == 1
    assert any("bildefingeravtrykk" in e for e in r["fpTkReV1"]["feil"])


def test_zapit_siblings_are_found(tmp_path):
    folder = tmp_path / "zapit"
    folder.mkdir()
    for suffix in ("midt", "midt_pluss30s", "midt_minus30s"):
        image(folder / f"#ZZ9001_oppdiktet__abc__{suffix}.jpg", 50)
    finder = fase2.ImageFinder([])
    found = finder.siblings(folder / "#ZZ9001_oppdiktet__abc__midt.jpg")
    assert [p.name for p in found] == ["#ZZ9001_oppdiktet__abc__midt_minus30s.jpg",
                                       "#ZZ9001_oppdiktet__abc__midt_pluss30s.jpg"]


def test_other_tk_without_box_waits_for_drawing(sources):
    out = build(sources)
    fill(out, "D", {"2": signed(beslutning="KEEP", annen_tk_i_bildet="JA")})
    assert tell(sources, out) == 0
    r = report(out)
    assert r["bilder"]["VENTER_PA_BOKS"] == 1
    assert r["nyeBokserVenterPaTegning"] == {"TK": 1} and r["nyeBokserKlare"] == {}


def test_negative_with_boxes_is_rejected(sources):
    out = build(sources)
    fill(out, "C", {"1": signed(beslutning="NEGATIVE", vurdert_for_tk="JA", bokser="TK:TEGNES")})
    assert tell(sources, out) == 1
    assert "kan ikke ha bokser" in (out / "telling.md").read_text(encoding="utf-8")


def test_failed_build_leaves_no_folder(sources, monkeypatch):
    def broken(*_args, **_kwargs):
        raise fase2.PackageError("Bildet kan ikke leses: oppdiktet.jpg")

    monkeypatch.setattr(fase2, "render_box_sheet", broken)
    out = sources["tmp"] / "pakker"
    argv = ["bygg", "--ut", str(out), "--bilderot", str(sources["images"])]
    for name, path in sources["files"].items():
        argv += ["--kilde", f"{name}={path}"]
    assert fase2.main(argv) == 2
    assert not out.exists()
    assert not list(sources["tmp"].glob(".tmp-*"))


def add_user_review_row(sources, run, review_id, reason="OTHER: oppdiktet"):
    path = sources["files"]["user_review"]
    data = fase2.read_csv(path)
    template = dict(data[0])
    template.update({"run": run, "review_id": review_id, "post_check_reason": reason})
    write(path, UR_COLUMNS, data + [template])


def set_box(sources, name, review_id, **values):
    path = sources["files"][name]
    data = fase2.read_csv(path)
    for row in data:
        if row["review_id"] == review_id:
            row.update({k: str(v) for k, v in values.items()})
    write(path, BOX_COLUMNS, data)


def test_exclude_on_one_row_excludes_the_whole_image(sources):
    d2 = sources["stems"]["d2"]
    add_user_review_row(sources, "RE", f"{d2}#B2")
    out = build(sources)
    by_id = {r["review_id"]: r["nr"] for r in rows(out, "D")}
    fill(out, "D", {by_id[f"{d2}#B1"]: signed(beslutning="EXCLUDE")})  # #B2 står tom
    assert tell(sources, out) == 0
    r = report(out)
    assert r["bilder"]["EXCLUDE"] == 1 and "IKKE_FERDIG" not in r["bilder"]


# Kant-eksempelet fra gjennomgangen: venstre kant er nøyaktig 0 med kildens presisjon, men
# -0,0000005 etter avrunding til 6 desimaler.
EDGE_EXACT = (0.1234563, 0.5, 0.2469126, 0.2)
EDGE_ROUNDED = dict(cx=0.123456, cy=0.5, w=0.246913, h=0.2)


def test_keep_uses_source_precision_for_a_box_at_the_image_edge(sources, monkeypatch):
    d1 = sources["stems"]["d1"]
    set_box(sources, "tk_boxes", f"{d1}#B1", **EDGE_ROUNDED)
    monkeypatch.setattr(fase2, "full_precision_box",
                        lambda review_id, origin, run: EDGE_EXACT if review_id == f"{d1}#B1" else None)
    out = build(sources)
    row = next(r for r in rows(out, "D") if r["review_id"] == f"{d1}#B1")
    assert row["opprinnelig_boks"] == "0.1234563;0.5;0.2469126;0.2"
    manifest = json.loads((out / fase2.MANIFEST_FILE).read_text(encoding="utf-8"))
    entry = next(e for e in manifest["pakker"]["D"]["rader"] if e["review_id"] == f"{d1}#B1")
    assert entry["opprinneligBoksPresisjon"] == fase2.PRECISION_SOURCE
    fill(out, "D", {row["nr"]: signed(beslutning="KEEP")})
    assert tell(sources, out) == 0
    assert report(out)["nyeBokserKlare"] == {"TK": 1}


@pytest.mark.parametrize("source_box,precision", [(None, "6_desimaler"),
                                                   ((0.3, 0.5, 0.2, 0.2), "kilde_avviker")])
def test_keep_without_source_precision_explains_the_rounding(sources, monkeypatch, source_box, precision):
    d1 = sources["stems"]["d1"]
    set_box(sources, "tk_boxes", f"{d1}#B1", **EDGE_ROUNDED)
    monkeypatch.setattr(fase2, "full_precision_box", lambda review_id, origin, run: source_box)
    out = build(sources)
    row = next(r for r in rows(out, "D") if r["review_id"] == f"{d1}#B1")
    assert row["opprinnelig_boks"] == "0.123456;0.5;0.246913;0.2"
    manifest = json.loads((out / fase2.MANIFEST_FILE).read_text(encoding="utf-8"))
    assert next(e for e in manifest["pakker"]["D"]["rader"]
                if e["review_id"] == f"{d1}#B1")["opprinneligBoksPresisjon"] == precision
    fill(out, "D", {row["nr"]: signed(beslutning="KEEP")})
    assert tell(sources, out) == 1
    assert "bare 6 desimaler" in (out / "telling.md").read_text(encoding="utf-8")


def test_changed_original_box_stops_the_count(sources, capsys):
    out = build(sources)
    fill(out, "D", {"1": {"opprinnelig_boks": "0.5;0.5;0.3;0.3"}})
    assert tell(sources, out) == 2
    assert "kolonnen opprinnelig_boks er endret" in capsys.readouterr().err
