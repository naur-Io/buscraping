# 🚌 buscraping — Radar de Passagens ID Jovem (100% e 50%)

<p align="left">
  <a href="https://github.com/naur-Io/buscraping/actions">
    <img src="https://img.shields.io/github/actions/workflow/status/naur-Io/buscraping/update.yml?label=Atualiza%C3%A7%C3%A3o%20Autom%C3%A1tica&logo=githubactions&logoColor=white" alt="GitHub Actions Status" />
  </a>
  <a href="https://naur-io.github.io/buscraping/">
    <img src="https://img.shields.io/badge/Painel_ao_Vivo-GitHub_Pages-2ea44f?logo=githubpages&logoColor=white" alt="GitHub Pages" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Cobertura-27_UFs_Brasil-009c3b" alt="27 UFs" />
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" />
  </a>
</p>

Scanner automatizado das APIs BFF (`v6` e `v5`) da ClickBus para localizar assentos reais do programa **ID Jovem** (gratuidade de 100% e desconto de 50%) em viagens interestaduais no Brasil — **sem depender de navegadores headless** (Playwright/Selenium), usando assinatura criptográfica `SHA-256` (`st-cb-px`) diretamente nas requisições HTTP.

O sistema varre itinerários partindo de origens configuráveis para destinos nas **27 Unidades Federativas (UFs)**, filtra falsos positivos da interface web, preserva dados em cache quando há falhas temporárias na origem e publica um **painel interativo atualizado automaticamente via GitHub Actions + GitHub Pages**.

---

## O problema e a solução

Na interface padrão da ClickBus, o filtro *"Passagens com benefícios"* (`isGratuityTrip: true`) mistura categorias incompatíveis com a regra do ID Jovem — como ônibus **Leito / Semi-leito** (que não participam da cota legal) ou viações com checkout de benefício desabilitado (`hasGratuityCheckout: false`). Quem busca manualmente precisa abrir viagem por viagem para descobrir se há vaga real.

O **buscraping** resolve isso em duas etapas diretas na camada de API:

1. **Descoberta de viagens (`/web/api/v6/trips`):** Consulta todas as partidas na data desejada e descarta na origem qualquer viagem que não seja da categoria **Convencional** ou que não possua checkout de benefício habilitado.
2. **Inspeção real de assentos (`/web/api/v5/trips/{tripId}?clientId=2&discount=true`):** Consulta o JSON detalhado de assentos apenas das viagens elegíveis e extrai a disponibilidade exata por modalidade:
   - `discounts.youngIdFullPrice.availableSeats` → **Vagas ID Jovem 100% Grátis**
   - `discounts.youngIdPartialPrice.availableSeats` → **Vagas ID Jovem 50% Desconto**

---

## Principais funcionalidades

- **Zero Browser Overhead:** Requisições HTTP diretas com geração de assinatura `SHA-256` (`st-cb-px`), reduzindo o tempo de varredura e o consumo de memória para rodar em runners gratuitos de CI.
- **Catálogo Geográfico Nacional (`geo_catalog.py`):** Suporte estruturado às **27 UFs do Brasil** com validação e sanitização de entradas (*input hardening*).
- **Resiliência e Cache Inteligente (`update_all.py` / `scanner.py`):** Quando uma consulta falha por indisponibilidade temporária ou bloqueio momentâneo na API externa, o atualizador preserva as viagens válidas já armazenadas em cache em vez de sobrescrever com vazio.
- **Múltiplos Formatos de Saída (`generate_report.py`):** Exporta os resultados em `.json`, `.csv`, resumo formatado em `.txt` (pronto para envio no WhatsApp) e painel web interativo (`index.html` / `relatorio_id_jovem.html`) com filtro por estado de destino e paginação.
- **Atualização Contínua (CI/CD):** Workflow no GitHub Actions executa a coleta periodicamente, atualiza os arquivos estáticos e realiza o deploy automático no **GitHub Pages** (`[skip ci]`).

---

## Arquitetura do Projeto

```text
Catálogo 27 UFs (geo_catalog.py) + Parâmetros CLI
                      │
                      ▼
        scanner.py (BFF v6 ──► filtro elegibilidade ──► BFF v5)
                      │
                      ├──► Falha parcial? ──► Preserva cache anterior (data/)
                      │
                      ▼
        update_all.py + generate_report.py
                      │
        ┌─────────────┼─────────────┬──────────────────────┐
        ▼             ▼             ▼                      ▼
   output/*.json  output/*.csv  resumo.txt     index.html / relatorio_id_jovem.html
                                                           │
                                                           ▼
                                             GitHub Actions ──► GitHub Pages
```

