"""Load SBTi targets, EU ETS verified emissions and ownership links into SQLite (data/netzero.db).

Sources (all public; see src/download.py):
- SBTi Target Dashboard, by-target file (targets-excel.xlsx)
- EU Union Registry: verified emissions per installation 2008-2025 (verified_emissions_2025.xlsx)
  and the list of operators with account-holder LEIs (operators.xlsx)
- GLEIF golden copy, relationship records: which legal entity is ultimately consolidated by which parent

Tables: targets, emissions (installation x year), installations (installation -> LEI), parents (LEI -> ultimate parent LEI)
Views: sql/views.sql
"""
import difflib
import glob
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "netzero.db"


def clean_lei(x):
    s = str(x).replace("-", "").replace(" ", "").strip().upper()
    return s if len(s) == 20 and s.isalnum() else None


def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper()) if pd.notna(s) else ""


def _digits(s):
    return re.sub(r"\D", "", str(s)) if pd.notna(s) else ""


def add_lei_from_registration(inst):
    """Fill missing LEIs by matching country + company registration number to GLEIF.

    Exact matches on the cleaned number are accepted. Matches on digits only are accepted when
    the names are similar (ratio >= 0.5) or the GLEIF name is in a non-Latin script.
    """
    idx = pd.read_csv(RAW / "gleif_registry_index.csv", dtype=str)
    idx["k"] = idx["country"] + "|" + idx["registration_id"].map(_norm)
    idx["d"] = idx["country"] + "|" + idx["registration_id"].map(_digits)
    exact = idx[idx["registration_id"].notna()].drop_duplicates("k").set_index("k")
    dig = idx[idx["d"].str.len() > 9].drop_duplicates("d", keep=False).set_index("d")
    country = inst["registry"].str.upper().replace({"UK": "GB", "EL": "GR"})
    for i, r in inst[inst["lei"].isna()].iterrows():
        k = country[i] + "|" + _norm(r["registration_nr"])
        d = country[i] + "|" + _digits(r["registration_nr"])
        if _norm(r["registration_nr"]) and k in exact.index:
            inst.at[i, "lei"], inst.at[i, "lei_source"] = exact.at[k, "lei"], "registration number (exact)"
        elif len(_digits(r["registration_nr"])) >= 6 and d in dig.index:
            name = str(dig.at[d, "legal_name"])
            similar = difflib.SequenceMatcher(None, str(r["account_holder"]).lower(), name.lower()).ratio() >= 0.5
            if similar or not name.isascii():
                inst.at[i, "lei"], inst.at[i, "lei_source"] = dig.at[d, "lei"], "registration number (digits)"
    return inst


def main():
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)

    t = pd.read_excel(RAW / "targets.xlsx")
    t["lei"] = t["lei"].map(clean_lei)
    t.to_sql("targets", con, index=False)

    v = pd.read_excel(RAW / "verified_emissions_2025.xlsx", sheet_name="data", header=2)
    years = [c for c in v.columns if str(c).startswith("VERIFIED_EMISSIONS_")]
    long = v.melt(id_vars=["REGISTRY_CODE", "INSTALLATION_IDENTIFIER", "INSTALLATION_NAME", "MAIN_ACTIVITY_TYPE_CODE"],
                  value_vars=years, var_name="year", value_name="emissions")
    long["year"] = long["year"].str[-4:].astype(int)
    long["emissions"] = pd.to_numeric(long["emissions"], errors="coerce")   # "Excluded", "n/a" -> missing
    long = long.dropna(subset=["emissions"])
    long.columns = ["registry", "installation_id", "installation_name", "activity_code", "year", "emissions_t"]
    long["installation_id"] = long["installation_id"].astype(str)
    long.to_sql("emissions", con, index=False)

    o = pd.read_excel(RAW / "operators.xlsx")
    inst = pd.DataFrame({
        "registry": o["MS Registry"].astype(str),
        "installation_id": o["Installation ID"].astype(str),
        "account_holder": o["Account Holder Name"],
        "registration_nr": o["Company Registration Nr of Account Holder"],
        "lei": o["LEI"].map(clean_lei),
        "activity_type": o["Activity Type"],
    }).drop_duplicates(["registry", "installation_id"])
    inst["lei_source"] = inst["lei"].map(lambda x: "registry LEI" if x else None)
    inst = add_lei_from_registration(inst)
    inst.to_sql("installations", con, index=False)

    rr_file = glob.glob(str(RAW / "*gleif-goldencopy-rr-golden-copy.csv"))[0]
    cols = ["Relationship.StartNode.NodeID", "Relationship.EndNode.NodeID",
            "Relationship.RelationshipType", "Relationship.RelationshipStatus"]
    rr = pd.read_csv(rr_file, usecols=cols, dtype=str)
    rr = rr[(rr["Relationship.RelationshipType"] == "IS_ULTIMATELY_CONSOLIDATED_BY")
            & (rr["Relationship.RelationshipStatus"] == "ACTIVE")]
    parents = pd.DataFrame({"lei": rr["Relationship.StartNode.NodeID"],
                            "ultimate_parent_lei": rr["Relationship.EndNode.NodeID"]}).drop_duplicates("lei")
    parents.to_sql("parents", con, index=False)

    con.executescript((ROOT / "sql" / "views.sql").read_text())
    con.commit()
    for q in ("SELECT COUNT(*) FROM targets", "SELECT COUNT(DISTINCT registry||installation_id) FROM emissions",
              "SELECT COUNT(*) FROM installations WHERE lei IS NOT NULL", "SELECT COUNT(*) FROM parents"):
        print(q, "->", con.execute(q).fetchone()[0])
    con.close()


if __name__ == "__main__":
    main()
