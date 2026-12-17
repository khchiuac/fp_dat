import csv
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.cluster_self_collected import metrics, partition, run


class ClusterTest(unittest.TestCase):
    def test_no_chaining(self):
        edges = {("A", "B"): (20, 1, .99, 1), ("B", "C"): (20, 1, .98, 1)}
        self.assertEqual(partition("ABC", edges), {"A": "A", "B": "A", "C": "C"})

    def test_shared_positions(self):
        a = {0: -70, 1: -72, 2: -51, 3: -60}
        b = {0: -69, 1: -71, 2: -50, 4: -60}
        n, overlap, r, error = metrics(a, b, [0, 0, 1, 2, 2])
        self.assertEqual(n, 2)
        self.assertAlmostEqual(overlap, 2/3)
        self.assertAlmostEqual(r, 1)
        self.assertEqual(error, 1)
        flat = {0: -60, 1: -60}
        self.assertIsNone(metrics(flat, flat, [0, 1])[2])

    def test_filters_and_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ids = ["00123456789" + suffix for suffix in "ABCDE"] + ["001234567880"]
            with ZipFile(root / "site.zip", "w") as archive:
                rows = []
                for i in range(15):
                    readings = [f"{mac},{-80 + i + j},1,2" for j, mac in enumerate(ids)
                                if j != 4 or i < 5]
                    rows.append(f"{i},0 " + " ".join(readings))
                archive.writestr("site/GF/date/fingerprint.txt", "\n".join(rows))
                archive.writestr("site/GF/date/frequencies.txt",
                                 "\n".join(f"{mac} {5180 if j == 2 else 2412}"
                                           for j, mac in enumerate(ids) if j != 3))
            run(root, root / "out")
            with (root / "out/membership.csv").open() as stream:
                members = {r["bssid"]: r for r in csv.DictReader(stream)}
            # Missing channel for D allows a match to either band, never both.
            group = [members[m]["group_id"] for m in ids]
            self.assertEqual(group[0], group[1])
            self.assertNotEqual(group[0], group[2])
            self.assertIn(group[3], (group[0], group[2]))
            self.assertEqual([members[m]["group_size"] for m in ids[4:]], ["1", "1"])
            self.assertEqual(len({r["strict_group_id"] for r in members.values()}), 6)
