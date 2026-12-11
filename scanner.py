#!/usr/bin/env python3
"""
buscraping — Scanner de passagens com ID Jovem (100% e 50%) na ClickBus.

Como funciona:
1. Consulta a API BFF v6 da ClickBus (/web/api/v6/trips) assinando o token SHA-256 (st-cb-px).
2. Filtra apenas viagens elegíveis a gratuidade online (options.isGratuityTrip e options.hasGratuityCheckout)
   e classe Convencional.
3. Consulta diretamente a API JSON BFF v5 (/web/api/v5/trips/{tripId}?clientId=2&discount=true)
   para extrair o objeto `discounts` limpo:
   - `youngIdFullPrice.availableSeats` -> Vagas ID Jovem 100% gratuitas
   - `youngIdPartialPrice.availableSeats` -> Vagas ID Jovem 50% de desconto
4. Gera relatórios em JSON, CSV e texto formatado pronto para enviar no WhatsApp.
"""

import argparse
import concurrent.futures
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, List, Optional

from geo_catalog import is_valid_iso_date, is_valid_slug

MAX_RESPONSE_BYTES = 4 * 1024 * 1024  # 4 MiB cap contra payloads gigantes / OOM
TRIP_ID_RE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_:")

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)
DEFAULT_PX_SALT = os.environ.get("CLICKBUS_PX_SALT", "2a8e4222-9c42-342e-efa5-9132c8ode00e")
CB_FRONT_VERSION = os.environ.get("CLICKBUS_FRONT_VERSION", "0.17.32")
BFF_BASE_URL = "https://bff.clickbus.com"
WEB_BASE_URL = "https://www.clickbus.com.br"

WEEKDAYS_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def generate_st_cb_px(relative_path: str, fp_cb: str, user_agent: str = USER_AGENT, salt: str = DEFAULT_PX_SALT) -> str:
    """Assina o payload exigido pelo header st-cb-px da ClickBus."""
    payload = {
        "s": salt,
        "u": relative_path,
        "e": {
            "fp-cb": fp_cb,
            "user-agent": user_agent,
        },
    }
    raw_json = json.dumps(payload, separators=(",", ":"))
    return hashlib.sha256(raw_json.encode("utf-8")).hexdigest()


