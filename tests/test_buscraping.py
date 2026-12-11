#!/usr/bin/env python3
"""
tests/test_buscraping.py — Suíte automatizada de testes unitários, integração e segurança
para geo_catalog.py, scanner.py, generate_report.py e server.py.

Execução:
    python3 -m unittest discover -s tests -v
"""

import datetime as dt
import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import generate_report
import geo_catalog
import scanner
import server


class TestGeoCatalog(unittest.TestCase):
    def test_all_27_brazilian_ufs_have_flags_and_names(self):
        expected_ufs = {
            "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO",
            "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
            "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
        }
        self.assertEqual(set(geo_catalog.STATE_FLAGS.keys()), expected_ufs)
        self.assertEqual(set(geo_catalog.STATE_NAMES.keys()), expected_ufs)
        for uf, url in geo_catalog.STATE_FLAGS.items():
            self.assertTrue(url.startswith("https://upload.wikimedia.org/"), f"Flag inválida para {uf}: {url}")

    def test_city_to_slug_handles_accents_and_multi_terminal_cities(self):
        self.assertEqual(geo_catalog.city_to_slug("Recife", "PE"), "recife-pe-todos")
        self.assertEqual(geo_catalog.city_to_slug("São Paulo", "SP"), "sao-paulo-sp-todos")
        self.assertEqual(geo_catalog.city_to_slug("Rio de Janeiro", "RJ"), "rio-de-janeiro-rj-todos")
        self.assertEqual(geo_catalog.city_to_slug("Porto Alegre", "RS"), "porto-alegre-rs-todos")
        self.assertEqual(geo_catalog.city_to_slug("Maceió", "AL"), "maceio-al")
        self.assertEqual(geo_catalog.city_to_slug("Vitória da Conquista", "BA"), "vitoria-da-conquista-ba")

    def test_city_to_slug_rejects_invalid_uf_or_empty_city(self):
        with self.assertRaises(ValueError):
            geo_catalog.city_to_slug("Recife", "XX")
        with self.assertRaises(ValueError):
            geo_catalog.city_to_slug("   ", "PE")

    def test_is_valid_slug_blocks_injection_and_path_traversal(self):
        self.assertTrue(geo_catalog.is_valid_slug("recife-pe-todos"))
        self.assertTrue(geo_catalog.is_valid_slug("salvador-ba"))
        self.assertFalse(geo_catalog.is_valid_slug("../etc/passwd"))
        self.assertFalse(geo_catalog.is_valid_slug("recife-pe&admin=true"))
        self.assertFalse(geo_catalog.is_valid_slug("http://127.0.0.1:8080"))
        self.assertFalse(geo_catalog.is_valid_slug("RECIFE-PE"))
        self.assertFalse(geo_catalog.is_valid_slug("a" * 70))

    def test_is_valid_iso_date_enforces_format_and_window(self):
        today = dt.date.today().isoformat()
        plus_30 = (dt.date.today() + dt.timedelta(days=30)).isoformat()
        far_past = "2020-01-01"
        far_future = (dt.date.today() + dt.timedelta(days=500)).isoformat()

        self.assertTrue(geo_catalog.is_valid_iso_date(today))
        self.assertTrue(geo_catalog.is_valid_iso_date(plus_30))
        self.assertFalse(geo_catalog.is_valid_iso_date(far_past))
        self.assertFalse(geo_catalog.is_valid_iso_date(far_future))
        self.assertFalse(geo_catalog.is_valid_iso_date("2026-13-40"))
        self.assertFalse(geo_catalog.is_valid_iso_date("2026-12-01;rm -rf"))

    def test_find_nearest_hub_and_interstate_selection(self):
        # Coordenadas próximas a Boa Viagem / Jaboatão dos Guararapes (Região Metropolitana do Recife)
        recife = geo_catalog.find_nearest_hub(-8.158, -34.918, max_km=42, uf_filter="PE")
        self.assertIsNotNone(recife)
        self.assertEqual(recife["slug"], "recife-pe-todos")
        self.assertEqual(recife["uf"], "PE")

        # Niterói / Região Metropolitana do RJ prioriza rio-de-janeiro-rj-todos dentro de 42km
        rj = geo_catalog.find_nearest_hub(-22.8832, -43.1034, max_km=42, uf_filter="RJ")
        self.assertIsNotNone(rj)
        self.assertEqual(rj["slug"], "rio-de-janeiro-rj-todos")

        # Ponto no oceano longe da costa -> None
        ocean = geo_catalog.find_nearest_hub(0.0, -20.0, max_km=300)
        self.assertIsNone(ocean)

        # Seleção interestadual nunca retorna o mesmo estado de origem
        dests = geo_catalog.select_interstate_destinations("salvador-ba", "BA", -12.9714, -38.5014, limit=8)
        self.assertEqual(len(dests), 8)
        self.assertTrue(all(d["uf"] != "BA" for d in dests))


