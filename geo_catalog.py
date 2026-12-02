#!/usr/bin/env python3
"""
geo_catalog.py — Catálogo geográfico brasileiro, bandeiras oficiais das 27 UFs,
polos rodoviários interestaduais da ClickBus e utilitários de validação/rotas.
"""

import datetime as dt
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional

# Bandeiras oficiais das 27 Unidades Federativas (Wikimedia Commons SVG verificados)
STATE_FLAGS: Dict[str, str] = {
    "AC": "https://upload.wikimedia.org/wikipedia/commons/4/4c/Bandeira_do_Acre.svg",
    "AL": "https://upload.wikimedia.org/wikipedia/commons/8/88/Bandeira_de_Alagoas.svg",
    "AM": "https://upload.wikimedia.org/wikipedia/commons/6/6b/Bandeira_do_Amazonas.svg",
    "AP": "https://upload.wikimedia.org/wikipedia/commons/0/0c/Bandeira_do_Amap%C3%A1.svg",
    "BA": "https://upload.wikimedia.org/wikipedia/commons/2/28/Bandeira_da_Bahia.svg",
    "CE": "https://upload.wikimedia.org/wikipedia/commons/2/2e/Bandeira_do_Cear%C3%A1.svg",
    "DF": "https://upload.wikimedia.org/wikipedia/commons/3/3c/Bandeira_do_Distrito_Federal_%28Brasil%29.svg",
    "ES": "https://upload.wikimedia.org/wikipedia/commons/4/43/Bandeira_do_Esp%C3%ADrito_Santo.svg",
    "GO": "https://upload.wikimedia.org/wikipedia/commons/b/be/Flag_of_Goi%C3%A1s.svg",
    "MA": "https://upload.wikimedia.org/wikipedia/commons/4/45/Bandeira_do_Maranh%C3%A3o.svg",
    "MG": "https://upload.wikimedia.org/wikipedia/commons/f/f4/Bandeira_de_Minas_Gerais.svg",
    "MS": "https://upload.wikimedia.org/wikipedia/commons/6/64/Bandeira_de_Mato_Grosso_do_Sul.svg",
    "MT": "https://upload.wikimedia.org/wikipedia/commons/0/0b/Bandeira_de_Mato_Grosso.svg",
    "PA": "https://upload.wikimedia.org/wikipedia/commons/0/02/Bandeira_do_Par%C3%A1.svg",
    "PB": "https://upload.wikimedia.org/wikipedia/commons/b/bb/Bandeira_da_Para%C3%ADba.svg",
    "PE": "https://upload.wikimedia.org/wikipedia/commons/5/59/Bandeira_de_Pernambuco.svg",
    "PI": "https://upload.wikimedia.org/wikipedia/commons/3/33/Bandeira_do_Piau%C3%AD.svg",
    "PR": "https://upload.wikimedia.org/wikipedia/commons/9/93/Bandeira_do_Paran%C3%A1.svg",
    "RJ": "https://upload.wikimedia.org/wikipedia/commons/7/73/Bandeira_do_estado_do_Rio_de_Janeiro.svg",
    "RN": "https://upload.wikimedia.org/wikipedia/commons/3/30/Bandeira_do_Rio_Grande_do_Norte.svg",
    "RO": "https://upload.wikimedia.org/wikipedia/commons/f/fa/Bandeira_de_Rond%C3%B4nia.svg",
    "RR": "https://upload.wikimedia.org/wikipedia/commons/9/98/Bandeira_de_Roraima.svg",
    "RS": "https://upload.wikimedia.org/wikipedia/commons/6/63/Bandeira_do_Rio_Grande_do_Sul.svg",
    "SC": "https://upload.wikimedia.org/wikipedia/commons/1/1a/Bandeira_de_Santa_Catarina.svg",
    "SE": "https://upload.wikimedia.org/wikipedia/commons/b/be/Bandeira_de_Sergipe.svg",
    "SP": "https://upload.wikimedia.org/wikipedia/commons/2/2b/Bandeira_do_estado_de_S%C3%A3o_Paulo.svg",
    "TO": "https://upload.wikimedia.org/wikipedia/commons/f/ff/Bandeira_do_Tocantins.svg",
}

