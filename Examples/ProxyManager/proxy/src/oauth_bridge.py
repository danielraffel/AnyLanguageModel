"""
OAuth Bridge for AI Gateway

Handles OAuth authentication flows for Anthropic, OpenAI, and Google providers.
Acts as a bridge between iOS clients (which can't run localhost servers) and
OAuth providers by managing the browser-based OAuth flow on the proxy server.

OAuth Flow:
1. iOS app → POST /oauth/start/{provider} → Proxy opens browser
2. User authorizes in browser
3. Browser → GET /oauth/callback/{provider} → Proxy exchanges code for tokens
4. iOS app polls GET /oauth/status/{session_id} → Returns tokens when ready
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import urllib.parse
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Dict, Optional

import requests
from aiohttp import web

# Configure logging
logger = logging.getLogger(__name__)

# Create RouteTableDef for OAuth routes
oauth_routes = web.RouteTableDef()


class OAuthStatus(str, Enum):
    """OAuth session status"""
    PENDING = "pending"
    SUCCESS = "success"
    ERROR = "error"


@dataclass
class OAuthConfig:
    """OAuth provider configuration"""
    provider: str
    client_id: str
    client_secret: Optional[str]
    auth_url: str
    token_url: str
    callback_url: str
    callback_port: int
    scopes: list[str]
    requires_pkce: bool


@dataclass
class OAuthSession:
    """OAuth session state"""
    session_id: str
    provider: str
    code_verifier: Optional[str]
    code_challenge: Optional[str]
    state: str
    authorization_url: Optional[str] = None
    status: OAuthStatus = OAuthStatus.PENDING
    tokens: Optional[Dict] = None
    error_message: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self):
        """Convert to dictionary for JSON response"""
        return {
            "session_id": self.session_id,
            "provider": self.provider,
            "status": self.status.value,
            "authorization_url": self.authorization_url,
            "tokens": self.tokens,
            "error_message": self.error_message
        }


# OAuth provider configurations
OAUTH_CONFIGS = {
    "anthropic": OAuthConfig(
        provider="anthropic",
        client_id="9d1c250a-e61b-44d9-88ed-5944d1962f5e",  # Claude Code client
        client_secret=None,  # Public client
        auth_url="https://claude.ai/oauth/authorize",
        token_url="https://console.anthropic.com/v1/oauth/token",
        callback_url="http://localhost:52819/callback",
        callback_port=52819,
        scopes=["org:create_api_key", "user:profile", "user:inference"],
        requires_pkce=True
    ),
    "openai": OAuthConfig(
        provider="openai",
        client_id="app_EMoamEEZ73f0CkXaXp7hrann",  # Codex client
        client_secret=None,  # Public client
        auth_url="https://auth.openai.com/oauth/authorize",  # Use simpler endpoint
        token_url="https://auth.openai.com/oauth/token",
        callback_url="http://localhost:1455/auth/callback",
        callback_port=1455,
        scopes=["openid", "email", "profile", "offline_access"],
        requires_pkce=True
    ),
    "google": OAuthConfig(
        provider="google",
        client_id="681255809395-oo8ft2oprdrnp9e3aqf6av3hmdib135j.apps.googleusercontent.com",
        client_secret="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",
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        callback_url="http://localhost:8085/oauth2callback",
        callback_port=8085,
        scopes=["https://www.googleapis.com/auth/cloud-platform", "https://www.googleapis.com/auth/userinfo.email", "https://www.googleapis.com/auth/userinfo.profile"],
        requires_pkce=False  # Google uses client_secret instead
    ),
}

# In-memory session storage (sessions expire after 10 minutes)
oauth_sessions: Dict[str, OAuthSession] = {}
SESSION_EXPIRY = timedelta(minutes=10)


# ============================================================================
# PKCE Generation
# ============================================================================

def generate_pkce() -> tuple[str, str]:
    """
    Generate PKCE code verifier and challenge for OAuth 2.0.

    Returns:
        Tuple of (code_verifier, code_challenge)

    Reference: RFC 7636 - Proof Key for Code Exchange
    """
    # Generate cryptographically random code_verifier (128 bytes recommended)
    code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(96)).decode('utf-8').rstrip('=')

    # Calculate code_challenge = BASE64URL(SHA256(code_verifier))
    challenge_bytes = hashlib.sha256(code_verifier.encode('utf-8')).digest()
    code_challenge = base64.urlsafe_b64encode(challenge_bytes).decode('utf-8').rstrip('=')

    return code_verifier, code_challenge


def generate_state() -> str:
    """Generate random state parameter for CSRF protection"""
    return secrets.token_urlsafe(32)


def generate_session_id() -> str:
    """Generate unique session ID"""
    return secrets.token_urlsafe(32)


# ============================================================================
# OAuth Callback Server
# ============================================================================

class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """HTTP handler for OAuth callbacks"""

    # Class variable to store session context
    session: Optional[OAuthSession] = None
    config: Optional[OAuthConfig] = None

    def do_GET(self):
        """Handle OAuth callback GET request"""
        try:
            # Parse query parameters
            parsed_url = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed_url.query)

            # Extract code and state
            code = params.get('code', [None])[0]
            state = params.get('state', [None])[0]
            error = params.get('error', [None])[0]

            if error:
                # OAuth error from provider
                error_description = params.get('error_description', ['Unknown error'])[0]
                self._handle_error(f"{error}: {error_description}")
                return

            if not code or not state:
                self._handle_error("Missing code or state parameter")
                return

            # Verify state matches (CSRF protection)
            if state != self.session.state:
                self._handle_error("State mismatch - possible CSRF attack")
                return

            # Exchange authorization code for tokens
            self._exchange_code_for_tokens(code)

        except Exception as e:
            logger.exception("Error in OAuth callback handler")
            self._handle_error(str(e))

    def _exchange_code_for_tokens(self, code: str):
        """Exchange authorization code for access/refresh tokens"""
        try:
            # Prepare token request
            token_data = {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.config.callback_url,
                "client_id": self.config.client_id,
            }

            # Add PKCE verifier if required
            if self.config.requires_pkce:
                token_data["code_verifier"] = self.session.code_verifier

            # Add client secret if available (confidential clients)
            if self.config.client_secret:
                token_data["client_secret"] = self.config.client_secret

            # Add state for Anthropic
            if self.config.provider == "anthropic":
                token_data["state"] = self.session.state

            logger.info(f"Exchanging code for tokens at {self.config.token_url}")

            # Google uses form-urlencoded, others use JSON
            if self.config.provider == "google":
                # Make token request with form encoding
                response = requests.post(
                    self.config.token_url,
                    data=token_data,  # form-urlencoded
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=30,
                    verify=False  # Disable SSL verification for proxy/debugging tools
                )
            else:
                # Make token request with JSON
                # Note: verify=False disables SSL verification for development/testing
                # This is needed when using debugging proxies (Charles, mitmproxy, etc.)
                response = requests.post(
                    self.config.token_url,
                    json=token_data,  # JSON encoding
                    headers={"Content-Type": "application/json"},
                    timeout=30,
                    verify=False  # Disable SSL verification for proxy/debugging tools
                )

            if response.status_code != 200:
                error_msg = f"Token exchange failed: {response.status_code} - {response.text}"
                logger.error(error_msg)
                self._handle_error(error_msg)
                return

            # Parse tokens
            tokens = response.json()
            logger.info(f"Successfully obtained tokens for {self.config.provider}")

            # Update session with tokens
            self.session.tokens = tokens
            self.session.status = OAuthStatus.SUCCESS

            # Show success page
            self._send_success_page()

        except requests.RequestException as e:
            logger.exception("Token exchange request failed")
            self._handle_error(f"Token exchange failed: {str(e)}")
        except Exception as e:
            logger.exception("Error during token exchange")
            self._handle_error(str(e))

    def _handle_error(self, error_message: str):
        """Handle OAuth error"""
        logger.error(f"OAuth error: {error_message}")
        self.session.status = OAuthStatus.ERROR
        self.session.error_message = error_message
        self._send_error_page(error_message)

    def _send_success_page(self):
        """Send success HTML page"""
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Authentication Successful</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    min-height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                }}
                .container {{
                    background: white;
                    border-radius: 16px;
                    padding: 48px;
                    text-align: center;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    max-width: 400px;
                }}
                .checkmark {{
                    width: 80px;
                    height: 80px;
                    border-radius: 50%;
                    display: block;
                    margin: 0 auto 24px;
                    background: #4CAF50;
                    position: relative;
                }}
                .checkmark::after {{
                    content: '✓';
                    font-size: 50px;
                    color: white;
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    transform: translate(-50%, -50%);
                }}
                h1 {{
                    font-size: 28px;
                    margin: 0 0 16px 0;
                    color: #333;
                }}
                p {{
                    color: #666;
                    margin: 0 0 24px 0;
                    line-height: 1.6;
                }}
                .close-button {{
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 12px 32px;
                    border-radius: 8px;
                    font-size: 16px;
                    font-weight: 600;
                    cursor: pointer;
                }}
                .close-button:hover {{
                    background: #5568d3;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="checkmark"></div>
                <h1>Authentication Successful!</h1>
                <p>Your account has been connected to AI Gateway.</p>
                <button class="close-button" onclick="window.close()">
                    You can now close this window
                </button>
            </div>
        </body>
        </html>
        """
        self._send_html_response(200, html)

    def _send_error_page(self, error_message: str):
        """Send error HTML page"""
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>Authentication Failed</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    min-height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
                }}
                .container {{
                    background: white;
                    border-radius: 16px;
                    padding: 48px;
                    text-align: center;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    max-width: 400px;
                }}
                .error-icon {{
                    width: 80px;
                    height: 80px;
                    border-radius: 50%;
                    display: block;
                    margin: 0 auto 24px;
                    background: #f44336;
                    position: relative;
                }}
                .error-icon::after {{
                    content: '✕';
                    font-size: 50px;
                    color: white;
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    transform: translate(-50%, -50%);
                }}
                h1 {{
                    font-size: 28px;
                    margin: 0 0 16px 0;
                    color: #333;
                }}
                p {{
                    color: #666;
                    margin: 0 0 8px 0;
                    line-height: 1.6;
                }}
                .error-details {{
                    background: #f5f5f5;
                    padding: 12px;
                    border-radius: 8px;
                    font-size: 14px;
                    color: #d32f2f;
                    margin: 16px 0 24px 0;
                    word-break: break-word;
                }}
                .close-button {{
                    background: #f44336;
                    color: white;
                    border: none;
                    padding: 12px 32px;
                    border-radius: 8px;
                    font-size: 16px;
                    font-weight: 600;
                    cursor: pointer;
                }}
                .close-button:hover {{
                    background: #d32f2f;
                }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="error-icon"></div>
                <h1>Authentication Failed</h1>
                <p>We couldn't connect your account.</p>
                <div class="error-details">{error_message}</div>
                <button class="close-button" onclick="window.close()">
                    Close this window
                </button>
            </div>
        </body>
        </html>
        """
        self._send_html_response(400, html)

    def _send_html_response(self, status_code: int, html: str):
        """Send HTML response"""
        self.send_response(status_code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(html)))
        self.end_headers()
        self.wfile.write(html.encode('utf-8'))

    def log_message(self, format, *args):
        """Override to use logger instead of stderr"""
        logger.info(format % args)


def run_callback_server(session: OAuthSession, config: OAuthConfig, timeout: int = 300):
    """
    Run localhost HTTP server to receive OAuth callback.

    Args:
        session: OAuth session object
        config: OAuth provider configuration
        timeout: Server timeout in seconds (default: 5 minutes)
    """
    # Set session context in handler class
    OAuthCallbackHandler.session = session
    OAuthCallbackHandler.config = config

    # Create HTTP server
    server = HTTPServer(('localhost', config.callback_port), OAuthCallbackHandler)
    server.timeout = timeout

    logger.info(f"Starting OAuth callback server on {config.callback_url}")

    # Handle one request (the OAuth callback), then shutdown
    try:
        server.handle_request()
    except Exception as e:
        logger.exception("Error in callback server")
        session.status = OAuthStatus.ERROR
        session.error_message = f"Callback server error: {str(e)}"
    finally:
        server.server_close()
        logger.info("OAuth callback server shut down")


# ============================================================================
# OAuth Flow Functions
# ============================================================================

def start_oauth_flow(provider: str) -> OAuthSession:
    """
    Start OAuth flow for provider.

    Args:
        provider: Provider name (anthropic, openai, google)

    Returns:
        OAuthSession object with session_id for polling

    Raises:
        ValueError: If provider not supported
    """
    # Validate provider
    if provider not in OAUTH_CONFIGS:
        raise ValueError(f"Provider '{provider}' not supported for OAuth")

    config = OAUTH_CONFIGS[provider]

    # Generate session ID
    session_id = generate_session_id()

    # Generate PKCE if required
    code_verifier = None
    code_challenge = None
    if config.requires_pkce:
        code_verifier, code_challenge = generate_pkce()

    # Generate state for CSRF protection
    state = generate_state()

    # Create session
    session = OAuthSession(
        session_id=session_id,
        provider=provider,
        code_verifier=code_verifier,
        code_challenge=code_challenge,
        state=state
    )

    # Store session
    oauth_sessions[session_id] = session

    # Build authorization URL
    auth_params = {
        "client_id": config.client_id,
        "redirect_uri": config.callback_url,
        "response_type": "code",
        "state": state,
        "scope": " ".join(config.scopes)
    }

    # Add PKCE challenge if required
    if config.requires_pkce:
        auth_params["code_challenge"] = code_challenge
        auth_params["code_challenge_method"] = "S256"

    # Add provider-specific parameters
    if provider == "openai":
        auth_params["prompt"] = "login"
        auth_params["codex_cli_simplified_flow"] = "true"
        auth_params["id_token_add_organizations"] = "true"

    auth_url = f"{config.auth_url}?{urllib.parse.urlencode(auth_params)}"

    # Store authorization URL in session
    session.authorization_url = auth_url

    logger.info(f"Starting OAuth flow for {provider}")
    logger.info(f"Session ID: {session_id}")
    logger.info(f"Authorization URL: {auth_url}")

    # Start callback server in background thread
    server_thread = threading.Thread(
        target=run_callback_server,
        args=(session, config),
        daemon=True
    )
    server_thread.start()

    # Give server time to start
    import time
    time.sleep(0.5)

    # NOTE: Client is responsible for opening the authorization URL
    # This allows mobile apps to open URLs in their own browser
    # Desktop clients can still call webbrowser.open() if needed

    return session


def get_oauth_status(session_id: str) -> Optional[OAuthSession]:
    """
    Get OAuth session status (for polling).

    Args:
        session_id: Session ID from start_oauth_flow

    Returns:
        OAuthSession object or None if not found
    """
    # Clean up expired sessions
    now = datetime.now()
    expired_sessions = [
        sid for sid, sess in oauth_sessions.items()
        if now - sess.created_at > SESSION_EXPIRY
    ]
    for sid in expired_sessions:
        logger.info(f"Removing expired session: {sid}")
        del oauth_sessions[sid]

    return oauth_sessions.get(session_id)


def revoke_oauth_session(session_id: str) -> bool:
    """
    Revoke/delete OAuth session.

    Args:
        session_id: Session ID to revoke

    Returns:
        True if session was found and revoked, False otherwise
    """
    if session_id in oauth_sessions:
        del oauth_sessions[session_id]
        logger.info(f"Revoked OAuth session: {session_id}")
        return True
    return False


# ============================================================================
# aiohttp Endpoints
# ============================================================================

@oauth_routes.post('/oauth/start/{provider}')
async def oauth_start(request: web.Request):
    """
    Start OAuth flow for provider.

    POST /oauth/start/anthropic
    POST /oauth/start/openai
    POST /oauth/start/google

    Response:
    {
        "session_id": "abc123...",
        "status": "pending",
        "message": "Browser opened for authentication"
    }
    """
    try:
        provider = request.match_info['provider'].lower()
        session = start_oauth_flow(provider)

        return web.json_response({
            "session_id": session.session_id,
            "status": session.status.value,
            "authorization_url": session.authorization_url,
            "message": f"Please open the authorization URL to complete {provider} authentication."
        })

    except ValueError as e:
        raise web.HTTPBadRequest(reason=str(e))
    except Exception as e:
        logger.exception(f"Error starting OAuth flow for {provider}")
        raise web.HTTPInternalServerError(reason=f"Failed to start OAuth flow: {str(e)}")


@oauth_routes.get('/oauth/status/{session_id}')
async def oauth_status(request: web.Request):
    """
    Get OAuth session status (for polling).

    GET /oauth/status/{session_id}

    Response:
    {
        "session_id": "abc123...",
        "provider": "anthropic",
        "status": "pending"|"success"|"error",
        "tokens": {...},  // only if status=success
        "error_message": "..."  // only if status=error
    }
    """
    session_id = request.match_info['session_id']
    session = get_oauth_status(session_id)

    if not session:
        raise web.HTTPNotFound(reason="Session not found or expired")

    response_data = session.to_dict()

    # Remove sensitive data if still pending
    if session.status == OAuthStatus.PENDING:
        response_data.pop('tokens', None)

    return web.json_response(response_data)


@oauth_routes.delete('/oauth/revoke/{session_id}')
async def oauth_revoke(request: web.Request):
    """
    Revoke/delete OAuth session.

    DELETE /oauth/revoke/{session_id}

    Response:
    {
        "success": true,
        "message": "Session revoked"
    }
    """
    session_id = request.match_info['session_id']
    success = revoke_oauth_session(session_id)

    if success:
        return web.json_response({"success": True, "message": "Session revoked"})
    else:
        raise web.HTTPNotFound(reason="Session not found")


# ============================================================================
# Utility Functions
# ============================================================================

def get_oauth_token_for_provider(provider: str) -> Optional[str]:
    """
    Get active OAuth access token for provider.

    Searches all active sessions for a successful OAuth token for the provider.

    Args:
        provider: Provider name

    Returns:
        Access token string or None
    """
    for session in oauth_sessions.values():
        if (session.provider == provider and
            session.status == OAuthStatus.SUCCESS and
            session.tokens):
            return session.tokens.get('access_token')
    return None


def mask_token(token: str) -> str:
    """Mask token for logging (show first 10 and last 4 characters)"""
    if not token or len(token) < 20:
        return "***"
    return f"{token[:10]}...{token[-4:]}"
