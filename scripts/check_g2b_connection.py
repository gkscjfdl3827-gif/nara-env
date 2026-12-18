"""Probe G2B reachability before the serial production searches.

Some GitHub runners cannot reach g2b.go.kr at all. That is a property of
the runner, not of the monitor, and the next dispatch (2-3 minutes later)
retries on a fresh runner. So an unreachable probe no longer fails the
workflow: it leaves a marker file, and run_source.py / persist_state.py
skip this run quietly. Read-only otherwise: no database opens,
notification sends, or service-key usage.
"""
import sys
from pathlib import Path
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.opening import BASE, UA, read_g2b

MARKER = Path(__file__).resolve().parents[1] / '.g2b_unreachable'


def check_connection():
    try:
        with requests.Session() as session:
            session.headers.update({'User-Agent': UA})
            read_g2b(session, 'get', BASE + '/', timeout=(2, 3))
    except Exception as exc:
        MARKER.write_text(f'{type(exc).__name__}: {exc}\n', encoding='utf-8')
        print(f'::warning::[Preflight] G2B unreachable from this runner '
              f'({type(exc).__name__}); skipping this run, next dispatch retries')
        return False
    MARKER.unlink(missing_ok=True)
    print('[Preflight] G2B connection ready')
    return True


if __name__ == '__main__':
    check_connection()
