import unittest,tempfile,pathlib,sys,csv,io,stat,datetime
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"orchestrator"))
import private_money as m
# Fictional values for QA only. No personal plan values in repository/source ZIP.
PLAN={"start_month":"2025-02","debt_total":"2000","installment":"100","first_day":7,"second_day":23,
      "car_day":6,"car_target":None,"inventory_target":"200","savings_target":"300"}
class MoneyTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.original=m.DB;m.DB=pathlib.Path(self.tmp.name)/"private"/"planner.sqlite"
  m.SESSIONS.clear();m.ATTEMPTS.clear()
  self.assertTrue(m.seed(PLAN))
 def tearDown(self):
  m.DB=self.original;m.SESSIONS.clear();m.ATTEMPTS.clear();self.tmp.cleanup()
 def owner(self):
  r,d=m.dispatch({"action":"setup","passphrase":"Synthetic QA passphrase only!","repeat":"Synthetic QA passphrase only!","confirm":"SET UP PRIVATE PLANNER"})
  self.assertEqual(r,200);return d["session"]
 def call(self,action,t="",**p):return m.dispatch({"action":action,**p},t)
 def test_schedule_and_privacy(self):
  self.assertEqual(self.call("summary")[0],401)
  status=self.call("status")[1];self.assertEqual(set(status),{"initialized","passphrase_set","unlocked"})
  self.assertEqual(stat.S_IMODE(m.DB.stat().st_mode),0o600)
  self.assertEqual(stat.S_IMODE(m.DB.parent.stat().st_mode),0o700)
  t=self.owner();r,s=self.call("summary",t);self.assertEqual(r,200)
  self.assertEqual(len(s["schedule"]),20);self.assertEqual(sum(x["planned"] for x in s["schedule"]),200000)
  self.assertEqual(s["schedule"][0]["date"],"2025-02-07")
  self.assertEqual(s["projected_payoff"],"2025-11-23")
  self.assertEqual(s["balance"],200000);self.assertEqual(s["paid_total"],0)
  self.assertFalse(s["payments"]);self.assertTrue(all(x["status"]=="Unpaid" for x in s["schedule"]))
  self.assertFalse(m.seed({**PLAN,"debt_total":"3000"}))
  self.assertEqual(self.call("logout",t)[0],200)
  self.assertEqual(self.call("export",t)[0],401)
 def test_unlock(self):
  t=self.owner();self.call("logout",t)
  self.assertEqual(self.call("login",passphrase="incorrect passphrase!")[0],401)
  r,d=self.call("login",passphrase="Synthetic QA passphrase only!");self.assertEqual(r,200)
  self.assertEqual(self.call("summary",d["session"])[0],200)
  with m.connect() as db:
   self.assertNotIn("Synthetic QA passphrase only!",str(m.get(db,"owner")))
 def test_record_partial_duplicate_extra_void(self):
  t=self.owner();p={"amount":"25.50","pay_date":"2025-02-03","note":"Synthetic partial","request_id":"1"*32}
  self.assertEqual(self.call("record_payment",t,**p)[0],400)
  p["confirm"]="RECORD ACTUAL PAYMENT"
  r,entry=self.call("record_payment",t,**p);self.assertEqual(r,200)
  self.assertEqual(self.call("record_payment",t,**p)[1]["status"],"Already recorded, not duplicated")
  self.assertEqual(self.call("record_payment",t,**{**p,"request_id":"2"*32})[0],400)
  s=self.call("summary",t)[1];self.assertEqual(s["balance"],197450);self.assertEqual(s["schedule"][0]["paid"],2550);self.assertEqual(s["schedule"][0]["status"],"Partial")
  self.assertEqual(self.call("record_payment",t,**{**p,"amount":"250.00","request_id":"3"*32,"note":"extra"})[0],200)
  s=self.call("summary",t)[1];self.assertEqual(s["schedule"][0]["paid"],10000);self.assertEqual(s["schedule"][1]["paid"],10000);self.assertEqual(s["schedule"][2]["paid"],7550)
  self.assertEqual(self.call("record_payment",t,**{**p,"amount":"9999","request_id":"4"*32})[0],400)
  self.assertEqual(self.call("record_payment",t,**{**p,"pay_date":"2199-12-01","request_id":"5"*32})[0],400)
  self.assertEqual(self.call("void_payment",t,id=entry["id"])[0],400)
  self.assertEqual(self.call("void_payment",t,id=entry["id"],confirm="VOID LOCAL ENTRY")[0],200)
  s=self.call("summary",t)[1];self.assertEqual(s["paid_total"],25000);self.assertEqual(s["balance"],175000);self.assertEqual(s["payment_count"],1);self.assertEqual(len(s["payments"]),2)
 def test_scenarios(self):
  t=self.owner()
  d=self.call("load_month",t,month="2025-02")[1];self.assertIsNone(d["shortfall"])
  self.assertIn("car",d["missing"])
  # $1,000 cash less $400 essentials, $100 tax, $75 operating, $50 car, no actual debt.
  # $375 left; $150 already reserved across three buckets; target gaps $550;
  # scenario shortfall $325. Car amount is separate.
  p={"cash_in":"1000","essential":"400","tax":"100","operating":"75","car":"50","debt_earmarked":"50","inventory_earmarked":"50","savings_earmarked":"50"}
  r,d=self.call("scenario",t,month="2025-02",inputs=p);self.assertEqual(r,200)
  self.assertEqual(d["cash_after_expenses_and_paid_debt"],37500)
  self.assertEqual(d["unallocated_after_earmarks"],22500)
  self.assertEqual(d["target_gaps"],{"debt":15000,"inventory":15000,"savings":25000})
  self.assertEqual(d["shortfall"],32500);self.assertEqual(d["car_due"],"2025-02-06")
  self.assertEqual(self.call("summary",t)[1]["paid_total"],0) # earmarks do not count as payments
  self.assertEqual(self.call("save_month",t,month="2025-02",inputs=p)[0],400)
  self.assertEqual(self.call("save_month",t,month="2025-02",inputs=p,confirm="SAVE MONTHLY SCENARIO")[0],200)
  self.assertEqual(self.call("load_month",t,month="2025-02")[1]["shortfall"],32500)
  r,d=self.call("save_targets",t,inventory_target="100",savings_target="100",car_target="50",confirm="SAVE MONTHLY TARGETS")
  self.assertEqual(r,200);self.assertEqual(d["plan"]["inventory_target"],10000)
  self.assertEqual(self.call("scenario",t,month="2025-02",inputs=p)[1]["shortfall"],2500)
  r,d=self.call("export",t);self.assertEqual(r,200)
  self.assertEqual(len(list(csv.DictReader(io.StringIO(d["csv"])))),29)
 def test_numeric_validation(self):
  t=self.owner()
  for v in ("-1","1e3","NaN","1.001","",True):
   with self.subTest(v=v):
    self.assertEqual(self.call("record_payment",t,amount=v,pay_date="2025-02-03",request_id="6"*32,confirm="RECORD ACTUAL PAYMENT")[0],400)
 def test_rate_and_session(self):
  t=self.owner()
  m.SESSIONS[t]["seen"]-=m.IDLE_SECONDS+1
  self.assertEqual(self.call("summary",t)[0],401)
  for _ in range(5):self.assertEqual(self.call("login",passphrase="incorrect passphrase!")[0],401)
  self.assertEqual(self.call("login",passphrase="incorrect passphrase!")[0],429)
if __name__=="__main__":unittest.main()
