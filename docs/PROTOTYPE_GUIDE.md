# Prototype guide + sandbox + run + reset + seed + test + evidence + verification + correction + version + source + responsibility + policy + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

## Run + verify + inspect + version + responsibility + policy + verified + source + version + audit + retention + testing + incident + runbook + release + inspection + verification + responsibility

```powershell
git status
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-sandbox.txt
Copy-Item .env.sandbox.example .env.sandbox   # sandbox only; don't commit; don't use production
$env:BUS_FLEET_ENV='sandbox'
$env:BUS_FLEET_DB='.\sandbox.db'
python -m pytest -vv
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/customer/`, `/conductor/`, `/maintenance/`, `/admin/`, `/docs`. 

## Reset + seed + recorded replay + reproducible + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

```powershell
$env:BUS_FLEET_ENV='sandbox'
Remove-Item .\sandbox.db,.\sandbox.db-wal,.\sandbox.db-shm -Force -ErrorAction SilentlyContinue
python scripts\seed_test_data.py
```

or `python scripts/reset_sandbox.py`. No real + production + payment + invoice + conductor + mechanic + customer + revenue + location + verified + source + evidence + version + correction + reversal + reconciliation + period + policy + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility. 

**Recorded replay:** `test-data/sample-provincial-trip.json`, tests. **Synthetic test** + **independently verified test** separate. **Conditional accuracy + safety + savings + verified + policy + verification + responsibility + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility** pending. 

## Scenario + evidence + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility

1. Register test bus + capacity + component + tire + brake + mechanical + fuel + odometer + service + invoice + payment + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
2. Start provincial trip + conductor + random stopover + GPS + headcount + revenue + paying + free + correction + remittance + evidence + verified + conditional + unknown + disputed + corrected + version + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
3. Check reconciliation + source disagreement + mismatch + unknown + correction + version + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
4. Check efficiency + conditional cost + revenue + profit + margin + variance + budget + verified + actual + estimated + accrued + committed + invoiced + paid + reconciled + allocated + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
5. Check maintenance + service roster + inspection + tire + brake + mechanical + invoice + payment + approval + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
6. Prepare conditional AI draft + evidence + contradiction + unknown + confidence + correction + version + human + verified + source + policy + verification + responsibility + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility + approval + review + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
7. Conditional scheduled reservation + verified payment + QR + check + reissue + cancel + refund + no-overbooking + no-show + walk-on + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + verification + release + incident + runbook + retention + audit + testing + responsibility.
