"""One global, shared session.

* Exactly one Colab VM per gate. `wake()` is idempotent: whoever calls it while a
  session is booting or ready simply joins it (no second `colab new`).
* All state changes and setup log lines are broadcast to every connected page (SSE).
* State is persisted to STATE_DIR/session.json so a gate restart re-attaches
  instead of launching a duplicate VM.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import tarfile
import tempfile
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import stopper
from .budget import Ledger
from .colab import ColabError, ColabRunner, describe_new_failure
from .config import GpuChoice, Settings, read_secret_file
from .plan import build_fetch_plan, build_plan
from .profiles import Profile
from .state import BOOT_STATES, Event, Machine, State

log = logging.getLogger("gate.session")
#: how long one /_gate/presence ping keeps a page counted as open (the Studio pings every 30 s)
PRESENCE_LEASE_S = 90
MAX_PRESENCE_LEASES = 32

_SECRET_PATTERNS = [
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{20,}", re.IGNORECASE),
    re.compile(r"hf_[A-Za-z0-9]{20,}"),
    re.compile(r"ey[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{6,}"),
    re.compile(r"(?:CF_TUNNEL_TOKEN|HF_TOKEN)['\":= ]+([A-Za-z0-9_\-\.]{20,})"),
]


def redact_secrets(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED_SECRET]", text)
    return text


def _find_repo_root() -> Path:
    # 1. Check current working directory
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "pyproject.toml").is_file():
            return p
    # 2. Check /app (standard Docker container location)
    if Path("/app/pyproject.toml").is_file():
        return Path("/app")
    # 3. Check source file ancestry (editable installs or local checkout)
    cur = Path(__file__).resolve()
    for p in [cur] + list(cur.parents):
        if (p / "pyproject.toml").is_file():
            return p
    return cur.parent.parent


REPO_ROOT = _find_repo_root()


@dataclass
class WakeResult:
    joined: bool
    state: str
    profile: str | None
    refused: str = ""


class Broadcaster:
    def __init__(self, backlog: int = 1000, on_log: Callable[[str], None] | None = None):
        self.subscribers: set[asyncio.Queue] = set()
        self.logs: deque[str] = deque(maxlen=backlog)
        self.total_logs: int = 0
        self.on_log = on_log

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def clear_logs(self) -> None:
        self.logs.clear()
        self.total_logs = 0

    def logs_since(self, since: int) -> list[str]:
        if since <= 0:
            return list(self.logs)
        oldest_index = max(0, self.total_logs - len(self.logs))
        if since <= oldest_index:
            return list(self.logs)
        offset = since - oldest_index
        logs_list = list(self.logs)
        return logs_list[offset:] if offset < len(logs_list) else []

    def publish(self, kind: str, data: Any) -> None:
        if kind == "log":
            s = str(data)
            self.logs.append(s)
            self.total_logs += 1
            if self.on_log:
                try:
                    self.on_log(s)
                except Exception:
                    pass
        for q in list(self.subscribers):
            try:
                q.put_nowait((kind, data))
            except asyncio.QueueFull:
                pass  # slow client; it will resync from /_gate/status


class Session:
    def __init__(self, settings: Settings, profiles: dict[str, Profile], colab: ColabRunner,
                 clock: Callable[[], float] = time.time):
        self.settings, self.profiles, self.colab, self.clock = settings, profiles, colab, clock
        self.machine = Machine(clock=clock)
        self.lock = asyncio.Lock()
        self.state_file = Path(settings.state_dir) / "session.json"
        self.log_file = Path(settings.state_dir) / "session.log"
        self.bus = Broadcaster(backlog=1000, on_log=self._append_log)
        self.ledger = Ledger.load(Path(settings.state_dir) / "cu_ledger.json")
        self.woken_by: str = ""
        self.woken_by_ip: str = ""
        self.last_activity = clock()
        self.client_conns: dict[str, int] = {}
        #: pages the gate cannot see (the Studio through an SSH tunnel) -> lease expiry; they count as open
        #: clients for page_closed while they keep pinging /_gate/presence, but are not activity
        self.presence_leases: dict[str, float] = {}
        self.open_clients = 0
        self.clients_zero_since: float | None = None
        self.queue_busy = False
        self.progress: dict[str, Any] = {}
        #: steps that run concurrently with the main one (e.g. ComfyUI booting during the download)
        self.parallel: dict[str, dict[str, Any]] = {}
        self.stage_durations: dict[str, dict[str, Any]] = {}
        self.workflows: list[str] | None = None
        self._task: asyncio.Task | None = None
        self._fetch_task: asyncio.Task | None = None
        self.on_demand: list[str] = []      # installed workflows whose models are not on the VM yet
        self.fetching: list[str] = []
        self.fetch_error = ""
        self._last_accrual = clock()
        #: a Colab VM exists for this session (`colab new` returned, or one was already running). While
        #: allocating or after a failed allocation there is no VM yet, so nothing is billed.
        self.vm_assigned = False
        #: the COLAB_ACCELERATOR choice Colab assigned (e.g. "G4", "A100 high-RAM"); "" before or if unknown
        self.accelerator = ""
        #: CU burned per hour: CU_PER_HOUR until Colab reports the live rate of the assigned GPU
        self.cu_rate = settings.auto_stop.cu_per_hour
        #: wakes that requested a VM; rotates which of several equal-priority GPUs is asked first
        self._alloc_count = 0
        self.machine.listeners.append(self._on_state_event)

    def _on_state_event(self, ev: Event) -> None:
        now = self.clock()
        st = ev.state.value
        for k, v in self.stage_durations.items():
            if v.get("duration") is None:
                v["duration"] = round(max(0.1, now - v.get("start", now)), 1)
        if st in ("allocating", "installing", "downloading", "booting", "smoke_testing"):
            self.stage_durations[st] = {"start": now, "duration": None}
        elif ev.state == State.READY:
            self.clients_zero_since = now if self.open_clients == 0 else None
            self.touch()
        self.persist()
        self.bus.publish("state", self.status())

    def _append_log(self, line: str) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(redact_secrets(line) + "\n")
        except Exception:
            pass

    def _archive_logs(self) -> None:
        history_dir = Path(self.settings.state_dir) / "history"
        try:
            history_dir.mkdir(parents=True, exist_ok=True)
            if self.log_file.is_file() and self.log_file.stat().st_size > 0:
                ts = int(self.clock())
                dest = history_dir / f"session-{ts}.log"
                shutil.copy2(self.log_file, dest)
            cutoff = self.clock() - 3 * 86400
            for p in history_dir.glob("session-*.log"):
                try:
                    if p.stat().st_mtime < cutoff:
                        p.unlink(missing_ok=True)
                except Exception:
                    pass
        except Exception as e:
            log.warning("log archive/cleanup failed: %s", e)

    # ── persistence ───────────────────────────────────────────────────────
    def persist(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({**self.machine.snapshot(), "workflows": self.workflows,
                                   "woken_by": self.woken_by,
                                   "woken_by_ip": self.woken_by_ip,
                                   "vm_assigned": self.vm_assigned,
                                   "accelerator": self.accelerator,
                                   "cu_rate": self.cu_rate,
                                   "last_activity": self.last_activity,
                                   "progress": self.progress,
                                   "stage_durations": self.stage_durations}))
        tmp.replace(self.state_file)

    def restore(self) -> None:
        if self.state_file.is_file():
            try:
                d = json.loads(self.state_file.read_text())
            except Exception as e:
                log.warning("failed to parse state file %s: %s", self.state_file, e)
                d = {}
            try:
                st = State(d.get("state", "sleeping"))
            except ValueError:
                st = State.SLEEPING
            m = self.machine
            m.state, m.profile, m.reason = st, d.get("profile"), d.get("reason", "")
            m.since, m.session_started = d.get("since", self.clock()), d.get("session_started")
            m.extends_used = int(d.get("extends_used", 0))
            self.workflows = d.get("workflows")
            self.woken_by = str(d.get("woken_by") or "")
            self.woken_by_ip = str(d.get("woken_by_ip") or "")
            self.last_activity = d.get("last_activity", self.clock())
            self.progress = d.get("progress") or {}
            self.stage_durations = d.get("stage_durations") or {}
            # state files written before this flag existed: assume a VM exists unless sleeping (never under-bill)
            self.vm_assigned = bool(d.get("vm_assigned", st != State.SLEEPING))
            self.accelerator = str(d.get("accelerator") or "")
            try:
                self.cu_rate = float(d.get("cu_rate") or self.settings.auto_stop.cu_per_hour)
            except (TypeError, ValueError):
                self.cu_rate = self.settings.auto_stop.cu_per_hour
            if st == State.STOPPING:
                m.state = State.FAILED  # stop was interrupted; tick() will retry it
                m.reason = "stop interrupted by gate restart"
        if self.log_file.is_file():
            try:
                lines = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
                self.bus.clear_logs()
                self.bus.total_logs = len(lines)
                maxlen = self.bus.logs.maxlen or 1000
                for line in lines[-maxlen:]:
                    self.bus.logs.append(line)
            except Exception as e:
                log.warning("failed to restore logs from %s: %s", self.log_file, e)

    async def reconcile(self) -> None:
        """After restart: if we think a VM exists, check Colab still has it."""
        if not self.machine.is_billing:
            return
        try:
            names = await self.colab.sessions()
        except ColabError as e:
            log.warning("reconcile failed: %s", e)
            return
        if self.settings.colab_session_name not in names:
            if self.boot_task_running():
                # a VM that is still being allocated is not listed yet -- do not kill the boot
                return
            async with self.lock:
                self._force(State.SLEEPING, "VM gone (released outside the gate)")
        else:
            try:
                await self.colab.touch_heartbeat(self.settings.colab_session_name)
            except Exception as e:
                log.warning("colab touch_heartbeat failed: %s", e)
            if self.machine.is_booting:
                # setup output stream is lost on restart; the VM keeps booting, readiness is probed via the tunnel
                self.bus.publish("log", "gate restarted during boot; re-attaching and probing backend")

    def _force(self, st: State, reason: str) -> None:
        m = self.machine
        m.state, m.reason, m.since = st, reason, self.clock()
        if st == State.SLEEPING:
            m.session_started = None
            self.woken_by = ""
            self.woken_by_ip = ""
        self.persist()
        self.bus.publish("state", self.status())

    # ── public API ────────────────────────────────────────────────────────
    def status(self) -> dict:
        m = self.machine
        snap = self._snapshot()
        d = stopper.evaluate(self.settings.auto_stop, snap)
        now = self.clock()
        durs = {}
        for k, v in self.stage_durations.items():
            dur = v.get("duration")
            start = v.get("start", now)
            durs[k] = {
                "start": start,
                "duration": dur,
                "elapsed": dur if dur is not None else round(max(0.1, now - start), 1),
            }
        return {
            **m.snapshot(),
            "woken_by": self.woken_by,
            "accelerator": self.accelerator,
            "server_time": now,
            "busy": m.state not in (State.SLEEPING, State.READY, State.FAILED),
            "progress": self.progress,
            "parallel": dict(self.parallel),
            "stage_durations": durs,
            "enable_smoke_test": self.settings.enable_smoke_test,
            "remaining_s": d.remaining_s,
            "warn": d.warn,
            "can_extend": stopper.can_extend(self.settings.auto_stop, m.extends_used),
            "cu": {"today": self.ledger.today(), "month": self.ledger.month(), "balance": self.ledger.balance,
                   "per_hour": self.cu_rate},
            "backend_url": self.settings.backend_url,
            "clients": self.open_clients,
            "default_view": self.settings.default_view,
            "models": {"on_demand": list(self.on_demand), "fetching": list(self.fetching),
                       "fetch_error": self.fetch_error},
        }

    def reload_profiles(self) -> dict[str, str]:
        """Re-read profiles from disk (bind-mounted, read-only) so edits apply on the next wake without a
        restart. Updates the shared dict in place; a profile that fails to load keeps its last good version."""
        from .profiles import load_all
        fresh, errors = load_all(self.settings.profiles, REPO_ROOT)
        for ref, err in errors.items():
            log.warning("profile reload failed for %s: %s (keeping last good)", ref, err)
        # new/changed profiles apply now; removing one from PROFILES needs a restart
        self.profiles.update(fresh)
        return errors

    async def wake(self, profile_id: str | None, by: str = "", ip: str = "", workflows: list[str] | None = None) -> WakeResult:
        async with self.lock:
            if self.machine.state in (State.SLEEPING, State.FAILED):
                self.reload_profiles()
            m = self.machine
            if m.state not in (State.SLEEPING, State.FAILED):
                # someone already started it: join the in-flight / running session
                return WakeResult(True, m.state.value, m.profile)
            pid = profile_id or self.settings.default_profile
            if pid not in self.profiles:
                raise KeyError(pid)
            ok, why = stopper.admit_wake(self.settings.auto_stop, self.clock(), self.ledger.today(),
                                         self.ledger.month(), self.ledger.balance)
            if not ok:
                return WakeResult(False, m.state.value, m.profile, refused=why)
            if m.state == State.FAILED:
                await self._stop_locked("restart after failure")
            self._archive_logs()
            self.bus.clear_logs()
            self.log_file.unlink(missing_ok=True)
            self.stage_durations = {"allocating": {"start": self.clock(), "duration": None}}
            self.woken_by = by or ""
            self.woken_by_ip = ip or ""
            m.profile, self.workflows, self.progress = pid, workflows, {}
            self.parallel = {}
            self.vm_assigned = False
            self.accelerator = ""
            self.cu_rate = self.settings.auto_stop.cu_per_hour
            m.to(State.ALLOCATING, f"wake by {by or ip or 'unknown'}")
            self.last_activity = self.clock()
            self.persist()
            self._task = asyncio.create_task(self._boot(pid))
            return WakeResult(False, m.state.value, pid)

    def can_stop(self, email: str = "", ip: str = "", is_owner: bool = False) -> bool:
        """Evaluate if the caller is authorized to stop this session."""
        if self.machine.state == State.SLEEPING:
            return False

        # 1. Configured super-admin / owner email can always stop
        if is_owner and email and email != "dev@localhost" and self.settings.owner_emails:
            if email.lower() in self.settings.owner_emails:
                return True

        # If owner-only control is enabled, non-owners cannot stop
        if self.settings.owner_only_control and not is_owner:
            return False

        # 2. Check if the caller is the initiator who woke the session
        # 2a. Match by authenticated user email
        if self.woken_by and email and email != "dev@localhost":
            if email.lower() == self.woken_by.lower():
                return True

        # 2b. Match by client IP address
        if self.woken_by_ip and ip:
            if ip.strip() == self.woken_by_ip.strip():
                return True

        # 3. Dev / unauthenticated mode fallback:
        # If caller has dev/general owner identity
        if is_owner and (not self.settings.owner_emails or email.lower() in self.settings.owner_emails):
            # If auth is disabled and we have an initiator IP recorded, enforce IP match
            if email == "dev@localhost" and self.woken_by_ip:
                return False
            return True

        # 4. Fallback if no initiator was recorded (e.g. legacy state)
        if not self.woken_by and not self.woken_by_ip:
            return is_owner or not self.settings.owner_emails

        return False

    async def stop(self, reason: str) -> None:
        async with self.lock:
            await self._stop_locked(reason)

    async def extend(self) -> bool:
        async with self.lock:
            if not stopper.can_extend(self.settings.auto_stop, self.machine.extends_used):
                return False
            self.machine.extends_used += 1
            self.persist()
            self.bus.publish("state", self.status())
            return True

    async def switch(self, profile_id: str, by: str = "", ip: str = "") -> WakeResult:
        """v1: cold switch (stop, then wake with the new profile)."""
        self.reload_profiles()
        if profile_id not in self.profiles:
            raise KeyError(profile_id)
        async with self.lock:
            if self.machine.state == State.READY:
                self.machine.to(State.SWITCHING, f"switch to {profile_id} by {by or ip}")
                await self._stop_locked(f"switch to {profile_id}")
        return await self.wake(profile_id, by=by, ip=ip)

    async def fetch(self, workflow_ids: list[str]) -> str:
        """Download the models of extra workflows onto the running VM (on demand). Returns '' or a refusal."""
        m = self.machine
        if m.state != State.READY or not m.profile:
            return "not_ready"
        if self._fetch_task and not self._fetch_task.done():
            return "fetch_in_progress"
        try:
            plan = build_fetch_plan(self.profiles[m.profile], self.settings, list(workflow_ids))
        except ValueError:
            return "unknown_workflow"
        self.fetching, self.fetch_error = list(workflow_ids), ""
        self.bus.publish("state", self.status())
        self._fetch_task = asyncio.create_task(self._fetch(plan))
        return ""

    async def _fetch(self, plan: dict) -> None:
        name = self.settings.colab_session_name
        fd = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        try:
            json.dump(plan, fd)
            fd.close()
            await self.colab.upload(name, fd.name, "/content/kit/fetch-plan.json")
            code = ("import os, runpy\nos.environ['KIT_PLAN']='/content/kit/fetch-plan.json'\n"
                    "_kit = runpy.run_path('/content/kit/colab/setup.py', run_name='__main__'); del _kit\n")
            async for line in self.colab.exec_stream(name, code, self.settings.auto_stop.boot_timeout_min * 60):
                self.handle_line(line)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self.fetch_error = str(e)[:300]
        finally:
            Path(fd.name).unlink(missing_ok=True)
            self.fetching = []
            self.bus.publish("state", self.status())

    def touch(self) -> None:
        self.last_activity = self.clock()

    def client_opened(self, cid: str = "") -> None:
        key = (cid or "").strip() or "default"
        self.client_conns[key] = self.client_conns.get(key, 0) + 1
        self._count_clients()
        self.bus.publish("state", self.status())

    def client_closed(self, cid: str = "") -> None:
        key = (cid or "").strip() or "default"
        if key in self.client_conns:
            self.client_conns[key] -= 1
            if self.client_conns[key] <= 0:
                self.client_conns.pop(key, None)
        self._count_clients()
        self.bus.publish("state", self.status())

    def presence(self, cid: str = "") -> None:
        """A page that reaches ComfyUI without the gate (the Studio through an SSH tunnel) is still open. Unlike
        touch(), this does not reset the idle timer: an open but unused page still idles out."""
        key = (cid or "").strip()[:64] or "default"
        if key not in self.presence_leases and len(self.presence_leases) >= MAX_PRESENCE_LEASES:
            return
        self.presence_leases[key] = self.clock() + PRESENCE_LEASE_S
        self._count_clients()

    def _count_clients(self) -> None:
        """open_clients = connected tabs + unexpired presence leases; clients_zero_since = when that hit zero."""
        now = self.clock()
        for k in [k for k, t in self.presence_leases.items() if t <= now]:
            del self.presence_leases[k]
        n = len(self.client_conns) + len(self.presence_leases)
        if n:
            self.clients_zero_since = None
        elif self.open_clients:  # just dropped to zero (noticing a lapsed lease late only delays a stop)
            self.clients_zero_since = now
        self.open_clients = n

    # ── internals ─────────────────────────────────────────────────────────
    async def _stop_locked(self, reason: str) -> None:
        m = self.machine
        if m.state == State.SLEEPING:
            return
        if self._task and not self._task.done() and self._task is not asyncio.current_task():
            self._task.cancel()
        self._accrue()  # bill up to now while still in a billing state
        if m.state != State.STOPPING:
            if not m.can(State.STOPPING):
                m.to(State.FAILED, reason)
            m.to(State.STOPPING, reason)
        self.persist()
        try:
            await self.colab.stop(self.settings.colab_session_name)
        except ColabError as e:
            msg = str(e).lower()
            if any(k in msg for k in ("not found", "no such", "404", "unknown", "already")):
                log.info("colab stop %s: instance already gone (%s)", self.settings.colab_session_name, e)
            else:
                self.bus.publish("log", f"stop error: {e}")
                m.to(State.FAILED, f"stop failed: {e}")
                self.persist()
                return
        m.to(State.SLEEPING, reason)
        self.vm_assigned = False
        self.accelerator = ""
        self.cu_rate = self.settings.auto_stop.cu_per_hour
        self.woken_by = ""
        self.woken_by_ip = ""
        self.progress = {}
        self.parallel = {}
        self.on_demand, self.fetching = [], []
        if self._fetch_task and not self._fetch_task.done():
            self._fetch_task.cancel()
        self.persist()
        self.ledger.save()

    def _accrue(self) -> None:
        now = self.clock()
        if self._billing_now():
            self.ledger.add((now - self._last_accrual) / 3600 * self.cu_rate, now)
        self._last_accrual = now

    def _billing_now(self) -> bool:
        """CU accrue in billing states, except while allocating (or failed) before Colab assigned a VM:
        a `colab new` that keeps answering 503 creates no VM and costs nothing."""
        m = self.machine
        if not m.is_billing:
            return False
        return self.vm_assigned or m.state not in (State.ALLOCATING, State.FAILED)

    def _mark_vm_assigned(self) -> None:
        self._accrue()  # close the unbilled allocation interval first
        self.vm_assigned = True
        self.persist()

    async def refresh_usage(self) -> None:
        """Read the CU balance and burn rate from Colab (best effort). The fallback GPUs cost different CU per
        hour, so once a VM exists the ledger accrues at the rate Colab reports instead of CU_PER_HOUR."""
        try:
            balance, rate = await self.colab.usage()
        except Exception as e:  # noqa: BLE001
            log.warning("colab usage failed: %s", e)
            return
        if balance is not None:
            self.ledger.balance = balance
        if rate and rate > 0 and self.vm_assigned and self.machine.is_billing and rate != self.cu_rate:
            self._accrue()  # bill up to now at the old rate
            self.cu_rate = rate
            self.persist()

    def _snapshot(self) -> stopper.Snapshot:
        m = self.machine
        if self.presence_leases:
            self._count_clients()
        return stopper.Snapshot(
            now=self.clock(), state=m.state, state_since=m.since, session_started=m.session_started,
            last_activity=self.last_activity, queue_busy=self.queue_busy, open_clients=self.open_clients,
            clients_zero_since=self.clients_zero_since, extends_used=m.extends_used,
            cu_today=self.ledger.today(), cu_month=self.ledger.month(), cu_balance=self.ledger.balance)

    async def tick(self) -> stopper.Decision:
        self._accrue()
        self.ledger.save()
        d = stopper.evaluate(self.settings.auto_stop, self._snapshot())
        if d.stop:
            self.bus.publish("log", f"auto-stop: {d.reason}")
            await self.stop(f"auto:{d.reason}")
        elif d.warn:
            self.bus.publish("warn", {"warn": d.warn, "remaining_s": d.remaining_s})
        return d

    def _kit_tarball(self, plan: dict) -> str:
        fd = tempfile.NamedTemporaryFile(suffix=".tgz", delete=False)
        colab_dir = REPO_ROOT / "packages/colab" if (REPO_ROOT / "packages/colab").is_dir() else REPO_ROOT / "colab"
        with tarfile.open(fileobj=fd, mode="w:gz") as tar:
            tar.add(colab_dir, arcname="colab",
                    filter=lambda ti: None if "__pycache__" in ti.name else ti)
            data = json.dumps(plan).encode()
            info = tarfile.TarInfo("plan.json")
            info.size = len(data)
            import io
            tar.addfile(info, io.BytesIO(data))
        fd.close()
        return fd.name

    def _bootstrap_code(self) -> str:
        secrets = {}
        tok = read_secret_file(self.settings.cf_tunnel_token_file)
        if tok:
            secrets["CF_TUNNEL_TOKEN"] = tok
        hf = read_secret_file(self.settings.hf_token_file)
        if hf:
            secrets["HF_TOKEN"] = hf
        # secrets travel on stdin only and live in the kernel's memory
        return (
            "import os, json, runpy, subprocess\n"
            "subprocess.run(['bash','-lc','rm -rf /content/kit && mkdir -p /content/kit && "
            "tar -xzf /content/kit.tgz -C /content/kit'], check=True)\n"
            f"os.environ.update(json.loads({json.dumps(json.dumps(secrets))}))\n"
            "os.environ['KIT_PLAN']='/content/kit/plan.json'\n"
            # pass the download tuning through the kernel env: setup.py reads these directly,
            # so they work even if the plan json on the VM is an older shape
            f"os.environ['KIT_MODEL_STORE']={json.dumps(self.settings.model_store)}\n"
            f"os.environ['KIT_DL_CONNS']={json.dumps(str(self.settings.download_connections))}\n"
            # assign the result: a bare expression would make IPython pretty-print setup.py's globals
            "_kit = runpy.run_path('/content/kit/colab/setup.py', run_name='__main__'); del _kit\n"
        )

    def handle_line(self, line: str) -> None:
        """Parse setup.py protocol lines; everything is also forwarded as a log line."""
        clean = redact_secrets(line)
        if clean.startswith("KIT_KEEPALIVE"):
            return  # keepalive ping to prevent Colab idle reaper; don't flood logs
        self.bus.publish("log", clean)
        parts = clean.split(" ", 3)
        if clean.startswith("KIT_STAGE ") and len(parts) >= 3:
            self.machine.on_stage(parts[1], parts[2])
            self.progress["stage"] = parts[1]
            if parts[2] == "done" and len(parts) >= 4:
                try:
                    dur = float(parts[3])
                    smap = {"bootstrap": "installing", "deps": "installing", "download": "downloading",
                            "comfy_boot": "booting", "smoke": "smoke_testing"}
                    gk = smap.get(parts[1])
                    if gk and gk in self.stage_durations:
                        # bootstrap and deps both map to "installing": accumulate instead of
                        # overwriting, so the UI shows the real install time
                        prev = self.stage_durations[gk].get("duration", 0.0) or 0.0
                        self.stage_durations[gk]["duration"] = round(prev + dur, 1)
                except ValueError:
                    pass
        elif clean.startswith("KIT_PARALLEL ") and len(parts) >= 3:
            name, what = parts[1], parts[2]
            info: dict[str, Any] = {"state": "running" if what == "start" else "done"}
            if what == "start":
                info["start"] = self.clock()
            elif len(parts) >= 4:
                try:
                    info["duration"] = round(float(parts[3]), 1)
                except ValueError:
                    pass
            self.parallel[name] = info
            self.bus.publish("state", self.status())
        elif clean.startswith("KIT_PROGRESS ") and len(parts) >= 3:
            try:
                self.progress[parts[1]] = json.loads(clean.split(" ", 2)[2])
            except ValueError:
                pass
            self.bus.publish("progress", self.progress)
        elif clean.startswith(("KIT_FETCHED", "KIT_FETCH_FAILED")):
            try:
                d = json.loads(clean.split(" ", 1)[1])
            except (IndexError, ValueError):
                d = {}
            if clean.startswith("KIT_FETCHED"):
                self.on_demand = [w for w in self.on_demand if w not in (d.get("workflows") or [])]
            else:
                self.fetch_error = str(d.get("error", "fetch failed"))
            self.bus.publish("state", self.status())
        elif clean.startswith("KIT_READY"):
            if self.machine.state != State.READY and self.machine.can(State.READY):
                self.clients_zero_since = self.clock() if self.open_clients == 0 else None
                self.touch()
                self.machine.to(State.READY, "ComfyUI ready")
        elif clean.startswith("KIT_FAILED"):
            if self.machine.state not in (State.FAILED, State.STOPPING, State.SLEEPING):
                self.machine.to(State.FAILED, clean[len("KIT_FAILED"):].strip() or "setup failed")
        self.persist()

    async def _boot(self, pid: str) -> None:
        name = self.settings.colab_session_name
        try:
            plan = build_plan(self.profiles[pid], self.settings, self.workflows)
            self.on_demand, self.fetching, self.fetch_error = sorted(plan.get("on_demand") or {}), [], ""
            # a fresh boot must not inherit the previous session's download telemetry
            # (stale bytes/ETA would be shown next to "allocating")
            self.progress = {}
            self.parallel = {}
            listed = await self.colab.sessions()
            if name not in listed:
                await self._allocate(name, len(listed))
            self._mark_vm_assigned()
            await self.refresh_usage()
            tgz = self._kit_tarball(plan)
            try:
                await self.colab.upload(name, tgz, "/content/kit.tgz")
            finally:
                Path(tgz).unlink(missing_ok=True)
            if not await self.colab.wait_for_kernel(name):
                raise ColabError("kernel did not become ready after upload")
            self.machine.to(State.INSTALLING, "setup started")
            self.persist()
            timeout = self.settings.auto_stop.boot_timeout_min * 60
            for attempt in range(1, 4):
                try:
                    async for line in self.colab.exec_stream(name, self._bootstrap_code(), min(timeout, 900)):
                        self.handle_line(line)
                    break
                except ColabError as ce:
                    if self.machine.state not in (State.READY, State.FAILED) and attempt < 3 and not self.progress.get("stage"):
                        self.bus.publish("log", f"Colab kernel connection reset; retrying ({attempt}/3) in 3s …")
                        await asyncio.sleep(3)
                        continue
                    raise
            if self.machine.state not in (State.READY, State.FAILED):
                self.machine.to(State.FAILED, "setup ended without KIT_READY")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("boot failed")
            self.bus.publish("log", f"boot error: {e}")
            if self.machine.state not in (State.FAILED, State.STOPPING, State.SLEEPING):
                self.machine.to(State.FAILED, str(e)[:300])
        finally:
            self.persist()

    def _gpu_order(self) -> list[GpuChoice]:
        """COLAB_ACCELERATOR's choices in the order to request them. Choices of equal priority take turns going
        first from one wake to the next, so neither is preferred."""
        order: list[GpuChoice] = []
        for tier in self.settings.colab_accelerators:
            k = self._alloc_count % len(tier)
            order += tier[k:] + tier[:k]
        self._alloc_count += 1
        return order

    async def _allocate(self, name: str, listed: int) -> None:
        """Get one VM from Colab: request the GPUs in priority order, one at a time, and move to the next only
        after Colab refused the previous one (no capacity, 503). `listed` = assignments before the first try."""
        order = self._gpu_order()
        failures: list[str] = []
        for i, gpu in enumerate(order):
            if i:
                # a refused or timed-out request must not have left a VM behind before we ask for another GPU
                names = await self.colab.sessions()
                if name in names:
                    self.accelerator = order[i - 1].label
                    self.bus.publish("log", f"Colab assigned the {self.accelerator} VM after all; using it")
                    return
                if len(names) > listed:
                    raise ColabError(f"a new Colab assignment appeared after the {order[i - 1].label} request failed; "
                                     "not requesting another GPU (check `colab sessions`)")
            more = f" (choice {i + 1}/{len(order)})" if len(order) > 1 else ""
            self.bus.publish("log", f"allocating Colab {gpu.label} VM{more} …")
            try:
                await self.colab.new(name, gpu.gpu, high_mem=gpu.high_mem)
            except ColabError as e:
                if len(order) == 1:
                    raise
                why = describe_new_failure(e)
                failures.append(f"{gpu.label}: {why}")
                then = f"; trying {order[i + 1].label}" if i + 1 < len(order) else ""
                self.bus.publish("log", f"Colab did not assign a {gpu.label}: {why}{then}")
                continue
            self.accelerator = gpu.label
            if len(order) > 1:
                self.bus.publish("log", f"Colab assigned a {gpu.label} VM")
            return
        raise ColabError("no GPU assigned: " + "; ".join(failures))

    def boot_task_running(self) -> bool:
        return bool(self._task and not self._task.done())

    def is_boot_state(self) -> bool:
        return self.machine.state in BOOT_STATES
