import os
import subprocess
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from BrowserAIAgent.server.app.models import ActionResult, ExecuteRequest, ExecuteResponse

PROJECT_ROOT = Path(os.environ.get("AGENT_ROOT", ".")).resolve()
BRIDGE_TOKEN = os.environ.get("AGENT_TOKEN", "dev-secret-token")
MAX_OUTPUT_CHARS = 6000

BLOCKED_COMMAND_TOKENS = (
    "rm -rf /",
    "mkfs",
    "shutdown",
    "reboot",
    ":(){",
    "sudo ",
)

app = FastAPI(title="Gemini Local Agent Bridge", version="0.1.0")

# На этапе MVP разрешаем запросы с Gemini Web и localhost;
# для продакшена лучше сузить до конкретного extension-id через chrome-extension://
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://gemini.google.com",
        "http://127.0.0.1",
        "http://localhost",
    ],
    allow_credentials=False,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["Content-Type", "X-Agent-Token"],
)


def _check_auth(token: str | None) -> None:
    if token != BRIDGE_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid agent token")


def _safe_path(rel_path: str | None) -> Path:
    if not rel_path:
        raise HTTPException(status_code=400, detail="Path is required")
    target = (PROJECT_ROOT / rel_path).resolve()
    if not target.is_relative_to(PROJECT_ROOT):
        raise HTTPException(status_code=400, detail="Path escapes project root")
    return target


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return (
        text[:half]
        + f"\n... [truncated {len(text) - limit} chars] ...\n"
        + text[-half:]
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "root": str(PROJECT_ROOT)}


@app.post("/execute", response_model=ExecuteResponse)
def execute(
    req: ExecuteRequest,
    x_agent_token: str | None = Header(default=None),
) -> ExecuteResponse:
    _check_auth(x_agent_token)
    results: list[ActionResult] = []

    for action in req.actions:
        if action.type == "read_file":
            target = _safe_path(action.path)
            if not target.exists() or not target.is_file():
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=False,
                        summary=f"File not found: {action.path}",
                    )
                )
                continue
            data = target.read_text(encoding="utf-8", errors="replace")
            results.append(
                ActionResult(
                    type=action.type,
                    ok=True,
                    summary=f"Read {action.path} ({len(data)} chars)",
                    output=_truncate(data),
                )
            )

        elif action.type == "write_file":
            target = _safe_path(action.path)
            content = action.content if action.content is not None else ""
            if req.dry_run:
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=True,
                        summary=f"[dry_run] Would write {action.path} ({len(content)} chars)",
                    )
                )
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            results.append(
                ActionResult(
                    type=action.type,
                    ok=True,
                    summary=f"Wrote {action.path} ({len(content)} chars)",
                )
            )

        elif action.type == "run_command":
            cmd = (action.command or "").strip()
            if not cmd:
                results.append(
                    ActionResult(type=action.type, ok=False, summary="Empty command")
                )
                continue
            if any(bad in cmd for bad in BLOCKED_COMMAND_TOKENS):
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=False,
                        summary=f"Blocked dangerous command: {cmd}",
                    )
                )
                continue
            if req.dry_run:
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=True,
                        summary=f"[dry_run] Would run: {cmd}",
                    )
                )
                continue

            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=PROJECT_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=action.timeout_sec,
                )
                combined = (proc.stdout or "") + (
                    f"\nSTDERR:\n{proc.stderr}" if proc.stderr else ""
                )
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=(proc.returncode == 0),
                        summary=f"Exit code {proc.returncode}: {cmd}",
                        output=_truncate(combined.strip()),
                    )
                )
            except subprocess.TimeoutExpired:
                results.append(
                    ActionResult(
                        type=action.type,
                        ok=False,
                        summary=f"Timeout ({action.timeout_sec}s): {cmd}",
                    )
                )

    return ExecuteResponse(results=results)