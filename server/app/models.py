from typing import Literal
from pydantic import BaseModel, Field


class AgentAction(BaseModel):
    type: Literal["read_file", "write_file", "run_command"]
    path: str | None = None
    content: str | None = Field(default=None, max_length=65536)
    command: str | None = Field(default=None, max_length=300)
    timeout_sec: int = Field(default=30, ge=1, le=120)


class ExecuteRequest(BaseModel):
    actions: list[AgentAction] = Field(min_length=1, max_length=5)
    dry_run: bool = False
    auto_mode: bool = False


class ActionResult(BaseModel):
    type: str
    ok: bool
    summary: str
    output: str = ""


class ExecuteResponse(BaseModel):
    results: list[ActionResult]
