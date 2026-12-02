# Buscraping — Interactive Location, Calendar & Progressive Search Design

**Date:** 2026-12-02  
**Status:** Approved

---

## 1. Intent & Why

Buscraping currently operates as a static ID Jovem (100% free and 50% discount conventional interstate bus seats) radar hardcoded to depart from **Recife, PE (`recife-pe-todos`)**, rendering all ~300+ pre-scraped trips at once in a single table.

The goal of this update is to evolve Buscraping into a responsive, location-aware ID Jovem search experience usable from **any Brazilian city**, while keeping **Recife, PE** as the instant zero-friction default and preserving full **GitHub Pages static compatibility** alongside an optional local Python server cache. Users will be able to visualize their departure city on a map, let GPS detect their origin (or choose one manually), pick travel dates or ranges via a dedicated calendar card, filter bus companies in a balanced horizontal chip layout, and browse paginated results with realistic skeleton loading, empty, and error states.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
1. **Interactive Location Map in Top-Right Card:** Replace the two KPI boxes (`Vagas 100% Grátis` and `Vagas 50% Desc.`) inside the upper-right theme card with an interactive map displaying the active departure city/coordinates, paired with browser Geolocation support and graceful fallback when denied or unavailable.
2. **Dynamic Departure Location (Default = Recife, PE):** Keep `Recife, PE` (`recife-pe-todos`) as default; automatically adopt GPS-detected Brazilian city when permission is granted; allow manual selection/search of any Brazilian departure city; keep map, route labels, state flags, and ticket searches synchronized.
3. **Dynamic Route Labels & All-27-UF Flags:** Dynamically update the origin state abbreviation, city name, and official state flag across the intro route indicator (`[Flag] Cidade, UF > Interestadual`), destination states header (`Estados de Destino (Saindo de <Estado>)` / `<UF> > ...`), table route cells, external carrier heading, and WhatsApp share summary.
4. **Horizontal Transportadoras & ID Jovem Filter Layout:** Restructure the upper Bento grid and carrier chip container so badges sit side-by-side (`flex-wrap: wrap`), eliminating single-column vertical stacking and wasted horizontal space while preserving filter behavior and legends.
5. **Paginated Ticket List + Skeletons + States:** Avoid rendering hundreds of rows at once via client-side pagination (with page size & navigation controls), realistic table/card skeleton placeholders during fetches, progressive streaming indicator during live multi-day scans, and clear empty and error states.
6. **4th Upper Bento Card — Travel Date-Range Calendar + Search CTA:** Add an interactive calendar supporting single-date or date-range selection plus a prominent **Buscar Passagens** button. Automatically run the default `[today, today + 30 days]` search on initial page open without user interaction, and apply custom dates when **Buscar Passagens** is clicked.

### Non-Goals
- Processing ticket payments or seat reservations inside Buscraping itself (checkout continues via direct ClickBus `/viagem` seat-map URLs and search URLs).
- Scraping non-ClickBus counter-only carriers that have no online ANTT gratuity API (they remain clearly listed as `Site/TIP` informational links).
- Requiring paid third-party API keys (e.g., Google Maps or Mapbox tokens) that would break static GitHub Pages deployments or leak credentials.

### Anti-Goals (Failure Modes Even If Technically Working)
- **Breaking GitHub Pages deployment:** Requiring a mandatory backend server for the production page to load or search.
- **Blocking UI for minutes on 30-day live scans:** Firing 500+ simultaneous ClickBus BFF requests on origin change, freezing the browser or triggering HTTP 429 bans before showing any tickets.
- **Blank screen while awaiting GPS prompt:** Waiting on `navigator.geolocation` before rendering the default Recife 30-day tickets.
- **Violating `portfolio-naur` aesthetic:** Introducing emojis, clashing colors, unrounded boxes, or breaking dark/light theme parity (`#090909` / `#141414` / `#f28705` / `DM Sans` / film-grain overlay).

---

## 3. Constraints

