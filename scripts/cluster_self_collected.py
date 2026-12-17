"""Estimate related BSSID groups within sites, without rewriting any fingerprints.

Run python3 scripts/cluster_self_collected.py --output <new-directory>.
The input defaults to data/self_collected. Only the Python standard library is used.

membership.csv maps (site, bssid) to the smallest BSSID in each inferred group.
Always use the site with the group ID. Singletons include insufficient evidence.
sites.csv counts all groups including singletons, for each independent rule set.
pairs.csv contains default-qualified edges, including those excluded by complete
linkage. matching_channel_tables counts comparable collection folders. A zero
means missing channel evidence. A known conflict vetoes the pair.

Only unicast IDs with a shared prefix are candidates (11 hex digits by default).
Overlap is the number of locations with a simultaneous observation divided by
the union of locations. Locations use floor and exact numeric coordinates.
Correlation compares mean RSSIs at shared locations. Error averages absolute
paired differences within each location, then equally across locations.
The thresholds are heuristics. No inventory of physical hardware is assumed.
"""
import argparse
import csv
import math
import re
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
# Minimum shared positions, minimum Jaccard, minimum Pearson r, maximum MAE (dB).
RULES = {"default": (10, .60, .90, 3.0), "strict": (20, .75, .95, 2.0)}


def read_site(path):
    signals, channels = defaultdict(dict), defaultdict(dict)
    locations, positions = {}, []
    with ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            folder, filename = name.rsplit("/", 1)
            if filename.startswith("frequencies") and filename.endswith(".txt"):
                for line in archive.read(name).splitlines():
                    mac, frequency = line.decode().split()
                    channels[mac.upper()].setdefault(folder, set()).add(int(frequency))
            if filename != "fingerprint.txt":
                continue
            floor = folder.split("/")[1]
            with archive.open(name) as stream:
                for line in stream:
                    fields = line.decode().split()
                    xy = tuple(map(float, fields[0].split(",")))
                    index = len(positions)
                    positions.append(locations.setdefault((floor, xy), len(locations)))
                    for entry in fields[1:]:
                        mac, rssi, *_ = entry.split(",")
                        signals[mac.upper()][index] = float(rssi)
    return signals, channels, positions


def metrics(left, right, positions):
    # Compare only simultaneous entries in the same stored fingerprint.
    # Average paired readings at repeated coordinates before scoring.
    paired = {}
    for index in left.keys() & right.keys():
        pos = positions[index]
        a, b = left[index], right[index]
        if pos in paired:
            x, y, d, k = paired[pos]
            paired[pos] = x+a, y+b, d+abs(a-b), k+1
        else:
            paired[pos] = a, b, abs(a-b), 1
    n = len(paired)
    if n < 2:
        return n, 0., None, None
    # Separate rows can share coordinates without simultaneous observations.
    union = len({positions[i] for i in left} | {positions[i] for i in right})
    sx = sy = xx = yy = xy = err = 0.
    for x, y, d, k in paired.values():
        x, y = x/k, y/k
        sx += x
        sy += y
        xx += x*x
        yy += y*y
        xy += x*y
        err += d/k
    vx, vy = xx-sx*sx/n, yy-sy*sy/n
    r = (xy-sx*sy/n)/math.sqrt(vx*vy) if min(vx, vy) > 1e-7 else None
    return n, n/union, r, err/n


def passes(score, rule):
    n, overlap, r, err = score
    count, minimum, correlation, maximum = rule
    return n >= count and overlap >= minimum and r is not None and r >= correlation and err <= maximum


def partition(members, edges):
    """Greedy complete linkage. A bridge alone cannot join two groups."""
    groups = {m: {m} for m in members}
    for a, b in sorted(edges, key=lambda p: (-edges[p][2], -edges[p][1], edges[p][3], p)):
        left, right = groups[a], groups[b]
        if left is right:
            continue
        if all(tuple(sorted((x, y))) in edges for x in left for y in right):
            joined = left | right
            for m in joined:
                groups[m] = joined
    return {m: min(group) for m, group in groups.items()}


def analyze(path, mapping, pairs, prefix=11, min_locations=1):
    site = path.stem
    signals, channels, positions = read_site(path)
    blocks = defaultdict(list)
    support = {}
    for mac in sorted(signals):
        support[mac] = len({positions[i] for i in signals[mac]})
        if support[mac] < min_locations:
            del signals[mac]
            continue
        if re.fullmatch("[0-9A-F]{12}", mac) and not int(mac[:2], 16) & 1:
            blocks[mac[:prefix]].append(mac)
    edges = {key: {} for key in RULES}
    evidence = []
    for block in blocks.values():
        for a, b in combinations(block, 2):
            if min(support[a], support[b]) < RULES["default"][0]:
                continue
            # Upper bound on simultaneous overlap from individual supports.
            if min(support[a], support[b]) < RULES["default"][1] * max(support[a], support[b]):
                continue
            ca, cb = channels[a], channels[b]
            common = ca.keys() & cb.keys()
            if any(ca[k] != cb[k] or len(ca[k]) != 1 for k in common):
                continue
            score = metrics(signals[a], signals[b], positions)
            if passes(score, RULES["default"]):
                evidence.append((a, b, score, len(common)))
                for key, rule in RULES.items():
                    if passes(score, rule):
                        edges[key][a, b] = score
    labels = {k: partition(signals, v) for k, v in edges.items()}
    normal, strict = labels["default"], labels["strict"]
    sizes = defaultdict(int)
    for key in normal.values():
        sizes[key] += 1
    for mac in sorted(signals):
        mapping.writerow([site, mac, support[mac], normal[mac], sizes[normal[mac]], strict[mac]])
    for a, b, (n, overlap, r, err), common in evidence:
        pairs.writerow([site, a, b, n, round(overlap, 6), round(r, 6), round(err, 6),
                        common, int(normal[a] == normal[b]), int(strict[a] == strict[b])])
    single = sum(size == 1 for size in sizes.values())
    return [site, len(signals), len(sizes)-single, single, len(sizes), len(set(strict.values()))]


def run(directory, output, prefix=11, min_locations=1):
    paths = sorted(directory.glob("*.zip"))
    if not paths:
        raise ValueError("No site archives found")
    if output.exists():
        raise FileExistsError(f"Choose a new output folder: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        with (root/"membership.csv").open("w", newline="") as m, (root/"pairs.csv").open("w", newline="") as p, (root/"sites.csv").open("w", newline="") as s:
            mapping, pairs, sites = map(csv.writer, (m, p, s))
            mapping.writerow("site,bssid,locations,group_id,group_size,strict_group_id".split(","))
            pairs.writerow("site,a,b,shared_locations,overlap,correlation,mae_db,matching_channel_tables,grouped,strict_grouped".split(","))
            sites.writerow("site,bssids,multi_id_groups,singletons,groups,strict_groups".split(","))
            for path in paths:
                row = analyze(path, mapping, pairs, prefix, min_locations)
                sites.writerow(row)
                print(*row, flush=True)
        root.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data/self_collected")
    parser.add_argument("--output", type=Path, default=ROOT / "data/self_collected_clusters")
    parser.add_argument("--prefix", type=int, choices=(10, 11), default=11)
    parser.add_argument("--min-locations", type=int, default=1)
    args = parser.parse_args()
    run(args.directory, args.output, args.prefix, args.min_locations)
