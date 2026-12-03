from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from composer.config import Settings
from composer.core.engine import Engine

from .schemas import ParseOut, ReportOut, TextIn

router = APIRouter(prefix="/api")


def engine(request: Request) -> Engine:
    return request.app.state.engine


def settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/health", tags=["meta"])
def health(e: Engine = Depends(engine)) -> dict:
    return {"status": "ok", "db": e.db.ping(), "dialect": e.db.dialect, "lexicon_phrases": len(e.lexicon), "llm": e.llm_status()}


@router.get("/examples", tags=["meta"])
def examples(grouped: bool = False, e: Engine = Depends(engine)) -> list:
    """Example questions: a flat list, or with `?grouped=true` the groups shown as tabs in the UI."""
    if grouped:
        return [{"id": g["id"], "label": g["label"], "label_en": g["label_en"], "items": g["items"]}
                for g in e.sem.lang.get("example_groups", [])]
    return e.sem.lang.get("examples", [])


@router.get("/semantic", tags=["meta"])
def semantic(e: Engine = Depends(engine)) -> dict:
    """What the parser understands, and which column each word maps to (MySQL expressions)."""
    return e.describe()


@router.post("/parse", response_model=ParseOut, tags=["report"])
def parse(body: TextIn, e: Engine = Depends(engine)) -> dict:
    """Parse only: interpreted spec, highlighted tokens and chips. No database access."""
    return e.service.parse_only(body.text, lang=body.lang)


@router.post("/report", response_model=ReportOut, tags=["report"])
def report(body: TextIn, e: Engine = Depends(engine), s: Settings = Depends(settings)) -> dict:
    """Parse, compile to SQL, execute and return a ready-to-render report in `lang` (bn | en)."""
    return e.service.build(body.text, max_rows=s.max_rows, lang=body.lang, use_llm=body.use_llm)


@router.post("/admin/reload", tags=["admin"])
def reload(e: Engine = Depends(engine), s: Settings = Depends(settings), x_admin_token: str = Header(default="")) -> dict:
    """Reload YAML files and rebuild the lexicon from the database (new NGOs, districts, ...)."""
    if not s.admin_token or x_admin_token != s.admin_token:
        raise HTTPException(status_code=403, detail="admin token required")
    e.reload()
    return {"status": "reloaded", "lexicon_phrases": len(e.lexicon)}
