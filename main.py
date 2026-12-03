import json
import logging
import os
import threading
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import ollama
import pytz
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import freeastro
from kerykeion import AstrologicalSubjectFactory
from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_methods=["POST"],
    allow_headers=["*"],
)

SIGNS = (
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
)
NAKSHATRAS = (
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
    "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
    "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana",
    "Dhanishtha", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati",
)
HOUSES = (
    "First_House", "Second_House", "Third_House", "Fourth_House",
    "Fifth_House", "Sixth_House", "Seventh_House", "Eighth_House",
    "Ninth_House", "Tenth_House", "Eleventh_House", "Twelfth_House",
)
ACTIVE_POINTS = [
    "Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn",
    "Mean_North_Lunar_Node", "Mean_South_Lunar_Node", "Ascendant",
]
PLANET_NAMES = {
    "Asc": "Ascendant", "Su": "Sun", "Mo": "Moon", "Ma": "Mars",
    "Me": "Mercury", "Ju": "Jupiter", "Ve": "Venus", "Sa": "Saturn",
    "Ra": "Rahu", "Ke": "Ketu",
}
SIGN_LORDS = ("Ma", "Ve", "Me", "Mo", "Su", "Me", "Ve", "Ma", "Ju", "Sa", "Sa", "Ju")
EXALTATION_SIGNS = {"Su": 1, "Mo": 2, "Ma": 10, "Me": 6, "Ju": 4, "Ve": 12, "Sa": 7}
DEBILITATION_SIGNS = {"Su": 7, "Mo": 8, "Ma": 4, "Me": 12, "Ju": 10, "Ve": 6, "Sa": 1}
SPECIAL_ASPECTS = {"Ma": (4, 8), "Ju": (5, 9), "Sa": (3, 10)}
calculation_lock = threading.Lock()


