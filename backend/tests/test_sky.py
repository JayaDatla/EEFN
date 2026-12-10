"""Sky finder-chart cache: no network in tests; a missing image is reported, never fabricated."""
import json
import os

import pytest
from fastapi.testclient import TestClient

from app.science import sky
from main import app

client = TestClient(app)


@pytest.fixture()
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(sky, "CACHE_DIR", str(tmp_path))
    return tmp_path


def test_survey_coverage_hints_by_declination():
    assert sky.survey_available("dss2", -80.0) and sky.survey_available("dss2", 80.0)
    assert sky.survey_available("ps1", 10.0) and not sky.survey_available("ps1", -35.0)
    assert sky.survey_available("skymapper", -40.0) and not sky.survey_available("skymapper", 30.0)
    assert not sky.survey_available("nonsense", 0.0)


def test_surveys_are_ordered_newest_first_with_dss2_as_the_fallback():
    assert list(sky.SURVEYS)[0] == "ls" and list(sky.SURVEYS)[-1] == sky.FALLBACK == "dss2"
    assert sky.RECENT == ["ls", "skymapper", "decaps", "ps1"]


def test_sky_info_reports_missing_files_honestly(cache):
    info = sky.sky_info(123, 100.0, 10.0)
    assert info["surveys"]["dss2"]["available"] is False and info["surveys"]["dss2"]["reason"] == "not downloaded yet"
    assert info["latest"] is None
    assert info["gaia"] is None and info["tess_pixel_arcsec"] == 21.0
    south = sky.sky_info(123, 100.0, -40.0)
    assert south["surveys"]["ps1"]["available"] is False and "does not cover" in south["surveys"]["ps1"]["reason"]


def test_sky_info_sees_cached_files(cache):
    os.makedirs(sky._dir(5), exist_ok=True)
    open(sky.image_path(5, "dss2"), "wb").write(b"x" * 2000)
    json.dump({"sources": [], "n_sources": 0}, open(sky.meta_path(5), "w"))
    info = sky.sky_info(5, 100.0, 10.0)
    assert info["surveys"]["dss2"]["available"] and info["surveys"]["dss2"]["url"] == "/api/v1/sky/5/dss2.jpg"
    assert info["latest"] == "dss2"
    assert info["gaia"]["n_sources"] == 0


def test_fetch_image_rejects_a_bad_response(cache, monkeypatch):
    class Resp:
        headers = {"content-type": "text/html"}
        content = b"<html>error</html>"
        def raise_for_status(self): pass
    monkeypatch.setattr(sky.requests, "get", lambda *a, **k: Resp())
    with pytest.raises(ValueError):
        sky.fetch_image(9, 100.0, 10.0, "dss2")
    assert not os.path.exists(sky.image_path(9, "dss2"))


def test_fetch_neighbours_marks_the_target_and_caches(cache, monkeypatch):
    payload = {"metadata": [{"name": n} for n in ("source_id", "ra", "dec", "phot_g_mean_mag", "parallax", "pmra", "pmdec")],
               "data": [[111, 100.0001, 10.0, 11.0, 2.0, 1.0, 1.0], [222, 100.01, 10.01, 15.0, 1.0, 0.0, 0.0]]}
    calls = []
    class Resp:
        def raise_for_status(self): pass
        def json(self): return payload
    monkeypatch.setattr(sky.requests, "post", lambda *a, **k: calls.append(1) or Resp())
    meta = sky.fetch_neighbours(7, 100.0, 10.0)
    assert meta["target_source_id"] == "111" and meta["sources"][0]["is_target"] and not meta["sources"][1]["is_target"]
    sky.fetch_neighbours(7, 100.0, 10.0)          # second call is served from the cache
    assert len(calls) == 1


def test_fetch_neighbours_marks_no_target_when_nothing_is_close(cache, monkeypatch):
    payload = {"metadata": [{"name": n} for n in ("source_id", "ra", "dec", "phot_g_mean_mag", "parallax", "pmra", "pmdec")],
               "data": [[333, 100.02, 10.02, 12.0, 1.0, 0.0, 0.0]]}
    class Resp:
        def raise_for_status(self): pass
        def json(self): return payload
    monkeypatch.setattr(sky.requests, "post", lambda *a, **k: Resp())
    assert sky.fetch_neighbours(8, 100.0, 10.0)["target_source_id"] is None


def test_endpoints_404_cleanly():
    assert client.get("/api/v1/sky/1/evil.jpg").status_code == 404
    assert client.get("/api/v1/sky/1/dss2.jpg").status_code == 404
    assert client.get("/api/v1/candidates/99999.99/sky").status_code == 404


def test_candidate_sky_endpoint_reads_the_cache_only():
    rows = client.get("/api/v1/candidates", params={"limit": 1}).json()
    if not rows:
        pytest.skip("empty database")
    r = client.get(f"/api/v1/candidates/{rows[0]['toi_id']}/sky")
    assert r.status_code == 200
    d = r.json()
    assert set(d["surveys"]) == set(sky.SURVEYS) and d["scale_arcsec_per_px"] == 0.75 and "latest" in d


def _jpeg(kind):
    import io
    import random
    from PIL import Image
    if kind == "white":
        im = Image.new("RGB", (400, 400), (255, 255, 255))
    else:
        random.seed(1)
        im = Image.new("RGB", (400, 400))
        im.putdata([(random.randint(0, 60),) * 3 for _ in range(400 * 400)])
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def test_blank_images_are_detected_and_real_ones_are_not():
    assert sky.is_blank(_jpeg("white")) is True
    assert sky.is_blank(_jpeg("sky")) is False


