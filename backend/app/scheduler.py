"""Trigger the protected sync endpoint from a durable platform cron job."""
import os

import httpx


def main():
    base_url=os.getenv('SCHEDULER_BASE_URL','').strip().rstrip('/')
    secret=os.getenv('SCHEDULER_SECRET','').strip()
    if not base_url.startswith('https://'):
        raise SystemExit('SCHEDULER_BASE_URL must be an HTTPS URL.')
    if not secret:
        raise SystemExit('SCHEDULER_SECRET is required.')

    try:
        response=httpx.post(
            base_url+'/api/v1/sync/scheduled',
            headers={'X-Scheduler-Secret':secret},
            timeout=httpx.Timeout(3600.0,connect=15.0),
        )
        response.raise_for_status()
        payload=response.json()
    except (httpx.HTTPError,ValueError) as error:
        raise SystemExit(f'Scheduled synchronization request failed: {error}') from error

    batch=payload.get('batch') or {}
    print(
        'Scheduled synchronization response: '
        f"status={payload.get('status')}, requested={batch.get('requested',0)}, "
        f"succeeded={batch.get('succeeded',0)}, partial={batch.get('partial',0)}, "
        f"failed={batch.get('failed',0)}, skipped={batch.get('skipped',0)}."
    )
    if payload.get('status')=='error':
        raise SystemExit('The scheduled synchronization run failed; inspect Operations for per-profile reasons.')


if __name__=='__main__':
    main()
