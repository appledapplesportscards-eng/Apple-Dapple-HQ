"""Private, loopback-only planning ledger. Independent implementation, no banking API.
Concept references only (no installed/copied third-party code):
https://github.com/actualbudget/actual  (local-first envelopes)
https://github.com/firefly-iii/firefly-iii  (manual recurring ledger)
All personal values reside outside the project in a private per-user SQLite DB.
"""
from pathlib import Path
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
import calendar, csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, stat, threading, time

DB = Path.home()/"Library"/"Application Support"/"Apple Enterprises HQ Private Money"/"planner.sqlite"
LOCK = threading.RLock()
SESSIONS = {}
ATTEMPTS = []
IDLE_SECONDS = 900
ABSOLUTE_SECONDS = 7200
HASH_ROUNDS = 600_000
MONTH_FIELDS = ("cash_in","essential","tax","operating","car","debt_earmarked","inventory_earmarked","savings_earmarked")
SCHEMA = """
CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payments(
  id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, pay_date TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK(amount>0), note TEXT NOT NULL, voided INTEGER NOT NULL DEFAULT 0 CHECK(voided IN(0,1)),
  created_at TEXT NOT NULL, voided_at TEXT
);
CREATE TABLE IF NOT EXISTS months(month TEXT PRIMARY KEY, data TEXT NOT NULL);
"""

def cents(value, field, optional=False):
    if value in (None,""):
        if optional:return None
        raise ValueError(f"{field}: enter an amount")
    if isinstance(value,bool) or not isinstance(value,(str,int,Decimal)):
        raise ValueError(f"{field}: enter dollars and cents")
    value=str(value).strip()
    if not re.fullmatch(r"\d{1,9}(?:\.\d{1,2})?", value):
        raise ValueError(f"{field}: use a nonnegative amount with up to two decimal places")
    return int(Decimal(value)*100)

def integer(n, field, low, high):
    if type(n) is not int or not low <= n <= high:raise ValueError(f"{field}: use an integer {low}–{high}")
    return n

def month_string(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}",value):raise ValueError("Choose a month")
    parsed = date.fromisoformat(value+"-01")
    if not 1900<=parsed.year<=2200:raise ValueError("Choose a month between 1900 and 2200")
    return value

