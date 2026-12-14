#!/usr/bin/env python3
"""Extract a conservative semiconductor basket from an original BACI HS17 archive.

Usage: python extract_baci_semiconductor.py BACI_HS17_V202601.zip output_dir
       python extract_baci_semiconductor.py --self-test
Values in BACI are thousands of USD. No imputation of absent bilateral flows.
Run on the original archive, not on the website's restricted trade table.
"""
import argparse
import csv
import io
import re
import zipfile
from collections import defaultdict
from pathlib import Path

def product_group(code):
    code = str(code).zfill(6)
    if code.startswith("8542"):
        return "integrated_circuits"
    if code.startswith("8541") and code != "854140":
        return "semiconductor_devices"
    if code in {"848610", "848620", "848640"}:
        return "manufacturing_equipment"
    if code == "381800":
        return "doped_materials"
    if code == "848690":
        return "mixed_equipment_parts_sensitivity"
    return None

def aggregate(rows, year):
    bilateral = defaultdict(float)
    codes = set()
    n = 0
    for row in rows:
        if int(row["t"]) != year:
            raise ValueError("Unexpected year")
        g = product_group(row["k"])
        if g is None:
            continue
        value = float(row["v"]) * 1000
        if not (0 <= value < float("inf")):
            raise ValueError("Invalid trade value")
        i, j = int(row["i"]), int(row["j"])
        if i == j:
            continue
        codes.add((str(row["k"]).zfill(6), g))
        bilateral[(year, i, j, g)] += value
        n += 1
    # World denominators before restricting the population. Keep country codes as supplied.
    imports = defaultdict(float)
    for (t, i, j, g), value in bilateral.items():
        imports[(t, j, g)] += value
    summary = []
    for (t, j, g), total in sorted(imports.items()):
        flows = [(i, v) for (tt, i, jj, gg), v in bilateral.items()
                 if (tt, jj, gg) == (t, j, g) and v > 0]
        top = max((v for i, v in flows), default=0)
        leaders = sorted(i for i, v in flows if v == top)
        summary.append((t, j, g, total,
                        sum((v / total) ** 2 for i, v in flows) if total else "",
                        ";".join(map(str, leaders)) if top else "",
                        top / total if total else "", len(flows)))
    return bilateral, summary, codes, n

def write_rows(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)

def run(archive, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        members = {}
        for name in z.namelist():
            m = re.search(r"BACI_HS17_Y(20\d{2})_V202601\.csv$", name)
            if m:
                year = int(m.group(1))
                if year in members:
                    raise ValueError("Duplicate annual file")
                members[year] = name
        if set(members) != set(range(2017, 2025)):
            raise ValueError("Expected full 2017-2024 archive, found " + str(sorted(members)))
        manifest = []
        for year, name in sorted(members.items()):
            with z.open(name) as f:
                reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))
                if not {"t", "i", "j", "k", "v"} <= set(reader.fieldnames or []):
                    raise ValueError("Unexpected source schema")
                b, s, codes, n = aggregate(reader, year)
            write_rows(dest / f"bilateral_{year}.csv",
                       ["year", "exporter_code", "importer_code", "product_group", "value_usd"],
                       ((*key, val) for key, val in sorted(b.items())))
            write_rows(dest / f"importer_{year}.csv",
                       ["year", "importer_code", "product_group", "world_import_value_usd",
                        "supplier_hhi", "top_supplier_codes", "top_supplier_share", "positive_supplier_count"], s)
            write_rows(dest / f"product_codes_{year}.csv", ["hs6", "product_group"], sorted(codes))
            manifest.append((year, name, n, len(b), len(s), z.getinfo(name).CRC))
        write_rows(dest / "extraction_manifest.csv",
                   ["year", "archive_member", "source_basket_rows", "bilateral_group_rows",
                    "importer_group_rows", "archive_member_crc32"], manifest)

def self_test():
    data = [{"t": "2020", "i": "1", "j": "3", "k": "854231", "v": "7"},
            {"t": "2020", "i": "2", "j": "3", "k": "854231", "v": "3"},
            {"t": "2020", "i": "1", "j": "3", "k": "854140", "v": "999"},
            {"t": "2020", "i": "1", "j": "3", "k": "848690", "v": "2"}]
    b, s, codes, n = aggregate(data, 2020)
    assert n == 3 and b[(2020, 1, 3, "integrated_circuits")] == 7000
    x = next(r for r in s if r[2] == "integrated_circuits")
    assert x[3] == 10000 and abs(x[4] - .58) < 1e-12 and x[5] == "1" and x[6] == .7
    assert product_group("848630") is None and product_group("848690") == "mixed_equipment_parts_sensitivity"
    print("Synthetic extraction self-test passed")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", nargs="?")
    p.add_argument("output_dir", nargs="?")
    p.add_argument("--self-test", action="store_true")
    a = p.parse_args()
    if a.self_test:
        self_test()
    elif a.archive and a.output_dir:
        run(a.archive, a.output_dir)
    else:
        p.error("Provide archive and output_dir, or --self-test")
