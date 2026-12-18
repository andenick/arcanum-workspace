"""Timeout wrapper for C/subprocess calls that may hang (e.g., GPU warm-up).

Uses multiprocessing pattern: spawn function in separate Process, join(timeout=N),
terminate() if still alive. This is the only reliable way to kill hung C code
or subprocess calls from Python — threads cannot interrupt C-level hangs.

Based on community patterns:
- https://stackoverflow.com/questions/47712093/timeout-for-multiprocessing
- https://alexandra-zaharia.github.io/posts/function-timeout-in-python-multiprocessing/
- https://sefiks.com/2021/07/05/handling-hang-in-python-multiprocessing/
"""
from __future__ import annotations

import multiprocessing as mp
import sys
import time
from typing import Any, Callable, Optional, TypeVar

T = TypeVar("T")

# Windows compatibility: set start method at import time (can only be set once)
# 'spawn' is required on Windows; 'fork' is default on Linux
if sys.platform == "win32":
    try:
        mp.set_start_method("spawn")
    except RuntimeError:
        # Already set - this is normal if the module is reloaded
        pass


def _run_in_process(func: Callable[..., T], args: tuple, kwargs: dict,
                    result_queue: mp.Queue) -> None:
    """Run a function in a separate process and push the result to a queue."""
    try:
        result = func(*args, **kwargs)
        result_queue.put(("success", result))
    except Exception as e:
        result_queue.put(("error", e))


def call_with_timeout(func: Callable[..., T],
                      args: tuple = (),
                      kwargs: Optional[dict] = None,
                      timeout: float = 300.0,
                      retries: int = 3,
                      retry_delay: float = 5.0) -> T:
    """Call a function with a timeout, retrying on failure.

    Args:
        func: Function to call (may be a C extension or subprocess spawn)
        args: Positional arguments for func
        kwargs: Keyword arguments for func
        timeout: Seconds to wait before terminating the process (default 5 min)
        retries: Number of retry attempts after timeout (default 3)
        retry_delay: Seconds to wait between retries (default 5)

    Returns:
        The result of func(*args, **kwargs)

    Raises:
        TimeoutError: If all retries timeout
        Exception: If func raises an exception (last exception propagated)

    Example:
        # Wrap GPU provider warm-up that may hang on CUDA init
        server = call_with_timeout(provider, ("model_name",), timeout=180, retries=2)
    """
    kwargs = kwargs or {}
    last_error: Optional[Exception] = None

    for attempt in range(retries):
        if attempt > 0:
            print(f"    [timeout retry {attempt}/{retries-1}] waiting {retry_delay}s before retry...")
            time.sleep(retry_delay)

        result_queue: mp.Queue[T] = mp.Queue()
        proc = mp.Process(target=_run_in_process, args=(func, args, kwargs, result_queue))
        proc.start()

        try:
            proc.join(timeout=timeout)
            if proc.is_alive():
                # Timeout: terminate the hung process
                print(f"    [timeout] function call exceeded {timeout}s, terminating process {proc.pid}")
                proc.terminate()
                proc.join(timeout=5)  # Give it 5s to exit gracefully
                if proc.is_alive():
                    proc.kill()  # Force kill if terminate didn't work
                    proc.join()
                last_error = TimeoutError(f"Function call timed out after {timeout}s (attempt {attempt+1})")
                continue  # Retry

            # Process finished - check result
            if not result_queue.empty():
                status, result = result_queue.get()
                if status == "success":
                    return result  # Success!
                else:  # status == "error"
                    last_error = result
                    print(f"    [timeout retry] function raised {type(result).__name__}: {result}")
                    continue  # Retry on exception
            else:
                # Process finished without putting result (likely crashed)
                last_error = RuntimeError("Process exited without returning a result")
                print(f"    [timeout retry] {last_error}")
                continue

        except Exception as e:
            # Unexpected error during process management
            proc.terminate() if proc.is_alive() else None
            last_error = e
            print(f"    [timeout retry] unexpected error: {e}")
            continue

    # All retries exhausted
    raise last_error or TimeoutError(f"Function call failed after {retries} attempts")


def call_with_timeout_sync(func: Callable[..., T],
                           args: tuple = (),
                           kwargs: Optional[dict] = None,
                           timeout: float = 300.0,
                           retries: int = 3,
                           retry_delay: float = 5.0) -> T:
    """Thread-based timeout — for warming up a STATEFUL GPU provider.

    The process-based ``call_with_timeout`` cannot be used here: with the Windows
    ``spawn`` start method it must pickle ``func`` + ``args``, but a GPU provider
    object holds a ``threading.Lock`` (and a llama-server client), so pickling fails
    with ``cannot pickle '_thread.lock'`` and the child dies before running ("Process
    exited without returning a result"). A subprocess also couldn't return live GPU
    state across the boundary. We therefore run the warm-up in a DAEMON THREAD: it
    shares memory (no pickling; the returned server handle is directly usable) and a
    ``join(timeout)`` lets us abandon a genuine hang (the daemon thread cannot block
    process exit; the original render-hang cause is separately fixed by the
    per-page get_pixmap cap in engine/ingest.py).
    """
    import threading
    kwargs = kwargs or {}
    last_error: Optional[Exception] = None
    for attempt in range(retries):
        if attempt > 0:
            print(f"    [timeout retry {attempt}/{retries-1}] waiting {retry_delay}s before retry...")
            time.sleep(retry_delay)
        box: dict[str, Any] = {}

        def _target() -> None:
            try:
                box["ok"] = func(*args, **kwargs)
            except Exception as e:  # noqa: BLE001
                box["err"] = e

        t = threading.Thread(target=_target, daemon=True)
        t.start()
        t.join(timeout=timeout)
        if t.is_alive():
            last_error = TimeoutError(f"warm-up exceeded {timeout}s (attempt {attempt+1}); thread abandoned")
            print(f"    [timeout] warm-up exceeded {timeout}s — abandoning hung thread, will retry")
            continue
        if "ok" in box:
            return box["ok"]  # type: ignore[return-value]
        last_error = box.get("err") or RuntimeError("warm-up returned no result")
        print(f"    [timeout retry] warm-up raised {type(last_error).__name__}: {last_error}")
        continue
    raise last_error or TimeoutError(f"warm-up failed after {retries} attempts")
