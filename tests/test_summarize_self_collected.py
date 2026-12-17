import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.prepare_self_collected import save_csv
from scripts.summarize_self_collected import summarize


class SummaryTest(unittest.TestCase):
    def test_shared_ids_and_repeated_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            folders = ["A/GF/a", "A/GF/b", "A/1F/a", "B/GF/a"]
            save_csv(directory / "collections.csv", [dict(folder=f) for f in folders])
            save_csv(directory / "manifest.csv", [
                dict(site=f.split("/")[0], floor=f.split("/")[1], output=f)
                for f in folders])
            for site in ("A", "B"):
                with ZipFile(directory / (site + ".zip"), "w") as archive:
                    for folder in folders:
                        if folder.startswith(site + "/"):
                            line = b"1,2 AB,-60,0,1\n"
                            if folder == "A/GF/b":
                                line += b"1.0,2 ab,-50,0,1 CD,-70,0,1\n"
                            archive.writestr(folder + "/fingerprint.txt", line)
            rows, total = summarize(directory)
            self.assertEqual(rows[0], dict(site="A", floors=2, waps=2,
                                           locations=2, fingerprints=3))
            self.assertEqual(total, dict(site="Total", floors=3, waps=2,
                                         locations=3, fingerprints=4))