class VedicBirthData(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=1800, le=2399)
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)
    lat: float = Field(ge=-66, le=66, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    tz_str: str = "Asia/Kolkata"
    ayanamsa: Literal["LAHIRI", "KRISHNAMURTI", "RAMAN"] = "LAHIRI"

    @model_validator(mode="after")
    def validate_birth_time(self):
        if not self.name.strip():
            raise ValueError("Name must not be blank")
        try:
            local = datetime(self.year, self.month, self.day, self.hour, self.minute)
            ZoneInfo(self.tz_str)
            pytz.timezone(self.tz_str).localize(local, is_dst=None)
        except (ValueError, ZoneInfoNotFoundError, pytz.UnknownTimeZoneError,
                pytz.AmbiguousTimeError, pytz.NonExistentTimeError) as exc:
            raise ValueError(f"Invalid or ambiguous local birth time/timezone: {exc}") from exc
        return self


def nakshatra(longitude: float) -> tuple[str, int]:
    pada_index = int((longitude % 360) * 3 / 10)
    return NAKSHATRAS[pada_index // 4], pada_index % 4 + 1


def format_point(point) -> str:
    if point is None:
        raise ValueError("Required chart point was not calculated")
    name, pada = nakshatra(point.abs_pos)
    house = HOUSES.index(point.house) + 1
    return f"{SIGNS[point.sign_num]} {point.position:.4f}° (House {house}) | {name}, Pada {pada}"


def navamsa_sign(longitude: float) -> int:
    return int((longitude % 360) * 3 / 10) % 12


COMBUSTION_LIMITS = {"Mo": 12, "Ma": 17, "Me": 14, "Ju": 11, "Ve": 10, "Sa": 15}
RETROGRADE_COMBUSTION_LIMITS = {"Me": 12, "Ve": 8}


def planet_states(longitudes: dict[str, float], retrograde: dict[str, bool]) -> dict[str, list[str]]:
    states: dict[str, list[str]] = {}
    for label, limit in COMBUSTION_LIMITS.items():
        if retrograde.get(label):
            limit = RETROGRADE_COMBUSTION_LIMITS.get(label, limit)
        gap = abs(longitudes[label] - longitudes["Su"]) % 360
        if min(gap, 360 - gap) <= limit:
            states.setdefault(label, []).append("combust")
    for label in ("Mo", "Ma", "Me", "Ju", "Ve", "Sa"):
        if retrograde.get(label):
            states.setdefault(label, []).append("retrograde")
    return states


def chart_houses(points: list[tuple[str, float]], divisional: bool,
                 states: dict[str, list[str]] | None = None) -> list[dict]:
    sign_for = navamsa_sign if divisional else lambda longitude: int((longitude % 360) // 30)
    ascendant_sign = sign_for(points[0][1])
    houses = [
        {"house": i + 1, "sign": (ascendant_sign + i) % 12 + 1, "planets": [], "marks": {}}
        for i in range(12)
    ]
    for label, longitude in points:
        sign = sign_for(longitude)
        house = (sign - ascendant_sign) % 12
        houses[house]["planets"].append(label)
        marks = list((states or {}).get(label, []))
        if EXALTATION_SIGNS.get(label) == sign + 1:
            marks.append("exalted")
        if DEBILITATION_SIGNS.get(label) == sign + 1:
            marks.append("debilitated")
        if marks:
            houses[house]["marks"][label] = marks
    return houses


def analysis_evidence(diagrams: dict[str, list[dict]]) -> dict:
    def positions(houses):
        return {
            planet: house
            for house in houses
            for planet in house["planets"]
        }

    d1 = positions(diagrams["d1"])
    d9 = positions(diagrams["d9"])
    house_lords = {}
    for chart_name, houses in diagrams.items():
        chart_positions = positions(houses)
        house_lords[chart_name] = [
            {
                "house": house["house"],
                "sign": SIGNS[house["sign"] - 1],
                "lord": PLANET_NAMES[SIGN_LORDS[house["sign"] - 1]],
                "lord_house": chart_positions[SIGN_LORDS[house["sign"] - 1]]["house"],
                "lord_sign": SIGNS[chart_positions[SIGN_LORDS[house["sign"] - 1]]["sign"] - 1],
            }
            for house in houses
        ]

    dignities = []
    aspects = []
    vargottama = []
    for label, name in PLANET_NAMES.items():
        if label == "Asc":
            continue
        sign = d1[label]["sign"]
        d9_sign = d9[label]["sign"]
        if sign == d9_sign:
            vargottama.append(name)
        if label in EXALTATION_SIGNS:
            dignity = []
            if SIGN_LORDS[sign - 1] == label:
                dignity.append("own sign")
            if EXALTATION_SIGNS[label] == sign:
                dignity.append("exaltation sign")
            if DEBILITATION_SIGNS[label] == sign:
                dignity.append("debilitation sign")
            if dignity:
                dignities.append({"planet": name, "sign": SIGNS[sign - 1], "conditions": dignity})
            for distance in (7, *SPECIAL_ASPECTS.get(label, ())):
                target = diagrams["d1"][(d1[label]["house"] + distance - 2) % 12]
                aspects.append({
                    "planet": name,
                    "aspect": distance,
                    "target_house": target["house"],
                    "target_sign": SIGNS[target["sign"] - 1],
                    "target_planets": [PLANET_NAMES[p] for p in target["planets"] if p != "Asc"],
                })
    planet_conditions = [
        {"planet": PLANET_NAMES[label], "conditions": [m for m in marks if m in ("retrograde", "combust")]}
        for house in diagrams["d1"] for label, marks in house["marks"].items()
        if any(m in ("retrograde", "combust") for m in marks)
    ]
    return {
        "planet_conditions": planet_conditions,
        "house_lords": house_lords,
        "d1_sign_dignities": dignities,
        "d1_graha_drishti": aspects,
        "vargottama_planets": vargottama,
    }


def calculate_chart(data: VedicBirthData) -> tuple[dict[str, str], dict[str, list[dict]]]:
    with calculation_lock:
        subject = AstrologicalSubjectFactory.from_birth_data(
            name=data.name, year=data.year, month=data.month, day=data.day,
            hour=data.hour, minute=data.minute, lng=data.lng, lat=data.lat,
            tz_str=data.tz_str, online=False, zodiac_type="Sidereal",
            sidereal_mode=data.ayanamsa, houses_system_identifier="W",
            active_points=ACTIVE_POINTS,
        )
    chart = {
        "Ayanamsa": data.ayanamsa,
        "House system": "Whole Sign",
        "Lagna (Ascendant)": format_point(subject.ascendant),
        "Sun (Surya)": format_point(subject.sun),
        "Moon (Chandra)": format_point(subject.moon),
        "Mars (Mangala)": format_point(subject.mars),
        "Mercury (Budha)": format_point(subject.mercury),
        "Jupiter (Guru)": format_point(subject.jupiter),
        "Venus (Shukra)": format_point(subject.venus),
        "Saturn (Shani)": format_point(subject.saturn),
        "Rahu (mean north node)": format_point(subject.mean_north_lunar_node),
        "Ketu (mean south node)": format_point(subject.mean_south_lunar_node),
    }
    chart_points = [
        ("Asc", subject.ascendant), ("Su", subject.sun), ("Mo", subject.moon),
        ("Ma", subject.mars), ("Me", subject.mercury), ("Ju", subject.jupiter),
        ("Ve", subject.venus), ("Sa", subject.saturn),
        ("Ra", subject.mean_north_lunar_node), ("Ke", subject.mean_south_lunar_node),
    ]
    points = []
    for label, point in chart_points:
        if point is None:
            raise ValueError(f"Required chart point {label} was not calculated")
        points.append((label, point.abs_pos))
    longitudes = dict(points)
    retrograde = {label: bool(point.retrograde) for label, point in chart_points}
    states = planet_states(longitudes, retrograde)
    return chart, {"d1": chart_houses(points, False, states), "d9": chart_houses(points, True, states)}


@app.post("/api/vedic-chart/placements")
def generate_placements(data: VedicBirthData):
    try:
        chart, diagrams = calculate_chart(data)
    except Exception as exc:
        logger.exception("Vedic chart calculation failed")
        raise HTTPException(status_code=500, detail="Chart calculation failed") from exc
    return {"vedic_chart": chart, "diagrams": diagrams, "evidence": analysis_evidence(diagrams)}


insights_cache: dict[str, dict] = {}
insights_lock = threading.Lock()


def load_insights(data: VedicBirthData) -> tuple[dict | None, str | None]:
    cache_key = data.model_dump_json(exclude={"name"})
    with insights_lock:
        if cache_key in insights_cache:
            return insights_cache[cache_key], None
        birth = {
            "year": data.year, "month": data.month, "day": data.day,
            "hour": data.hour, "minute": data.minute, "lat": data.lat, "lng": data.lng,
            "tz_str": data.tz_str, "ayanamsha": data.ayanamsa.lower(),
        }
        try:
            insights = freeastro.fetch_insights(birth)
        except (freeastro.FreeAstroError, httpx.HTTPError, KeyError, ValueError) as exc:
            logger.warning("FreeAstroAPI unavailable: %s", exc)
            return None, str(exc) if isinstance(exc, freeastro.FreeAstroError) else "FreeAstroAPI request failed"
        insights_cache[cache_key] = insights
        return insights, None


@app.post("/api/vedic-chart/insights")
def generate_insights(data: VedicBirthData):
    insights, error = load_insights(data)
    return {"insights": insights, "insights_error": error}


def chart_context(placements: dict, insights: dict | None) -> str:
    d9_placements = [
        f"{PLANET_NAMES[planet]}: {SIGNS[house['sign'] - 1]}, house {house['house']}"
        for house in placements["diagrams"]["d9"]
        for planet in house["planets"]
    ]
    text = (
        f"D1 placements:\n{json.dumps(placements['vedic_chart'], ensure_ascii=False)}\n\n"
        f"D9 placements:\n{'; '.join(d9_placements)}\n\n"
        f"Calculated evidence:\n{json.dumps(placements['evidence'], ensure_ascii=False)}"
    )
    if insights:
        current = {p["lord"] for p in insights["dasha"]["current"] if p["level"] == "Mahadasha"}
        compact = {k: v for k, v in insights.items() if k != "source"}
        compact["dasha"] = {**insights["dasha"], "mahadashas": [
            m if m["lord"] in current else {k: v for k, v in m.items() if k != "antardashas"}
            for m in insights["dasha"]["mahadashas"]]}
        compact["ashtakavarga"] = {"sarvashtakavarga_by_sign": insights["ashtakavarga"]["sarvashtakavarga_by_sign"]}
        text += "\n\nVerified FreeAstroAPI insights:\n" + json.dumps(compact, ensure_ascii=False)
    return text


def chat_with_ollama(messages: list[dict]) -> str:
    try:
        response = ollama.Client(timeout=180).chat(
            model=os.environ.get("OLLAMA_MODEL", "llama3:latest"),
            messages=messages,
            options={"num_ctx": 12288, "temperature": 0.2},
        )
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as exc:
        logger.warning("Ollama request failed: %s", exc)
        raise HTTPException(status_code=502, detail="Ollama is unavailable or the configured model is not installed") from exc
    if not response.message.content:
        logger.error("Ollama returned an empty response")
        raise HTTPException(status_code=502, detail="Ollama returned an empty response")
    return response.message.content


@app.post("/api/vedic-chart")
def generate_vedic_chart(data: VedicBirthData):
    placements = generate_placements(data)
    insights, insights_error = load_insights(data)

    prompt = (
        "Write a detailed, personalized Parashari Jyotish interpretation of this chart. "
        "Use only the supplied evidence; cite the relevant planet, sign and house in each "
        "interpretive point. D1 and D9 have separate ascendants and house positions. "
        "D1 graha drishti lists whole-sign aspects "
        "of the seven classical planets only. Dignities are sign-based, not degree-based. "
        "Vargottama means the planet is in the same sign in D1 and D9. "
        "In house_lords, 'house' is the house ruled by 'lord'; 'lord_house' is "
        "the house the lord occupies, not a house it necessarily rules.\n\n"
        "Organize the reading into sections: 1) Lagna, its lord and temperament; "
        "2) Moon, Nakshatra and emotional patterns; 3) career and resources using "
        "the relevant house lords and aspects; 4) relationships and D9, comparing "
        "specific D1/D9 placements and lords; 5) Rahu-Ketu axis; 6) synthesis, "
        "strengths, tensions and limitations. Discuss supported house-lord connections, "
        "sign dignities, aspects and vargottama where relevant, without claiming that "
        "every chart contains them. Give specific reasoning, not generic descriptions. "
        "Do not infer D9 aspects: none are provided. Do not invent yogas, dashas, "
        "transits, exact dates, aspects, strengths or placements that are not supplied. "
        "Use plain text with section headings, not Markdown. Avoid deterministic claims and medical, "
        "financial or legal advice. State that these are traditional interpretations "
        "rather than established facts. If 'Verified FreeAstroAPI insights' are supplied, "
        "they are authoritative for yogas, Vimshottari dashas, Shadbala (ratio >= 1 means "
        "adequate strength) and Ashtakavarga (sarvashtakavarga lists points for Aries..Pisces); "
        "add sections on active yogas, the current mahadasha/antardasha and what to expect "
        "from them, planetary strength, and Sade Sati status, citing the supplied dates and values.\n\n"
        + chart_context(placements, insights)
    )
    analysis = chat_with_ollama([
        {"role": "system", "content": "You are a Vedic astrology (Jyotish) analyst."},
        {"role": "user", "content": prompt},
    ])
    return {**placements, "insights": insights, "insights_error": insights_error,
            "analysis": analysis}


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChartQuestion(BaseModel):
    birth: VedicBirthData
    question: str = Field(min_length=2, max_length=500)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


@app.post("/api/vedic-chart/ask")
def ask_about_chart(data: ChartQuestion):
    placements = generate_placements(data.birth)
    insights, _ = load_insights(data.birth)
    system = (
        "You are a Vedic astrology (Jyotish) assistant answering questions about ONE person's birth chart. "
        "Answer only from the chart data below; cite the planet, sign, house, dasha or yoga you rely on. "
        "D1 and D9 have separate ascendants. Planet conditions (retrograde, combust) and sign dignities are "
        "listed in the evidence. If the data does not cover the question, say so instead of guessing. "
        "Do not invent aspects, yogas, dates or strengths. Be concise (under 250 words), use plain text, "
        "present answers as traditional interpretations, and avoid medical, financial or legal advice.\n\n"
        + chart_context(placements, insights)
    )
    messages = [{"role": "system", "content": system},
                *({"role": t.role, "content": t.content} for t in data.history[-10:]),
                {"role": "user", "content": data.question}]
    return {"answer": chat_with_ollama(messages)}
