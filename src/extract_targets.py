"""Read each company's target from its published target language (text), and check the result
against the SBTi's own structured fields.

Why: companies state targets in sentences ("... commits to reduce absolute scope 1 and 2 GHG
emissions 42% by 2030 from a 2020 base year ..."). Turning those sentences into numbers is the
step an analyst does by hand; here a rule-based text parser does it, and its accuracy is measured.

Output: outputs/text_extraction_check.csv (per target: parsed vs structured, match flags)
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

YEAR = r"(?:FY\s?)?((?:19|20)\d{2})(?:[/-]\d{2,4})?"
PCT = r"(\d{1,3}(?:[.,]\d+)?)\s?%"
# "... scope 1 and 2 ... 42% by 2030 from a 2020 base year"
P1 = re.compile(rf"{PCT}\s+(?:by|until|before)\s+(?:the\s+end\s+of\s+)?{YEAR}\s+(?:from|to|against|compared to|compared with|relative to|versus|vs\.?)\s+(?:an?\s+|the\s+|its\s+)?{YEAR}", re.I)
# "... 42% from a 2020 base year by 2030"
P2 = re.compile(rf"{PCT}\s+(?:from|against|compared to|relative to)\s+(?:an?\s+|the\s+)?{YEAR}\s+(?:base[- ]year\s+)?(?:levels?\s+)?(?:by|until)\s+{YEAR}", re.I)
SCOPE1 = re.compile(r"scope\s*1|scopes\s*1|scope\s+one", re.I)


def sentences(text):
    return re.split(r"(?<=[.;])\s+", re.sub(r"\s+", " ", str(text)))


def parse(text):
    """Return (pct, base_year, target_year, sentence) for the first scope-1 reduction statement."""
    for s in sentences(text):
        if not SCOPE1.search(s) or "reduc" not in s.lower():
            continue
        m = P1.search(s)
        if m:
            return float(m.group(1).replace(",", ".")), int(m.group(3)), int(m.group(2)), s
        m = P2.search(s)
        if m:
            return float(m.group(1).replace(",", ".")), int(m.group(2)), int(m.group(3)), s
    return None, None, None, None


def main():
    con = sqlite3.connect(ROOT / "data" / "netzero.db")
    t = pd.read_sql("SELECT lei, company_name, scope, target_value, base_year, target_year, full_target_language "
                    "FROM v_scope1_targets", con)
    con.close()
    parsed = t["full_target_language"].map(parse)
    t["parsed_pct"] = parsed.map(lambda x: x[0])
    t["parsed_base_year"] = parsed.map(lambda x: x[1])
    t["parsed_target_year"] = parsed.map(lambda x: x[2])
    t["parsed_sentence"] = parsed.map(lambda x: x[3])
    t["sbti_pct"] = pd.to_numeric(t["target_value"].astype(str).str.rstrip("%"), errors="coerce")
    t["found"] = t["parsed_pct"].notna()
    t["pct_match"] = t["found"] & ((t["parsed_pct"] - t["sbti_pct"]).abs() < 0.05)
    t["base_match"] = t["found"] & (t["parsed_base_year"] == t["base_year"])
    t["year_match"] = t["found"] & (t["parsed_target_year"] == t["target_year"])
    t["all_match"] = t["pct_match"] & t["base_match"] & t["year_match"]
    t.drop(columns=["full_target_language"]).to_csv(OUT / "text_extraction_check.csv", index=False)
    n = len(t)
    print(f"Targets: {n}; parsed from text: {t.found.mean():.1%}")
    found = t[t.found]
    print(f"Of those parsed: % matches {found.pct_match.mean():.1%}, base year {found.base_match.mean():.1%}, "
          f"target year {found.year_match.mean():.1%}, all three {found.all_match.mean():.1%}")
    return t


if __name__ == "__main__":
    main()
