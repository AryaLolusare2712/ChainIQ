from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from .main import app


class SPAFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or scope["method"] not in {"GET", "HEAD"} or path == "api" or path.startswith("api/"):
                raise
            return await super().get_response("index.html", scope)


app.mount("/", SPAFiles(directory="/app/frontend/dist", html=True), name="frontend")
