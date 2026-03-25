# =============================================================================
#  InfraMind — Windows Setup Script
#  Run from the inframind\ folder in PowerShell:
#      .\scripts\setup.ps1
# =============================================================================

$ErrorActionPreference = "Stop"

function OK($msg)   { Write-Host "  [OK] $msg"   -ForegroundColor Green  }
function FAIL($msg) { Write-Host "  [FAIL] $msg" -ForegroundColor Red; exit 1 }
function INFO($msg) { Write-Host "  $msg"         -ForegroundColor Cyan  }
function STEP($msg) { Write-Host "`nStep: $msg"   -ForegroundColor Yellow }

Write-Host ""
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  InfraMind K8s Testbed — Windows Setup"         -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan

# ── 1. Prerequisites ──────────────────────────────────────────────────────────
STEP "Checking prerequisites"

if (-not (Get-Command kubectl -ErrorAction SilentlyContinue)) {
    FAIL "kubectl not found. Enable Kubernetes in Docker Desktop."
}
OK "kubectl found"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    FAIL "Python not found. Install from python.org"
}
$pyver = python --version 2>&1
OK $pyver

# cluster reachable?
$clusterOut = kubectl cluster-info 2>&1
if ($LASTEXITCODE -ne 0) {
    FAIL "Cannot reach cluster. Start Docker Desktop and enable Kubernetes."
}
OK "Cluster reachable"

$ctx = kubectl config current-context 2>&1
OK "Current context: $ctx"

# ── 2. Python dependencies ────────────────────────────────────────────────────
STEP "Installing Python dependencies"
pip install kubernetes --quiet
if ($LASTEXITCODE -ne 0) { FAIL "pip install kubernetes failed" }
OK "kubernetes package installed"

# ── 3. Apply manifests ────────────────────────────────────────────────────────
STEP "Applying K8s manifests (RBAC + 10 test pods)"

# dry-run first
kubectl apply -f k8s/testbed.yaml --dry-run=client -q 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { FAIL "Manifest dry-run failed. Check k8s/testbed.yaml" }

kubectl apply -f k8s/testbed.yaml
if ($LASTEXITCODE -ne 0) { FAIL "kubectl apply failed" }
OK "Manifests applied"

# ── 4. Wait for pods ──────────────────────────────────────────────────────────
STEP "Waiting 25s for pods to initialise..."
Start-Sleep -Seconds 25

Write-Host ""
INFO "Pod status in inframind-test:"
kubectl get pods -n inframind-test -o wide
Write-Host ""

# ── 5. Verify RBAC ────────────────────────────────────────────────────────────
STEP "Verifying RBAC permissions"

$canList  = kubectl auth can-i list  pods   --as=system:serviceaccount:inframind-test:inframind-agent 2>&1
$canWatch = kubectl auth can-i watch events --as=system:serviceaccount:inframind-test:inframind-agent 2>&1
$canNodes = kubectl auth can-i list  nodes  --as=system:serviceaccount:inframind-test:inframind-agent 2>&1

if ($canList  -eq "yes") { OK "SA can list pods"   } else { Write-Host "  [WARN] list pods: $canList"   -ForegroundColor Yellow }
if ($canWatch -eq "yes") { OK "SA can watch events" } else { Write-Host "  [WARN] watch events: $canWatch" -ForegroundColor Yellow }
if ($canNodes -eq "yes") { OK "SA can list nodes"   } else { Write-Host "  [WARN] list nodes: $canNodes"   -ForegroundColor Yellow }

# ── 6. Python connection smoke-test ───────────────────────────────────────────
STEP "Python connection smoke-test"

$pyTest = @"
import sys
sys.path.insert(0,'.')
from kubernetes import client, config
try:
    config.load_kube_config()
    v1 = client.CoreV1Api()
    ns = [n.metadata.name for n in v1.list_namespace().items]
    print('  Namespaces: ' + ', '.join(ns))
    pods = v1.list_namespaced_pod('inframind-test')
    print(f'  Pods in inframind-test: {len(pods.items)}')
    print('  PASS')
except Exception as e:
    print(f'  FAIL: {e}')
    sys.exit(1)
"@

python -c $pyTest
if ($LASTEXITCODE -ne 0) { FAIL "Python K8s connection test failed" }

# ── 7. Install metrics-server (optional but recommended) ─────────────────────
STEP "Installing metrics-server (for Stream 4 — CPU/memory metrics)"
INFO "Applying metrics-server..."
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml 2>&1 | Out-Null

INFO "Patching for local Docker Desktop (disable TLS verify)..."
kubectl patch deployment metrics-server -n kube-system `
  --type='json' `
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' `
  2>&1 | Out-Null

OK "metrics-server installed (may take 60s to become ready)"

# ── Done ──────────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "================================================" -ForegroundColor Green
Write-Host "  Setup complete!" -ForegroundColor Green
Write-Host "================================================" -ForegroundColor Green
Write-Host ""
Write-Host "  Run the E2E testbed:"                                -ForegroundColor Cyan
Write-Host "    python tests\run_e2e.py"                           -ForegroundColor White
Write-Host ""
Write-Host "  Watch pods (second terminal):"                       -ForegroundColor Cyan
Write-Host "    kubectl get pods -n inframind-test --watch"        -ForegroundColor White
Write-Host ""
Write-Host "  Watch raw K8s events (third terminal):"              -ForegroundColor Cyan
Write-Host "    kubectl get events -n inframind-test --sort-by=.lastTimestamp -w" -ForegroundColor White
Write-Host ""
Write-Host "  Cleanup when done:"                                  -ForegroundColor Cyan
Write-Host "    .\scripts\teardown.ps1"                            -ForegroundColor White
Write-Host ""
