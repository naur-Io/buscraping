#!/usr/bin/env python3
"""
generate_report.py — Relatório Web estilo `portfolio-naur`:
- Bento Grid com border-radius 32px, DM Sans, #090909 / #141414
- Chiado granulado animado em tempo real (animated TV/film grain noise overlay)
- Zero emojis (apenas as bandeiras oficiais dos estados com a setinha `>`)
- Botões diretos em cada viagem e na barra de seleção para:
  1. "Assentos >" (Abre direto o mapa de poltronas `/viagem` daquela viagem específica com ID Jovem ativado)
  2. "Ver no Site >" (Abre a busca daquele dia na ClickBus com filtro de benefício aplicado)
  3. "WhatsApp >" (Envia todas as selecionadas com link direto dos assentos e da busca)
- Gera simultaneamente `index.html`, `relatorio_id_jovem.html` e `data/trips.json`
"""

import glob
import json
import os
import urllib.parse
import datetime as dt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
DATA_DIR = os.path.join(BASE_DIR, "data")
REPORT_HTML_PATH = os.path.join(BASE_DIR, "relatorio_id_jovem.html")
INDEX_HTML_PATH = os.path.join(BASE_DIR, "index.html")

DEST_META = {
    "salvador-ba": {"label": "Salvador, BA", "uf": "BA", "state": "Bahia"},
    "feira-de-santana-ba": {"label": "Feira de Santana, BA", "uf": "BA", "state": "Bahia"},
    "vitoria-da-conquista-ba": {"label": "Vitória da Conquista, BA", "uf": "BA", "state": "Bahia"},
    "itabuna-ba": {"label": "Itabuna, BA", "uf": "BA", "state": "Bahia"},
    "ilheus-ba": {"label": "Ilhéus, BA", "uf": "BA", "state": "Bahia"},
    "juazeiro-ba": {"label": "Juazeiro, BA", "uf": "BA", "state": "Bahia"},
    "alagoinhas-ba": {"label": "Alagoinhas, BA", "uf": "BA", "state": "Bahia"},
    "barreiras-ba": {"label": "Barreiras, BA", "uf": "BA", "state": "Bahia"},
    "maceio-al": {"label": "Maceió, AL", "uf": "AL", "state": "Alagoas"},
    "aracaju-se": {"label": "Aracaju, SE", "uf": "SE", "state": "Sergipe"},
    "joao-pessoa-pb": {"label": "João Pessoa, PB", "uf": "PB", "state": "Paraíba"},
    "fortaleza-ce": {"label": "Fortaleza, CE", "uf": "CE", "state": "Ceará"},
    "mossoro-rn": {"label": "Mossoró, RN", "uf": "RN", "state": "Rio Grande do Norte"},
    "sao-paulo-sp-todos": {"label": "São Paulo, SP", "uf": "SP", "state": "São Paulo"},
    "rio-de-janeiro-rj-todos": {"label": "Rio de Janeiro, RJ", "uf": "RJ", "state": "Rio de Janeiro"},
    "belo-horizonte-mg": {"label": "Belo Horizonte, MG", "uf": "MG", "state": "Minas Gerais"},
    "governador-valadares-mg": {"label": "Gov. Valadares, MG", "uf": "MG", "state": "Minas Gerais"},
    "teofilo-otoni-mg": {"label": "Teófilo Otoni, MG", "uf": "MG", "state": "Minas Gerais"},
    "vitoria-es": {"label": "Vitória, ES", "uf": "ES", "state": "Espírito Santo"},
    "brasilia-df": {"label": "Brasília, DF", "uf": "DF", "state": "Distrito Federal"},
    "goiania-go": {"label": "Goiânia, GO", "uf": "GO", "state": "Goiás"},
}

