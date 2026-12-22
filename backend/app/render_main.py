import ipaddress

from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import PlainTextResponse
from starlette.staticfiles import StaticFiles

from .main import app


@app.middleware("http")
async def render_client_address(request, call_next):
    # Render free web services accept public traffic through Cloudflare only.
    # Cloudflare rejects public requests that supply CF-Connecting-IP themselves.
    values = request.headers.getlist("cf-connecting-ip")
    try:
        if len(values) != 1:
            raise ValueError("missing or duplicate client address")
        address = str(ipaddress.ip_address(values[0]))
    except ValueError:
        if request.url.path in {"/api/auth/login", "/api/auth/register"}:
            return PlainTextResponse("Client address unavailable", status_code=400)
        return await call_next(request)
    request.scope["client"] = (address, 0)
    return await call_next(request)


class SPAFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or scope["method"] not in {"GET", "HEAD"} or path == "api" or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)


app.mount("/", SPAFiles(directory="/app/frontend/dist", html=True), name="frontend")
