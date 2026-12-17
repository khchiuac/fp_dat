import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.cluster_self_collected import run as cluster
from scripts.filter_self_collected import read_csv, run as filter_data
from scripts.prepare_self_collected import save_csv


class FilterTest(unittest.TestCase):
    def test_coverage_boundary_and_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b, rare = "001234567811", "001234567821", "001234567831"
            folder = "site/GF/date"
            freq = folder + "/frequencies.txt"
            name = folder + "/fingerprint.txt"
            rows = [f"{i},1 {a},{-70+i},1,1 {b},{-69+i},1,1" for i in range(10)]
            rows.extend([rows[0] + f" {rare},-50,1,1", f"10,1 {rare},-50,1,1"])
            with ZipFile(root/"site.zip", "w") as archive:
                archive.writestr(name, "\n".join(rows))
                archive.writestr(freq, f"{a} 2412\n{b} 2412\n{rare} 2412")
            save_csv(root/"manifest.csv", [dict(frequency_output=freq)])
            save_csv(root/"collections.csv", [dict(folder=folder)])
            cluster(root, root/"base")
            cluster(root, root/"wide", prefix=10, min_locations=10)
            self.assertEqual(read_csv(root/"base/sites.csv")[0]["groups"], "3")
            self.assertEqual(read_csv(root/"wide/sites.csv")[0]["groups"], "1")
            dest = root/"filtered"
            filter_data(root, root/"base/membership.csv", dest)
            with ZipFile(dest/"site.zip") as archive:
                self.assertEqual(archive.read(name).decode().splitlines(), rows[:10])
                self.assertNotIn(rare.encode(), archive.read(freq))
            result = read_csv(dest/"filter_stats.csv")[0]
            self.assertEqual(result["empty_rows"], "1")
            self.assertEqual(result["duplicate_rows"], "1")
            self.assertEqual(result["retained_locations"], "10")
