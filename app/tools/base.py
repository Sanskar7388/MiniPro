"""Typed tool base runner with timeout and exponential backoff retry."""

import concurrent.futures
import time
from typing import Callable, TypeVar

from pydantic import BaseModel

from app.schemas.decision import ToolCallLog

TIn = TypeVar("TIn", bound=BaseModel)
TOut = TypeVar("TOut", bound=BaseModel)


class ToolTimeoutError(TimeoutError):
    """Raised when a tool exceeds its execution timeout."""


def run_tool_with_retry(
    tool_name: str,
    fn: Callable[[TIn], TOut],
    payload: TIn,
    timeout_seconds: float = 2.0,
    max_retries: int = 2,
    base_backoff: float = 0.1,
) -> tuple[TOut | None, ToolCallLog]:
    """Execute a typed tool with timeout and exponential backoff retries."""
    start = time.perf_counter()
    last_err: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(fn, payload)
                result = future.result(timeout=timeout_seconds)
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return result, ToolCallLog(
                tool_name=tool_name,
                status="success",
                duration_ms=elapsed_ms,
                summary=f"Completed in {attempt + 1} attempt(s)",
            )
        except concurrent.futures.TimeoutError as exc:
            last_err = ToolTimeoutError(f"{tool_name} timed out after {timeout_seconds}s")
        except Exception as exc:
            last_err = exc

        if attempt < max_retries:
            time.sleep(base_backoff * (2**attempt))

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    status = "timeout" if isinstance(last_err, ToolTimeoutError) else "error"
    return None, ToolCallLog(
        tool_name=tool_name,
        status=status,  # type: ignore[arg-type]
        duration_ms=elapsed_ms,
        summary=str(last_err),
    )
