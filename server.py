#!/usr/bin/env python3
"""
server.py — Servidor HTTP híbrido opcional do Buscraping com proteções defensivas:
- Serve os arquivos estáticos (index.html, data/trips.json, assets) localmente
- Expõe GET /api/health e GET /api/search?origin=...&destination=...&date=...
- Proteções integradas contra:
  1. DNS Rebinding (validação estrita do header Host e Origin/Sec-Fetch-Site)
  2. Flood / DoS / Muitas Requisições (Token Bucket / Sliding Window por IP + semáforo global de concorrência)
  3. Cache Stampede (Single-Flight lock por chave de rota/data + cache em disco com TTL)
  4. Circuit Breaker upstream (protege contra cascata de HTTP 429/5xx na BFF da ClickBus)
  5. SSRF / Path Traversal (validação estrita de slugs, datas e caminhos estáticos restritos à raiz)
"""

import argparse
import collections
import datetime as dt
import http.server
import json
import os
import socketserver
import threading
import time
import urllib.parse
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

import scanner
from geo_catalog import (
    BRAZIL_HUBS,
    STATE_FLAGS,
    STATE_NAMES,
    get_dest_meta_map,
    is_valid_iso_date,
    is_valid_slug,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "output", "cache")
CACHE_TTL_SECONDS = 2 * 3600  # 2 horas de validade para rotas consultadas ao vivo
MAX_URL_LENGTH = 512

DEFAULT_ALLOWED_HOSTS: Set[str] = {
    "localhost",
    "127.0.0.1",
    "[::1]",
    "::1",
}

DEST_META = get_dest_meta_map()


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


def _resolve_slug_meta(slug: str) -> Dict[str, str]:
    meta = DEST_META.get(slug)
    if meta:
        return meta
    parts = slug.split("-")
    uf = parts[-2].upper() if len(parts) >= 2 and parts[-1] == "todos" else parts[-1].upper()
    if uf not in STATE_NAMES:
        uf = "PE"
    city_words = parts[:-2] if parts[-1] == "todos" else parts[:-1]
    city = " ".join(w.capitalize() for w in city_words) or slug
    return {
        "label": f"{city}, {uf}",
        "uf": uf,
        "state": STATE_NAMES.get(uf, uf),
        "city": city,
    }


def enrich_trip_items(items: List[Dict[str, Any]], origin: str, destination: str) -> List[Dict[str, Any]]:
    orig_meta = _resolve_slug_meta(origin)
    meta = _resolve_slug_meta(destination)

    enriched = []
    for raw in items:
        if not raw.get("has_online_gratuity") and raw.get("id_jovem_100_seats", 0) == 0 and raw.get("id_jovem_50_seats", 0) == 0:
            continue
        item = dict(raw)
        item["origin_slug"] = origin
        item["origin_label"] = orig_meta["label"]
        item["origin_uf"] = orig_meta["uf"]
        item["origin_state_name"] = orig_meta["state"]
        item["origin_flag_url"] = STATE_FLAGS.get(orig_meta["uf"], "")
        item["destination_slug"] = destination
        item["destination_label"] = meta["label"]
        item["uf"] = meta["uf"]
        item["state_name"] = meta["state"]
        item["flag_url"] = STATE_FLAGS.get(meta["uf"], "")
        item["seat_map_url"] = build_seat_map_url(str(item.get("trip_id", "")), origin, destination)
        enriched.append(item)
    return enriched


class SlidingWindowRateLimiter:
    """Limitador de taxa em memória por IP com limpeza periódica para evitar exaustão de RAM."""

    def __init__(self, max_requests: int = 90, window_seconds: float = 60.0, max_tracked_ips: int = 4096):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_tracked_ips = max_tracked_ips
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_ip: str, now: Optional[float] = None) -> Tuple[bool, int]:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        with self._lock:
            if client_ip not in self._hits and len(self._hits) >= self.max_tracked_ips:
                # Evita memory leak sob ataque de IPs distribuídos
                stale_ips = [ip for ip, q in self._hits.items() if not q or q[-1] <= cutoff]
                for ip in stale_ips:
                    del self._hits[ip]
                if len(self._hits) >= self.max_tracked_ips:
                    oldest_ip = next(iter(self._hits))
                    del self._hits[oldest_ip]

            q = self._hits.setdefault(client_ip, collections.deque())
            while q and q[0] <= cutoff:
                q.popleft()

            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (ts - q[0])) + 1)
                return False, retry_after

            q.append(ts)
            return True, 0


