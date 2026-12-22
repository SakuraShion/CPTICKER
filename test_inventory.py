import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from tkinter import Tk
from tempfile import TemporaryDirectory
from pathlib import Path

import inventory as inv
from main import App
from cpp_center import Center
from cp33 import SALE, sale_timestamp

AT=int(sale_timestamp(SALE))
ENV="environment_local.json"


def row(**overrides):
    return dict(dict(name="单日普通票",id=7999,price=10800,square="12月26日",remainder=0,
                     sell_start_time=AT*1000,purchase_limit=4),**overrides)


def ticket(**overrides):
    return next(iter(inv.parse_tickets([row(**overrides)]).values()))


class InventoryTests(unittest.TestCase):
    def test_mapping(self):
        t=ticket()
        self.assertEqual((t.day,t.tier,t.start),("12月26日","单日普通票",SALE))
        self.assertEqual(ticket(square="D2").day,"12月27日")
        self.assertFalse(ticket(square="D1、D2").day)
        self.assertFalse(ticket(price=18800).tier)
        self.assertFalse(ticket(name="单日普通票-周边套票B",price=15600).tier)

    def test_missing_stock(self):
        for value in (None,False,"", -1,"4.5"):
            self.assertIsNone(ticket(remainder=value).left)
        self.assertFalse(ticket(sell_start_time=AT,remainder=4).available(1,AT))
        self.assertFalse(ticket(remainder=4).available(1,AT-1))

    def test_threshold(self):
        self.assertTrue(inv.compare(ticket(),ticket(remainder=2),2,AT,AT-1))
        self.assertFalse(inv.compare(ticket(),ticket(remainder=1),2,AT,AT-1))
        self.assertFalse(inv.compare(ticket(remainder=2),ticket(remainder=3),2,AT+2,AT))

    def test_stop_if_changed(self):
        for new in (ticket(price=18800),ticket(sell_start_time=0),ticket(square="12月27日")):
            with self.assertRaises(inv.FeedError):
                inv.compare(ticket(),new,1,AT,AT-5)

    def test_no_duplicate_ids(self):
        for bad in ([row(),row()],[],[row(id=False)],[row(id="bad")]):
            with self.assertRaises(inv.FeedError):
                inv.parse_tickets(bad)

    def test_read_only_adapter(self):
        with patch.object(inv,'local_get',return_value={"success":True,"data":{"tickets":[row()]}}) as get:
            self.assertEqual(inv.fetch(ENV)["7999"].cents,10800)
            get.assert_called_once_with("/api/process/event_tickets",event_id="7454",env_file=ENV)
            with self.assertRaises(inv.FeedError):
                inv.fetch("../private.json")
            get.assert_called_once()

    @patch("inventory.time.time",return_value=AT-60)
    def test_handoff(self,_):
        url=urlsplit(ticket().handoff(ENV,2))
        self.assertEqual(url.netloc,"127.0.0.1:5000")
        self.assertFalse(url.query)
        data=parse_qs(url.fragment)
        self.assertEqual(set(data),{'cp33','count','price','start','ticket','profile'})
        self.assertEqual(data['ticket'],['7999'])
        for t in [ticket(sell_start_time=123),ticket(purchase_limit=1),ticket(price=0)]:
            with self.assertRaises(inv.FeedError):
                t.handoff(ENV,2)

    def test_ui(self):
        with TemporaryDirectory() as tmp:
            root=Tk()
            root.withdraw()
            try:
                a=App(root,Path(tmp)/"plans.json")
                c=Center(a)
                c.win.withdraw()
                c.example()
                self.assertEqual(len(c.items),10)
                c.table.selection_set("2600")
                self.assertIsNone(c.selected())
                c.clear()
                c.profile.set(ENV)
                c.render(inv.parse_tickets([row()]),AT-2)
                c.table.selection_set("7999")
                with patch("cpp_center.time.time",return_value=AT-1),patch("cpp_center.messagebox.askokcancel",return_value=True):
                    c.apply()
                    self.assertEqual(a.current().when,SALE)
                    self.assertEqual(a.current().ticket,"单日普通票")
                    c.monitor()
                    self.assertTrue(c.watch)
                    c.render(inv.parse_tickets([row(remainder=1)]),AT+1)
                    self.assertIsNone(c.watch)
                    self.assertIn("已达到",c.message.get())
                    self.assertFalse(a.busy)
                c.close()
            finally:
                root.destroy()
