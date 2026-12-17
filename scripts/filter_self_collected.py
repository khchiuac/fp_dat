"""Filter local site ZIPs using distinct-position support from baseline clustering.

Run after cluster_self_collected.py. The output can be read with
load_self_collected.py --directory data/self_collected_filtered.
The manifest keeps original input hashes and counts. collections.csv describes
the filtered files. No RSSIs are pooled and no identifiers are substituted.
"""
import argparse
import csv
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .prepare_self_collected import ROOT, digest, save_csv, signature, write_member
else:
    from prepare_self_collected import ROOT, digest, save_csv, signature, write_member


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def filter_site(path, destination, support, minimum, collections):
    keep = {mac.encode() for mac, count in support.items() if count >= minimum}
    before, after = set(), set()
    counts = Counter(original_entries=0, retained_entries=0, empty_rows=0, duplicate_rows=0)
    with ZipFile(path) as src, ZipFile(destination / path.name, "w") as dst:
        for name in sorted(src.namelist()):
            folder, filename = name.rsplit("/", 1)
            floor = folder.split("/")[1]
            raw = src.read(name)
            if filename.startswith("frequencies"):
                table = [line for line in raw.splitlines() if line and line.split()[0].upper() in keep]
                if table:
                    write_member(dst, name, b"\n".join(table) + b"\n")
                    collections[folder]["frequency_tables"] += 1
                continue
            if filename != "fingerprint.txt":
                raise ValueError(name)
            rows, positions = {}, Counter()
            for line in raw.splitlines():
                fields = line.split()
                xy = tuple(map(float, fields[0].split(b",")))
                before.add((floor, xy))
                counts["original_entries"] += len(fields)-1
                obs = [v for v in fields[1:] if v.partition(b",")[0].upper() in keep]
                counts["retained_entries"] += len(obs)
                if not obs:
                    counts["empty_rows"] += 1
                    continue
                after.add((floor, xy))
                parts = [fields[0], *obs]
                key = signature(parts)
                if key in rows:
                    counts["duplicate_rows"] += 1
                    continue
                rows[key] = b" ".join(parts)
                positions[xy] += 1
            data = b"".join(row + b"\n" for row in rows.values())
            write_member(dst, name, data)
            collections[folder].update(rows=len(rows), positions=len(positions),
                                       repeated_positions=sum(n > 1 for n in positions.values()),
                                       sha256=digest(data))
    return dict(site=path.stem, original_bssids=len(support), retained_bssids=len(keep),
                original_locations=len(before), retained_locations=len(after), **counts)


def run(directory, membership, output, minimum=10):
    if minimum < 1:
        raise ValueError("Minimum support must be positive")
    if output.exists():
        raise FileExistsError(output)
    support = defaultdict(dict)
    for row in read_csv(membership):
        support[row["site"]][row["bssid"]] = int(row["locations"])
    collections = {r["folder"]: dict(r, frequency_tables=0)
                   for r in read_csv(directory/"collections.csv")}
    manifest = read_csv(directory/"manifest.csv")
    paths = sorted(directory.glob("*.zip"))
    if {p.stem for p in paths} != set(support):
        raise ValueError("Site archives and membership do not match")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp)
        stats = []
        tables = set()
        for path in paths:
            stats.append(filter_site(path, dest, support[path.stem], minimum, collections))
            print(stats[-1], flush=True)
            with ZipFile(dest/path.name) as archive:
                tables.update(archive.namelist())
                if archive.testzip() is not None:
                    raise ValueError(path.name)
        for row in manifest:
            if row["frequency_output"] not in tables:
                row["frequency_output"] = ""
        save_csv(dest/"manifest.csv", manifest)
        save_csv(dest/"collections.csv", list(collections.values()))
        save_csv(dest/"filter_stats.csv", stats)
        dest.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT/"data/self_collected")
    parser.add_argument("--membership", type=Path,
                        default=ROOT/"data/self_collected_clusters/membership.csv")
    parser.add_argument("--output", type=Path, default=ROOT/"data/self_collected_filtered")
    parser.add_argument("--min-locations", type=int, default=10)
    args = parser.parse_args()
    run(args.directory, args.membership, args.output, args.min_locations)
