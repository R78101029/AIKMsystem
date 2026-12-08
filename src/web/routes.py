"""輕量 Web UI 路由（Jinja2 伺服器端渲染）。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.domain_pack import DomainPack, DomainPackRegistry
from src.core.ingestion import ProjectRepository

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def create_web_router(
    domain_pack: DomainPack,
    repository: ProjectRepository,
    pack_registry: DomainPackRegistry | None = None,
) -> APIRouter:
    """建立首頁儀表板與上傳預覽路由。"""
    router = APIRouter()
    templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
    packs = pack_registry.list_packs() if pack_registry else [domain_pack]

    @router.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "domain_pack": domain_pack,
                "domain_packs": packs,
                "projects": repository.list_projects(),
            },
        )

    return router