1. **Static-First Architecture:** `generate_report.py` generates `index.html` and `relatorio_id_jovem.html` alongside `data/trips.json` (updated every 6 hours by `.github/workflows/update-passagens.yml` via `update_all.py` + `scanner.py`). Both HTML files must remain self-contained and work on GitHub Pages without a build step.
2. **ClickBus BFF Protocol & Rate Limits:**
   - Endpoints: `GET https://bff.clickbus.com/web/api/v6/trips?from={origin}&to={dest}&departureDate={YYYY-MM-DD}&clientId=2` and `GET https://bff.clickbus.com/web/api/v5/trips/{tripId}?clientId=2&discount=true`.
   - Signature: `st-cb-px` header = SHA-256 hex digest of compact JSON `{"s":"2a8e4222-9c42-342e-efa5-9132c8ode00e","u":relativePath,"e":{"fp-cb":fpCb,"user-agent":navigator.userAgent}}` (computed in browser via `crypto.subtle.digest('SHA-256', ...)` with pure-JS SHA-256 fallback if opened on non-HTTPS `http://` LAN IP).
   - CORS: `bff.clickbus.com` responds with `Access-Control-Allow-Origin: *` and allows `fp-cb, st-cb-px, x-transaction-id, cb-front-version`. Concurrency must stay capped (max 3 parallel requests + retry backoff on HTTP 429).
3. **Zero-Key Map & Geocoding:**
   - Map: **Leaflet 1.9.x** (loaded from CDN with CSS/JS integrity) using keyless **CartoDB Dark Matter / Positron** tiles (with OpenStreetMap standard tile fallback) that switch automatically when toggling `Escuro` / `Claro` theme.
   - Reverse Geocoding (GPS `(lat, lng)` -> Brazilian city + UF): **BigDataCloud Free Client Reverse Geocode API** (`https://api.bigdatacloud.net/data/reverse-geocode-client`, keyless, CORS-enabled, client-IP/coords safe) with **Nominatim** secondary fallback and **offline Haversine nearest-city fallback** against our embedded Brazilian hub catalog.
   - Manual City Search: Embedded catalog of **60+ major Brazilian interstate bus hubs** (all 27 capitals + key regional cities with exact lat/lng and verified ClickBus slugs such as `recife-pe-todos`, `sao-paulo-sp-todos`, `rio-de-janeiro-rj-todos`, `porto-alegre-rs-todos`, `salvador-ba`, etc.) augmented by **IBGE Localidades API** (`https://servicodados.ibge.gov.br/api/v1/localidades/municipios`, official public CORS API) + Nominatim coordinates lookup so any municipality in Brazil can be selected.
4. **Visual Convention:** Zero emojis in the web UI (matching existing `generate_report.py` rule: *"Zero emojis — apenas as bandeiras oficiais dos estados com a setinha `>`"* and SVG icons where needed).

---

## 4. Approaches Considered

### Approach 1 — Hybrid Static + Progressive Browser BFF + Optional Local `server.py` Cache *(Chosen by User)*
- **How it works:**
  - Keeps `generate_report.py` + `data/trips.json` untouched for GitHub Actions/Pages so the default Recife `[today, today + 30 days]` experience loads almost instantly (with skeleton transition while fetching `data/trips.json`).
  - Adds a browser-side ClickBus BFF client (`Web Crypto SHA-256` + `AbortController` + concurrency pool of 3 + `sessionStorage`/`localStorage` cache) that progressively streams trips day-by-day when the user selects another departure city or dates outside `data/trips.json`.
  - Also includes a lightweight zero-dependency Python `server.py` (`http.server` + `/api/search` + `/api/health` reusing `scanner.py` and disk cache in `output/cache/`). When the frontend detects `/api/health` locally, it routes live searches through `/api/search` for shared disk caching and Python thread-pool speed; on GitHub Pages (`/api/health` 404), it seamlessly uses the browser BFF client.
- **Trade-offs:** Slightly more client JS to sign `st-cb-px` and manage progressive streaming, but works 100% on GitHub Pages AND locally with zero external paid infra.

### Approach 2 — Mandatory Dedicated Python Backend (`FastAPI` / `Flask`)
- **How it works:** Moves all search, filtering, and pagination behind a Python server wrapping `scanner.py`.
- **Trade-offs:** Simpler frontend, no browser rate-limit juggling, **but breaks GitHub Pages static hosting** and requires paid/managed server hosting. Rejected by user in favor of Approach 1.

### Approach 3 — Pre-Scraping All Brazilian Cities via GitHub Actions
- **How it works:** Expands `update_all.py` to scrape 27+ origins × 27+ destinations every 6 hours into static JSON shards.
- **Trade-offs:** Combinatorial explosion (`27 × 26 × 30 > 21,000` route-days per run), exceeding GitHub Actions job timeouts and triggering IP blocks on ClickBus. Ruled out.

---

## 5. Detailed Design