class TestScannerSecurityAndParsing(unittest.TestCase):
    def test_generate_st_cb_px_is_deterministic_sha256(self):
        tok1 = scanner.generate_st_cb_px("/web/api/v6/trips?from=recife-pe-todos", "SID-123", user_agent="UA-Test")
        tok2 = scanner.generate_st_cb_px("/web/api/v6/trips?from=recife-pe-todos", "SID-123", user_agent="UA-Test")
        self.assertEqual(tok1, tok2)
        self.assertEqual(len(tok1), 64)

    def test_fetch_trips_rejects_invalid_slug_and_date(self):
        today = dt.date.today().isoformat()
        with self.assertRaises(ValueError):
            scanner.fetch_trips_for_date("recife-pe&evil=1", "salvador-ba", today)
        with self.assertRaises(ValueError):
            scanner.fetch_trips_for_date("recife-pe-todos", "../secret", today)
        with self.assertRaises(ValueError):
            scanner.fetch_trips_for_date("recife-pe-todos", "salvador-ba", "not-a-date")

    def test_bff_get_json_blocks_oversized_response_payload(self):
        class FakeOversizedResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit=-1):
                return b"x" * (scanner.MAX_RESPONSE_BYTES + 1)

        with mock.patch("scanner.time.sleep", return_value=None), \
             mock.patch("urllib.request.urlopen", return_value=FakeOversizedResp()):
            result = scanner.bff_get_json("/web/api/v6/trips", retries=1)
            self.assertIsNone(result)

    def test_check_trip_id_jovem_blocks_malicious_trip_id_and_parses_valid_trip(self):
        today = dt.date.today().isoformat()
        malicious_trip = {
            "parts": [{
                "tripId": "../../admin?hack=1",
                "serviceClass": {"name": "Convencional"},
            }]
        }
        with mock.patch("scanner.bff_get_json") as mocked_bff:
            res = scanner.check_trip_id_jovem(malicious_trip, "recife-pe-todos", "salvador-ba", today)
            self.assertIsNone(res)
            mocked_bff.assert_not_called()

        valid_trip = {
            "price": 200.0,
            "duration": {"hours": "12:30"},
            "parts": [{
                "tripId": "TRIP-ABC-123",
                "serviceClass": {"name": "Convencional"},
                "travelCompany": {"name": "Catedral"},
                "departure": {"time": "19:00:00", "name": "Rodoviária Recife TIP"},
                "arrival": {"time": "07:30:00", "name": "Rodoviária Salvador"},
            }],
        }
        fake_v5 = {
            "discounts": {
                "youngIdFullPrice": {"availableSeats": 2, "price": 3.50},
                "youngIdPartialPrice": {"availableSeats": 1, "price": 101.75},
            }
        }
        with mock.patch("scanner.bff_get_json", return_value=fake_v5):
            parsed = scanner.check_trip_id_jovem(valid_trip, "recife-pe-todos", "salvador-ba", today)
            self.assertIsNotNone(parsed)
            self.assertEqual(parsed["id_jovem_100_seats"], 2)
            self.assertEqual(parsed["id_jovem_50_seats"], 1)
            self.assertEqual(parsed["company"], "Catedral")


