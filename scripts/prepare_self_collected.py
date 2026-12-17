"""Build reproducible site ZIPs from the local raw_data.zip using Python 3.9+.

Run python3 scripts/prepare_self_collected.py /path/to/raw_data.zip
Use --output for a fresh destination. No downloads or source modifications.
"""
import argparse
import csv
import hashlib
import json
import re
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PRIMARY = re.compile(r"raw_data/([^/]+)/WifiData/FingerprintData/([^/]+)/fingerprint\.txt")
BUILDINGS = dict(AH="Alexandra_House", AT="LandMark_Atrium", CH="Chater_House",
                 ES12="Exchange_Square_12", ES3="Exchange_Square_3", JH="Jardine_House",
                 PB="Prince_Building", TF="The_Forum")
ALIASES = {
    "HKUST": ("hkust", "ust_", "fyp_2019_g76"),
    "HKCH": ("hkch", "childrenhospital"),
    "K11MUSEA": ("k11musea", "musea_"),
    "K11": ("k11_",),
    "SciencePark": ("stp_", "sciencepark-"),
    "Alexandra_House": ("alexandra",),
    **{name: (name.lower(),) for name in ("MOKO", "YOHO", "COD", "TSWH")},
}


def location(source, floor):
    for part in (source, floor):
        if not re.fullmatch(r"[\w.-]+", part) or part in (".", ".."):
            raise ValueError(part)
    if source == "HKLand":
        building, floor = floor.split("_", 1)
        return BUILDINGS[building], floor
    for site, prefixes in ALIASES.items():
        if source.lower().startswith(prefixes):
            return site, floor
    return source, floor


def date_label(source):
    # Folder labels are evidence of versions, not verified scan timestamps.
    match = re.search(r"(?<!\d)(20\d{6})(?!\d)", source)
    label = match[1] if match else {"MOKO_190320_test": "20190320",
                                    "YOHO_19_1_5": "20190105"}.get(source)
    if label:
        datetime.strptime(label, "%Y%m%d")
        return label
    # Do not infer a year from release metadata or ZIP timestamps.
    return "unknown_" + source


def digest(data):
    return hashlib.sha256(data).hexdigest()


def metadata(archive, name):
    return json.loads(archive.read(name)) if name in archive.NameToInfo else {}


def inventory(archive):
    groups = defaultdict(list)
    for name in sorted(archive.namelist()):
        match = PRIMARY.fullmatch(name)
        if not match:
            continue
        source, raw_floor = match.groups()
        site, floor = location(source, raw_floor)
        base = "raw_data/" + source + "/"
        info = metadata(archive, base + "info.json")
        scale = info.get("settings", {}).get(raw_floor, {}).get("scale")
        map_name = base + "map/" + raw_floor + "/map.jpg"
        freq = name.rsplit("/", 1)[0] + "/frequencies.txt"
        groups[site, floor].append(dict(
            source=name, site=site, floor=floor, label=date_label(source),
            version=metadata(archive, base + "version.json").get("data_version"),
            scale=scale, map_sha256=digest(archive.read(map_name)) if map_name in archive.NameToInfo else "",
            frequency_source=freq if freq in archive.NameToInfo else "",
            sha256="", rows=0, action="empty", output="", frequency_output=""))
    if not groups:
        raise ValueError("No standard fingerprint paths found")
    return groups


def write_member(out, name, data):
    if name in out.NameToInfo:
        raise ValueError("Output collision: " + name)
    out.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=6)


def signature(parts):
    return digest(b" ".join([parts[0]] + sorted(parts[1:])))


def collect(archive, sources):
    """Keep one copy of each file. Merge compatible same-label row sets."""
    owners = {}
    bundles = {}
    for item in sorted(sources, key=lambda x: (x["label"], x["source"])):
        raw = archive.read(item["source"])
        key = item["sha256"] = digest(raw)
        if not raw.strip():
            continue
        if key in owners:
            owner = owners[key]
            item.update(action="duplicate", rows=owner["rows"], output=owner["output"])
            bundles[item["output"]]["sources"].append(item)
            continue
        label = item["label"]
        folder = f"{item['site']}/{item['floor']}/{label}"
        frame = (item["map_sha256"], item["scale"])
        if folder in bundles and (not all(frame) or frame != bundles[folder]["frame"]):
            folder += "_" + item["source"].split("/")[1]
        bundle = bundles.setdefault(folder, dict(frame=frame, sources=[], lines={}, positions=Counter()))
        item.update(action="aggregate" if bundle["sources"] else "keep", output=folder)
        owners[key] = item
        bundle["sources"].append(item)
        for line in raw.splitlines():
            parts = line.split()
            if not parts:
                continue
            item["rows"] += 1
            xy = tuple(map(float, parts[0].split(b",")))
            if len(xy) != 2:
                raise ValueError(item["source"])
            # Ignore AP ordering. Distinct statistics at one position may share
            # underlying scans, so never pool their observation counts blindly.
            row_key = signature(parts)
            if row_key not in bundle["lines"]:
                bundle["lines"][row_key] = line
                bundle["positions"][xy] += 1
    # Some releases permute rows or APs without changing the fingerprint set.
    unique = {}
    for folder, bundle in list(bundles.items()):
        key = frozenset(bundle["lines"])
        if key in unique:
            target = unique[key]
            for item in bundle["sources"]:
                item.update(output=target, action="equivalent")
            bundles[target]["sources"].extend(bundle["sources"])
            del bundles[folder]
        else:
            unique[key] = folder
    return bundles


def emit(archive, out, folder, bundle):
    data = b"\n".join(bundle["lines"].values()) + b"\n"
    write_member(out, folder + "/fingerprint.txt", data)
    # Keep distinct frequency tables linked to their sources, even for aliases.
    tables = {}
    for item in bundle["sources"]:
        if item["frequency_source"]:
            table = archive.read(item["frequency_source"])
            if table not in tables:
                suffix = "" if not tables else "_" + str(len(tables) + 1)
                tables[table] = folder + "/frequencies" + suffix + ".txt"
                write_member(out, tables[table], table)
            item["frequency_output"] = tables[table]
    return dict(folder=folder, rows=len(bundle["lines"]), positions=len(bundle["positions"]),
                repeated_positions=sum(n > 1 for n in bundle["positions"].values()),
                sources=len(bundle["sources"]), frequency_tables=len(tables), sha256=digest(data))


def save_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def build(raw, destination):
    if destination.exists():
        raise FileExistsError(f"Choose a new output directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(raw) as archive, tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        groups = inventory(archive)
        manifest, outputs = [], []
        for site, keys in groupby(sorted(groups), key=lambda pair: pair[0]):
            path = Path(tmp) / (site + ".zip")
            with ZipFile(path, "w") as out:
                for key in keys:
                    manifest.extend(groups[key])
                    for folder, bundle in collect(archive, groups[key]).items():
                        outputs.append(emit(archive, out, folder, bundle))
            with ZipFile(path) as check:
                bad = check.testzip()
                if bad:
                    raise ValueError(bad)
            print(site, path.stat().st_size, flush=True)
        save_csv(Path(tmp) / "manifest.csv", manifest)
        save_csv(Path(tmp) / "collections.csv", outputs)
        print(Counter(row["action"] for row in manifest), len(outputs),
              "collections,", sum(row["rows"] for row in outputs), "rows")
        Path(tmp).rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "data/self_collected")
    args = parser.parse_args()
    build(args.archive, args.output)
