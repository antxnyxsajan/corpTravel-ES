# CorpTravel ERP - basic prototype
Enterprise Systems project (102009/CU801B). Not a finished system; a demo of each module.

## Run
Backend:  cd backend && pip install -r requirements.txt && uvicorn main:app --reload   (http://localhost:8000/docs)
Frontend: cd frontend && npm install && npm run dev                                  (http://localhost:5173)
SQLite is used by default. For PostgreSQL: set DATABASE_URL=postgresql://user:pw@host/db

## Demo logins (password: pass123)
admin, sales, ops, finance, hr, manager, anu (employee)

## Module map
| Abstract module | Prototype |
|---|---|
| Business information system | Login + roles, CRUD for clients, employees, policies, trips, bookings; approve -> book workflow |
| Decision support | POST /dss/recommend: weighted score of fare, duration, departure time, filtered by client policy |
| BI and AI analytics | Dashboard (trips, spend per client, compliance, savings) + scikit-learn fare model (trained on synthetic data) |
| Knowledge management | Upload .txt, categorise, keyword search, role-based visibility |
| Financial information system | Generate monthly invoice from bookings + service fee, mark paid, vendor payments, profit summary |
| HR information system | Staff, attendance, leave request/approve |
| AI agents | /agent/chat: travel + ops assistants calling ERP tool functions (keyword router) |

## Stubbed / future work (say this in the demo)
LangGraph + Amazon Bedrock + real MCP server (tool registry in main.py is the swap point), real fare data,
password hashing (bcrypt) + JWT, Docker, GitHub Actions CI/CD, AWS EC2/S3/Lambda deployment, TOGAF/Zachman docs.

## Suggested demo flow
1. Login as anu (employee): create trip, ask travel agent "what is my policy"
2. Login as ops: approve the trip, run DSS, book it
3. Login as finance: generate invoice, mark paid
4. Login as manager: dashboard + fare prediction
5. Login as hr: approve leave
