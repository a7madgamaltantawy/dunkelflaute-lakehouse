# Getting started

From zero to a running pipeline. Expect about two hours plus download time.

## 1 · Accounts and keys

| Service | What to do | Where the key goes |
| --- | --- | --- |
| ENTSO-E Transparency Platform | Register, email `transparency@entsoe.eu` with subject "RESTful API access", then My Account → Web API Access → Generate Token | `.env` as `ENTSOE_TOKEN=` |
| Copernicus Climate Data Store | Register, open the PECD dataset page and accept the licence once | `~/.cdsapirc` |
| Databricks Free Edition | Sign up, note the workspace URL | `databricks auth login` |

Never commit `.env`; it is listed in `.gitignore`.

## 2 · Local setup

```bash
git clone https://github.com/<you>/dunkelflaute-lakehouse.git
cd dunkelflaute-lakehouse
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then paste your ENTSO-E token
pytest -q                     # 14 tests should pass
```

## 3 · Test the ENTSO-E token

```bash
python fetch/entsoe_fetch.py --start 2025-01-01 --end 2025-01-02 --datasets price
grep -L "price.amount" data/landing/entsoe/price/*.xml   # prints nothing = all good
```

## 4 · Full download

```bash
python fetch/entsoe_fetch.py --start 2015-01-01   # ~480 yearly requests; re-run to retry failures
python fetch/pecd_fetch.py                         # after editing BASE_REQUEST
python fetch/upload_to_volume.py
```

## 5 · Databricks

1. Add the repo as a Git folder in the workspace, run `notebooks/00_setup.py` once.
2. If `CREATE CATALOG` is not allowed, use the `workspace` catalog: set the widget and the `catalog`
   variable in `databricks.yml`.
3. Run the first cell of `01_bronze` to inspect a PECD file; adjust `config/zones.yml` if headers differ.
4. Deploy and run:
   ```bash
   databricks bundle deploy
   databricks bundle run dunkelflaute_pipeline
   ```

## 6 · Dashboard and daily refresh

- Build the dashboard: [dashboard.md](dashboard.md).
- Add repo secrets `ENTSOE_TOKEN`, `DATABRICKS_HOST`, `DATABRICKS_TOKEN` to enable the daily fetch workflow.
