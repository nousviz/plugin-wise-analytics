# Offline test harnesses

None of these need a Wise account, a NousViz runtime, or credentials.

| File | Covers | Needs |
|---|---|---|
| `test_parsers.py` | amount display-string parsing across locales, HTML stripping, timestamp handling, search-text builders | nothing |
| `test_client.py` | auth header, URL versioning, 401/403/SCA-403 classification, 429 backoff with `Retry-After`, cursor pagination + loop guard, read-only surface | `requests` |
| `test_search_sql.py` | the full search query against real Postgres — coverage across record types, phrase/exclusion operators, partial words, date and amount ranges, filters, literal wildcards, injection-shaped and malformed input, pagination, relevance ordering | `psycopg2`, Docker |
| `test_privacy.py` | privacy mode's alias and row maskers — stable, salted, unique row keys, nothing real left in a masked row | nothing |
| `test_semantics.py` | the semantic layer stays complete — every column the migrations create is described, every declared table has a `datasets:` entry, insight cards never read a name and are quiet on an empty install — and each insight's SQL run as written on Postgres | `pyyaml`; Postgres for the SQL part (uses `wisehome`, skipped if absent) |
| `test_home_sql.py` | the Home-tab queries against real Postgres — a payment and its fee line as one row, a conversion as one row, totals against a direct sum, every filter, search (name, reference, note, amount, literal wildcards, injection-shaped input), paging, the 30-day summary, monthly flow, recipients, balances and the running-balance trend; then all of it again with privacy mode on (nothing real in any row, the SQL alias equal to the Python one, the five dashboard panels' SQL run as written, on and off) | `psycopg2`, Docker |
| `test_export.py` | the CSV exports against real Postgres — the transaction file holds exactly the rows the list counts for every filter and its net column adds up to the list's net; a payment and its fee are one row; a conversion is one row there and two in the balance-line file, where each currency's amounts add up to its statement lines; with privacy mode on neither file holds a real name, reference, note or description and amounts are unchanged; a cell starting with `=` `+` `-` `@` is neutralised; the row cap; an empty install | `psycopg2` + the `wisehome` database |

## Running them

```bash
python3 -m venv .venv-test
.venv-test/bin/pip install requests psycopg2-binary pyyaml

.venv-test/bin/python tests/test_parsers.py
.venv-test/bin/python tests/test_privacy.py
.venv-test/bin/python tests/test_client.py

# test_search_sql.py needs a throwaway Postgres on :55433
docker run -d --name wise_selftest -e POSTGRES_PASSWORD=test \
  -e POSTGRES_DB=wisetest -p 55433:5432 postgres:16
docker exec -i wise_selftest psql -U postgres -d wisetest \
  -v ON_ERROR_STOP=1 < storage/migrations/001_wise_schema.sql
docker exec -i wise_selftest psql -U postgres -d wisetest \
  -v ON_ERROR_STOP=1 < storage/migrations/002_wise_search.sql
docker exec -i wise_selftest psql -U postgres -d wisetest < tests/seed.sql

.venv-test/bin/python tests/test_search_sql.py

# test_home_sql.py needs its own database (it adds statement lines)
docker exec wise_selftest createdb -U postgres wisehome
for f in storage/migrations/001_wise_schema.sql storage/migrations/002_wise_search.sql \
         tests/seed.sql tests/seed_home.sql; do
  docker exec -i wise_selftest psql -U postgres -d wisehome -v ON_ERROR_STOP=1 < "$f"
done
.venv-test/bin/python tests/test_home_sql.py
.venv-test/bin/python tests/test_semantics.py   # same database; changes nothing in it
.venv-test/bin/python tests/test_export.py      # same database; changes nothing in it

docker rm -f wise_selftest
```

Applying the migrations to a real Postgres is itself a test: it is what proves
the generated `search_tsv` columns are legal (`to_tsvector(regconfig, text)` is
IMMUTABLE; the single-argument form is not and would be rejected).