def _resp(content):
    class R:
        headers = {"content-type": "image/jpeg"}
        def raise_for_status(self): pass
    r = R()
    r.content = content
    return r


def test_a_blank_survey_is_marked_none_and_never_stored_as_an_image(cache, monkeypatch):
    monkeypatch.setattr(sky.requests, "get", lambda *a, **k: _resp(_jpeg("white")))
    assert sky.fetch_image(21, 100.0, -40.0, "skymapper") == "none"
    assert not os.path.exists(sky.image_path(21, "skymapper")) and os.path.exists(sky.none_path(21, "skymapper"))
    assert sky.fetch_image(21, 100.0, -40.0, "skymapper") == "none"       # decided: no second request
    assert sky.sky_info(21, 100.0, -40.0)["surveys"]["skymapper"]["reason"] == "no coverage at this position"


def test_latest_is_the_newest_cached_survey(cache):
    os.makedirs(sky._dir(30), exist_ok=True)
    for sv in ("dss2", "ps1"):
        open(sky.image_path(30, sv), "wb").write(_jpeg("sky"))
    assert sky.latest_survey(30) == "ps1"
    open(sky.image_path(30, "ls"), "wb").write(_jpeg("sky"))
    assert sky.latest_survey(30) == "ls"


def test_fetch_all_stops_at_the_first_real_image_and_always_gets_dss2(cache, monkeypatch):
    asked = []

    def fake_get(url, params=None, **k):
        asked.append(params["hips"].split("/")[-1] if "DR" not in params["hips"] else params["hips"])
        # Legacy has no coverage (blank); SkyMapper has data
        return _resp(_jpeg("white") if "Legacy" in params["hips"] else _jpeg("sky"))
    monkeypatch.setattr(sky.requests, "get", fake_get)
    monkeypatch.setattr(sky, "fetch_neighbours", lambda *a, **k: {"sources": []})
    out = sky.fetch_all(40, 100.0, -40.0, retries=0)
    assert out["images"]["ls"] == "none" and out["images"]["skymapper"] == "downloaded"
    assert "decaps" not in out["images"] and "ps1" not in out["images"]          # stopped at the first real one
    assert out["images"]["dss2"] == "downloaded" and out["latest"] == "skymapper" and not out["errors"]


def test_a_failed_newer_survey_does_not_silently_fall_back_to_an_older_one(cache, monkeypatch):
    def boom(*a, **k):
        raise sky.requests.ConnectionError("down")
    monkeypatch.setattr(sky.requests, "get", boom)
    monkeypatch.setattr(sky, "fetch_neighbours", lambda *a, **k: {"sources": []})
    out = sky.fetch_all(41, 100.0, 10.0, retries=0, pause=0)
    assert any(e.startswith("ls:") for e in out["errors"]) and "ps1" not in out["images"]
    assert out["latest"] is None


def test_is_complete_and_coverage_report(cache):
    # tic 50: legacy none-marker, skymapper image, dss2 and neighbours cached -> complete, latest = skymapper
    os.makedirs(sky._dir(50), exist_ok=True)
    open(sky.none_path(50, "ls"), "wb").write(b"x")
    open(sky.image_path(50, "skymapper"), "wb").write(_jpeg("sky"))
    open(sky.image_path(50, "dss2"), "wb").write(_jpeg("sky"))
    json.dump({"sources": []}, open(sky.meta_path(50), "w"))
    assert sky.is_complete(50, -40.0) is True
    # tic 51: only dss2 + neighbours; newer surveys never asked -> not complete, but it has an image
    os.makedirs(sky._dir(51), exist_ok=True)
    open(sky.image_path(51, "dss2"), "wb").write(_jpeg("sky"))
    json.dump({"sources": []}, open(sky.meta_path(51), "w"))
    assert sky.is_complete(51, 10.0) is False
    rep = sky.coverage_report([(1.01, 50, -40.0), (2.01, 51, 10.0), (3.01, 52, 10.0)])
    assert rep["n_candidates"] == 3 and rep["with_image"] == 2 and rep["missing_image"] == [3.01]
    assert rep["newest_search_unfinished"] == [2.01] and rep["all_have_an_image"] is False
    assert rep["latest_survey_counts"] == {"skymapper": 1, "dss2": 1}


def test_coverage_endpoint_covers_every_candidate():
    d = client.get("/api/v1/sky/coverage").json()
    total = len(client.get("/api/v1/candidates", params={"limit": 500}).json())
    assert d["n_candidates"] >= total and "missing_image" in d and "latest_survey_counts" in d


def test_sky_grid_has_one_row_per_candidate_with_position_and_image_url():
    d = client.get("/api/v1/sky/grid").json()
    total = client.get("/api/v1/sky/coverage").json()["n_candidates"]
    assert d["n"] == len(d["items"]) == total
    assert d["with_image"] == sum(1 for i in d["items"] if i["image_url"])
    for i in d["items"][:50]:
        assert {"toi_id", "pl_name", "ra", "dec", "radius", "period", "type_label", "checks_flagged", "survey"} <= set(i)
        if i["image_url"]:
            assert i["image_url"].endswith(f"/{i['tic_id']}/{i['survey']}.jpg")
