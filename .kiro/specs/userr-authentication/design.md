# Design Document: User Authentication for TechnicalStockAnalyzer

## Overview

This design document describes the user authentication system for the TechnicalStockAnalyzer FastAPI application. The system implements comprehensive authentication and authorization to protect API endpoints and ensure only authorized users can access the stock analysis capabilities.

The authentication system supports:
- **User Registration**: Secure registration with password validation
- **JWT-based Authentication**: Session-based authentication using JWT tokens
- **API Key Authentication**: Non-interactive authentication for integrations
- **Role-Based Access Control**: Fine-grained permission management
- **Security Features**: Rate limiting, audit logging, HTTPS enforcement

## Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        WebClient[Web Client]
        ApiClient[API Client]
    end
    
    subgraph "API Gateway"
        AuthMiddleware[Auth Middleware]
        RateLimiter[Rate Limiter]
        Logger[Security Logger]
    end
    
    subgraph "Authentication Service"
        AuthManager[Auth Manager]
        TokenService[Token Service]
        PasswordService[Password Service]
        ApiKeyService[API Key Service]
    end
    
    subgraph "Data Layer"
        UserRepository[User Repository]
        TokenRepository[Token Repository]
        ApiKeyRepository[API Key Repository]
        AuditLogRepository[Audit Log Repository]
    end
    
    subgraph "External Services"
        EmailService[Email Service]
    end
    
    WebClient --> AuthMiddleware
    ApiClient --> AuthMiddleware
    AuthMiddleware --> RateLimiter
    RateLimiter --> Logger
    Logger --> AuthManager
    AuthManager --> TokenService
    AuthManager --> PasswordService
    AuthManager --> ApiKeyService
    AuthManager --> UserRepository
    AuthManager --> TokenRepository
    AuthManager --> ApiKeyRepository
    AuthManager --> AuditLogRepository
    PasswordService --> UserRepository
    TokenService --> TokenRepository
    ApiKeyService --> ApiKeyRepository
    AuthManager --> EmailService
```

### Component Breakdown

| Component | Responsibility |
|-----------|----------------|
| **Auth Middleware** | Validates authentication credentials, extracts user context, attaches to request |
| **Rate Limiter** | Tracks request counts per user/API key, enforces rate limits |
| **Security Logger** | Logs authentication events (success/failure), suspicious activity detection |
| **Auth Manager** | Orchestrates authentication flows, validates credentials, creates sessions |
| **Token Service** | Generates, validates, and manages JWT tokens and refresh tokens |
| **Password Service** | Hashes and validates passwords using bcrypt/Argon2 |
| **API Key Service** | Creates, validates, and manages API keys per user |
| **User Repository** | CRUD operations for user data |
| **Token Repository** | Stores active sessions, supports session invalidation |
| **API Key Repository** | Stores API keys, supports key revocation |
| **Audit Log Repository** | Stores authentication events for auditing |
| **Email Service** | Sends password reset links and security notifications |

## Components and Interfaces

### Authentication API Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/auth/register` | Register a new user | No |
| POST | `/auth/login` | Authenticate and receive JWT tokens | No |
| POST | `/auth/refresh` | Refresh access token using refresh token | Yes (refresh token) |
| POST | `/auth/logout` | Invalidate current session | Yes (access token) |
| POST | `/auth/change-password` | Change user password | Yes (access token) |
| GET | `/auth/profile` | Get current user profile | Yes (access token) |
| POST | `/auth/request-password-reset` | Request password reset email | No |
| POST | `/auth/reset-password` | Reset password with token | No |

### API Key Management Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| POST | `/api-keys` | Create new API key for user | Yes (access token) |
| GET | `/api-keys` | List all API keys for user | Yes (access token) |
| DELETE | `/api-keys/{key_id}` | Revoke an API key | Yes (access token) |

### Audit and Logging Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/audit/logs` | Query authentication logs | Yes (admin role) |

### Data Models

#### User Model

```python
class UserRole(str, Enum):
    USER = "user"
    ANALYST = "analyst"
    ADMIN = "admin"

class User(BaseModel):
    id: str  # UUID
    username: str
    email: str
    password_hash: str
    role: UserRole = UserRole.USER
    is_active: bool = True
    is_mfa_enabled: bool = False
    created_at: datetime
    updated_at: datetime
    last_login_at: Optional[datetime] = None
```

#### Token Model

```python
class TokenType(str, Enum):
    ACCESS = "access"
    REFRESH = "refresh"

class TokenPayload(BaseModel):
    user_id: str
    username: str
    role: UserRole
    token_type: TokenType
    exp: datetime  # Expiration time
    iat: datetime  # Issue time

class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
```

#### API Key Model

```python
class ApiKey(BaseModel):
    id: str  # UUID
    user_id: str
    name: str  # User-friendly name for the key
    key_prefix: str  # First 8 chars of key for identification
    key_hash: str  # Hashed full key for storage
    permissions: List[str] = []  # Specific permissions, empty = all
    created_at: datetime
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    is_revoked: bool = False
```

