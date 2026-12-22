"""Optional integration check, to be run with the CPP virtual environment.
Uses temporary synthetic data. No real phone, account, worker or upstream HTTP.
"""
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import os
import sys
import json
import unittest

import inventory
BASE=Path(__file__).resolve().parent
if not (BASE/"CP33-CPP-Helper").exists():
    BASE=BASE.parent
sys.path.insert(0,str(BASE/"CP33-CPP-Helper"/"repos"/"RanaRun"))
from webui.app import create_app

BASE_URL=inventory.ORIGIN
ENV="environment_offline.json"
NAME="周日 单日普通票"


class LocalBridge(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)
        Path(ENV).write_text(json.dumps({"cookie":{"offline":"not-a-session"}}),encoding="utf8")
        self.client=create_app().test_client()

    def get(self,path,**params):
        r=self.client.get(path,base_url=BASE_URL,query_string=params)
        self.assertEqual(r.status_code,200)
        return r.json

    def test_ui(self):
        r=self.client.get('/',base_url=BASE_URL)
        self.assertEqual(r.status_code,200)
        self.assertIn('event_id: eventId, sell_start_time_ms: start',r.text)
        self.assertIn("p.get('cp33')",r.text)

    def test_denied(self):
        for host,origin in [(BASE_URL,"https://other.invalid"),("http://other.invalid","http://other.invalid")]:
            self.assertEqual(self.client.get("/api/env/list",base_url=host,headers={"Origin":origin}).status_code,403)
        self.assertEqual(self.client.post("/api/process/create",base_url=BASE_URL,json={}).status_code,403)

    @patch("utils.env2sess.env_to_request_session",return_value=object())
    @patch("utils.ticket.check.get_ticket_type_list")
    def test_connect(self,fake,_):
        fake.return_value={"isSuccess":True,"result":{"ticketTypeList":[
              {"id":498,"ticketName":NAME,"square":"D2","ticketPrice":10800,
               "sellStartTime":1798020000000,"purchaseNum":4}]}}
        with patch.object(inventory,"local_get",self.get):
            self.assertEqual(inventory.summary(),0)
            self.assertEqual(inventory.profiles(),[ENV])
            t=inventory.fetch(ENV)["498"]
            self.assertEqual(t.day,"12月27日")
            self.assertIsNone(t.left)
            self.assertEqual(t.start,"2026-12-23 18:00:00")
            self.assertEqual(fake.call_args.args[1],"7454")
        fake.return_value={"_rate_limited":True}
        r=self.client.get("/api/process/event_tickets",base_url=BASE_URL,
                          query_string={"event_id":"7454","env_file":ENV})
        self.assertEqual(r.status_code,429)


if __name__=="__main__":
    unittest.main()
