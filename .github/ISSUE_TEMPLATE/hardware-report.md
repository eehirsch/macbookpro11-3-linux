---
name: Hardware report
about: Share a wake timing, a boot result or a failure from your Mac.
title: "[Hardware] "
---

Existing observations are welcome. Please do not repeat a failed boot or suspend just to fill in this form. Omit serial numbers, usernames, network names, disk IDs, EDID, full logs, boot commands and boot images.

## Setup

- Mac model identifier and GPU driving the panel
- Distribution, kernel release and desktop
- Internal or external display, AC or battery
- Project revision and components actually used, if any

## What happened

Describe the last visible step and whether a forced restart was needed. Distinguish s2idle, S3 and hibernation if known.

## Measurements

If available, paste just the summary from `python3 -IB tools/resume_times.py`. Record perceived screen wake separately. For battery readings include elapsed time, units and time spent awake.

## After wake

Did the display, session lock, all logical CPUs and networking return? Note any issue with the fallback boot or recovery steps.