#### Audit Log Model

```python
class AuditLog(BaseModel):
    id: str  # UUID
    event_type: str  # login_success, login_failed, token_refresh, api_key_used, etc.
    user_id: Optional[str] = None
    username: Optional[str] = None
    source_ip: str
    user_agent: Optional[str] = None
    request_type: str  # login, token_refresh, api_key, etc.
    success: bool
    message: Optional[str] = None
    created_at: datetime
```

#### Rate Limit Model

```python
class RateLimitConfig(BaseModel):
    requests_per_window: int
    window_size_seconds: int
    role: UserRole

class RateLimitStatus(BaseModel):
    current_count: int
    limit: int
    reset_time: datetime
    retry_after_seconds: Optional[int] = None
```

### Interface Definitions

#### AuthManagerInterface

```python
class AuthManagerInterface:
    async def register_user(
        self, 
        username: str, 
        email: str, 
        password: str
    ) -> User:
        """Register a new user with validated credentials."""
        
    async def authenticate_user(
        self, 
        username: str, 
        password: str
    ) -> Optional[Token]:
        """Authenticate user and return tokens if successful."""
        
    async def authenticate_api_key(
        self, 
        api_key: str
    ) -> Optional[Token]:
        """Authenticate using API key."""
        
    async def refresh_token(
        self, 
        refresh_token: str
    ) -> Optional[Token]:
        """Refresh access token using refresh token."""
        
    async def invalidate_session(
        self, 
        user_id: str
    ) -> None:
        """Invalidate all active sessions for a user."""
        
    async def check_permission(
        self, 
        user: User, 
        endpoint: str, 
        method: str
    ) -> bool:
        """Check if user has permission to access endpoint."""
```

#### TokenServiceInterface

```python
class TokenServiceInterface:
    async def create_access_token(
        self, 
        user_id: str, 
        username: str, 
        role: UserRole,
        expires_in: int = 3600
    ) -> str:
        """Create a new access token."""
        
    async def create_refresh_token(
        self, 
        user_id: str, 
        username: str, 
        role: UserRole,
        expires_in: int = 86400 * 7  # 7 days
    ) -> str:
        """Create a new refresh token."""
        
    async def validate_token(
        self, 
        token: str
    ) -> Optional[TokenPayload]:
        """Validate token and return payload if valid."""
        
    async def store_refresh_token(
        self, 
        user_id: str, 
        token_hash: str, 
        expires_at: datetime
    ) -> None:
        """Store refresh token for session tracking."""
        
    async def invalidate_refresh_token(
        self, 
        user_id: str
    ) -> None:
        """Invalidate all refresh tokens for a user."""
```

#### PasswordServiceInterface

```python
class PasswordServiceInterface:
    async def hash_password(
        self, 
        password: str
    ) -> str:
        """Hash password using bcrypt or Argon2."""
        
    async def verify_password(
        self, 
        password: str, 
        password_hash: str
    ) -> bool:
        """Verify password against hash."""
        
    async def validate_password_strength(
        self, 
        password: str
    ) -> bool:
        """Validate password meets security requirements."""
```

## Data Models

### Database Schema

