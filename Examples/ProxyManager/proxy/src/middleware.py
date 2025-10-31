"""
Middleware for the proxy server.

This module provides CORS, authentication, and logging middleware.
"""

import logging
from typing import Callable
from aiohttp import web
from src.utils import mask_secret, extract_bearer_token

logger = logging.getLogger(__name__)


@web.middleware
async def cors_middleware(request: web.Request, handler: Callable) -> web.Response:
    """
    CORS middleware to handle cross-origin requests.

    Args:
        request: The incoming request
        handler: The next handler in the chain

    Returns:
        Response with CORS headers
    """
    # Handle preflight requests
    if request.method == 'OPTIONS':
        response = web.Response()
    else:
        response = await handler(request)

    # Add CORS headers
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, x-api-key'
    response.headers['Access-Control-Max-Age'] = '3600'

    return response


@web.middleware
async def logging_middleware(request: web.Request, handler: Callable) -> web.Response:
    """
    Logging middleware to log requests and responses.

    Args:
        request: The incoming request
        handler: The next handler in the chain

    Returns:
        Response from handler
    """
    # Log request (mask authorization header)
    auth_header = request.headers.get('Authorization', '')
    if auth_header:
        token = extract_bearer_token(auth_header)
        masked_auth = f"Bearer {mask_secret(token)}"
    else:
        masked_auth = "(none)"

    logger.info(
        f"Request: {request.method} {request.path} "
        f"from {request.remote} - Auth: {masked_auth}"
    )

    # Process request
    try:
        response = await handler(request)
        logger.info(
            f"Response: {request.method} {request.path} "
            f"-> {response.status}"
        )
        return response
    except web.HTTPException as e:
        logger.warning(
            f"HTTP Error: {request.method} {request.path} "
            f"-> {e.status} {e.reason}"
        )
        raise
    except Exception as e:
        logger.error(
            f"Error: {request.method} {request.path} "
            f"-> {type(e).__name__}: {str(e)}"
        )
        raise


@web.middleware
async def error_handling_middleware(request: web.Request, handler: Callable) -> web.Response:
    """
    Error handling middleware to catch and format errors.

    Args:
        request: The incoming request
        handler: The next handler in the chain

    Returns:
        Response or formatted error response
    """
    try:
        return await handler(request)
    except web.HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Unhandled error in {request.path}: {e}", exc_info=True)
        return web.json_response(
            {
                'error': {
                    'type': 'internal_error',
                    'message': 'An internal error occurred'
                }
            },
            status=500
        )
