#!/usr/bin/env python3
"""
update_all.py — Atualiza automaticamente todas as passagens ID Jovem (100% e 50%)
saindo de Recife (PE) para os principais destinos interestaduais para os próximos N dias
a partir de hoje, e regenera o relatório web (index.html + relatorio_id_jovem.html).

Pode ser executado manualmente, via cron local ou automaticamente pelo GitHub Actions.
"""

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import sys

import scanner
import generate_report
from geo_catalog import is_valid_iso_date, is_valid_slug

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

ALL_DESTINATIONS = [
    ("salvador-ba", "Salvador, BA"),
    ("maceio-al", "Maceió, AL"),
    ("aracaju-se", "Aracaju, SE"),
    ("joao-pessoa-pb", "João Pessoa, PB"),
    ("fortaleza-ce", "Fortaleza, CE"),
    ("mossoro-rn", "Mossoró, RN"),
    ("feira-de-santana-ba", "Feira de Santana, BA"),
    ("vitoria-da-conquista-ba", "Vitória da Conquista, BA"),
    ("itabuna-ba", "Itabuna, BA"),
    ("ilheus-ba", "Ilhéus, BA"),
    ("juazeiro-ba", "Juazeiro, BA"),
    ("vitoria-es", "Vitória, ES"),
    ("belo-horizonte-mg", "Belo Horizonte, MG"),
    ("rio-de-janeiro-rj-todos", "Rio de Janeiro, RJ"),
    ("sao-paulo-sp-todos", "São Paulo, SP"),
    ("brasilia-df", "Brasília, DF"),
    ("goiania-go", "Goiânia, GO"),
]


def update_destination(origin: str, slug: str, label: str, dates: list, workers: int = 2) -> int:
    print(f"=== Atualizando {label} ({slug}) — {len(dates)} dias ===", flush=True)
    results = []
    succeeded_dates = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {
            executor.submit(scanner.scan_date, origin, slug, d, None, True): d
            for d in dates
        }
        for fut in concurrent.futures.as_completed(future_map):
            d = future_map[fut]
            try:
                day_items = fut.result()
                for item in day_items:
                    item["destination_slug"] = slug
                    item["destination_label"] = label
                results.append((d, day_items))
                succeeded_dates.add(d)
            except Exception as e:
                sys.stderr.write(f"[WARN] Preservando cache anterior para {slug} ({d}): {e}\n")

    flat = []
    for _, items in sorted(results, key=lambda x: x[0]):
        flat.extend(items)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_file = os.path.join(OUTPUT_DIR, f"id_jovem_{origin}_{slug}.json")

    # Preserva viagens futuras existentes para datas que não foram consultadas OU falharam (ex: HTTP 429/403 no CI)
    today_iso = dt.date.today().isoformat()
    merged = {}
    if os.path.isfile(out_file):
        try:
            with open(out_file, encoding="utf-8") as f_old:
                old_items = json.load(f_old)
            for item in old_items:
                if item.get("date", "") >= today_iso and item.get("date") not in succeeded_dates:
                    merged[(item["date"], item["trip_id"])] = item
        except Exception:
            pass

    for item in flat:
        merged[(item["date"], item["trip_id"])] = item

    final_list = sorted(merged.values(), key=lambda x: (x["date"], x["departure_time"]))
    tmp_file = f"{out_file}.tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(final_list, f, indent=2, ensure_ascii=False)
    os.replace(tmp_file, out_file)

    c100 = sum(1 for r in final_list if r.get("id_jovem_100_seats", 0) > 0)
    c50 = sum(1 for r in final_list if r.get("id_jovem_50_seats", 0) > 0)
    print(f"  -> {label}: {len(final_list)} viagens salvas (100%: {c100} | 50%: {c50})", flush=True)
    return len(final_list)


def main():
    parser = argparse.ArgumentParser(description="Atualizador contínuo buscraping ID Jovem")
    parser.add_argument("--origin", default="recife-pe-todos", help="Slug de origem")
    parser.add_argument("--days", type=int, default=35, help="Dias à frente a partir de hoje para varrer")
    parser.add_argument("--start-date", default=None, help="Data inicial opcional YYYY-MM-DD (padrão: hoje)")
    parser.add_argument("--workers", type=int, default=3, help="Workers por destino")
    args = parser.parse_args()

    if not is_valid_slug(args.origin):
        parser.error("Slug --origin inválido.")
    if args.days < 1 or args.days > 90:
        parser.error("--days deve estar entre 1 e 90.")
    if args.workers < 1 or args.workers > 8:
        parser.error("--workers deve estar entre 1 e 8.")
    if args.start_date and not is_valid_iso_date(args.start_date, max_past_days=2, max_future_days=180):
        parser.error("--start-date inválida.")

    start_dt = dt.date.fromisoformat(args.start_date) if args.start_date else dt.date.today()
    dates = [(start_dt + dt.timedelta(days=i)).isoformat() for i in range(args.days)]

    for slug, label in ALL_DESTINATIONS:
        update_destination(args.origin, slug, label, dates, workers=args.workers)

    all_data = generate_report.load_all_results()
    generate_report.build_html(all_data)


if __name__ == "__main__":
    main()
