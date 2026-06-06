# BLS data grabber

Pulls median pay, job outlook, and education-required data from BLS, then merges it against the career-key occupation list. Two scripts run in sequence: `main.py` downloads, `analysis.py` merges.

## Primary output

**`processed/merged_slim_clean.xlsx` is the file to upload to the career key website.** It holds the cleaned BLS data (one row per matched career, six columns) with every unmatched or incomplete row already dropped. Use this one unless you have a specific reason to dig into the others.

## What it produces

Everything lands in `processed/`:

- `merged_slim_clean.xlsx` — the upload file. Slim view with rows missing wage, outlook, or education dropped.
- `merged_slim.xlsx` — same six columns, but keeps unmatched rows (blanks left in). Use to see what got dropped.
- `merged_full.xlsx` — career key joined to every BLS column from both sources. Use for debugging a specific field.
- `merge_exceptions.xlsx` — SOC codes that didn't match in one direction or the other. Check this after each run.

The six columns in the slim files: `soc`, `name`, `median_annual_wage`, `median_hourly_wage`, `job_outlook_pct`, `education_required`.

## Setup

```
pip install -r requirements.txt
pip install curl_cffi
```

`requirements.txt` lists `requests` and `beautifulsoup4`, but `utils.py` imports from `curl_cffi`, so install that too. (It impersonates Chrome to get past BLS bot filtering.)

## Running it

```
python main.py        # download / refresh source data
python analysis.py    # merge and write outputs
```

`main.py` must run first. `analysis.py` reads what `main.py` puts in `bls_data/`.

You also need the career-key file in the project root, named `US-Base-Occupations-*.xlsx`, with a sheet called `Careers` containing `soc` and `name` columns. `analysis.py` picks up the latest one matching that glob.

## Data sources

Two BLS pages, two different update cadences:

| Source | Page | Cadence | Version key |
|---|---|---|---|
| Employment Projections (Table 1.2) | bls.gov/emp/tables/occupational-projections-and-characteristics.htm | every 2 years | `Last-Modified` header |
| OES National | bls.gov/oes/tables.htm | annually each May | zip filename (`oesm{YY}nat.zip`) |

Employment Projections supplies job outlook and education. OES supplies the wage figures. The filename for Employment Projections never changes between releases, so the script keys off the HTTP `Last-Modified` header instead.

## How update detection works

`main.py` checks each page, compares against `bls_data/state.json`, and only downloads when the version key changed. Running it when nothing has changed is harmless (it skips both downloads), so there's no risk in running it more than needed.

OES is the source that drives most updates, and it releases each year in early June. Rather than scheduling this, plan to run it manually in mid-June, after the new OES data is up. A reminder on someone's calendar for around June 15 is enough. Run `main.py`, check the output to confirm it pulled the new OES file, then run `analysis.py`.

Employment Projections only refreshes every two years, so most June runs will update OES alone. That's expected.

To force a full re-download, delete `bls_data/state.json`.

## The merge

SOC codes are the join key. `normalize_soc` strips the `.00` suffix and whitespace so the career-key code matches the BLS code (e.g. `11-1011.00` becomes `11-1011`).

`analysis.py` first copies the three source files into `processed/source/` under stable names, then loads each:

- Career key: `Careers` sheet.
- Employment Projections: `Table 1.2` sheet, header on row 2.
- OES: filtered to `O_GROUP == "detailed"` and `I_GROUP == "cross-industry"` so each SOC appears once.

The merge is a left join from the career key outward, so the row count of `merged_full` matches the career key. `merged_slim_clean` then drops any row still missing one of the four data fields.

## Reading merge_exceptions.xlsx

Four columns: `soc_key`, `name`, `source`, `missing_in`. Three things show up here:

- Career-key SOCs missing from Employment Projections (`missing_in = emp_projections`).
- Career-key SOCs missing from OES (`missing_in = oes_national`).
- BLS detail SOCs absent from the career key (`missing_in = career_key`) (these are candidate new occupations worth adding).

A detail SOC is one whose last three digits aren't `000`. Major, minor, and broad groups (`11-0000`, `11-1000`) are filtered out so the exceptions list only flags real occupations.

Review this file each run. A SOC that newly appears as missing usually means BLS renamed or retired a code, or added one the career key hasn't caught up to.

## Column lookups

`find_col` matches BLS columns by substring and raises if it finds zero or more than one match. If BLS renames a header and the script dies with `Expected exactly one column containing ...`, that's the cause. Update the substring in the relevant `find_col` call.

## File layout

```
main.py              download / refresh
analysis.py          merge / output
utils.py             http, zip, state helpers
US-Base-Occupations-*.xlsx   career key (you provide)
bls_data/
  state.json         version tracking
  emp_projections_*.xlsx
  oes_national_may{year}/    extracted OES
processed/
  source/            staged copies of the 3 inputs
  merged_slim_clean.xlsx     <- upload this
  merged_slim.xlsx
  merged_full.xlsx
  merge_exceptions.xlsx
```

`cache.json` is currently unused.
