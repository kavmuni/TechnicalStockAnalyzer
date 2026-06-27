# Implementation Plan: User Authentication for TechnicalStockAnalyzer

## Overview

Implement a comprehensive user authentication system for the TechnicalStockAnalyzer FastAPI backend. The implementation follows a layered approach: project setup → data models and schema → core auth services → API endpoints → middleware → RBAC → audit logging → property-based and integration tests → API documentation.

All property-based tests use [Hypothesis](https://hypothesis.readthedocs.io/) with a minimum of 100 iterations per property.

## Tasks

- [ ] 1. Project setup and dependency configuration
  - [ ] 1.1 Create project directory structure and install dependencies
    - Create `src/auth/` package with `__init__.py` files
    - Add `requirements.txt` with pinned versions: `fastapi==0.111.0`, `uvicorn==0.29.0`, `sqlalchemy==2.0.30`, `alembic==1.13.1`, `passlib[bcrypt]==1.7.4`, `python-jose[cryptography]==3.3.0`, `python-multipart==0.0.9`, `hypothesis==6.100.1`, `pytest==8.2.0`, `pytest-asyncio==0.23.6`, `httpx==0.27.0`
    - Create `src/auth/config.py` with Pydantic `Settings` class for JWT secret, token TTLs, rate limit configs, and DB URL
    - _Requirements: 2.4, 6.3, 7.3_

  - [ ] 1.2 Set up database connection and Alembic migrations
    - Create `src/auth/database.py` with SQLAlchemy async engine, `AsyncSession` factory, and `get_db` dependency
    - Initialize Alembic (`alembic init alembic`) and configure `alembic/env.py` to use the async engine
    - _Requirements: 1.4, 3.4_

- [ ] 2. Data models and database schema
  - [ ] 2.1 Implement SQLAlchemy ORM models
    - Create `src/auth/models.py` with `User`, `TokenSession`, `ApiKey`, and `AuditLog` ORM classes matching the design schema
    - Add `UserRole` enum (`user`, `analyst`, `admin`) as a Python `enum.Enum` and SQLAlchemy `Enum` column type
    - _Requirements: 1.1, 1.5, 3.1, 5.1, 8.1_

  - [ ] 2.2 Create Alembic migration for initial schema
    - Generate initial migration: `alembic revision --autogenerate -m "initial_auth_schema"`
    - Verify generated SQL matches the design schema (users, token_sessions, api_keys, audit_logs tables with correct indices)
    - _Requirements: 1.1, 3.1, 4.4, 8.1_

  - [ ] 2.3 Implement Pydantic request/response schemas
    - Create `src/auth/schemas.py` with `UserCreate`, `UserResponse`, `LoginRequest`, `Token`, `TokenPayload`, `ApiKeyCreate`, `ApiKeyResponse`, `AuditLogResponse`, `ErrorResponse`, `RateLimitStatus`
    - Add field validators on `UserCreate` for email format and password confirmation
    - _Requirements: 1.2, 1.3, 10.1, 10.2, 10.3, 10.4, 10.5_

- [ ] 3. Core authentication services
  - [ ] 3.1 Implement `PasswordService`
    - Create `src/auth/services/password_service.py`
    - Implement `hash_password(password: str) -> str` using `passlib` with bcrypt
    - Implement `verify_password(password: str, password_hash: str) -> bool`
    - Implement `validate_password_strength(password: str) -> bool` enforcing 12+ chars, uppercase, lowercase, digit, and special character
    - _Requirements: 1.4, 6.1, 6.2, 6.3_

  - [ ]* 3.2 Write property tests for `PasswordService` (Property 1 and Property 2)
    - Create `tests/test_password_service_properties.py`
    - **Property 1: Password Hashing Round-Trip** — `@given(st.text(...))` — for any valid password, `verify_password(pwd, hash_password(pwd))` must return `True`; calling `hash_password` twice on the same input must produce different salted hashes (bcrypt salting), both verifiable
    - **Validates: Requirements 1.4, 6.3**
    - **Property 2: Password Strength Validation** — `@given(st.text(...))` — for any string satisfying all four character-class and length constraints, `validate_password_strength` returns `True`; for any string violating at least one constraint, it returns `False`
    - **Validates: Requirements 6.1, 6.2**

  - [ ] 3.3 Implement `TokenService`
    - Create `src/auth/services/token_service.py`
    - Implement `create_access_token(user_id, username, role, expires_in=3600) -> str` using `python-jose`
    - Implement `create_refresh_token(user_id, username, role, expires_in=604800) -> str`
    - Implement `validate_token(token: str) -> Optional[TokenPayload]` — returns `None` for expired or tampered tokens
    - Implement `store_refresh_token`, `invalidate_refresh_token` interacting with `TokenSession` via `AsyncSession`
    - _Requirements: 2.4, 4.1, 4.2, 4.3, 4.4_

  - [ ]* 3.4 Write property tests for `TokenService` (Property 4 and Property 5)
    - Create `tests/test_token_service_properties.py`
    - **Property 4: JWT Token Validity** — `@given(st.uuids(), st.text(...), st.sampled_from(UserRole))` — for any fresh token, `validate_token` returns original payload; freeze time past expiry and assert `validate_token` returns `None`; flip one byte in token and assert `None`
    - **Validates: Requirements 2.4**
    - **Property 5: Token Session Management** — `@given(...)` — after `invalidate_refresh_token(user_id)`, all previously stored refresh tokens for that user are rejected; refresh produces a new, distinct access token
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4**

  - [ ] 3.5 Implement `ApiKeyService`
    - Create `src/auth/services/api_key_service.py`
    - Implement `create_api_key(user_id, name, permissions, expires_at) -> tuple[ApiKey, str]` — returns ORM object and raw key; store only the hash
    - Implement `validate_api_key(raw_key: str) -> Optional[ApiKey]` — returns `None` if revoked or expired
    - Implement `revoke_api_key(key_id: str, user_id: str) -> None`
    - Implement `list_api_keys(user_id: str) -> list[ApiKey]`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ]* 3.6 Write property tests for `ApiKeyService` (Property 7)
    - Create `tests/test_api_key_service_properties.py`
    - **Property 7: API Key Authentication** — `@given(st.uuids(), st.text(...))` — any freshly created non-expired non-revoked key passes `validate_api_key`; after `revoke_api_key`, the same raw key fails; an arbitrary random string always fails
    - **Validates: Requirements 3.1, 3.3**

