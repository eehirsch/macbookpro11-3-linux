# What worked on one MacBookPro11,3

The internal panel ran on Intel Iris Pro P5200 graphics. With Nouveau managing the GeForce GT 750M without driving a display, the machine completed three supervised S3 cycles. Moving secondary CPU startup out of early resume reduced the measured kernel interval from **18.255 s to 2.544 s on AC**. A battery run measured **2.560 s**.

These are individual observations from one eight-thread Core i7-4960HQ machine with Omarchy 4.6.1-1 and kernel `7.3.6-17-omarchy`. The panel ran at 2880 × 1800, 59.99 Hz and 2× scaling. The tests used the internal display with no dock.

**Validation boundary.** The fast cycles used temporary helpers for one lid closure at a time. The subsequent persistent systemd hooks passed offline tests and live preflight on the test machine. A physical suspend and resume through those hooks and a cold startup on battery remained untested at the time of this report. The ordinary NVIDIA entry remained the boot default.

## Resume timing

| Configuration | Supply | Kernel resume | Secondary CPU startup during that interval |
| --- | --- | ---: | ---: |
| Earlier NVIDIA display boot, i915 blacklisted | Unverified | 18.211 s | 15.887 s |
| Managed Intel display, normal CPU sequence | AC | 18.255 s | 15.970 s |
| Managed Intel display, temporary CPU workaround | AC | 2.544 s | Deferred |
| Managed Intel display, temporary CPU workaround | Battery | 2.560 s | Deferred |

The comparable delay on NVIDIA and Intel put the focus on CPU startup. During the first managed Intel cycle, CPU3 alone took 5.932 s to come online. The workaround took logical CPUs 7 through 1 offline before suspend, kept CPU0 online, then restored the others after the kernel resumed. All eight came back. The AC trial felt immediate to the operator. No independent measurement of physical lid opening to visible pixels was made.

The interval runs from `ACPI: PM: Low-level resume complete` to `PM: suspend exit`. It excludes firmware time before the first marker and any later work, including completion of CPU restoration, Wi-Fi reconnection and unlock. On battery, the helper confirmed restoration about 0.7 s after kernel exit and Wi-Fi reconnected about 4.9 s after exit despite a scan warning. Intel rendering and the session lock also recovered.

Earlier Intel configurations without managed Nouveau hung during real deep sleep and required forced resets. Simulated suspend stages had passed. Those earlier logs stop at the start of the attempt, so they cannot establish where the machine hung. These observations do not establish that one graphics change alone fixed that failure.

## Two battery intervals

| Observed configuration | Asleep | Awake within sample | Charge before → first return | Loss | Approx. interval power |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier Intel display, NVIDIA unbound, s2idle | 915.260 s | 3.36 s | 9,048 → 8,656 mAh | 392 mAh (4.20%) | 19 W |
| Managed Intel display, fast S3 | 916.666 s | 4.097 s | 9,255 → 9,250 mAh | 5 mAh (0.054%) | 0.244 W |

Both endpoints were discharging. The denominator was 9,333 mAh, the measured full charge. The battery reported 105% when full, making the desktop percentage a poor basis for comparison. GPU management and sleep mode *both* changed. The two samples cannot isolate how much either change contributed.

The S3 sample lost only 5 mAh by the first reading. The meter read 9,245 mAh about three seconds later and 9,241 mAh about eight seconds later. Including those eight seconds awake gives a loss of 14 mAh (0.15%). The comparable s2idle loss after another 7.25 s awake was 401 mAh. Meter resolution, update lag and awake power matter at this scale. These short trials do not predict overnight drain.

## Check existing records first

From the project root, run the read-only analyzer with Python 3.9 or newer and access to the local kernel journal. These commands read the current and previous boots, respectively.

```sh
python3 -IB tools/resume_times.py
python3 -IB tools/resume_times.py -1
```

The tool reads `journalctl -k` JSON and uses the kernel's `_SOURCE_MONOTONIC_TIMESTAMP` in microseconds. The journal may receive a batch of suspended messages together. Its arrival times and the time logind reports an open lid can therefore hide most of the delay. The tool requires deep entry, low-level resume, an explicit ACPI wake from S3 and kernel exit in order. It reports incomplete attempts separately. Missing records alone cannot distinguish a hang from an unavailable journal. Secondary CPU durations cover the observed messages inside that interval only.

Run the synthetic tests without suspending or querying the journal.

```sh
python3 -IB tools/test_resume_times.py
```

## Evaluate a configured machine

1. Keep a tested recovery path. Save work and use AC for the first supervised cycle. Verify the exact machine, kernel, driver ordering, working panel, enabled lid wake and clean hook preflight. Keep the lid open if any check fails. Avoid mixing temporary helpers and installed hooks.
2. Record the state below before and after each cycle. The persistent hooks should leave `[s2idle] deep` selected while awake, with CPUs `0-7` online. A bracketed awake mode alone cannot establish which sleep state ran.
3. On a desk with no external display, lock the session and confirm it is secure. Close the lid once for about 30 seconds, open it and time the visible response separately. Check for one additional success, no additional failures, a complete S3 sequence, CPU restoration, lock, display and network recovery. A safe fallback to light sleep can also increment the success counter. Stop if the logs show a failed restore or if a forced restart was needed.
4. Only after a successful short cycle, repeat on battery with adequate charge. Allow discharge to settle first. Use an external timer for about 15 minutes. Keep power disconnected until after follow-up readings. For comparable endpoints, sample the battery immediately before sleep and on first return with a local recorder. A reading taken after unlock includes more awake time.

```sh
cat /sys/devices/system/cpu/online /sys/power/mem_sleep /sys/power/pm_test
cat /sys/power/suspend_stats/success /sys/power/suspend_stats/fail
journalctl -b -u systemd-suspend.service --no-pager
python3 -IB tools/resume_times.py
```

For the battery calculation, take the change in `CLOCK_BOOTTIME - CLOCK_MONOTONIC` as estimated time asleep. The change in `CLOCK_MONOTONIC` gives the awake component. Read `charge_now` and `charge_full` in µAh and `voltage_now` in µV from the battery power supply. Require stable full charge and discharging status at both ends. Divide lost charge by full charge for the fractional loss. Multiply lost µAh by mean endpoint µV and divide by 10¹² for estimated Wh. Divide by the **whole sample interval** in hours for average watts. A zero or negative change does not establish zero power draw.
