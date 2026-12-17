import csv
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.load_self_collected import fingerprints
from scripts.prepare_self_collected import build, date_label, location


class PrepareTest(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(location("HKLand", "CH_GF"), ("Chater_House", "GF"))
        self.assertEqual(date_label("COD_0719"), "unknown_COD_0719")
        self.assertEqual(date_label("YOHO_19_1_5"), "20190105")

    def test_overlap_aliases_and_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "raw.zip"
            dst = Path(tmp) / "result"
            with ZipFile(src, "w") as z:
                def add(name, data, frame=b"same", frequency=b"A 2412"):
                    root = f"raw_data/HKCH_{name}/"
                    folder = root + "WifiData/FingerprintData/GF/"
                    z.writestr(root + "info.json", '{"settings":{"GF":{"scale":2}}}')
                    z.writestr(root + "map/GF/map.jpg", frame)
                    z.writestr(folder + "fingerprint.txt", data)
                    z.writestr(folder + "frequencies.txt", frequency)

                a = b"1,2 A,-60,0,1 B,-55,0,1"
                add("20190109H", a)
                add("20190109HM", b"1,2 B,-55,0,1 A,-60,0,1\n1,2 A,-58,0,1")
                add("20190109X", b"3,4 A,-66,0,1", frame=b"different")
                add("20190110", a, frequency=b"A 2462")
                add("20190111", b"2,3 A,-70,0,1")
                add("test", b"")
                add("alternate", b"1,2 A,-58,0,1\n1,2 B,-55,0,1 A,-60,0,1")
            build(src, dst)
            with (dst / "manifest.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertCountEqual([r["action"] for r in rows],
                                  ["keep"] * 3 + ["aggregate", "duplicate", "empty", "equivalent"])
            with ZipFile(dst / "HKCH.zip") as z:
                self.assertEqual(z.read("HKCH/GF/20190109/fingerprint.txt").splitlines(),
                                 [a, b"1,2 A,-58,0,1"])
                self.assertEqual(z.read("HKCH/GF/20190109/frequencies_2.txt"), b"A 2462")
                self.assertIn("HKCH/GF/20190111/fingerprint.txt", z.namelist())
            self.assertEqual(len(list(fingerprints("HKCH", "GF", directory=dst))), 4)
            self.assertEqual(len(list(fingerprints("HKCH", "GF", "20190110", dst))), 2)
            with self.assertRaises(FileExistsError):
                build(src, dst)
