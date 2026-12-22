import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from threading import Event

import cp33
import iphone
from plans import Plan, load_plans, store_plans, VOICE, AUTO, REMIND
from test_cp33 import FakePhone


class PlansTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "plans.json"

    def test_round_trip(self):
        plans = [Plan(cp33.SALE,day,ticket,1,VOICE)
                 for day in cp33.DAYS for ticket in cp33.TICKETS]
        self.assertEqual(load_plans(self.path),[])
        store_plans(self.path,plans)
        self.assertEqual(load_plans(self.path),plans)
        store_plans(self.path,[])
        self.assertEqual(load_plans(self.path),[])

    def test_amount(self):
        self.assertEqual(Plan(cp33.SALE,cp33.DAYS[0],"单日VIP票",2,REMIND).total,376)
        for bad in (0,True,3,-1,1.5):
            with self.assertRaises(ValueError):
                Plan(cp33.SALE,cp33.DAYS[0],"单日VIP票",bad,REMIND)

    def test_host(self):
        with self.assertRaises(iphone.Halt):
            Plan(cp33.SALE,cp33.DAYS[1],"单日普通票",1,AUTO,"8.8.8.8")
        store_plans(self.path,[Plan(cp33.SALE,cp33.DAYS[1],"单日普通票",1,AUTO,"127.0.0.1")])
        self.assertEqual(load_plans(self.path)[0].host,"127.0.0.1")

    def test_invalid_file(self):
        self.path.parent.mkdir()
        for raw in ["null","{}","[{}]","bad"]:
            self.path.write_text(raw,encoding="utf-8")
            with self.assertRaises(ValueError):
                load_plans(self.path)
            self.assertEqual(self.path.read_text(encoding="utf-8"),raw)

    def test_write_failure(self):
        plan = Plan(cp33.SALE,cp33.DAYS[1],"单日普通票",1,REMIND)
        store_plans(self.path,[plan])
        with patch("plans.os.replace",side_effect=OSError),self.assertRaises(OSError):
            store_plans(self.path,[])
        self.assertEqual(load_plans(self.path),[plan])

    def test_stages(self):
        stages = []
        fake = FakePhone()
        fake.start()
        with patch.object(Event,"wait",return_value=False):
            iphone.reserve(fake,cp33.DAYS[1],"单日普通票",Event(),lambda _:None,stages.append)
        self.assertEqual(stages,["识别购票入口","选择参展日期","选择票档"])