class TestReportGeneratorAndHtmlSafety(unittest.TestCase):
    def test_safe_json_for_script_escapes_script_breakout(self):
        malicious = {"company": "</script><script>alert(1)</script><!--"}
        encoded = generate_report.safe_json_for_script(malicious)
        self.assertNotIn("</script>", encoded)
        self.assertNotIn("<!--", encoded)
        # Continua sendo JSON válido para o motor JavaScript
        self.assertIn("<\\/script>", encoded)

    def test_generated_index_html_structure_and_security_controls(self):
        with open(generate_report.INDEX_HTML_PATH, encoding="utf-8") as f:
            html = f.read()

        # KPIs antigos removidos e mapa adicionado
        self.assertNotIn('id="kpi100"', html)
        self.assertNotIn('id="kpi50"', html)
        self.assertIn('id="locationMap"', html)

        # 4 componentes superiores presentes
        self.assertIn('id="routeComponent"', html)
        self.assertIn('id="themeMapCard"', html)
        self.assertIn('id="carriersCard"', html)
        self.assertIn('id="calendarCard"', html)
        self.assertIn('id="searchTicketsBtn"', html)

        # Paginação no topo (próximo ao filtro geral) e skeletons presentes
        self.assertIn('id="paginationBar"', html)
        self.assertIn("skeleton-row", html)
        filters_bar_start = html.index('class="filters-bar"')
        table_wrap_start = html.index('class="table-wrap"')
        page_size_pos = html.index('id="pageSizeSelect"')
        self.assertGreater(page_size_pos, filters_bar_start)
        self.assertLess(page_size_pos, table_wrap_start)
        self.assertIn("Object.keys(STATE_NAMES).filter", html)

        # SRI do Leaflet e CSP presentes
        self.assertIn(generate_report.LEAFLET_JS_SRI, html)
        self.assertIn(generate_report.LEAFLET_CSS_SRI, html)
        self.assertIn("Content-Security-Policy", html)


