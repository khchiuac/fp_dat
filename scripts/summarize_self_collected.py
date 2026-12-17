"""Write sites.csv and print the README table using existing site archives."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

if __package__:
    from .load_self_collected import fingerprints
    from .prepare_self_collected import ROOT, save_csv
else:
    from load_self_collected import fingerprints
    from prepare_self_collected import ROOT, save_csv


def summarize(directory):
    with (directory / "collections.csv").open(encoding="utf-8", newline="") as stream:
        floors = defaultdict(set)
        for row in csv.DictReader(stream):
            site, floor, _ = row["folder"].split("/")
            floors[site].add(floor)

    rows, all_waps = [], set()
    for site in sorted(floors):
        waps = set()
        samples = locations = 0
        for floor in sorted(floors[site]):
            coordinates = set()
            for line in fingerprints(site, floor, directory=directory):
                parts = line.split()
                x, y = parts[0].split(b",")
                coordinates.add((float(x), float(y)))
                # Preserve source identifiers, including nonstandard lengths.
                waps.update(ap.partition(b",")[0].upper() for ap in parts[1:])
                samples += 1
            locations += len(coordinates)
        rows.append(dict(site=site, floors=len(floors[site]), waps=len(waps),
                         locations=locations, fingerprints=samples))
        all_waps.update(waps)
    if not rows:
        raise ValueError("No collections found")
    total = {key: sum(row[key] for row in rows) for key in ("floors", "locations", "fingerprints")}
    return rows, dict(site="Total", waps=len(all_waps), **total)


def markdown(rows, total):
    yield "| Site | Floors | Distinct WAPs | Sample locations | Distinct fingerprints |"
    yield "| --- | ---: | ---: | ---: | ---: |"
    for row in [*rows, total]:
        yield "| {site} | {floors:,} | {waps:,} | {locations:,} | {fingerprints:,} |".format(**row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data/self_collected")
    args = parser.parse_args()
    rows, total = summarize(args.directory)
    save_csv(args.directory / "sites.csv", rows)
    print(*markdown(rows, total), sep="\n")