STATE_NAMES: Dict[str, str] = {
    "AC": "Acre",
    "AL": "Alagoas",
    "AM": "Amazonas",
    "AP": "Amapá",
    "BA": "Bahia",
    "CE": "Ceará",
    "DF": "Distrito Federal",
    "ES": "Espírito Santo",
    "GO": "Goiás",
    "MA": "Maranhão",
    "MG": "Minas Gerais",
    "MS": "Mato Grosso do Sul",
    "MT": "Mato Grosso",
    "PA": "Pará",
    "PB": "Paraíba",
    "PE": "Pernambuco",
    "PI": "Piauí",
    "PR": "Paraná",
    "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte",
    "RO": "Rondônia",
    "RR": "Roraima",
    "RS": "Rio Grande do Sul",
    "SC": "Santa Catarina",
    "SE": "Sergipe",
    "SP": "São Paulo",
    "TO": "Tocantins",
}

# Cidades com múltiplos terminais na ClickBus que usam sufixo `-todos`
MULTI_TERMINAL_SLUGS: Dict[str, str] = {
    "recife-pe": "recife-pe-todos",
    "sao-paulo-sp": "sao-paulo-sp-todos",
    "rio-de-janeiro-rj": "rio-de-janeiro-rj-todos",
    "porto-alegre-rs": "porto-alegre-rs-todos",
}

