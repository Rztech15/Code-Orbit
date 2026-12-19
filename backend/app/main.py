from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.errors import register_error_handlers
from app.core.http_security import BodyLimitMiddleware, CsrfMiddleware, SecurityHeadersMiddleware

app = FastAPI(
    title=settings.app_name,
    # Interactive docs are development-only until the API is reviewed for public exposure.
    docs_url="/docs" if not settings.is_production_like else None,
    redoc_url=None,
    openapi_url="/openapi.json" if not settings.is_production_like else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

# The last one added is the outermost. A request passes: security headers, then the size limit,
# then the CSRF origin check, then CORS, then the routes. Putting the headers outermost means they are
# also on the error responses the size limit and CSRF check send.
app.add_middleware(CsrfMiddleware, allowed_origins=[*settings.cors_origin_list, settings.frontend_url])
app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes)
app.add_middleware(SecurityHeadersMiddleware, production_like=settings.is_production_like)

register_error_handlers(app)
app.include_router(api_router, prefix=settings.api_prefix)


@app.get(f"{settings.api_prefix}/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "env": settings.app_env}
