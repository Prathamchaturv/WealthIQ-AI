# Setu Account Aggregator (sandbox) adapter

WealthIQ can fetch bank data through Setu's Account Aggregator (AA) **sandbox**, acting as
the FIU (the app that receives data). The sandbox serves mock bank data from Setu's test
FIPs, so everything imported this way is labelled **Sandbox mock data** in the app and
counted as generated data by the Twin, budgets and the dashboard. No real bank account is
connected, and this adapter has not been run against Setu's live sandbox yet: it was built
from Setu's public documentation and tested with mocked HTTP responses.

Code: `backend/app/services/providers/setu.py`. Tests: `backend/tests/test_setu.py`.

## Flow

1. **Consent.** Connect Account → Setu card → enter a mobile number or AA handle
   (for example `9999999999@onemoney`). The backend calls `POST /consents` with
   `consentDuration`, `vua`, `dataRange`, `context` and `redirectUrl`, and stores the consent
   id. The approval page (`url` in Setu's response) opens in a new tab.
2. **Approve** on Setu's page. Setu's sandbox FIP `setu-fip-2` uses the static OTP `123456`.
3. **Check status.** `GET /consents/{id}`. While the status is `PENDING` nothing is fetched.
   `REJECTED`, `REVOKED`, `EXPIRED` or `PAUSED` close the connection. `ACTIVE` (or `APPROVED`)
   continues.
4. **Data session.** `POST /sessions` with `consentId`, `dataRange` and `format: "json"`, then
   `GET /sessions/{id}` is polled (8 tries, 2 seconds apart) until `COMPLETED` or `PARTIAL`.
5. **Mapping.** Deposit accounts in `fips[].accounts[]` become WealthIQ accounts: display name
   from the account type and the last four digits of `maskedAccNumber`, currency from
   `summary.currency`, balance from `summary.currentBalance`. Each
   `transactions.transaction[]` entry becomes a transaction: `CREDIT` → income,
   `DEBIT` → expense, amount from `amount`, time from `transactionTimestamp` (or
   `valueDate`), description from `narration`. Accounts whose status is not `READY` or
   `DELIVERED` are skipped, as are rows with a bad amount or date. Both shapes shown in
   Setu's docs are accepted (`data.account` and `data.decryptedFI.account`, `FIstatus` and
   `status`).
6. **Import with duplicate detection.** A row is a duplicate if its `txnId` was imported
   before (stored as `setu:<txnId>`) or if a transaction with the same date, amount,
   direction and narration already exists on that account. New rows go through the normal
   categorizer and appear in the Review queue when uncertain. The account's opening
   balance is set so the app shows the same current balance as the sandbox.
7. **Disconnect** revokes the consent (`POST /consents/{id}/revoke`) and deactivates the
   accounts; imported history stays.

API: `POST /api/providers/setu/consents`, then the existing
`POST /api/providers/connections/{id}/refresh` and `.../disconnect`.

## Credentials you need

Create an FIU sandbox product on Setu's Bridge dashboard (https://bridge.setu.co) and copy
these into your `.env` (never commit them; `.env` is git-ignored):

| Setting | Where it comes from |
| --- | --- |
| `SETU_AA_ENABLED=true` | turns the adapter on |
| `SETU_AA_CLIENT_ID` | Bridge → API credentials (client id) |
| `SETU_AA_CLIENT_SECRET` | Bridge → API credentials (client secret) |
| `SETU_AA_PRODUCT_INSTANCE_ID` | Bridge → your AA data product's id (`x-product-instance-id`) |
| `SETU_AA_BASE_URL` | defaults to `https://fiu-sandbox.setu.co` |
| `SETU_AA_REDIRECT_URL` | where Setu sends the user after approval; defaults to `http://localhost:5173/` |

Until all of these are set, the Setu card lists exactly which ones are missing and the
API refuses to start a consent. Credentials are sent only in request headers and never
appear in logs, errors or responses.

## Points to confirm when you get access

Setu's documentation is not consistent on a few details, so these are configurable:

- **Authentication.** Some pages show `x-client-id` / `x-client-secret` headers on every
  call (`SETU_AA_AUTH_MODE=headers`, the default). Others show `Authorization: Bearer
  <token>`. The token endpoint is not documented on the pages read; if your Bridge account
  uses tokens, set `SETU_AA_AUTH_MODE=bearer` and `SETU_AA_TOKEN_URL`. The adapter posts
  `clientID`, `secret` and `grant_type` and reads `access_token`, `accessToken` or
  `data.token` from the reply. Check this against Setu's Postman collection.
- **Path prefix.** Some endpoints are shown under `/v2`. If yours are, set
  `SETU_AA_BASE_URL=https://fiu-sandbox.setu.co/v2`.
- **Consent fields.** The documented request example sends only `consentDuration`, `vua`,
  `dataRange` and `context`. If Setu asks for `fiTypes`, `purpose` or `fetchType` on your
  product, add them in `SetuClient.create_consent`.
- **Webhooks.** Setu can notify the FIU when data is ready (`FI_DATA_READY`). The adapter
  polls instead, so no public callback URL is needed for local development.
- **Sandbox numbers.** New mobile numbers may need whitelisting by the AA partner.