- [ ] 4. Checkpoint — core services
  - Ensure `PasswordService`, `TokenService`, and `ApiKeyService` unit and property tests all pass
  - Run `python -m pytest tests/test_password_service_properties.py tests/test_token_service_properties.py tests/test_api_key_service_properties.py -v`
  - Ask the user if questions arise before proceeding.

- [ ] 5. Auth Manager and User Repository
  - [ ] 5.1 Implement `UserRepository` and `TokenRepository`
    - Create `src/auth/repositories/user_repository.py` with async CRUD: `create_user`, `get_by_username`, `get_by_email`, `get_by_id`, `update_user`
    - Create `src/auth/repositories/token_repository.py` with `store_session`, `get_session`, `revoke_all_sessions`
    - Create `src/auth/repositories/api_key_repository.py` with `create`, `get_by_prefix_and_hash`, `list_by_user`, `revoke`
    - _Requirements: 1.1, 1.5, 4.4_

  - [ ]* 5.2 Write property tests for `UserRepository` (Property 3)
    - Create `tests/test_user_repository_properties.py` using an in-memory SQLite async engine
    - **Property 3: User Uniqueness** — `@given(st.lists(st.fixed_dictionaries({...}), min_size=2))` — across any sequence of registration attempts with duplicate usernames/emails, only the first succeeds; each successful registration returns a distinct UUID
    - **Validates: Requirements 1.1, 1.5**

  - [ ] 5.3 Implement `AuthManager`
    - Create `src/auth/auth_manager.py` implementing `AuthManagerInterface` from the design
    - Wire `PasswordService`, `TokenService`, `ApiKeyService`, `UserRepository`, `TokenRepository` via dependency injection
    - Implement `register_user` — validate uniqueness, hash password, persist, return `UserResponse`
    - Implement `authenticate_user` — fetch by username, verify password, create token pair, log audit event
    - Implement `authenticate_api_key` — validate key, load user, create access token, update `last_used_at`
    - Implement `refresh_token` — validate refresh token, issue new access token
    - Implement `invalidate_session` — revoke all sessions for user, invalidate API keys if `change_password`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 3.1, 4.1, 4.3, 6.5_

