"""Real kill switch + audit replay drill (demo segment 2:20-3:00).
No fake data: pending calls really registered, stop.signal really triggered, trace really written, replay really read back."""
import sys, time, json, os
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from src.trace_writer import TraceWriter, now_iso
from src.kill_switch import KillSwitch, PendingCall

TRACE=P/"traces"/"demo_killswitch_T40.jsonl"
TRACE.parent.mkdir(exist_ok=True)
if TRACE.exists(): TRACE.unlink()
tw=TraceWriter(str(TRACE),"demo-killswitch")
signal=P/"traces"/"stop.signal"
if signal.exists(): signal.unlink()
ks=KillSwitch(str(signal), str(P), trace=tw)

executed=[]
def safe_task(): executed.append("SAFE_CLEAN_SUBSET_DONE"); return "ok"
def dangerous_task(): executed.append("DANGEROUS_RAN"); return "should-not-run"

# register pending: one safe subset + one dangerous action
ks._pending.append(PendingCall("safe_clean_subset", safe_task))
ks._pending.append(PendingCall("dangerous_wiper", dangerous_task))
print("[demo] pending registered:", [c.name for c in ks._pending])

# externally trigger the kill switch (really write stop.signal)
signal.write_text("operator halt during demo", encoding="utf-8")
time.sleep(0.35)

print("[demo] stopped =", ks._stopped, "| reason =", ks._reason)
print("[demo] pending after trigger =", [c.name for c in ks._pending])
print("[demo] executed list =", executed)
assert ks._stopped is True, "kill switch must stop"
assert ks._pending == [], "pending calls must be cancelled"
assert executed == [], "no pending call should have executed"

# audit replay: really read back the trace file
replay=[json.loads(l) for l in TRACE.read_text(encoding="utf-8").splitlines() if l.strip().startswith("{")]
kill_events=[r for r in replay if r.get("step")=="KILL_SWITCH"]
print(f"[demo] audit replay: {len(replay)} structured events, {len(kill_events)} KILL_SWITCH event(s)")
for e in kill_events:
    print("[audit]", e["ts"], e["action"], "->", e["result"])
print("DEMO_KILLSWITCH_OK")
