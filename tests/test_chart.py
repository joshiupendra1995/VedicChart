import math
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def birth():
    return {
        "name": "Example", "year": 1995, "month": 5, "day": 28,
        "hour": 12, "minute": 0, "lat": 18.6298, "lng": 73.7997,
        "tz_str": "Asia/Kolkata", "ayanamsa": "LAHIRI",
    }


def test_nakshatra_boundaries():
    assert main.nakshatra(0) == ("Ashwini", 1)
    assert main.nakshatra(10 / 3) == ("Ashwini", 2)
    assert main.nakshatra(40 / 3) == ("Bharani", 1)
    assert main.nakshatra(math.nextafter(360, 0)) == ("Revati", 4)
    assert main.nakshatra(360) == ("Ashwini", 1)


def test_chart_uses_sidereal_positions_and_mean_nodes(birth):
    chart, diagrams = main.calculate_chart(main.VedicBirthData(**birth))
    assert chart["House system"] == "Whole Sign"
    assert chart["Lagna (Ascendant)"].startswith("Leo 4.7866° (House 1)")
    assert chart["Moon (Chandra)"] == "Taurus 0.4688° (House 10) | Krittika, Pada 2"
    assert chart["Rahu (mean north node)"] == "Libra 10.1732° (House 3) | Swati, Pada 2"
    assert chart["Ketu (mean south node)"] == "Aries 10.1732° (House 9) | Ashwini, Pada 4"
    raman, _ = main.calculate_chart(main.VedicBirthData(**{**birth, "ayanamsa": "RAMAN"}))
    assert raman["Moon (Chandra)"] != chart["Moon (Chandra)"]
    assert diagrams["d1"][0] == {"house": 1, "sign": 5, "planets": ["Asc", "Ma"], "marks": {}}
    assert diagrams["d1"][9]["sign"] == 2
    assert "Mo" in diagrams["d1"][9]["planets"]
    assert diagrams["d9"][0] == {"house": 1, "sign": 2, "planets": ["Asc"], "marks": {}}
    assert diagrams["d9"][8]["sign"] == 10
    assert {"Mo", "Ra"} <= set(diagrams["d9"][8]["planets"])
    assert "Ke" in diagrams["d9"][2]["planets"]


def test_navamsa_signs_and_boundaries():
    assert [main.navamsa_sign(sign * 30) for sign in range(12)] == [
        0, 9, 6, 3, 0, 9, 6, 3, 0, 9, 6, 3,
    ]
    assert main.navamsa_sign(3.3333) == 0
    assert main.navamsa_sign(10 / 3) == 1
    assert main.navamsa_sign(29.9999) == 8
    assert main.navamsa_sign(30) == 9
    assert main.navamsa_sign(360) == 0


def test_analysis_evidence_from_d1_and_d9(birth):
    evidence = main.generate_placements(main.VedicBirthData(**birth))["evidence"]
    assert evidence["house_lords"]["d1"][0] == {
        "house": 1, "sign": "Leo", "lord": "Sun", "lord_house": 10, "lord_sign": "Taurus",
    }
    assert evidence["house_lords"]["d9"][6] == {
        "house": 7, "sign": "Scorpio", "lord": "Mars", "lord_house": 2, "lord_sign": "Gemini",
    }
    assert {"planet": "Moon", "sign": "Taurus", "conditions": ["exaltation sign"]} in evidence["d1_sign_dignities"]
    assert {"planet": "Saturn", "sign": "Aquarius", "conditions": ["own sign"]} in evidence["d1_sign_dignities"]
    assert {
        "planet": "Saturn", "aspect": 3, "target_house": 9,
        "target_sign": "Aries", "target_planets": ["Venus", "Ketu"],
    } in evidence["d1_graha_drishti"]
    assert len(evidence["d1_graha_drishti"]) == 13
    assert evidence["vargottama_planets"] == []


def test_vargottama_requires_matching_d1_and_d9_sign():
    points = [
        ("Asc", 0), ("Su", 0), ("Mo", 5), ("Ma", 30), ("Me", 60),
        ("Ju", 90), ("Ve", 120), ("Sa", 150), ("Ra", 180), ("Ke", 0),
    ]
    evidence = main.analysis_evidence({
        "d1": main.chart_houses(points, False),
        "d9": main.chart_houses(points, True),
    })
    assert "Sun" in evidence["vargottama_planets"]
    assert "Moon" not in evidence["vargottama_planets"]
    assert "Ketu" in evidence["vargottama_planets"]


def test_api_sends_chart_to_ollama(monkeypatch, birth):
    calls = []

    class FakeClient:
        def __init__(self, timeout):
            assert timeout == 180

        def chat(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content="Interpretation"))

    monkeypatch.setattr(main.ollama, "Client", FakeClient)
    response = TestClient(main.app).post("/api/vedic-chart", json=birth)
    assert response.status_code == 200
    assert response.json()["analysis"] == "Interpretation"
    assert response.json()["vedic_chart"]["Moon (Chandra)"] in calls[0]["messages"][1]["content"]
    assert response.json()["vedic_chart"]["Ketu (mean south node)"] in calls[0]["messages"][1]["content"]
    assert '"d1_graha_drishti"' in calls[0]["messages"][1]["content"]
    assert "Moon: Capricorn, house 9" in calls[0]["messages"][1]["content"]
    assert '"vargottama_planets"' in calls[0]["messages"][1]["content"]
    assert len(response.json()["diagrams"]["d1"]) == 12
    assert len(response.json()["diagrams"]["d9"]) == 12


