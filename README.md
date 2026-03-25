# InfraMind — AI Infrastructure Monitor

Production-ready app: React + FastAPI + Claude AI.

## Prerequisites
- Node.js 18+  →  https://nodejs.org
- Python 3.11+  →  https://python.org
- Docker Desktop with Kubernetes enabled

## Quick start (Windows PowerShell)

```powershell
cd inframind
.\setup.ps1

# Terminal 1
cd backend
.\venv\Scripts\activate
python main.py

# Terminal 2
cd frontend
npm run dev
```
Open http://localhost:3000

## Enable AI diagnosis
Edit backend/.env:
  ANTHROPIC_API_KEY=sk-ant-...

## Structure
frontend/src/
  components/layout/    Sidebar, Topbar
  components/dashboard/ DashboardPanel, IssueDrawer
  components/config/    ConfigPanel
  store/                Zustand state
  api/                  REST + WebSocket client

backend/
  main.py               FastAPI + all routes
  core/models.py        InfraEvent + EventBus
  core/config_store.py  SQLite config
  agents/k8s_agent.py   Real K8s agent
  agents/mock_agents.py SONiC/Cisco/Linux/Docker mocks
  orchestrator/ai.py    Claude API (diagnose + correlate)

## Connect real infra
K8s:    auto-connects via ~/.kube/config
SONiC:  Config → fill host → replace _poll() with gNMI+Redis
Cisco:  Config → fill host → replace _poll() with NETCONF
Linux:  Config → fill hosts → replace _poll() with SSH+/proc
Docker: Config → fill socket path → replace _poll() with Docker API
