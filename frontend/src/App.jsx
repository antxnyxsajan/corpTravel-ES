import React, { useEffect, useState } from 'react'

const API = 'http://localhost:8000'
let TOKEN = ''
const api = async (path, method = 'GET', body, form) => {
  const r = await fetch(API + path, {
    method,
    headers: { Authorization: TOKEN, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: form || (body ? JSON.stringify(body) : undefined),
  })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || 'Error')
  return j
}

// Which tabs each role sees
const TABS = {
  admin: ['Dashboard', 'Records', 'DSS', 'Knowledge', 'Finance', 'HR', 'Agents'],
  sales: ['Records', 'Knowledge'],
  ops: ['Dashboard', 'Records', 'DSS', 'Knowledge', 'Agents'],
  finance: ['Dashboard', 'Finance'],
  hr: ['HR'],
  management: ['Dashboard', 'Finance', 'Agents'],
  employee: ['Records', 'DSS', 'Knowledge', 'Agents'],
}

export default function App() {
  const [user, setUser] = useState(null)
  const [tab, setTab] = useState('')
  if (!user) return <Login onLogin={(u) => { setUser(u); setTab(TABS[u.role][0]) }} />
  return (
    <>
      <header>
        <b>CorpTravel ERP (prototype)</b>
        <span>{user.username} ({user.role}) <button className="s" onClick={() => setUser(null)}>Logout</button></span>
      </header>
      <nav>{TABS[user.role].map((t) => <button key={t} className={t === tab ? 'on' : ''} onClick={() => setTab(t)}>{t}</button>)}</nav>
      <main>
        {tab === 'Dashboard' && <Dashboard />}
        {tab === 'Records' && <Records role={user.role} />}
        {tab === 'DSS' && <DSS />}
        {tab === 'Knowledge' && <Knowledge />}
        {tab === 'Finance' && <Finance role={user.role} />}
        {tab === 'HR' && <HR />}
        {tab === 'Agents' && <Agents role={user.role} />}
      </main>
    </>
  )
}

function Login({ onLogin }) {
  const [u, setU] = useState('admin'), [p, setP] = useState('pass123'), [err, setErr] = useState('')
  const go = async () => {
    try { const r = await api('/auth/login', 'POST', { username: u, password: p }); TOKEN = r.token; onLogin(r) }
    catch (e) { setErr(e.message) }
  }
  return (
    <main style={{ maxWidth: 380 }}>
      <div className="card">
        <h2>CorpTravel login</h2>
        <input value={u} onChange={(e) => setU(e.target.value)} placeholder="username" /><br />
        <input type="password" value={p} onChange={(e) => setP(e.target.value)} /><br />
        <button className="p" onClick={go}>Login</button> <span className="bad">{err}</span>
        <p style={{ fontSize: 12 }}>Demo users (password pass123): admin, sales, ops, finance, hr, manager, anu (employee)</p>
      </div>
    </main>
  )
}

// ---------- Generic table + add form (BIS)
function Crud({ res, fields, extra }) {
  const [rows, setRows] = useState([]), [form, setForm] = useState({}), [err, setErr] = useState('')
  const load = () => api('/' + res).then(setRows).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [res])
  const add = async () => {
    const body = {}
    fields.forEach((f) => { body[f] = isNaN(form[f]) || form[f] === '' || form[f] == null ? form[f] ?? '' : Number(form[f]) })
    try { await api('/' + res, 'POST', body); setForm({}); setErr(''); load() } catch (e) { setErr(e.message) }
  }
  const del = async (id) => { try { await api(`/${res}/${id}`, 'DELETE'); load() } catch (e) { setErr(e.message) } }
  const cols = rows[0] ? Object.keys(rows[0]).filter((k) => k !== 'content') : ['id', ...fields]
  return (
    <div className="card">
      <h3 style={{ textTransform: 'capitalize' }}>{res}</h3>
      <div>{fields.map((f) => <input key={f} placeholder={f} value={form[f] ?? ''} onChange={(e) => setForm({ ...form, [f]: e.target.value })} />)}
        <button className="p" onClick={add}>Add</button> <span className="bad">{err}</span></div>
      <table><thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}<th></th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}>{cols.map((c) => <td key={c}>{String(r[c])}</td>)}
          <td>{extra && extra(r, load, setErr)}<button className="s" onClick={() => del(r.id)}>Delete</button></td></tr>)}</tbody></table>
    </div>
  )
}