# Catálogo principal de capitais e polos rodoviários interestaduais (27 UFs)
BRAZIL_HUBS: List[Dict[str, Any]] = [
    # Nordeste
    {"slug": "recife-pe-todos", "city": "Recife", "uf": "PE", "lat": -8.0476, "lng": -34.8770, "capital": True},
    {"slug": "caruaru-pe", "city": "Caruaru", "uf": "PE", "lat": -8.2845, "lng": -35.9699, "capital": False},
    {"slug": "petrolina-pe", "city": "Petrolina", "uf": "PE", "lat": -9.3891, "lng": -40.5030, "capital": False},
    {"slug": "garanhuns-pe", "city": "Garanhuns", "uf": "PE", "lat": -8.8907, "lng": -36.4966, "capital": False},
    {"slug": "serra-talhada-pe", "city": "Serra Talhada", "uf": "PE", "lat": -7.9882, "lng": -38.2941, "capital": False},
    {"slug": "salvador-ba", "city": "Salvador", "uf": "BA", "lat": -12.9714, "lng": -38.5014, "capital": True},
    {"slug": "feira-de-santana-ba", "city": "Feira de Santana", "uf": "BA", "lat": -12.2664, "lng": -38.9663, "capital": False},
    {"slug": "vitoria-da-conquista-ba", "city": "Vitória da Conquista", "uf": "BA", "lat": -14.8619, "lng": -40.8445, "capital": False},
    {"slug": "itabuna-ba", "city": "Itabuna", "uf": "BA", "lat": -14.7876, "lng": -39.2781, "capital": False},
    {"slug": "ilheus-ba", "city": "Ilhéus", "uf": "BA", "lat": -14.7935, "lng": -39.0464, "capital": False},
    {"slug": "juazeiro-ba", "city": "Juazeiro", "uf": "BA", "lat": -9.4162, "lng": -40.5033, "capital": False},
    {"slug": "alagoinhas-ba", "city": "Alagoinhas", "uf": "BA", "lat": -12.1336, "lng": -38.4192, "capital": False},
    {"slug": "barreiras-ba", "city": "Barreiras", "uf": "BA", "lat": -12.1483, "lng": -44.9925, "capital": False},
    {"slug": "porto-seguro-ba", "city": "Porto Seguro", "uf": "BA", "lat": -16.4435, "lng": -39.0643, "capital": False},
    {"slug": "maceio-al", "city": "Maceió", "uf": "AL", "lat": -9.6658, "lng": -35.7353, "capital": True},
    {"slug": "arapiraca-al", "city": "Arapiraca", "uf": "AL", "lat": -9.7525, "lng": -36.6611, "capital": False},
    {"slug": "aracaju-se", "city": "Aracaju", "uf": "SE", "lat": -10.9472, "lng": -37.0731, "capital": True},
    {"slug": "joao-pessoa-pb", "city": "João Pessoa", "uf": "PB", "lat": -7.1195, "lng": -34.8450, "capital": True},
    {"slug": "campina-grande-pb", "city": "Campina Grande", "uf": "PB", "lat": -7.2307, "lng": -35.8817, "capital": False},
    {"slug": "patos-pb", "city": "Patos", "uf": "PB", "lat": -7.0174, "lng": -37.2747, "capital": False},
    {"slug": "natal-rn", "city": "Natal", "uf": "RN", "lat": -5.7945, "lng": -35.2110, "capital": True},
    {"slug": "mossoro-rn", "city": "Mossoró", "uf": "RN", "lat": -5.1878, "lng": -37.3442, "capital": False},
    {"slug": "fortaleza-ce", "city": "Fortaleza", "uf": "CE", "lat": -3.7319, "lng": -38.5267, "capital": True},
    {"slug": "juazeiro-do-norte-ce", "city": "Juazeiro do Norte", "uf": "CE", "lat": -7.2131, "lng": -39.3153, "capital": False},
    {"slug": "sobral-ce", "city": "Sobral", "uf": "CE", "lat": -3.6887, "lng": -40.3497, "capital": False},
    {"slug": "teresina-pi", "city": "Teresina", "uf": "PI", "lat": -5.0892, "lng": -42.8019, "capital": True},
    {"slug": "parnaiba-pi", "city": "Parnaíba", "uf": "PI", "lat": -2.9058, "lng": -41.7754, "capital": False},
    {"slug": "picos-pi", "city": "Picos", "uf": "PI", "lat": -7.0769, "lng": -41.4672, "capital": False},
    {"slug": "sao-luis-ma", "city": "São Luís", "uf": "MA", "lat": -2.5307, "lng": -44.3068, "capital": True},
    {"slug": "imperatriz-ma", "city": "Imperatriz", "uf": "MA", "lat": -5.5185, "lng": -47.4777, "capital": False},
    # Sudeste
    {"slug": "sao-paulo-sp-todos", "city": "São Paulo", "uf": "SP", "lat": -23.5505, "lng": -46.6333, "capital": True},
    {"slug": "campinas-sp", "city": "Campinas", "uf": "SP", "lat": -22.9099, "lng": -47.0626, "capital": False},
    {"slug": "ribeirao-preto-sp", "city": "Ribeirão Preto", "uf": "SP", "lat": -21.1704, "lng": -47.8103, "capital": False},
    {"slug": "sao-jose-dos-campos-sp", "city": "São José dos Campos", "uf": "SP", "lat": -23.2237, "lng": -45.9009, "capital": False},
    {"slug": "santos-sp", "city": "Santos", "uf": "SP", "lat": -23.9608, "lng": -46.3336, "capital": False},
    {"slug": "sao-jose-do-rio-preto-sp", "city": "São José do Rio Preto", "uf": "SP", "lat": -20.8113, "lng": -49.3758, "capital": False},
    {"slug": "rio-de-janeiro-rj-todos", "city": "Rio de Janeiro", "uf": "RJ", "lat": -22.9068, "lng": -43.1729, "capital": True},
    {"slug": "niteroi-rj", "city": "Niterói", "uf": "RJ", "lat": -22.8832, "lng": -43.1034, "capital": False},
    {"slug": "campos-dos-goytacazes-rj", "city": "Campos dos Goytacazes", "uf": "RJ", "lat": -21.7622, "lng": -41.3181, "capital": False},
    {"slug": "belo-horizonte-mg", "city": "Belo Horizonte", "uf": "MG", "lat": -19.9167, "lng": -43.9345, "capital": True},
    {"slug": "uberlandia-mg", "city": "Uberlândia", "uf": "MG", "lat": -18.9186, "lng": -48.2772, "capital": False},
    {"slug": "juiz-de-fora-mg", "city": "Juiz de Fora", "uf": "MG", "lat": -21.7642, "lng": -43.3503, "capital": False},
    {"slug": "montes-claros-mg", "city": "Montes Claros", "uf": "MG", "lat": -16.7286, "lng": -43.8578, "capital": False},
    {"slug": "governador-valadares-mg", "city": "Gov. Valadares", "uf": "MG", "lat": -18.8511, "lng": -41.9494, "capital": False},
    {"slug": "teofilo-otoni-mg", "city": "Teófilo Otoni", "uf": "MG", "lat": -17.8575, "lng": -41.5053, "capital": False},
    {"slug": "vitoria-es", "city": "Vitória", "uf": "ES", "lat": -20.3155, "lng": -40.3128, "capital": True},
    # Centro-Oeste
    {"slug": "brasilia-df", "city": "Brasília", "uf": "DF", "lat": -15.7975, "lng": -47.8919, "capital": True},
    {"slug": "goiania-go", "city": "Goiânia", "uf": "GO", "lat": -16.6869, "lng": -49.2648, "capital": True},
    {"slug": "anapolis-go", "city": "Anápolis", "uf": "GO", "lat": -16.3281, "lng": -48.9530, "capital": False},
    {"slug": "cuiaba-mt", "city": "Cuiabá", "uf": "MT", "lat": -15.6014, "lng": -56.0979, "capital": True},
    {"slug": "rondonopolis-mt", "city": "Rondonópolis", "uf": "MT", "lat": -16.4673, "lng": -54.6372, "capital": False},
    {"slug": "sinop-mt", "city": "Sinop", "uf": "MT", "lat": -11.8608, "lng": -55.5095, "capital": False},
    {"slug": "campo-grande-ms", "city": "Campo Grande", "uf": "MS", "lat": -20.4697, "lng": -54.6201, "capital": True},
    {"slug": "dourados-ms", "city": "Dourados", "uf": "MS", "lat": -22.2231, "lng": -54.8120, "capital": False},
    # Sul
    {"slug": "curitiba-pr", "city": "Curitiba", "uf": "PR", "lat": -25.4284, "lng": -49.2733, "capital": True},
    {"slug": "londrina-pr", "city": "Londrina", "uf": "PR", "lat": -23.3045, "lng": -51.1696, "capital": False},
    {"slug": "maringa-pr", "city": "Maringá", "uf": "PR", "lat": -23.4210, "lng": -51.9331, "capital": False},
    {"slug": "foz-do-iguacu-pr", "city": "Foz do Iguaçu", "uf": "PR", "lat": -25.5163, "lng": -54.5854, "capital": False},
    {"slug": "florianopolis-sc", "city": "Florianópolis", "uf": "SC", "lat": -27.5954, "lng": -48.5480, "capital": True},
    {"slug": "joinville-sc", "city": "Joinville", "uf": "SC", "lat": -26.3045, "lng": -48.8487, "capital": False},
    {"slug": "blumenau-sc", "city": "Blumenau", "uf": "SC", "lat": -26.9194, "lng": -49.0661, "capital": False},
    {"slug": "porto-alegre-rs-todos", "city": "Porto Alegre", "uf": "RS", "lat": -30.0346, "lng": -51.2177, "capital": True},
    {"slug": "caxias-do-sul-rs", "city": "Caxias do Sul", "uf": "RS", "lat": -29.1634, "lng": -51.1797, "capital": False},
    {"slug": "pelotas-rs", "city": "Pelotas", "uf": "RS", "lat": -31.7654, "lng": -52.3376, "capital": False},
    # Norte
    {"slug": "belem-pa", "city": "Belém", "uf": "PA", "lat": -1.4558, "lng": -48.4902, "capital": True},
    {"slug": "maraba-pa", "city": "Marabá", "uf": "PA", "lat": -5.3686, "lng": -49.1178, "capital": False},
    {"slug": "palmas-to", "city": "Palmas", "uf": "TO", "lat": -10.1840, "lng": -48.3336, "capital": True},
    {"slug": "araguaina-to", "city": "Araguaína", "uf": "TO", "lat": -7.1920, "lng": -48.2078, "capital": False},
    {"slug": "porto-velho-ro", "city": "Porto Velho", "uf": "RO", "lat": -8.7612, "lng": -63.9004, "capital": True},
    {"slug": "rio-branco-ac", "city": "Rio Branco", "uf": "AC", "lat": -9.9754, "lng": -67.8249, "capital": True},
    {"slug": "manaus-am", "city": "Manaus", "uf": "AM", "lat": -3.1190, "lng": -60.0217, "capital": True},
    {"slug": "macapa-ap", "city": "Macapá", "uf": "AP", "lat": 0.0356, "lng": -51.0705, "capital": True},
    {"slug": "boa-vista-rr", "city": "Boa Vista", "uf": "RR", "lat": 2.8235, "lng": -60.6758, "capital": True},
]