STATE_FLAGS = {
    "AL": "https://upload.wikimedia.org/wikipedia/commons/8/88/Bandeira_de_Alagoas.svg",
    "BA": "https://upload.wikimedia.org/wikipedia/commons/2/28/Bandeira_da_Bahia.svg",
    "CE": "https://upload.wikimedia.org/wikipedia/commons/2/2e/Bandeira_do_Cear%C3%A1.svg",
    "DF": "https://upload.wikimedia.org/wikipedia/commons/3/3c/Bandeira_do_Distrito_Federal_%28Brasil%29.svg",
    "ES": "https://upload.wikimedia.org/wikipedia/commons/4/43/Bandeira_do_Esp%C3%ADrito_Santo.svg",
    "GO": "https://upload.wikimedia.org/wikipedia/commons/b/be/Flag_of_Goi%C3%A1s.svg",
    "MG": "https://upload.wikimedia.org/wikipedia/commons/f/f4/Bandeira_de_Minas_Gerais.svg",
    "PB": "https://upload.wikimedia.org/wikipedia/commons/b/bb/Bandeira_da_Para%C3%ADba.svg",
    "PE": "https://upload.wikimedia.org/wikipedia/commons/5/59/Bandeira_de_Pernambuco.svg",
    "PI": "https://upload.wikimedia.org/wikipedia/commons/3/33/Bandeira_do_Piau%C3%AD.svg",
    "RJ": "https://upload.wikimedia.org/wikipedia/commons/7/73/Bandeira_do_estado_do_Rio_de_Janeiro.svg",
    "RN": "https://upload.wikimedia.org/wikipedia/commons/3/30/Bandeira_do_Rio_Grande_do_Norte.svg",
    "SE": "https://upload.wikimedia.org/wikipedia/commons/b/be/Bandeira_de_Sergipe.svg",
    "SP": "https://upload.wikimedia.org/wikipedia/commons/2/2b/Bandeira_do_estado_de_S%C3%A3o_Paulo.svg",
}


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


def load_all_results():
    all_items = []
    for path in sorted(glob.glob(os.path.join(OUTPUT_DIR, "id_jovem_recife-pe-todos_*.json"))):
        fname = os.path.basename(path)
        slug = fname.replace("id_jovem_recife-pe-todos_", "").replace(".json", "")
        meta = DEST_META.get(slug, {"label": slug.upper(), "uf": "BR", "state": "Outros"})
        try:
            items = json.load(open(path, encoding="utf-8"))
            for item in items:
                item["destination_slug"] = slug
                item["destination_label"] = meta["label"]
                item["uf"] = meta["uf"]
                item["state_name"] = meta["state"]
                item["flag_url"] = STATE_FLAGS.get(meta["uf"], "")
                item["seat_map_url"] = item.get("seat_map_url") or build_seat_map_url(
                    item["trip_id"], "recife-pe-todos", slug
                )
                all_items.append(item)
        except Exception as e:
            print(f"[WARN] Falha ao ler {path}: {e}")
    dedup = {}
    for r in all_items:
        if not r.get("has_online_gratuity") and r.get("id_jovem_100_seats", 0) == 0 and r.get("id_jovem_50_seats", 0) == 0:
            continue
        key = (r["destination_slug"], r["date"], r["trip_id"])
        dedup[key] = r
    return sorted(dedup.values(), key=lambda x: (x["date"], x["departure_time"], x["destination_label"]))