def bff_get_json(relative_path: str, retries: int = 5) -> Optional[Dict[str, Any]]:
    """Faz uma chamada GET autenticada com st-cb-px para a BFF da ClickBus com retry em 429."""
    for attempt in range(retries):
        time.sleep(0.35)
        fp_cb = f"SEARCH-MFE-SID-{uuid.uuid4()}"
        tx_id = f"SEARCH-MFE-{uuid.uuid4()}"
        token = generate_st_cb_px(relative_path, fp_cb)

        req = urllib.request.Request(
            BFF_BASE_URL + relative_path,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Origin": WEB_BASE_URL,
                "Referer": f"{WEB_BASE_URL}/",
                "fp-cb": fp_cb,
                "x-transaction-id": tx_id,
                "st-cb-px": token,
                "cb-front-version": CB_FRONT_VERSION,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    sys.stderr.write(f"[WARN] Payload excedeu limite em {relative_path}\n")
                    return None
                return json.loads(raw.decode("utf-8", errors="ignore"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429 and attempt < retries - 1:
                time.sleep(3.0 * (attempt + 1))
                continue
            sys.stderr.write(f"[WARN] HTTP {e.code} em {relative_path}\n")
            return None
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(1.5)
                continue
            sys.stderr.write(f"[WARN] Erro em {relative_path}: {e}\n")
            return None
    return None


def fetch_trips_for_date(
    origin: str,
    destination: str,
    date_str: str,
    client_id: int = 2,
    raise_on_error: bool = False,
) -> List[Dict[str, Any]]:
    """Busca todas as viagens de uma rota e data na API v6 da ClickBus."""
    if not is_valid_slug(origin) or not is_valid_slug(destination):
        raise ValueError("Slug de origem ou destino inválido.")
    if not is_valid_iso_date(date_str, max_past_days=365, max_future_days=365):
        raise ValueError("Data de viagem inválida.")
    q_origin = urllib.parse.quote(origin, safe="")
    q_dest = urllib.parse.quote(destination, safe="")
    q_date = urllib.parse.quote(date_str, safe="")
    rel_path = f"/web/api/v6/trips?from={q_origin}&to={q_dest}&departureDate={q_date}&clientId={int(client_id)}"
    data = bff_get_json(rel_path)
    if data is None:
        if raise_on_error:
            raise RuntimeError(f"Falha ao obter dados da BFF para {origin} -> {destination} em {date_str}")
        return []
    return data.get("trips", [])


def check_trip_id_jovem(trip: Dict[str, Any], origin: str, destination: str, date_str: str) -> Optional[Dict[str, Any]]:
    """
    Consulta a API BFF v5 de detalhes da viagem (/web/api/v5/trips/{tripId}?clientId=2&discount=true)
    e retorna a disponibilidade exata de vagas ID Jovem 100% e 50%.
    """
    parts = trip.get("parts") or []
    if not parts:
        return None

    p0 = parts[0]
    options = trip.get("options") or {}
    service_class = (p0.get("serviceClass") or {}).get("name", "")

    # Apenas carros Convencionais com gratuidade ID Jovem ativa
    if "convencional" not in service_class.lower():
        return None

    trip_id = str(p0.get("tripId") or "")
    if not trip_id or len(trip_id) > 128 or not all(c in TRIP_ID_RE_CHARS for c in trip_id):
        return None

    # Exige elegibilidade explícita para gratuidade na busca v6
    if options.get("isGratuityTrip") is False or options.get("hasGratuityCheckout") is False:
        return None
    if "isGratuityTrip" in options and not options.get("isGratuityTrip"):
        return None

    # Consulta v5 para confirmar o objeto `discounts` e a disponibilidade real
    q_trip_id = urllib.parse.quote(trip_id, safe="")
    rel_path = f"/web/api/v5/trips/{q_trip_id}?clientId=2&discount=true"
    detail = bff_get_json(rel_path)
    if not detail or detail.get("isSoldOut") is True:
        return None

    discounts = detail.get("discounts") or {}
    y100 = discounts.get("youngIdFullPrice") or {}
    y50 = discounts.get("youngIdPartialPrice") or {}

    def _is_tier_enabled(tier: Dict[str, Any]) -> bool:
        if not tier:
            return False
        if tier.get("isAvailable") is False or tier.get("available") is False or tier.get("enabled") is False:
            return False
        return True

    raw_s100 = int(y100.get("availableSeats") or y100.get("amount") or 0) if _is_tier_enabled(y100) else 0
    raw_s50 = int(y50.get("availableSeats") or y50.get("amount") or 0) if _is_tier_enabled(y50) else 0

    company_name = (p0.get("travelCompany") or {}).get("name", "Desconhecida")
    dep_time = (p0.get("departure") or {}).get("time", "")[:5]
    arr_time = (p0.get("arrival") or {}).get("time", "")[:5]
    dep_terminal = (p0.get("departure") or {}).get("name", "")
    arr_terminal = (p0.get("arrival") or {}).get("name", "")
    regular_price = float(trip.get("price") or p0.get("price") or 0.0)
    duration = (trip.get("duration") or {}).get("hours") or p0.get("duration") or ""

    raw_p100 = y100.get("price")
    p100 = float(raw_p100) if raw_p100 is not None else 0.0

    raw_p50 = y50.get("price")
    p50_from_api = float(raw_p50) if raw_p50 is not None else 0.0
    p50_estimated = False
    if p50_from_api > 0:
        p50 = p50_from_api
    elif regular_price > 0:
        p50 = round(regular_price * 0.5, 2)
        p50_estimated = True
    else:
        p50 = 0.0
        p50_estimated = True

    # Validação cruzada de percentual real: 100% ID Jovem não pode custar ~50% da tarifa cheia
    s100 = raw_s100
    s50 = raw_s50
    validation_status = "verified"
    validation_note = "Verificado na API ClickBus"

    if s100 > 0 and regular_price > 0 and p100 >= regular_price * 0.25:
        # O preço retornado para 100% é incompatível com isenção integral (provável 50% na prática)
        if s50 == 0 and p100 <= regular_price * 0.65:
            s50 = s100
            p50 = p100
            p50_estimated = False
        s100 = 0
        validation_status = "unverified"
        validation_note = "Percentual 100% divergente do valor cobrado; exibido apenas como 50% / não verificado"

    if s100 <= 0 and s50 <= 0:
        return None

    search_url = f"{WEB_BASE_URL}/onibus/{origin}/{destination}?departureDate={date_str}&gratuity=true"

    return {
        "date": date_str,
        "weekday": WEEKDAYS_PT[dt.date.fromisoformat(date_str).weekday()],
        "company": company_name,
        "departure_time": dep_time,
        "arrival_time": arr_time,
        "duration": duration,
        "service_class": service_class,
        "departure_terminal": dep_terminal,
        "arrival_terminal": arr_terminal,
        "regular_price": regular_price,
        "id_jovem_100_seats": s100,
        "id_jovem_100_price": p100,
        "id_jovem_100_discount_pct": 100,
        "id_jovem_50_seats": s50,
        "id_jovem_50_price": p50,
        "id_jovem_50_price_estimated": p50_estimated,
        "id_jovem_50_discount_pct": 50,
        "availability_status": "available",
        "id_jovem_status": "confirmed" if validation_status == "verified" else "unverified",
        "has_online_gratuity": bool(y100 or y50),
        "validation_status": validation_status,
        "validation_note": validation_note,
        "verified_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "trip_id": trip_id,
        "search_url": search_url,
    }


def scan_date(
    origin: str,
    destination: str,
    date_str: str,
    company_filter: Optional[str] = None,
    raise_on_error: bool = False,
) -> List[Dict[str, Any]]:
    """Busca e verifica todas as viagens convencionais com gratuidade online de uma data."""
    trips = fetch_trips_for_date(origin, destination, date_str, raise_on_error=raise_on_error)
    candidate_trips = []
    for t in trips:
        parts = t.get("parts") or []
        if not parts:
            continue
        p0 = parts[0]
        comp = (p0.get("travelCompany") or {}).get("name", "")
        if company_filter and company_filter.lower() not in comp.lower():
            continue
        opts = t.get("options") or {}
        cls = (p0.get("serviceClass") or {}).get("name", "")
        # Só consulta detalhes se for Convencional e tiver checkout de gratuidade habilitado na ClickBus
        if "convencional" in cls.lower() and opts.get("hasGratuityCheckout", True):
            candidate_trips.append(t)

    results = []
    for t in candidate_trips:
        info = check_trip_id_jovem(t, origin, destination, date_str)
        if info:
            results.append(info)
    return results


def build_whatsapp_summary(results: List[Dict[str, Any]], origin: str, destination: str) -> str:
    """Gera mensagem formatada para envio direto no WhatsApp."""
    with_100 = [r for r in results if r["id_jovem_100_seats"] > 0]
    with_50 = [r for r in results if r["id_jovem_100_seats"] == 0 and r["id_jovem_50_seats"] > 0]

    lines = [
        f"🚌 *RADAR ID JOVEM (ClickBus): {origin.upper()} ➔ {destination.upper()}*",
        f"📅 Total de horários Convencionais analisados: *{len(results)}*",
        f"🟢 Horários com *ID Jovem 100% GRÁTIS*: *{len(with_100)}*",
        f"🟡 Horários com *ID Jovem 50%*: *{len(with_50)}*",
        "",
    ]

    if with_100:
        lines.append("🟢 *DATAS COM ID JOVEM 100% GRÁTIS DISPONÍVEL:*")
        for r in with_100:
            d_br = dt.date.fromisoformat(r["date"]).strftime("%d/%m/%Y")
            lines.append(
                f"• *{d_br} ({r['weekday']}) às {r['departure_time']}* — *{r['company']}* ({r['service_class']})\n"
                f"  🎁 *100%:* {r['id_jovem_100_seats']} vaga(s) (R$ {r['id_jovem_100_price']:.2f}) | *50%:* {r['id_jovem_50_seats']} vaga(s) (R$ {r['id_jovem_50_price']:.2f})\n"
                f"  📍 Saída: {r['departure_terminal']}\n"
                f"  🔗 {r['search_url']}"
            )
        lines.append("")
    else:
        lines.append("⚠️ *Nenhuma vaga 100% encontrada neste intervalo (apenas 50%).*")
        lines.append("")

    if with_50:
        lines.append("🟡 *DATAS COM ID JOVEM 50% DISPONÍVEL (100% esgotado):*")
        by_date: Dict[str, List[Dict[str, Any]]] = {}
        for r in with_50:
            by_date.setdefault(r["date"], []).append(r)
        for d_iso, items in sorted(by_date.items()):
            d_br = dt.date.fromisoformat(d_iso).strftime("%d/%m/%Y")
            wk = items[0]["weekday"]
            slots = ", ".join(
                f"{i['departure_time']} ({i['company']} - {i['id_jovem_50_seats']}v R${i['id_jovem_50_price']:.0f})"
                for i in items
            )
            lines.append(f"• *{d_br} ({wk}):* {slots}")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Scanner de vagas ID Jovem 100% e 50% na ClickBus")
    parser.add_argument("--origin", default="recife-pe-todos", help="Slug de origem na ClickBus (ex: recife-pe-todos)")
    parser.add_argument("--destination", default="salvador-ba", help="Slug de destino na ClickBus (ex: salvador-ba)")
    parser.add_argument("--start-date", required=True, help="Data inicial YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=30, help="Quantidade de dias para varrer a partir de start-date")
    parser.add_argument("--company", default=None, help="Filtrar por empresa (ex: Catedral, Guanabara, Itapemirim)")
    parser.add_argument("--workers", type=int, default=4, help="Threads simultâneas")
    parser.add_argument("--output-dir", default="output", help="Pasta para salvar JSON, CSV e resumo WhatsApp")
    args = parser.parse_args()

    if not is_valid_slug(args.origin) or not is_valid_slug(args.destination):
        parser.error("Slugs --origin e --destination devem conter apenas letras minúsculas, números e hífens.")
    if args.days < 1 or args.days > 90:
        parser.error("--days deve estar entre 1 e 90.")
    if args.workers < 1 or args.workers > 8:
        parser.error("--workers deve estar entre 1 e 8.")

    start_dt = dt.date.fromisoformat(args.start_date)
    dates = [(start_dt + dt.timedelta(days=i)).isoformat() for i in range(args.days)]

    print(f"🔎 Iniciando varredura ClickBus (BFF v6 + v5): {args.origin} -> {args.destination}")
    print(f"📅 Período: {dates[0]} até {dates[-1]} ({len(dates)} dias) | Workers: {args.workers}")
    if args.company:
        print(f"🏢 Filtro de empresa: {args.company}")
    print("-" * 80)

    all_results: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_to_date = {
            executor.submit(scan_date, args.origin, args.destination, d, args.company): d
            for d in dates
        }
        for future in concurrent.futures.as_completed(future_to_date):
            d = future_to_date[future]
            try:
                day_res = future.result()
                all_results.extend(day_res)
                avail_100 = sum(1 for r in day_res if r["id_jovem_100_seats"] > 0)
                avail_50 = sum(1 for r in day_res if r["id_jovem_50_seats"] > 0)
                print(f"[{d}] {len(day_res)} ônibus verificados -> 100%: {avail_100} | 50%: {avail_50}", flush=True)
            except Exception as e:
                print(f"[{d}] Erro: {e}", flush=True)

    all_results.sort(key=lambda x: (x["date"], x["departure_time"]))

    os.makedirs(args.output_dir, exist_ok=True)
    json_path = os.path.join(args.output_dir, f"id_jovem_{args.origin}_{args.destination}.json")
    csv_path = os.path.join(args.output_dir, f"id_jovem_{args.origin}_{args.destination}.csv")
    wa_path = os.path.join(args.output_dir, f"whatsapp_{args.origin}_{args.destination}.txt")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)

    if all_results:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_results[0].keys()))
            writer.writeheader()
            writer.writerows(all_results)

    wa_text = build_whatsapp_summary(all_results, args.origin, args.destination)
    with open(wa_path, "w", encoding="utf-8") as f:
        f.write(wa_text)

    print("-" * 80)
    print(wa_text)
    print("-" * 80)
    print(f"💾 Arquivos salvos em:\n  - {json_path}\n  - {csv_path}\n  - {wa_path}")


if __name__ == "__main__":
    main()