# Enriquecer cada hub com label e state
for _hub in BRAZIL_HUBS:
    _hub["label"] = f"{_hub['city']}, {_hub['uf']}"
    _hub["state"] = STATE_NAMES.get(_hub["uf"], _hub["uf"])

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){1,10}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def get_dest_meta_map() -> Dict[str, Dict[str, str]]:
    """Retorna dicionário slug -> {label, uf, state, city} compatível com DEST_META."""
    meta: Dict[str, Dict[str, str]] = {}
    for h in BRAZIL_HUBS:
        meta[h["slug"]] = {
            "label": h["label"],
            "uf": h["uf"],
            "state": h["state"],
            "city": h["city"],
        }
    return meta


def normalize_ascii(text: str) -> str:
    """Remove acentos, cedilha e converte para kebab-case minúsculo."""
    nfkd = unicodedata.normalize("NFKD", (text or "").strip())
    ascii_str = "".join(c for c in nfkd if not unicodedata.combining(c))
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_str.lower()).strip("-")
    return cleaned


def city_to_slug(city_name: str, uf: str) -> str:
    """Converte nome da cidade + UF em slug válido da ClickBus."""
    uf_norm = normalize_ascii(uf).upper()
    if uf_norm not in STATE_NAMES:
        raise ValueError(f"UF inválida: {uf!r}")
    city_norm = normalize_ascii(city_name)
    if not city_norm:
        raise ValueError("Nome de cidade vazio.")
    base = f"{city_norm}-{uf_norm.lower()}"
    return MULTI_TERMINAL_SLUGS.get(base, base)