class UpstreamCircuitBreaker:
    """Abre temporariamente o circuito caso o upstream apresente falhas consecutivas."""

    def __init__(self, failure_threshold: int = 6, cooldown_seconds: float = 30.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._opened_until = 0.0
        self._lock = threading.Lock()

    def is_open(self, now: Optional[float] = None) -> Tuple[bool, int]:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            if ts < self._opened_until:
                return True, max(1, int(self._opened_until - ts))
            return False, 0

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_until = 0.0

    def record_failure(self, now: Optional[float] = None) -> None:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._opened_until = ts + self.cooldown_seconds


class SearchCoordinator:
    """Coordena cache em disco, deduplicação single-flight e limite de concorrência upstream."""

    def __init__(self, cache_dir: str = CACHE_DIR, ttl_seconds: int = CACHE_TTL_SECONDS, max_concurrent_scans: int = 4):
        self.cache_dir = cache_dir
        self.ttl_seconds = ttl_seconds
        self._sem = threading.BoundedSemaphore(max_concurrent_scans)
        self._inflight_lock = threading.Lock()
        self._inflight: Dict[str, threading.Event] = {}
        self.breaker = UpstreamCircuitBreaker()

    def _cache_path(self, origin: str, destination: str, date_str: str) -> str:
        # Slugs e data já validados por regex estrita antes de chegar aqui
        safe_name = f"route_{origin}__{destination}__{date_str}.json"
        full = os.path.realpath(os.path.join(self.cache_dir, safe_name))
        cache_root = os.path.realpath(self.cache_dir)
        if not full.startswith(cache_root + os.sep):
            raise ValueError("Caminho de cache inválido.")
        return full

    def read_cache(self, origin: str, destination: str, date_str: str) -> Optional[List[Dict[str, Any]]]:
        path = self._cache_path(origin, destination, date_str)
        if not os.path.isfile(path):
            return None
        try:
            age = time.time() - os.path.getmtime(path)
            if age > self.ttl_seconds:
                return None
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else None
        except Exception:
            return None

    def write_cache(self, origin: str, destination: str, date_str: str, items: List[Dict[str, Any]]) -> None:
        os.makedirs(self.cache_dir, exist_ok=True)
        path = self._cache_path(origin, destination, date_str)
        tmp_path = f"{path}.tmp.{threading.get_ident()}"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False)
        os.replace(tmp_path, path)

    def search(self, origin: str, destination: str, date_str: str) -> Tuple[List[Dict[str, Any]], bool]:
        """Retorna (trips_enriquecidas, from_cache)."""
        if not is_valid_slug(origin) or not is_valid_slug(destination) or origin == destination:
            raise ValueError("Parâmetros de origem/destino inválidos.")
        if not is_valid_iso_date(date_str):
            raise ValueError("Data fora do intervalo permitido.")

        cached = self.read_cache(origin, destination, date_str)
        if cached is not None:
            return cached, True

        is_open, retry_in = self.breaker.is_open()
        if is_open:
            raise RuntimeError(f"Circuito temporariamente aberto por proteção de taxa ({retry_in}s).")

        key = f"{origin}:{destination}:{date_str}"
        with self._inflight_lock:
            existing_event = self._inflight.get(key)
            if existing_event is None:
                my_event = threading.Event()
                self._inflight[key] = my_event
                leader = True
            else:
                my_event = existing_event
                leader = False

        if not leader:
            my_event.wait(timeout=25.0)
            cached_after = self.read_cache(origin, destination, date_str)
            if cached_after is not None:
                return cached_after, True
            raise RuntimeError("Tempo limite aguardando consulta concorrente.")

        try:
            acquired = self._sem.acquire(timeout=15.0)
            if not acquired:
                raise RuntimeError("Servidor ocupado processando buscas simultâneas.")
            try:
                raw_items = scanner.scan_date(origin, destination, date_str)
                enriched = enrich_trip_items(raw_items, origin, destination)
                self.write_cache(origin, destination, date_str, enriched)
                self.breaker.record_success()
                return enriched, False
            except Exception:
                self.breaker.record_failure()
                raise
            finally:
                self._sem.release()
        finally:
            with self._inflight_lock:
                ev = self._inflight.pop(key, None)
                if ev:
                    ev.set()


