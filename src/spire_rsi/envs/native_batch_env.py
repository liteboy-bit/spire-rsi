"""Thin ctypes adapter for `fast_native_runtime` ABI v2.

The wrapper mirrors the minimal capture helper used by SpireAdvisor's tests and
adds batch reset/step/release calls. It is intentionally small: game-specific
frame parsing is delegated to `spire.proto` from the SpireAdvisor checkout.

The native binary is not shipped in this repository. Set SPIRE_FAST_RUNTIME and
SPIRE_ADVISOR_SERVER (or pass paths explicitly) before using this class.
"""

from __future__ import annotations

import ctypes as C
import os
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

_REQ_DT = np.dtype(
    [
        ("operation", "<i4"),
        ("_pad", "<i4"),
        ("handle", "<u8"),
        ("step_id", "<i4"),
        ("action_index", "<i4"),
        ("data", "<u8"),
        ("data_len", "<u8"),
    ]
)

_SUMMARY_DT = np.dtype(
    [
        ("handle", "<u8"),
        ("status", "<i4"),
        ("step_id", "<i4"),
        ("decision_kind", "<u4"),
        ("sub_kind", "<u4"),
        ("acting_seat", "<i4"),
        ("n_actions", "<u4"),
        ("wire_result", "<i4"),
        ("outcome_reason", "<i4"),
        ("round", "<i4"),
        ("floor", "<i4"),
        ("player_hp", "<i4"),
        ("player_max_hp", "<i4"),
        ("player_block", "<i4"),
        ("total_enemy_hp", "<i4"),
        ("potions_used", "<i4"),
        ("gold", "<i4"),
    ]
)

FT_OP_RESET = 1
FT_OP_STEP = 3
FT_OP_RELEASE = 5


class _FtBatchView(C.Structure):
    _fields_ = [
        ("summaries_ptr", C.c_void_p),
        ("n_summaries", C.c_size_t),
        ("obs_ptr", C.c_void_p),
        ("obs_len", C.c_size_t),
        ("offsets_ptr", C.c_void_p),
        ("status", C.c_int32),
        ("error_ptr", C.POINTER(C.c_uint8)),
        ("error_len", C.c_size_t),
    ]


def _candidate_server_dirs() -> list[Path]:
    """Best-effort locations for a sibling SpireAdvisor checkout."""

    here = Path(__file__).resolve()
    # .../work/spire-rsi/src/spire_rsi/envs/native_batch_env.py
    work_dir = here.parents[4]
    return [work_dir / "spire-advisor" / "server"]


def _load_proto(server_dir: Path | None) -> Any:
    """Import SpireAdvisor's frame protocol lazily.

    The research package stays importable without the SpireAdvisor checkout;
    only the native adapter needs its message types.
    """

    candidates: list[Path] = []
    env_dir = os.environ.get("SPIRE_ADVISOR_SERVER")
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    if server_dir is not None:
        candidates.append(Path(server_dir).expanduser())
    candidates.extend(_candidate_server_dirs())

    for candidate in candidates:
        if candidate.is_dir() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))

    try:
        from spire import proto  # type: ignore
    except Exception as exc:  # noqa: BLE001 - add context for a missing checkout
        raise RuntimeError(
            "Unable to import spire.proto. Set SPIRE_ADVISOR_SERVER to the "
            "spire-advisor/server directory."
        ) from exc
    return proto


