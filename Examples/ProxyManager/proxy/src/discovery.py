"""Service discovery and Tailscale detection."""
import subprocess
import json
import socket
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

def get_local_ip() -> str:
    """Get local IP address."""
    try:
        # Connect to public DNS to get local IP (doesn't actually send data)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"

def get_tailscale_info() -> Dict[str, Any]:
    """
    Detect Tailscale hostname and IP.

    Returns:
        {
            'available': bool,
            'hostname': str (e.g., 'my-mac.my-tailnet.ts.net'),
            'ip': str,
            'url': str (full URL)
        }
    """
    # Try multiple Tailscale CLI locations
    tailscale_paths = [
        'tailscale',  # In PATH (Linux, installed via package manager)
        '/Applications/Tailscale.app/Contents/MacOS/Tailscale',  # macOS GUI app
        '/usr/bin/tailscale',  # Standard Linux location
        '/usr/local/bin/tailscale',  # Homebrew on macOS
    ]

    for tailscale_cmd in tailscale_paths:
        try:
            result = subprocess.run(
                [tailscale_cmd, 'status', '--json'],
                capture_output=True,
                timeout=2,
                text=True
            )

            if result.returncode != 0:
                continue  # Try next path

            data = json.loads(result.stdout)

            # Get self info
            self_info = data.get('Self', {})
            hostname = self_info.get('DNSName', '').rstrip('.')
            ips = self_info.get('TailscaleIPs', [])

            if not hostname or not ips:
                continue  # Try next path

            logger.info(f"Tailscale detected: {hostname} ({ips[0]})")

            # Use HTTP (connection is encrypted by Tailscale network layer)
            return {
                'available': True,
                'hostname': hostname,
                'ip': ips[0],
                'url': f"http://{ips[0]}:3000"  # Use IP for direct access
            }

        except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
            continue  # Try next path
        except Exception as e:
            logger.debug(f"Error with {tailscale_cmd}: {e}")
            continue

    # No Tailscale found
    logger.debug("Tailscale not detected on any known path")
    return {'available': False}

def create_discovery_info(active_sessions: int, total_sessions: int, connection_count: int = 0, connected_apps: list = None) -> Dict[str, Any]:
    """
    Create discovery info response.

    This is what clients query to auto-discover the proxy.
    """
    tailscale = get_tailscale_info()
    local_ip = get_local_ip()

    if connected_apps is None:
        connected_apps = []

    return {
        'service': 'ai-gateway-proxy',
        'version': '0.2.0',
        'features': ['sessions', 'persistence', 'multi-client', 'websocket', 'sse', 'oauth'],
        'transports': ['http', 'sse', 'websocket'],

        'network': {
            'tailscale': {
                'available': tailscale.get('available', False),
                'hostname': tailscale.get('hostname'),
                'ip': tailscale.get('ip'),
                'url': tailscale.get('url')
            },
            'local': {
                'ip': local_ip,
                'url': f"http://{local_ip}:3000"
            }
        },

        'sessions': {
            'active': active_sessions,
            'total': total_sessions
        },

        'connections': {
            'count': connection_count,
            'apps': connected_apps
        }
    }

def print_startup_banner():
    """Print startup banner with connection info."""
    tailscale = get_tailscale_info()
    local_ip = get_local_ip()

    print("=" * 70)
    print("AI Gateway Proxy Server")
    print("=" * 70)
    print(f"Version: 0.2.0")
    print(f"\nConnection Info:")
    print(f"   Local:     http://{local_ip}:3000")

    if tailscale['available']:
        ts_ip = tailscale.get('ip', 'N/A')
        ts_hostname = tailscale.get('hostname', 'N/A')
        print(f"   Tailscale: http://{ts_ip}:3000  ✓")
        print(f"              ({ts_hostname})")
        print(f"\n   📱 Access from any device on your Tailscale network!")
        print(f"   🔒 Connection encrypted by Tailscale")
    else:
        print(f"   Tailscale: Not detected")
        print(f"              (Install Tailscale for remote access)")

    print(f"\nDiscovery Endpoints:")
    print(f"   Local:     http://{local_ip}:3000/discovery/info")
    if tailscale['available']:
        print(f"   Tailscale: http://{tailscale.get('ip')}:3000/discovery/info")
    print("=" * 70)
