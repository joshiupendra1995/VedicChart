"""Client for the FreeAstroAPI hosted MCP server (Vedic scope, JSON-RPC over HTTP)."""
import json
import logging
import os
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

MCP_URL = os.environ.get("FREEASTROAPI_MCP_URL", "https://api.freeastroapi.com/mcp/vedic")
TOOLS = ("v2_vedic_yogas", "v2_vedic_dasha", "v2_vedic_strength")
GRAHAS = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn")


class FreeAstroError(Exception):
    pass


def api_key() -> str | None:
    if not os.environ.get("FREEASTROAPI_KEY"):
        env_file = Path(__file__).with_name(".env")
        if env_file.is_file():
            for line in env_file.read_text().splitlines():
                name, _, value = line.partition("=")
                if name.strip() == "FREEASTROAPI_KEY" and value.strip():
                    return value.strip().strip("'\"")
    return os.environ.get("FREEASTROAPI_KEY") or None


def call_tool(client: httpx.Client, name: str, arguments: dict, key: str) -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}}
    headers = {"x-api-key": key, "Accept": "application/json, text/event-stream"}
    for attempt in range(4):
        response = client.post(MCP_URL, json=body, headers=headers)
        response.raise_for_status()
        payload = response.json()
        if "error" in payload:
            raise FreeAstroError(f"{name}: {payload['error'].get('message', 'MCP error')}")
        result = payload["result"]
        content = result.get("structuredContent")
        if content is None:
            content = json.loads(result["content"][0]["text"])
        if result.get("isError"):
            # Free tier allows 1 request/second.
            if content.get("error") == "rps_limit_exceeded" and attempt < 3:
                time.sleep(content.get("retry_after_ms", 1000) / 1000 + 0.3)
                continue
            raise FreeAstroError(f"{name}: {content.get('error', 'tool error')}")
        return content
    raise FreeAstroError(f"{name}: rate limited")


def summarize(yogas: dict, dasha: dict, strength: dict) -> dict:
    shadbala = {
        planet: {"rupas": values["shadbala_in_rupas"], "required": values["minimum_requirements"],
                 "ratio": values["ratio"], "strong": values["ratio"] >= 1}
        for planet, values in strength.get("shadbala", {}).items() if planet in GRAHAS
    }
    ashtakavarga = strength.get("ashtakavarga", {})
    return {
        "yogas": [
            {"name": y["name"], "type": y["type"], "category": y["category"], "strength": y["strength"],
             "description": y["description"], "planets": y["planets"], "houses": y["houses_involved"],
             "evidence": [e["message"] for e in y.get("evidence", [])]}
            for y in yogas.get("yogas", []) if y.get("active")
        ],
        "sade_sati": {k: yogas.get("sade_sati", {}).get(k)
                      for k in ("active", "phase", "description", "reference_date")},
        "dasha": {
            "moon_nakshatra": dasha.get("moon_nakshatra"),
            "birth_balance": {k: dasha.get("birth_balance", {}).get(k)
                              for k in ("lord", "remaining_years")},
            "current": [{k: p[k] for k in ("level", "lord", "start", "end", "remaining_years")}
                        for p in dasha.get("active_periods", [])],
            "mahadashas": [{"lord": m["lord"], "start": m["start"], "end": m["end"],
                            "antardashas": [{"lord": s["lord"], "start": s["start"], "end": s["end"]}
                                            for s in m.get("sub_periods", [])]}
                           for m in dasha.get("timeline", [])],
        },
        "shadbala": shadbala,
        "ashtakavarga": {"sarvashtakavarga_by_sign": ashtakavarga.get("sarvashtakavarga"),
                         "bhinnashtakavarga": ashtakavarga.get("bhinnashtakavarga")},
        "source": "FreeAstroAPI (MCP)",
    }


def fetch_insights(birth: dict) -> dict:
    """Fetch yogas, dasha and strength for one birth. `birth` must be hashable-free plain data."""
    key = api_key()
    if not key:
        raise FreeAstroError("FREEASTROAPI_KEY is not set")
    arguments = {**birth}
    results = {}
    with httpx.Client(timeout=30) as client:
        for index, tool in enumerate(TOOLS):
            if index:
                time.sleep(1.1)
            results[tool] = call_tool(client, tool, arguments, key)
    return summarize(results["v2_vedic_yogas"], results["v2_vedic_dasha"], results["v2_vedic_strength"])
