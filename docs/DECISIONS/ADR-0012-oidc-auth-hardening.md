# ADR-0012 — OIDC / auth hardening

**Status:** proposed — design only  
**Date:** 2026-12-16  
**Supersedes:** Sandbox `X-Role`/`X-Actor` auth (any non-empty credentials accepted)

**Context:** The sandbox accepts any non-empty `X-Role`/`X-Actor` headers and stores `admin_role=admin` in sessionStorage. Production requires OIDC (OpenID Connect) for operator-scoped access, identity verification, and audit trails.

**Decision:** Add OIDC as the production auth layer, keeping sandbox `X-Role`/`X-Actor` for local dev/testing.

**Auth layers:**

1. **Sandbox (current):** `X-Role` / `X-Actor` headers, any non-empty value, `admin_role=admin` in sessionStorage. No identity verification.
2. **Production (OIDC):** OIDC authorization code flow with PKCE against the operator's IdP (Keycloak, Auth0, Azure AD, etc.). JWT access tokens validated on the backend. Roles/claims mapped to sandbox roles (`conductor`, `driver`, `fleet_manager`, `finance`, `auditor`, `admin`, `operator`).

**Required changes:**

- **Backend:** `require_role()` middleware checks a validated JWT instead of (or in addition to) `X-Role`. Extract `sub` (subject/user ID) and `roles` from JWT claims. `X-Actor` replaced by JWT `sub`.
- **Frontend:** Admin/customer/conductor apps redirect to IdP login instead of the sandbox login page. Store access token + refresh token in secure storage. Attach `Authorization: Bearer <token>` to API calls.
- **Token validation:** Verify JWT signature, issuer, audience, expiry. Reject expired or tampered tokens.
- **Operator scoping:** JWT includes `operator_id` or `tenant_id`; all data queries filtered by operator scope.
- **Auditing:** Every mutation logs `actor_id` from JWT `sub`, not from `X-Actor`.

**Sandbox behavior:** Unchanged — `X-Role`/`X-Actor` still works for local development. OIDC is behind a feature flag / environment variable (`BUS_FLEET_AUTH=oidc`).

**Blocked until:** OIDC provider (Keycloak/Auth0/etc.) available, production deployment configured, TLS termination in place.