```sql
-- Users table
CREATE TABLE users (
    id UUID PRIMARY KEY,
    username VARCHAR(255) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'user',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMP WITH TIME ZONE
);

-- Token sessions table
CREATE TABLE token_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id),
    refresh_token_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE
);

-- API keys table
CREATE TABLE api_keys (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id),
    name VARCHAR(255) NOT NULL,
    key_prefix VARCHAR(8) NOT NULL,
    key_hash VARCHAR(255) NOT NULL,
    permissions TEXT[],  -- Array of permission strings
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP WITH TIME ZONE,
    last_used_at TIMESTAMP WITH TIME ZONE,
    is_revoked BOOLEAN NOT NULL DEFAULT FALSE
);

-- Audit logs table
CREATE TABLE audit_logs (
    id UUID PRIMARY KEY,
    event_type VARCHAR(100) NOT NULL,
    user_id UUID REFERENCES users(id),
    username VARCHAR(255),
    source_ip INET NOT NULL,
    user_agent TEXT,
    request_type VARCHAR(50) NOT NULL,
    success BOOLEAN NOT NULL,
    message TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property Reflection

After analyzing the acceptance criteria, I identified that PBT is applicable to most authentication logic. The system involves pure functions (token generation, password validation, permission checking) where behavior varies meaningfully with input. Running 100+ iterations will find edge cases in:
- Password validation rules
- Token generation with different inputs
- Permission checking across role combinations
- Rate limit enforcement

### Property 1: Password Hashing Round-Trip

*For any* valid password that meets strength requirements, hashing it twice should produce the same hash, and verifying the original password against the hash should return true.

**Validates: Requirements 1.4, 6.3**

### Property 2: Password Strength Validation

*For any* string that meets the password requirements (12+ characters, uppercase, lowercase, numbers, special characters), the validation function should return true. For any string that fails any requirement, the validation should return false.

**Validates: Requirements 6.1, 6.2**

### Property 3: User Uniqueness

*For any* sequence of user registrations, each successful registration should produce a unique user identifier, and duplicate usernames/emails should be rejected.

**Validates: Requirements 1.1, 1.5**

### Property 4: JWT Token Validity

*For any* valid JWT token that hasn't expired, validation should return the original payload. For expired tokens, validation should return an error. For tampered tokens, validation should return an error.

**Validates: Requirements 2.4**

### Property 5: Token Session Management

*For any* valid refresh token, generating an access token and then refreshing it should produce a new access token. After invalidating all sessions for a user, all previously valid tokens should be rejected.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 6: Permission Check Invariants

*For any* user with role `admin`, permission checks for all endpoints should return true. *For any* user with role `user`, permission checks for admin-only endpoints should return false. Permission checks should be deterministic and consistent.

**Validates: Requirements 5.1, 5.2, 5.3, 5.5**

### Property 7: API Key Authentication

*For any* valid, non-expired, non-revoked API key, authentication should succeed and return appropriate user context. For invalid, expired, or revoked API keys, authentication should fail with 401.

**Validates: Requirements 3.1, 3.3**

### Property 8: Rate Limit Enforcement

*For any* user or API key, when request count exceeds the configured limit within the time window, subsequent requests should be rejected with 429 and include retry-after information. Rate limits should be enforced consistently across all authenticated requests.

**Validates: Requirements 7.1, 7.2, 7.4**

### Property 9: Audit Log Completeness

*For any* authentication event (success or failure), the audit log should include timestamp, user identifier (if available), source IP, and event type. Log entries should be persisted immediately after the event.

**Validates: Requirements 8.1, 8.2**

### Property 10: Token Format Consistency

*For any* token format change, the system should accept both old and new formats during the migration period. Old format tokens should be valid until deprecation, and new format tokens should be fully functional.

**Validates: Requirements 12.5**

## Error Handling

### Authentication Errors

| Status Code | Error Code | Description |
|-------------|------------|-------------|
| 400 | `invalid_request` | Malformed request or missing required fields |
| 401 | `invalid_credentials` | Invalid username or password |
| 401 | `token_expired` | Access token has expired |
| 401 | `invalid_token` | Token is invalid or malformed |
| 401 | `invalid_api_key` | API key is invalid or revoked |
| 403 | `insufficient_permissions` | User lacks required permission |
| 403 | `https_required` | HTTPS is required for authentication |
| 429 | `rate_limit_exceeded` | Request rate limit exceeded |
| 426 | `upgrade_required` | Legacy authentication method deprecated |

### Error Response Format

```json
{
  "error_code": "invalid_credentials",
  "message": "Invalid username or password",
  "request_id": "uuid-here",
  "timestamp": "2024-01-01T00:00:00Z"
}
```

### Security Error Handling

- Never reveal whether a username/email exists in the system (prevent enumeration)
- Log all authentication failures for security auditing
- Implement progressive delays on repeated failures to prevent brute force
- Detect and respond to suspicious activity patterns

## Testing Strategy

### Dual Testing Approach

This system requires both unit tests (specific examples, edge cases, error conditions) and property-based tests (universal properties across all inputs) for comprehensive coverage.

### Property-Based Testing

**Library**: Hypothesis (Python) or fast-check (Node.js - if backend is Node)

**Configuration**: Minimum 100 iterations per property test

**Property Test Examples**:

```python
# Example: Password strength validation property test
from hypothesis import given, strategies as st

@given(password=st.text(min_size=12, max_size=100))
def test_password_validation(password):
    # For any generated password, validation should check:
    # - Contains uppercase, lowercase, numbers, special chars
    # - Returns appropriate validation result
    pass
```

**Tagging Format**: **Feature: userr-authentication, Property {number}: {property_text}**

### Unit Testing

Unit tests should focus on:
- Specific examples that demonstrate correct behavior
- Integration points between components
- Edge cases and error conditions
- Rate limit boundary conditions

### Integration Testing

Integration tests should cover:
- End-to-end authentication flows
- Token generation and validation
- API key creation and revocation
- Role-based access control
- Audit log generation
- Database persistence

### Test Categories

| Test Type | Coverage | Iterations |
|-----------|----------|------------|
| Property Tests | Universal properties | 100+ |
| Unit Tests | Specific examples | 1-10 |
| Integration Tests | System flows | 1-3 |
| Security Tests | Attack scenarios | Varies |

### Security Testing

- SQL injection prevention
- XSS prevention
- CSRF protection
- Token hijacking prevention
- Brute force protection
- Session fixation prevention

### Mock Dependencies

- Database connections (use in-memory DB)
- Email service (mock sends)
- External services (stub responses)
- Clock/time (freeze for deterministic tests)
