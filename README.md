# Vedic birth chart

A local app that builds a Vedic (Jyotish) birth chart, draws the D1 and D9 charts, adds dasha/yoga/strength data from FreeAstroAPI, and writes an interpretation with a local Ollama model. Interpretations reflect astrological traditions, not established scientific facts.

## What was built

| File | Purpose |
| --- | --- |
| `main.py` | FastAPI backend: input validation, sidereal chart calculation, D9, house lords, dignities, aspects, retrograde/combust marks, Ollama interpretation and Q&A |
| `freeastro.py` | Client for the FreeAstroAPI MCP server (yogas, dashas, Shadbala, Ashtakavarga) |
| `src/main.jsx`, `src/style.css` | React UI with a Vedic theme: birth form, North Indian D1/D9 SVG charts with planet symbols, evidence panels, insights, interpretation, chart Q&A |
| `tests/test_chart.py` | Backend tests (FreeAstroAPI is mocked) |
| `run.sh` | Starts backend (8000) and frontend (5173) together |
| `.env` (you create, git-ignored) | Holds `FREEASTROAPI_KEY`; the backend reads it directly, so it works however you start it |

API endpoints:
- `POST /api/vedic-chart/placements`: chart, D1/D9 diagrams and evidence (local, instant)
- `POST /api/vedic-chart/insights`: FreeAstroAPI data
- `POST /api/vedic-chart`: everything plus the Ollama interpretation
- `POST /api/vedic-chart/ask`: answers a question about the generated chart (chart data, evidence and FreeAstroAPI insights are sent to Ollama with the recent chat history)

## Tech stack

- **Backend:** Python 3.12+, FastAPI, Uvicorn, Pydantic
- **Chart calculation:** Kerykeion (Swiss Ephemeris), sidereal zodiac, whole-sign houses, mean nodes
- **Frontend:** React, Vite, hand-drawn SVG charts
- **Interpretation:** Ollama (default model `llama3`)
- **Extra analysis:** FreeAstroAPI hosted MCP server (`https://api.freeastroapi.com/mcp/vedic`)
- **Tests:** pytest

## Setup

Requires Python 3.12 or newer, Node.js, and Ollama.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install
ollama pull llama3
```

### Get a free FreeAstroAPI key

1. Go to https://freeastroapi.com and sign up for a free account.
2. Open the dashboard and create an API key.
3. Create a file named `.env` in this folder:

   ```
   FREEASTROAPI_KEY=your-key-here
   ```

The free tier allows 200 requests/day and 1 request/second. Each new chart uses 3 requests (results are cached per birth data). The key is sent as the `x-api-key` header. `.env` is git-ignored; never commit or share your key. Without a key, the charts and interpretation still work, but the dasha/yoga/strength section shows as unavailable.

Birth date, time and coordinates are sent to FreeAstroAPI for this section. Everything else, including the Ollama interpretation and Q&A, stays on your machine.

## Run

Start Ollama if it is not already running, then:

```sh
./run.sh
```

Open http://127.0.0.1:5173. Press Ctrl+C to stop both servers. To use another installed model: `OLLAMA_MODEL=qwen2.5:14b ./run.sh`.

## Chart symbols and Q&A

The D1/D9 diagrams mark planets with ▲ exalted, ▼ debilitated, ☼ combust and ℞ retrograde. Exalted/debilitated use each chart's own sign. Combust uses the Sun-distance limits Moon 12°, Mars 17°, Mercury 14° (12° retrograde), Jupiter 11°, Venus 10° (8° retrograde), Saturn 15°. Rahu and Ketu are not marked.

The "Ask about your chart" box below the interpretation lets you ask follow-up questions. Answers come from the local Ollama model using only the calculated chart data, so small models can still miss or misstate details.

## Calculation notes

- D1 (Rashi) and D9 (Navamsha) use the North Indian fixed-house layout; numbers are zodiac signs (Aries = 1). D9 divides each sign into nine equal parts and has its own ascendant.
- Nakshatra and Pada come from each point's sidereal longitude.
- Coordinates and an IANA time zone are required (no GeoNames lookup). Latitudes beyond ±66° and ambiguous or nonexistent daylight-saving times are rejected.
- Local evidence: D1/D9 house lords, sign-based dignities, vargottama, and whole-sign Parashari aspects (7th for the seven classical planets, plus Mars 4/8, Jupiter 5/9, Saturn 3/10). Node aspects are not calculated.
- FreeAstroAPI evidence: active yogas/doshas, Sade Sati, Vimshottari dashas, Shadbala, Ashtakavarga.
- Ollama output can contain errors; check it against the displayed evidence.

## Tests and build

```sh
.venv/bin/python -m pytest
npm run build
```
