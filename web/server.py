"""FastAPI backend serving the ClearGram PWA and SSE real-time API."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import secrets
from typing import Any

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from cleaner_core.security import generate_local_auth_secret
from cleaner_core.service import TelegramCleanerService

STATIC_DIR = Path(__file__).resolve().parent / "static"


class PairRequest(BaseModel):
    token: str = ""
    pin: str = ""


class CredentialsRequest(BaseModel):
    api_id: int | str
    api_hash: str
    phone: str
    prefer_keyring: bool = True


class PhoneStartRequest(BaseModel):
    phone: str = ""


class CodeVerifyRequest(BaseModel):
    code: str


class TwoFactorRequest(BaseModel):
    password: str


class ScanRequest(BaseModel):
    demo: bool = False


class KeepToggleRequest(BaseModel):
    bucket: str
    entity_ids: list[int]
    keep: bool
    persist_rules: bool | None = None


class RulesUpdateRequest(BaseModel):
    rules: list[str]


class JobStartRequest(BaseModel):
    action_mode: str
    entity_ids: list[int]
    revoke_friends: bool = False
    backup_before_delete: bool = False
    confirm_phrase: str = ""


class ProfileSwitchRequest(BaseModel):
    profile: str = Field(min_length=1, max_length=32)


class ClearCredentialsRequest(BaseModel):
    remove_session: bool = False
    purge_reports: bool = False


def create_app(
    service: TelegramCleanerService,
    *,
    auth_token: str | None = None,
    pairing_pin: str | None = None,
) -> FastAPI:
    """Create configured FastAPI app bound to a TelegramCleanerService instance."""
    gen_token, gen_pin = generate_local_auth_secret()
    active_token = auth_token or gen_token
    active_pin = pairing_pin or gen_pin
    shutdown_event = asyncio.Event()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        try:
            yield
        finally:
            shutdown_event.set()
            await service.disconnect()

    app = FastAPI(title="ClearGram Studio", version="2.0.0", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.state.service = service
    app.state.auth_token = active_token
    app.state.pairing_pin = active_pin

    def _is_authenticated(request: Request) -> bool:
        header_tok = request.headers.get("X-ClearGram-Token", "")
        bearer = request.headers.get("Authorization", "")
        if bearer.startswith("Bearer "):
            bearer_tok = bearer[7:].strip()
        else:
            bearer_tok = ""
        cookie_tok = request.cookies.get("cleargram_auth", "")
        query_tok = request.query_params.get("token", "")
        for candidate in (header_tok, bearer_tok, cookie_tok, query_tok):
            if candidate and secrets.compare_digest(candidate, active_token):
                return True
        return False

    def require_auth(request: Request) -> None:
        if not _is_authenticated(request):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required. Open the app via launcher URL or enter the 6-digit Pairing PIN.",
            )
        # CSRF protection for state-changing browser cookie requests
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            has_header_auth = bool(
                request.headers.get("X-ClearGram-Token")
                or request.headers.get("Authorization")
                or request.headers.get("X-ClearGram-CSRF") == "1"
            )
            if not has_header_auth:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Missing X-ClearGram-CSRF header.",
                )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none';",
        )
        return response

    # ------------------------------------------------------------------
    # Static UI & PWA Routes
    # ------------------------------------------------------------------
    @app.get("/")
    async def index(request: Request) -> Response:
        token_q = request.query_params.get("token", "")
        if token_q and secrets.compare_digest(token_q, active_token):
            resp = RedirectResponse(url="/", status_code=302)
            resp.set_cookie(
                key="cleargram_auth",
                value=active_token,
                httponly=True,
                samesite="strict",
                path="/",
            )
            return resp
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/styles.css")
    async def styles() -> FileResponse:
        return FileResponse(STATIC_DIR / "styles.css", media_type="text/css", headers={"Cache-Control": "no-cache"})

    @app.get("/app.js")
    async def app_js() -> FileResponse:
        return FileResponse(STATIC_DIR / "app.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/sw.js")
    async def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
        )

    @app.get("/manifest.webmanifest")
    async def manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/icon.svg")
    async def icon_svg() -> FileResponse:
        return FileResponse(STATIC_DIR / "icon.svg", media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})

    # ------------------------------------------------------------------
    # Auth & Health
    # ------------------------------------------------------------------
    @app.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        return {
            "ok": True,
            "authenticated": _is_authenticated(request),
            "demo_mode": service.demo_mode,
        }

    @app.post("/api/pair")
    async def pair_device(body: PairRequest, response: Response) -> dict[str, Any]:
        tok_ok = bool(body.token) and secrets.compare_digest(body.token.strip(), active_token)
        pin_ok = bool(body.pin) and secrets.compare_digest(body.pin.strip(), active_pin)
        if not (tok_ok or pin_ok):
            raise HTTPException(status_code=401, detail="Invalid Pairing PIN or token.")
        response.set_cookie(
            key="cleargram_auth",
            value=active_token,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return {"paired": True}

    @app.get("/api/status", dependencies=[Depends(require_auth)])
    async def get_status() -> dict[str, Any]:
        return await service.get_status()

    @app.put("/api/settings", dependencies=[Depends(require_auth)])
    async def update_settings(request: Request) -> dict[str, Any]:
        patch = await request.json()
        if not isinstance(patch, dict):
            raise HTTPException(status_code=400, detail="Expected JSON object.")
        return service.update_settings(patch).to_dict()

    @app.post("/api/profile/switch", dependencies=[Depends(require_auth)])
    async def switch_profile(body: ProfileSwitchRequest) -> dict[str, Any]:
        try:
            return await service.switch_profile(body.profile)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Credentials & Telegram Auth
    # ------------------------------------------------------------------
    @app.post("/api/credentials", dependencies=[Depends(require_auth)])
    async def save_creds(body: CredentialsRequest) -> dict[str, Any]:
        try:
            return service.store_credentials(
                body.api_id,
                body.api_hash,
                body.phone,
                prefer_keyring=body.prefer_keyring,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/credentials", dependencies=[Depends(require_auth)])
    async def delete_creds(body: ClearCredentialsRequest = Body(default_factory=ClearCredentialsRequest)) -> dict[str, Any]:
        await service.disconnect()
        return service.wipe_credentials(
            remove_session=body.remove_session,
            purge_reports=body.purge_reports,
        )

    @app.post("/api/auth/connect", dependencies=[Depends(require_auth)])
    async def auth_connect() -> dict[str, Any]:
        try:
            return await service.connect_existing_session()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/phone/start", dependencies=[Depends(require_auth)])
    async def auth_phone_start(body: PhoneStartRequest) -> dict[str, Any]:
        try:
            return await service.start_phone_login(body.phone)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/phone/verify", dependencies=[Depends(require_auth)])
    async def auth_phone_verify(body: CodeVerifyRequest) -> dict[str, Any]:
        try:
            return await service.verify_phone_code(body.code)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/phone/2fa", dependencies=[Depends(require_auth)])
    async def auth_2fa(body: TwoFactorRequest) -> dict[str, Any]:
        try:
            return await service.verify_2fa_password(body.password)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/qr/start", dependencies=[Depends(require_auth)])
    async def auth_qr_start() -> dict[str, Any]:
        try:
            return await service.start_qr_login()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/auth/disconnect", dependencies=[Depends(require_auth)])
    async def auth_disconnect() -> dict[str, Any]:
        await service.disconnect()
        return {"disconnected": True}

    # ------------------------------------------------------------------
    # Scanning, Rules, Quarantine & Jobs
    # ------------------------------------------------------------------
    @app.post("/api/scan", dependencies=[Depends(require_auth)])
    async def scan_chats(body: ScanRequest) -> dict[str, Any]:
        try:
            if body.demo:
                service.load_demo_data()
            else:
                if service.demo_mode and not body.demo:
                    service.demo_mode = False
                await service.scan_dialogs(force_demo=False)
            return service.get_serialized_snapshot()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/snapshot", dependencies=[Depends(require_auth)])
    async def get_snapshot() -> dict[str, Any]:
        return service.get_serialized_snapshot()

    @app.post("/api/keep/toggle", dependencies=[Depends(require_auth)])
    async def toggle_keep(body: KeepToggleRequest) -> dict[str, Any]:
        try:
            return service.update_keep_selection(
                body.bucket,
                body.entity_ids,
                body.keep,
                persist_rules=body.persist_rules,
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/rules/{bucket}", dependencies=[Depends(require_auth)])
    async def update_rules(bucket: str, body: RulesUpdateRequest) -> dict[str, Any]:
        if bucket not in {"GROUP_CHANNEL", "FRIEND"}:
            raise HTTPException(status_code=400, detail="Invalid bucket.")
        return service.set_rules(bucket, body.rules)

    @app.get("/api/quarantine", dependencies=[Depends(require_auth)])
    async def list_quarantine() -> dict[str, Any]:
        return {"items": service.load_quarantine()}

    @app.post("/api/jobs/start", dependencies=[Depends(require_auth)])
    async def start_job(body: JobStartRequest) -> dict[str, Any]:
        try:
            job = await service.start_job(
                action_mode=body.action_mode,
                entity_ids=body.entity_ids,
                revoke_friends=body.revoke_friends,
                backup_before_delete=body.backup_before_delete,
                confirm_phrase=body.confirm_phrase,
            )
            return job.to_dict()
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/pause", dependencies=[Depends(require_auth)])
    async def pause_job() -> dict[str, Any]:
        try:
            return service.pause_job().to_dict()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/resume", dependencies=[Depends(require_auth)])
    async def resume_job() -> dict[str, Any]:
        try:
            return service.resume_job().to_dict()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/jobs/cancel", dependencies=[Depends(require_auth)])
    async def cancel_job() -> dict[str, Any]:
        try:
            return service.cancel_job().to_dict()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/privacy/purge-reports", dependencies=[Depends(require_auth)])
    async def purge_reports() -> dict[str, Any]:
        from cleaner_core.security import purge_reports_and_logs

        removed = purge_reports_and_logs(service.paths)
        return {"removed": removed}

    @app.get("/api/events", dependencies=[Depends(require_auth)])
    async def sse_events(request: Request) -> StreamingResponse:
        q = service.subscribe()

        async def event_stream() -> Any:
            try:
                yield f"event: ready\ndata: {json.dumps({'ok': True})}\n\n"
                while not shutdown_event.is_set():
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=1.5)
                        yield f"event: {msg['type']}\ndata: {json.dumps(msg['data'])}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                service.unsubscribe(q)

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    return app
