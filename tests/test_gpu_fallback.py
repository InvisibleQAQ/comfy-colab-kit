"""COLAB_ACCELERATOR fallback: still one VM per gate, requested one GPU at a time in priority order."""
import json

import pytest

from gate.colab import ColabCLI, ColabError, describe_new_failure, parse_ccu_rate
from gate.config import ConfigError, GpuChoice, Settings, parse_accelerators
from gate.state import State
from tests.fakes import FakeColab
from tests.test_session import make, wait_for

FALLBACK = "G4,H100|A100:high-mem"
NONE_FREE = {"G4", "H100", "A100:high-mem"}


def requested(colab: FakeColab) -> list[str]:
    return [c.split(":", 2)[2] for c in colab.calls if c.startswith("new:")]


def test_parse_accelerators():
    assert parse_accelerators(FALLBACK) == ((GpuChoice("G4"),), (GpuChoice("H100"), GpuChoice("A100", True)))
    assert parse_accelerators(" g4 , h100 | a100:HIGH-MEM ") == parse_accelerators(FALLBACK)
    assert parse_accelerators("") == parse_accelerators("L4") == ((GpuChoice("L4"),),)
    # COLAB_HIGH_MEM=true still puts every choice on the high-RAM shape
    assert parse_accelerators("L4,A100", high_mem=True) == ((GpuChoice("L4", True),), (GpuChoice("A100", True),))
    assert GpuChoice("A100", True).label == "A100 high-RAM" and GpuChoice("G4").label == "G4"
    assert Settings.from_env({"AUTH_DISABLED": "true", "COLAB_ACCELERATOR": FALLBACK}).colab_accelerators \
        == parse_accelerators(FALLBACK)


@pytest.mark.parametrize("raw", ["G4,,H100", "A100-80GB", "A100:80gb", "G4|G4", "H100,h100"])
def test_parse_accelerators_rejects_malformed_specs(raw):
    with pytest.raises(ConfigError):
        parse_accelerators(raw)
    with pytest.raises(ConfigError):
        Settings.from_env({"AUTH_DISABLED": "true", "COLAB_ACCELERATOR": raw})


async def test_free_first_choice_is_the_only_request(tmp_path):
    colab = FakeColab()
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.READY)
    assert requested(colab) == ["G4"]
    assert s.status()["accelerator"] == "G4"


async def test_falls_back_one_gpu_at_a_time_when_g4_has_no_capacity(tmp_path):
    colab = FakeColab(no_capacity={"G4"})
    in_flight, peak = [0], [0]
    real_new = colab.new

    async def counting_new(name, accelerator, high_mem=False):
        in_flight[0] += 1
        peak[0] = max(peak[0], in_flight[0])
        try:
            await real_new(name, accelerator, high_mem)
        finally:
            in_flight[0] -= 1
    colab.new = counting_new
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.READY)
    assert requested(colab) == ["G4", "H100"] and peak[0] == 1
    assert s.accelerator == "H100" and s.status()["accelerator"] == "H100"
    assert json.loads((tmp_path / "session.json").read_text())["accelerator"] == "H100"
    assert any("did not assign a G4: no free machine (503); trying H100" in line for line in s.bus.logs)


async def test_equal_priority_gpus_take_turns_going_first(tmp_path):
    colab = FakeColab(no_capacity=NONE_FREE)
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.FAILED)
    await s.wake(None)  # retry after the failure
    await wait_for(lambda: s.machine.state == State.FAILED)
    assert requested(colab) == ["G4", "H100", "A100:high-mem", "G4", "A100:high-mem", "H100"]


async def test_no_gpu_anywhere_fails_unbilled_and_names_every_refusal(tmp_path):
    t = [1_000_000.0]
    colab = FakeColab(no_capacity=NONE_FREE)
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    s.clock = s.machine.clock = lambda: t[0]
    s._last_accrual = t[0]
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.FAILED)
    assert s.machine.reason == ("no GPU assigned: G4: no free machine (503); H100: no free machine (503); "
                                "A100 high-RAM: no free machine (503)")
    assert not s.vm_assigned and s.accelerator == ""
    t[0] += 600
    await s.stop("auto:failed")
    assert s.machine.state == State.SLEEPING
    assert sum(s.ledger.per_day.values()) == 0


