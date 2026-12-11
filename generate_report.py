#!/usr/bin/env python3
"""
generate_report.py — Interface Web interativa estilo `portfolio-naur` para o Buscraping:
- Bento Grid superior com 4 componentes:
  1. Intro + Origem dinâmica (Recife, PE padrão + GPS + busca manual em qualquer cidade do Brasil)
  2. Tema Claro/Escuro + Mapa interativo Leaflet (substituindo os 2 KPIs antigos)
  3. Transportadoras ID Jovem com badges alinhados lado a lado (flex-wrap responsivo)
  4. Calendário de Viagem (data única ou intervalo) + botão Buscar Passagens (padrão automático: hoje + 30 dias)
- Bandeiras oficiais das 27 UFs atualizadas dinamicamente conforme a origem selecionada
- Paginação eficiente + Skeletons realistas + Estados de carregamento, busca progressiva, vazio e erro
- Modo Híbrido: usa `data/trips.json` instantâneo para Recife, `server.py` local (se ativo) ou BFF ClickBus direto no navegador
- Renderização segura contra DOM XSS (escape HTML/URLs + delegação de eventos + SRI no CDN)
"""

import datetime as dt
import glob
import json
import os
import urllib.parse
from typing import Any, Dict, List

from geo_catalog import (
    BRAZIL_HUBS,
    MULTI_TERMINAL_SLUGS,
    STATE_FLAGS,
    STATE_NAMES,
    get_dest_meta_map,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
DATA_DIR = os.path.join(BASE_DIR, "data")
REPORT_HTML_PATH = os.path.join(BASE_DIR, "relatorio_id_jovem.html")
INDEX_HTML_PATH = os.path.join(BASE_DIR, "index.html")

DEST_META = get_dest_meta_map()

LEAFLET_CSS_URL = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
LEAFLET_CSS_SRI = "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="
LEAFLET_JS_URL = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
LEAFLET_JS_SRI = "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="


def safe_json_for_script(obj: Any) -> str:
    """Serializa JSON escapando sequências que poderiam quebrar tags <script>."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("<!--", "<\\!--")


def build_seat_map_url(trip_id: str, origin: str, destination: str) -> str:
    params = urllib.parse.urlencode({
        "tripId": trip_id,
        "clientId": "2",
        "isLowFare": "false",
        "isInTransit": "false",
        "discount": "true",
        "type": "direct",
        "isMultiTrip": "false",
        "hasReturn": "false",
        "isReturn": "false",
        "flow": "mfe",
        "hideAddToOrder": "false",
        "routeOrigin": origin,
        "routeDestination": destination,
    })
    return f"https://www.clickbus.com.br/viagem?{params}"


def resolve_slug_meta(slug: str) -> Dict[str, str]:
    meta = DEST_META.get(slug)
    if meta:
        return meta
    parts = slug.split("-")
    uf = parts[-2].upper() if len(parts) >= 2 and parts[-1] == "todos" else parts[-1].upper()
    if uf not in STATE_NAMES:
        uf = "BR"
    city_words = parts[:-2] if parts[-1] == "todos" else parts[:-1]
    city = " ".join(w.capitalize() for w in city_words) or slug.upper()
    return {
        "label": f"{city}, {uf}",
        "uf": uf,
        "state": STATE_NAMES.get(uf, "Outros"),
        "city": city,
    }


def load_all_results() -> List[Dict[str, Any]]:
    all_items: List[Dict[str, Any]] = []
    default_origin = "recife-pe-todos"
    default_orig_meta = resolve_slug_meta(default_origin)

    files = sorted(
        set(
            glob.glob(os.path.join(OUTPUT_DIR, f"id_jovem_{default_origin}_*.json"))
            + glob.glob(os.path.join(OUTPUT_DIR, f"id_jovem_*_{default_origin}.json"))
        )
    )

    for path in files:
        fname = os.path.basename(path)
        if fname.startswith(f"id_jovem_{default_origin}_"):
            origin_slug = default_origin
            dest_slug = fname[len(f"id_jovem_{default_origin}_") : -len(".json")]
        elif fname.endswith(f"_{default_origin}.json"):
            origin_slug = fname[len("id_jovem_") : -len(f"_{default_origin}.json")]
            dest_slug = default_origin
        else:
            continue

        orig_meta = resolve_slug_meta(origin_slug) if origin_slug != default_origin else default_orig_meta
        dest_meta = resolve_slug_meta(dest_slug)
        direction = "ida" if origin_slug == default_origin else "volta"

        try:
            with open(path, encoding="utf-8") as f:
                items = json.load(f)
            for item in items:
                item["origin_slug"] = origin_slug
                item["origin_label"] = orig_meta["label"]
                item["origin_uf"] = orig_meta["uf"]
                item["origin_state_name"] = orig_meta["state"]
                item["origin_flag_url"] = STATE_FLAGS.get(orig_meta["uf"], "")
                item["destination_slug"] = dest_slug
                item["destination_label"] = dest_meta["label"]
                item["uf"] = dest_meta["uf"]
                item["state_name"] = dest_meta["state"]
                item["flag_url"] = STATE_FLAGS.get(dest_meta["uf"], "")
                item["direction"] = direction

                reg_price = float(item.get("regular_price") or 0.0)
                s100 = int(item.get("id_jovem_100_seats") or 0)
                p100 = float(item.get("id_jovem_100_price") or 0.0)
                s50 = int(item.get("id_jovem_50_seats") or 0)
                p50 = float(item.get("id_jovem_50_price") or 0.0)

                if s100 > 0 and reg_price > 0 and p100 >= reg_price * 0.25:
                    if s50 == 0 and p100 <= reg_price * 0.65:
                        item["id_jovem_50_seats"] = s100
                        item["id_jovem_50_price"] = p100
                        s50 = s100
                        p50 = p100
                    item["id_jovem_100_seats"] = 0
                    s100 = 0
                    item["validation_status"] = "unverified"
                    item["validation_note"] = "Percentual 100% divergente do valor; reclassificado para 50%"
                elif not item.get("validation_status"):
                    item["validation_status"] = "unverified"
                    item["validation_note"] = "Resultado em cache estático; confirme disponibilidade no site"

                # Corrige 50% com preço 0.0 vindo da BFF v5 da ClickBus
                if s50 > 0 and p50 <= 0:
                    if reg_price > 0:
                        item["id_jovem_50_price"] = round(reg_price * 0.5, 2)
                        item["id_jovem_50_price_estimated"] = True
                    else:
                        item["id_jovem_50_price"] = 0.0
                        item["id_jovem_50_price_estimated"] = True

                item["search_url"] = item.get("search_url") or (
                    f"https://www.clickbus.com.br/onibus/{origin_slug}/{dest_slug}?departureDate={item.get('date', '')}&gratuity=true"
                )
                item["seat_map_url"] = build_seat_map_url(
                    str(item.get("trip_id", "")), origin_slug, dest_slug
                )
                item["id_jovem_status"] = (
                    "confirmed" if item.get("validation_status") == "verified" else "unverified"
                )
                all_items.append(item)
        except Exception as e:
            print(f"[WARN] Falha ao ler {path}: {e}")
    now_dt = dt.datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")
    now_hhmm = now_dt.strftime("%H:%M")
    dedup: Dict[tuple, Dict[str, Any]] = {}
    for r in all_items:
        if r.get("id_jovem_status") == "sold_out":
            continue
        if int(r.get("id_jovem_100_seats") or 0) <= 0 and int(r.get("id_jovem_50_seats") or 0) <= 0:
            continue
        r_date = str(r.get("date") or "")
        r_time = str(r.get("departure_time") or "")[:5]
        if r_date < today_str or (r_date == today_str and r_time and r_time <= now_hhmm):
            continue
        key = (r["origin_slug"], r["destination_slug"], r["date"], r["trip_id"])
        dedup[key] = r
    return sorted(dedup.values(), key=lambda x: (x["date"], x["departure_time"], x["destination_label"]))


def build_html(data: List[Dict[str, Any]]) -> None:
    now_str = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "trips.json"), "w", encoding="utf-8") as f:
        json.dump({"updated_at": now_str, "origin": "recife-pe-todos", "trips": data}, f, ensure_ascii=False, indent=2)

    json_payload = safe_json_for_script(data)
    flags_payload = safe_json_for_script(STATE_FLAGS)
    states_payload = safe_json_for_script(STATE_NAMES)
    hubs_payload = safe_json_for_script(BRAZIL_HUBS)
    multi_slugs_payload = safe_json_for_script(MULTI_TERMINAL_SLUGS)

    html = f"""<!DOCTYPE html>
<html lang="pt-BR" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'unsafe-inline' https://unpkg.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: https://upload.wikimedia.org https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://framerusercontent.com https://unpkg.com; connect-src 'self' https://bff.clickbus.com https://api.bigdatacloud.net https://nominatim.openstreetmap.org https://servicodados.ibge.gov.br;" />
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='10' fill='%23141414'/%3E%3Ccircle cx='16' cy='16' r='7' fill='%23f28705'/%3E%3C/svg%3E" />
  <title>buscraping • ID Jovem</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,300..800;1,9..40,300..800&family=Ubuntu:wght@400;500;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{LEAFLET_CSS_URL}" integrity="{LEAFLET_CSS_SRI}" crossorigin="" />
  <style>
    :root, [data-theme="dark"] {{
      --bg-outer: #090909;
      --bg-wrapper: #0d0d0d;
      --bg-card: #141414;
      --bg-card-hover: #1f1f1f;
      --bg-elevated: #1b1b1b;
      --bg-pill: rgba(255, 255, 255, 0.05);
      --bg-pill-active: #ffffff;
      --text-pill-active: #000000;
      --border: #2c2c2c;
      --border-hover: #4a4a4a;
      --text-main: #ffffff;
      --text-muted: #8a949e;
      --text-dim: #555555;
      --accent: #f28705;
      --accent-soft: rgba(242, 135, 5, 0.16);
      --accent-border: rgba(242, 135, 5, 0.45);
      --green: #22c55e;
      --green-bg: rgba(34, 197, 94, 0.11);
      --green-border: rgba(34, 197, 94, 0.35);
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.11);
      --amber-border: rgba(245, 158, 11, 0.35);
      --danger: #ef4444;
      --danger-bg: rgba(239, 68, 68, 0.11);
      --danger-border: rgba(239, 68, 68, 0.35);
      --selected-bg: rgba(242, 135, 5, 0.09);
      --skeleton-base: rgba(255, 255, 255, 0.06);
      --skeleton-shine: rgba(255, 255, 255, 0.13);
      --noise-opacity: 0.075;
      --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    }}

    [data-theme="light"] {{
      --bg-outer: #e9e7e2;
      --bg-wrapper: #f2f0ec;
      --bg-card: #ffffff;
      --bg-card-hover: #f5f3ef;
      --bg-elevated: #faf9f6;
      --bg-pill: rgba(38, 32, 25, 0.05);
      --bg-pill-active: #262019;
      --text-pill-active: #ffffff;
      --border: #dcd8d0;
      --border-hover: #b8b2a6;
      --text-main: #262019;
      --text-muted: #594d3e;
      --text-dim: #998f82;
      --accent: #f28705;
      --accent-soft: rgba(242, 135, 5, 0.16);
      --accent-border: rgba(242, 135, 5, 0.5);
      --green: #059669;
      --green-bg: #d1fae5;
      --green-border: #6ee7b7;
      --amber: #b45309;
      --amber-bg: #fef3c7;
      --amber-border: #fcd34d;
      --danger: #dc2626;
      --danger-bg: #fee2e2;
      --danger-border: #fca5a5;
      --selected-bg: rgba(242, 135, 5, 0.10);
      --skeleton-base: rgba(38, 32, 25, 0.07);
      --skeleton-shine: rgba(38, 32, 25, 0.14);
      --noise-opacity: 0.055;
    }}

    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
      font-family: "DM Sans", "Ubuntu", -apple-system, sans-serif;
      -webkit-font-smoothing: antialiased;
    }}

    body {{
      background-color: var(--bg-outer);
      color: var(--text-main);
      min-height: 100vh;
      padding: 8px;
      padding-bottom: 120px;
      overflow-x: hidden;
      transition: background-color 0.3s ease, color 0.3s ease;
    }}

    .noise-overlay {{
      position: fixed;
      top: -50%;
      left: -50%;
      width: 200%;
      height: 200%;
      background-image: url("https://framerusercontent.com/images/rR6HYXBrMmX4cRpXfXUOvpvpB0.png");
      opacity: var(--noise-opacity);
      pointer-events: none;
      z-index: 99999;
      background-repeat: repeat;
      animation: noise-animation 0.12s steps(2) infinite;
    }}

    @keyframes noise-animation {{
      0% {{ transform: translate(0, 0); }}
      20% {{ transform: translate(-4%, 3%); }}
      40% {{ transform: translate(-2%, -4%); }}
      60% {{ transform: translate(4%, 2%); }}
      80% {{ transform: translate(2%, -3%); }}
      100% {{ transform: translate(-3%, 4%); }}
    }}

    .bento-wrapper {{
      max-width: 1360px;
      margin: 0 auto;
      border: 1px solid var(--border);
      border-radius: 32px;
      padding: 12px;
      background-color: var(--bg-wrapper);
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}

    /* BENTO TOP GRID — 4 COMPONENTES (12 COLUNAS) */
    .bento-top-grid {{
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: 14px;
      align-items: stretch;
    }}

    .bento-col-7 {{
      grid-column: span 7;
    }}

    .bento-col-5 {{
      grid-column: span 5;
    }}

    .card {{
      background-color: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: 32px;
      padding: 22px;
      position: relative;
      overflow: hidden;
      transition: background-color 0.3s ease, border-color 0.3s ease;
    }}

    .card.allow-overflow {{
      overflow: visible;
    }}

    .intro-card {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 12px;
      z-index: 30;
    }}

    .intro-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .intro-label {{
      letter-spacing: 1.2px;
      color: var(--text-muted);
      padding: 4px 10px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      border-radius: 4px;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
    }}

    .intro-title {{
      font-size: clamp(22px, 2.5vw, 30px);
      font-weight: 500;
      line-height: 1.18;
      letter-spacing: -0.02em;
    }}

    .origin-route-row {{
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
    }}

    .intro-location {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      color: var(--text-main);
      font-size: 13.5px;
      font-weight: 600;
      padding: 7px 14px;
      border-radius: 50px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
    }}

    .uf-code-tag {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.06em;
      color: var(--accent);
      padding: 2px 6px;
      border-radius: 6px;
      background: var(--accent-soft);
    }}

    .flag-icon {{
      width: 20px;
      height: 14px;
      object-fit: cover;
      border-radius: 3px;
      border: 1px solid rgba(128, 128, 128, 0.25);
      flex-shrink: 0;
    }}

    .intro-desc {{
      color: var(--text-muted);
      font-size: 13.5px;
      line-height: 1.55;
    }}

    /* SELETOR DE CIDADE DE ORIGEM */
    .origin-picker-wrap {{
      position: relative;
      display: inline-flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .origin-trigger-btn {{
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      padding: 7px 13px;
      border-radius: 50px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.2s var(--ease-out);
    }}

    .origin-trigger-btn:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .origin-trigger-btn.gps-btn {{
      border-color: var(--accent-border);
      color: var(--accent);
    }}

    .origin-popover {{
      position: absolute;
      top: calc(100% + 8px);
      left: 0;
      width: min(370px, 90vw);
      background: var(--bg-elevated);
      border: 1px solid var(--border-hover);
      border-radius: 22px;
      padding: 12px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
      z-index: 500;
      display: none;
      flex-direction: column;
      gap: 8px;
    }}

    .origin-popover.open {{
      display: flex;
    }}

    .origin-search-input {{
      width: 100%;
      background: var(--bg-card);
      border: 1px solid var(--border);
      color: var(--text-main);
      padding: 9px 13px;
      border-radius: 14px;
      font-size: 13px;
      outline: none;
    }}

    .origin-search-input:focus {{
      border-color: var(--accent);
    }}

    .origin-options-list {{
      max-height: 230px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}

    .origin-option-item {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      width: 100%;
      text-align: left;
      padding: 8px 10px;
      border-radius: 12px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-main);
      font-size: 12.5px;
      font-weight: 500;
      cursor: pointer;
      transition: background 0.15s ease;
    }}

    .origin-option-item:hover,
    .origin-option-item.active {{
      background: var(--bg-card-hover);
      border-color: var(--border);
    }}

    .origin-option-left {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }}

    /* CARD SUPERIOR DIREITO: TEMA + MAPA DE LOCALIZAÇÃO */
    .theme-map-card {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 10px;
    }}

    .toggle-pill-box {{
      display: flex;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 3px;
      gap: 4px;
      width: 100%;
    }}

    .theme-btn {{
      flex: 1;
      background: transparent;
      border: 1px solid transparent;
      color: var(--text-muted);
      font-size: 12px;
      font-weight: 600;
      padding: 7px 12px;
      border-radius: 16px;
      cursor: pointer;
      transition: all 0.25s ease;
      text-align: center;
    }}

    .theme-btn.active {{
      background: var(--bg-card-hover);
      color: var(--text-main);
      border-color: var(--border-hover);
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
    }}

    .map-shell {{
      position: relative;
      width: 100%;
      flex: 1;
      min-height: 176px;
      border-radius: 20px;
      border: 1px solid var(--border);
      overflow: hidden;
      background: var(--bg-pill);
    }}

    #locationMap {{
      width: 100%;
      height: 100%;
      min-height: 176px;
      z-index: 1;
    }}

    .leaflet-container {{
      font-family: "DM Sans", sans-serif;
      background: var(--bg-wrapper);
    }}

    [data-theme="dark"] #locationMap .leaflet-tile-pane {{
      filter: invert(100%) hue-rotate(180deg) brightness(94%) contrast(92%) saturate(70%);
    }}

    [data-theme="light"] #locationMap .leaflet-tile-pane {{
      filter: saturate(88%) contrast(98%);
    }}

    .leaflet-control-attribution {{
      font-size: 9px !important;
      background: rgba(14, 14, 14, 0.65) !important;
      color: #aaa !important;
      border-radius: 8px 0 0 0;
      padding: 1px 5px !important;
    }}

    .leaflet-control-attribution a {{
      color: #ccc !important;
    }}

    .naur-map-pin {{
      width: 18px;
      height: 18px;
      border-radius: 50%;
      background: var(--accent);
      border: 3px solid #ffffff;
      box-shadow: 0 0 0 6px rgba(242, 135, 5, 0.28), 0 3px 10px rgba(0, 0, 0, 0.5);
    }}

    .map-footer-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 11.5px;
      color: var(--text-muted);
      line-height: 1.3;
    }}

    .map-status-text {{
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .map-recenter-btn {{
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      padding: 4px 10px;
      border-radius: 50px;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      flex-shrink: 0;
      transition: all 0.2s ease;
    }}

    .map-recenter-btn:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    /* CARD 3: TRANSPORTADORAS E ID JOVEM (BADGES LADO A LADO) */
    .carriers-card {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 14px;
    }}

    .section-eyebrow {{
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1.1px;
      color: var(--text-muted);
      margin-bottom: 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .carriers-list {{
      display: flex;
      flex-direction: row;
      flex-wrap: wrap;
      align-items: center;
      align-content: flex-start;
      gap: 8px;
      width: 100%;
    }}

    .carrier-chip {{
      display: inline-flex;
      flex: 0 1 auto;
      width: auto;
      align-items: center;
      gap: 7px;
      padding: 8px 14px;
      border-radius: 50px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      white-space: nowrap;
      transition: all 0.2s var(--ease-out);
    }}

    .carrier-chip:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
      transform: translateY(-1px);
    }}

    .carrier-chip.active {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
    }}

    .carriers-legend {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 16px;
      padding-top: 10px;
      border-top: 1px solid var(--border);
      font-size: 11.5px;
      color: var(--text-muted);
    }}

    .legend-item {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }}

    .status-dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      display: inline-block;
      flex-shrink: 0;
    }}

    .status-dot.online {{ background: var(--green); }}
    .status-dot.counter {{ background: var(--accent); }}

    /* CARD 4: CALENDÁRIO DE VIAGEM (DATA OU INTERVALO + BUSCAR PASSAGENS) */
    .calendar-card {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 10px;
    }}

    .cal-header-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }}

    .cal-month-nav {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }}

    .cal-nav-btn {{
      width: 28px;
      height: 28px;
      border-radius: 50%;
      border: 1px solid var(--border);
      background: var(--bg-pill);
      color: var(--text-main);
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      transition: all 0.18s ease;
    }}

    .cal-nav-btn:hover:not(:disabled) {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .cal-nav-btn:disabled {{
      opacity: 0.35;
      cursor: not-allowed;
    }}

    .cal-month-title {{
      font-size: 13px;
      font-weight: 700;
      min-width: 122px;
      text-align: center;
      text-transform: capitalize;
    }}

    .cal-reset-link {{
      background: transparent;
      border: 1px solid var(--border);
      color: var(--text-muted);
      padding: 4px 10px;
      border-radius: 50px;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s ease;
    }}

    .cal-reset-link:hover {{
      color: var(--text-main);
      border-color: var(--border-hover);
    }}

    .cal-weekdays,
    .cal-days-grid {{
      display: grid;
      grid-template-columns: repeat(7, minmax(0, 1fr));
      gap: 3px;
      text-align: center;
    }}

    .cal-weekday {{
      font-size: 10.5px;
      font-weight: 700;
      text-transform: uppercase;
      color: var(--text-muted);
      padding: 3px 0;
    }}

    .cal-day {{
      height: 30px;
      border-radius: 9px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-main);
      font-size: 12px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      cursor: pointer;
      transition: all 0.15s ease;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}

    .cal-day:hover:not(:disabled) {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .cal-day.is-past {{
      color: var(--text-dim);
      opacity: 0.4;
      cursor: not-allowed;
    }}

    .cal-day.is-empty {{
      pointer-events: none;
    }}

    .cal-day.is-today {{
      border-color: var(--border-hover);
    }}

    .cal-day.in-range {{
      background: var(--accent-soft);
      color: var(--text-main);
      border-radius: 6px;
    }}

    .cal-day.is-start,
    .cal-day.is-end {{
      background: var(--accent) !important;
      color: #090909 !important;
      font-weight: 700;
      border-color: var(--accent);
      border-radius: 9px;
    }}

    .cal-footer {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      padding-top: 8px;
      border-top: 1px solid var(--border);
    }}

    .cal-range-summary {{
      font-size: 11.5px;
      color: var(--text-muted);
      font-variant-numeric: tabular-nums;
    }}

    .cal-range-summary strong {{
      color: var(--text-main);
    }}

    .search-tickets-btn {{
      background: var(--accent);
      color: #090909;
      border: 1px solid var(--accent);
      padding: 9px 16px;
      border-radius: 50px;
      font-size: 12.5px;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: transform 0.18s var(--ease-out), opacity 0.18s ease, box-shadow 0.18s ease;
      white-space: nowrap;
    }}

    .search-tickets-btn:hover {{
      opacity: 0.92;
      box-shadow: 0 4px 16px rgba(242, 135, 5, 0.32);
    }}

    .search-tickets-btn:active {{
      transform: scale(0.97);
    }}

    .search-tickets-btn.has-pending {{
      box-shadow: 0 0 0 3px rgba(242, 135, 5, 0.30);
    }}

    /* ROW 2: ESTADOS DE DESTINO */
    .states-card {{
      padding: 18px 22px;
    }}

    .states-scroll {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: flex-start;
      gap: 8px;
    }}

    .state-pill.state-expand-btn {{
      background: transparent;
      border-style: dashed;
      border-color: var(--accent);
      color: var(--accent);
    }}

    .state-pill.state-expand-btn:hover {{
      background: rgba(242, 135, 5, 0.12);
      border-color: var(--accent);
    }}

    .dir-badge {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 50px;
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.02em;
      text-transform: uppercase;
      white-space: nowrap;
    }}

    .dir-badge.ida {{
      background: rgba(56, 189, 248, 0.15);
      color: #38bdf8;
      border: 1px solid rgba(56, 189, 248, 0.35);
    }}

    .dir-badge.volta {{
      background: rgba(242, 135, 5, 0.16);
      color: var(--accent);
      border: 1px solid rgba(242, 135, 5, 0.38);
    }}

    .validation-badge {{
      display: inline-flex;
      align-items: center;
      padding: 2px 7px;
      border-radius: 50px;
      font-size: 10px;
      font-weight: 700;
      margin-left: 6px;
      white-space: nowrap;
    }}

    .validation-badge.unverified {{
      background: rgba(245, 158, 11, 0.16);
      color: #f59e0b;
      border: 1px solid rgba(245, 158, 11, 0.40);
    }}

    .route-dest-wrap {{
      position: relative;
      display: inline-flex;
      align-items: center;
    }}

    .route-dest-btn {{
      background: rgba(242, 135, 5, 0.12);
      border: 1px dashed rgba(242, 135, 5, 0.45);
      color: var(--text-main);
      padding: 3px 10px;
      border-radius: 50px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      transition: all 0.2s var(--ease-out);
    }}

    .route-dest-btn:hover {{
      border-color: var(--accent);
      background: rgba(242, 135, 5, 0.20);
    }}

    .state-pill {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 8px 14px;
      border-radius: 50px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s var(--ease-out);
    }}

    .state-pill:hover {{
      background: var(--bg-card-hover);
      border-color: var(--border-hover);
      transform: translateY(-1px);
    }}

    .state-pill:active {{
      transform: scale(0.97);
    }}

    .state-pill.active {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
      opacity: 1;
    }}

    .state-pill.is-uncached {{
      opacity: 0.78;
    }}

    .state-pill.is-uncached:hover {{
      opacity: 1;
    }}

    .state-pill .chevron {{
      font-size: 12px;
      opacity: 0.65;
      transition: transform 0.2s var(--ease-out);
      display: inline-block;
      font-weight: 700;
    }}

    .state-pill:hover .chevron,
    .state-pill.active .chevron {{
      transform: translateX(3px);
      opacity: 1;
    }}

    .state-count {{
      font-size: 11px;
      padding: 1px 7px;
      border-radius: 50px;
      background: rgba(128, 128, 128, 0.16);
    }}

    /* ROW 3: FILTROS, PROGRESSO, TABELA, SKELETONS & PAGINAÇÃO */
    .filters-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 16px;
      margin-bottom: 12px;
      border-bottom: 1px solid var(--border);
    }}

    .filter-controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }}

    .naur-select, .naur-input, .naur-btn {{
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      padding: 8px 14px;
      border-radius: 50px;
      font-size: 12.5px;
      font-weight: 500;
      outline: none;
      cursor: pointer;
      transition: all 0.2s var(--ease-out);
      display: inline-flex;
      align-items: center;
      gap: 6px;
      text-decoration: none;
    }}

    .naur-select:hover, .naur-input:hover, .naur-btn:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .naur-btn:active {{
      transform: scale(0.97);
    }}

    .naur-btn.active {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
      font-weight: 600;
    }}

    .naur-input {{
      cursor: text;
      min-width: 195px;
    }}

    .active-period-chip {{
      border-color: var(--accent-border);
      font-variant-numeric: tabular-nums;
    }}

    .live-scan-banner {{
      display: none;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 16px;
      margin-bottom: 12px;
      border-radius: 18px;
      background: var(--accent-soft);
      border: 1px solid var(--accent-border);
      font-size: 12.5px;
      color: var(--text-main);
      flex-wrap: wrap;
    }}

    .live-scan-banner.show {{
      display: flex;
    }}

    .booking-feedback-banner {{
      display: none;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 16px;
      border-radius: 16px;
      margin-bottom: 12px;
      border: 1px solid rgba(245, 158, 11, 0.45);
      background: rgba(245, 158, 11, 0.12);
      color: var(--text-main);
      font-size: 13px;
      line-height: 1.45;
      flex-wrap: wrap;
    }}

    .booking-feedback-banner.show {{
      display: flex;
    }}

    .booking-feedback-banner.is-error {{
      border-color: rgba(239, 68, 68, 0.45);
      background: rgba(239, 68, 68, 0.12);
    }}

    .scan-spinner {{
      width: 12px;
      height: 12px;
      border-radius: 50%;
      border: 2px solid var(--accent);
      border-top-color: transparent;
      animation: spin 0.75s linear infinite;
      display: inline-block;
      flex-shrink: 0;
    }}

    @keyframes spin {{
      to {{ transform: rotate(360deg); }}
    }}

    .table-wrap {{
      width: 100%;
      overflow-x: auto;
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      text-align: left;
      font-variant-numeric: tabular-nums;
    }}

    th {{
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--text-muted);
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }}

    td {{
      padding: 13px 14px;
      border-bottom: 1px solid var(--border);
      vertical-align: middle;
      white-space: nowrap;
      font-size: 13.5px;
    }}

    tr:last-child td {{
      border-bottom: none;
    }}

    tbody tr.ticket-row {{
      transition: background-color 0.15s ease;
      cursor: pointer;
    }}

    @media (hover: hover) and (pointer: fine) {{
      tbody tr.ticket-row:hover {{
        background-color: var(--bg-card-hover);
      }}
    }}

    tbody tr.is-selected {{
      background-color: var(--selected-bg);
    }}

    .route-cell {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-weight: 600;
    }}

    .route-arrow {{
      color: var(--accent);
      font-weight: 700;
      font-size: 13px;
    }}

    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 4px 11px;
      border-radius: 50px;
      font-size: 12px;
      font-weight: 600;
    }}

    .badge-100 {{
      background: var(--green-bg);
      color: var(--green);
      border: 1px solid var(--green-border);
    }}

    .badge-50 {{
      background: var(--amber-bg);
      color: var(--amber);
      border: 1px solid var(--amber-border);
    }}

    .badge-empty {{
      color: var(--text-dim);
      font-size: 12px;
    }}

    .action-group {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      justify-content: flex-end;
    }}

    .buy-pill {{
      padding: 6px 13px;
      border-radius: 50px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      font-size: 12px;
      font-weight: 600;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      transition: all 0.2s ease;
    }}

    .buy-pill:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .buy-pill.primary {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
    }}

    .buy-pill.primary:hover {{
      opacity: 0.88;
    }}

    /* SKELETON PLACEHOLDERS */
    @keyframes skeleton-shimmer {{
      0% {{ background-position: 200% 0; }}
      100% {{ background-position: -200% 0; }}
    }}

    .skel-box {{
      display: inline-block;
      height: 14px;
      border-radius: 50px;
      background: linear-gradient(90deg, var(--skeleton-base) 25%, var(--skeleton-shine) 50%, var(--skeleton-base) 75%);
      background-size: 200% 100%;
      animation: skeleton-shimmer 1.35s ease-in-out infinite;
      vertical-align: middle;
    }}

    .skel-pill {{
      height: 26px;
      border-radius: 50px;
    }}

    .skel-check {{
      width: 16px;
      height: 16px;
      border-radius: 5px;
    }}

    @media (prefers-reduced-motion: reduce) {{
      .skel-box, .noise-overlay, .scan-spinner {{
        animation: none !important;
      }}
    }}

    /* EMPTY & ERROR STATES */
    .state-panel {{
      text-align: center;
      padding: 40px 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 10px;
    }}

    .state-panel-title {{
      font-size: 16px;
      font-weight: 600;
      color: var(--text-main);
    }}

    .state-panel-desc {{
      font-size: 13px;
      color: var(--text-muted);
      max-width: 520px;
      line-height: 1.5;
    }}

    .state-panel.is-error {{
      background: var(--danger-bg);
      border: 1px solid var(--danger-border);
      border-radius: 22px;
      margin: 8px 0;
    }}

    .state-panel-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      justify-content: center;
      margin-top: 6px;
    }}

    /* PAGINAÇÃO */
    .pagination-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
      padding-top: 16px;
      margin-top: 12px;
      border-top: 1px solid var(--border);
    }}

    .pagination-info {{
      font-size: 12.5px;
      color: var(--text-muted);
      font-variant-numeric: tabular-nums;
      display: inline-flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }}

    .pagination-controls {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }}

    .page-btn {{
      min-width: 34px;
      height: 34px;
      padding: 0 11px;
      border-radius: 50px;
      border: 1px solid var(--border);
      background: var(--bg-pill);
      color: var(--text-main);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.18s ease;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}

    .page-btn:hover:not(:disabled) {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .page-btn.active {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
    }}

    .page-btn:disabled {{
      opacity: 0.38;
      cursor: not-allowed;
    }}

    .external-carriers-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 10px;
      margin-top: 8px;
    }}

    .ext-card {{
      background: var(--bg-pill);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 15px 17px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      text-decoration: none;
      color: var(--text-main);
      transition: all 0.22s var(--ease-out);
    }}

    .ext-card:hover {{
      background: var(--bg-card-hover);
      border-color: var(--border-hover);
      transform: translateY(-2px);
    }}

    .ext-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-weight: 700;
      font-size: 13.5px;
    }}

    .ext-sub {{
      font-size: 12px;
      color: var(--text-muted);
      line-height: 1.45;
    }}

    /* FLOATING ACTION BAR (DESKTOP) & BOTTOM SHEET DRAWER (MOBILE) */
    .drawer-backdrop {{
      display: none;
    }}

    .drawer-mobile-header,
    .drawer-ticket-details {{
      display: none;
    }}

    .wa-floating {{
      position: fixed;
      bottom: 18px;
      left: 50%;
      transform: translateX(-50%) translateY(160%);
      background: var(--bg-card);
      border: 1px solid var(--border-hover);
      box-shadow: 0 18px 45px rgba(0, 0, 0, 0.55);
      border-radius: 50px;
      padding: 10px 18px;
      display: flex;
      align-items: center;
      gap: 8px;
      z-index: 9000;
      transition: transform 0.3s var(--ease-out), opacity 0.25s var(--ease-out);
      max-width: 96vw;
      flex-wrap: wrap;
      justify-content: center;
    }}

    .wa-floating.show {{
      transform: translateX(-50%) translateY(0);
    }}

    .wa-floating-actions {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: center;
    }}

    .wa-send-btn {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border: 1px solid var(--bg-pill-active);
      padding: 8px 15px;
      border-radius: 50px;
      font-size: 12.5px;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      text-decoration: none;
    }}

    .accent-btn {{
      background: var(--accent);
      color: #090909;
      border: 1px solid var(--accent);
      padding: 8px 15px;
      border-radius: 50px;
      font-size: 12.5px;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      text-decoration: none;
    }}

    @media (max-width: 1080px) {{
      .bento-col-7,
      .bento-col-5 {{
        grid-column: span 12;
      }}
    }}

    @media (max-width: 768px) {{
      body {{
        padding: 4px;
        padding-bottom: 110px;
      }}
      .bento-wrapper {{
        padding: 10px;
        border-radius: 24px;
        gap: 10px;
      }}
      .card {{
        padding: 16px;
        border-radius: 24px;
      }}
      .states-scroll,
      .carriers-list,
      .filter-controls {{
        justify-content: flex-start;
        width: 100%;
      }}
      .filters-bar {{
        flex-direction: column;
        align-items: stretch;
        gap: 10px;
      }}
      .filter-controls .naur-input {{
        flex: 1 1 100%;
        width: 100%;
      }}
      .drawer-backdrop {{
        display: block;
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.58);
        backdrop-filter: blur(3px);
        -webkit-backdrop-filter: blur(3px);
        z-index: 8990;
        opacity: 0;
        pointer-events: none;
        transition: opacity 0.25s var(--ease-out);
      }}
      .drawer-backdrop.show {{
        opacity: 1;
        pointer-events: auto;
      }}
      .wa-floating {{
        left: 0;
        right: 0;
        bottom: 0;
        width: 100%;
        max-width: 100%;
        border-radius: 24px 24px 0 0;
        border-left: none;
        border-right: none;
        border-bottom: none;
        padding: 10px 16px calc(18px + env(safe-area-inset-bottom, 0px));
        transform: translateY(105%);
        opacity: 0;
        pointer-events: none;
        flex-direction: column;
        align-items: stretch;
        gap: 12px;
        max-height: 82dvh;
        overflow-y: auto;
        justify-content: flex-start;
      }}
      .wa-floating.show {{
        transform: translateY(0);
        opacity: 1;
        pointer-events: auto;
      }}
      .drawer-mobile-header {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        position: relative;
        padding-top: 8px;
        padding-bottom: 8px;
        border-bottom: 1px solid var(--border);
      }}
      .drawer-handle {{
        position: absolute;
        top: 0;
        left: 50%;
        transform: translateX(-50%);
        width: 42px;
        height: 4px;
        border-radius: 999px;
        background: var(--border-hover);
      }}
      .drawer-close-btn {{
        background: var(--bg-pill);
        border: 1px solid var(--border);
        color: var(--text-main);
        border-radius: 50px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
      }}
      .drawer-ticket-details {{
        display: flex;
        flex-direction: column;
        gap: 10px;
      }}
      .drawer-detail-card {{
        background: var(--bg-pill);
        border: 1px solid var(--border);
        border-radius: 16px;
        padding: 12px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }}
      .drawer-detail-row {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        font-size: 13px;
      }}
      .drawer-detail-label {{
        color: var(--text-muted);
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
      }}
      .wa-floating-actions {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 8px;
        width: 100%;
      }}
      .wa-floating-actions .accent-btn,
      .wa-floating-actions .wa-send-btn {{
        grid-column: span 2;
        justify-content: center;
        padding: 11px 14px;
      }}
      .wa-floating-actions .naur-btn {{
        justify-content: center;
        padding: 10px 12px;
      }}
      .wa-floating > #selCount {{
        display: none;
      }}
      table, thead, tbody, th, td, tr {{
        display: block;
      }}
      thead tr {{
        position: absolute;
        top: -9999px;
        left: -9999px;
      }}
      tbody tr.ticket-row,
      tbody tr.skeleton-row {{
        border: 1px solid var(--border);
        border-radius: 20px;
        margin-bottom: 10px;
        padding: 12px;
        background: var(--bg-pill);
      }}
      td {{
        border: none;
        padding: 6px 4px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        white-space: normal;
      }}
      td.full-span-cell {{
        display: block;
      }}
      td.full-span-cell::before {{
        display: none;
      }}
      td::before {{
        content: attr(data-label);
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        color: var(--text-muted);
      }}
    }}
  </style>