class TestHybridServerSecurityAndResilience(unittest.TestCase):
    def setUp(self):
        self.tmp_cache = tempfile.mkdtemp(prefix="buscraping_test_cache_")
        self.orig_limiter = server.BuscrapingRequestHandler.rate_limiter
        self.orig_coord = server.BuscrapingRequestHandler.coordinator

        server.BuscrapingRequestHandler.rate_limiter = server.SlidingWindowRateLimiter(max_requests=8, window_seconds=60.0)
        server.BuscrapingRequestHandler.coordinator = server.SearchCoordinator(cache_dir=self.tmp_cache, ttl_seconds=300, max_concurrent_scans=2)
        self.httpd = server.create_server("127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.BuscrapingRequestHandler.rate_limiter = self.orig_limiter
        server.BuscrapingRequestHandler.coordinator = self.orig_coord
        shutil.rmtree(self.tmp_cache, ignore_errors=True)

    def _request(self, path: str, headers: dict = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = {"Host": f"localhost:{self.port}"}
        if headers:
            hdrs.update(headers)
        conn.request("GET", path, headers=hdrs)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="ignore")
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, body

    def test_health_endpoint_and_security_headers(self):
        status, hdrs, body = self._request("/api/health")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["ok"])
        lower_hdrs = {k.lower(): v for k, v in hdrs.items()}
        self.assertEqual(lower_hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(lower_hdrs.get("x-content-type-options"), "nosniff")
        self.assertIn("content-security-policy", lower_hdrs)

    def test_dns_rebinding_host_header_blocked(self):
        status, _, body = self._request("/api/health", headers={"Host": "attacker-rebind.evil.com"})
        self.assertEqual(status, 403)
        self.assertIn("DNS Rebinding", body)

    def test_cross_origin_and_sec_fetch_site_blocked(self):
        s1, _, _ = self._request("/api/health", headers={"Origin": "https://malicious.site"})
        self.assertEqual(s1, 403)
        s2, _, _ = self._request("/api/health", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(s2, 403)

    def test_sensitive_files_and_path_traversal_blocked(self):
        for forbidden_path in ["/.git/config", "/scanner.py", "/../etc/passwd", "/output/"]:
            status, _, _ = self._request(forbidden_path)
            self.assertIn(status, (403, 404), f"Caminho {forbidden_path} deveria ser bloqueado, retornou {status}")

    def test_overlong_url_rejected_with_414_and_handler_has_socket_timeout(self):
        self.assertEqual(server.BuscrapingRequestHandler.timeout, 8)
        self.assertLessEqual(server.ThreadingHTTPServer.max_active_connections, 64)
        status, _, _ = self._request("/api/search?" + ("a" * 600))
        self.assertEqual(status, 414)

    def test_rate_limiter_blocks_excessive_requests_with_429(self):
        statuses = []
        for _ in range(10):
            st, hdrs, _ = self._request("/api/health")
            statuses.append(st)
        self.assertIn(429, statuses)
        self.assertEqual(statuses[:8], [200] * 8)

    def test_search_endpoint_single_flight_deduplication_and_cache(self):
        today = dt.date.today().isoformat()
        fake_trip = [{
            "date": today,
            "weekday": "Qua",
            "company": "Real Alagoas",
            "departure_time": "08:00",
            "arrival_time": "12:30",
            "duration": "04:30",
            "service_class": "Convencional",
            "departure_terminal": "Rodoviária",
            "arrival_terminal": "Rodoviária",
            "regular_price": 90.0,
            "id_jovem_100_seats": 2,
            "id_jovem_100_price": 0.0,
            "id_jovem_50_seats": 2,
            "id_jovem_50_price": 45.0,
            "has_online_gratuity": True,
            "trip_id": "TRIP-999",
            "search_url": "https://www.clickbus.com.br/onibus/salvador-ba/aracaju-se",
        }]

        call_count = 0

        def slow_scan(origin, dest, date_str):
            nonlocal call_count
            call_count += 1
            time.sleep(0.15)
            return fake_trip

        with mock.patch("scanner.scan_date", side_effect=slow_scan):
            results = []

            def make_call():
                st, _, body = self._request(f"/api/search?origin=salvador-ba&destination=aracaju-se&date={today}")
                results.append((st, json.loads(body)))

            t1 = threading.Thread(target=make_call)
            t2 = threading.Thread(target=make_call)
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            self.assertEqual(len(results), 2)
            self.assertTrue(all(st == 200 for st, _ in results))
            # Single-flight garante apenas 1 chamada real ao upstream mesmo com 2 clientes simultâneos
            self.assertEqual(call_count, 1)

            # Próxima requisição deve vir direto do cache em disco
            st3, _, body3 = self._request(f"/api/search?origin=salvador-ba&destination=aracaju-se&date={today}")
            self.assertEqual(st3, 200)
            self.assertTrue(json.loads(body3)["cached"])
            self.assertEqual(call_count, 1)

    def test_upstream_circuit_breaker_opens_after_repeated_failures(self):
        today = dt.date.today().isoformat()
        coord = server.SearchCoordinator(cache_dir=self.tmp_cache, ttl_seconds=60)
        coord.breaker = server.UpstreamCircuitBreaker(failure_threshold=3, cooldown_seconds=20.0)

        with mock.patch("scanner.scan_date", side_effect=RuntimeError("ClickBus timeout")):
            for i in range(3):
                with self.assertRaises(RuntimeError):
                    coord.search("fortaleza-ce", "natal-rn", today)

        # Agora o circuito está aberto e falha imediatamente sem bater no upstream
        with mock.patch("scanner.scan_date") as not_called_scan:
            with self.assertRaises(RuntimeError) as ctx:
                coord.search("fortaleza-ce", "natal-rn", today)
            self.assertIn("Circuito temporariamente aberto", str(ctx.exception))
            not_called_scan.assert_not_called()

    def test_daily_5am_schedule_and_roundtrip_enrichment(self):
        workflow_path = os.path.join(server.BASE_DIR, ".github", "workflows", "update-passagens.yml")
        with open(workflow_path, encoding="utf-8") as f:
            wf_text = f.read()
        self.assertIn('cron: "0 8 * * *"', wf_text)

        before_5am = dt.datetime(2026, 12, 11, 4, 30, 0)
        self.assertEqual(server._seconds_until_next_hour(5, before_5am), 1800.0)
        after_5am = dt.datetime(2026, 12, 11, 6, 0, 0)
        self.assertEqual(server._seconds_until_next_hour(5, after_5am), 23 * 3600.0)

        enriched = server.enrich_trip_items(
            [{
                "trip_id": "TRIP-RT-1",
                "has_online_gratuity": True,
                "id_jovem_100_seats": 2,
                "id_jovem_50_seats": 1,
            }],
            origin="salvador-ba",
            destination="recife-pe-todos",
        )
        self.assertEqual(len(enriched), 1)
        self.assertEqual(enriched[0]["origin_uf"], "BA")
        self.assertEqual(enriched[0]["uf"], "PE")
        self.assertEqual(enriched[0]["origin_label"], "Salvador, BA")
        self.assertEqual(enriched[0]["destination_label"], "Recife, PE")

    def test_generated_html_has_roundtrip_drawer_and_explicit_labels(self):
        with open(os.path.join(server.BASE_DIR, "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn('id="directionSelect"', html)
        self.assertIn('id="drawerBackdrop"', html)
        self.assertIn('id="drawerTicketDetails"', html)
        self.assertIn('id="routeDestBtn"', html)
        self.assertIn('id="destPopover"', html)
        self.assertIn("Ver mais", html)
        self.assertIn("Ver menos", html)
        self.assertNotIn("Não verificado", html)

    def test_scanner_downgrades_mismatched_100_percent_price(self):
        fake_trip = {
            "price": 200.0,
            "options": {"isGratuityTrip": True, "hasGratuityCheckout": True},
            "parts": [{
                "tripId": "TRIP-MISMATCH-1",
                "serviceClass": {"name": "Convencional"},
                "travelCompany": {"name": "Teste"},
                "departure": {"time": "08:00", "name": "TIP"},
                "arrival": {"time": "20:00", "name": "Rodoviária"},
            }],
        }
        fake_detail = {
            "isSoldOut": False,
            "discounts": {
                "youngIdFullPrice": {"availableSeats": 2, "price": 100.0, "isAvailable": True},
                "youngIdPartialPrice": {"availableSeats": 0, "price": 100.0, "isAvailable": False},
            },
        }
        with mock.patch("scanner.bff_get_json", return_value=fake_detail):
            res = scanner.check_trip_id_jovem(fake_trip, "recife-pe-todos", "salvador-ba", "2026-12-15")
        self.assertIsNotNone(res)
        self.assertEqual(res["id_jovem_100_seats"], 0)
        self.assertEqual(res["id_jovem_50_seats"], 2)
        self.assertEqual(res["validation_status"], "unverified")

    def test_scanner_estimates_50_percent_price_when_api_returns_zero(self):
        fake_trip = {
            "price": 88.99,
            "options": {"isGratuityTrip": True, "hasGratuityCheckout": True},
            "parts": [{
                "tripId": "TRIP-RA-50",
                "serviceClass": {"name": "Convencional"},
                "travelCompany": {"name": "Real Alagoas"},
                "departure": {"time": "00:20", "name": "TIP"},
                "arrival": {"time": "05:30", "name": "Maceió"},
            }],
        }
        fake_detail = {
            "isSoldOut": False,
            "discounts": {
                "youngIdFullPrice": {"availableSeats": 0, "price": 0.0, "isAvailable": False},
                "youngIdPartialPrice": {"availableSeats": 2, "price": 0.0, "isAvailable": True},
            },
        }
        with mock.patch("scanner.bff_get_json", return_value=fake_detail):
            res = scanner.check_trip_id_jovem(fake_trip, "recife-pe-todos", "maceio-al", "2026-12-17")
        self.assertIsNotNone(res)
        self.assertEqual(res["id_jovem_100_seats"], 0)
        self.assertEqual(res["id_jovem_50_seats"], 2)
        self.assertEqual(res["id_jovem_50_price"], 44.49)
        self.assertTrue(res["id_jovem_50_price_estimated"])

    def test_generated_html_has_booking_revalidation_and_feedback_banner(self):
        with open(os.path.join(server.BASE_DIR, "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("proceedToBooking", html)
        self.assertIn("revalidateTripInBackground", html)
        self.assertIn('id="drawerBookingStatus"', html)
        self.assertIn('id="bookingFeedbackBanner"', html)
        self.assertIn("window.open(routeSearchUrl", html)
        self.assertIn("getIdJovemStatus", html)

    def test_scanner_rejects_trip_without_id_jovem_even_with_regular_seats(self):
        fake_trip = {
            "price": 90.99,
            "options": {"isGratuityTrip": False, "hasGratuityCheckout": True, "isDiscountAvailable": False},
            "parts": [{
                "tripId": "a338001f-1ab1-372e-bbe7-537bb0654d03",
                "serviceClass": {"name": "Convencional"},
                "travelCompany": {"name": "Real Alagoas"},
                "departure": {"time": "23:50:00", "name": "Recife - Rodoviária"},
                "arrival": {"time": "04:40:00", "name": "Maceio - Rodoviária"},
            }],
        }
        with mock.patch("scanner.bff_get_json") as mock_get:
            res = scanner.check_trip_id_jovem(fake_trip, "recife-pe-todos", "maceio-al", "2026-12-13")
        self.assertIsNone(res)
        mock_get.assert_not_called()

    def test_scanner_rejects_trip_with_zero_id_jovem_seats_in_v5(self):
        fake_trip = {
            "price": 90.99,
            "options": {"isGratuityTrip": True, "hasGratuityCheckout": True},
            "parts": [{
                "tripId": "TRIP-ZERO-IDJ",
                "serviceClass": {"name": "Convencional"},
                "travelCompany": {"name": "Real Alagoas"},
                "departure": {"time": "23:50", "name": "Recife"},
                "arrival": {"time": "04:40", "name": "Maceió"},
            }],
        }
        fake_detail = {
            "isSoldOut": False,
            "discounts": {
                "youngIdFullPrice": {"availableSeats": 0, "price": 0.0, "isAvailable": False},
                "youngIdPartialPrice": {"availableSeats": 0, "price": 45.49, "isAvailable": False},
            },
        }
        with mock.patch("scanner.bff_get_json", return_value=fake_detail):
            res = scanner.check_trip_id_jovem(fake_trip, "recife-pe-todos", "maceio-al", "2026-12-13")
        self.assertIsNone(res)

    def test_seat_map_url_preserves_trip_id_route_and_id_jovem_params(self):
        for orig, dest, tid in [
            ("recife-pe-todos", "salvador-ba", "TRIP-CATEDRAL-1"),
            ("recife-pe-todos", "maceio-al", "TRIP-REAL-ALAGOAS-2"),
            ("salvador-ba", "recife-pe-todos", "TRIP-GONTIJO-3"),
        ]:
            url = generate_report.build_seat_map_url(tid, orig, dest)
            self.assertTrue(url.startswith("https://www.clickbus.com.br/viagem?"))
            self.assertIn(f"tripId={tid}", url)
            self.assertIn("discount=true", url)
            self.assertIn("clientId=2", url)
            self.assertIn(f"routeOrigin={orig}", url)
            self.assertIn(f"routeDestination={dest}", url)


if __name__ == "__main__":
    unittest.main()