async def test_failed_request_that_still_got_a_vm_is_used_not_doubled(tmp_path):
    colab = FakeColab()

    async def timed_out(name, accelerator, high_mem=False):
        colab.calls.append(f"new:{name}:{accelerator}")
        colab.live.add(name)  # Colab assigned the VM, but the CLI call timed out
        raise ColabError("colab new timed out")
    colab.new = timed_out
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.READY)
    assert requested(colab) == ["G4"] and s.accelerator == "G4"


async def test_unknown_new_assignment_stops_the_fallback(tmp_path):
    colab = FakeColab()

    async def orphaned(name, accelerator, high_mem=False):
        colab.calls.append(f"new:{name}:{accelerator}")
        colab.live.add("?")  # an assignment the CLI could not name
        raise ColabError("colab new timed out")
    colab.new = orphaned
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.FAILED)
    assert requested(colab) == ["G4"]
    assert "not requesting another GPU" in s.machine.reason


async def test_single_accelerator_keeps_the_colab_error(tmp_path):
    colab = FakeColab(no_capacity={"L4"})
    s = make(tmp_path, colab)
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.FAILED)
    assert requested(colab) == ["L4"]
    assert "503" in s.machine.reason and "no GPU assigned" not in s.machine.reason


async def test_ledger_bills_at_the_assigned_gpus_live_rate(tmp_path):
    t = [1_000_000.0]
    colab = FakeColab(no_capacity={"G4"}, rate=15.0)
    s = make(tmp_path, colab, COLAB_ACCELERATOR=FALLBACK, CU_PER_HOUR="10.05")
    s.clock = s.machine.clock = lambda: t[0]
    s._last_accrual = t[0]
    await s.wake(None)
    await wait_for(lambda: s.machine.state == State.READY)
    assert s.status()["cu"]["per_hour"] == 15.0
    t[0] += 3600
    await s.stop("test")
    assert sum(s.ledger.per_day.values()) == pytest.approx(15.0, rel=1e-3)
    assert s.cu_rate == 10.05 and s.accelerator == ""


async def test_zero_or_missing_rate_keeps_cu_per_hour(tmp_path):
    for rate in (0.0, None):
        colab = FakeColab(rate=rate)
        s = make(tmp_path / str(rate), colab)
        await s.wake(None)
        await wait_for(lambda: s.machine.state == State.READY)
        assert s.status()["cu"]["per_hour"] == 1.71


def test_restore_keeps_the_assigned_gpu_and_rate(tmp_path):
    (tmp_path / "session.json").write_text(json.dumps({"state": "ready", "profile": "tiny", "since": 1,
                                                       "accelerator": "H100", "cu_rate": 15.0}))
    s = make(tmp_path, FakeColab())
    s.restore()
    assert s.accelerator == "H100" and s.cu_rate == 15.0


def test_parse_ccu_rate():
    out = "Current balance: 199.83 compute units\nUsage rate: 10.05/hr\nActive assignments: 1\n"
    assert parse_ccu_rate(out) == 10.05
    assert parse_ccu_rate('{"consumptionRateHourly": 4.8}') == 4.8
    assert parse_ccu_rate("[colab] No active sessions found on server.") is None


@pytest.mark.parametrize("msg, why", [
    ("colab new failed (1): ColabRequestError: 503: Service Unavailable", "no free machine (503)"),
    ("colab new failed (1): [colab] Allocation refused (precondition failed). This can mean too many active "
     "sessions", "refused (412: capacity or session limit)"),
    ("colab new failed (1): [colab] Backend rejected accelerator 'H100'. You may not have quota",
     "not available on this account (400)"),
    ("colab new timed out", "request timed out"),
    ("colab new failed (1): something\nRuntimeError: boom", "RuntimeError: boom"),
])
def test_describe_new_failure(msg, why):
    assert describe_new_failure(ColabError(msg)) == why


async def test_colab_cli_sets_high_mem_per_request_and_reads_usage():
    calls = []

    class Recorder(ColabCLI):
        async def _run(self, *args, stdin=None, timeout=600):
            calls.append(args)
            return "Current balance: 5.5 compute units\nUsage rate: 11.77/hr\n"

    r = Recorder()
    await r.new("comfy", "A100", high_mem=True)
    await r.new("comfy", "H100")
    assert calls == [("new", "-s", "comfy", "--gpu", "A100", "--high-mem"), ("new", "-s", "comfy", "--gpu", "H100")]
    assert await r.usage() == (5.5, 11.77)