### Estrutura de arquivos

- `scanner.py`: Motor principal de coleta concorrente (`--workers`), assinatura `st-cb-px`, filtragem de categoria Convencional e extração de cotas 100% / 50%.
- `geo_catalog.py`: Catálogo de slugs das 27 UFs e validação segura de parâmetros.
- `update_all.py`: Orquestrador de atualização em lote com fallback para dados em cache em caso de falha na API.
- `generate_report.py`: Gerador do relatório HTML interativo (com filtro para todos os estados de destino e controle de itens por página).
- `server.py`: Servidor híbrido local para consulta e serving dos relatórios e endpoints.
- `tests/`: Suíte de testes automatizados cobrindo regras de filtragem, catálogo geográfico, resiliência de cache e geração de UI.
- `.github/workflows/`: Pipeline de automação agendada e deploy contínuo no GitHub Pages.

---

## Como rodar localmente

### Pré-requisitos
- Python 3.10+

### 1. Clonar o repositório
```bash
git clone https://github.com/naur-Io/buscraping.git
cd buscraping
```

### 2. Executar uma busca pontual (`scanner.py`)
```bash
python3 scanner.py \
  --origin recife-pe-todos \
  --destination salvador-ba \
  --start-date 2026-12-01 \
  --days 60 \
  --workers 3
```

### Argumentos disponíveis

| Argumento | Descrição | Exemplo / Padrão |
| :--- | :--- | :--- |
| `--origin` | Slug da cidade de origem na ClickBus | `recife-pe-todos` *(padrão)* |
| `--destination` | Slug da cidade de destino | `salvador-ba`, `fortaleza-ce`, `natal-rn`, `sao-paulo-sp-todos` |
| `--start-date` | Data inicial da varredura (`YYYY-MM-DD`) | `2026-12-01` |
| `--days` | Janela de dias consecutivos a escanear | `60` |
| `--company` | *(Opcional)* Filtra por viação específica | `Catedral`, `Guanabara` |
| `--output-dir` | Diretório de saída para `.json`, `.csv` e `.txt` | `output/` |

### 3. Atualizar todas as rotas e gerar o painel HTML
```bash
python3 update_all.py
python3 generate_report.py
```

Para servir localmente via servidor híbrido:
```bash
python3 server.py
```

### 4. Rodar os testes
```bash
pytest -q
```

---

## Decisões Técnicas e Trade-offs

- **Chamadas diretas à API vs. Automação de Navegador:** Usar `requests`/HTTP puro com assinatura `SHA-256` evita o custo de CPU/RAM do Chromium, permitindo varrer dezenas de dias e destinos em poucos segundos dentro da cota gratuita do GitHub Actions.
- **Snapshots Estáticos Versionados + GitHub Pages:** Em vez de manter um banco de dados e backend hospedados 24/7, o próprio repositório armazena os snapshots mais recentes em `data/` e `output/` e publica o HTML gerado no GitHub Pages — custo de infraestrutura **R$ 0**.
- **Preservação de Cache em Falhas (`update_all.py`):** APIs públicas de transporte sofrem oscilações e *rate limits*. Se uma janela de datas falhar durante a execução agendada, o pipeline mantém os registros válidos da coleta anterior para evitar que o painel fique vazio.
- **Filtro Estrito de Elegibilidade:** Prioriza precisão sobre volume: apenas ônibus **Convencionais** com flag explícita de checkout de gratuidade entram no relatório final, evitando deslocamentos desnecessários à rodoviária.

---

## Limitações Conhecidas

- **Dependência de contrato não oficial (BFF):** Mudanças na estrutura dos endpoints `v5`/`v6` ou no algoritmo do cabeçalho `st-cb-px` da ClickBus podem exigir atualização no `scanner.py`.
- **Cobertura de viações:** Apenas empresas integradas à ClickBus com emissão digital de ID Jovem habilitada são listadas; viações que exigem emissão exclusivamente presencial no guichê não aparecem na API.
- **Disponibilidade dinâmica:** As cotas legais do ID Jovem (2 vagas gratuitas + 2 vagas com 50% de desconto por veículo convencional) mudam em tempo real conforme outros passageiros emitem bilhetes entre uma execução do workflow e outra.
- **Uso informativo:** Este projeto é uma ferramenta independente de consulta e transparência de dados públicos/tarifários, sem vínculo oficial com a ClickBus, ANTT ou Governo Federal.

---

## Licença

Distribuído sob a licença **MIT**. Veja o arquivo `LICENSE` para mais detalhes.
