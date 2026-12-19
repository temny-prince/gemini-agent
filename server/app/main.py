import os
import subprocess
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.models import ActionResult, ExecuteRequest, ExecuteResponse

PROJECT_ROOT = Path(os.getenv("AGENT_ROOT", Path(__file__).resolve().parent.parent)).resolve()
BRIDGE_TOKEN = os.getenv("AGENT_TOKEN", "my-local-token")

app = FastAPI(title="Local Agent Bridge")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_token(x_agent_token: str | None) -> None:
    if not BRIDGE_TOKEN:
        return
    if x_agent_token != BRIDGE_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid agent token")


def _resolve_path(rel_path: str | None) -> Path:
    if not rel_path:
        raise HTTPException(status_code=400, detail="Path is required")
    return (PROJECT_ROOT / rel_path).resolve()


@app.get("/health")
def health(x_agent_token: str | None = Header(default=None)):
    _check_token(x_agent_token)
    return {"ok": True, "root": str(PROJECT_ROOT)}


@app.post("/execute", response_model=ExecuteResponse)
def execute(req: ExecuteRequest, x_agent_token: str | None = Header(default=None)):
    _check_token(x_agent_token)
    results: list[ActionResult] = []

    for action in req.actions:
        try:
            if action.type == "read_file":
                target = _resolve_path(action.path)
                if not target.exists():
                    results.append(ActionResult(type=action.type, ok=False, summary=f"File not found: {action.path}"))
                    continue
                text = target.read_text(encoding="utf-8", errors="replace")
                results.append(ActionResult(type=action.type, ok=True, summary=f"Read {action.path} ({len(text)} chars)", output=text[:12000]))

            elif action.type == "write_file":
                target = _resolve_path(action.path)
                content = action.content or ""
                if req.dry_run:
                    results.append(ActionResult(type=action.type, ok=True, summary=f"[dry_run] Would write {action.path} ({len(content)} chars)"))
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                results.append(ActionResult(type=action.type, ok=True, summary=f"Wrote {action.path} ({len(content)} chars)"))

            elif action.type == "run_command":
                cmd = (action.command or "").strip()
                if not cmd:
                    results.append(ActionResult(type=action.type, ok=False, summary="Empty command"))
                    continue
                if req.dry_run:
                    results.append(ActionResult(type=action.type, ok=True, summary=f"[dry_run] Would run: {cmd}"))
                    continue
                proc = subprocess.run(
                    cmd,
                    cwd=str(PROJECT_ROOT),
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=action.timeout_sec,
                )
                out = ((proc.stdout or "") + ("\nSTDERR:\n" + proc.stderr if proc.stderr else "")).strip()
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=proc.returncode == 0,
                        summary=f"Exit code {proc.returncode}: {cmd}",
                        output=out[:12000],
                    )
                )
        except HTTPException as exc:
            results.append(ActionResult(type=action.type, ok=False, summary=str(exc.detail)))
        except Exception as exc:
            results.append(ActionResult(type=action.type, ok=False, summary=str(exc)))

    return ExecuteResponse(results=results)