def is_allowed_host_header(host_header: str, extra_hosts: Optional[Set[str]] = None) -> bool:
    """Mitiga ataques de DNS Rebinding validando o header HTTP Host."""
    if not host_header:
        return False
    raw = host_header.strip().lower()
    # Lidar com IPv6 entre colchetes ex: [::1]:8000
    if raw.startswith("["):
        bracket_end = raw.find("]")
        if bracket_end == -1:
            return False
        hostname = raw[: bracket_end + 1]
    else:
        hostname = raw.split(":", 1)[0]
    allowed = DEFAULT_ALLOWED_HOSTS | (extra_hosts or set())
    return hostname in allowed


def is_allowed_origin_header(origin_header: Optional[str], allowed_hosts: Optional[Set[str]] = None) -> bool:
    """Bloqueia requisições cross-origin maliciosas para a API local."""
    if not origin_header:
        return True  # Requisições same-origin GET normais podem omitir Origin
    try:
        parsed = urllib.parse.urlparse(origin_header)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    allowed = DEFAULT_ALLOWED_HOSTS | (allowed_hosts or set())
    return host in allowed


class BuscrapingRequestHandler(http.server.SimpleHTTPRequestHandler):
    timeout = 8  # Mitiga ataques Slowloris (conexões TCP ociosas sem envio completo de headers)
    rate_limiter = SlidingWindowRateLimiter(max_requests=120, window_seconds=60.0)
    coordinator = SearchCoordinator()
    extra_allowed_hosts: Set[str] = set()

    # Desativa listagem de diretórios sensíveis (.git, output, etc.)
    STATIC_ALLOW_PREFIXES = ("/index.html", "/relatorio_id_jovem.html", "/data/", "/assets/")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def end_headers(self) -> None:
        # Cabeçalhos defensivos padrão
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https://upload.wikimedia.org https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://framerusercontent.com https://unpkg.com; "
            "connect-src 'self' https://bff.clickbus.com https://api.bigdatacloud.net https://nominatim.openstreetmap.org https://servicodados.ibge.gov.br; "
            "frame-ancestors 'none'; base-uri 'self';",
        )
        super().end_headers()

    def _send_json(self, status: int, payload: Dict[str, Any], extra_headers: Optional[Dict[str, str]] = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _check_security_gates(self) -> bool:
        if len(self.path) > MAX_URL_LENGTH:
            self._send_json(414, {"error": "URL excede o tamanho máximo permitido."})
            return False

        host_hdr = self.headers.get("Host", "")
        if not is_allowed_host_header(host_hdr, self.extra_allowed_hosts):
            self._send_json(403, {"error": "Host não autorizado (proteção contra DNS Rebinding)."})
            return False

        origin_hdr = self.headers.get("Origin")
        if not is_allowed_origin_header(origin_hdr, self.extra_allowed_hosts):
            self._send_json(403, {"error": "Origin cross-site não autorizada."})
            return False

        sec_fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if sec_fetch_site == "cross-site" and self.path.startswith("/api/"):
            self._send_json(403, {"error": "Requisição cross-site bloqueada."})
            return False

        client_ip = self.client_address[0] if self.client_address else "unknown"
        allowed, retry_after = self.rate_limiter.allow(client_ip)
        if not allowed:
            self._send_json(
                429,
                {"error": "Muitas requisições em curto período. Aguarde antes de tentar novamente.", "retry_after": retry_after},
                extra_headers={"Retry-After": str(retry_after)},
            )
            return False
        return True

    def do_GET(self) -> None:
        if not self._check_security_gates():
            return

        parsed = urllib.parse.urlparse(self.path)
        clean_path = parsed.path

        if clean_path == "/api/health":
            self._send_json(200, {"ok": True, "mode": "hybrid-local", "hubs": len(BRAZIL_HUBS)})
            return

        if clean_path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
            origin = (qs.get("origin") or [""])[0].strip()
            destination = (qs.get("destination") or [""])[0].strip()
            date_str = (qs.get("date") or [""])[0].strip()

            if not is_valid_slug(origin) or not is_valid_slug(destination) or origin == destination:
                self._send_json(400, {"error": "Slugs de origem ou destino inválidos."})
                return
            if not is_valid_iso_date(date_str):
                self._send_json(400, {"error": "Data inválida ou fora do intervalo permitido."})
                return

            try:
                trips, from_cache = self.coordinator.search(origin, destination, date_str)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "origin": origin,
                        "destination": destination,
                        "date": date_str,
                        "cached": from_cache,
                        "trips": trips,
                    },
                )
            except ValueError as ve:
                self._send_json(400, {"error": str(ve)})
            except RuntimeError as re_err:
                self._send_json(503, {"error": str(re_err)})
            except Exception:
                self._send_json(502, {"error": "Falha temporária ao consultar o serviço de passagens."})
            return

        # Servir apenas a página principal e pastas públicas explícitas (bloqueando .git, .py, output bruto)
        if clean_path == "/":
            self.path = "/index.html"
            return super().do_GET()

        if any(clean_path == p or (p.endswith("/") and clean_path.startswith(p)) for p in self.STATIC_ALLOW_PREFIXES):
            if ".." in clean_path or clean_path.startswith("/."):
                self._send_json(403, {"error": "Acesso negado."})
                return
            return super().do_GET()

        self._send_json(404, {"error": "Recurso não encontrado."})

    def list_directory(self, path: str) -> None:  # type: ignore[override]
        self._send_json(403, {"error": "Listagem de diretórios desabilitada."})
        return None


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 32
    max_active_connections = 48

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._conn_sem = threading.BoundedSemaphore(self.max_active_connections)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._conn_sem.acquire(blocking=False):
            # Rejeita excesso de conexões simultâneas sem criar threads ilimitadas
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()


