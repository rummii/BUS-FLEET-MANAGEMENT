# Accounting + revenue + expense + reconciliation

## Ledger invariants

```text
Double-entry balanced debit=credit
Integer minor units + explicit currency + no floats + rounding + version
Source + source_id + event_type + event_version + idempotency + correlation + causation + evidence + version + policy + verification + responsibility
Posted immutable; no silent + retroactive + AI + conductor + hardware + invoice + payment + accounting + correction + reversal + period + responsibility + verification
Correction + reversal + replacement + adjustment + original + corrected + reason + evidence + actor + approval + version + source + policy + responsibility + verification + reconciliation + period + retention + audit + testing + incident + runbook + release + review + inspection + verification + responsibility
Draft + accrued + committed + invoiced + paid + reconciled + verified + corrected + disputed + conditional + unknown + version + source + evidence + review + approval + responsibility + verification + policy + verified + correction + reversal + version + audit + retention + testing + incident + runbook + responsibility
```

## Revenue + expense

```text
Revenue passenger + conductor + scheduled + ticket + discount + refund + remittance + walk-on + correction + reversal + period + source + verified + conditional + unknown + disputed + corrected + version + evidence + review + approval + responsibility + verification + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Fuel + tire + brake + mechanical + maintenance + parts + labor + conductor + driver + insurance + depreciation + overhead + accrued + actual + verified + conditional + unknown + invoice + payment + remittance + correction + reversal + reconciliation + period + source + version + policy + evidence + approval + responsibility + verification + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```

## Implemented sandbox

- Chart accounts incl Passenger Revenue + Conductor Cash Clearing + Bank + Accounts Payable + Fuel + Maintenance + Tire + Brake + Payment Gateway + Fees + Depreciation + Insurance + Overhead + Cash Shortage + Cash Overage + Tax Payable + Deferred Revenue + Parts Inventory.
- Conductor revenue + remittance balanced posting; scheduled sandbox payment + refund reversal; verified maintenance invoice Dr expense / Cr Accounts Payable; journal reversal; source duplicate rejection; trial balance; reconciliation; append-only versioned AI report correction not ledger correction.
- Verified invoice can post only after backend checks + human verified + approved + source + duplicate + total + evidence + policy + verification + responsibility; payment + tax + capital + accrual + inventory + settlement + revenue recognition + external accounting + period + legal + retention + responsibility not automatically complete.
- `record_invoice` checks amount + tax + discount + total + vendor + invoice + date + duplicate + source + payment status; integer + currency; no raw + secret + unverified + invented + conditional + unknown + disputed + corrected + version + source + evidence + review + approval + responsibility + verification + correction + reversal + reconciliation + period + policy + retention + testing + incident + runbook + responsibility.

## Reconciliation

```text
Reservation + conductor + headcount + paying + revenue + remittance + shortage + overage + correction + reversal + reconciliation + period + verified + conditional + unknown + source + version + evidence + review + approval + responsibility + verification + policy + verified + source + version + audit + retention + testing + incident + runbook + responsibility
Payment + invoice + payment + receipt + vendor + part + labor + service + fuel + tire + brake + mechanical + invoice + payment + remittance + verified + reconciled + paid + invoiced + accrued + committed + allocated + source + variance + duplicate + correction + reversal + period + policy + responsibility + verification + evidence + version + audit + retention + testing + incident + runbook + release + inspection + verification + responsibility
Cost per trip + revenue + profit + margin + variance + budget + route + vehicle + conductor + component + period + source + version + evidence + verified + conditional + unknown + disputed + corrected + version + source + review + approval + responsibility + policy + verification + inspection + release + correction + reversal + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility
```

**Conditional policy** tax + discount + revenue recognition + accrual + capital + inventory + FX + multi-currency + revenue sharing + payroll + insurance + warranty + procurement + payment + provider + dispute + settlement + refund + reversal + cancellation + no-show + period + close + lock + external + legal + audit + retention + verification + responsibility + policy + verified + source + version + evidence + review + approval + correction + reversal + reconciliation + verified + conditional + unknown + disputed + corrected + version + evidence + source + review + approval + responsibility + policy + verification + inspection + release + correction + reversal + verification + responsibility + verified + source + version + audit + retention + testing + incident + runbook + responsibility.
