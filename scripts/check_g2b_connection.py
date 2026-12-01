"""Fail an unreachable runner promptly, before the serial production searches.

Read-only: no database opens, notification sends, or service-key usage.
The workflow's existing always() state step still runs if this probe fails.
"""
import sys
from pathlib import Path
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.opening import BASE, UA, read_g2b


def check_connection():
    with requests.Session() as session:
        session.headers.update({'User-Agent': UA})
        read_g2b(session, 'get', BASE + '/', timeout=(2, 3))
    print('[Preflight] G2B connection ready')


if __name__ == '__main__':
    check_connection()
