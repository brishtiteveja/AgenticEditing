"""HTTP API for the studio, plus the built web app at /."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import jobs, projects

app = FastAPI(title="Agentic Studio", docs_url="/api/docs", openapi_url="/api/openapi.json")
DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


@app.exception_handler(projects.NotFound)
async def _not_found(_: Request, e: Exception):
    return JSONResponse({"detail": "Not found."}, status_code=404)


@app.exception_handler(projects.Invalid)
async def _invalid(_: Request, e: Exception):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(projects.Conflict)
@app.exception_handler(jobs.Busy)
async def _conflict(_: Request, e: Exception):
    return JSONResponse({"detail": str(e)}, status_code=409)


class NewProject(BaseModel):
    name: str


class FootagePath(BaseModel):
    path: str


class Brief(BaseModel):
    text: str


def _detail(slug: str) -> dict:
    return projects.detail(slug, jobs.current(slug))


@app.get("/api/projects")
def list_projects():
    return projects.list_all(jobs.current)


@app.post("/api/projects", status_code=201)
def create_project(body: NewProject):
    return projects.create(body.name)


@app.get("/api/projects/{slug}")
def get_project(slug: str):
    return _detail(slug)


@app.post("/api/projects/{slug}/footage")
def upload_footage(slug: str, file: UploadFile = File(...)):
    projects.add_footage(slug, file.filename or "", file.file)
    return _detail(slug)


@app.post("/api/projects/{slug}/footage/link")
def link_footage(slug: str, body: FootagePath):
    projects.link_footage(slug, body.path)
    return _detail(slug)


@app.post("/api/projects/{slug}/stages/{stage}/run")
def run_stage(slug: str, stage: str):
    jobs.start(slug, stage)
    return _detail(slug)


@app.post("/api/projects/{slug}/cut/drop/{k}")
def drop_cue(slug: str, k: int):
    projects.drop_cue(slug, k)
    return _detail(slug)


@app.post("/api/projects/{slug}/cut/restore/{n}")
def restore_cue(slug: str, n: int):
    projects.restore_cue(slug, n)
    return _detail(slug)


@app.post("/api/projects/{slug}/cut/approve")
def approve_cut(slug: str):
    projects.approve(slug)
    return _detail(slug)


@app.put("/api/projects/{slug}/brief")
def put_brief(slug: str, body: Brief):
    projects.write_brief(slug, body.text)
    return {"ok": True}


@app.put("/api/projects/{slug}/storyboard")
def put_storyboard(slug: str, body: dict):
    projects.save_storyboard(slug, body)
    return _detail(slug)


@app.post("/api/projects/{slug}/assets")
def upload_asset(slug: str, shot: str = Form(...), file: UploadFile = File(...)):
    return {"asset": projects.save_asset(slug, shot, file.filename or "", file.file)}


@app.get("/api/projects/{slug}/files/{rel:path}")
def get_file(slug: str, rel: str):
    return FileResponse(projects.servable(slug, rel))


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
else:
    @app.get("/", response_class=HTMLResponse)
    def _no_build():
        return "<p>The web app isn't built yet. Run <code>npm run build</code> in <code>web/</code>.</p>"
