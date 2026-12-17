"""Stream a floor's distinct fingerprint rows to stdout, optionally by source label.

Example: python3 scripts/load_self_collected.py HKCH GF --label 20190109
Omit --label to union all collections for that floor. Coordinates are unmodified.
"""
import argparse
import csv
import sys
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .prepare_self_collected import ROOT, signature
else:
    from prepare_self_collected import ROOT, signature


def fingerprints(site, floor, label=None, directory=ROOT / "data/self_collected"):
    """Yield original byte lines, following duplicate aliases in the manifest."""
    with (Path(directory) / "manifest.csv").open(encoding="utf-8", newline="") as stream:
        folders = {row["output"] for row in csv.DictReader(stream)
                   if row["site"] == site and row["floor"] == floor and row["output"]
                   and (label is None or row["label"] == label)}
    if not folders:
        raise ValueError(f"No data for {site}/{floor} with label {label!r}")
    seen = set()
    with ZipFile(Path(directory) / (site + ".zip")) as archive:
        for folder in sorted(folders):
            with archive.open(folder + "/fingerprint.txt") as stream:
                for line in stream:
                    key = signature(line.split())
                    if key not in seen:
                        seen.add(key)
                        yield line


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site")
    parser.add_argument("floor")
    parser.add_argument("--label")
    parser.add_argument("--directory", type=Path, default=ROOT / "data/self_collected")
    args = parser.parse_args()
    sys.stdout.buffer.writelines(fingerprints(args.site, args.floor, args.label, args.directory))
