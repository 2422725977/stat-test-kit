"""Export routes: on-demand Matplotlib PNG/SVG plots (heavy) and HTML/Markdown cards (free)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from stat_test_kit.reporting.exporter import export_html_card, export_markdown_card
from stat_test_kit.reporting.plotter import render_plot_bytes
from server.routers import run_quota_guarded

router = APIRouter(prefix="/api/v1/export", tags=["export"])


class PlotExportRequest(BaseModel):
    result: dict[str, Any]
    chart_kind: Literal["primary", "rejection", "qq"] = "primary"
    format: Literal["png", "svg"] = "png"


class CardExportRequest(BaseModel):
    result: dict[str, Any]
    format: Literal["html", "markdown"] = "html"
    title: str = Field(default="统计检验报告卡片", max_length=80)


@router.post("/plot")
async def api_export_plot(body: PlotExportRequest, request: Request, response: Response) -> Response:
    def _render() -> bytes:
        return render_plot_bytes(body.result, chart_kind=body.chart_kind, fmt=body.format)

    img_bytes = await run_quota_guarded(request, response, kind="heavy", fn=_render)
    media = "image/png" if body.format == "png" else "image/svg+xml"
    out = Response(content=img_bytes, media_type=media)
    for k, v in response.headers.items():
        if k.lower().startswith(("x-quota", "x-ratelimit", "set-cookie")):
            out.headers.append(k, v)
    out.headers["Content-Disposition"] = f'attachment; filename="stat-test-kit-{body.chart_kind}.{body.format}"'
    return out


@router.post("/card")
def api_export_card(body: CardExportRequest) -> Response:
    """Export standalone HTML card or Markdown homework appendix (no quota consumed)."""
    if body.format == "markdown":
        content = export_markdown_card(body.result, title=body.title)
        return Response(
            content=content.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="stat-test-kit-report.md"'},
        )
    content = export_html_card(body.result, title=body.title)
    return Response(
        content=content.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="stat-test-kit-card.html"'},
    )
