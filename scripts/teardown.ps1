# =============================================================================
#  InfraMind — Teardown Script
#  .\scripts\teardown.ps1
# =============================================================================
Write-Host "`nTearing down InfraMind testbed..." -ForegroundColor Yellow
kubectl delete namespace inframind-test          --ignore-not-found
kubectl delete clusterrole inframind-reader       --ignore-not-found
kubectl delete clusterrolebinding inframind-reader-binding --ignore-not-found
Write-Host "[OK] Testbed removed.`n" -ForegroundColor Green
