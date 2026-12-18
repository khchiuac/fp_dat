"""Summarize each UJIIndoorLoc building across both published splits."""
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

DIRECTORY = Path(__file__).resolve().parents[1] / "data/online"
SOURCE = "https://archive.ics.uci.edu/dataset/310/ujiindoorloc"


def summarize(path):
    floors = defaultdict(set)
    samples = defaultdict(set)
    observed = defaultdict(set)
    raw_rows = Counter()
    with ZipFile(path) as archive:
        for split in ("trainingData.csv", "validationData.csv"):
            with archive.open("UJIndoorLoc/" + split) as stream:
                rows = csv.reader(TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
                header = next(rows)
                wap = [(i, name) for i, name in enumerate(header) if name.startswith("WAP")]
                building, floor, x, y = map(header.index, ("BUILDINGID", "FLOOR", "LONGITUDE", "LATITUDE"))
                for row in rows:
                    bid, level = int(row[building]), int(row[floor])
                    raw_rows[bid] += 1
                    floors[bid].add(level)
                    samples[bid].add((level, Decimal(row[x]), Decimal(row[y])))
                    observed[bid].update(name for i, name in wap if float(row[i]) != 100)
    return [
        dict(site=f"UJIIndoorLoc Building {bid}", floors=len(floors[bid]),
             waps=len(observed[bid]), samples=len(samples[bid]),
             raw_rows=raw_rows[bid], source=SOURCE)
        for bid in sorted(raw_rows)
    ]


if __name__ == "__main__":
    summary = summarize(DIRECTORY / "ujiindoorloc.zip")
    with (DIRECTORY / "sites.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=summary[0].keys())
        writer.writeheader()
        writer.writerows(summary)