- [ ] 6. Role-Based Access Control
  - [ ] 6.1 Implement RBAC permission checker
    - Create `src/auth/rbac.py` with `ROLE_PERMISSIONS` dict mapping each `UserRole` to a set of `(method, path_pattern)` tuples
    - Implement `check_permission(user: User, method: str, endpoint: str) -> bool` — admin always returns `True`; other roles checked against permission set
    - _Requirements: 5.1, 5.2, 5.3, 5.5_

  - [ ]* 6.2 Write property tests for RBAC (Property 6)
    - Create `tests/test_rbac_properties.py`
    - **Property 6: Permission Check Invariants** — `@given(st.builds(User, role=st.just(UserRole.ADMIN)), st.text(), st.text())` — admin always returns `True`; `@given(...role=st.just(UserRole.USER)...)` against admin-only endpoints always returns `False`; function is deterministic (same inputs → same output)
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.5**

- [ ] 7. Auth Middleware and Rate Limiter
  - [ ] 7.1 Implement Auth Middleware
    - Create `src/auth/middleware/auth_middleware.py` as a Starlette `BaseHTTPMiddleware`
    - Extract Bearer token from `Authorization` header or `X-API-Key` from custom header
    - Call `TokenService.validate_token` or `ApiKeyService.validate_api_key` as appropriate
    - Attach `request.state.user` and `request.state.auth_method` for downstream handlers
    - Return `401` with standardized `ErrorResponse` JSON for missing or invalid credentials
    - Return `403` with `https_required` for non-HTTPS requests in production mode
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, 9.1, 9.2_

  - [ ] 7.2 Implement Rate Limiter
    - Create `src/auth/middleware/rate_limiter.py` as a Starlette middleware using an in-process sliding window counter (use `asyncio.Lock` + dict for MVP; document Redis upgrade path)
    - Load per-role `RateLimitConfig` from `Settings`
    - Return `429` with `Retry-After` header and `rate_limit_exceeded` error code when limit exceeded
    - Log rate-limit events via `AuditLogRepository`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [ ]* 7.3 Write property tests for Rate Limiter (Property 8)
    - Create `tests/test_rate_limiter_properties.py`
    - **Property 8: Rate Limit Enforcement** — `@given(st.integers(min_value=1, max_value=50), st.integers(min_value=1, max_value=10))` — simulate `limit + extra` requests; assert first `limit` requests return non-429 and all subsequent return 429 with `retry_after` field; assert enforcement is consistent regardless of interleaved users
    - **Validates: Requirements 7.1, 7.2, 7.4**

- [ ] 8. Audit Logging Service
  - [ ] 8.1 Implement `AuditLogRepository` and logging helper
    - Create `src/auth/repositories/audit_log_repository.py` with `log_event(event_type, user_id, source_ip, request_type, success, message)` and `query_logs(filters) -> list[AuditLog]`
    - Create `src/auth/audit.py` with `log_auth_event(...)` convenience wrapper called from `AuthManager` and middleware
    - Persist log entries immediately (no buffering) inside the same request transaction scope
    - _Requirements: 8.1, 8.2, 8.4_

  - [ ]* 8.2 Write property tests for Audit Logging (Property 9)
    - Create `tests/test_audit_log_properties.py`
    - **Property 9: Audit Log Completeness** — `@given(st.booleans(), st.ip_addresses(), st.sampled_from(event_types))` — for any auth event (success or failure), the stored log entry must contain non-null `timestamp`, `source_ip`, `event_type`, `success`, and `request_type`; entries are persisted immediately (query count increases by 1 after each event)
    - **Validates: Requirements 8.1, 8.2**