</head>
<body>
  <div class="noise-overlay"></div>

  <div class="bento-wrapper">
    <!-- SECÇÃO SUPERIOR: 4 COMPONENTES NO BENTO GRID -->
    <div class="bento-top-grid">
      <!-- COMPONENTE 1: INTRO + ROTA DINÂMICA + SELETOR DE ORIGEM -->
      <div class="card allow-overflow intro-card bento-col-7">
        <div>
          <div class="intro-header" style="margin-bottom:12px">
            <span class="intro-label">BUSCRAPING • ID JOVEM</span>
            <span id="updatedAtLabel" style="font-size:11px;color:var(--text-muted)">Atualizado {now_str}</span>
          </div>
          <h1 class="intro-title" style="margin-bottom:12px">Passagens ID Jovem 100% &amp; 50%</h1>

          <div class="origin-route-row" style="margin-bottom:12px">
            <div class="intro-location" id="routeComponent" aria-live="polite">
              <img class="flag-icon" id="routeOriginFlag" src="{STATE_FLAGS['PE']}" alt="PE" />
              <span class="uf-code-tag" id="routeOriginUf">PE</span>
              <span id="routeOriginCityText">Recife, PE</span>
              <span style="color:var(--accent);font-weight:700">&gt;</span>
              <div class="route-dest-wrap" id="destPickerWrap">
                <button type="button" class="route-dest-btn" id="routeDestBtn" aria-expanded="false" aria-controls="destPopover" title="Escolher cidade ou estado de destino">
                  <span id="routeScopeLabel">Todos os destinos</span>
                  <span style="font-size:10px;opacity:0.8">▼</span>
                </button>
                <div class="origin-popover" id="destPopover" role="dialog" aria-label="Selecionar cidade ou estado de destino">
                  <input
                    type="search"
                    class="origin-search-input"
                    id="destSearchInput"
                    placeholder="Buscar destino (ex: Salvador, BA, SP)..."
                    autocomplete="off"
                  />
                  <div class="origin-options-list" id="destOptionsList" role="listbox"></div>
                </div>
              </div>
            </div>

            <div class="origin-picker-wrap" id="originPickerWrap">
              <button type="button" class="origin-trigger-btn" id="openOriginPickerBtn" aria-expanded="false" aria-controls="originPopover">
                Alterar origem &gt;
              </button>
              <button type="button" class="origin-trigger-btn gps-btn" id="useGpsBtn" title="Detectar minha localização atual">
                Usar meu GPS
              </button>

              <div class="origin-popover" id="originPopover" role="dialog" aria-label="Selecionar cidade de partida">
                <input
                  type="search"
                  class="origin-search-input"
                  id="originSearchInput"
                  placeholder="Buscar cidade ou UF (ex: Salvador, SP, Caruaru)..."
                  autocomplete="off"
                />
                <div class="origin-options-list" id="originOptionsList" role="listbox"></div>
              </div>
            </div>
          </div>
        </div>

        <p class="intro-desc">
          Monitoramento inteligente de poltronas Convencionais com benefício ID Jovem. Defina sua cidade de partida pelo GPS ou manualmente, escolha o período da viagem e abra direto o mapa de assentos.
        </p>
      </div>

      <!-- COMPONENTE 2 (CANTO SUPERIOR DIREITO): TEMA + MAPA DE LOCALIZAÇÃO -->
      <div class="card theme-map-card bento-col-5" id="themeMapCard">
        <div class="toggle-pill-box">
          <button type="button" class="theme-btn" id="btnDark">Escuro</button>
          <button type="button" class="theme-btn" id="btnLight">Claro</button>
        </div>
        <div class="map-shell">
          <div id="locationMap" role="region" aria-label="Mapa da localização de partida"></div>
        </div>
        <div class="map-footer-bar">
          <span class="map-status-text" id="mapStatusText">Origem padrão: Recife, PE</span>
          <button type="button" class="map-recenter-btn" id="mapRecenterBtn">Centralizar</button>
        </div>
      </div>

      <!-- COMPONENTE 3: TRANSPORTADORAS E ID JOVEM (BADGES LADO A LADO) -->
      <div class="card carriers-card bento-col-7" id="carriersCard">
        <div>
          <div class="section-eyebrow">
            <span>Transportadoras • ID Jovem</span>
            <span>Filtrar viação</span>
          </div>
          <div class="carriers-list" id="carriersChips"></div>
        </div>
        <div class="carriers-legend">
          <span class="legend-item"><span class="status-dot online"></span> Reserva online pela ClickBus</span>
          <span class="legend-item"><span class="status-dot counter"></span> Reserva no site próprio da viação ou guichê rodoviário / TIP</span>
        </div>
      </div>

      <!-- COMPONENTE 4: CALENDÁRIO DE PERÍODO DE VIAGEM + BUSCAR PASSAGENS -->
      <div class="card calendar-card bento-col-5" id="calendarCard">
        <div>
          <div class="section-eyebrow" style="margin-bottom:8px">
            <span>Datas da Viagem</span>
            <button type="button" class="cal-reset-link" id="calDefault30Btn">Próximos 30 dias</button>
          </div>
          <div class="cal-header-bar" style="margin-bottom:8px">
            <button type="button" class="cal-nav-btn" id="calPrevBtn" aria-label="Mês anterior">&lt;</button>
            <span class="cal-month-title" id="calMonthTitle"></span>
            <button type="button" class="cal-nav-btn" id="calNextBtn" aria-label="Próximo mês">&gt;</button>
          </div>
          <div class="cal-weekdays">
            <span class="cal-weekday">Seg</span>
            <span class="cal-weekday">Ter</span>
            <span class="cal-weekday">Qua</span>
            <span class="cal-weekday">Qui</span>
            <span class="cal-weekday">Sex</span>
            <span class="cal-weekday">Sáb</span>
            <span class="cal-weekday">Dom</span>
          </div>
          <div class="cal-days-grid" id="calDaysGrid"></div>
        </div>

        <div class="cal-footer">
          <div class="cal-range-summary" id="calRangeSummary"></div>
          <button type="button" class="search-tickets-btn" id="searchTicketsBtn">
            Buscar Passagens &gt;
          </button>
        </div>
      </div>
    </div>

    <!-- ROW 2: BANDEIRAS DOS ESTADOS DE DESTINO -->
    <div class="card states-card">
      <div class="section-eyebrow" style="margin-bottom:10px">
        <span id="statesOriginHeading">Estados de Destino (Saindo de Pernambuco)</span>
        <span id="activeStateLabel" style="color:var(--accent)">PE &gt; Todos os Estados</span>
      </div>
      <div class="states-scroll" id="stateFlagsBar"></div>
    </div>

    <!-- ROW 3: FILTROS, TABELA PAGINADA, SKELETONS E ESTADOS -->
    <div class="card" id="ticketsCard">
      <div class="filters-bar">
        <div class="filter-controls">
          <select class="naur-select" id="destSelect" aria-label="Filtrar cidade de destino">
            <option value="all">Todas as Cidades</option>
          </select>

          <select class="naur-select" id="weekdaySelect" aria-label="Filtrar dia da semana">
            <option value="all">Qualquer Dia</option>
            <option value="Seg">Segunda</option>
            <option value="Ter">Terça</option>
            <option value="Qua">Quarta</option>
            <option value="Qui">Quinta</option>
            <option value="Sex">Sexta</option>
            <option value="Sáb">Sábado</option>
            <option value="Dom">Domingo</option>
          </select>

          <select class="naur-select" id="pageSizeSelect" aria-label="Quantidade por página" title="Quantidade de passagens exibidas por página">
            <option value="10">Exibir: 10</option>
            <option value="20" selected>Exibir: 20</option>
            <option value="50">Exibir: 50</option>
            <option value="100">Exibir: 100</option>
          </select>

          <button type="button" class="naur-btn active-period-chip" id="focusCalendarChip" title="Alterar período no calendário">
            Período: próximos 30 dias
          </button>

          <button type="button" class="naur-btn active" data-filter="all">Todas</button>
          <button type="button" class="naur-btn" data-filter="100">100% Grátis</button>
          <button type="button" class="naur-btn" data-filter="50">50% Desconto</button>
          <button type="button" class="naur-btn" data-filter="cheap">Até R$ 90</button>
          <button type="button" class="naur-btn" data-filter="selected" id="onlySelectedBtn">Selecionadas (0)</button>
        </div>

        <div class="filter-controls">
          <input type="search" class="naur-input" id="searchBox" placeholder="Buscar cidade, data, viação..." />
          <button type="button" class="naur-btn" id="resetBtn">Limpar</button>
        </div>
      </div>

      <div class="live-scan-banner" id="liveScanBanner" role="status" aria-live="polite">
        <span style="display:inline-flex;align-items:center;gap:8px">
          <span class="scan-spinner"></span>
          <span id="liveScanText">Buscando passagens ID Jovem ao vivo...</span>
        </span>
        <button type="button" class="naur-btn" id="stopScanBtn" style="padding:5px 12px;font-size:11.5px">Pausar busca</button>
      </div>

      <div class="booking-feedback-banner" id="bookingFeedbackBanner" role="alert" aria-live="assertive">
        <span id="bookingFeedbackText"></span>
        <div style="display:inline-flex;gap:8px;align-items:center;flex-wrap:wrap">
          <a class="buy-pill primary" id="bookingFallbackLink" href="#" target="_blank" rel="noopener noreferrer" style="display:none">Abrir busca na ClickBus &gt;</a>
          <button type="button" class="naur-btn" id="bookingFeedbackClose" style="padding:5px 12px;font-size:11.5px">Fechar</button>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th style="width:36px"><input type="checkbox" id="checkAll" title="Selecionar página visível" /></th>
              <th>Data</th>
              <th>Horário</th>
              <th>Rota (Origem &gt; Destino)</th>
              <th>Transportadora</th>
              <th>ID Jovem 100%</th>
              <th>ID Jovem 50%</th>
              <th style="text-align:right">Ações Diretas</th>
            </tr>
          </thead>
          <tbody id="tbody"></tbody>
        </table>
      </div>

      <div class="pagination-bar" id="paginationBar">
        <div class="pagination-info">
          <span id="paginationSummary">Carregando passagens...</span>
        </div>
        <div class="pagination-controls" id="paginationControls"></div>
      </div>
    </div>

    <!-- ROW 4: OUTRAS TRANSPORTADORAS QUE ACEITAM ID JOVEM -->
    <div class="card" id="extCarriersCard">
      <div class="section-eyebrow" style="margin-bottom:8px">
        <span id="extCarriersHeading">Outras Transportadoras com ID Jovem saindo de Recife (Site Próprio / Guichê TIP)</span>
      </div>
      <div class="external-carriers-grid">
        <a class="ext-card" href="https://www.viajeguanabara.com.br" target="_blank" rel="noopener noreferrer">
          <div class="ext-top"><span>Expresso Guanabara</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Frota Convencional interestadual no Nordeste, Norte, Centro-Oeste e Sudeste direto no portal Guanabara ou guichê.</div>
        </a>
        <a class="ext-card" href="https://www.viacaoprogresso.com.br" target="_blank" rel="noopener noreferrer">
          <div class="ext-top"><span>Auto Viação Progresso</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Frota Convencional conectando Pernambuco, Paraíba, Rio Grande do Norte, Alagoas e Sergipe.</div>
        </a>
        <a class="ext-card" href="https://www.gontijo.com.br" target="_blank" rel="noopener noreferrer">
          <div class="ext-top"><span>Viação Gontijo</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Emite online na ClickBus (SP, RJ, MG, BA, PE) e também direto no portal oficial Gontijo e guichês rodoviários.</div>
        </a>
        <a class="ext-card" href="https://www.novaitapemirim.com.br" target="_blank" rel="noopener noreferrer">
          <div class="ext-top"><span>Nova Itapemirim (Suzantur)</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Linhas Convencionais Nordeste &lt;&gt; Sudeste. Emissão do benefício ID Jovem direto nos guichês oficiais.</div>
        </a>
        <a class="ext-card" href="https://www.flixbus.com.br" target="_blank" rel="noopener noreferrer">
          <div class="ext-top"><span>FlixBus / Catedral</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Catedral emite 100% online na ClickBus; na FlixBus a solicitação de gratuidade ANTT é feita via canal oficial.</div>
        </a>
      </div>
    </div>
  </div>

  <!-- BACKDROP & FLOATING ACTION BAR / MOBILE DRAWER -->
  <div class="drawer-backdrop" id="drawerBackdrop" aria-hidden="true"></div>
  <div class="wa-floating" id="waBar" role="dialog" aria-label="Detalhes e ações da passagem selecionada">
    <div class="drawer-mobile-header">
      <div class="drawer-handle" aria-hidden="true"></div>
      <span id="drawerSelCount" style="font-weight:700;font-size:14px">0 selecionadas</span>
      <button type="button" class="drawer-close-btn" id="drawerCloseBtn" aria-label="Fechar detalhes">Fechar</button>
    </div>
    <div class="drawer-ticket-details" id="drawerTicketDetails"></div>
    <span id="selCount" style="font-weight:700;font-size:13px">0 selecionadas</span>
    <div class="wa-floating-actions">
      <button type="button" class="accent-btn" id="openSeatsBtn">Selecionar Assentos &gt;</button>
      <button type="button" class="naur-btn" id="openSiteBtn">Ver no Site &gt;</button>
      <button type="button" class="wa-send-btn" id="waBtn">Enviar WhatsApp &gt;</button>
      <button type="button" class="naur-btn" id="copyBtn">Copiar</button>
      <button type="button" class="naur-btn" id="viewSelBtn">Filtrar seleção</button>
      <button type="button" class="naur-btn" id="clearSelBtn">Limpar</button>
    </div>
  </div>

  <script src="{LEAFLET_JS_URL}" integrity="{LEAFLET_JS_SRI}" crossorigin=""></script>
  <script>
    const RECIFE_EMBEDDED_DATA = {json_payload};
    const FLAGS = {flags_payload};
    const STATE_NAMES = {states_payload};
    const BRAZIL_HUBS = {hubs_payload};
    const MULTI_TERMINAL_SLUGS = {multi_slugs_payload};

    const BFF_BASE_URL = 'https://bff.clickbus.com';
    const WEB_BASE_URL = 'https://www.clickbus.com.br';
    const CB_PX_SALT = '{os.environ.get("CLICKBUS_PX_SALT", "2a8e4222-9c42-342e-efa5-9132c8ode00e")}';
    const CB_FRONT_VER = '{os.environ.get("CLICKBUS_FRONT_VERSION", "0.17.32")}';
    const WEEKDAYS_PT = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
    const MONTHS_PT = [
      'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
      'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'
    ];

    const DEFAULT_ORIGIN = {{
      slug: 'recife-pe-todos',
      city: 'Recife',
      uf: 'PE',
      state: 'Pernambuco',
      lat: -8.0476,
      lng: -34.8770,
      source: 'default'
    }};

    let currentOrigin = {{ ...DEFAULT_ORIGIN }};
    let recifeTripsCache = Array.isArray(RECIFE_EMBEDDED_DATA) ? RECIFE_EMBEDDED_DATA.slice() : [];
    let DATA = [];

    // Estado da listagem: 'loading' | 'ready' | 'error'
    let listState = 'loading';
    let listErrorMessage = '';
    let isScanningLive = false;
    let activeScanAbort = null;
    let localApiAvailable = false;

    // Filtros e paginação
    let filterState = 'all';
    let filterDest = 'all';
    let filterCompany = 'all';
    let filterWeekday = 'all';
    let filterType = 'all';
    let query = '';
    let currentPage = 1;
    let pageSize = 20;
    let selectedTargetDest = null; // destino selecionado no seletor de rota
    let statesExpanded = false;
    let drawerDismissed = false;

    // Datas (Padrão automático ao abrir: hoje até hoje + 30 dias)
    function toLocalIsoDate(d) {{
      const y = d.getFullYear();
      const m = String(d.getMonth() + 1).padStart(2, '0');
      const day = String(d.getDate()).padStart(2, '0');
      return `${{y}}-${{m}}-${{day}}`;
    }}

    function addDaysIso(iso, days) {{
      const [y, m, d] = iso.split('-').map(Number);
      const dtObj = new Date(y, m - 1, d + days);
      return toLocalIsoDate(dtObj);
    }}

    const TODAY_ISO = toLocalIsoDate(new Date());
    const DEFAULT_END_ISO = addDaysIso(TODAY_ISO, 30);

    let appliedStart = TODAY_ISO;
    let appliedEnd = DEFAULT_END_ISO;
    let draftStart = TODAY_ISO;
    let draftEnd = DEFAULT_END_ISO;
    let awaitingRangeEnd = false;

    let calViewYear = Number(TODAY_ISO.slice(0, 4));
    let calViewMonth = Number(TODAY_ISO.slice(5, 7)) - 1;

    // Sanitização contra DOM XSS
    function escHtml(val) {{
      return String(val ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }}

    function safeHttpUrl(url, fallback = '#') {{
      try {{
        const parsed = new URL(String(url || ''), window.location.origin);
        if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {{
          return parsed.href;
        }}
      }} catch (_) {{}}
      return fallback;
    }}

    function normalizeAscii(str) {{
      return String(str || '')
        .normalize('NFD')
        .replace(/[\\u0300-\\u036f]/g, '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '');
    }}

    function buildCitySlug(city, uf) {{
      const ufClean = normalizeAscii(uf).toUpperCase();
      const cityClean = normalizeAscii(city);
      if (!cityClean || !STATE_NAMES[ufClean]) return DEFAULT_ORIGIN.slug;
      const base = `${{cityClean}}-${{ufClean.toLowerCase()}}`;
      return MULTI_TERMINAL_SLUGS[base] || base;
    }}

    function haversineKm(lat1, lon1, lat2, lon2) {{
      const R = 6371;
      const dLat = (lat2 - lat1) * Math.PI / 180;
      const dLon = (lon2 - lon1) * Math.PI / 180;
      const a = Math.sin(dLat / 2) ** 2 +
        Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) * Math.sin(dLon / 2) ** 2;
      return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }}

    function findNearestHub(lat, lng, maxKm = 350, ufFilter = null) {{
      let best = null;
      let bestScore = Infinity;
      let bestDist = Infinity;
      for (const h of BRAZIL_HUBS) {{
        if (ufFilter && h.uf !== ufFilter) continue;
        const d = haversineKm(lat, lng, h.lat, h.lng);
        if (d > maxKm) continue;
        const score = (h.capital && d <= 45) ? (d - 25) : d;
        if (score < bestScore) {{
          bestScore = score;
          bestDist = d;
          best = h;
        }}
      }}
      return best ? {{ ...best, distanceKm: bestDist }} : null;
    }}

    // Seleção persistida com validação
    let selected = new Set();
    try {{
      const rawSel = JSON.parse(localStorage.getItem('buscraping_selected') || '[]');
      if (Array.isArray(rawSel)) {{
        selected = new Set(rawSel.slice(0, 500).map(String));
      }}
    }} catch (_) {{}}

    function saveSelected() {{
      try {{
        localStorage.setItem('buscraping_selected', JSON.stringify(Array.from(selected)));
      }} catch (_) {{}}
    }}

    // MAPA LEAFLET + TEMA
    let leafletMap = null;
    let leafletTileLayer = null;
    let leafletMarker = null;

    function initLocationMap() {{
      const container = document.getElementById('locationMap');
      if (!container) return;
      if (typeof window.L === 'undefined') {{
        container.innerHTML = `<div style="display:flex;align-items:center;justify-content:center;height:100%;padding:14px;text-align:center;color:var(--text-muted);font-size:12px">Mapa indisponível offline • Origem ativa: <strong style="margin-left:4px;color:var(--text-main)" id="offlineMapLabel">${{escHtml(currentOrigin.city)}}, ${{escHtml(currentOrigin.uf)}}</strong></div>`;
        return;
      }}

      leafletMap = L.map(container, {{
        zoomControl: true,
        attributionControl: true
      }}).setView([currentOrigin.lat, currentOrigin.lng], 11);

      leafletTileLayer = L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        maxZoom: 18,
        attribution: '&copy; OpenStreetMap'
      }}).addTo(leafletMap);

      const pinIcon = L.divIcon({{
        className: '',
        html: '<div class="naur-map-pin"></div>',
        iconSize: [18, 18],
        iconAnchor: [9, 9]
      }});

      leafletMarker = L.marker([currentOrigin.lat, currentOrigin.lng], {{ icon: pinIcon }}).addTo(leafletMap);
      updateMapMarkerPopup();
      setTimeout(() => leafletMap && leafletMap.invalidateSize(), 150);
    }}

    function updateMapMarkerPopup() {{
      if (!leafletMarker) return;
      const srcLabel = currentOrigin.source === 'gps'
        ? 'Localização atual detectada'
        : (currentOrigin.source === 'manual' ? 'Origem definida manualmente' : 'Origem padrão');
      leafletMarker.bindPopup(`<strong>${{escHtml(currentOrigin.city)}}, ${{escHtml(currentOrigin.uf)}}</strong><br/><span style="font-size:11px">${{escHtml(srcLabel)}}</span>`);
    }}

    function syncMapToOrigin(animate = true) {{
      const offlineLbl = document.getElementById('offlineMapLabel');
      if (offlineLbl) offlineLbl.textContent = `${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
      if (!leafletMap || !leafletMarker) return;
      leafletMarker.setLatLng([currentOrigin.lat, currentOrigin.lng]);
      updateMapMarkerPopup();
      if (animate) {{
        leafletMap.flyTo([currentOrigin.lat, currentOrigin.lng], 11, {{ duration: 0.7 }});
      }} else {{
        leafletMap.setView([currentOrigin.lat, currentOrigin.lng], 11);
      }}
    }}

    function setTheme(t) {{
      const validTheme = t === 'light' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', validTheme);
      try {{ localStorage.setItem('naur_bus_theme', validTheme); }} catch (_) {{}}
      document.getElementById('btnDark').classList.toggle('active', validTheme === 'dark');
      document.getElementById('btnLight').classList.toggle('active', validTheme === 'light');
    }}

    document.getElementById('btnDark').addEventListener('click', () => setTheme('dark'));
    document.getElementById('btnLight').addEventListener('click', () => setTheme('light'));
    document.getElementById('mapRecenterBtn').addEventListener('click', () => syncMapToOrigin(true));

    try {{
      setTheme(localStorage.getItem('naur_bus_theme') || 'dark');
    }} catch (_) {{
      setTheme('dark');
    }}

    // SINCRONIZAÇÃO DE ROTA, BANDEIRA E UF EM TODA A UI
    function syncOriginUi() {{
      const flagUrl = safeHttpUrl(FLAGS[currentOrigin.uf] || FLAGS['PE']);
      const flagEl = document.getElementById('routeOriginFlag');
      flagEl.src = flagUrl;
      flagEl.alt = currentOrigin.uf;
      flagEl.title = currentOrigin.state;

      document.getElementById('routeOriginUf').textContent = currentOrigin.uf;
      document.getElementById('routeOriginCityText').textContent = `${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
      document.getElementById('statesOriginHeading').textContent = `Estados de Destino (Saindo de ${{currentOrigin.state}})`;
      document.getElementById('activeStateLabel').textContent =
        filterState === 'all' ? `${{currentOrigin.uf}} > Todos os Estados` : `${{currentOrigin.uf}} > ${{filterState}}`;

      const extHeading = document.getElementById('extCarriersHeading');
      if (currentOrigin.uf === 'PE') {{
        extHeading.textContent = `Outras Transportadoras com ID Jovem saindo de ${{currentOrigin.city}} (Site Próprio / Guichê TIP)`;
      }} else {{
        extHeading.textContent = `Outras Transportadoras com ID Jovem saindo de ${{currentOrigin.city}}, ${{currentOrigin.uf}} (Site Próprio / Guichê)`;
      }}

      syncMapToOrigin(true);
    }}

    async function applyNewOrigin(nextOrigin, statusNote) {{
      const prevSlug = currentOrigin.slug;
      currentOrigin = {{
        slug: nextOrigin.slug,
        city: nextOrigin.city,
        uf: nextOrigin.uf,
        state: STATE_NAMES[nextOrigin.uf] || nextOrigin.state || nextOrigin.uf,
        lat: Number(nextOrigin.lat),
        lng: Number(nextOrigin.lng),
        source: nextOrigin.source || 'manual'
      }};

      if (statusNote) {{
        document.getElementById('mapStatusText').textContent = statusNote;
      }}

      if (filterState === currentOrigin.uf) {{
        filterState = 'all';
        filterDest = 'all';
      }}

      syncOriginUi();
      renderOriginOptions(document.getElementById('originSearchInput').value);

      if (prevSlug !== currentOrigin.slug) {{
        filterDest = 'all';
        filterCompany = 'all';
        currentPage = 1;
        await executeTicketSearch();
      }}
    }}

    // GEOLOCALIZAÇÃO DO DISPOSITIVO + REVERSE GEOCODING COM FALLBACK SEGURO
    function resolveUfFromSubdivision(code, stateName) {{
      if (code) {{
        const parts = String(code).toUpperCase().split('-');
        const candidate = parts[parts.length - 1];
        if (STATE_NAMES[candidate]) return candidate;
      }}
      if (stateName) {{
        const target = normalizeAscii(stateName);
        for (const [uf, name] of Object.entries(STATE_NAMES)) {{
          if (normalizeAscii(name) === target) return uf;
        }}
      }}
      return null;
    }}

    function mapCityAndCoordsToTerminal(city, uf, lat, lng) {{
      const exactHub = BRAZIL_HUBS.find(h => h.uf === uf && normalizeAscii(h.city) === normalizeAscii(city));
      if (exactHub) {{
        return {{
          slug: exactHub.slug,
          city: exactHub.city,
          detectedCity: city,
          uf,
          state: STATE_NAMES[uf],
          lat,
          lng
        }};
      }}
      // Se estiver em município de região metropolitana (até 42km de polo rodoviário interestadual da mesma UF),
      // mantém o pino exato do usuário no mapa e usa o terminal rodoviário metropolitano correspondente
      const metroHub = findNearestHub(lat, lng, 42, uf);
      if (metroHub) {{
        return {{
          slug: metroHub.slug,
          city: metroHub.city,
          detectedCity: city,
          uf,
          state: STATE_NAMES[uf],
          lat,
          lng
        }};
      }}
      return {{
        slug: buildCitySlug(city, uf),
        city,
        detectedCity: city,
        uf,
        state: STATE_NAMES[uf],
        lat,
        lng
      }};
    }}

    async function reverseGeocodeBrazil(lat, lng) {{
      // 1. BigDataCloud (gratuito, sem chave, CORS liberado)
      try {{
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 5000);
        const res = await fetch(
          `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${{encodeURIComponent(lat)}}&longitude=${{encodeURIComponent(lng)}}&localityLanguage=pt`,
          {{ signal: ctrl.signal }}
        );
        clearTimeout(t);
        if (res.ok) {{
          const data = await res.json();
          if (!data.countryCode || data.countryCode === 'BR') {{
            const uf = resolveUfFromSubdivision(data.principalSubdivisionCode, data.principalSubdivision);
            const city = (data.city || data.locality || '').trim();
            if (city && uf) {{
              return mapCityAndCoordsToTerminal(city, uf, lat, lng);
            }}
          }} else {{
            return null; // Fora do Brasil -> manter Recife como padrão
          }}
        }}
      }} catch (_) {{}}

      // 2. Fallback Nominatim OpenStreetMap
      try {{
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 5000);
        const res = await fetch(
          `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${{encodeURIComponent(lat)}}&lon=${{encodeURIComponent(lng)}}&accept-language=pt-BR`,
          {{ signal: ctrl.signal }}
        );
        clearTimeout(t);
        if (res.ok) {{
          const data = await res.json();
          const addr = data.address || {{}};
          if (!addr.country_code || addr.country_code.toLowerCase() === 'br') {{
            const uf = resolveUfFromSubdivision(addr['ISO3166-2-lvl4'], addr.state);
            const city = (addr.city || addr.town || addr.municipality || addr.village || '').trim();
            if (city && uf) {{
              return mapCityAndCoordsToTerminal(city, uf, lat, lng);
            }}
          }} else {{
            return null;
          }}
        }}
      }} catch (_) {{}}

      // 3. Fallback offline: polo rodoviário brasileiro mais próximo por Haversine
      const nearest = findNearestHub(lat, lng, 300);
      if (nearest) {{
        return {{
          slug: nearest.slug,
          city: nearest.city,
          detectedCity: nearest.city,
          uf: nearest.uf,
          state: nearest.state,
          lat,
          lng
        }};
      }}
      return null;
    }}

    function requestUserLocation(isManualClick = false) {{
      const statusEl = document.getElementById('mapStatusText');
      if (!('geolocation' in navigator)) {{
        statusEl.textContent = 'GPS indisponível no navegador • Padrão: Recife, PE';
        return;
      }}

      statusEl.textContent = 'Solicitando permissão de localização...';
      navigator.geolocation.getCurrentPosition(
        async (pos) => {{
          const lat = Number(pos.coords.latitude);
          const lng = Number(pos.coords.longitude);
          if (!Number.isFinite(lat) || !Number.isFinite(lng)) {{
            statusEl.textContent = 'Coordenadas indisponíveis • Padrão: Recife, PE';
            return;
          }}
          statusEl.textContent = 'Identificando sua cidade de partida...';
          const resolved = await reverseGeocodeBrazil(lat, lng);
          if (!resolved) {{
            statusEl.textContent = 'Localização fora da cobertura • Padrão: Recife, PE';
            syncOriginUi();
            return;
          }}
          resolved.source = 'gps';
          try {{ sessionStorage.removeItem('buscraping_manual_origin'); }} catch (_) {{}}
          const note = resolved.detectedCity && normalizeAscii(resolved.detectedCity) !== normalizeAscii(resolved.city)
            ? `GPS: ${{resolved.detectedCity}} • Saída: ${{resolved.city}}, ${{resolved.uf}}`
            : `GPS ativo: ${{resolved.city}}, ${{resolved.uf}}`;
          await applyNewOrigin(resolved, note);
        }},
        (err) => {{
          if (currentOrigin.source === 'manual' && !isManualClick) return;
          const reason = err && err.code === 1
            ? 'Permissão negada • Padrão: Recife, PE'
            : 'Localização indisponível • Padrão: Recife, PE';
          statusEl.textContent = reason;
          if (currentOrigin.slug !== DEFAULT_ORIGIN.slug && currentOrigin.source !== 'manual') {{
            applyNewOrigin({{ ...DEFAULT_ORIGIN }}, reason);
          }} else {{
            syncOriginUi();
          }}
        }},
        {{ enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 }}
      );
    }}

    // SELETOR MANUAL DE CIDADE (65+ POLOS + TODOS OS 5.570 MUNICÍPIOS DO IBGE)
    let ibgeCitiesCache = null;
    let ibgeLoadingPromise = null;

    async function ensureIbgeCities() {{
      if (ibgeCitiesCache) return ibgeCitiesCache;
      if (ibgeLoadingPromise) return ibgeLoadingPromise;
      ibgeLoadingPromise = (async () => {{
        try {{
          const res = await fetch('https://servicodados.ibge.gov.br/api/v1/localidades/municipios?orderBy=nome');
          if (!res.ok) return [];
          const raw = await res.json();
          if (!Array.isArray(raw)) return [];
          ibgeCitiesCache = raw.map(m => {{
            const uf = m?.microrregiao?.mesorregiao?.UF?.sigla || m?.['regiao-imediata']?.['regiao-intermediaria']?.UF?.sigla || '';
            return uf && STATE_NAMES[uf] ? {{ city: m.nome, uf, norm: normalizeAscii(`${{m.nome}} ${{uf}}`) }} : null;
          }}).filter(Boolean);
          return ibgeCitiesCache;
        }} catch (_) {{
          return [];
        }} finally {{
          ibgeLoadingPromise = null;
        }}
      }})();
      return ibgeLoadingPromise;
    }}

    async function resolveCoordinatesForCity(city, uf) {{
      const hub = BRAZIL_HUBS.find(h => h.uf === uf && normalizeAscii(h.city) === normalizeAscii(city));
      if (hub) return {{ lat: hub.lat, lng: hub.lng }};

      try {{
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 4000);
        const q = encodeURIComponent(`${{city}}, ${{STATE_NAMES[uf] || uf}}, Brasil`);
        const res = await fetch(`https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&q=${{q}}`, {{ signal: ctrl.signal }});
        clearTimeout(t);
        if (res.ok) {{
          const arr = await res.json();
          if (Array.isArray(arr) && arr[0]) {{
            const lat = Number(arr[0].lat);
            const lng = Number(arr[0].lon);
            if (Number.isFinite(lat) && Number.isFinite(lng)) return {{ lat, lng }};
          }}
        }}
      }} catch (_) {{}}

      const stateCapital = BRAZIL_HUBS.find(h => h.uf === uf && h.capital) || BRAZIL_HUBS.find(h => h.uf === uf) || DEFAULT_ORIGIN;
      return {{ lat: stateCapital.lat, lng: stateCapital.lng }};
    }}

    async function renderOriginOptions(rawFilter = '') {{
      const listEl = document.getElementById('originOptionsList');
      const norm = normalizeAscii(rawFilter);

      let matches = BRAZIL_HUBS.filter(h => {{
        if (!norm) return true;
        const hay = normalizeAscii(`${{h.city}} ${{h.uf}} ${{h.state}}`);
        return hay.includes(norm);
      }}).slice(0, 30);

      if (norm.length >= 2 && matches.length < 15) {{
        const ibge = await ensureIbgeCities();
        const existingKeys = new Set(matches.map(m => `${{normalizeAscii(m.city)}}_${{m.uf}}`));
        for (const item of ibge) {{
          if (matches.length >= 30) break;
          if (item.norm.includes(norm)) {{
            const k = `${{normalizeAscii(item.city)}}_${{item.uf}}`;
            if (!existingKeys.has(k)) {{
              existingKeys.add(k);
              matches.push({{
                slug: buildCitySlug(item.city, item.uf),
                city: item.city,
                uf: item.uf,
                state: STATE_NAMES[item.uf],
                lat: null,
                lng: null
              }});
            }}
          }}
        }}
      }}

      if (!matches.length) {{
        listEl.innerHTML = `<div style="padding:12px;color:var(--text-muted);font-size:12px;text-align:center">Nenhuma cidade encontrada para "${{escHtml(rawFilter)}}".</div>`;
        return;
      }}

      listEl.innerHTML = matches.map((m, idx) => {{
        const isCurrent = m.slug === currentOrigin.slug;
        const flag = safeHttpUrl(FLAGS[m.uf] || FLAGS['PE']);
        return `
          <button
            type="button"
            class="origin-option-item ${{isCurrent ? 'active' : ''}}"
            data-city="${{escHtml(m.city)}}"
            data-uf="${{escHtml(m.uf)}}"
            data-slug="${{escHtml(m.slug)}}"
            data-lat="${{m.lat !== null && m.lat !== undefined ? Number(m.lat) : ''}}"
            data-lng="${{m.lng !== null && m.lng !== undefined ? Number(m.lng) : ''}}"
            role="option"
            aria-selected="${{isCurrent ? 'true' : 'false'}}"
          >
            <span class="origin-option-left">
              <img class="flag-icon" src="${{flag}}" alt="${{escHtml(m.uf)}}" />
              <span>${{escHtml(m.city)}}, ${{escHtml(m.uf)}}</span>
            </span>
            <span style="font-size:11px;color:var(--text-muted)">${{escHtml(m.state)}} &gt;</span>
          </button>
        `;
      }}).join('');
    }}

    const originPopover = document.getElementById('originPopover');
    const openOriginBtn = document.getElementById('openOriginPickerBtn');
    const originSearchInput = document.getElementById('originSearchInput');

    function closeOriginPopover() {{
      originPopover.classList.remove('open');
      openOriginBtn.setAttribute('aria-expanded', 'false');
    }}

    openOriginBtn.addEventListener('click', (e) => {{
      e.stopPropagation();
      const willOpen = !originPopover.classList.contains('open');
      originPopover.classList.toggle('open', willOpen);
      openOriginBtn.setAttribute('aria-expanded', String(willOpen));
      if (willOpen) {{
        renderOriginOptions(originSearchInput.value);
        setTimeout(() => originSearchInput.focus(), 30);
      }}
    }});

    let originSearchDebounce = null;
    originSearchInput.addEventListener('input', (e) => {{
      clearTimeout(originSearchDebounce);
      const val = e.target.value;
      originSearchDebounce = setTimeout(() => renderOriginOptions(val), 120);
    }});

    document.getElementById('originOptionsList').addEventListener('click', async (e) => {{
      const btn = e.target.closest('.origin-option-item');
      if (!btn) return;
      const city = btn.dataset.city;
      const uf = btn.dataset.uf;
      const slug = btn.dataset.slug || buildCitySlug(city, uf);
      let lat = btn.dataset.lat ? Number(btn.dataset.lat) : NaN;
      let lng = btn.dataset.lng ? Number(btn.dataset.lng) : NaN;
      closeOriginPopover();

      document.getElementById('mapStatusText').textContent = `Definindo origem: ${{city}}, ${{uf}}...`;
      if (!Number.isFinite(lat) || !Number.isFinite(lng)) {{
        const coords = await resolveCoordinatesForCity(city, uf);
        lat = coords.lat;
        lng = coords.lng;
      }}
      const chosen = {{
        slug,
        city,
        uf,
        state: STATE_NAMES[uf] || uf,
        lat,
        lng,
        source: 'manual'
      }};
      try {{ sessionStorage.setItem('buscraping_manual_origin', JSON.stringify(chosen)); }} catch (_) {{}}
      await applyNewOrigin(chosen, `Origem selecionada: ${{city}}, ${{uf}}`);
    }});

    document.getElementById('useGpsBtn').addEventListener('click', () => {{
      closeOriginPopover();
      requestUserLocation(true);
    }});

    const destPopover = document.getElementById('destPopover');
    const routeDestBtn = document.getElementById('routeDestBtn');
    const destSearchInput = document.getElementById('destSearchInput');

    function closeDestPopover() {{
      destPopover.classList.remove('open');
      routeDestBtn.setAttribute('aria-expanded', 'false');
    }}

    function syncRouteDestLabel() {{
      const lbl = document.getElementById('routeScopeLabel');
      if (!lbl) return;
      if (selectedTargetDest && selectedTargetDest.label) {{
        lbl.textContent = selectedTargetDest.label;
      }} else if (filterDest !== 'all') {{
        lbl.textContent = filterDest;
      }} else if (filterState !== 'all') {{
        lbl.textContent = `${{STATE_NAMES[filterState] || filterState}} (${{filterState}})`;
      }} else {{
        lbl.textContent = 'Todos os destinos';
      }}
    }}

    function renderDestOptions(rawFilter = '') {{
      const listEl = document.getElementById('destOptionsList');
      const term = rawFilter.trim().toLowerCase();
      const items = [];

      if (!term || 'todos os destinos'.includes(term)) {{
        items.push(`
          <button type="button" class="origin-option-item" data-dest-type="all">
            <span><strong>Todos os destinos</strong></span>
            <span style="color:var(--accent);font-size:11px">Geral</span>
          </button>
        `);
      }}

      const matchingHubs = BRAZIL_HUBS
        .filter(h => h.slug !== currentOrigin.slug)
        .filter(h => !term || h.city.toLowerCase().includes(term) || h.uf.toLowerCase().includes(term) || (STATE_NAMES[h.uf] || '').toLowerCase().includes(term))
        .slice(0, 20);

      matchingHubs.forEach(h => {{
        const flagUrl = safeHttpUrl(FLAGS[h.uf] || '');
        items.push(`
          <button type="button" class="origin-option-item" data-dest-type="hub" data-slug="${{escHtml(h.slug)}}" data-city="${{escHtml(h.city)}}" data-uf="${{escHtml(h.uf)}}">
            <span style="display:inline-flex;align-items:center;gap:8px">
              <img class="flag-icon" src="${{flagUrl}}" alt="${{escHtml(h.uf)}}" />
              <span><strong>${{escHtml(h.city)}}</strong>, ${{escHtml(h.uf)}}</span>
            </span>
            <span style="color:var(--text-muted);font-size:11px">${{h.capital ? 'Capital' : 'Polo'}}</span>
          </button>
        `);
      }});

      const matchingUfs = Object.keys(STATE_NAMES)
        .filter(uf => uf !== currentOrigin.uf)
        .filter(uf => !term || uf.toLowerCase().includes(term) || STATE_NAMES[uf].toLowerCase().includes(term))
        .slice(0, 10);

      matchingUfs.forEach(uf => {{
        const flagUrl = safeHttpUrl(FLAGS[uf] || '');
        items.push(`
          <button type="button" class="origin-option-item" data-dest-type="state" data-uf="${{escHtml(uf)}}">
            <span style="display:inline-flex;align-items:center;gap:8px">
              <img class="flag-icon" src="${{flagUrl}}" alt="${{escHtml(uf)}}" />
              <span>Todo estado: <strong>${{escHtml(STATE_NAMES[uf])}} (${{escHtml(uf)}})</strong></span>
            </span>
            <span style="color:var(--text-muted);font-size:11px">UF</span>
          </button>
        `);
      }});

      listEl.innerHTML = items.length ? items.join('') : '<div style="padding:10px;font-size:12px;color:var(--text-muted)">Nenhum destino encontrado.</div>';
    }}

    routeDestBtn.addEventListener('click', (e) => {{
      e.stopPropagation();
      closeOriginPopover();
      const willOpen = !destPopover.classList.contains('open');
      destPopover.classList.toggle('open', willOpen);
      routeDestBtn.setAttribute('aria-expanded', String(willOpen));
      if (willOpen) {{
        renderDestOptions(destSearchInput.value);
        setTimeout(() => destSearchInput.focus(), 30);
      }}
    }});

    destSearchInput.addEventListener('input', (e) => {{
      renderDestOptions(e.target.value);
    }});

    document.getElementById('destOptionsList').addEventListener('click', async (e) => {{
      const btn = e.target.closest('.origin-option-item');
      if (!btn) return;
      const dType = btn.dataset.destType;
      closeDestPopover();
      currentPage = 1;

      if (dType === 'all') {{
        selectedTargetDest = null;
        filterState = 'all';
        filterDest = 'all';
      }} else if (dType === 'state') {{
        const uf = btn.dataset.uf;
        selectedTargetDest = {{ type: 'state', uf, label: `${{STATE_NAMES[uf] || uf}} (${{uf}})` }};
        filterState = uf;
        filterDest = 'all';
      }} else if (dType === 'hub') {{
        const slug = btn.dataset.slug;
        const city = btn.dataset.city;
        const uf = btn.dataset.uf;
        const hub = BRAZIL_HUBS.find(h => h.slug === slug) || {{ slug, city, uf, capital: false }};
        selectedTargetDest = {{ type: 'hub', uf, label: `${{city}}, ${{uf}}`, hub }};
        filterState = uf;
        filterDest = `${{city}}, ${{uf}}`;
      }}

      syncRouteDestLabel();
      refreshDynamicFilterControls();
      document.getElementById('activeStateLabel').textContent =
        filterState === 'all' ? `${{currentOrigin.uf}} > Todos os Estados` : `${{currentOrigin.uf}} <> ${{filterState}}`;
      selectedTargetDest = filterState === 'all' ? null : {{ type: 'state', uf: filterState, label: `${{STATE_NAMES[filterState] || filterState}} (${{filterState}})` }};
      syncRouteDestLabel();
      render();

      const hasMatches = getFilteredRows().length > 0;
      if (dType !== 'all' && !hasMatches) {{
        await executeTicketSearch();
      }}
    }});

    document.addEventListener('click', (e) => {{
      if (!document.getElementById('originPickerWrap').contains(e.target)) {{
        closeOriginPopover();
      }}
      const dWrap = document.getElementById('destPickerWrap');
      if (dWrap && !dWrap.contains(e.target)) {{
        closeDestPopover();
      }}
    }});

    // CALENDÁRIO DE PERÍODO DE VIAGEM
    function fmtDate(iso) {{
      if (!iso || typeof iso !== 'string') return '';
      const [y, m, d] = iso.split('-');
      return `${{d}}/${{m}}/${{y}}`;
    }}

    function fmtShortDate(iso) {{
      if (!iso || typeof iso !== 'string') return '';
      const [, m, d] = iso.split('-');
      return `${{d}}/${{m}}`;
    }}

    function fmtMoney(v) {{
      return Number(v || 0).toLocaleString('pt-BR', {{ style: 'currency', currency: 'BRL' }});
    }}

    function updateCalendarSummaryAndSelection() {{
      document.querySelectorAll('#calDaysGrid .cal-day[data-date]').forEach(btn => {{
        const iso = btn.dataset.date;
        const isStart = iso === draftStart;
        const isEnd = iso === draftEnd;
        const inRange = Boolean(draftStart && draftEnd && iso > draftStart && iso < draftEnd);
        btn.classList.toggle('is-start', isStart);
        btn.classList.toggle('is-end', isEnd);
        btn.classList.toggle('in-range', inRange);
      }});

      const summaryEl = document.getElementById('calRangeSummary');
      if (draftStart === draftEnd) {{
        summaryEl.innerHTML = `Data única: <strong>${{escHtml(fmtDate(draftStart))}}</strong>`;
      }} else {{
        summaryEl.innerHTML = `<strong>${{escHtml(fmtShortDate(draftStart))}}</strong> &gt; <strong>${{escHtml(fmtDate(draftEnd))}}</strong>`;
      }}

      const pendingChange = draftStart !== appliedStart || draftEnd !== appliedEnd;
      const searchBtn = document.getElementById('searchTicketsBtn');
      searchBtn.classList.toggle('has-pending', pendingChange);

      const chipEl = document.getElementById('focusCalendarChip');
      if (appliedStart === TODAY_ISO && appliedEnd === DEFAULT_END_ISO) {{
        chipEl.textContent = `Período: próximos 30 dias (${{fmtShortDate(appliedStart)}} > ${{fmtShortDate(appliedEnd)}})`;
      }} else if (appliedStart === appliedEnd) {{
        chipEl.textContent = `Data: ${{fmtDate(appliedStart)}}`;
      }} else {{
        chipEl.textContent = `Período: ${{fmtShortDate(appliedStart)}} > ${{fmtDate(appliedEnd)}}`;
      }}
    }}

    function renderCalendar() {{
      const titleEl = document.getElementById('calMonthTitle');
      titleEl.textContent = `${{MONTHS_PT[calViewMonth]}} ${{calViewYear}}`;

      const todayYear = Number(TODAY_ISO.slice(0, 4));
      const todayMonth = Number(TODAY_ISO.slice(5, 7)) - 1;
      document.getElementById('calPrevBtn').disabled =
        calViewYear < todayYear || (calViewYear === todayYear && calViewMonth <= todayMonth);

      const firstDay = new Date(calViewYear, calViewMonth, 1);
      const startOffset = (firstDay.getDay() + 6) % 7;
      const daysInMonth = new Date(calViewYear, calViewMonth + 1, 0).getDate();

      let cellsHtml = '';
      for (let i = 0; i < startOffset; i++) {{
        cellsHtml += `<span class="cal-day is-empty"></span>`;
      }}

      for (let day = 1; day <= daysInMonth; day++) {{
        const iso = `${{calViewYear}}-${{String(calViewMonth + 1).padStart(2, '0')}}-${{String(day).padStart(2, '0')}}`;
        const isPast = iso < TODAY_ISO;
        const isToday = iso === TODAY_ISO;

        const cls = [
          'cal-day',
          isPast ? 'is-past' : '',
          isToday ? 'is-today' : ''
        ].filter(Boolean).join(' ');

        cellsHtml += `
          <button
            type="button"
            class="${{cls}}"
            data-date="${{iso}}"
            ${{isPast ? 'disabled' : ''}}
            aria-label="${{fmtDate(iso)}}"
          >${{day}}</button>
        `;
      }}

      document.getElementById('calDaysGrid').innerHTML = cellsHtml;
      updateCalendarSummaryAndSelection();
    }}

    document.getElementById('calPrevBtn').addEventListener('click', () => {{
      calViewMonth -= 1;
      if (calViewMonth < 0) {{
        calViewMonth = 11;
        calViewYear -= 1;
      }}
      renderCalendar();
    }});

    document.getElementById('calNextBtn').addEventListener('click', () => {{
      calViewMonth += 1;
      if (calViewMonth > 11) {{
        calViewMonth = 0;
        calViewYear += 1;
      }}
      renderCalendar();
    }});

    document.getElementById('calDaysGrid').addEventListener('click', (e) => {{
      const btn = e.target.closest('.cal-day[data-date]');
      if (!btn || btn.disabled) return;
      const clicked = btn.dataset.date;
      if (!awaitingRangeEnd || clicked < draftStart) {{
        draftStart = clicked;
        draftEnd = clicked;
        awaitingRangeEnd = true;
      }} else {{
        draftEnd = clicked;
        awaitingRangeEnd = false;
      }}
      updateCalendarSummaryAndSelection();
    }});

    document.getElementById('calDefault30Btn').addEventListener('click', async () => {{
      draftStart = TODAY_ISO;
      draftEnd = DEFAULT_END_ISO;
      appliedStart = TODAY_ISO;
      appliedEnd = DEFAULT_END_ISO;
      awaitingRangeEnd = false;
      calViewYear = Number(TODAY_ISO.slice(0, 4));
      calViewMonth = Number(TODAY_ISO.slice(5, 7)) - 1;
      currentPage = 1;
      renderCalendar();
      await executeTicketSearch();
    }});

    document.getElementById('searchTicketsBtn').addEventListener('click', async () => {{
      appliedStart = draftStart;
      appliedEnd = draftEnd || draftStart;
      awaitingRangeEnd = false;
      currentPage = 1;
      renderCalendar();
      await executeTicketSearch();
    }});

    document.getElementById('focusCalendarChip').addEventListener('click', () => {{
      document.getElementById('calendarCard').scrollIntoView({{ behavior: 'smooth', block: 'center' }});
    }});

    // CRIPTOGRAFIA SHA-256 (Web Crypto + fallback puro JS para qualquer contexto HTTP)
    function sha256PureJs(ascii) {{
      function rightRotate(value, amount) {{
        return (value >>> amount) | (value << (32 - amount));
      }}
      const mathPow = Math.pow;
      const maxWord = mathPow(2, 32);
      let result = '';
      const words = [];
      const asciiBitLength = ascii.length * 8;
      let hash = [];
      const k = [];
      let primeCounter = 0;
      const isComposite = {{}};
      for (let candidate = 2; primeCounter < 64; candidate++) {{
        if (!isComposite[candidate]) {{
          for (let i = 0; i < 313; i += candidate) isComposite[i] = candidate;
          hash[primeCounter] = (mathPow(candidate, 0.5) * maxWord) | 0;
          k[primeCounter++] = (mathPow(candidate, 1 / 3) * maxWord) | 0;
        }}
      }}
      ascii += '\\x80';
      while ((ascii.length % 64) - 56) ascii += '\\x00';
      for (let i = 0; i < ascii.length; i++) {{
        const j = ascii.charCodeAt(i);
        words[i >> 2] |= j << (((3 - i) % 4) * 8);
      }}
      words[words.length] = (asciiBitLength / maxWord) | 0;
      words[words.length] = asciiBitLength;
      for (let j = 0; j < words.length;) {{
        const w = words.slice(j, (j += 16));
        const oldHash = hash.slice(0);
        for (let i = 0; i < 64; i++) {{
          const w15 = w[i - 15], w2 = w[i - 2];
          const a = hash[0], e = hash[4];
          const temp1 =
            hash[7] +
            (rightRotate(e, 6) ^ rightRotate(e, 11) ^ rightRotate(e, 25)) +
            ((e & hash[5]) ^ (~e & hash[6])) +
            k[i] +
            (w[i] =
              i < 16
                ? w[i]
                : (w[i - 16] +
                    (rightRotate(w15, 7) ^ rightRotate(w15, 18) ^ (w15 >>> 3)) +
                    w[i - 7] +
                    (rightRotate(w2, 17) ^ rightRotate(w2, 19) ^ (w2 >>> 10))) |
                  0);
          const temp2 =
            (rightRotate(a, 2) ^ rightRotate(a, 13) ^ rightRotate(a, 22)) +
            ((a & hash[1]) ^ (a & hash[2]) ^ (hash[1] & hash[2]));
          hash = [(temp1 + temp2) | 0].concat(hash);
          hash[4] = (hash[4] + temp1) | 0;
          hash.pop();
        }}
        for (let i = 0; i < 8; i++) hash[i] = (hash[i] + oldHash[i]) | 0;
      }}
      for (let i = 0; i < 8; i++) {{
        for (let j = 3; j + 1; j--) {{
          const b = (hash[i] >> (j * 8)) & 255;
          result += (b < 16 ? '0' : '') + b.toString(16);
        }}
      }}
      return result;
    }}

    async function sha256Hex(str) {{
      if (window.crypto && window.crypto.subtle) {{
        const bytes = new TextEncoder().encode(str);
        const digest = await window.crypto.subtle.digest('SHA-256', bytes);
        return Array.from(new Uint8Array(digest)).map(b => b.toString(16).padStart(2, '0')).join('');
      }}
      const utf8Bytes = unescape(encodeURIComponent(str));
      return sha256PureJs(utf8Bytes);
    }}

    function randomUuid() {{
      if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
      return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {{
        const r = (Math.random() * 16) | 0;
        return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
      }});
    }}

    // CLIENTE HÍBRIDO DE BUSCA (trips.json + server.py opcional + BFF ClickBus direto)
    const browserRouteCache = new Map();

    async function bffGetJsonBrowser(relativePath, signal) {{
      for (let attempt = 0; attempt < 3; attempt++) {{
        if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
        const fpCb = `SEARCH-MFE-SID-${{randomUuid()}}`;
        const txId = `SEARCH-MFE-${{randomUuid()}}`;
        const payload = JSON.stringify({{
          s: CB_PX_SALT,
          u: relativePath,
          e: {{ 'fp-cb': fpCb, 'user-agent': navigator.userAgent }}
        }});
        const token = await sha256Hex(payload);

        const res = await fetch(BFF_BASE_URL + relativePath, {{
          method: 'GET',
          mode: 'cors',
          signal,
          headers: {{
            'Accept': 'application/json',
            'fp-cb': fpCb,
            'x-transaction-id': txId,
            'st-cb-px': token,
            'cb-front-version': CB_FRONT_VER
          }}
        }});

        if (res.status === 404) return null;
        if (res.status === 429) {{
          if (attempt < 2) {{
            await new Promise(r => setTimeout(r, 1800 * (attempt + 1)));
            continue;
          }}
          throw new Error('Limite temporário de requisições da ClickBus (HTTP 429). Tente um intervalo menor.');
        }}
        if (!res.ok) {{
          throw new Error(`Serviço de passagens retornou HTTP ${{res.status}}.`);
        }}
        return await res.json();
      }}
      return null;
    }}

    function buildClientSeatMapUrl(tripId, originSlug, destSlug) {{
      const params = new URLSearchParams({{
        tripId: String(tripId),
        clientId: '2',
        isLowFare: 'false',
        isInTransit: 'false',
        discount: 'true',
        type: 'direct',
        isMultiTrip: 'false',
        hasReturn: 'false',
        isReturn: 'false',
        flow: 'mfe',
        hideAddToOrder: 'false',
        routeOrigin: originSlug,
        routeDestination: destSlug
      }});
      return `${{WEB_BASE_URL}}/viagem?${{params.toString()}}`;
    }}

    function getTripDirection(r) {{
      if (r.direction === 'volta') return 'volta';
      if (r.destination_slug === currentOrigin.slug && r.origin_slug && r.origin_slug !== currentOrigin.slug) {{
        return 'volta';
      }}
      return 'ida';
    }}

    function getTripPartner(r) {{
      if (getTripDirection(r) === 'volta') {{
        const uf = r.origin_uf || 'BR';
        return {{
          label: r.origin_label || r.destination_label || uf,
          uf,
          state_name: r.origin_state_name || STATE_NAMES[uf] || uf,
          flag_url: r.origin_flag_url || FLAGS[uf] || ''
        }};
      }}
      const uf = r.uf || 'BR';
      return {{
        label: r.destination_label || uf,
        uf,
        state_name: r.state_name || STATE_NAMES[uf] || uf,
        flag_url: r.flag_url || FLAGS[uf] || ''
      }};
    }}

    function formatSeatsLabel(count) {{
      const n = Number(count) || 0;
      return `${{n}}V`;
    }}

    function formatOfferBadgeText(seats, price, isFree, isEstimated = false) {{
      const n = Number(seats) || 0;
      const p = Number(price) || 0;
      if (isFree) {{
        return `${{n}}V • Grátis (${{fmtMoney(p)}})`;
      }}
      if (p > 0) {{
        return `${{n}}V • 50% (${{isEstimated ? '~' : ''}}${{fmtMoney(p)}})`;
      }}
      return `${{n}}V • 50% (Preço n/d)`;
    }}

    function formatOfferTitle(seats, price, isFree, isEstimated = false, regularPrice = 0) {{
      const n = Number(seats) || 0;
      const p = Number(price) || 0;
      const reg = Number(regularPrice) || 0;
      const voucherWord = n === 1 ? 'Voucher' : 'Vouchers';
      const regPart = reg > 0 ? ` (Tarifa cheia: ${{fmtMoney(reg)}})` : '';
      if (isFree) {{
        return `${{n}} ${{voucherWord}} • ID Jovem 100% Grátis (${{fmtMoney(p)}} cada)${{regPart}}`;
      }}
      if (p > 0) {{
        const estNote = isEstimated ? ' [valor estimado de 50% — fonte retornou R$ 0,00]' : '';
        return `${{n}} ${{voucherWord}} • ID Jovem 50% (${{fmtMoney(p)}} cada)${{regPart}}${{estNote}}`;
      }}
      return `${{n}} ${{voucherWord}} • ID Jovem 50% (preço não informado pela fonte)${{regPart}}`;
    }}

    function showBookingFeedback(message, fallbackUrl = '', isError = false) {{
      const banner = document.getElementById('bookingFeedbackBanner');
      const textEl = document.getElementById('bookingFeedbackText');
      const linkEl = document.getElementById('bookingFallbackLink');
      if (!banner || !textEl || !linkEl) return;
      textEl.textContent = message;
      banner.classList.toggle('is-error', Boolean(isError));
      if (fallbackUrl) {{
        linkEl.href = safeHttpUrl(fallbackUrl);
        linkEl.style.display = 'inline-flex';
      }} else {{
        linkEl.style.display = 'none';
      }}
      banner.classList.add('show');
    }}

    document.getElementById('bookingFeedbackClose')?.addEventListener('click', () => {{
      document.getElementById('bookingFeedbackBanner')?.classList.remove('show');
    }});

    function getIdJovemStatus(trip) {{
      if (!trip) return 'sold_out';
      if (trip._soldOutConfirmed || trip.id_jovem_status === 'sold_out') return 'sold_out';
      const s100 = Number(trip.id_jovem_100_seats || 0);
      const s50 = Number(trip.id_jovem_50_seats || 0);
      if (s100 <= 0 && s50 <= 0) return 'sold_out';
      if (trip.id_jovem_status === 'confirmed' || trip.validation_status === 'verified') return 'confirmed';
      return 'unverified';
    }}

    function isTripDeparted(trip, nowRef = new Date()) {{
      if (!trip || !trip.date) return true;
      const y = nowRef.getFullYear();
      const m = String(nowRef.getMonth() + 1).padStart(2, '0');
      const d = String(nowRef.getDate()).padStart(2, '0');
      const todayIso = `${{y}}-${{m}}-${{d}}`;
      if (trip.date < todayIso) return true;
      if (trip.date === todayIso && trip.departure_time) {{
        const hh = String(nowRef.getHours()).padStart(2, '0');
        const mm = String(nowRef.getMinutes()).padStart(2, '0');
        if (String(trip.departure_time).slice(0, 5) <= `${{hh}}:${{mm}}`) return true;
      }}
      return false;
    }}

    function proceedToBooking(trip) {{
      if (!trip) return;
      const origSlug = trip.origin_slug || currentOrigin.slug;
      const destSlug = trip.destination_slug;
      const seatMapUrl = safeHttpUrl(
        trip.seat_map_url || buildClientSeatMapUrl(trip.trip_id, origSlug, destSlug)
      );
      const opened = window.open(seatMapUrl, '_blank', 'noopener,noreferrer');
      if (!opened) {{
        window.location.assign(seatMapUrl);
      }}
    }}

    async function revalidateTripInBackground(trip) {{
      if (!trip || trip._revalidating || trip._revalidatedOk) return;
      trip._revalidating = true;
      trip._revalidationMessage = 'Verificando disponibilidade ID Jovem ao vivo...';
      const statusElInit = document.getElementById('drawerBookingStatus');
      if (statusElInit) statusElInit.textContent = trip._revalidationMessage;
      try {{
        const origSlug = trip.origin_slug || currentOrigin.slug;
        const destSlug = trip.destination_slug;
        const freshTrips = await scanRouteDateLive(origSlug, destSlug, trip.date, undefined, getTripDirection(trip), true);
        const match = freshTrips.find(f => f.company === trip.company && f.departure_time === trip.departure_time)
          || freshTrips.find(f => f.trip_id === trip.trip_id);
        if (!match || (Number(match.id_jovem_100_seats) <= 0 && Number(match.id_jovem_50_seats) <= 0)) {{
          trip._soldOutConfirmed = true;
          trip.id_jovem_status = 'sold_out';
          trip.id_jovem_100_seats = 0;
          trip.id_jovem_50_seats = 0;
          selected.delete(getTripKey(trip));
          saveSelected();
          const msg = `A viagem ${{trip.company}} (${{fmtDate(trip.date)}} às ${{trip.departure_time}}) não possui mais vagas ID Jovem disponíveis na ClickBus e foi removida da lista.`;
          trip._revalidationMessage = msg;
          showBookingFeedback(msg, trip.search_url, true);
          render();
        }} else {{
          trip._soldOutConfirmed = false;
          trip._revalidatedOk = true;
          trip.validation_status = match.validation_status || 'verified';
          trip.id_jovem_status = match.id_jovem_status || (trip.validation_status === 'verified' ? 'confirmed' : 'unverified');
          trip.trip_id = match.trip_id;
          trip.id_jovem_100_seats = match.id_jovem_100_seats;
          trip.id_jovem_100_price = match.id_jovem_100_price;
          trip.id_jovem_50_seats = match.id_jovem_50_seats;
          trip.id_jovem_50_price = match.id_jovem_50_price;
          trip.id_jovem_50_price_estimated = match.id_jovem_50_price_estimated;
          trip.seat_map_url = match.seat_map_url;
          trip.search_url = match.search_url || trip.search_url;
          trip._revalidationMessage = 'Vagas ID Jovem confirmadas ao vivo.';
          render();
        }}
      }} catch (_) {{
        trip._revalidationMessage = 'Não foi possível verificar ao vivo; abra a rota na ClickBus para confirmar.';
        const statusElErr = document.getElementById('drawerBookingStatus');
        if (statusElErr) statusElErr.textContent = trip._revalidationMessage;
      }} finally {{
        trip._revalidating = false;
      }}
    }}

    async function scanRouteDateLive(fromHub, toHub, dateIso, signal, direction = 'ida', forceRefresh = false) {{
      const originSlug = typeof fromHub === 'string' ? fromHub : fromHub.slug;
      const destSlug = typeof toHub === 'string' ? toHub : toHub.slug;
      const cacheKey = `${{originSlug}}__${{destSlug}}__${{dateIso}}`;
      if (!forceRefresh && browserRouteCache.has(cacheKey)) {{
        return browserRouteCache.get(cacheKey).map(item => ({{ ...item, direction }}));
      }}

      // Caminho 1: servidor local híbrido (server.py) se estiver rodando
      if (localApiAvailable) {{
        const qs = new URLSearchParams({{ origin: originSlug, destination: destSlug, date: dateIso }});
        const res = await fetch(`./api/search?${{qs.toString()}}`, {{ signal }});
        if (res.status === 429) {{
          throw new Error('Muitas requisições seguidas no servidor local. Aguarde alguns segundos.');
        }}
        if (res.ok) {{
          const data = await res.json();
          const trips = (Array.isArray(data.trips) ? data.trips : []).map(item => ({{ ...item, direction }}));
          browserRouteCache.set(cacheKey, trips);
          return trips;
        }}
      }}

      // Caminho 2: BFF ClickBus direto pelo navegador (compatível com GitHub Pages)
      const relV6 = `/web/api/v6/trips?from=${{encodeURIComponent(originSlug)}}&to=${{encodeURIComponent(destSlug)}}&departureDate=${{encodeURIComponent(dateIso)}}&clientId=2`;
      const v6 = await bffGetJsonBrowser(relV6, signal);
      const rawTrips = Array.isArray(v6?.trips) ? v6.trips : [];

      const candidates = rawTrips.filter(t => {{
        const p0 = (t?.parts || [])[0];
        if (!p0) return false;
        const cls = String(p0?.serviceClass?.name || '').toLowerCase();
        const opts = t?.options || {{}};
        if ('isGratuityTrip' in opts && !opts.isGratuityTrip) return false;
        return cls.includes('convencional') && opts.isGratuityTrip !== false && opts.hasGratuityCheckout !== false;
      }});

      const [yy, mm, dd] = dateIso.split('-').map(Number);
      const weekday = WEEKDAYS_PT[new Date(yy, mm - 1, dd).getDay()];
      const found = [];

      const origUf = fromHub.uf || currentOrigin.uf;
      const origCity = fromHub.city || currentOrigin.city;
      const destUf = toHub.uf || currentOrigin.uf;
      const destCity = toHub.city || currentOrigin.city;

      const isTierEnabled = (tier) => {{
        if (!tier) return false;
        if (tier.isAvailable === false || tier.available === false || tier.enabled === false) return false;
        return true;
      }};

      for (const t of candidates) {{
        if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
        const p0 = t.parts[0];
        const tripId = String(p0.tripId || '');
        if (!tripId) continue;

        const detail = await bffGetJsonBrowser(`/web/api/v5/trips/${{encodeURIComponent(tripId)}}?clientId=2&discount=true`, signal);
        if (!detail || detail.isSoldOut === true) continue;

        const discounts = detail.discounts || {{}};
        const y100 = discounts.youngIdFullPrice || {{}};
        const y50 = discounts.youngIdPartialPrice || {{}};
        const rawS100 = isTierEnabled(y100) ? Number(y100.availableSeats ?? y100.amount ?? 0) : 0;
        const rawS50 = isTierEnabled(y50) ? Number(y50.availableSeats ?? y50.amount ?? 0) : 0;

        const regPrice = Number(t.price ?? p0.price ?? 0);
        const p100 = y100.price !== undefined && y100.price !== null ? Number(y100.price) : 0;
        const p50FromApi = y50.price !== undefined && y50.price !== null ? Number(y50.price) : 0;
        let p50Estimated = false;
        let p50 = 0;
        if (p50FromApi > 0) {{
          p50 = p50FromApi;
        }} else if (regPrice > 0) {{
          p50 = Math.round((regPrice / 2) * 100) / 100;
          p50Estimated = true;
        }} else {{
          p50Estimated = true;
        }}

        let s100 = rawS100;
        let s50 = rawS50;
        let validationStatus = 'verified';
        let validationNote = 'Verificado na API ClickBus';

        if (s100 > 0 && regPrice > 0 && p100 >= regPrice * 0.25) {{
          if (s50 <= 0 && p100 <= regPrice * 0.65) {{
            s50 = s100;
            p50 = p100;
            p50Estimated = false;
          }}
          s100 = 0;
          validationStatus = 'unverified';
          validationNote = 'Percentual 100% divergente do valor; exibido apenas como 50%';
        }}

        if (s100 <= 0 && s50 <= 0) continue;

        found.push({{
          date: dateIso,
          weekday,
          company: String(p0?.travelCompany?.name || 'Desconhecida'),
          departure_time: String(p0?.departure?.time || '').slice(0, 5),
          arrival_time: String(p0?.arrival?.time || '').slice(0, 5),
          duration: String(t?.duration?.hours || p0?.duration || ''),
          service_class: String(p0?.serviceClass?.name || 'Convencional'),
          departure_terminal: String(p0?.departure?.name || ''),
          arrival_terminal: String(p0?.arrival?.name || ''),
          regular_price: regPrice,
          id_jovem_100_seats: s100,
          id_jovem_100_price: p100,
          id_jovem_50_seats: s50,
          id_jovem_50_price: p50,
          id_jovem_50_price_estimated: p50Estimated,
          has_online_gratuity: true,
          validation_status: validationStatus,
          validation_note: validationNote,
          id_jovem_status: validationStatus === 'verified' ? 'confirmed' : 'unverified',
          trip_id: tripId,
          origin_slug: originSlug,
          origin_label: `${{origCity}}, ${{origUf}}`,
          origin_uf: origUf,
          origin_state_name: STATE_NAMES[origUf] || origUf,
          origin_flag_url: FLAGS[origUf] || '',
          destination_slug: destSlug,
          destination_label: `${{destCity}}, ${{destUf}}`,
          uf: destUf,
          state_name: STATE_NAMES[destUf] || destUf,
          flag_url: FLAGS[destUf] || '',
          direction,
          seat_map_url: buildClientSeatMapUrl(tripId, originSlug, destSlug),
          search_url: `${{WEB_BASE_URL}}/onibus/${{encodeURIComponent(originSlug)}}/${{encodeURIComponent(destSlug)}}?departureDate=${{encodeURIComponent(dateIso)}}&gratuity=true`
        }});
      }}

      browserRouteCache.set(cacheKey, found);
      return found;
    }}

    function pickLiveDestinationsForOrigin(originObj) {{
      if (selectedTargetDest && selectedTargetDest.type === 'hub' && selectedTargetDest.hub && selectedTargetDest.hub.slug !== originObj.slug) {{
        return [selectedTargetDest.hub];
      }}
      let candidates = BRAZIL_HUBS.filter(h => h.slug !== originObj.slug && h.uf !== originObj.uf);
      if (filterState !== 'all') {{
        const stateFiltered = candidates.filter(h => h.uf === filterState);
        if (stateFiltered.length) return stateFiltered.slice(0, 6);
      }}
      candidates.sort((a, b) => {{
        const da = haversineKm(originObj.lat, originObj.lng, a.lat, a.lng) * (a.capital ? 0.82 : 1.15);
        const db = haversineKm(originObj.lat, originObj.lng, b.lat, b.lng) * (b.capital ? 0.82 : 1.15);
        return da - db;
      }});
      const picked = candidates.slice(0, 6);
      for (const nat of ['sao-paulo-sp-todos', 'rio-de-janeiro-rj-todos', 'brasilia-df', 'salvador-ba']) {{
        if (picked.length >= 8) break;
        if (!picked.some(p => p.slug === nat)) {{
          const hub = candidates.find(c => c.slug === nat);
          if (hub) picked.push(hub);
        }}
      }}
      return picked;
    }}

    function enumerateIsoDates(startIso, endIso, maxDays = 31) {{
      const list = [];
      let cur = startIso;
      while (cur <= endIso && list.length < maxDays) {{
        list.push(cur);
        cur = addDaysIso(cur, 1);
      }}
      return list;
    }}

    function deduplicateAndSortTrips(items) {{
      const map = new Map();
      for (const r of items) {{
        const k = `${{r.origin_slug || 'recife-pe-todos'}}_${{r.destination_slug}}_${{r.date}}_${{r.trip_id}}`;
        map.set(k, r);
      }}
      return Array.from(map.values()).sort((a, b) =>
        a.date.localeCompare(b.date) ||
        a.departure_time.localeCompare(b.departure_time) ||
        a.destination_label.localeCompare(b.destination_label)
      );
    }}

    async function executeTicketSearch() {{
      if (activeScanAbort) {{
        activeScanAbort.abort();
        activeScanAbort = null;
      }}
      isScanningLive = false;
      document.getElementById('liveScanBanner').classList.remove('show');

      const startIso = appliedStart;
      const endIso = appliedEnd >= appliedStart ? appliedEnd : appliedStart;

      // Mostrar skeletons imediatamente para feedback visual claro
      listState = 'loading';
      listErrorMessage = '';
      render();

      // Caso 1: Origem é Recife, PE -> usar dados em cache instantaneamente + complementar apenas datas fora do JSON se necessário
      if (currentOrigin.slug === DEFAULT_ORIGIN.slug && recifeTripsCache.length > 0) {{
        await new Promise(r => setTimeout(r, 140));
        const maxCachedDate = recifeTripsCache.reduce((acc, r) => (r.date > acc ? r.date : acc), '');
        const minCachedDate = recifeTripsCache.reduce((acc, r) => (!acc || r.date < acc ? r.date : acc), '');

        DATA = recifeTripsCache.filter(r => r.date >= startIso && r.date <= endIso);
        listState = 'ready';
        refreshDynamicFilterControls();
        render();

        if (endIso <= maxCachedDate && startIso >= minCachedDate) {{
          return;
        }}
        // Se o usuário escolheu datas além do cache estático de Recife, busca apenas os dias faltantes!
        const missingStart = startIso > maxCachedDate ? startIso : addDaysIso(maxCachedDate, 1);
        if (missingStart <= endIso) {{
          await runProgressiveLiveScan(currentOrigin, missingStart, endIso, DATA.slice());
        }}
        return;
      }}

      // Caso 2: Outra cidade de origem (GPS ou manual) -> busca progressiva em lotes
      await runProgressiveLiveScan(currentOrigin, startIso, endIso, []);
    }}

    async function runProgressiveLiveScan(originObj, startIso, endIso, seedTrips = []) {{
      const abortCtrl = new AbortController();
      activeScanAbort = abortCtrl;
      isScanningLive = true;

      const destinations = pickLiveDestinationsForOrigin(originObj);
      const rawDates = enumerateIsoDates(startIso, endIso, 21);
      // Priorizar datas com maior chance de vagas ANTT disponíveis (+3d em diante primeiro, depois hoje..+2d)
      const dates = rawDates.length > 4
        ? rawDates.slice(3).concat(rawDates.slice(0, 3))
        : rawDates;
      const tasks = [];
      // Capitais primeiro para mostrar resultados mais rápido
      const capitalsFirst = destinations.slice().sort((a, b) => Number(Boolean(b.capital)) - Number(Boolean(a.capital)));
      for (const d of dates) {{
        for (const dest of capitalsFirst) {{
          tasks.push({{ date: d, from: originObj, to: dest, direction: 'ida' }});
          tasks.push({{ date: d, from: dest, to: originObj, direction: 'volta' }});
        }}
      }}

      if (!tasks.length) {{
        DATA = seedTrips;
        listState = 'ready';
        isScanningLive = false;
        refreshDynamicFilterControls();
        render();
        return;
      }}

      let accumulated = seedTrips.slice();
      if (accumulated.length > 0) {{
        DATA = accumulated;
        listState = 'ready';
      }} else {{
        DATA = [];
        listState = 'loading';
      }}
      render();

      const banner = document.getElementById('liveScanBanner');
      const bannerText = document.getElementById('liveScanText');
      banner.classList.add('show');

      let completed = 0;
      let errorCount = 0;
      let lastErrorText = '';
      let cursor = 0;
      const concurrency = 3;

      async function worker() {{
        while (cursor < tasks.length && !abortCtrl.signal.aborted) {{
          const idx = cursor++;
          const task = tasks[idx];
          try {{
            const found = await scanRouteDateLive(task.from, task.to, task.date, abortCtrl.signal, task.direction);
            if (abortCtrl.signal.aborted) return;
            completed += 1;
            if (found.length > 0) {{
              accumulated = deduplicateAndSortTrips(accumulated.concat(found));
              DATA = accumulated;
              listState = 'ready';
              refreshDynamicFilterControls();
              render();
            }}
          }} catch (err) {{
            if (err?.name === 'AbortError' || abortCtrl.signal.aborted) return;
            completed += 1;
            errorCount += 1;
            lastErrorText = err?.message || 'Falha de rede ao consultar rotas.';
          }}

          bannerText.textContent =
            `Varrendo rotas de ${{originObj.city}}, ${{originObj.uf}}: ${{completed}}/${{tasks.length}} consultadas • ${{accumulated.length}} viagens ID Jovem`;

          if (!localApiAvailable && !abortCtrl.signal.aborted) {{
            await new Promise(r => setTimeout(r, 220));
          }}
        }}
      }}

      await Promise.all(Array.from({{ length: Math.min(concurrency, tasks.length) }}, () => worker()));

      if (activeScanAbort === abortCtrl) {{
        activeScanAbort = null;
        isScanningLive = false;
        banner.classList.remove('show');

        if (accumulated.length === 0 && errorCount > 0 && errorCount >= Math.ceil(tasks.length * 0.6)) {{
          listState = 'error';
          listErrorMessage = lastErrorText || 'Não foi possível consultar a API de passagens neste momento.';
        }} else {{
          DATA = accumulated;
          listState = 'ready';
        }}
        refreshDynamicFilterControls();
        render();
      }}
    }}

    document.getElementById('stopScanBtn').addEventListener('click', () => {{
      if (activeScanAbort) {{
        activeScanAbort.abort();
        activeScanAbort = null;
      }}
      isScanningLive = false;
      document.getElementById('liveScanBanner').classList.remove('show');
      listState = 'ready';
      refreshDynamicFilterControls();
      render();
    }});

    // CHIPS DE ESTADOS, TRANSPORTADORAS E CIDADES
    function getTripKey(r) {{
      return `${{r.origin_slug || 'recife-pe-todos'}}_${{r.trip_id}}_${{r.date}}_${{r.destination_slug}}`;
    }}

    function getSelectedTrips() {{
      return DATA.filter(r => selected.has(getTripKey(r)));
    }}

    function renderStateFlags() {{
      const bar = document.getElementById('stateFlagsBar');
      const allDestUfs = Object.keys(STATE_NAMES).filter(uf => uf !== currentOrigin.uf);
      allDestUfs.sort((a, b) => {{
        const hasA = DATA.some(d => getTripPartner(d).uf === a) ? 0 : 1;
        const hasB = DATA.some(d => getTripPartner(d).uf === b) ? 0 : 1;
        if (hasA !== hasB) return hasA - hasB;
        return (STATE_NAMES[a] || a).localeCompare(STATE_NAMES[b] || b, 'pt-BR');
      }});
      const originFlag = safeHttpUrl(FLAGS[currentOrigin.uf] || FLAGS['PE']);

      const maxInitial = window.innerWidth <= 768 ? 6 : 10;
      let visibleUfs = statesExpanded ? allDestUfs : allDestUfs.slice(0, maxInitial);
      if (!statesExpanded && filterState !== 'all' && !visibleUfs.includes(filterState) && allDestUfs.includes(filterState)) {{
        visibleUfs = visibleUfs.slice(0, Math.max(1, maxInitial - 1)).concat(filterState);
      }}
      const hiddenCount = Math.max(0, allDestUfs.length - visibleUfs.length);

      let html = `
        <button type="button" class="state-pill ${{filterState === 'all' ? 'active' : ''}}" data-uf="all">
          <img class="flag-icon" src="${{originFlag}}" alt="${{escHtml(currentOrigin.uf)}}" />
          <span>Todos (${{DATA.length}})</span>
          <span class="chevron">&gt;</span>
        </button>
      `;

      visibleUfs.forEach(uf => {{
        const items = DATA.filter(d => getTripPartner(d).uf === uf);
        const stateName = STATE_NAMES[uf] || items[0]?.state_name || uf;
        const c100 = items.filter(d => d.id_jovem_100_seats > 0).length;
        const flag = safeHttpUrl(FLAGS[uf] || originFlag);
        const badgeText = items.length > 0
          ? (c100 > 0 ? `${{c100}} grátis` : `${{items.length}}`)
          : 'Buscar';
        const uncachedCls = items.length === 0 && filterState !== uf ? 'is-uncached' : '';
        html += `
          <button type="button" class="state-pill ${{uncachedCls}} ${{filterState === uf ? 'active' : ''}}" data-uf="${{escHtml(uf)}}">
            <img class="flag-icon" src="${{flag}}" alt="${{escHtml(uf)}}" />
            <span>${{escHtml(stateName)}} (${{escHtml(uf)}})</span>
            <span class="state-count">${{escHtml(badgeText)}}</span>
            <span class="chevron">&gt;</span>
          </button>
        `;
      }});

      if (allDestUfs.length > maxInitial) {{
        html += `
          <button type="button" class="state-pill state-expand-btn" id="toggleStatesExpandBtn" data-expand-states="true" aria-expanded="${{statesExpanded ? 'true' : 'false'}}">
            <span>${{statesExpanded ? 'Ver menos' : `Ver mais (+${{hiddenCount}})`}}</span>
            <span class="chevron">${{statesExpanded ? '▲' : '▼'}}</span>
          </button>
        `;
      }}
      bar.innerHTML = html;
    }}

    document.getElementById('stateFlagsBar').addEventListener('click', async (e) => {{
      const expandBtn = e.target.closest('[data-expand-states]');
      if (expandBtn) {{
        statesExpanded = !statesExpanded;
        renderStateFlags();
        return;
      }}
      const pill = e.target.closest('.state-pill[data-uf]');
      if (!pill) return;
      filterState = pill.dataset.uf;
      filterDest = 'all';
      currentPage = 1;
      populateDestSelect();
      renderStateFlags();
      document.getElementById('activeStateLabel').textContent =
        filterState === 'all' ? `${{currentOrigin.uf}} > Todos os Estados` : `${{currentOrigin.uf}} <> ${{filterState}}`;
      selectedTargetDest = filterState === 'all' ? null : {{ type: 'state', uf: filterState, label: `${{STATE_NAMES[filterState] || filterState}} (${{filterState}})` }};
      syncRouteDestLabel();
      render();

      // Se o estado clicado ainda não possui viagens carregadas em memória, faz busca ao vivo direcionada
      if (filterState !== 'all' && !DATA.some(d => getTripPartner(d).uf === filterState)) {{
        if (activeScanAbort) {{
          activeScanAbort.abort();
          activeScanAbort = null;
        }}
        await runProgressiveLiveScan(currentOrigin, appliedStart, appliedEnd, DATA.slice());
      }}
    }});

    function renderCarrierChips() {{
      const box = document.getElementById('carriersChips');
      const companies = Array.from(new Set(DATA.map(d => d.company))).filter(Boolean).sort();
      let html = `
        <button type="button" class="carrier-chip ${{filterCompany === 'all' ? 'active' : ''}}" data-carrier="all">
          <span>Todas (${{DATA.length}}) &gt;</span>
        </button>
      `;
      companies.forEach(c => {{
        const count = DATA.filter(d => d.company === c).length;
        const c100 = DATA.filter(d => d.company === c && d.id_jovem_100_seats > 0).length;
        const label = c100 > 0 ? `${{c}} (${{c100}} grátis / ${{count}})` : `${{c}} (${{count}})`;
        html += `
          <button type="button" class="carrier-chip ${{filterCompany === c ? 'active' : ''}}" data-carrier="${{escHtml(c)}}">
            <span class="status-dot online"></span>
            <span>${{escHtml(label)}} &gt;</span>
          </button>
        `;
      }});
      ['Expresso Guanabara', 'Viação Progresso', 'Nova Itapemirim'].forEach(ext => {{
        if (!companies.includes(ext)) {{
          html += `
            <a class="carrier-chip" href="#extCarriersCard" data-scroll-ext="true">
              <span class="status-dot counter"></span>
              <span>${{escHtml(ext)}} (Site/TIP) &gt;</span>
            </a>
          `;
        }}
      }});
      box.innerHTML = html;
    }}

    document.getElementById('carriersChips').addEventListener('click', (e) => {{
      const extLink = e.target.closest('[data-scroll-ext]');
      if (extLink) {{
        e.preventDefault();
        document.getElementById('extCarriersCard').scrollIntoView({{ behavior: 'smooth' }});
        return;
      }}
      const btn = e.target.closest('.carrier-chip[data-carrier]');
      if (!btn) return;
      filterCompany = btn.dataset.carrier;
      currentPage = 1;
      renderCarrierChips();
      render();
    }});

    function populateDestSelect() {{
      const sel = document.getElementById('destSelect');
      const subset = filterState === 'all' ? DATA : DATA.filter(d => getTripPartner(d).uf === filterState);
      const dests = Array.from(new Set(subset.map(d => getTripPartner(d).label))).filter(Boolean).sort();
      sel.innerHTML = '';

      const allOpt = document.createElement('option');
      allOpt.value = 'all';
      allOpt.textContent = `Todas as Cidades (${{dests.length}})`;
      sel.appendChild(allOpt);

      dests.forEach(d => {{
        const matches = subset.filter(x => getTripPartner(x).label === d);
        const c100 = matches.filter(x => x.id_jovem_100_seats > 0).length;
        const total = matches.length;
        const opt = document.createElement('option');
        opt.value = d;
        opt.textContent = c100 > 0 ? `${{d}} (${{c100}} grátis / ${{total}})` : `${{d}} (${{total}})`;
        sel.appendChild(opt);
      }});

      if (dests.includes(filterDest)) {{
        sel.value = filterDest;
      }} else {{
        filterDest = 'all';
        sel.value = 'all';
      }}
    }}

    function refreshDynamicFilterControls() {{
      renderStateFlags();
      renderCarrierChips();
      populateDestSelect();
    }}

    document.getElementById('destSelect').addEventListener('change', e => {{
      filterDest = e.target.value;
      selectedTargetDest = filterDest === 'all'
        ? (filterState !== 'all' ? {{ type: 'state', uf: filterState, label: `${{STATE_NAMES[filterState] || filterState}} (${{filterState}})` }} : null)
        : {{ type: 'hub', uf: filterState, label: filterDest }};
      syncRouteDestLabel();
      currentPage = 1;
      render();
    }});
    document.getElementById('weekdaySelect').addEventListener('change', e => {{
      filterWeekday = e.target.value;
      currentPage = 1;
      render();
    }});
    document.getElementById('searchBox').addEventListener('input', e => {{
      query = e.target.value.trim().toLowerCase();
      currentPage = 1;
      render();
    }});
    document.getElementById('pageSizeSelect').addEventListener('change', e => {{
      pageSize = Number(e.target.value) || 20;
      currentPage = 1;
      render();
    }});

    document.querySelectorAll('[data-filter]').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        filterType = btn.dataset.filter;
        currentPage = 1;
        render();
      }});
    }});

    document.getElementById('resetBtn').addEventListener('click', async () => {{
      filterState = 'all';
      filterDest = 'all';
      selectedTargetDest = null;
      syncRouteDestLabel();
      filterCompany = 'all';
      filterWeekday = 'all';
      filterType = 'all';
      query = '';
      pageSize = 20;
      currentPage = 1;
      document.getElementById('weekdaySelect').value = 'all';
      document.getElementById('pageSizeSelect').value = '20';
      document.getElementById('searchBox').value = '';
      document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
      document.querySelector('[data-filter="all"]').classList.add('active');

      const datesChanged = appliedStart !== TODAY_ISO || appliedEnd !== DEFAULT_END_ISO;
      draftStart = TODAY_ISO;
      draftEnd = DEFAULT_END_ISO;
      appliedStart = TODAY_ISO;
      appliedEnd = DEFAULT_END_ISO;
      awaitingRangeEnd = false;
      renderCalendar();

      if (datesChanged) {{
        await executeTicketSearch();
      }} else {{
        refreshDynamicFilterControls();
        render();
      }}
    }});

    function getFilteredRows() {{
      const nowRef = new Date();
      return DATA.filter(r => {{
        if (getIdJovemStatus(r) === 'sold_out') return false;
        if (isTripDeparted(r, nowRef)) return false;
        const id = getTripKey(r);
        const dir = getTripDirection(r);
        const partner = getTripPartner(r);
        if (filterState !== 'all' && partner.uf !== filterState) return false;
        if (filterDest !== 'all' && partner.label !== filterDest) return false;
        if (filterCompany !== 'all' && r.company !== filterCompany) return false;
        if (filterWeekday !== 'all' && r.weekday !== filterWeekday) return false;
        if (appliedStart && r.date < appliedStart) return false;
        if (appliedEnd && r.date > appliedEnd) return false;
        if (filterType === '100' && r.id_jovem_100_seats <= 0) return false;
        if (filterType === '50' && r.id_jovem_50_seats <= 0) return false;
        if (filterType === 'cheap' && (r.id_jovem_100_seats <= 0 && r.id_jovem_50_price > 90)) return false;
        if (filterType === 'selected' && !selected.has(id)) return false;
        if (query) {{
          const hay = `${{fmtDate(r.date)}} ${{r.weekday}} ${{dir}} ${{r.origin_label || ''}} ${{r.destination_label}} ${{partner.state_name}} ${{r.company}} ${{r.departure_terminal}} ${{r.departure_time}}`.toLowerCase();
          if (!hay.includes(query)) return false;
        }}
        return true;
      }});
    }}

    function toggleRowSelection(id) {{
      if (selected.has(id)) {{
        selected.delete(id);
      }} else {{
        selected.add(id);
        drawerDismissed = false;
      }}
      saveSelected();
      render();
    }}

    document.getElementById('tbody').addEventListener('click', (e) => {{
      const actionBtn = e.target.closest('[data-panel-action]');
      if (actionBtn) {{
        const act = actionBtn.dataset.panelAction;
        if (act === 'retry') executeTicketSearch();
        if (act === 'reset-filters') document.getElementById('resetBtn').click();
        if (act === 'back-recife') {{
          try {{ sessionStorage.removeItem('buscraping_manual_origin'); }} catch (_) {{}}
          applyNewOrigin({{ ...DEFAULT_ORIGIN }}, 'Origem restaurada: Recife, PE');
        }}
        return;
      }}

      const bookBtn = e.target.closest('[data-book-trip]');
      if (bookBtn) {{
        const tripId = bookBtn.dataset.bookTrip;
        const tripObj = DATA.find(r => getTripKey(r) === tripId);
        proceedToBooking(tripObj);
        return;
      }}
      if (e.target.closest('a')) return;
      const checkbox = e.target.closest('input[type="checkbox"][data-row-id]');
      if (checkbox) {{
        toggleRowSelection(checkbox.dataset.rowId);
        return;
      }}
      const row = e.target.closest('tr.ticket-row[data-row-id]');
      if (row) {{
        toggleRowSelection(row.dataset.rowId);
      }}
    }});

    document.getElementById('checkAll').addEventListener('change', e => {{
      const rows = getFilteredRows();
      const startIdx = (currentPage - 1) * pageSize;
      const visibleSlice = rows.slice(startIdx, startIdx + pageSize);
      visibleSlice.forEach(r => {{
        const id = getTripKey(r);
        if (e.target.checked) selected.add(id);
        else selected.delete(id);
      }});
      saveSelected();
      render();
    }});

    // FLOATING BAR & WHATSAPP
    document.getElementById('openSeatsBtn').addEventListener('click', () => {{
      const items = getSelectedTrips();
      if (!items.length) return;
      proceedToBooking(items[items.length - 1]);
    }});

    document.getElementById('openSiteBtn').addEventListener('click', () => {{
      const items = getSelectedTrips();
      if (!items.length) return;
      window.open(safeHttpUrl(items[items.length - 1].search_url), '_blank', 'noopener,noreferrer');
    }});

    document.getElementById('viewSelBtn').addEventListener('click', () => {{
      document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
      document.getElementById('onlySelectedBtn').classList.add('active');
      filterType = 'selected';
      currentPage = 1;
      render();
    }});

    document.getElementById('clearSelBtn').addEventListener('click', () => {{
      selected.clear();
      saveSelected();
      if (filterType === 'selected') {{
        filterType = 'all';
        document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
        document.querySelector('[data-filter="all"]').classList.add('active');
      }}
      render();
    }});

    function buildWaText() {{
      const items = getSelectedTrips();
      const lines = [`*LISTA ID JOVEM (${{currentOrigin.city}} - ${{currentOrigin.uf}})*`, ''];
      items.forEach(r => {{
        const dir = getTripDirection(r) === 'volta' ? 'Volta' : 'Ida';
        const origLbl = r.origin_label || `${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
        const status = r.id_jovem_100_seats > 0
          ? `*100% GRÁTIS (${{formatOfferBadgeText(r.id_jovem_100_seats, r.id_jovem_100_price, true)}})*`
          : `*50% Desconto (${{formatOfferBadgeText(r.id_jovem_50_seats, r.id_jovem_50_price, false)}})*`;
        lines.push(`• *[${{dir}}] ${{fmtDate(r.date)}} (${{r.weekday}}) ${{r.departure_time}}* — ${{origLbl}} > *${{r.destination_label}}*`);
        lines.push(`  ${{r.company}} | ${{status}}`);
        lines.push(`  Assentos direto: ${{r.seat_map_url}}`);
        lines.push(`  Ver no site: ${{r.search_url}}`);
        lines.push('');
      }});
      return lines.join('\\n');
    }}

    document.getElementById('copyBtn').addEventListener('click', () => {{
      navigator.clipboard.writeText(buildWaText());
      const b = document.getElementById('copyBtn');
      b.textContent = 'Copiado';
      setTimeout(() => b.textContent = 'Copiar', 1500);
    }});

    document.getElementById('waBtn').addEventListener('click', () => {{
      window.open(`https://wa.me/?text=${{encodeURIComponent(buildWaText())}}`, '_blank', 'noopener,noreferrer');
    }});

    // RENDERIZAÇÃO DE SKELETONS, ESTADOS E PÁGINAS
    function buildSkeletonRowsHtml(count = 6) {{
      let html = '';
      for (let i = 0; i < count; i++) {{
        html += `
          <tr class="skeleton-row" aria-hidden="true">
            <td data-label="Selecionar"><span class="skel-box skel-check"></span></td>
            <td data-label="Data"><span class="skel-box" style="width:104px"></span></td>
            <td data-label="Horário"><span class="skel-box" style="width:88px"></span></td>
            <td data-label="Destino"><span class="skel-box" style="width:168px"></span></td>
            <td data-label="Transportadora"><span class="skel-box" style="width:142px"></span></td>
            <td data-label="ID Jovem 100%"><span class="skel-box skel-pill" style="width:94px"></span></td>
            <td data-label="ID Jovem 50%"><span class="skel-box skel-pill" style="width:94px"></span></td>
            <td data-label="Ações Diretas" style="text-align:right"><span class="skel-box skel-pill" style="width:148px"></span></td>
          </tr>
        `;
      }}
      return html;
    }}

    function renderPaginationControls(totalItems, totalPages) {{
      const summaryEl = document.getElementById('paginationSummary');
      const controlsEl = document.getElementById('paginationControls');

      if (listState === 'loading') {{
        summaryEl.textContent = 'Carregando resultados...';
        controlsEl.innerHTML = '';
        return;
      }}

      if (totalItems === 0) {{
        summaryEl.textContent = '0 passagens exibidas';
        controlsEl.innerHTML = '';
        return;
      }}

      const startItem = (currentPage - 1) * pageSize + 1;
      const endItem = Math.min(totalItems, currentPage * pageSize);
      summaryEl.textContent = `Exibindo ${{startItem}}–${{endItem}} de ${{totalItems}} passagens`;

      if (totalPages <= 1) {{
        controlsEl.innerHTML = '';
        return;
      }}

      const pages = [];
      pages.push(1);
      const winStart = Math.max(2, currentPage - 1);
      const winEnd = Math.min(totalPages - 1, currentPage + 1);
      if (winStart > 2) pages.push('...');
      for (let p = winStart; p <= winEnd; p++) pages.push(p);
      if (winEnd < totalPages - 1) pages.push('...');
      if (totalPages > 1) pages.push(totalPages);

      let html = `
        <button type="button" class="page-btn" data-page="${{currentPage - 1}}" ${{currentPage <= 1 ? 'disabled' : ''}}>
          &lt; Anterior
        </button>
      `;
      for (const p of pages) {{
        if (p === '...') {{
          html += `<span style="color:var(--text-muted);padding:0 4px;font-size:12px">…</span>`;
        }} else {{
          html += `
            <button type="button" class="page-btn ${{p === currentPage ? 'active' : ''}}" data-page="${{p}}">
              ${{p}}
            </button>
          `;
        }}
      }}
      html += `
        <button type="button" class="page-btn" data-page="${{currentPage + 1}}" ${{currentPage >= totalPages ? 'disabled' : ''}}>
          Próxima &gt;
        </button>
      `;
      controlsEl.innerHTML = html;
    }}

    document.getElementById('paginationControls').addEventListener('click', (e) => {{
      const btn = e.target.closest('.page-btn[data-page]');
      if (!btn || btn.disabled) return;
      const nextPage = Number(btn.dataset.page);
      if (!Number.isFinite(nextPage) || nextPage < 1) return;
      currentPage = nextPage;
      render();
      const cardTop = document.getElementById('ticketsCard').getBoundingClientRect().top + window.scrollY - 12;
      if (window.scrollY > cardTop) {{
        window.scrollTo({{ top: cardTop, behavior: 'smooth' }});
      }}
    }});

    function render() {{
      document.getElementById('onlySelectedBtn').textContent = `Selecionadas (${{selected.size}})`;
      const tbody = document.getElementById('tbody');
      const checkAllEl = document.getElementById('checkAll');

      if (listState === 'loading') {{
        checkAllEl.checked = false;
        tbody.innerHTML = buildSkeletonRowsHtml(6);
        renderPaginationControls(0, 0);
        return;
      }}

      if (listState === 'error') {{
        checkAllEl.checked = false;
        const backBtn = currentOrigin.slug !== DEFAULT_ORIGIN.slug
          ? `<button type="button" class="naur-btn" data-panel-action="back-recife">Voltar para Recife, PE &gt;</button>`
          : '';
        tbody.innerHTML = `
          <tr>
            <td colspan="8" class="full-span-cell">
              <div class="state-panel is-error" role="alert">
                <div class="state-panel-title">Não foi possível carregar as passagens</div>
                <div class="state-panel-desc">${{escHtml(listErrorMessage || 'Verifique sua conexão ou tente novamente em instantes.')}}</div>
                <div class="state-panel-actions">
                  <button type="button" class="accent-btn" data-panel-action="retry">Tentar novamente &gt;</button>
                  ${{backBtn}}
                </div>
              </div>
            </td>
          </tr>
        `;
        renderPaginationControls(0, 0);
        return;
      }}

      const rows = getFilteredRows();
      const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
      if (currentPage > totalPages) currentPage = totalPages;

      if (!rows.length) {{
        checkAllEl.checked = false;
        tbody.innerHTML = `
          <tr>
            <td colspan="8" class="full-span-cell">
              <div class="state-panel">
                <div class="state-panel-title">Nenhuma passagem encontrada para este filtro</div>
                <div class="state-panel-desc">
                  Não encontramos horários Convencionais com vagas ID Jovem saindo de
                  <strong>${{escHtml(currentOrigin.city)}}, ${{escHtml(currentOrigin.uf)}}</strong>
                  entre <strong>${{escHtml(fmtDate(appliedStart))}}</strong> e <strong>${{escHtml(fmtDate(appliedEnd))}}</strong> com os filtros atuais.
                </div>
                <div class="state-panel-actions">
                  <button type="button" class="naur-btn" data-panel-action="reset-filters">Limpar filtros &gt;</button>
                  ${{currentOrigin.slug !== DEFAULT_ORIGIN.slug ? '<button type="button" class="naur-btn" data-panel-action="back-recife">Usar Recife, PE &gt;</button>' : ''}}
                </div>
              </div>
            </td>
          </tr>
        `;
        renderPaginationControls(0, 0);
      }} else {{
        const startIdx = (currentPage - 1) * pageSize;
        const pageRows = rows.slice(startIdx, startIdx + pageSize);
        const originFlag = safeHttpUrl(FLAGS[currentOrigin.uf] || FLAGS['PE']);

        checkAllEl.checked = pageRows.length > 0 && pageRows.every(r => selected.has(getTripKey(r)));

        tbody.innerHTML = pageRows.map(r => {{
          const id = getTripKey(r);
          const isSel = selected.has(id);
          const dir = getTripDirection(r);
          const dirLabel = dir === 'volta' ? 'Volta' : 'Ida';
          const b100 = r.id_jovem_100_seats > 0
            ? `<span class="badge badge-100" title="${{escHtml(formatOfferTitle(r.id_jovem_100_seats, r.id_jovem_100_price, true, false, r.regular_price))}}">${{escHtml(formatOfferBadgeText(r.id_jovem_100_seats, r.id_jovem_100_price, true))}}</span>`
            : `<span class="badge-empty">Esgotado</span>`;
          const b50 = r.id_jovem_50_seats > 0
            ? `<span class="badge badge-50" title="${{escHtml(formatOfferTitle(r.id_jovem_50_seats, r.id_jovem_50_price, false, Boolean(r.id_jovem_50_price_estimated), r.regular_price))}}">${{escHtml(formatOfferBadgeText(r.id_jovem_50_seats, r.id_jovem_50_price, false, Boolean(r.id_jovem_50_price_estimated)))}}</span>`
            : `<span class="badge-empty">Esgotado</span>`;

          const origUf = r.origin_uf || currentOrigin.uf;
          const origState = r.origin_state_name || currentOrigin.state;
          const origLbl = r.origin_label || `${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
          const rowOrigFlag = safeHttpUrl(r.origin_flag_url || FLAGS[origUf] || originFlag);
          const destFlag = safeHttpUrl(r.flag_url || FLAGS[r.uf] || originFlag);

          const rawTerm = String(r.departure_terminal || '');
          const shortTerm = rawTerm.includes('Aeroporto')
            ? 'Aeroporto'
            : (origUf === 'PE' ? 'TIP Rodoviária' : (rawTerm ? rawTerm.slice(0, 22) : 'Rodoviária'));

          const seatUrl = safeHttpUrl(r.seat_map_url);
          const siteUrl = safeHttpUrl(r.search_url);

          return `
            <tr class="ticket-row ${{isSel ? 'is-selected' : ''}}" data-row-id="${{escHtml(id)}}">
              <td data-label="Selecionar">
                <input type="checkbox" data-row-id="${{escHtml(id)}}" ${{isSel ? 'checked' : ''}} />
              </td>
              <td data-label="Data">
                <strong>${{escHtml(fmtDate(r.date))}}</strong>
                <span style="color:var(--text-muted);font-size:12px">${{escHtml(r.weekday)}}</span>
              </td>
              <td data-label="Horário">
                <strong>${{escHtml(r.departure_time)}}</strong>
                <span style="color:var(--text-muted);font-size:12px">${{r.duration ? '(' + escHtml(r.duration) + ')' : ''}}</span>
              </td>
              <td data-label="Rota">
                <div class="route-cell">
                  <img class="flag-icon" src="${{rowOrigFlag}}" alt="${{escHtml(origUf)}}" title="${{escHtml(origState)}}" />
                  <span class="route-arrow">&gt;</span>
                  <img class="flag-icon" src="${{destFlag}}" alt="${{escHtml(r.uf)}}" title="${{escHtml(r.state_name)}}" />
                  <span>${{escHtml(dir === 'volta' ? `${{origLbl}} > ${{r.destination_label}}` : r.destination_label)}}</span>
                </div>
              </td>
              <td data-label="Transportadora">
                <strong>${{escHtml(r.company)}}</strong>
                <span style="color:var(--text-muted);font-size:12px">• ${{escHtml(shortTerm)}}</span>
              </td>
              <td data-label="ID Jovem 100%">${{b100}}</td>
              <td data-label="ID Jovem 50%">${{b50}}</td>
              <td data-label="Ações Diretas" style="text-align:right">
                <div class="action-group">
                  <a class="buy-pill primary" href="${{seatUrl}}" target="_blank" rel="noopener noreferrer" title="Abrir direto o mapa de assentos desta viagem com ID Jovem">Assentos &gt;</a>
                  <a class="buy-pill" href="${{siteUrl}}" target="_blank" rel="noopener noreferrer" title="Ver a passagem na página de busca do site">Ver no Site &gt;</a>
                </div>
              </td>
            </tr>
          `;
        }}).join('');

        renderPaginationControls(rows.length, totalPages);
      }}

      const bar = document.getElementById('waBar');
      const backdrop = document.getElementById('drawerBackdrop');
      const detailsBox = document.getElementById('drawerTicketDetails');
      const selTrips = getSelectedTrips();
      const isMobile = window.innerWidth <= 768;

      if (selTrips.length > 0 && !(isMobile && drawerDismissed)) {{
        bar.classList.add('show');
        backdrop.classList.add('show');
        const lastTrip = selTrips[selTrips.length - 1];
        const countLabel = `${{selTrips.length}} ${{selTrips.length === 1 ? 'selecionada' : 'selecionadas'}}`;
        document.getElementById('selCount').textContent = countLabel;
        document.getElementById('drawerSelCount').textContent = countLabel;
        document.getElementById('openSeatsBtn').textContent =
          selTrips.length === 1
            ? `Selecionar Assentos (${{fmtDate(lastTrip.date)}} ${{lastTrip.departure_time}}) >`
            : `Selecionar Assentos (${{fmtDate(lastTrip.date)}}) >`;

        const dir = getTripDirection(lastTrip);
        const dirLabel = dir === 'volta' ? 'Volta' : 'Ida';
        const origLbl = lastTrip.origin_label || `${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
        const b100Detail = lastTrip.id_jovem_100_seats > 0
          ? `<span class="badge badge-100" title="${{escHtml(formatOfferTitle(lastTrip.id_jovem_100_seats, lastTrip.id_jovem_100_price, true, false, lastTrip.regular_price))}}">${{escHtml(formatOfferBadgeText(lastTrip.id_jovem_100_seats, lastTrip.id_jovem_100_price, true))}}</span>`
          : '<span class="badge-empty">Esgotado</span>';
        const b50Detail = lastTrip.id_jovem_50_seats > 0
          ? `<span class="badge badge-50" title="${{escHtml(formatOfferTitle(lastTrip.id_jovem_50_seats, lastTrip.id_jovem_50_price, false, Boolean(lastTrip.id_jovem_50_price_estimated), lastTrip.regular_price))}}">${{escHtml(formatOfferBadgeText(lastTrip.id_jovem_50_seats, lastTrip.id_jovem_50_price, false, Boolean(lastTrip.id_jovem_50_price_estimated)))}}</span>`
          : '<span class="badge-empty">Esgotado</span>';
        const regPriceDetail = Number(lastTrip.regular_price) > 0
          ? `<div class="drawer-detail-row"><span class="drawer-detail-label">Tarifa Cheia</span><span>${{escHtml(fmtMoney(lastTrip.regular_price))}}</span></div>`
          : '';
        const idjStatus = getIdJovemStatus(lastTrip);
        const idjStatusLabel = idjStatus === 'confirmed'
          ? 'Vagas ID Jovem confirmadas'
          : (idjStatus === 'sold_out' ? 'Esgotada para ID Jovem' : 'Disponibilidade não verificada (cache)');

        detailsBox.innerHTML = `
          <div class="drawer-detail-card">
            <div class="drawer-detail-row">
              <strong>${{escHtml(origLbl)}} &gt; ${{escHtml(lastTrip.destination_label)}}</strong>
            </div>
            <div class="drawer-detail-row">
              <span class="drawer-detail-label">Data e Horário</span>
              <span><strong>${{escHtml(fmtDate(lastTrip.date))}} (${{escHtml(lastTrip.weekday)}})</strong> • ${{escHtml(lastTrip.departure_time)}}${{lastTrip.duration ? ' (' + escHtml(lastTrip.duration) + ')' : ''}}</span>
            </div>
            <div class="drawer-detail-row">
              <span class="drawer-detail-label">Viação</span>
              <span>${{escHtml(lastTrip.company)}}${{lastTrip.departure_terminal ? ' • ' + escHtml(lastTrip.departure_terminal) : ''}}</span>
            </div>
            <div class="drawer-detail-row">
              <span class="drawer-detail-label">ID Jovem 100%</span>
              <span>${{b100Detail}}</span>
            </div>
            <div class="drawer-detail-row">
              <span class="drawer-detail-label">ID Jovem 50%</span>
              <span>${{b50Detail}}</span>
            </div>
            ${{regPriceDetail}}
            <div class="drawer-detail-row">
              <span class="drawer-detail-label">Status ID Jovem</span>
              <span>${{escHtml(idjStatusLabel)}}</span>
            </div>
            <div id="drawerBookingStatus" style="font-size:11.5px;color:var(--text-muted);margin-top:4px">${{escHtml(lastTrip._revalidationMessage || '')}}</div>
          </div>
        `;
      }} else {{
        bar.classList.remove('show');
        backdrop.classList.remove('show');
        detailsBox.innerHTML = '';
      }}
    }}

    function closeMobileDrawer() {{
      drawerDismissed = true;
      document.getElementById('waBar').classList.remove('show');
      document.getElementById('drawerBackdrop').classList.remove('show');
    }}

    document.getElementById('drawerBackdrop').addEventListener('click', closeMobileDrawer);
    document.getElementById('drawerCloseBtn').addEventListener('click', closeMobileDrawer);
    document.addEventListener('keydown', (e) => {{
      if (e.key === 'Escape' && document.getElementById('waBar').classList.contains('show')) {{
        closeMobileDrawer();
      }}
    }});
    window.addEventListener('resize', () => {{
      renderStateFlags();
      if (window.innerWidth > 768) {{
        drawerDismissed = false;
      }}
      render();
    }});

    // INICIALIZAÇÃO AUTOMÁTICA (30 DIAS + MAPA + DETECÇÃO HÍBRIDA + GEOLOCALIZAÇÃO)
    async function detectLocalApi() {{
      try {{
        const ctrl = new AbortController();
        const t = setTimeout(() => ctrl.abort(), 1200);
        const res = await fetch('./api/health', {{ signal: ctrl.signal }});
        clearTimeout(t);
        if (res.ok) {{
          const data = await res.json();
          localApiAvailable = Boolean(data && data.ok);
        }}
      }} catch (_) {{
        localApiAvailable = false;
      }}
    }}

    async function loadFreshTripsJson() {{
      try {{
        const res = await fetch('./data/trips.json?t=' + Date.now());
        if (res.ok) {{
          const payload = await res.json();
          if (Array.isArray(payload.trips) && payload.trips.length > 0) {{
            recifeTripsCache = payload.trips;
            if (payload.updated_at) {{
              document.getElementById('updatedAtLabel').textContent = 'Atualizado ' + payload.updated_at;
            }}
          }}
        }}
      }} catch (_) {{}}
    }}

    async function bootstrap() {{
      // Restaurar eventual origem manual da sessão
      let hasManualSessionOrigin = false;
      try {{
        const savedOrigin = JSON.parse(sessionStorage.getItem('buscraping_manual_origin') || 'null');
        if (savedOrigin && savedOrigin.slug && savedOrigin.uf && STATE_NAMES[savedOrigin.uf]) {{
          currentOrigin = {{ ...savedOrigin }};
          hasManualSessionOrigin = true;
          document.getElementById('mapStatusText').textContent = `Origem selecionada: ${{currentOrigin.city}}, ${{currentOrigin.uf}}`;
        }}
      }} catch (_) {{}}

      initLocationMap();
      syncOriginUi();
      renderCalendar();
      renderOriginOptions('');
      render(); // Exibe skeletons iniciais

      await Promise.all([detectLocalApi(), loadFreshTripsJson()]);
      await executeTicketSearch(); // Executa busca automática dos próximos 30 dias sem exigir clique

      if (!hasManualSessionOrigin) {{
        requestUserLocation(false);
      }}
    }}

    bootstrap();
  </script>
</body>
</html>
"""
    for path in (REPORT_HTML_PATH, INDEX_HTML_PATH):
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
    print(f"Relatório atualizado em:\n  - {INDEX_HTML_PATH}\n  - {REPORT_HTML_PATH}\n  - {os.path.join(DATA_DIR, 'trips.json')} ({len(data)} viagens)")


if __name__ == "__main__":
    all_data = load_all_results()
    build_html(all_data)
