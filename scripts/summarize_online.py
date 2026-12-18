"""Summarize the bundled UJIIndoorLoc training and validation data together."""
import csv
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

DIRECTORY = Path(__file__).resolve().parents[1] / "data/online"
SOURCE = "https://archive.ics.uci.edu/dataset/310/ujiindoorloc"


def summarize(path):
    floors, samples, observed = set(), set(), set()
    raw_rows = 0
    with ZipFile(path) as archive:
        for split in ("trainingData.csv", "validationData.csv"):
            with archive.open("UJIndoorLoc/" + split) as stream:
                rows = csv.reader(TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
                header = next(rows)
                wap = [(i, name) for i, name in enumerate(header) if name.startswith("WAP")]
                building, floor, x, y = map(header.index, ("BUILDINGID", "FLOOR", "LONGITUDE", "LATITUDE"))
                for row in rows:
                    raw_rows += 1
                    level = (int(row[building]), int(row[floor]))
                    floors.add(level)
                    samples.add((level, Decimal(row[x]), Decimal(row[y])))
                    observed.update(name for i, name in wap if float(row[i]) != 100)
    return dict(site="UJIIndoorLoc", floors=len(floors), waps=len(observed),
                samples=len(samples), raw_rows=raw_rows, source=SOURCE)


if __name__ == "__main__":
    summary = summarize(DIRECTORY / "ujiindoorloc.zip")
    with (DIRECTORY / "sites.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=summary.keys())
        writer.writeheader()
        writer.writerow(summary)
