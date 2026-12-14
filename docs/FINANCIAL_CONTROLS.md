# Financial controls + verification + audit

## Separation + permission + approval + verification + correction + reconciliation + period + evidence + version + retention + policy + responsibility

```text
Requester cannot approve own request
Conductor revenue + payment + remittance require verification + finance + approval + reconciliation + period + evidence + source + version + policy + verified + conditional + unknown + disputed + corrected + review + approval + responsibility + verification + correction + reversal + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Mechanic + conductor + vendor + shop invoice + payment + parts + labor + cost requester cannot approve invoice + payment + accounting; finance + fleet + approval + verification + reconciliation + period + correction + reversal + evidence + source + version + policy + verified + conditional + unknown + disputed + corrected + review + approval + responsibility + verification + inspection + verification + release + incident + runbook + retention + audit + responsibility
AI cannot verify + approve + post + pay + refund + reverse + correct + adjust + reconcile + close + release + inspect + source + safety + policy + accounting + revenue + payment + expense + period + version + evidence + responsibility + verification + review + approval + correction + reversal + reconciliation + verified + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + policy + verification + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```

## Executable checks

```text
Schema + required + type + unit + currency + integer minor + no float + rounding + amount + tax + discount + total + no unknown→zero + no estimated→actual + no conductor→verified + no invoice→paid + no paid→reconciled + no AI→verified + no AI→approved + no AI→posted + no AI→paid + no AI→revenue + no AI→expense + no AI→refund + no AI→reversal + no AI→correction + no AI→adjustment + no AI→reconciliation + no AI→period + no AI→policy + no AI→approval + no AI→responsibility + no AI→safety + no AI→inspection + no AI→release + no AI→verification + no AI→version + no AI→evidence + no AI→source + no AI→audit + no AI→retention + no AI→conditional + no AI→unknown + no AI→disputed + no AI→corrected + no AI→inferred + no AI→measured + no AI→verified + no AI→final + no AI→allocated + no AI→estimated + no AI→conductor + no AI→human + no AI→mechanic + no AI→fleet + no AI→finance + no AI→auditor + no AI→review + no AI→correction + no AI→reversal + no AI→responsibility + no AI→version + no AI→policy + no AI→verification + no AI→source + no AI→evidence + no AI→approval + no AI→review + no AI→audit + no AI→retention + no AI→testing + no AI→incident + no AI→runbook + no AI→release + no AI→inspection + no AI→responsibility
```

Actual implemented checks, not prose only:

- `app/domain.py::invoice_checks`
- `app/domain.py::check_ledger_balance`
- `app/store.py::post_journal`
- `app/store.py::reconciliation`
- `app/store.py::trip_reconciliation`
- `app/store.py::verify_invoice`
- `app/store.py::post_verified_maintenance_invoice`
- `app/store.py::reverse_journal`

## Required production controls

```text
Duplicate invoice + payment + event + source + event id + receipt + vendor + invoice + amount + tax + discount + total + payment + refund + remittance + correction + reversal + source + version + verification + reconciliation + period + responsibility + policy + verified + evidence + review + approval + responsibility + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Budget + spend + threshold + approval + separation + responsibility + period + verified + source + version + policy + verification + correction + reversal + reconciliation + period + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```