- [ ] 9. Authentication API endpoints
  - [ ] 9.1 Implement user registration and login endpoints
    - Create `src/auth/routers/auth_router.py` with `APIRouter(prefix="/auth")`
    - `POST /auth/register` — validate `UserCreate`, call `auth_manager.register_user`, return `UserResponse` (201)
    - `POST /auth/login` — validate `LoginRequest`, call `auth_manager.authenticate_user`, return `Token` (200) or 401
    - Return structured `ErrorResponse` for all failure paths with correct status codes
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 2.1, 2.2, 10.1_

  - [ ] 9.2 Implement token management endpoints
    - Add to `auth_router.py`:
    - `POST /auth/refresh` — validate refresh token from body, return new `Token` or 401
    - `POST /auth/logout` — call `auth_manager.invalidate_session` for current user, return 204
    - `POST /auth/change-password` — verify current password, hash new password, call `invalidate_session`, return 200
    - `GET /auth/profile` — return `UserResponse` for authenticated user
    - `POST /auth/request-password-reset` and `POST /auth/reset-password` — generate/consume time-limited reset token (store in `token_sessions` with type=`password_reset`)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 6.4, 6.5, 10.2_

  - [ ] 9.3 Implement API key management endpoints
    - Create `src/auth/routers/api_key_router.py` with `APIRouter(prefix="/api-keys")`
    - `POST /api-keys` — create key, return `ApiKeyResponse` with raw key (only shown once)
    - `GET /api-keys` — list keys for current user (never expose raw key, only prefix)
    - `DELETE /api-keys/{key_id}` — revoke key, return 204
    - _Requirements: 3.2, 3.5_

  - [ ] 9.4 Implement audit log query endpoint
    - Create `src/auth/routers/audit_router.py` with `APIRouter(prefix="/audit")`
    - `GET /audit/logs` — admin-only endpoint, accept query params (`user_id`, `event_type`, `from_date`, `to_date`, `limit`, `offset`), return paginated `AuditLogResponse` list
    - Apply RBAC check; return 403 for non-admin users
    - _Requirements: 8.5, 5.3_

- [ ] 10. Checkpoint — endpoints
  - Ensure all router unit tests and property tests pass
  - Run `python -m pytest tests/ -v --tb=short`
  - Ask the user if questions arise before proceeding.

- [ ] 11. Token format backward compatibility
  - [ ] 11.1 Implement dual-format token validation
    - Create `src/auth/services/token_compat.py` with `validate_token_any_format(token: str) -> Optional[TokenPayload]`
    - Try current format first; fall back to legacy format parser on failure
    - Log usage of legacy format via audit logger with `event_type=legacy_token_used`
    - Return `426` with `upgrade_required` when legacy token is used after configured deprecation date
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5_

  - [ ]* 11.2 Write property tests for token format compatibility (Property 10)
    - Create `tests/test_token_compat_properties.py`
    - **Property 10: Token Format Consistency** — `@given(st.booleans())` — for any token created before the deprecation date, `validate_token_any_format` returns a valid payload; new-format tokens always validate; after the deprecation date, old-format tokens return `None` and trigger `upgrade_required` response code
    - **Validates: Requirements 12.5**

