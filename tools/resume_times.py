"""Read S3 timings from one boot's kernel journal. Never request sleep."""
import argparse
import json
import re
import subprocess
import sys


def stamp(event):
    value = event.get('_SOURCE_MONOTONIC_TIMESTAMP')
    if isinstance(value, (int, str)) and str(value).isascii() and str(value).isdigit():
        return int(value)
    return None


def cycles(events):
    """Separate cycles even when a marker is missing its source timestamp."""
    sample = None
    for event in events:
        line = event.get('MESSAGE')
        if not isinstance(line, str):
            continue
        line = line.strip()
        t = stamp(event)
        if line.startswith('PM: suspend entry'):
            if sample is not None:
                yield sample
            sample = None
            if line == 'PM: suspend entry (deep)':
                sample = {'entry': t, 'starts': {}, 'ends': {}}
        elif sample is None:
            continue
        elif line == 'PM: suspend exit':
            sample['exit'] = t
            yield sample
            sample = None
        elif line == 'ACPI: PM: Low-level resume complete':
            sample['resume'] = t
        elif line == 'ACPI: PM: Waking up from system sleep state S3':
            sample['wake'] = t
        elif line.startswith('Enabling non-boot CPUs'):
            sample['enable'] = t
        elif match := re.search(r'Booting Node \d+ Processor (\d+) APIC', line):
            sample['starts'][int(match[1])] = t
        elif match := re.fullmatch(r'CPU(\d+) is up', line):
            sample['ends'][int(match[1])] = t
    if sample is not None:
        yield sample


def report(sample):
    """Return only timings and logical CPU numbers. Never echo journal text."""
    times = [sample.get(k) for k in ('entry', 'resume', 'wake', 'exit')]
    if None in times or times != sorted(times):
        return 'Incomplete or unordered S3 markers. No reliable kernel timing.'
    _, start, _, end = times
    output = [f'Low-level resume to PM exit {(end-start)/1e6:.3f} s']
    enable = sample.get('enable')
    online = {i: t for i, t in sample['ends'].items() if t is not None and start <= t <= end}
    if enable is not None and online and start <= enable <= min(online.values()):
        output.append(f'Enabling secondary CPUs to last observed online message {(max(online.values())-enable)/1e6:.3f} s')
    for cpu, t in sorted(sample['starts'].items()):
        if t is not None and cpu in online and start <= t <= online[cpu]:
            output.append(f'  CPU{cpu} {(online[cpu]-t)/1e6:.3f} s')
    return '\n'.join(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('boot', nargs='?', default='0', help='boot offset, e.g. 0 (current) or -1 (previous)')
    args = parser.parse_args(argv)
    if not re.fullmatch(r'-?[0-9]+', args.boot):
        parser.error('expected a numeric boot offset')
    try:
        raw = subprocess.check_output([
            'journalctl', '-k', '--boot=' + args.boot, '--no-pager', '-o', 'json',
            '--output-fields=MESSAGE,_SOURCE_MONOTONIC_TIMESTAMP',
            '-g', 'PM: |Enabling non-boot CPUs|Booting Node|CPU[0-9]+ is up',
        ], text=True)
        samples = list(cycles(map(json.loads, raw.splitlines())))
    except (OSError, subprocess.CalledProcessError, ValueError):
        print('Cannot read matching kernel journal records. Check boot offset and journal access.',
              file=sys.stderr)
        return 1
    if not samples:
        print('No deep sleep entry found in available records.')
    for n, sample in enumerate(samples, 1):
        print(f'Deep attempt {n}')
        print(report(sample))
    return 0


if __name__ == '__main__':
    sys.exit(main())