### 5.1 Upper Section Bento Grid (4 Cards) & Carrier Layout (Requests #1, #4, #6)
Replace the cramped 3-column `.bento-top-grid` (`1.45fr 1.05fr 0.7fr`) with a balanced **12-column, 2-row Bento Grid** on desktop (`> 1024px`), collapsing to 2 columns on tablet (`768px–1024px` where appropriate) and 1 column on mobile (`<= 768px`):

```
Desktop (> 1024px) — .bento-top-grid (12 columns)
┌───────────────────────────────────────────┬───────────────────────────────┐
│ CARD 1 (7 cols): Intro & Departure Origin │ CARD 2 (5 cols): Theme + Map  │
│ - Eyebrow + Updated timestamp             │ - [Escuro] [Claro] toggle     │
│ - H1: Passagens ID Jovem 100% & 50%       │ - Interactive Leaflet Map     │
│ - Route pill: [Flag] Cidade, UF > Inter.  │   (user/city marker, GPS btn, │
│ - Origin selector combobox + "Usar GPS"   │    status pill / fallback)    │
├───────────────────────────────────────────┼───────────────────────────────┤
│ CARD 3 (7 cols): Transportadoras ID Jovem │ CARD 4 (5 cols): Calendário   │
│ - Horizontal flex-wrap carrier chips      │ - Month grid (single / range) │
│   side-by-side across full 7-col width    │ - Selected range summary      │
│ - Online ClickBus vs Site/TIP legend      │ - [Buscar Passagens >] button │
└───────────────────────────────────────────┴───────────────────────────────┘
```

- **Why this solves Request #4 cleanly:** Previously, `Transportadoras ID Jovem` sat in a ~350px middle column where chip labels (~210px each) could not fit two per row, forcing a single vertical stack with empty space on the right. Giving Card 3 a 7-column span (~740px on desktop) lets 3–4 chips sit **side-by-side** per row (`display: flex; flex-wrap: wrap; align-items: center; align-content: flex-start; gap: 8px`), filling space evenly.
- **Preserving ticket count visibility without the removed KPI boxes:** Card 2 removes `#kpi100` and `#kpi50` completely as requested. Summary counts remain naturally visible inside the `Todas (N)` / carrier badges, state pills, and the table pagination header (`Exibindo 1–20 de N viagens`).

### 5.2 Location Map & Geolocation Lifecycle (Requests #1 & #2)
- **Default State at T=0:**
  - `origin = { slug: 'recife-pe-todos', city: 'Recife', uf: 'PE', state: 'Pernambuco', lat: -8.0476, lng: -34.8770, source: 'default' }`.
  - Map initializes centered on Recife (`zoom: 11`) with a styled `#f28705` marker and popup `Recife, PE — Origem atual`.
  - Default 30-day search (`[today, today + 30 days]`) runs immediately for Recife without waiting for geolocation.
