"""Planet types are conventional definitions: rule-based, never defaulting an unknown input to a class."""
from fastapi.testclient import TestClient

from app.science.planet_types import SIZE_CLASSES, classify, size_class, teq_from_insolation, thermal_class
from main import app

client = TestClient(app)


def test_size_edges_are_half_open_and_cover_the_range():
    assert size_class(1.0)["key"] == "earth_size"
    assert size_class(1.25)["key"] == "super_earth"       # edge belongs to the upper class
    assert size_class(1.999)["key"] == "super_earth" and size_class(2.0)["key"] == "neptune_size"
    assert size_class(6.0)["key"] == "jupiter_size" and size_class(15.0)["key"] == "very_large"
    assert size_class(21.99)["key"] == "very_large" and size_class(22.0)["key"] == "not_planet_sized"
    assert [k for k, *_ in SIZE_CLASSES][0] == "earth_size"


def test_unknown_inputs_are_none_not_a_default_class():
    for bad in (None, float("nan"), 0.0, -1.0):
        assert size_class(bad) is None
        assert thermal_class(bad) is None
    out = classify(None, None, None)
    assert out["size_class"] is None and out["thermal_class"] is None and out["type_label"] is None


def test_thermal_classes_and_insolation_fallback():
    assert thermal_class(300)["key"] == "cool" and thermal_class(500)["key"] == "warm"
    assert thermal_class(999)["key"] == "warm" and thermal_class(1000)["key"] == "hot"
    assert abs(teq_from_insolation(1.0) - 278.6) < 0.1
    # insolation of 200 Earth units -> ~1048 K -> hot
    assert classify(10.0, None, 200.0)["thermal_class"] == "hot"
    # an explicit eqt wins over insolation
    assert classify(10.0, 300.0, 200.0)["thermal_class"] == "cool"


def test_a_not_planet_sized_object_gets_no_combined_label():
    out = classify(30.0, 1500.0, None)
    assert out["size_class"] == "not_planet_sized" and "Hot" not in (out["type_label"] or "")


def test_label_combines_thermal_and_size():
    assert classify(11.0, 1500.0)["type_label"] == "Hot Jupiter-size"
    assert classify(1.6, 400.0)["type_label"] == "Cool Super-Earth"


def test_list_filter_and_counts_agree():
    r = client.get("/api/v1/candidates", params={"size_class": "super_earth", "limit": 500})
    assert r.status_code == 200
    rows = r.json()
    assert int(r.headers["X-Total-Count"]) == len(rows)
    assert all(x["size_class"] == "super_earth" for x in rows)
    counts = client.get("/api/v1/planet_types").json()["by_size_class"]
    assert counts.get("super_earth", 0) == len(rows)


def test_thermal_filter_validates_and_combines():
    assert client.get("/api/v1/candidates", params={"thermal_class": "scorching"}).status_code == 422
    rows = client.get("/api/v1/candidates", params={"thermal_class": "hot", "size_class": "jupiter_size",
                                                    "limit": 500}).json()
    assert all(x["thermal_class"] == "hot" and x["size_class"] == "jupiter_size" for x in rows)


def test_population_endpoint_and_export_columns():
    d = client.get("/api/v1/population").json()
    assert {"candidates", "reference_confirmed", "definitions"} <= set(d)
    assert all(c["radius"] > 0 and c["period"] > 0 for c in d["candidates"])
    head = client.get("/api/v1/candidates/export", params={"format": "csv", "limit": 1}).text.splitlines()[0]
    assert "size_class" in head and "thermal_class" in head


def test_label_says_when_the_temperature_is_unknown():
    assert classify(11.0, None, None)["type_label"] == "Jupiter-size (temperature unknown)"