class NativeBatchEnv:
    """ctypes wrapper around the Spire Rust runtime ABI v2."""

    def __init__(
        self,
        library_path: str | Path,
        *,
        threads: int = 2,
        vocab_dir: str | Path | None = None,
        expected_abi_version: int = 2,
        server_dir: str | Path | None = None,
    ) -> None:
        self.library_path = Path(library_path).expanduser().resolve()
        if not self.library_path.is_file():
            raise FileNotFoundError(f"native runtime not found: {self.library_path}")

        if vocab_dir is not None:
            vocab = Path(vocab_dir).expanduser().resolve()
            if vocab.is_dir():
                os.environ["FAST_NATIVE_VOCAB_DIR"] = str(vocab)
        os.environ.setdefault("FAST_NATIVE_ALLOC", "system")

        self._proto = _load_proto(Path(server_dir) if server_dir else None)
        self._lib = C.CDLL(str(self.library_path))
        self._lib.ft_abi_version_v2.argtypes = []
        self._lib.ft_abi_version_v2.restype = C.c_uint32
        self._lib.ft_create_v2.argtypes = [C.c_size_t, C.c_int32]
        self._lib.ft_create_v2.restype = C.c_void_p
        self._lib.ft_destroy_v2.argtypes = [C.c_void_p]
        self._lib.ft_destroy_v2.restype = None
        self._lib.ft_batch_run_v2.argtypes = [
            C.c_void_p,
            C.c_void_p,
            C.c_size_t,
            C.POINTER(_FtBatchView),
        ]
        self._lib.ft_batch_run_v2.restype = C.c_int32
        self._lib.ft_free_buf_v2.argtypes = [C.POINTER(C.c_uint8), C.c_size_t]
        self._lib.ft_free_buf_v2.restype = None

        abi = int(self._lib.ft_abi_version_v2())
        if abi != expected_abi_version:
            raise RuntimeError(f"native ABI mismatch: got {abi}, expected {expected_abi_version}")

        ctx = self._lib.ft_create_v2(max(1, int(threads)), 0)
        if not ctx:
            raise RuntimeError("ft_create_v2 returned NULL")
        self._ctx: int | None = int(ctx)
        self._view = _FtBatchView()

    @property
    def abi_version(self) -> int:
        return int(self._lib.ft_abi_version_v2())

    def _run(self, reqs: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if self._ctx is None:
            raise RuntimeError("native context is closed")
        n = len(reqs)
        if n == 0:
            return (
                np.empty(0, dtype=_SUMMARY_DT),
                np.zeros(1, dtype=np.int64),
                np.zeros(0, dtype=np.uint8),
            )
        rc = int(
            self._lib.ft_batch_run_v2(
                self._ctx,
                int(reqs.ctypes.data),
                n,
                C.byref(self._view),
            )
        )
        if rc != 0:
            msg = ""
            if int(self._view.error_len) > 0 and bool(self._view.error_ptr):
                msg = C.string_at(
                    self._view.error_ptr,
                    int(self._view.error_len),
                ).decode("utf-8", "replace")
                self._lib.ft_free_buf_v2(self._view.error_ptr, self._view.error_len)
            raise RuntimeError(f"ft_batch_run_v2 failed rc={rc}: {msg}")

        summaries = np.empty(n, dtype=_SUMMARY_DT)
        C.memmove(
            int(summaries.ctypes.data),
            self._view.summaries_ptr,
            n * summaries.dtype.itemsize,
        )
        offsets = np.empty(n + 1, dtype=np.int64)
        C.memmove(
            int(offsets.ctypes.data),
            self._view.offsets_ptr,
            (n + 1) * offsets.dtype.itemsize,
        )
        arena_len = int(self._view.obs_len)
        if arena_len > 0:
            arena = np.empty(arena_len, dtype=np.uint8)
            C.memmove(int(arena.ctypes.data), self._view.obs_ptr, arena_len)
        else:
            arena = np.zeros(0, dtype=np.uint8)
        return summaries, offsets, arena

    def _encode_reset_buffer(self, cmd: Any) -> np.ndarray:
        wire = self._proto.encode_reset(cmd)
        payload = wire[4:] if len(wire) == 68 else wire
        return np.frombuffer(payload, dtype=np.uint8).copy()

    def reset(self, cmd: Any) -> tuple[int, Any]:
        """Reset one episode and return (handle, parsed Frame)."""

        buf = self._encode_reset_buffer(cmd)
        reqs = np.zeros(1, dtype=_REQ_DT)
        reqs[0]["operation"] = FT_OP_RESET
        reqs[0]["data"] = int(buf.ctypes.data)
        reqs[0]["data_len"] = len(buf)
        summaries, offsets, arena = self._run(reqs)
        if int(summaries[0]["status"]) != 0:
            raise RuntimeError(f"reset failed status={int(summaries[0]['status'])}")
        frame_bytes = bytes(arena[int(offsets[0]) : int(offsets[1])])
        return int(summaries[0]["handle"]), self._proto.parse_frame(frame_bytes)

    def reset_many(self, cmds: Sequence[Any]) -> list[tuple[int, Any]]:
        """Reset a batch of episodes."""

        if not cmds:
            return []
        buffers = [self._encode_reset_buffer(cmd) for cmd in cmds]
        reqs = np.zeros(len(cmds), dtype=_REQ_DT)
        for index, buf in enumerate(buffers):
            reqs[index]["operation"] = FT_OP_RESET
            reqs[index]["data"] = int(buf.ctypes.data)
            reqs[index]["data_len"] = len(buf)
        summaries, offsets, arena = self._run(reqs)

        results: list[tuple[int, Any]] = []
        for index in range(len(cmds)):
            if int(summaries[index]["status"]) != 0:
                raise RuntimeError(
                    f"reset[{index}] failed status={int(summaries[index]['status'])}"
                )
            frame_bytes = bytes(arena[int(offsets[index]) : int(offsets[index + 1])])
            results.append((int(summaries[index]["handle"]), self._proto.parse_frame(frame_bytes)))
        return results

    def step(
        self,
        handle: int,
        action: int,
        step_id: int,
    ) -> Any | None:
        """Step one episode; return a Frame when the runtime emits an observation."""

        return self.step_many([handle], [action], [step_id])[0]

    def step_many(
        self,
        handles: Sequence[int],
        actions: Sequence[int],
        step_ids: Sequence[int],
    ) -> list[Any | None]:
        """Step a batch of episodes."""

        if not (len(handles) == len(actions) == len(step_ids)):
            raise ValueError("handles, actions, and step_ids must have the same length")
        if not handles:
            return []
        reqs = np.zeros(len(handles), dtype=_REQ_DT)
        reqs["operation"] = FT_OP_STEP
        reqs["handle"] = [int(handle) for handle in handles]
        reqs["action_index"] = [int(action) for action in actions]
        reqs["step_id"] = [int(step_id) for step_id in step_ids]
        summaries, offsets, arena = self._run(reqs)

        results: list[Any | None] = []
        for index in range(len(handles)):
            failed = int(summaries[index]["status"]) != 0
            empty = int(offsets[index + 1]) <= int(offsets[index])
            if failed or empty:
                results.append(None)
                continue
            frame_bytes = bytes(arena[int(offsets[index]) : int(offsets[index + 1])])
            frame = self._proto.parse_frame(frame_bytes)
            results.append(frame if frame.is_obs else None)
        return results

    def release(self, handles: Iterable[int]) -> None:
        """Release episode handles back to the runtime."""

        values = [int(handle) for handle in handles if handle]
        if not values or self._ctx is None:
            return
        reqs = np.zeros(len(values), dtype=_REQ_DT)
        reqs["operation"] = FT_OP_RELEASE
        reqs["handle"] = values
        self._run(reqs)

    def close(self) -> None:
        if self._ctx is not None:
            self._lib.ft_destroy_v2(self._ctx)
            self._ctx = None

    def __enter__(self) -> NativeBatchEnv:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # pragma: no cover - interpreter shutdown
            pass