def _seconds_until_next_hour(target_hour: int, now: Optional[dt.datetime] = None) -> float:
    """Calcula quantos segundos faltam até a próxima ocorrência de target_hour:00:00 (horário local)."""
    current = now or dt.datetime.now()
    next_run = current.replace(hour=target_hour, minute=0, second=0, microsecond=0)
    if next_run <= current:
        next_run += dt.timedelta(days=1)
    return max(1.0, (next_run - current).total_seconds())


def start_daily_auto_updater(target_hour: int = 5, stop_event: Optional[threading.Event] = None) -> Optional[threading.Thread]:
    """Inicia thread daemon que atualiza todas as passagens diariamente no horário configurado (padrão: 05:00)."""
    if target_hour < 0 or target_hour > 23:
        return None
    stop_ev = stop_event or threading.Event()

    def _loop() -> None:
        import update_all

        while not stop_ev.is_set():
            wait_secs = _seconds_until_next_hour(target_hour)
            if stop_ev.wait(wait_secs):
                break
            try:
                print(f"[auto-update] Iniciando atualização diária das {target_hour:02d}:00...", flush=True)
                update_all.run_update(days=35, workers=2)
                print("[auto-update] Atualização diária concluída.", flush=True)
            except Exception as exc:
                print(f"[auto-update] Falha na atualização diária: {exc}", flush=True)

    t = threading.Thread(target=_loop, name="daily-auto-updater", daemon=True)
    t.start()
    return t


def create_server(host: str = "127.0.0.1", port: int = 8000, allowed_hosts: Optional[Set[str]] = None) -> ThreadingHTTPServer:
    BuscrapingRequestHandler.extra_allowed_hosts = set(allowed_hosts or set())
    return ThreadingHTTPServer((host, port), BuscrapingRequestHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor local híbrido do Buscraping com cache e rate-limit")
    parser.add_argument("--host", default="127.0.0.1", help="Endereço de bind (padrão seguro: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Porta HTTP (padrão: 8000)")
    parser.add_argument("--allow-host", action="append", default=[], help="Hosts extras permitidos no header Host")
    parser.add_argument(
        "--auto-update-hour",
        type=int,
        default=5,
        help="Hora local (0-23) para atualização automática diária das passagens (padrão: 5; -1 desativa)",
    )
    args = parser.parse_args()

    stop_ev = threading.Event()
    if 0 <= args.auto_update_hour <= 23:
        start_daily_auto_updater(args.auto_update_hour, stop_ev)
        print(f"Atualização automática diária agendada para as {args.auto_update_hour:02d}:00.")

    srv = create_server(args.host, args.port, set(h.lower() for h in args.allow_host))
    print(f"Buscraping servidor híbrido rodando em http://{args.host}:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor...")
    finally:
        stop_ev.set()
        srv.server_close()


if __name__ == "__main__":
    main()
