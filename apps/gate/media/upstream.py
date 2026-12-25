"""No redirects, forwarded client headers, automatic submission retries or raw error bodies."""
import ipaddress

import aiohttp
from yarl import URL


class ProviderError(Exception):
    def __init__(self, status):
        self.status = status


async def fetch(url, *, headers, method="POST", binary=False, connector=None, **body):
    timeout = aiohttp.ClientTimeout(total=1800, sock_connect=15)
    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as client:
        async with client.request(method, url, headers=headers, allow_redirects=False, **body) as r:
            if not 200 <= r.status < 300 or r.status == 206:
                raise ProviderError(r.status)
            return await r.read() if binary else await r.json(content_type=None)


class PublicResolver(aiohttp.ThreadedResolver):
    """Check the addresses used for the connection, without a second DNS lookup."""

    async def resolve(self, *args, **kwargs):
        addresses = await super().resolve(*args, **kwargs)
        if any(not ipaddress.ip_address(a["host"]).is_global for a in addresses):
            raise ValueError
        return addresses


async def download(link):
    # Only provider results can supply links. Never attach the provider credentials.
    url = URL(link)
    if (url.scheme != "https" or url.port != 443 or url.user is not None or not url.host
            or aiohttp.helpers.is_ip_address(url.host)):
        raise ValueError
    return await fetch(url, method="GET", headers={}, binary=True,
                       connector=aiohttp.TCPConnector(resolver=PublicResolver()))
