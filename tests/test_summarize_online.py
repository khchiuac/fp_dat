import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from scripts.summarize_online import SOURCE, summarize


class OnlineSummaryTest(unittest.TestCase):
    def test_shared_coordinates_and_split_specific_waps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ujiindoorloc.zip"
            header = "WAP001,WAP002,WAP003,LONGITUDE,LATITUDE,FLOOR,BUILDINGID\n"
            with ZipFile(path, "w") as archive:
                archive.writestr("UJIndoorLoc/trainingData.csv", header +
                                 "-70,100,100,1,2,0,0\n-72,100,100,1,2,0,0\n")
                archive.writestr("UJIndoorLoc/validationData.csv", header +
                                 "100,-50,100.0,1.0,2.00,0,0\n100,100,100,1,2,0,1\n"
                                 "100,-40,100,1,2,1,1\n100,-50,100,1,3,1,1\n")
            self.assertEqual(summarize(path), [
                dict(site="UJIIndoorLoc Building 0", floors=1, waps=2,
                     samples=1, raw_rows=3, source=SOURCE),
                dict(site="UJIIndoorLoc Building 1", floors=2, waps=1,
                     samples=3, raw_rows=3, source=SOURCE),
            ])
