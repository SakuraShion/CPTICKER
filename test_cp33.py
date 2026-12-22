"""Run with python -m unittest -v on Windows. No phone or sound output."""
import json
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock, patch
import wave

import cp33 as c
import iphone as p
import main


def screen(*labels):
    return '<AppiumAUT>' + ''.join(
        f'<XCUIElementTypeButton visible="true" enabled="true" label="{s}"/>' for s in labels
    ) + '</AppiumAUT>'


class FakePhone(p.WDA):
    def __init__(self):
        super().__init__("127.0.0.1")
        self.views = [screen("COMICUP 33", "立即购票"),
                      screen("12月26日", "12月27日"),
                      screen("12月26日", "12月27日", "单日普通票", "单日普通票-周边套票A")]
        self.clicks = []
        self.app = p.CPP
        self.chosen = "12月27日"

    def request(self, path, data=None):
        if path == "/wda/activeAppInfo":
            return {"value": {"bundleId": self.app}}
        if path.endswith("/source?format=xml"):
            return {"value": self.views[len(self.clicks)]}
        if path == "/session":
            return {"value": {"sessionId": "test"}}
        if path == "/session/test/elements":
            self.element_name = json.JSONDecoder().raw_decode(data["value"].split("label == ")[1])[0]
            return {"value": [{p.ELEMENT: "abc"}]}
        if path == "/session/test/element/abc/selected":
            return {"value": len(self.clicks) > 1 and self.element_name == self.chosen}
        if path == "/session/test/element/abc/click":
            self.clicks.append(self.element_name)
            return {"value": None}
        raise AssertionError(path)


class CPTests(unittest.TestCase):
    def run_flow(self, phone, stop=None):
        with patch.object(Event,"wait", return_value=False):
            phone.start()
            p.reserve(phone, c.DAYS[1], "单日普通票", stop or Event(), lambda _: None)

    def test_date_time(self):
        self.assertEqual(c.sale_timestamp(c.SALE),1798020000)
        self.assertEqual(c.countdown(86401.3),"24:00:02")
        self.assertEqual(c.countdown(-1),"00:00:00")
        with self.assertRaises(ValueError):
            c.sale_timestamp("2026-02-30 19:00:00")
        for label in ("2026-12-26","12月26日（周六）","12.26","12/26"):
            self.assertTrue(p.is_day(label,c.DAYS[0]))
            self.assertFalse(p.is_day(label,c.DAYS[1]))

    def test_timer(self):
        e = Event()
        e.wait = Mock()
        notes = []
        self.assertTrue(c.wait_until(100,e,notes.append,Mock(side_effect=[40,90,97,100])))
        self.assertEqual(notes,[60,10,3])
        with self.assertRaises(RuntimeError):
            c.wait_until(100,e,notes.append,lambda:103)
        e.set()
        self.assertFalse(c.wait_until(100,e,notes.append))

    def test_bundles(self):
        for t,price in c.TICKETS.items():
            for other in c.TICKETS:
                self.assertEqual(p.is_ticket(t,other), t==other)
                self.assertEqual(p.is_ticket(t+"￥"+str(price),other), t==other)
            for postfix in ("已售罄","¥99","退票说明","套票","不可选"):
                self.assertFalse(p.is_ticket(t+postfix,t))

    def test_flow(self):
        phone = FakePhone()
        self.run_flow(phone)
        self.assertEqual(phone.clicks,["立即购票","12月27日","单日普通票"])

    def test_disabled(self):
        phone = FakePhone()
        phone.views[1] = phone.views[1].replace('enabled="true"','enabled="false"')
        with self.assertRaises(p.Halt):
            self.run_flow(phone)
        self.assertEqual(phone.clicks,["立即购票"])

    def test_ambiguous(self):
        phone = FakePhone()
        phone.views[1] = screen("12月27日","12月27日")
        with self.assertRaises(p.Halt):
            self.run_flow(phone)
        self.assertEqual(phone.clicks,["立即购票"])

    def test_wrong_day(self):
        phone = FakePhone()
        phone.chosen = "12月26日"
        with self.assertRaises(p.Halt):
            self.run_flow(phone)
        self.assertEqual(phone.clicks,["立即购票","12月27日"])

    def test_stop_pages(self):
        for title in ("请输入验证码","排队中","确认订单","立即支付","提交订单","确认预约"):
            phone = FakePhone()
            phone.views[1] = screen(title,"12月27日")
            with self.assertRaises(p.Halt):
                self.run_flow(phone)
            self.assertEqual(phone.clicks,["立即购票"])

    def test_wrong_app_or_event(self):
        phone = FakePhone()
        phone.app = "other"
        with self.assertRaises(p.Halt):
            self.run_flow(phone)
        phone.app = p.CPP
        phone.views[0] = screen("COMICUP 330","立即购票")
        with self.assertRaises(p.Halt):
            self.run_flow(phone)
        self.assertFalse(phone.clicks)

    def test_cancel(self):
        phone = FakePhone()
        event = Event()
        event.set()
        self.run_flow(phone,event)
        self.assertFalse(phone.clicks)

    def test_network(self):
        for host in ["8.8.8.8","192.168.1.2:8100","http://localhost",""]:
            with self.assertRaises(p.Halt):
                p.validate_host(host)
        self.assertEqual(p.validate_host("192.168.0.5"),"192.168.0.5")

    def test_audio(self):
        with wave.open(str(Path(main.WAV)),"rb") as w:
            self.assertEqual(w.getnchannels(),1)
            self.assertTrue(0.5 < w.getnframes()/w.getframerate() < 3)
            self.assertTrue(any(w.readframes(w.getnframes())))

    @patch("main.play")
    @patch("main.WDA")
    @patch("main.wait_until", return_value=True)
    def test_modes(self, wait, client, play):
        for mode in [main.AUTO,main.VOICE,main.REMIND]:
            main.run_job("demo",mode,9999999999,"","","",Event(),Mock())
        main.run_job("start",main.REMIND,9999999999,"","","",Event(),Mock())
        client.assert_not_called()
        play.assert_not_called()
        main.run_job("start",main.VOICE,9999999999,"","","",Event(),Mock())
        play.assert_called_once()
        client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