def pay_date(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError("Choose a payment date")
    d=date.fromisoformat(value)
    if d>date.today() or d.year<1900:raise ValueError("Payment date must be a real elapsed date, not a forecast")
    return d.isoformat()

def format_money(x):
    return "" if x is None else f"{Decimal(x)/100:.2f}"

def validate_plan(p):
    start=month_string(p["start_month"])
    debt=cents(p["debt_total"],"Debt")
    installment=cents(p["installment"],"Installment")
    if not 0<installment<=debt:raise ValueError("Debt and installment must be positive; installment cannot exceed debt")
    if (debt+installment-1)//installment>600:raise ValueError("Plan too long")
    d1=integer(p["first_day"],"First payment day",1,28)
    d2=integer(p["second_day"],"Second payment day",1,28)
    if d1>=d2:raise ValueError("First day must precede second day")
    return {"start_month":start,"debt_total":debt,"installment":installment,"first_day":d1,"second_day":d2,
            "car_day":integer(p["car_day"],"Car payment day",1,28),"car_target":cents(p.get("car_target"),"Car payment",optional=True),
            "inventory_target":cents(p["inventory_target"],"Inventory target"),"savings_target":cents(p["savings_target"],"Savings target")}

def _db_mode():
    parent=DB.parent
    parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or (st.st_mode&0o077):
        raise RuntimeError("Private ledger directory permissions must be owner-only.")
    fd=os.open(DB,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise RuntimeError("Private ledger file permissions must be owner-only.")
    finally:os.close(fd)

@contextmanager
def connect():
    _db_mode()
    db=sqlite3.connect(DB,timeout=8)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=DELETE")
        db.executescript(SCHEMA)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:db.close()

def get(db,key,default=None):
    row=db.execute("SELECT value FROM config WHERE key=?",(key,)).fetchone()
    return json.loads(row[0]) if row else default

def put(db,key,value):
    db.execute("INSERT INTO config(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,json.dumps(value,separators=(",",":"))))

def seed(plan):
    """Local administrative initialization only. Never overwrites existing data."""
    validated=validate_plan(plan)
    with LOCK,connect() as db:
        if get(db,"plan") is not None:return False
        put(db,"plan",validated)
        return True

def dates(plan):
    base=date.fromisoformat(plan["start_month"]+"-01")
    remain=plan["debt_total"];out=[];index=0
    while remain:
        month_no=base.year*12+base.month-1+index//2
        yr,mm=divmod(month_no,12)
        day=plan["first_day"] if index%2==0 else plan["second_day"]
        due=date(yr,mm+1,day).isoformat()
        amount=min(remain,plan["installment"]);out.append({"number":index+1,"date":due,"planned":amount})
        remain-=amount;index+=1
    return out

def payments(db,include_void=False):
    q="SELECT id,pay_date,amount,note,voided,created_at,voided_at FROM payments"
    if not include_void:q+=" WHERE voided=0"
    q+=" ORDER BY pay_date,created_at,id"
    return [dict(r) for r in db.execute(q)]

def summary(db,plan):
    pay=payments(db);total=sum(p["amount"] for p in pay)
    remain=total;out=[]
    for row in dates(plan):
        assigned=min(row["planned"],remain)
        remain-=assigned
        out.append({**row,"paid":assigned,"remaining":row["planned"]-assigned,
                    "status":"Paid (allocated)" if assigned==row["planned"] else "Partial" if assigned else "Unpaid"})
    return {"plan":plan,"schedule":out,"payments":payments(db,True),"paid_total":total,
            "balance":plan["debt_total"]-total,"projected_payoff":out[-1]["date"],
            "months":[r[0] for r in db.execute("SELECT month FROM months ORDER BY month")],
            "payment_count":len(pay),"note":"Scheduled amounts and earmarks are estimates, not completed payments. Actual entries allocate oldest instalments first. No bank data, automatic transfers or guarantees."}

def _month_data(p):
    if not isinstance(p,dict):raise ValueError("Scenario inputs must be an object")
    values={k:cents(p.get(k),k.replace("_"," "),optional=True) for k in MONTH_FIELDS}
    for k in ("debt_earmarked","inventory_earmarked","savings_earmarked"):
        if values[k] is None:values[k]=0
    return values

def scenario(db,plan,month,data):
    month_string(month); first=date.fromisoformat(month+"-01")
    last=date(first.year,first.month,calendar.monthrange(first.year,first.month)[1]).isoformat()
    before=sum(p["amount"] for p in payments(db) if p["pay_date"]<first.isoformat())
    current=sum(p["amount"] for p in payments(db) if first.isoformat()<=p["pay_date"]<=last)
    scheduled=sum(r["planned"] for r in dates(plan) if r["date"]<=last)
    remaining_due=max(0,scheduled-before-current)
    month_due=sum(r["planned"] for r in dates(plan) if r["date"].startswith(month))
    # Payment entries are actual ledger outflows; cash_in includes the cash used for
    # them. Essential, operating, tax and car inputs expressly exclude debt payments.
    # Earmarks remain cash allocations, not payments; they must never reduce the debt balance.
    reserved=sum(data[k] for k in ("debt_earmarked","inventory_earmarked","savings_earmarked"))
    data=dict(data)
    if data["car"] is None:data["car"]=plan["car_target"]
    missing=[k for k in ("cash_in","essential","tax","operating","car") if data[k] is None]
    target={"debt":remaining_due,"inventory":plan["inventory_target"],"savings":plan["savings_target"]}
    gap={k:max(0,v-data[k+"_earmarked"]) for k,v in target.items()}
    remaining_after_actual=free_after_earmark=projected=shortfall=None
    if not missing:
        remaining_after_actual=data["cash_in"]-sum(data[k] for k in ("essential","tax","operating","car"))-current
        free_after_earmark=remaining_after_actual-reserved
        # Remaining target beyond earmarks is deducted from *unallocated* cash;
        # funds earmarked above the target remain reserved, never counted twice.
        projected=free_after_earmark-sum(gap.values())
        shortfall=max(0,-projected)
    return {"month":month,"inputs":data,"scheduled_month":month_due,"car_due":month+f"-{plan['car_day']:02d}",
            "debt_paid_this_month":current,"debt_due_remaining_through_month":remaining_due,
            "targets":target,"earmarked_total":reserved,"target_gaps":gap,
            "cash_after_expenses_and_paid_debt":remaining_after_actual,"unallocated_after_earmarks":free_after_earmark,
            "projected_cash_after_targets":projected,"shortfall":shortfall,"missing":missing,
            "assumption":"Cash in includes funds used for recorded payments; essentials/operating exclude car, tax and these cash buckets. Earmarks are separate assumed available allocations, not actual bank balances or paid obligations."}

def _record(db,plan,p):
    if p.get("confirm")!="RECORD ACTUAL PAYMENT":raise ValueError("Confirm the actual payment, not a planned payment")
    amount=cents(p.get("amount"),"Payment")
    if not amount:raise ValueError("Payment must be positive")
    d=pay_date(p.get("pay_date"))
    note=p.get("note","")
    if not isinstance(note,str) or len(note)>160 or any(ord(c)<32 for c in note):raise ValueError("Note: use up to 160 plain characters")
    note=note.strip()
    req=p.get("request_id")
    if not isinstance(req,str) or not re.fullmatch(r"[a-f0-9]{32}",req):raise ValueError("Invalid request identifier")
    old=db.execute("SELECT * FROM payments WHERE request_id=?",(req,)).fetchone()
    if old:
        if (old["pay_date"],old["amount"],old["note"])!=(d,amount,note):raise ValueError("Request identifier already used with different fields")
        if old["voided"]:raise ValueError("That record was voided; create a fresh entry if appropriate")
        return {"status":"Already recorded, not duplicated","id":old["id"]}
    if db.execute("SELECT 1 FROM payments WHERE pay_date=? AND amount=? AND note=? AND voided=0",(d,amount,note)).fetchone():raise ValueError("Matching payment already recorded. Check the ledger before adding another.")
    balance=plan["debt_total"]-sum(r["amount"] for r in payments(db))
    if amount>balance:raise ValueError("Payment exceeds outstanding balance. No entry recorded.")
    uid=secrets.token_hex(16)
    db.execute("INSERT INTO payments(id,request_id,pay_date,amount,note,created_at) VALUES(?,?,?,?,?,?)",
               (uid,req,d,amount,note,datetime.now().isoformat(timespec="seconds")))
    return {"status":"Actual payment recorded locally; no transfer made","id":uid}

def _void(db,p):
    if p.get("confirm")!="VOID LOCAL ENTRY":raise ValueError("Confirm the record correction")
    uid=p.get("id")
    if not isinstance(uid,str) or not re.fullmatch(r"[a-f0-9]{32}",uid):raise ValueError("Invalid record ID")
    changed=db.execute("UPDATE payments SET voided=1,voided_at=? WHERE id=? AND voided=0",(datetime.now().isoformat(timespec="seconds"),uid)).rowcount
    if changed!=1:raise ValueError("Payment entry already voided or missing")
    return {"status":"Local record voided; no reversal or transfer made."}

def _password(passphrase,salt):
    if not isinstance(passphrase,str) or not 14<=len(passphrase)<=256:raise ValueError("Choose a unique owner passphrase of 14–256 characters.")
    return hashlib.pbkdf2_hmac("sha256",passphrase.encode("utf-8"),bytes.fromhex(salt),HASH_ROUNDS).hex()

def _session():
    now=time.monotonic()
    for key,row in list(SESSIONS.items()):
        if now-row["seen"]>IDLE_SECONDS or now-row["created"]>ABSOLUTE_SECONDS:SESSIONS.pop(key,None)
    if len(SESSIONS)>=4:SESSIONS.pop(min(SESSIONS,key=lambda k:SESSIONS[k]["seen"]),None)
    token=secrets.token_urlsafe(32);SESSIONS[token]={"seen":now,"created":now};return token

def _authorized(token):
    if not isinstance(token,str) or len(token)>100:return False
    row=SESSIONS.get(token);now=time.monotonic()
    if not row or now-row["seen"]>IDLE_SECONDS or now-row["created"]>ABSOLUTE_SECONDS:
        SESSIONS.pop(token,None);return False
    row["seen"]=now;return True

def _csv(db,plan):
    out=io.StringIO(newline="")
    w=csv.writer(out,lineterminator="\n");w.writerow(["Record type","Date/month","Description","Planned USD","Actual paid USD","Remaining USD","Status"])
    def safe(s):
        return "'"+s if s.startswith(("=","+","-","@","\t","\r","\n")) else s
    s=summary(db,plan)
    for r in s["schedule"]:
        w.writerow(["Scheduled installment",r["date"],f"Payment {r['number']}",format_money(r["planned"]),format_money(r["paid"]),format_money(r["remaining"]),r["status"]])
    for r in s["payments"]:
        w.writerow(["Actual payment",r["pay_date"],safe(r["note"]),"",format_money(r["amount"]),"","VOID" if r["voided"] else "Recorded"])
    for row in db.execute("SELECT month,data FROM months ORDER BY month"):
        forecast=scenario(db,plan,row["month"],json.loads(row["data"]))
        for key in MONTH_FIELDS:
            w.writerow(["Monthly scenario input",row["month"],key.replace("_"," "),"","","",format_money(forecast["inputs"][key])])
        w.writerow(["Monthly forecast",row["month"],"Projected after targets","","","",format_money(forecast["projected_cash_after_targets"])])
    return {"filename":"private-money-planner.csv","csv":out.getvalue(),"warning":"Sensitive local CSV. Do not upload or share without checking the audience."}

def dispatch(p,session=""):
    """Called only after HQ loopback authorization; this second gate is mandatory.
    Returns safe (HTTP status, JSON). Never log payload/results/session or expose to remote bridges.
    """
    if not isinstance(p,dict):return 400,{"error":"Invalid request"}
    action=p.get("action")
    with LOCK:
        try:
            with connect() as db:
                plan=get(db,"plan")
                verifier=get(db,"owner")
                if action=="status":return 200,{"initialized":plan is not None,"passphrase_set":verifier is not None,"unlocked":_authorized(session)}
                if plan is None:return 409,{"error":"Private planner not initialized on this Mac."}
                if action in ("setup","login"):
                    now=time.monotonic();ATTEMPTS[:]=[x for x in ATTEMPTS if now-x<60]
                    if len(ATTEMPTS)>=5:return 429,{"error":"Too many attempts. Wait one minute."}
                    ATTEMPTS.append(now)
                    passphrase=p.get("passphrase","")
                    if action=="setup":
                        if verifier:return 409,{"error":"Passphrase already configured. Use Unlock."}
                        if p.get("confirm")!="SET UP PRIVATE PLANNER" or p.get("repeat")!=passphrase:raise ValueError("Confirm and repeat your new passphrase")
                        salt=secrets.token_hex(32);put(db,"owner",{"salt":salt,"digest":_password(passphrase,salt)})
                    elif not verifier:return 409,{"error":"Create your private passphrase first."}
                    elif not hmac.compare_digest(_password(passphrase,verifier["salt"]),verifier["digest"]):
                        return 401,{"error":"Unlock unsuccessful."}
                    ATTEMPTS.clear();return 200,{"session":_session(),"status":"Private planner unlocked"}
                if not _authorized(session):return 401,{"error":"Unlock the private planner on this Mac."}
                if action=="logout":
                    SESSIONS.pop(session,None);return 200,{"status":"Locked"}
                if action=="summary":return 200,summary(db,plan)
                if action=="save_targets":
                    if p.get("confirm")!="SAVE MONTHLY TARGETS":raise ValueError("Confirm target changes")
                    for key in ("inventory_target","savings_target","car_target"):
                        plan[key]=cents(p.get(key),key.replace("_"," "),optional=(key=="car_target"))
                    put(db,"plan",plan);return 200,summary(db,plan)
                if action=="record_payment":
                    db.execute("BEGIN IMMEDIATE");return 200,_record(db,plan,p)
                if action=="void_payment":
                    db.execute("BEGIN IMMEDIATE");return 200,_void(db,p)
                if action in ("scenario","load_month","save_month"):
                    month=month_string(p.get("month"))
                    if action=="load_month":
                        row=db.execute("SELECT data FROM months WHERE month=?",(month,)).fetchone()
                        data=json.loads(row[0]) if row else _month_data({})
                    else:data=_month_data(p.get("inputs",{}))
                    if action=="save_month":
                        if p.get("confirm")!="SAVE MONTHLY SCENARIO":raise ValueError("Confirm scenario save")
                        put_data=json.dumps(data,separators=(",",":"))
                        db.execute("INSERT INTO months(month,data) VALUES(?,?) ON CONFLICT(month) DO UPDATE SET data=excluded.data",(month,put_data))
                    return 200,scenario(db,plan,month,data)
                if action=="export":return 200,_csv(db,plan)
                return 400,{"error":"Unknown private planner operation"}
        except (ValueError,KeyError,TypeError,OverflowError) as exc:return 400,{"error":str(exc)}
        except (OSError,RuntimeError,sqlite3.Error):return 503,{"error":"Private local ledger unavailable. Check owner-only file permissions and Mac storage."}
