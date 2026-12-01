"""Exercise the app directly through the installed HTTPX ASGI transport."""
import asyncio

import httpx


class AppClient:
    def __init__(self, app, headers=None):
        self.app = app
        self.headers = headers

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def request(self, method, path, **kwargs):
        async def request():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app),
                base_url="http://testserver",
                headers=self.headers,
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(request())