def is_valid_slug(slug: str) -> bool:
    """Valida estritamente um slug ClickBus para impedir path traversal, SSRF e query injection."""
    if not isinstance(slug, str) or len(slug) < 4 or len(slug) > 64:
        return False
    return bool(SLUG_RE.match(slug))


def is_valid_iso_date(date_str: str, max_past_days: int = 2, max_future_days: int = 210) -> bool:
    """Valida formato YYYY-MM-DD e janela temporal razoável."""
    if not isinstance(date_str, str) or not ISO_DATE_RE.match(date_str):
        return False
    try:
        parsed = dt.date.fromisoformat(date_str)
    except ValueError:
        return False
    today = dt.date.today()
    min_dt = today - dt.timedelta(days=max_past_days)
    max_dt = today + dt.timedelta(days=max_future_days)
    return min_dt <= parsed <= max_dt


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula a distância geodésica aproximada em km entre dois pontos."""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def find_nearest_hub(lat: float, lng: float, max_km: float = 350.0, uf_filter: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Encontra o polo rodoviário brasileiro mais próximo das coordenadas informadas."""
    best: Optional[Dict[str, Any]] = None
    best_score = float("inf")
    best_dist = float("inf")
    for hub in BRAZIL_HUBS:
        if uf_filter and hub["uf"] != uf_filter:
            continue
        d = haversine_km(lat, lng, hub["lat"], hub["lng"])
        if d > max_km:
            continue
        # Em regiões metropolitanas (até 45km), priorizar a capital/hub multi-terminal
        score = (d - 25.0) if (hub.get("capital") and d <= 45.0) else d
        if score < best_score:
            best_score = score
            best_dist = d
            best = hub
    if best is not None:
        result = dict(best)
        result["distance_km"] = round(best_dist, 1)
        return result
    return None


def select_interstate_destinations(
    origin_slug: str,
    origin_uf: str,
    origin_lat: float,
    origin_lng: float,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """
    Seleciona os melhores destinos interestaduais para varredura ao vivo a partir de uma origem:
    combina capitais/polos mais próximos de outros estados + eixos nacionais (SP, RJ, DF).
    """
    candidates = [
        h for h in BRAZIL_HUBS
        if h["slug"] != origin_slug and h["uf"] != origin_uf
    ]
    candidates.sort(
        key=lambda h: (
            haversine_km(origin_lat, origin_lng, h["lat"], h["lng"])
            * (0.82 if h.get("capital") else 1.15)
        )
    )

    picked: List[Dict[str, Any]] = []
    seen = set()
    for c in candidates:
        if len(picked) >= max(1, limit - 2):
            break
        picked.append(c)
        seen.add(c["slug"])

    # Garantir polos nacionais principais se ainda houver espaço e forem de outro estado
    for national_slug in ("sao-paulo-sp-todos", "rio-de-janeiro-rj-todos", "brasilia-df", "salvador-ba"):
        if len(picked) >= limit:
            break
        if national_slug not in seen:
            hub = next((h for h in candidates if h["slug"] == national_slug), None)
            if hub:
                picked.append(hub)
                seen.add(national_slug)

    return picked[:limit]
