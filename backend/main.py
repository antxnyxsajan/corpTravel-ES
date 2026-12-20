"""CorpTravel ERP - basic prototype backend (FastAPI + SQLModel).
SQLite by default; set DATABASE_URL=postgresql://... for PostgreSQL.
"""
import base64, hashlib, hmac, json, os, secrets
from datetime import date, datetime
from typing import Optional

import numpy as np
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sklearn.ensemble import GradientBoostingRegressor
from sqlmodel import Field, Session, SQLModel, create_engine, select

_db = os.getenv("DATABASE_URL") or ("sqlite:////tmp/corptravel.db" if os.getenv("VERCEL") else "sqlite:///corptravel.db")
if _db.startswith("postgres://"):
    _db = _db.replace("postgres://", "postgresql://", 1)
engine = create_engine(_db, pool_pre_ping=True)
app = FastAPI(title="CorpTravel ERP (prototype)")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
api_router = APIRouter()


# ---------------------------------------------------------------- models
class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str
    password: str  # sha256 (prototype only)
    role: str  # admin | sales | ops | finance | hr | management | employee
    employee_id: Optional[int] = None

class Client(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    industry: str = ""
    contract_end: str = ""
    service_fee_pct: float = 5.0

class Employee(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    email: str = ""
    client_id: int
    grade: str = "standard"

class Policy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int
    max_flight_fare: float = 8000
    max_hotel_per_night: float = 5000
    flight_class: str = "economy"
    min_advance_days: int = 7

class Trip(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    employee_id: int
    client_id: int
    origin: str
    destination: str
    depart_date: str
    return_date: str = ""
    purpose: str = ""
    estimated_cost: float = 0
    status: str = "pending"  # pending | approved | rejected | booked

class Booking(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    trip_id: int
    vendor: str
    fare: float
    benchmark_fare: float = 0
    booked_on: str = Field(default_factory=lambda: date.today().isoformat())

class Invoice(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int
    month: str  # YYYY-MM
    travel_amount: float = 0
    service_fee: float = 0
    total: float = 0
    status: str = "unpaid"  # unpaid | paid

class VendorPayment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    vendor: str
    amount: float
    status: str = "pending"

class Document(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    category: str = "policy"  # policy | visa | vendor
    role_access: str = "all"  # comma separated roles or "all"
    content: str = ""

class Staff(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    designation: str = ""
    shift: str = "day"

class Attendance(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    staff_id: int
    day: str
    status: str = "present"

class Leave(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    staff_id: int
    from_date: str
    to_date: str
    reason: str = ""
    status: str = "pending"


# ---------------------------------------------------------------- auth
SECRET = os.getenv("SECRET_KEY", "dev-secret-change-me").encode()

def make_token(u):
    payload = base64.urlsafe_b64encode(json.dumps({"u": u.username, "r": u.role, "e": u.employee_id}).encode()).decode()
    return payload + "." + hmac.new(SECRET, payload.encode(), hashlib.sha256).hexdigest()

def read_token(t):
    try:
        payload, sig = t.split(".")
        if not hmac.compare_digest(sig, hmac.new(SECRET, payload.encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(payload))
        return User(username=d["u"], password="", role=d["r"], employee_id=d["e"])
    except Exception:
        return None
h = lambda s: hashlib.sha256(s.encode()).hexdigest()

def get_session():
    with Session(engine) as s:
        yield s

def current_user(authorization: str = Header(default="")) -> User:
    u = read_token(authorization.replace("Bearer ", ""))
    if not u:
        raise HTTPException(401, "Not logged in")
    return u

class LoginIn(BaseModel):
    username: str
    password: str

@api_router.post("/auth/login")
def login(d: LoginIn, s: Session = Depends(get_session)):
    u = s.exec(select(User).where(User.username == d.username, User.password == h(d.password))).first()
    if not u:
        raise HTTPException(401, "Wrong username or password")
    return {"token": make_token(u), "role": u.role, "username": u.username}


# ---------------------------------------------------------------- BIS: generic CRUD with role checks
WRITE = {  # resource -> roles allowed to add/edit/delete
    "clients": ["admin", "sales"], "employees": ["admin", "sales", "ops"],
    "policies": ["admin", "sales"], "trips": ["admin", "ops", "employee"],
    "bookings": ["admin", "ops"], "invoices": ["admin", "finance"],
    "vendor-payments": ["admin", "finance"], "staff": ["admin", "hr"],
    "attendance": ["admin", "hr"], "leaves": ["admin", "hr"], "documents": ["admin", "sales", "ops"],
}
READ_EXTRA = {"trips": ["employee"], "policies": ["employee", "ops"], "clients": ["ops", "finance"],
              "employees": ["hr", "finance"], "bookings": ["finance"], "documents": ["employee", "finance", "hr"]}
MODELS = {"clients": Client, "employees": Employee, "policies": Policy, "trips": Trip, "bookings": Booking,
          "invoices": Invoice, "vendor-payments": VendorPayment, "staff": Staff, "attendance": Attendance,
          "leaves": Leave, "documents": Document}

def can(role, res, write=False):
    if role == "admin":
        return True
    if write:
        return role in WRITE[res]
    return role in WRITE[res] + READ_EXTRA.get(res, []) + ["management"]

def register(res, M):
    @api_router.get(f"/{res}", name=f"list_{res}")
    def list_(u: User = Depends(current_user), s: Session = Depends(get_session)):
        if not can(u.role, res):
            raise HTTPException(403, "Role not allowed")
        rows = s.exec(select(M)).all()
        if res == "trips" and u.role == "employee":
            rows = [r for r in rows if r.employee_id == u.employee_id]
        if res == "documents":
            rows = [r for r in rows if r.role_access == "all" or u.role in r.role_access.split(",") or u.role == "admin"]
        return rows

    @api_router.post(f"/{res}", name=f"create_{res}")
    def create_(item: M, u: User = Depends(current_user), s: Session = Depends(get_session)):
        if not can(u.role, res, True):
            raise HTTPException(403, "Role not allowed")
        item.id = None
        s.add(item); s.commit(); s.refresh(item)
        return item

    @api_router.put(f"/{res}/{{rid}}", name=f"update_{res}")
    def update_(rid: int, item: M, u: User = Depends(current_user), s: Session = Depends(get_session)):
        if not can(u.role, res, True):
            raise HTTPException(403, "Role not allowed")
        row = s.get(M, rid)
        if not row:
            raise HTTPException(404)
        for k, v in item.model_dump(exclude={"id"}).items():
            setattr(row, k, v)
        s.add(row); s.commit(); s.refresh(row)
        return row

    @api_router.delete(f"/{res}/{{rid}}", name=f"delete_{res}")
    def delete_(rid: int, u: User = Depends(current_user), s: Session = Depends(get_session)):
        if not can(u.role, res, True):
            raise HTTPException(403, "Role not allowed")
        row = s.get(M, rid)
        if not row:
            raise HTTPException(404)
        s.delete(row); s.commit()
        return {"deleted": rid}

for r, M in MODELS.items():
    register(r, M)


# ---------------------------------------------------------------- workflow: approve -> book (human in the loop)
@api_router.post("/trips/{tid}/approve")
def approve(tid: int, ok: bool = True, u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "ops", "management"):
        raise HTTPException(403)
    t = s.get(Trip, tid)
    t.status = "approved" if ok else "rejected"
    s.add(t); s.commit(); s.refresh(t)
    return t

class BookIn(BaseModel):
    vendor: str
    fare: float

@api_router.post("/trips/{tid}/book")
def book(tid: int, d: BookIn, u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "ops"):
        raise HTTPException(403)
    t = s.get(Trip, tid)
    if t.status != "approved":
        raise HTTPException(400, "Trip must be approved by a human before booking")
    b = Booking(trip_id=tid, vendor=d.vendor, fare=d.fare, benchmark_fare=max(t.estimated_cost, d.fare))
    t.status = "booked"
    s.add_all([b, t]); s.commit(); s.refresh(b)
    return b


# ---------------------------------------------------------------- Fare prediction model (BI/AI) - synthetic data
ROUTES = {"COK-DEL": 5500, "COK-BLR": 3200, "COK-BOM": 4800, "BLR-DEL": 5200, "DEL-BOM": 4600, "COK-MAA": 3000}
RKEYS = list(ROUTES)
_model = None

def fare_model():
    global _model
    if _model is None:
        rng = np.random.default_rng(1)
        X, y = [], []
        for _ in range(3000):
            r = rng.integers(len(RKEYS)); adv = rng.integers(1, 60); dow = rng.integers(0, 7)
            base = ROUTES[RKEYS[r]]
            price = base * (1.9 - 0.9 * min(adv, 30) / 30 + (0.15 if adv > 45 else 0)) * (1.1 if dow in (4, 6) else 1)
            X.append([r, adv, dow]); y.append(price + rng.normal(0, base * 0.05))
        _model = GradientBoostingRegressor(n_estimators=80).fit(X, y)
    return _model

def predict(route, adv, dow=2):
    return float(fare_model().predict([[RKEYS.index(route), adv, dow]])[0])

@api_router.get("/analytics/fare-prediction")
def fare_prediction(route: str = "COK-DEL", u: User = Depends(current_user)):
    if route not in ROUTES:
        raise HTTPException(400, f"Route must be one of {RKEYS}")
    curve = [{"days_ahead": d, "fare": round(predict(route, d))} for d in range(1, 46, 2)]
    best = min(curve, key=lambda c: c["fare"])
    return {"route": route, "curve": curve, "best_time": f"Book about {best['days_ahead']} days before departure"}

@api_router.get("/analytics/summary")
def summary(u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "management", "ops", "finance"):
        raise HTTPException(403)
    trips, clients = s.exec(select(Trip)).all(), {c.id: c.name for c in s.exec(select(Client)).all()}
    pols = {p.client_id: p for p in s.exec(select(Policy)).all()}
    spend: dict[str, float] = {}
    ok = 0
    for t in trips:
        spend[clients.get(t.client_id, "?")] = spend.get(clients.get(t.client_id, "?"), 0) + t.estimated_cost
        p = pols.get(t.client_id)
        ok += 1 if (not p or t.estimated_cost <= p.max_flight_fare) else 0
    bk = s.exec(select(Booking)).all()
    return {"total_trips": len(trips), "pending_approvals": sum(t.status == "pending" for t in trips),
            "policy_compliance_pct": round(100 * ok / len(trips), 1) if trips else 100,
            "savings": round(sum(max(0, b.benchmark_fare - b.fare) for b in bk)),
            "spend_per_client": [{"client": k, "spend": round(v)} for k, v in spend.items()]}


# ---------------------------------------------------------------- DSS: recommend best option within policy
class DSSIn(BaseModel):
    employee_id: int
    origin: str = "COK"
    destination: str = "DEL"
    days_ahead: int = 14
    w_fare: float = 0.5   # weights for the decision
    w_time: float = 0.3
    w_duration: float = 0.2

@api_router.post("/dss/recommend")
def recommend(d: DSSIn, u: User = Depends(current_user), s: Session = Depends(get_session)):
    emp = s.get(Employee, d.employee_id)
    pol = s.exec(select(Policy).where(Policy.client_id == emp.client_id)).first()
    route = f"{d.origin}-{d.destination}"
    base = predict(route, d.days_ahead) if route in ROUTES else 5000
    # (airline, fare factor, departure hour, duration hrs) - mock vendor options
    opts = [("IndiGo 06:00", 0.95, 6, 2.8), ("Air India 09:30", 1.10, 9.5, 2.7),
            ("Vistara 14:00", 1.20, 14, 2.6), ("IndiGo 19:30 (1 stop)", 0.80, 19.5, 5.5)]
    out = []
    for name, f, hr, dur in opts:
        fare = round(base * f)
        out.append({"option": name, "fare": fare, "depart_hour": hr, "duration_h": dur,
                    "within_policy": fare <= pol.max_flight_fare if pol else True})
    ok = [o for o in out if o["within_policy"]] or out
    nf = lambda v, k: (v[k] - min(o[k] for o in ok)) / ((max(o[k] for o in ok) - min(o[k] for o in ok)) or 1)
    for o in ok:  # lower score = better; business-hours departure preferred
        o["score"] = round(d.w_fare * nf(o, "fare") + d.w_duration * nf(o, "duration_h")
                           + d.w_time * abs(o["depart_hour"] - 9) / 12, 3)
    best = min(ok, key=lambda o: o["score"])
    return {"policy_max_fare": pol.max_flight_fare if pol else None, "options": out, "recommended": best["option"]}


# ---------------------------------------------------------------- Knowledge management
@api_router.post("/documents/upload")
async def upload_doc(title: str = Form(...), category: str = Form("policy"), role_access: str = Form("all"),
                     file: UploadFile = File(...), u: User = Depends(current_user), s: Session = Depends(get_session)):
    if not can(u.role, "documents", True):
        raise HTTPException(403)
    text = (await file.read()).decode("utf-8", errors="ignore")
    d = Document(title=title, category=category, role_access=role_access, content=text)
    s.add(d); s.commit(); s.refresh(d)
    return d

@api_router.get("/documents/search/{q}")
def search_docs(q: str, u: User = Depends(current_user), s: Session = Depends(get_session)):
    ql = q.lower()
    return [{"id": d.id, "title": d.title, "category": d.category,
             "snippet": d.content[max(0, d.content.lower().find(ql) - 40):][:160]}
            for d in s.exec(select(Document)).all()
            if (d.role_access == "all" or u.role in d.role_access.split(",") or u.role == "admin")
            and (ql in d.title.lower() or ql in d.content.lower())]


# ---------------------------------------------------------------- FIS
class InvIn(BaseModel):
    client_id: int
    month: str  # YYYY-MM

@api_router.post("/finance/generate-invoice")
def gen_invoice(d: InvIn, u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "finance"):
        raise HTTPException(403)
    c = s.get(Client, d.client_id)
    tids = [t.id for t in s.exec(select(Trip).where(Trip.client_id == d.client_id)).all()]
    bks = [b for b in s.exec(select(Booking)).all() if b.trip_id in tids and b.booked_on.startswith(d.month)]
    amt = sum(b.fare for b in bks)
    fee = round(amt * c.service_fee_pct / 100, 2)
    inv = Invoice(client_id=d.client_id, month=d.month, travel_amount=amt, service_fee=fee, total=amt + fee)
    s.add(inv); s.commit(); s.refresh(inv)
    return inv

@api_router.post("/finance/invoices/{iid}/mark-paid")
def mark_paid(iid: int, u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "finance"):
        raise HTTPException(403)
    i = s.get(Invoice, iid); i.status = "paid"; s.add(i); s.commit(); s.refresh(i)
    return i

@api_router.get("/finance/profit")
def profit(u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "finance", "management"):
        raise HTTPException(403)
    inv = s.exec(select(Invoice)).all()
    vp = s.exec(select(VendorPayment)).all()
    fees = sum(i.service_fee for i in inv)
    return {"invoiced_total": sum(i.total for i in inv), "received": sum(i.total for i in inv if i.status == "paid"),
            "service_fees": fees, "vendor_payments": sum(v.amount for v in vp),
            "gross_margin": fees}  # CorpTravel earns the service fee; fares are passed through to vendors


# ---------------------------------------------------------------- HRIS
@api_router.post("/leaves/{lid}/decide")
def decide_leave(lid: int, approve: bool = True, u: User = Depends(current_user), s: Session = Depends(get_session)):
    if u.role not in ("admin", "hr"):
        raise HTTPException(403)
    l = s.get(Leave, lid); l.status = "approved" if approve else "rejected"; s.add(l); s.commit(); s.refresh(l)
    return l


# ---------------------------------------------------------------- AI agents (tool registry = what MCP would expose)
def tool_my_trips(s, u, **_):
    return [t.model_dump() for t in s.exec(select(Trip).where(Trip.employee_id == u.employee_id)).all()]

def tool_policy(s, u, **_):
    e = s.get(Employee, u.employee_id)
    return s.exec(select(Policy).where(Policy.client_id == e.client_id)).first()

def tool_pending(s, u, **_):
    return [t.model_dump() for t in s.exec(select(Trip).where(Trip.status == "pending")).all()]

def tool_search(s, u, q="", **_):
    return search_docs(q, u, s)

TOOLS = {"my_trips": tool_my_trips, "policy": tool_policy, "pending_approvals": tool_pending, "search_docs": tool_search}

class ChatIn(BaseModel):
    agent: str  # travel | ops
    message: str

@api_router.post("/agent/chat")
def chat(d: ChatIn, u: User = Depends(current_user), s: Session = Depends(get_session)):
    """Prototype: keyword router calling tools. Swap this function for a LangGraph agent + Amazon Bedrock LLM."""
    m = d.message.lower()
    if d.agent == "travel":
        if "polic" in m or "limit" in m:
            p = TOOLS["policy"](s, u)
            return {"reply": f"Your company policy: max flight fare ₹{p.max_flight_fare:.0f}, hotel ₹{p.max_hotel_per_night:.0f}/night, {p.flight_class} class, book {p.min_advance_days}+ days ahead.", "tool": "policy"}
        if "trip" in m or "status" in m:
            t = TOOLS["my_trips"](s, u)
            return {"reply": "Your trips: " + ("; ".join(f"#{x['id']} {x['origin']}→{x['destination']} ({x['status']})" for x in t) or "none"), "tool": "my_trips"}
        r = TOOLS["search_docs"](s, u, q=m.split()[-1])
        return {"reply": f"I found {len(r)} related document(s): " + ", ".join(x["title"] for x in r) if r else "I can help with: your policy, trip status, or search a topic. A human always approves bookings.", "tool": "search_docs"}
    if u.role not in ("admin", "ops", "management"):
        raise HTTPException(403, "Operations assistant is for staff only")
    if "pending" in m or "approv" in m:
        t = TOOLS["pending_approvals"](s, u)
        return {"reply": f"{len(t)} trip(s) awaiting approval: " + ", ".join(f"#{x['id']} {x['origin']}→{x['destination']}" for x in t), "tool": "pending_approvals"}
    return {"reply": "Try: 'show pending approvals'.", "tool": None}


app.include_router(api_router, prefix="/api")
app.include_router(api_router)


# ---------------------------------------------------------------- seed data
def startup():
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        if s.exec(select(User)).first():
            return
        s.add_all([Client(name="Infosys Demo Ltd", industry="IT", contract_end="2027-03-31"),
                   Client(name="Kerala Spices Co", industry="Export", contract_end="2027-06-30", service_fee_pct=6)])
        s.commit()
        s.add_all([Employee(name="Anu Menon", email="anu@infy.com", client_id=1), Employee(name="Ravi Nair", email="ravi@spices.com", client_id=2),
                   Policy(client_id=1, max_flight_fare=9000), Policy(client_id=2, max_flight_fare=6000, min_advance_days=10),
                   Staff(name="Sneha K", designation="Booking agent"), Staff(name="Joseph P", designation="Accountant", shift="night")])
        s.commit()
        s.add_all([User(username=n, password=h("pass123"), role=r, employee_id=e) for n, r, e in
                   [("admin", "admin", None), ("sales", "sales", None), ("ops", "ops", None), ("finance", "finance", None),
                    ("hr", "hr", None), ("manager", "management", None), ("anu", "employee", 1)]])
        s.add_all([Trip(employee_id=1, client_id=1, origin="COK", destination="DEL", depart_date="2026-12-28", purpose="Client meeting", estimated_cost=6800),
                   Trip(employee_id=1, client_id=1, origin="COK", destination="BOM", depart_date="2027-01-10", purpose="Conference", estimated_cost=9200),
                   Trip(employee_id=2, client_id=2, origin="COK", destination="BLR", depart_date="2027-01-05", purpose="Supplier visit", estimated_cost=3500, status="approved")])
        s.add_all([Document(title="Infosys Travel Policy", category="policy", content="Economy class only. Flights must be booked 7 days ahead. Hotel cap 5000 per night."),
                   Document(title="Schengen Visa Guide", category="visa", content="Apply 15 days before travel. Documents: passport, itinerary, insurance."),
                   Document(title="IndiGo Vendor Agreement", category="vendor", role_access="ops,finance", content="Corporate fare discount 5 percent. Credit period 30 days.")])
        s.add_all([VendorPayment(vendor="IndiGo", amount=45000), Leave(staff_id=1, from_date="2026-12-24", to_date="2026-12-26", reason="Family")])
        s.commit()


@app.get("/api/health")
@app.get("/health")
def health():
    return {"ok": True, "db": engine.url.get_backend_name()}

try:
    startup()
except Exception as e:
    print("DB init failed:", repr(e))
