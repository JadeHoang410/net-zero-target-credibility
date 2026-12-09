"""Extract a small index from the GLEIF entity file: LEI, legal name, country and company
registration number, for European entities only (data/raw/gleif_registry_index.csv).

The EU operator list gives each plant owner's company registration number but often no LEI.
Matching on country plus registration number recovers the LEI for many more plants.
"""
import zipfile
from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
EUROPE = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK GB CH XI".split())
COLS = ["LEI", "Entity.LegalName", "Entity.LegalAddress.Country",
        "Entity.RegistrationAuthority.RegistrationAuthorityEntityID", "Registration.RegistrationStatus"]

z = zipfile.ZipFile(next(RAW.glob("gleif_lei2.csv.zip")))
parts = []
with z.open(z.namelist()[0]) as f:
    for chunk in pd.read_csv(f, usecols=COLS, dtype=str, chunksize=400_000):
        parts.append(chunk[chunk["Entity.LegalAddress.Country"].isin(EUROPE)])
idx = pd.concat(parts)
idx.columns = ["lei", "legal_name", "country", "registration_id", "lei_status"]
idx.to_csv(RAW / "gleif_registry_index.csv", index=False)
print(len(idx), "European LEI records")