def build_html(data):
    now_str = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "trips.json"), "w", encoding="utf-8") as f:
        json.dump({"updated_at": now_str, "trips": data}, f, ensure_ascii=False, indent=2)

    json_payload = json.dumps(data, ensure_ascii=False)
    flags_payload = json.dumps(STATE_FLAGS, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="pt-BR" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>buscraping • ID Jovem</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,300..800;1,9..40,300..800&family=Ubuntu:wght@400;500;700&display=swap" rel="stylesheet">
  <style>
    :root, [data-theme="dark"] {{
      --bg-outer: #090909;
      --bg-wrapper: #0d0d0d;
      --bg-card: #141414;
      --bg-card-hover: #1f1f1f;
      --bg-pill: rgba(255, 255, 255, 0.05);
      --bg-pill-active: #ffffff;
      --text-pill-active: #000000;
      --border: #2c2c2c;
      --border-hover: #4a4a4a;
      --text-main: #ffffff;
      --text-muted: #8a949e;
      --text-dim: #555555;
      --accent: #f28705;
      --green: #22c55e;
      --green-bg: rgba(34, 197, 94, 0.11);
      --green-border: rgba(34, 197, 94, 0.35);
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.11);
      --amber-border: rgba(245, 158, 11, 0.35);
      --selected-bg: rgba(242, 135, 5, 0.09);
      --noise-opacity: 0.075;
      --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    }}

    [data-theme="light"] {{
      --bg-outer: #e9e7e2;
      --bg-wrapper: #f2f0ec;
      --bg-card: #ffffff;
      --bg-card-hover: #f5f3ef;
      --bg-pill: rgba(38, 32, 25, 0.05);
      --bg-pill-active: #262019;
      --text-pill-active: #ffffff;
      --border: #dcd8d0;
      --border-hover: #b8b2a6;
      --text-main: #262019;
      --text-muted: #594d3e;
      --text-dim: #998f82;
      --accent: #f28705;
      --green: #059669;
      --green-bg: #d1fae5;
      --green-border: #6ee7b7;
      --amber: #b45309;
      --amber-bg: #fef3c7;
      --amber-border: #fcd34d;
      --selected-bg: rgba(242, 135, 5, 0.10);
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

    /* CHIADO DO GRANULADO ANIMADO */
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
      max-width: 1340px;
      margin: 0 auto;
      border: 1px solid var(--border);
      border-radius: 32px;
      padding: 12px;
      background-color: var(--bg-wrapper);
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}

    .bento-top-grid {{
      display: grid;
      grid-template-columns: 1.45fr 1.05fr 0.7fr;
      gap: 14px;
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

    .intro-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 12px;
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
      line-height: 1.2;
      letter-spacing: -0.02em;
      margin-bottom: 10px;
    }}

    .intro-location {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      color: var(--text-muted);
      font-size: 13.5px;
      margin-bottom: 10px;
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

    .section-eyebrow {{
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 1.1px;
      color: var(--text-muted);
      margin-bottom: 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}

    .carriers-list {{
      display: flex;
      flex-wrap: wrap;
      gap: 7px;
    }}

    .carrier-chip {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 7px 13px;
      border-radius: 50px;
      background: var(--bg-pill);
      border: 1px solid var(--border);
      color: var(--text-main);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      transition: all 0.2s var(--ease-out);
    }}

    .carrier-chip:hover {{
      border-color: var(--border-hover);
      background: var(--bg-card-hover);
    }}

    .carrier-chip.active {{
      background: var(--bg-pill-active);
      color: var(--text-pill-active);
      border-color: var(--bg-pill-active);
    }}

    .status-dot {{
      width: 6px;
      height: 6px;
      border-radius: 50%;
      display: inline-block;
    }}

    .status-dot.online {{ background: var(--green); }}
    .status-dot.counter {{ background: var(--accent); }}

    .theme-stats-card {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 12px;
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

    .mini-kpis {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }}

    .kpi-box {{
      background: var(--bg-pill);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
    }}

    .kpi-num {{
      font-size: 22px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
      line-height: 1.1;
      margin-bottom: 3px;
    }}

    .kpi-label {{
      font-size: 11px;
      color: var(--text-muted);
    }}

    .states-card {{
      padding: 18px 22px;
    }}

    .states-scroll {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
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

    tbody tr {{
      transition: background-color 0.15s ease;
      cursor: pointer;
    }}

    @media (hover: hover) and (pointer: fine) {{
      tbody tr:hover {{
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

    /* Floating Action Bar (Seats + Site + WhatsApp) */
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
      transition: transform 0.3s var(--ease-out);
      max-width: 96vw;
      flex-wrap: wrap;
      justify-content: center;
    }}

    .wa-floating.show {{
      transform: translateX(-50%) translateY(0);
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

    @media (max-width: 1024px) {{
      .bento-top-grid {{
        grid-template-columns: 1fr;
      }}
    }}

    @media (max-width: 768px) {{
      body {{
        padding: 4px;
        padding-bottom: 140px;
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
      table, thead, tbody, th, td, tr {{
        display: block;
      }}
      thead tr {{
        position: absolute;
        top: -9999px;
        left: -9999px;
      }}
      tbody tr {{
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
    <!-- ROW 1: BENTO HEADER -->
    <div class="bento-top-grid">
      <div class="card">
        <div class="intro-header">
          <span class="intro-label">BUSCRAPING • ID JOVEM</span>
          <span id="updatedAtLabel" style="font-size:11px;color:var(--text-muted)">Atualizado {now_str}</span>
        </div>
        <h1 class="intro-title">Passagens ID Jovem 100% & 50%</h1>
        <div class="intro-location">
          <img class="flag-icon" src="{STATE_FLAGS['PE']}" alt="PE" />
          <span>Recife, PE <span style="color:var(--accent);font-weight:700">&gt;</span> Interestadual</span>
        </div>
        <p class="intro-desc">
          Monitoramento automático de poltronas Convencionais. Ao selecionar uma viagem, você pode abrir direto o mapa de assentos da viagem, ver a passagem no site ou enviar para o WhatsApp.
        </p>
      </div>

      <div class="card">
        <div class="section-eyebrow">
          <span>Transportadoras ID Jovem</span>
          <span>Filtrar viação</span>
        </div>
        <div class="carriers-list" id="carriersChips"></div>
        <p style="font-size:11.5px;color:var(--text-muted);margin-top:12px;line-height:1.4">
          <span class="status-dot online"></span> Emissão Online na ClickBus &nbsp;&nbsp;
          <span class="status-dot counter"></span> Emissão no Site Próprio / Guichê TIP
        </p>
      </div>

      <div class="card theme-stats-card">
        <div class="toggle-pill-box">
          <button type="button" class="theme-btn" id="btnDark" onclick="setTheme('dark')">Escuro</button>
          <button type="button" class="theme-btn" id="btnLight" onclick="setTheme('light')">Claro</button>
        </div>
        <div class="mini-kpis">
          <div class="kpi-box">
            <span class="kpi-num" style="color:var(--green)" id="kpi100">0</span>
            <span class="kpi-label">Vagas 100% Grátis</span>
          </div>
          <div class="kpi-box">
            <span class="kpi-num" style="color:var(--amber)" id="kpi50">0</span>
            <span class="kpi-label">Vagas 50% Desc.</span>
          </div>
        </div>
      </div>
    </div>

    <!-- ROW 2: BANDEIRAS DOS ESTADOS COM SETINHA > -->
    <div class="card states-card">
      <div class="section-eyebrow" style="margin-bottom:10px">
        <span>Estados de Destino (Saindo de Pernambuco)</span>
        <span id="activeStateLabel" style="color:var(--accent)">PE &gt; Todos os Estados</span>
      </div>
      <div class="states-scroll" id="stateFlagsBar"></div>
    </div>

    <!-- ROW 3: FILTROS E TABELA -->
    <div class="card">
      <div class="filters-bar">
        <div class="filter-controls">
          <select class="naur-select" id="destSelect">
            <option value="all">Todas as Cidades</option>
          </select>

          <select class="naur-select" id="weekdaySelect">
            <option value="all">Qualquer Dia</option>
            <option value="Seg">Segunda</option>
            <option value="Ter">Terça</option>
            <option value="Qua">Quarta</option>
            <option value="Qui">Quinta</option>
            <option value="Sex">Sexta</option>
            <option value="Sáb">Sábado</option>
            <option value="Dom">Domingo</option>
          </select>

          <input type="date" class="naur-select" id="dateFrom" title="Data inicial" />
          <input type="date" class="naur-select" id="dateTo" title="Data final" />

          <button class="naur-btn active" data-filter="all">Todas</button>
          <button class="naur-btn" data-filter="100">100% Grátis</button>
          <button class="naur-btn" data-filter="50">50% Desconto</button>
          <button class="naur-btn" data-filter="cheap">Até R$ 90</button>
          <button class="naur-btn" data-filter="selected" id="onlySelectedBtn">Selecionadas (0)</button>
        </div>

        <div class="filter-controls">
          <input type="search" class="naur-input" id="searchBox" placeholder="Buscar cidade, data, viação..." />
          <button class="naur-btn" id="resetBtn">Limpar</button>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th style="width:36px"><input type="checkbox" id="checkAll" title="Selecionar todas visíveis" /></th>
              <th>Data</th>
              <th>Horário</th>
              <th>Rota (Estado &gt; Destino)</th>
              <th>Transportadora</th>
              <th>ID Jovem 100%</th>
              <th>ID Jovem 50%</th>
              <th style="text-align:right">Ações Diretas</th>
            </tr>
          </thead>
          <tbody id="tbody"></tbody>
        </table>
      </div>
    </div>

    <!-- ROW 4: OUTRAS TRANSPORTADORAS QUE ACEITAM ID JOVEM -->
    <div class="card">
      <div class="section-eyebrow" style="margin-bottom:8px">
        <span>Outras Transportadoras com ID Jovem saindo de Recife (Site Próprio / Guichê TIP)</span>
      </div>
      <div class="external-carriers-grid">
        <a class="ext-card" href="https://www.viajeguanabara.com.br" target="_blank" rel="noopener">
          <div class="ext-top"><span>Expresso Guanabara</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Frota Convencional para Fortaleza (CE), Natal (RN), João Pessoa (PB), Teresina (PI) e Salvador (BA).</div>
        </a>
        <a class="ext-card" href="https://www.viacaoprogresso.com.br" target="_blank" rel="noopener">
          <div class="ext-top"><span>Auto Viação Progresso</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Frota Convencional saindo do TIP para Natal (RN), João Pessoa (PB), Campina Grande (PB), Maceió (AL) e Aracaju (SE).</div>
        </a>
        <a class="ext-card" href="https://www.gontijo.com.br" target="_blank" rel="noopener">
          <div class="ext-top"><span>Viação Gontijo</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Emite online na ClickBus (SP, RJ, MG, BA) e também direto no portal oficial Gontijo e guichê do TIP.</div>
        </a>
        <a class="ext-card" href="https://www.novaitapemirim.com.br" target="_blank" rel="noopener">
          <div class="ext-top"><span>Nova Itapemirim (Suzantur)</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Carro Convencional diário Recife &gt; Salvador / Sudeste às 15:00. Emissão do ID Jovem direto no guichê do TIP.</div>
        </a>
        <a class="ext-card" href="https://www.flixbus.com.br" target="_blank" rel="noopener">
          <div class="ext-top"><span>FlixBus / Catedral</span> <span style="color:var(--accent)">&gt;</span></div>
          <div class="ext-sub">Catedral emite 100% online na ClickBus; na FlixBus a solicitação de gratuidade ANTT é feita via canal oficial.</div>
        </a>
      </div>
    </div>
  </div>

  <!-- FLOATING ACTION BAR: ASSENTOS + VER NO SITE + WHATSAPP -->
  <div class="wa-floating" id="waBar">
    <span id="selCount" style="font-weight:700;font-size:13px">0 selecionadas</span>
    <button class="accent-btn" id="openSeatsBtn">Selecionar Assentos &gt;</button>
    <button class="naur-btn" id="openSiteBtn">Ver no Site &gt;</button>
    <button class="wa-send-btn" id="waBtn">Enviar WhatsApp &gt;</button>
    <button class="naur-btn" id="copyBtn">Copiar</button>
    <button class="naur-btn" id="viewSelBtn">Filtrar seleção</button>
    <button class="naur-btn" id="clearSelBtn">Limpar</button>
  </div>

  <script>
    let DATA = {json_payload};
    const FLAGS = {flags_payload};

    let filterState = 'all';
    let filterDest = 'all';
    let filterCompany = 'all';
    let filterWeekday = 'all';
    let filterType = 'all';
    let dateFrom = '';
    let dateTo = '';
    let query = '';

    const selected = new Set(JSON.parse(localStorage.getItem('buscraping_selected') || '[]'));
    function saveSelected() {{
      localStorage.setItem('buscraping_selected', JSON.stringify(Array.from(selected)));
    }}

    function setTheme(t) {{
      document.documentElement.setAttribute('data-theme', t);
      localStorage.setItem('naur_bus_theme', t);
      document.getElementById('btnDark').classList.toggle('active', t === 'dark');
      document.getElementById('btnLight').classList.toggle('active', t === 'light');
    }}
    setTheme(localStorage.getItem('naur_bus_theme') || 'dark');

    function fmtDate(iso) {{
      const [y, m, d] = iso.split('-');
      return `${{d}}/${{m}}/${{y}}`;
    }}

    function fmtMoney(v) {{
      return Number(v).toLocaleString('pt-BR', {{ style: 'currency', currency: 'BRL' }});
    }}

    function getTripKey(r) {{
      return r.trip_id + '_' + r.date + '_' + r.destination_slug;
    }}

    function getSelectedTrips() {{
      return DATA.filter(r => selected.has(getTripKey(r)));
    }}

    function renderStateFlags() {{
      const bar = document.getElementById('stateFlagsBar');
      const ufs = Array.from(new Set(DATA.map(d => d.uf))).sort();

      let html = `
        <button class="state-pill ${{filterState === 'all' ? 'active' : ''}}" onclick="selectState('all')">
          <img class="flag-icon" src="${{FLAGS['PE']}}" alt="PE" />
          <span>Todos (${{DATA.length}})</span>
          <span class="chevron">&gt;</span>
        </button>
      `;

      ufs.forEach(uf => {{
        const items = DATA.filter(d => d.uf === uf);
        const stateName = items[0]?.state_name || uf;
        const c100 = items.filter(d => d.id_jovem_100_seats > 0).length;
        const flag = FLAGS[uf] || '';
        const badgeText = c100 > 0 ? `${{c100}} grátis` : `${{items.length}}`;
        html += `
          <button class="state-pill ${{filterState === uf ? 'active' : ''}}" onclick="selectState('${{uf}}')">
            <img class="flag-icon" src="${{flag}}" alt="${{uf}}" />
            <span>${{stateName}} (${{uf}})</span>
            <span class="state-count">${{badgeText}}</span>
            <span class="chevron">&gt;</span>
          </button>
        `;
      }});
      bar.innerHTML = html;
    }}

    window.selectState = (uf) => {{
      filterState = uf;
      filterDest = 'all';
      populateDestSelect();
      renderStateFlags();
      document.getElementById('activeStateLabel').textContent =
        uf === 'all' ? 'PE > Todos os Estados' : `PE > ${{uf}}`;
      render();
    }};

    function renderCarrierChips() {{
      const box = document.getElementById('carriersChips');
      const companies = Array.from(new Set(DATA.map(d => d.company))).sort();
      let html = `
        <button class="carrier-chip ${{filterCompany === 'all' ? 'active' : ''}}" onclick="selectCarrier('all')">
          Todas (${{DATA.length}}) &gt;
        </button>
      `;
      companies.forEach(c => {{
        const count = DATA.filter(d => d.company === c).length;
        const c100 = DATA.filter(d => d.company === c && d.id_jovem_100_seats > 0).length;
        html += `
          <button class="carrier-chip ${{filterCompany === c ? 'active' : ''}}" onclick="selectCarrier('${{c}}')">
            <span class="status-dot online"></span>
            <span>${{c}} (${{c100 > 0 ? c100 + ' grátis / ' + count : count}}) &gt;</span>
          </button>
        `;
      }});
      ['Expresso Guanabara', 'Viação Progresso', 'Nova Itapemirim'].forEach(ext => {{
        if (!companies.includes(ext)) {{
          html += `
            <a class="carrier-chip" href="#ext" onclick="window.scrollTo({{top: document.body.scrollHeight, behavior: 'smooth'}}); return false;">
              <span class="status-dot counter"></span>
              <span>${{ext}} (Site/TIP) &gt;</span>
            </a>
          `;
        }}
      }});
      box.innerHTML = html;
    }}

    window.selectCarrier = (c) => {{
      filterCompany = c;
      renderCarrierChips();
      render();
    }};

    function populateDestSelect() {{
      const sel = document.getElementById('destSelect');
      const subset = filterState === 'all' ? DATA : DATA.filter(d => d.uf === filterState);
      const dests = Array.from(new Set(subset.map(d => d.destination_label))).sort();
      sel.innerHTML = `<option value="all">Todas as Cidades (${{dests.length}})</option>`;
      dests.forEach(d => {{
        const c100 = subset.filter(x => x.destination_label === d && x.id_jovem_100_seats > 0).length;
        const total = subset.filter(x => x.destination_label === d).length;
        const opt = document.createElement('option');
        opt.value = d;
        opt.textContent = c100 > 0 ? `${{d}} (${{c100}} grátis / ${{total}})` : `${{d}} (${{total}})`;
        sel.appendChild(opt);
      }});
    }}

    document.getElementById('destSelect').addEventListener('change', e => {{ filterDest = e.target.value; render(); }});
    document.getElementById('weekdaySelect').addEventListener('change', e => {{ filterWeekday = e.target.value; render(); }});
    document.getElementById('dateFrom').addEventListener('change', e => {{ dateFrom = e.target.value; render(); }});
    document.getElementById('dateTo').addEventListener('change', e => {{ dateTo = e.target.value; render(); }});
    document.getElementById('searchBox').addEventListener('input', e => {{ query = e.target.value.trim().toLowerCase(); render(); }});

    document.querySelectorAll('[data-filter]').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        filterType = btn.dataset.filter;
        render();
      }});
    }});

    document.getElementById('resetBtn').addEventListener('click', () => {{
      filterState = 'all';
      filterDest = 'all';
      filterCompany = 'all';
      filterWeekday = 'all';
      filterType = 'all';
      dateFrom = '';
      dateTo = '';
      query = '';
      document.getElementById('weekdaySelect').value = 'all';
      document.getElementById('dateFrom').value = '';
      document.getElementById('dateTo').value = '';
      document.getElementById('searchBox').value = '';
      document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
      document.querySelector('[data-filter="all"]').classList.add('active');
      populateDestSelect();
      renderStateFlags();
      renderCarrierChips();
      render();
    }});

    function getRows() {{
      return DATA.filter(r => {{
        const id = getTripKey(r);
        if (filterState !== 'all' && r.uf !== filterState) return false;
        if (filterDest !== 'all' && r.destination_label !== filterDest) return false;
        if (filterCompany !== 'all' && r.company !== filterCompany) return false;
        if (filterWeekday !== 'all' && r.weekday !== filterWeekday) return false;
        if (dateFrom && r.date < dateFrom) return false;
        if (dateTo && r.date > dateTo) return false;
        if (filterType === '100' && r.id_jovem_100_seats <= 0) return false;
        if (filterType === '50' && r.id_jovem_50_seats <= 0) return false;
        if (filterType === 'cheap' && (r.id_jovem_100_seats <= 0 && r.id_jovem_50_price > 90)) return false;
        if (filterType === 'selected' && !selected.has(id)) return false;
        if (query) {{
          const hay = `${{fmtDate(r.date)}} ${{r.weekday}} ${{r.destination_label}} ${{r.state_name}} ${{r.company}} ${{r.departure_terminal}} ${{r.departure_time}}`.toLowerCase();
          if (!hay.includes(query)) return false;
        }}
        return true;
      }});
    }}

    window.toggleRow = (id) => {{
      if (selected.has(id)) selected.delete(id);
      else selected.add(id);
      saveSelected();
      render();
    }};

    document.getElementById('checkAll').addEventListener('change', e => {{
      getRows().forEach(r => {{
        const id = getTripKey(r);
        if (e.target.checked) selected.add(id);
        else selected.delete(id);
      }});
      saveSelected();
      render();
    }});

    // Direct Seat Selection & View on Site from Floating Bar
    document.getElementById('openSeatsBtn').addEventListener('click', () => {{
      const items = getSelectedTrips();
      if (!items.length) return;
      // Abre o mapa de assentos direto da última/primeira passagem selecionada
      window.open(items[items.length - 1].seat_map_url, '_blank');
    }});

    document.getElementById('openSiteBtn').addEventListener('click', () => {{
      const items = getSelectedTrips();
      if (!items.length) return;
      window.open(items[items.length - 1].search_url, '_blank');
    }});

    document.getElementById('viewSelBtn').addEventListener('click', () => {{
      document.querySelectorAll('[data-filter]').forEach(b => b.classList.remove('active'));
      document.getElementById('onlySelectedBtn').classList.add('active');
      filterType = 'selected';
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
      const lines = ['*LISTA ID JOVEM (Saindo de Recife - PE)*', ''];
      items.forEach(r => {{
        const status = r.id_jovem_100_seats > 0
          ? `*100% GRATIS (${{r.id_jovem_100_seats}}v • ${{fmtMoney(r.id_jovem_100_price)}})*`
          : `*50% Desconto (${{r.id_jovem_50_seats}}v • ${{fmtMoney(r.id_jovem_50_price)}})*`;
        lines.push(`• *${{fmtDate(r.date)}} (${{r.weekday}}) ${{r.departure_time}}* — PE > *${{r.destination_label}}*`);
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
      window.open(`https://wa.me/?text=${{encodeURIComponent(buildWaText())}}`, '_blank');
    }});

    function render() {{
      const rows = getRows();
      const c100 = rows.filter(r => r.id_jovem_100_seats > 0).length;
      const c50 = rows.filter(r => r.id_jovem_50_seats > 0).length;

      document.getElementById('kpi100').textContent = c100;
      document.getElementById('kpi50').textContent = c50;
      document.getElementById('onlySelectedBtn').textContent = `Selecionadas (${{selected.size}})`;

      const tbody = document.getElementById('tbody');
      if (!rows.length) {{
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:36px;color:var(--text-muted)">Nenhuma viagem encontrada para este filtro.</td></tr>`;
      }} else {{
        tbody.innerHTML = rows.map(r => {{
          const id = getTripKey(r);
          const isSel = selected.has(id);
          const b100 = r.id_jovem_100_seats > 0
            ? `<span class="badge badge-100">${{r.id_jovem_100_seats}}v • ${{fmtMoney(r.id_jovem_100_price)}}</span>`
            : `<span class="badge-empty">Esgotado</span>`;
          const b50 = r.id_jovem_50_seats > 0
            ? `<span class="badge badge-50">${{r.id_jovem_50_seats}}v • ${{fmtMoney(r.id_jovem_50_price)}}</span>`
            : `<span class="badge-empty">Esgotado</span>`;
          const shortTerm = r.departure_terminal.includes('Aeroporto') ? 'Aeroporto' : 'TIP Rodoviária';

          return `
            <tr class="${{isSel ? 'is-selected' : ''}}" onclick="if(event.target.tagName!=='INPUT' && event.target.tagName!=='A') toggleRow('${{id}}')">
              <td data-label="Selecionar"><input type="checkbox" ${{isSel ? 'checked' : ''}} onchange="toggleRow('${{id}}')" /></td>
              <td data-label="Data"><strong>${{fmtDate(r.date)}}</strong> <span style="color:var(--text-muted);font-size:12px">${{r.weekday}}</span></td>
              <td data-label="Horário"><strong>${{r.departure_time}}</strong> <span style="color:var(--text-muted);font-size:12px">(${{r.duration}})</span></td>
              <td data-label="Destino">
                <div class="route-cell">
                  <img class="flag-icon" src="${{FLAGS['PE']}}" alt="PE" title="Pernambuco" />
                  <span class="route-arrow">&gt;</span>
                  <img class="flag-icon" src="${{r.flag_url}}" alt="${{r.uf}}" title="${{r.state_name}}" />
                  <span>${{r.destination_label}}</span>
                </div>
              </td>
              <td data-label="Transportadora"><strong>${{r.company}}</strong> <span style="color:var(--text-muted);font-size:12px">• ${{shortTerm}}</span></td>
              <td data-label="ID Jovem 100%">${{b100}}</td>
              <td data-label="ID Jovem 50%">${{b50}}</td>
              <td data-label="Ações Diretas" style="text-align:right">
                <div class="action-group">
                  <a class="buy-pill primary" href="${{r.seat_map_url}}" target="_blank" rel="noopener" title="Abrir direto o mapa de assentos desta viagem com ID Jovem">Assentos &gt;</a>
                  <a class="buy-pill" href="${{r.search_url}}" target="_blank" rel="noopener" title="Ver a passagem na página de busca do site">Ver no Site &gt;</a>
                </div>
              </td>
            </tr>
          `;
        }}).join('');
      }}

      const bar = document.getElementById('waBar');
      const selTrips = getSelectedTrips();
      if (selTrips.length > 0) {{
        bar.classList.add('show');
        const lastTrip = selTrips[selTrips.length - 1];
        document.getElementById('selCount').textContent = `${{selTrips.length}} selecionada(s)`;
        document.getElementById('openSeatsBtn').textContent =
          selTrips.length === 1
            ? `Selecionar Assentos (${{fmtDate(lastTrip.date)}} ${{lastTrip.departure_time}}) >`
            : `Selecionar Assentos (${{fmtDate(lastTrip.date)}}) >`;
      }} else {{
        bar.classList.remove('show');
      }}
    }}

    // Live auto-refresh from data/trips.json when hosted on web server
    async function tryLiveRefresh() {{
      try {{
        const res = await fetch('./data/trips.json?t=' + Date.now());
        if (res.ok) {{
          const payload = await res.json();
          if (Array.isArray(payload.trips) && payload.trips.length > 0) {{
            DATA = payload.trips;
            if (payload.updated_at) {{
              document.getElementById('updatedAtLabel').textContent = 'Atualizado ' + payload.updated_at;
            }}
            renderStateFlags();
            renderCarrierChips();
            populateDestSelect();
            render();
          }}
        }}
      }} catch (_) {{}}
    }}

    renderStateFlags();
    renderCarrierChips();
    populateDestSelect();
    render();
    tryLiveRefresh();
  </script>
</body>
</html>
"""
    for path in (REPORT_HTML_PATH, INDEX_HTML_PATH):
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
    print(f"✅ Relatório atualizado em:\n  - {INDEX_HTML_PATH}\n  - {REPORT_HTML_PATH}\n  - {os.path.join(DATA_DIR, 'trips.json')} ({len(data)} viagens)")


if __name__ == "__main__":
    all_data = load_all_results()
    build_html(all_data)
