# Fundacja Automatyzacja

Serwer FastAPI, który po uruchomieniu cyklicznie pobiera aktualności prawne
z publicznych źródeł rządowych (Sejm, ELI, RCL, Senat, EUR-Lex, gov.pl itd.),
filtruje je po słowach kluczowych z `keywords.json` i wysyła HTML maila
z nowościami przez SMTP Brevo. Serwer nie wystawia endpointów API — jedyny
adres to `/` (status/healthcheck).

## Uruchomienie przez Docker (zalecane)

Wymaga Dockera z Compose v2 i pliku `.env` z kluczem SMTP:

```bash
cp .env.example .env   # uzupełnij BREVO_SMTP_KEY (i ewentualnie EMAIL_RECIPIENT)
docker compose up --build
```

Wszystkie zależności (Python 3.15, FastAPI, uvicorn, requests,
BeautifulSoup) instalują się automatycznie podczas budowania obrazu.

Zatrzymanie: `docker compose down`

## Uruchomienie lokalne (bez Dockera)

Wymaga Pythona >= 3.15 i [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
cp .env.example .env   # uzupełnij BREVO_SMTP_KEY
uv sync                  # instaluje zależności z uv.lock
uv run uvicorn fundacjaautomatyzacja.main:app --host 0.0.0.0 --port 8000
```

## Jak działają maile

- Pierwszy mail jest wysyłany zaraz po starcie serwera, kolejne co
  `EMAIL_INTERVAL_HOURS` godzin (domyślnie 24; ustaw np. `12`, żeby
  dostawać digest dwa razy dziennie).
- Mail zawiera tylko nowe pozycje z ostatnich `DIGEST_DAYS` dni
  (domyślnie 7), które przejdą filtr słów kluczowych
  (`DIGEST_MIN_SCORE`, domyślnie 4). Pozycje są oznaczane jako widziane
  w `seen_state.json` dopiero po udanej wysyłce — gdy nie ma nic nowego,
  mail nie jest wysyłany.
- Bez `BREVO_SMTP_KEY` serwer działa dalej, a błędy wysyłki lądują w logach.

Wszystkie parametry ustawisz w `.env` (przykład: `.env.example`):
`BREVO_SMTP_KEY`, `EMAIL_RECIPIENT`, `EMAIL_INTERVAL_HOURS`,
`DIGEST_DAYS`, `DIGEST_MIN_SCORE`.

## Dane

Domyślnie aplikacja czyta i zapisuje pliki w katalogu
`src/fundacjaautomatyzacja/data/` (`keywords.json`, `zdrowie_state.json`,
`seen_state.json`). W Dockerze `FUNDACJA_DATA_DIR=/app/data`, czyli wolumen
`fundacja-data` — pliki stanu przetrwają przebudowę kontenera, a przy
pierwszym uruchomieniu Docker kopiuje do wolumenu dane z obrazu
(m.in. `keywords.json`).