function Records({ role }) {
  const tripActions = (t, load, setErr) => ['admin', 'ops'].includes(role) && (
    <>
      {t.status === 'pending' && <><button className="s" onClick={() => api(`/trips/${t.id}/approve?ok=true`, 'POST').then(load)}>Approve</button>
        <button className="s" onClick={() => api(`/trips/${t.id}/approve?ok=false`, 'POST').then(load)}>Reject</button></>}
      {t.status === 'approved' && <button className="s" onClick={() => api(`/trips/${t.id}/book`, 'POST', { vendor: 'IndiGo', fare: t.estimated_cost * 0.95 }).then(load).catch((e) => setErr(e.message))}>Book</button>}
    </>
  )
  return (
    <>
      {['admin', 'sales', 'ops', 'finance', 'management'].includes(role) && <Crud res="clients" fields={['name', 'industry', 'contract_end']} />}
      {['admin', 'sales', 'ops', 'hr', 'finance', 'management'].includes(role) && <Crud res="employees" fields={['name', 'email', 'client_id']} />}
      <Crud res="policies" fields={['client_id', 'max_flight_fare', 'max_hotel_per_night', 'min_advance_days']} />
      <Crud res="trips" fields={['employee_id', 'client_id', 'origin', 'destination', 'depart_date', 'purpose', 'estimated_cost']} extra={tripActions} />
      {['admin', 'ops', 'finance', 'management'].includes(role) && <Crud res="bookings" fields={['trip_id', 'vendor', 'fare']} />}
    </>
  )
}

// ---------- BI / AI analytics
function Dashboard() {
  const [s, setS] = useState(null), [route, setRoute] = useState('COK-DEL'), [fc, setFc] = useState(null)
  useEffect(() => { api('/analytics/summary').then(setS).catch(() => {}) }, [])
  useEffect(() => { api('/analytics/fare-prediction?route=' + route).then(setFc) }, [route])
  const max = s ? Math.max(...s.spend_per_client.map((c) => c.spend), 1) : 1
  const pts = fc ? fc.curve : []
  const hi = Math.max(...pts.map((p) => p.fare), 1), lo = Math.min(...pts.map((p) => p.fare), 0)
  const xy = pts.map((p, i) => `${20 + i * (360 / Math.max(pts.length - 1, 1))},${130 - ((p.fare - lo) / (hi - lo || 1)) * 110}`).join(' ')
  return (
    <>
      {s && <div className="tiles">
        <div className="tile">Total trips<b>{s.total_trips}</b></div>
        <div className="tile">Pending approvals<b>{s.pending_approvals}</b></div>
        <div className="tile">Policy compliance<b>{s.policy_compliance_pct}%</b></div>
        <div className="tile">Savings<b>₹{s.savings}</b></div></div>}
      {s && <div className="card" style={{ marginTop: 16 }}><h3>Spend per client</h3>
        {s.spend_per_client.map((c) => <div key={c.client}>{c.client}<div className="bar" style={{ width: `${(c.spend / max) * 100}%` }}>₹{c.spend}</div></div>)}</div>}
      <div className="card"><h3>Flight fare prediction (ML model)</h3>
        <select value={route} onChange={(e) => setRoute(e.target.value)}>{['COK-DEL', 'COK-BLR', 'COK-BOM', 'BLR-DEL', 'DEL-BOM', 'COK-MAA'].map((r) => <option key={r}>{r}</option>)}</select>
        {fc && <p><b>{fc.best_time}</b> (fare vs days before departure)</p>}
        <svg width="400" height="150"><polyline fill="none" stroke="#3b7dd8" strokeWidth="2" points={xy} />
          <text x="20" y="146" fontSize="10">45 days ← → 1 day before</text></svg></div>
    </>
  )
}

// ---------- Decision support
function DSS() {
  const [f, setF] = useState({ employee_id: 1, origin: 'COK', destination: 'DEL', days_ahead: 14 }), [r, setR] = useState(null), [err, setErr] = useState('')
  const go = () => api('/dss/recommend', 'POST', { ...f, employee_id: +f.employee_id, days_ahead: +f.days_ahead }).then((x) => { setR(x); setErr('') }).catch((e) => setErr(e.message))
  return (
    <div className="card"><h3>Travel option recommender</h3>
      {['employee_id', 'origin', 'destination', 'days_ahead'].map((k) => <input key={k} placeholder={k} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />)}
      <button className="p" onClick={go}>Recommend</button> <span className="bad">{err}</span>
      {r && <><p>Policy max fare: ₹{r.policy_max_fare} - Recommended: <b className="ok">{r.recommended}</b></p>
        <table><thead><tr><th>Option</th><th>Fare</th><th>Duration (h)</th><th>In policy</th><th>Score (lower=better)</th></tr></thead>
          <tbody>{r.options.map((o) => <tr key={o.option}><td>{o.option}</td><td>₹{o.fare}</td><td>{o.duration_h}</td>
            <td className={o.within_policy ? 'ok' : 'bad'}>{o.within_policy ? 'Yes' : 'No'}</td><td>{o.score ?? '-'}</td></tr>)}</tbody></table></>}
    </div>
  )
}