- [ ] 12. FastAPI application wiring
  - [ ] 12.1 Wire all components into the FastAPI application
    - Create `src/auth/app.py` instantiating `FastAPI(title="TechnicalStockAnalyzer Auth", version="1.0.0")`
    - Register `AuthMiddleware`, `RateLimiterMiddleware`, and HTTPS-enforcement middleware via `app.add_middleware`
    - Include all routers: `auth_router`, `api_key_router`, `audit_router`
    - Add startup/shutdown event handlers for DB connection pool
    - _Requirements: 2.1, 3.1, 5.2, 7.1, 9.1, 9.2_

  - [ ] 12.2 Configure OpenAPI documentation
    - Set FastAPI metadata: `description`, `contact`, `license_info`, and `openapi_tags` grouping endpoints by domain
    - Add `SecurityScheme` definitions for `BearerAuth` (JWT) and `ApiKeyAuth` (`X-API-Key` header) in `app.py`
    - Annotate all route functions with `responses=` dict covering 401/403/429 cases for auto-generated docs
    - _Requirements: 11.1, 11.2, 11.3_

- [ ] 13. Integration tests
  - [ ]* 13.1 Write end-to-end authentication flow integration tests
    - Create `tests/integration/test_auth_flows.py` using `httpx.AsyncClient` with `TestClient` against the wired `app`
    - Test: register → login → access protected endpoint → refresh → logout flow
    - Test: register → login → change password → old token rejected
    - Test: register → create API key → use API key → revoke API key → revoked key rejected
    - Test: rate limit — exceed threshold → 429 received with `retry-after`
    - Test: admin queries `/audit/logs`; non-admin receives 403
    - _Requirements: 1.1, 2.1, 3.1, 4.1, 5.3, 7.2, 8.5_

  - [ ]* 13.2 Write security-scenario integration tests
    - Create `tests/integration/test_security.py`
    - Test: tampered JWT rejected with 401 `invalid_token`
    - Test: expired access token rejected; refresh token still works
    - Test: SQL injection attempt in username field returns 400, not 500
    - Test: plain-HTTP request rejected with 403 `https_required` (use test config `REQUIRE_HTTPS=true`)
    - Test: non-existent username and existing-but-wrong-password both return identical 401 response (no enumeration)
    - _Requirements: 9.1, 9.2, 10.1, 10.2_

- [ ] 14. Final checkpoint — full test suite
  - Run complete test suite: `python -m pytest tests/ -v --hypothesis-seed=0`
  - Verify all 10 property tests execute with ≥ 100 examples each
  - Ask the user if questions arise before proceeding.

## Notes

- Sub-tasks marked with `*` are optional and can be skipped for a faster MVP, but all 10 property tests are strongly recommended given the security-critical nature of authentication
- All code follows Python async/await patterns with `asyncio`; synchronous code in services is wrapped appropriately
- Hypothesis settings: use `@settings(max_examples=100)` at minimum; increase to 500 for CI
- JWT signing uses `HS256` algorithm with `SECRET_KEY` from environment; never hardcode secrets
- Database uses async SQLAlchemy 2.0 style; all repository methods are `async def`
- Property tests use in-memory SQLite (`aiosqlite`) for isolation; no real DB required
- Checkpoints at tasks 4, 10, and 14 ensure incremental validation

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["2.1"] },
    { "id": 2, "tasks": ["2.2", "2.3"] },
    { "id": 3, "tasks": ["3.1", "3.3", "3.5"] },
    { "id": 4, "tasks": ["3.2", "3.4", "3.6", "5.1"] },
    { "id": 5, "tasks": ["5.2", "5.3", "6.1"] },
    { "id": 6, "tasks": ["6.2", "7.1", "7.2", "8.1"] },
    { "id": 7, "tasks": ["7.3", "8.2", "9.1"] },
    { "id": 8, "tasks": ["9.2", "9.3", "9.4", "11.1"] },
    { "id": 9, "tasks": ["11.2", "12.1"] },
    { "id": 10, "tasks": ["12.2"] },
    { "id": 11, "tasks": ["13.1", "13.2"] }
  ]
}
```
