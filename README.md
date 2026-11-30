# 🚌 buscraping — Scanner de Passagens ID Jovem (100% e 50%)

Scanner direto nas APIs BFF v6 e v5 da **ClickBus** com assinatura criptográfica SHA-256 (`st-cb-px`), sem precisar abrir navegador lento (Playwright/Selenium).

## Como ele descobre o que o site esconde?
1. **`/web/api/v6/trips`**: Busca todas as viagens da data, mas na ClickBus o filtro `"Passagens com benefícios"` (`isGratuityTrip: true`) mistura ônibus **Leito/Semi-leito** (como Guanabara) e ônibus que não aceitam checkout de ID Jovem online (`hasGratuityCheckout: false`, como Itapemirim).
2. **`/web/api/v5/trips/{tripId}?clientId=2&discount=true`**: O script filtra apenas os ônibus **Convencionais** com checkout habilitado e bate direto nesse endpoint JSON de assentos, lendo:
   - `discounts.youngIdFullPrice.availableSeats` ➔ **Vagas ID Jovem 100% Grátis**
   - `discounts.youngIdPartialPrice.availableSeats` ➔ **Vagas ID Jovem 50% Desconto**

## Como usar

```bash
python3 scanner.py \
  --origin recife-pe-todos \
  --destination salvador-ba \
  --start-date 2026-12-01 \
  --days 60 \
  --workers 3
```

### Argumentos
- `--origin`: Slug da cidade de origem na ClickBus (padrão: `recife-pe-todos`)
- `--destination`: Slug da cidade de destino (ex: `salvador-ba`, `fortaleza-ce`, `natal-rn`, `maceio-al`, `joao-pessoa-pb`, `sao-paulo-sp-todos`)
- `--start-date`: Data inicial no formato `YYYY-MM-DD`
- `--days`: Quantidade de dias para escanear a partir da data inicial
- `--company`: (Opcional) Filtrar por viação (ex: `Catedral`)
- `--output-dir`: Pasta onde são salvos o `.json`, `.csv` e o resumo `.txt` pronto para WhatsApp
