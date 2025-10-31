"""
OAuth Flow Handler for AI Gateway Proxy

Handles OAuth 2.0 authorization flows for multiple providers:
- Anthropic Claude
- OpenAI ChatGPT
- Google Gemini

Provides automatic browser-based OAuth with callback handling.
"""

import asyncio
import secrets
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Optional
from urllib.parse import urlencode, parse_qs, urlparse
import aiohttp
from aiohttp import web
import logging

logger = logging.getLogger(__name__)


@dataclass
class OAuthConfig:
    """OAuth configuration for a provider."""
    client_id: str
    client_secret: str
    auth_url: str
    token_url: str
    scopes: list[str]
    redirect_uri: str


@dataclass
class PendingAuth:
    """Pending OAuth authorization session."""
    provider: str
    state: str
    code_verifier: Optional[str]  # For PKCE flow
    created_at: datetime
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_at: Optional[datetime] = None


class OAuthFlowManager:
    """Manages OAuth flows for multiple providers."""

    def __init__(self):
        self.pending_auths: Dict[str, PendingAuth] = {}  # session_id -> PendingAuth
        self.configs: Dict[str, OAuthConfig] = {}  # provider -> OAuthConfig

    def configure_provider(self, provider: str, config: OAuthConfig):
        """Configure OAuth for a provider."""
        self.configs[provider] = config
        logger.info(f"Configured OAuth for {provider}")

    def start_oauth_flow(self, provider: str, auto_open_browser: bool = True) -> Dict[str, str]:
        """
        Start OAuth flow for a provider.

        Returns:
            Dict with oauth_url and session_id
        """
        if provider not in self.configs:
            raise ValueError(f"OAuth not configured for provider: {provider}")

        config = self.configs[provider]

        # Generate session ID and state for CSRF protection
        session_id = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)

        # Store pending auth
        self.pending_auths[session_id] = PendingAuth(
            provider=provider,
            state=state,
            code_verifier=None,
            created_at=datetime.now()
        )

        # Build OAuth authorization URL
        params = {
            'client_id': config.client_id,
            'redirect_uri': config.redirect_uri,
            'response_type': 'code',
            'state': state,
            'scope': ' '.join(config.scopes)
        }

        oauth_url = f"{config.auth_url}?{urlencode(params)}"

        # Auto-open browser if requested
        if auto_open_browser:
            try:
                webbrowser.open(oauth_url)
                logger.info(f"Opened browser for {provider} OAuth")
            except Exception as e:
                logger.warning(f"Could not open browser: {e}")

        return {
            'oauth_url': oauth_url,
            'session_id': session_id,
            'provider': provider,
            'message': 'Please authorize in your browser'
        }

    async def handle_callback(
        self,
        provider: str,
        code: str,
        state: str
    ) -> Dict[str, str]:
        """
        Handle OAuth callback and exchange code for token.

        Returns:
            Dict with access_token and other details
        """
        # Find pending auth by state
        pending = None
        session_id = None
        for sid, auth in self.pending_auths.items():
            if auth.state == state and auth.provider == provider:
                pending = auth
                session_id = sid
                break

        if not pending:
            raise ValueError("Invalid OAuth state - session not found or expired")

        config = self.configs[provider]

        # Exchange authorization code for access token
        async with aiohttp.ClientSession() as session:
            data = {
                'grant_type': 'authorization_code',
                'code': code,
                'redirect_uri': config.redirect_uri,
                'client_id': config.client_id,
                'client_secret': config.client_secret
            }

            async with session.post(config.token_url, data=data) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.error(f"Token exchange failed: {error_text}")
                    raise ValueError(f"Token exchange failed: {resp.status}")

                token_data = await resp.json()

        # Store tokens
        pending.access_token = token_data.get('access_token')
        pending.refresh_token = token_data.get('refresh_token')

        # Calculate expiration
        expires_in = token_data.get('expires_in', 3600)
        pending.expires_at = datetime.now() + timedelta(seconds=expires_in)

        logger.info(f"OAuth completed for {provider}, session {session_id}")

        return {
            'session_id': session_id,
            'provider': provider,
            'access_token': pending.access_token,
            'expires_at': pending.expires_at.isoformat() if pending.expires_at else None,
            'status': 'success'
        }

    def get_session_status(self, session_id: str) -> Dict[str, str]:
        """Check status of an OAuth session."""
        if session_id not in self.pending_auths:
            return {'status': 'not_found'}

        pending = self.pending_auths[session_id]

        if pending.access_token:
            return {
                'status': 'completed',
                'provider': pending.provider,
                'has_token': True,
                'expires_at': pending.expires_at.isoformat() if pending.expires_at else None
            }
        else:
            return {
                'status': 'pending',
                'provider': pending.provider,
                'has_token': False
            }

    def get_access_token(self, session_id: str) -> Optional[str]:
        """Get access token for a completed OAuth session."""
        pending = self.pending_auths.get(session_id)
        return pending.access_token if pending else None

    def cleanup_expired_sessions(self, max_age_minutes: int = 30):
        """Remove expired pending auth sessions."""
        cutoff = datetime.now() - timedelta(minutes=max_age_minutes)
        expired = [
            sid for sid, auth in self.pending_auths.items()
            if auth.created_at < cutoff and not auth.access_token
        ]
        for sid in expired:
            del self.pending_auths[sid]
        if expired:
            logger.info(f"Cleaned up {len(expired)} expired OAuth sessions")


