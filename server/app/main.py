import os
import re
import shlex
import subprocess
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.models import ActionResult, ExecuteRequest, ExecuteResponse

PROJECT_ROOT = Path(os.getenv("AGENT_ROOT", Path(__file__).resolve().parent.parent)).resolve()
BRIDGE_TOKEN = os.getenv("AGENT_TOKEN", "my-local-token")

ALLOWED_COMMAND_PREFIXES = (
    "git status",
    "git diff",
    "git log",
    "pytest",
    "python -m pytest",
    "ruff check",
    "mypy",
)

BLOCKED_COMMAND_TOKENS = (
    "rm -rf",
    "rmdir /s",
    "del /f",
    "format ",
    "shutdown",
    "reboot",
    "mkfs",
    "dd ",
    "sudo ",
    "git push",
    "git reset --hard",
    "git clean -fd",
)

FORBIDDEN_SHELL_META = re.compile(r"[;&|`]|<\(|\$\(")
BLOCKED_PATH_PARTS = {".git", ".env", "id_rsa", "id_ed25519"}
BLOCKED_FILE_SUFFIXES = {".pem", ".key", ".pfx", ".p12"}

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


def _safe_path(rel_path: str | None, *, for_write: bool = False) -> Path:
    if not rel_path:
        raise HTTPException(status_code=400, detail="Path is required")
    target = (PROJECT_ROOT / rel_path).resolve()
    if not target.is_relative_to(PROJECT_ROOT):
        raise HTTPException(status_code=400, detail="Path escapes project root")

    rel_parts = {p.lower() for p in target.relative_to(PROJECT_ROOT).parts}
    if rel_parts & BLOCKED_PATH_PARTS:
        raise HTTPException(status_code=403, detail="Access to sensitive path is blocked")
    if target.name.lower().startswith(".env"):
        raise HTTPException(status_code=403, detail="Access to .env is blocked")
    if for_write and target.suffix.lower() in BLOCKED_FILE_SUFFIXES:
        raise HTTPException(status_code=403, detail="Writing key/cert files is blocked")
    return target


def _validate_command(cmd: str, *, auto_mode: bool) -> str | None:
    cleaned = " ".join(cmd.strip().split())
    if not cleaned:
        return "Empty command"
    if FORBIDDEN_SHELL_META.search(cleaned):
        return f"Shell chaining/substitution is blocked: {cleaned}"
    lowered = cleaned.lower()
    if any(bad in lowered for bad in BLOCKED_COMMAND_TOKENS):
        return f"Blocked dangerous command: {cleaned}"
    if auto_mode and not any(
        cleaned == prefix or cleaned.startswith(prefix + " ")
        for prefix in ALLOWED_COMMAND_PREFIXES
    ):
        return f"Command not in auto-mode allowlist: {cleaned}"
    try:
        shlex.split(cleaned, posix=False)
    except ValueError as exc:
        return f"Invalid command syntax: {exc}"
    return None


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
                target = _safe_path(action.path, for_write=False)
                if not target.exists():
                    results.append(ActionResult(type=action.type, ok=False, summary=f"File not found: {action.path}"))
                    continue
                text = target.read_text(encoding="utf-8", errors="replace")
                results.append(ActionResult(type=action.type, ok=True, summary=f"Read {action.path} ({len(text)} chars)", output=text[:12000]))

            elif action.type == "write_file":
                target = _safe_path(action.path, for_write=True)
                content = action.content or ""
                if req.dry_run:
                    results.append(ActionResult(type=action.type, ok=True, summary=f"[dry_run] Would write {action.path} ({len(content)} chars)"))
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                results.append(ActionResult(type=action.type, ok=True, summary=f"Wrote {action.path} ({len(content)} chars)"))

            elif action.type == "run_command":
                cmd = (action.command or "").strip()
                err = _validate_command(cmd, auto_mode=req.auto_mode)
                if err:
                    results.append(ActionResult(type=action.type, ok=False, summary=err))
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
