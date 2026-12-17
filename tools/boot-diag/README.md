# Boot diagnostics

Tooling used to investigate boot time and per-boot display instability on the
Coralboard SL (2.8" DSI panel). Kept here so the investigation is reproducible.

- `bootprobe.sh` - runs on the board; appends one signature block per boot to
  `/home/root/boot_signatures.log` (underruns, service state, app fps, fb
  geometry, display-controller interrupt rate, OOM count).
- `boot_orchestrator.py` - runs on the workstation; cycles the board over
  serial (login, settle, run probe, reboot) and records cycle boundaries.
- `parse_sigs.py` - parses `boot_signatures.log` into a table and flags
  rate collapses, service failures, OOMs, in-run underruns.

Findings so far: the per-boot color/rolling lottery is invisible to every
software-visible counter (display-controller rate ~61/s on all sampled boots,
good and bad alike); one mid-run OOM kill was caught and mitigated by
preloading the model before the camera starts.
