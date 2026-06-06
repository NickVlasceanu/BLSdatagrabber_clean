"""
BLS data merger
=================
Stages the three source xlsx files into processed/source/, then produces:
  - processed/merged_full.xlsx       — career key joined with every BLS column
  - processed/merged_slim.xlsx       — 6-column BLS view (pay/outlook/education)
  - processed/merged_slim_clean.xlsx — same as slim, with unmatched career-key rows dropped
  - processed/merge_exceptions.xlsx  — unmatched SOC rows in either direction

Run after main.py has populated bls_data/:
  python analysis.py
"""

import glob
import os
import shutil

import pandas as pd

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
BLS_DATA = os.path.join(PROJECT_ROOT, "bls_data")
PROCESSED = os.path.join(PROJECT_ROOT, "processed")
SOURCE = os.path.join(PROCESSED, "source")


def normalize_soc(code) -> str | None:
    """Strip .00 suffix and whitespace so career-key and BLS SOCs match."""
    if pd.isna(code):
        return None
    return str(code).strip().split(".")[0]


def find_col(df: pd.DataFrame, substring: str) -> str:
    """Return the column name in df whose label contains substring.
    Raises if zero or more than one match — keeps merges from silently picking
    the wrong column when BLS tweaks a header."""
    matches = [c for c in df.columns if substring in str(c)]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one column containing {substring!r}, got {matches}")
    return matches[0]


def stage_source_files() -> None:
    os.makedirs(SOURCE, exist_ok=True)

    emp_src = sorted(glob.glob(os.path.join(BLS_DATA, "emp_projections_*.xlsx")))
    if not emp_src:
        raise FileNotFoundError("No emp_projections_*.xlsx in bls_data/. Run main.py first.")
    shutil.copy2(emp_src[-1], os.path.join(SOURCE, "emp_projections.xlsx"))

    oes_src = sorted(glob.glob(
        os.path.join(BLS_DATA, "oes_national_*", "**", "national_M*_dl.xlsx"),
        recursive=True,
    ))
    if not oes_src:
        raise FileNotFoundError("No national_M*_dl.xlsx under bls_data/oes_national_*/. Run main.py first.")
    shutil.copy2(oes_src[-1], os.path.join(SOURCE, "oes_national.xlsx"))

    ck_src = sorted(glob.glob(os.path.join(PROJECT_ROOT, "US-Base-Occupations-*.xlsx")))
    if not ck_src:
        raise FileNotFoundError("No US-Base-Occupations-*.xlsx in project root.")
    shutil.copy2(ck_src[-1], os.path.join(SOURCE, "us_base_occupations.xlsx"))


def load_career_key() -> pd.DataFrame:
    df = pd.read_excel(os.path.join(SOURCE, "us_base_occupations.xlsx"), sheet_name="Careers")
    df["soc_key"] = df["soc"].apply(normalize_soc)
    return df


def load_emp_projections() -> pd.DataFrame:
    df = pd.read_excel(
        os.path.join(SOURCE, "emp_projections.xlsx"),
        sheet_name="Table 1.2",
        header=1,
    )
    soc_col = find_col(df, "National Employment Matrix code")
    df["soc_key"] = df[soc_col].apply(normalize_soc)
    return df


def load_oes() -> pd.DataFrame:
    df = pd.read_excel(os.path.join(SOURCE, "oes_national.xlsx"))
    df = df[(df["O_GROUP"] == "detailed") & (df["I_GROUP"] == "cross-industry")].copy()
    df["soc_key"] = df["OCC_CODE"].apply(normalize_soc)
    return df


def merge_full(career_key: pd.DataFrame, emp: pd.DataFrame, oes: pd.DataFrame) -> pd.DataFrame:
    return (
        career_key
        .merge(emp, on="soc_key", how="left", suffixes=("", "_emp"))
        .merge(oes, on="soc_key", how="left", suffixes=("", "_oes"))
    )


def build_slim(merged: pd.DataFrame, emp: pd.DataFrame) -> pd.DataFrame:
    outlook_col = find_col(emp, "Employment change, percent")
    education_col = find_col(emp, "Typical education needed for entry")
    slim = merged[[
        "soc",
        "name",
        "A_MEDIAN",
        "H_MEDIAN",
        outlook_col,
        education_col,
    ]].rename(columns={
        "A_MEDIAN": "median_annual_wage",
        "H_MEDIAN": "median_hourly_wage",
        outlook_col: "job_outlook_pct",
        education_col: "education_required",
    })
    return slim