- **Geolocation Permission Request:**
  - On page load, if the user has not locked a manual origin in `sessionStorage`, request `navigator.geolocation.getCurrentPosition({ enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 })`. Also expose an explicit **"Usar minha localização"** button in both the Intro origin bar and Map overlay so the user can re-detect anytime.
  - **When Permission Granted:**
    1. Reverse-geocode `(lat, lng)` -> `{ city, uf }` (BigDataCloud -> Nominatim -> nearest embedded Brazilian hub within 150km).
    2. Resolve ClickBus origin slug: match against our verified hub dictionary first (handling `-todos` suffixes like `recife-pe-todos`, `sao-paulo-sp-todos`, `rio-de-janeiro-rj-todos`, `porto-alegre-rs-todos`), otherwise slugify `<normalized-city>-<uf-lower>`.
    3. Update map marker to the detected `(lat, lng)` (`flyTo`), update origin state across UI, and if the resolved `slug` differs from the active `origin.slug`, automatically trigger a ticket search for the new departure city using the active date range. (If detected city is Recife, keep the loaded Recife trips and move the pin to the user's exact Recife coordinates.)
  - **When Permission Denied / Timeout / Unavailable / Outside Brazil:**
    - Keep `Recife, PE` (`recife-pe-todos`) active with zero errors thrown.
    - Display a subtle, non-intrusive status caption in the map card footer (e.g., `Origem padrão: Recife, PE • Permissão de localização negada — altere manualmente se desejar`).
- **Manual Departure Location Selection:**
  - Clicking the origin selector opens an inline searchable combobox listing Brazilian cities (60+ preloaded hubs instant-filtered as you type, plus debounced IBGE municipality lookup for all 5,570 Brazilian cities).
  - Selecting a city resolves its coordinates (embedded or Nominatim geocoded, falling back to its state capital's coordinates so the map always pans accurately), updates `origin`, pans the map, updates all flags/labels, resets incompatible destination filters (e.g. if `filterState === origin.uf`), and runs the ticket search for the active date range.

### 5.3 Dynamic Route Component & All-27-State Flags (Request #3)
- Expand `STATE_FLAGS` in `generate_report.py` to cover **all 27 Brazilian UFs** (`AC`, `AL`, `AM`, `AP`, `BA`, `CE`, `DF`, `ES`, `GO`, `MA`, `MG`, `MS`, `MT`, `PA`, `PB`, `PE`, `PI`, `PR`, `RJ`, `RN`, `RO`, `RR`, `RS`, `SC`, `SE`, `SP`, `TO`) + `STATE_NAMES` map.
- Every UI surface referencing origin dynamically binds to `origin`:
  1. **Intro route badge:** `[Flag(origin.uf)] <origin.uf>  <origin.city>, <origin.uf> > Interestadual`.
  2. **Destination states bar (`#stateFlagsBar`):** Eyebrow updates to `Estados de Destino (Saindo de <origin.state>)`; right label updates to `<origin.uf> > Todos os Estados` (or `<origin.uf> > <filterState>`); the `"Todos"` pill uses `FLAGS[origin.uf]`.
  3. **Ticket table route cell:** `[Flag(origin.uf)] > [Flag(row.uf)] <row.destination_label>`.
  4. **External carriers card & WhatsApp message:** Heading updates dynamically (showing Recife-specific TIP notes when `origin.uf === 'PE'` and general ANTT interstate counter/portal guidance when departing from other states); WhatsApp header reads `*LISTA ID JOVEM (Saindo de <origin.city> - <origin.uf>)*`.

### 5.4 Travel Date-Range Selector & Search Execution (Request #6)
- **Component (`Card 4` in `.bento-top-grid`):**
  - Displays a clean interactive monthly calendar grid (`Seg`–`Dom`), month/year header with `<` and `>` navigation buttons (disabling past dates `< today`), active period summary pill (`DD/MM/AAAA > DD/MM/AAAA`), a quick `Padrão (30 dias)` reset action, and a full-width/prominent **Buscar Passagens >** (`accent-btn`) button.
- **Date Selection Rules:**
  1. **Default on Open:** Automatically sets `appliedStart = today` and `appliedEnd = today + 30 days` (computed dynamically from client local date) and executes the initial search **automatically** without requiring any click on the calendar or **Buscar Passagens**.
  2. **Selecting Custom Dates:**
     - First click on date `D1` (`>= today`) sets `draftStart = D1, draftEnd = D1` (single-day selection).
     - Second click on date `D2 >= D1` sets `draftEnd = D2` (date range `[D1, D2]`, highlighting all in-range days). Clicking a date `< D1` or clicking a third time starts a new selection at that date.
     - While `draft` differs from `applied`, the **Buscar Passagens >** button highlights that a new period is ready to apply (e.g., `Buscar Passagens (DD/MM > DD/MM) >`).
  3. **Applying Custom Dates:**
     - Clicking **Buscar Passagens >** commits `appliedStart = draftStart`, `appliedEnd = draftEnd`, resets pagination to page 1, and triggers the ticket search for `(origin, appliedStart, appliedEnd)`.
- **Single Source of Truth:** Remove the old duplicate `<input type="date" id="dateFrom">` and `<input type="date" id="dateTo">` from `.filters-bar` in Row 3 (replacing them with a compact active-range indicator pill that scrolls to/focuses the Calendar card when clicked) so users never face conflicting date filters.

### 5.5 Hybrid Data Fetching, Progressive Streaming, Pagination & UI States (Request #5)
- **Data Resolution Strategy for `(origin, appliedStart, appliedEnd)`:**
  1. **Fast Path (Recife Cache Hit):** When `origin.slug === 'recife-pe-todos'` and `data/trips.json` covers `[appliedStart, appliedEnd]`:
     - Show skeleton rows while fetching `./data/trips.json` on initial boot (falling back to embedded `INITIAL_DATA` if offline/`file://`), filter to `[appliedStart, appliedEnd]`, and render Page 1 immediately.
     - If `appliedEnd` extends past `data/trips.json`'s max scraped date, display cached dates immediately and progressively fetch only the uncached tail dates!
  2. **Live Search Path (Custom Origin or Uncached Dates):**
     - Cancel any in-flight scan via `AbortController`.
     - Clear current rows and display **skeleton ticket placeholders** immediately (`viewState = 'loading'`).
     - Select target interstate destinations:
       - If user picked a specific destination city or state in the filter bar, scan those destinations first.
       - Otherwise, select the top 8 geographically nearest interstate capitals/hubs (`dest.uf !== origin.uf`) plus national hubs (`sao-paulo-sp-todos`, `rio-de-janeiro-rj-todos`, `brasilia-df` if not already included — capped at 10 hubs, with a "Expandir para mais destinos" button if desired) so a multi-day live scan stays fast and relevant.
     - Execute requests in chronological day batches (via local `/api/search` if `server.py` is running, otherwise directly against `https://bff.clickbus.com` from the browser with max 3 concurrent requests + 30-min local cache).
     - **As soon as the first trip with ID Jovem seats (`100%` or `50%`) arrives:** transition `viewState` from full skeleton to live table rendering Page 1, while showing a sleek inline progress bar above the table (`Buscando na ClickBus: X% • N passagens encontradas [Parar]`) as remaining dates stream in.
     - For ranges > 14 days on live browser scans, scan the first 14 days automatically and offer a 1-click `"Continuar varrendo próximos dias"` or continue politely in background with 400ms pacing so ClickBus never blocks the user's IP with 429s.
- **Pagination (`PAGE_SIZE = 20`):**
  - Render at most `20` ticket rows per page in `#tbody` (with a selector for `20` / `50` per page).
  - Render a clean pagination bar below the table: `Exibindo 1–20 de 248 passagens` on the left, and `< Anterior  [1] [2] [3] ... [13]  Próxima >` pill buttons on the right. Changing any filter or page scrolls smoothly to the top of the table card if scrolled past it, and resets to page 1 on filter change.
  - Note on Header `checkAll`: toggles selection for the currently visible page rows (with clear tooltip `Selecionar página atual`).
- **UI States in Ticket List:**
  1. **Skeleton Loading State:** 6 `.skeleton-row` items mirroring the exact 8-column desktop table and mobile card anatomy (animated subtle shimmer respecting dark/light theme variables and `prefers-reduced-motion`).
  2. **Empty State:** Centered card panel inside the table container when 0 trips match (`Nenhuma passagem ID Jovem Convencional encontrada para <Origem> no período selecionado`), with action buttons (`Limpar filtros` / `Voltar para 30 dias`).
  3. **Error State:** Centered alert panel inside the table container when live requests fail (network error / ClickBus 429 / CORS block), showing the human-readable reason plus `Tentar novamente >` and (if not on Recife) `Voltar para Recife, PE >`.

### 5.6 Optional Local Backend (`server.py`) & Generator Compatibility
- **`generate_report.py`:** Remains the single source of truth generating `index.html`, `relatorio_id_jovem.html`, and `data/trips.json`. All new CSS, HTML, Brazilian hub/flag metadata, and JS modules live cleanly inside `generate_report.py` (just like today) so `python3 generate_report.py` and GitHub Actions `.github/workflows/update-passagens.yml` continue working with zero breaking changes.
- **`server.py` (New, Optional):** Lightweight standard-library Python server (`python3 server.py --port 8000`) serving static files from repo root plus:
  - `GET /api/health` -> `{"ok": true}`
  - `GET /api/search?origin=<slug>&destination=<slug>&date=<YYYY-MM-DD>` -> calls `scanner.scan_date(...)` with file-based JSON cache in `output/cache/` (TTL 2 hours) so local development and self-hosted deployments are ultra-fast and resilient.

---

## 6. Builder Calls (Sensible Defaults Left to / Settled by Builder)

- **Map library:** Leaflet 1.9.4 + CartoDB Dark Matter / Positron tiles (zero API key, automatic dark/light theme sync, lightweight ~40KB gzipped).
- **Pagination vs. Infinite Scroll:** Numbered pagination (`20` items/page, configurable `20`/`50`) chosen over pure infinite scroll because Row 4 (`Outras Transportadoras`) sits below the table card and infinite scroll would push Row 4 unreachable on 300-row datasets.
- **Duplicate date inputs in Row 3:** Replaced by a read-only active-period pill linked to the new Upper Section Calendar card so date state never desynchronizes between two separate controls.
- **Live scan destination scope for non-Recife origins:** Prioritizes the user's selected destination state/city if filtered; otherwise scans up to 10 nearest/major interstate hubs progressively with a live progress bar + pause/expand controls to prevent ClickBus HTTP 429 rate-limiting on 30-day windows.