# Provider-specific OAuth configurations

def get_anthropic_config(client_id: str, client_secret: str, redirect_uri: str) -> OAuthConfig:
    """Get Anthropic OAuth configuration."""
    return OAuthConfig(
        client_id=client_id,
        client_secret=client_secret,
        auth_url="https://claude.ai/oauth/authorize",
        token_url="https://claude.ai/oauth/token",
        scopes=["claude_api"],
        redirect_uri=redirect_uri
    )


def get_openai_config(client_id: str, client_secret: str, redirect_uri: str) -> OAuthConfig:
    """Get OpenAI OAuth configuration (ChatGPT backend)."""
    return OAuthConfig(
        client_id=client_id,
        client_secret=client_secret,
        auth_url="https://auth.openai.com/authorize",
        token_url="https://auth.openai.com/oauth/token",
        scopes=["openid", "profile", "offline_access"],
        redirect_uri=redirect_uri
    )


def get_google_config(client_id: str, client_secret: str, redirect_uri: str) -> OAuthConfig:
    """Get Google OAuth configuration (for Gemini)."""
    return OAuthConfig(
        client_id=client_id,
        client_secret=client_secret,
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=[
            "https://www.googleapis.com/auth/generative-language",
            "openid",
            "profile"
        ],
        redirect_uri=redirect_uri
    )


# Aiohttp route handlers

async def start_oauth(request: web.Request) -> web.Response:
    """Start OAuth flow for a provider."""
    provider = request.match_info['provider']
    oauth_manager: OAuthFlowManager = request.app['oauth_manager']

    try:
        # Get auto_open parameter (default True)
        query = request.rel_url.query
        auto_open = query.get('auto_open', 'true').lower() == 'true'

        result = oauth_manager.start_oauth_flow(provider, auto_open_browser=auto_open)
        return web.json_response(result)
    except ValueError as e:
        return web.json_response({'error': str(e)}, status=400)
    except Exception as e:
        logger.error(f"OAuth start error: {e}", exc_info=True)
        return web.json_response({'error': 'Internal server error'}, status=500)


async def oauth_callback(request: web.Request) -> web.Response:
    """Handle OAuth callback from provider."""
    provider = request.match_info['provider']
    oauth_manager: OAuthFlowManager = request.app['oauth_manager']

    # Extract code and state from query params
    query = request.rel_url.query
    code = query.get('code')
    state = query.get('state')

    if not code or not state:
        return web.Response(
            text="<html><body><h1>OAuth Error</h1><p>Missing code or state parameter</p></body></html>",
            content_type='text/html',
            status=400
        )

    try:
        result = await oauth_manager.handle_callback(provider, code, state)

        # Return success page with session info
        html = f"""
        <html>
        <head>
            <title>OAuth Success</title>
            <style>
                body {{ font-family: system-ui; max-width: 600px; margin: 50px auto; padding: 20px; }}
                .success {{ color: green; }}
                .info {{ background: #f0f0f0; padding: 15px; border-radius: 5px; margin: 20px 0; }}
                code {{ background: #e0e0e0; padding: 2px 6px; border-radius: 3px; }}
            </style>
        </head>
        <body>
            <h1 class="success">✅ OAuth Authorization Successful!</h1>
            <p>You have successfully authorized {provider}.</p>
            <div class="info">
                <p><strong>Session ID:</strong> <code>{result['session_id']}</code></p>
                <p><strong>Provider:</strong> {result['provider']}</p>
            </div>
            <p>You can close this window and return to the CLI.</p>
        </body>
        </html>
        """

        return web.Response(text=html, content_type='text/html')

    except ValueError as e:
        logger.error(f"OAuth callback error: {e}")
        return web.Response(
            text=f"<html><body><h1>OAuth Error</h1><p>{str(e)}</p></body></html>",
            content_type='text/html',
            status=400
        )
    except Exception as e:
        logger.error(f"OAuth callback error: {e}", exc_info=True)
        return web.Response(
            text="<html><body><h1>OAuth Error</h1><p>Internal server error</p></body></html>",
            content_type='text/html',
            status=500
        )


async def oauth_status(request: web.Request) -> web.Response:
    """Check OAuth session status."""
    session_id = request.match_info['session_id']
    oauth_manager: OAuthFlowManager = request.app['oauth_manager']

    status = oauth_manager.get_session_status(session_id)
    return web.json_response(status)


def setup_oauth_routes(app: web.Application):
    """Add OAuth routes to the application."""
    app.router.add_post('/oauth/{provider}/start', start_oauth)
    app.router.add_get('/oauth/{provider}/callback', oauth_callback)
    app.router.add_get('/oauth/status/{session_id}', oauth_status)
    logger.info("OAuth routes registered")