def build_exceptions(
    career_key: pd.DataFrame,
    emp: pd.DataFrame,
    oes: pd.DataFrame,
    merged: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict] = []

    emp_title_col = find_col(emp, "National Employment Matrix title")

    # 1. Career-key SOCs missing from emp_projections
    missing_emp = merged[merged[emp_title_col].isna()]
    for _, r in missing_emp.iterrows():
        rows.append({
            "soc_key": r["soc_key"],
            "name": r.get("name"),
            "source": "career_key",
            "missing_in": "emp_projections",
        })

    # 2. Career-key SOCs missing from OES
    missing_oes = merged[merged["OCC_TITLE"].isna()]
    for _, r in missing_oes.iterrows():
        rows.append({
            "soc_key": r["soc_key"],
            "name": r.get("name"),
            "source": "career_key",
            "missing_in": "oes_national",
        })

    # 3. BLS detail SOCs not in career key (potential new occupations)
    ck_keys = set(career_key["soc_key"].dropna())

    def is_detail(soc_key) -> bool:
        # Detail SOCs end in non-zero last 3 digits, e.g. 11-1011.
        # Major/minor/broad groups (e.g. 11-0000, 11-1000) end in 000.
        if not soc_key or "-" not in soc_key:
            return False
        suffix = soc_key.split("-", 1)[1]
        return len(suffix) >= 3 and suffix[-3:] != "000"

    for _, r in emp[emp["soc_key"].notna()].iterrows():
        if r["soc_key"] not in ck_keys and is_detail(r["soc_key"]):
            rows.append({
                "soc_key": r["soc_key"],
                "name": r.get(emp_title_col),
                "source": "emp_projections",
                "missing_in": "career_key",
            })

    for _, r in oes[oes["soc_key"].notna()].iterrows():
        if r["soc_key"] not in ck_keys and is_detail(r["soc_key"]):
            rows.append({
                "soc_key": r["soc_key"],
                "name": r.get("OCC_TITLE"),
                "source": "oes_national",
                "missing_in": "career_key",
            })

    return pd.DataFrame(rows, columns=["soc_key", "name", "source", "missing_in"])


def main() -> None:
    print("Staging source files into processed/source/ ...")
    stage_source_files()

    print("Loading career key ...")
    career_key = load_career_key()
    print(f"  {len(career_key)} careers")

    print("Loading emp_projections ...")
    emp = load_emp_projections()
    print(f"  {len(emp)} rows")

    print("Loading OES (filtered to cross-industry detail) ...")
    oes = load_oes()
    print(f"  {len(oes)} rows")

    print("Merging ...")
    merged = merge_full(career_key, emp, oes)

    print("Building slim view ...")
    slim = build_slim(merged, emp)

    print("Building exceptions ...")
    exceptions = build_exceptions(career_key, emp, oes, merged)

    slim_clean = slim.dropna(subset=[
        "median_annual_wage",
        "median_hourly_wage",
        "job_outlook_pct",
        "education_required",
    ])

    print("Writing outputs ...")
    os.makedirs(PROCESSED, exist_ok=True)
    merged.to_excel(os.path.join(PROCESSED, "merged_full.xlsx"), index=False)
    slim.to_excel(os.path.join(PROCESSED, "merged_slim.xlsx"), index=False)
    slim_clean.to_excel(os.path.join(PROCESSED, "merged_slim_clean.xlsx"), index=False)
    exceptions.to_excel(os.path.join(PROCESSED, "merge_exceptions.xlsx"), index=False)

    print()
    print(f"  merged_full:        {len(merged)} rows")
    print(f"  merged_slim:        {len(slim)} rows")
    print(f"  merged_slim_clean:  {len(slim_clean)} rows  (dropped {len(slim) - len(slim_clean)})")
    print(f"  merge_exceptions:   {len(exceptions)} rows")
    print(f"\nDone. Outputs in: {PROCESSED}")


if __name__ == "__main__":
    main()
