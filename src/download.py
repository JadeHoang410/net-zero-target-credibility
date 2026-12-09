"""Download the public inputs into data/raw/ (about 600 MB, mostly the GLEIF files).

- SBTi Target Dashboard, by-target file
- EU Union Registry (European Commission): verified emissions 2008-2025 and the operator list
- GLEIF golden copy: relationship records (parents) and entity records (registration numbers)
"""
import json
import urllib.request
import zipfile
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (research download)"}
EC = "https://climate.ec.europa.eu/document/download"
FILES = {
    "targets.xlsx": "https://files.sciencebasedtargets.org/production/files/targets-excel.xlsx",
    "verified_emissions_2025.xlsx": f"{EC}/53018483-62b3-499e-9ab9-b4a831cc44f4_en?filename=verified_emissions_2025_en.xlsx",
    "operators.xlsx": f"{EC}/ab2c1214-decb-40bc-bb0d-d37f080bdebd_en?filename=policy_ets_registry_operators_ets_en.xlsx",
}


def fetch(url, dest):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=900) as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)


def main():
    for name, url in FILES.items():
        fetch(url, RAW / name)
        print("saved", name)
    latest = json.loads(urllib.request.urlopen(
        "https://goldencopy.gleif.org/api/v2/golden-copies/publishes/latest", timeout=60).read())["data"]
    fetch(latest["rr"]["full_file"]["csv"]["url"], RAW / "gleif_rr.csv.zip")
    zipfile.ZipFile(RAW / "gleif_rr.csv.zip").extractall(RAW)
    fetch(latest["lei2"]["full_file"]["csv"]["url"], RAW / "gleif_lei2.csv.zip")
    print("saved GLEIF files")


if __name__ == "__main__":
    main()