def test_placements_do_not_require_ollama(monkeypatch, birth):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Ollama should not be called for placements")

    monkeypatch.setattr(main.ollama, "Client", fail_if_called)
    response = TestClient(main.app).post("/api/vedic-chart/placements", json=birth)
    assert response.status_code == 200
    assert response.json()["diagrams"]["d9"][0]["sign"] == 2
    assert response.json()["vedic_chart"]["Moon (Chandra)"].startswith("Taurus")


@pytest.mark.parametrize("changes", [
    {"month": 2, "day": 30},
    {"tz_str": "not/a_timezone"},
    {"lat": 67},
    {"ayanamsa": "UNKNOWN"},
    {"year": 2024, "month": 11, "day": 3, "hour": 1, "minute": 30, "tz_str": "America/New_York"},
    {"year": 2024, "month": 3, "day": 10, "hour": 2, "minute": 30, "tz_str": "America/New_York"},
])
def test_invalid_input_returns_422(birth, changes):
    response = TestClient(main.app).post("/api/vedic-chart", json={**birth, **changes})
    assert response.status_code == 422


def test_ollama_unavailable_returns_502(monkeypatch, birth):
    class FakeClient:
        def __init__(self, timeout):
            pass

        def chat(self, **kwargs):
            raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(main.ollama, "Client", FakeClient)
    response = TestClient(main.app).post("/api/vedic-chart", json=birth)
    assert response.status_code == 502


def test_insights_degrade_without_key(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    monkeypatch.setattr(main.freeastro, "api_key", lambda: None)
    main.insights_cache.clear()
    body = {"name": "A", "year": 1995, "month": 5, "day": 28, "hour": 12, "minute": 0,
            "lat": 18.6298, "lng": 73.7997}
    response = TestClient(main.app).post("/api/vedic-chart/insights", json=body)
    assert response.status_code == 200
    assert response.json()["insights"] is None
    assert "FREEASTROAPI_KEY" in response.json()["insights_error"]


def test_summarize_keeps_only_active_yogas():
    import freeastro
    yogas = {"yogas": [
        {"name": "A", "type": "auspicious", "category": "c", "strength": "Strong", "description": "d",
         "planets": ["Sun"], "houses_involved": [1], "active": True, "evidence": [{"message": "m"}]},
        {"name": "B", "active": False}], "sade_sati": {"active": False}}
    dasha = {"moon_nakshatra": "Krittika", "active_periods": [], "timeline": []}
    strength = {"shadbala": {"Sun": {"shadbala_in_rupas": 1, "minimum_requirements": 1, "ratio": 1.2},
                             "Rahu": {}}}
    out = freeastro.summarize(yogas, dasha, strength)
    assert [y["name"] for y in out["yogas"]] == ["A"]
    assert out["shadbala"]["Sun"]["strong"] is True and "Rahu" not in out["shadbala"]


def test_call_tool_retries_rate_limit(monkeypatch):
    import freeastro
    monkeypatch.setattr(freeastro.time, "sleep", lambda _: None)
    replies = [{"error": "rps_limit_exceeded", "retry_after_ms": 1}, {"ok": 1}]

    class Resp:
        def __init__(self, content): self.content = content
        def raise_for_status(self): pass
        def json(self):
            return {"result": {"structuredContent": self.content, "isError": "error" in self.content}}

    class Client:
        def post(self, *a, **k): return Resp(replies.pop(0))

    assert freeastro.call_tool(Client(), "t", {}, "k") == {"ok": 1}


def test_chart_marks_exalted_combust_and_retrograde(birth):
    _, diagrams = main.calculate_chart(main.VedicBirthData(**birth))
    marks = {label: m for house in diagrams["d1"] for label, m in house["marks"].items()}
    assert marks["Mo"] == ["exalted"]
    assert marks["Me"] == ["combust", "retrograde"]
    assert marks["Ju"] == ["retrograde"]
    assert "Ra" not in marks and "Su" not in marks


def test_planet_states_use_retrograde_combustion_limit():
    longitudes = {"Su": 100.0, "Mo": 100.0, "Ma": 100.0, "Me": 112.5, "Ju": 100.0, "Ve": 100.0, "Sa": 100.0}
    assert "combust" in main.planet_states(longitudes, {})["Me"]
    assert "combust" not in main.planet_states(longitudes, {"Me": True}).get("Me", [])


def test_ask_endpoint_sends_chart_and_history(monkeypatch, birth):
    calls = []

    class FakeClient:
        def __init__(self, timeout): pass

        def chat(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(message=SimpleNamespace(content="Answer"))

    monkeypatch.setattr(main.ollama, "Client", FakeClient)
    monkeypatch.setattr(main.freeastro, "api_key", lambda: None)
    body = {"birth": birth, "question": "How is my career?",
            "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]}
    response = TestClient(main.app).post("/api/vedic-chart/ask", json=body)
    assert response.status_code == 200 and response.json() == {"answer": "Answer"}
    messages = calls[0]["messages"]
    assert "Taurus 0.4688" in messages[0]["content"]
    assert [m["content"] for m in messages[1:]] == ["hi", "hello", "How is my career?"]
    assert TestClient(main.app).post("/api/vedic-chart/ask", json={**body, "question": " "}).status_code == 422