// ---------- Knowledge management
function Knowledge() {
  const [docs, setDocs] = useState([]), [q, setQ] = useState(''), [hits, setHits] = useState(null)
  const [t, setT] = useState(''), [cat, setCat] = useState('policy'), [file, setFile] = useState(null), [err, setErr] = useState('')
  const load = () => api('/documents').then(setDocs).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  const upload = async () => {
    const fd = new FormData(); fd.append('title', t); fd.append('category', cat); fd.append('file', file)
    try { await api('/documents/upload', 'POST', null, fd); setT(''); load(); setErr('') } catch (e) { setErr(e.message) }
  }
  return (
    <>
      <div className="card"><h3>Search</h3><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. visa" />
        <button className="p" onClick={() => q && api('/documents/search/' + q).then(setHits)}>Search</button>
        {hits && hits.map((h) => <div className="msg" key={h.id}><b>{h.title}</b> [{h.category}]<br />{h.snippet}</div>)}</div>
      <div className="card"><h3>Upload (.txt)</h3>
        <input placeholder="title" value={t} onChange={(e) => setT(e.target.value)} />
        <select value={cat} onChange={(e) => setCat(e.target.value)}><option>policy</option><option>visa</option><option>vendor</option></select>
        <input type="file" onChange={(e) => setFile(e.target.files[0])} /><button className="p" onClick={upload}>Upload</button> <span className="bad">{err}</span></div>
      <div className="card"><h3>Documents you can access</h3>
        <table><thead><tr><th>Title</th><th>Category</th><th>Access</th></tr></thead>
          <tbody>{docs.map((d) => <tr key={d.id}><td>{d.title}</td><td>{d.category}</td><td>{d.role_access}</td></tr>)}</tbody></table></div>
    </>
  )
}

// ---------- Finance
function Finance({ role }) {
  const [p, setP] = useState(null), [inv, setInv] = useState({ client_id: 1, month: new Date().toISOString().slice(0, 7) }), [k, setK] = useState(0), [err, setErr] = useState('')
  useEffect(() => { api('/finance/profit').then(setP).catch(() => {}) }, [k])
  const can = ['admin', 'finance'].includes(role)
  return (
    <>
      {p && <div className="tiles"><div className="tile">Invoiced<b>₹{p.invoiced_total}</b></div><div className="tile">Received<b>₹{p.received}</b></div>
        <div className="tile">Service fees (margin)<b>₹{p.service_fees}</b></div><div className="tile">Vendor payments<b>₹{p.vendor_payments}</b></div></div>}
      {can && <div className="card" style={{ marginTop: 16 }}><h3>Generate monthly invoice</h3>
        <input value={inv.client_id} onChange={(e) => setInv({ ...inv, client_id: e.target.value })} />
        <input value={inv.month} onChange={(e) => setInv({ ...inv, month: e.target.value })} />
        <button className="p" onClick={() => api('/finance/generate-invoice', 'POST', { ...inv, client_id: +inv.client_id }).then(() => setK(k + 1)).catch((e) => setErr(e.message))}>Generate</button> <span className="bad">{err}</span></div>}
      {can && <><Crud key={'i' + k} res="invoices" fields={['client_id', 'month', 'total']}
        extra={(i, load) => i.status === 'unpaid' && <button className="s" onClick={() => api(`/finance/invoices/${i.id}/mark-paid`, 'POST').then(() => { load(); setK(k + 1) })}>Mark paid</button>} />
        <Crud res="vendor-payments" fields={['vendor', 'amount']} /></>}
    </>
  )
}

// ---------- HR
function HR() {
  return (
    <>
      <Crud res="staff" fields={['name', 'designation', 'shift']} />
      <Crud res="attendance" fields={['staff_id', 'day', 'status']} />
      <Crud res="leaves" fields={['staff_id', 'from_date', 'to_date', 'reason']}
        extra={(l, load) => l.status === 'pending' && <>
          <button className="s" onClick={() => api(`/leaves/${l.id}/decide?approve=true`, 'POST').then(load)}>Approve</button>
          <button className="s" onClick={() => api(`/leaves/${l.id}/decide?approve=false`, 'POST').then(load)}>Reject</button></>} />
    </>
  )
}

// ---------- AI agents
function Agents({ role }) {
  const [agent, setAgent] = useState(role === 'employee' ? 'travel' : 'ops'), [m, setM] = useState(''), [log, setLog] = useState([])
  const send = async () => {
    const mine = { who: 'You', text: m }; setM('')
    try { const r = await api('/agent/chat', 'POST', { agent, message: mine.text }); setLog([...log, mine, { who: agent + ' agent', text: r.reply, tool: r.tool }]) }
    catch (e) { setLog([...log, mine, { who: 'error', text: e.message }]) }
  }
  return (
    <div className="card"><h3>AI agents (tools exposed like MCP)</h3>
      <select value={agent} onChange={(e) => setAgent(e.target.value)}><option value="travel">Travel assistant (employees)</option><option value="ops">Operations assistant (staff)</option></select>
      {log.map((l, i) => <div className="msg" key={i}><b>{l.who}:</b> {l.text} {l.tool && <i>(tool: {l.tool})</i>}</div>)}
      <input style={{ width: '60%' }} value={m} onChange={(e) => setM(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder="Try: what is my policy / my trip status / show pending approvals" />
      <button className="p" onClick={send}>Send</button>
      <p style={{ fontSize: 12 }}>A human always approves bookings; agents only read data and suggest.</p></div>
  )
}
