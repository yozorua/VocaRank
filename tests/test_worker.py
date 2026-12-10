"""Worker schedule and cron parsing (no database needed)."""
from datetime import datetime

import pytest

from vocarank.jobs.cron import CronSchedule
from vocarank.jobs.schedule import JOBS, JOBS_BY_NAME


def test_cron_fields():
    c = CronSchedule('0 0-7,10-23 * * *')
    assert c.matches(datetime(2026, 12, 10, 7, 0))
    assert not c.matches(datetime(2026, 12, 10, 8, 0))     # the daily 'all' run's hours are skipped
    assert not c.matches(datetime(2026, 12, 10, 9, 0))
    assert c.matches(datetime(2026, 12, 10, 23, 0))
    assert not c.matches(datetime(2026, 12, 10, 23, 1))
    assert CronSchedule('*/15 * * * *').matches(datetime(2026, 12, 10, 3, 45))
    assert not CronSchedule('*/15 * * * *').matches(datetime(2026, 12, 10, 3, 46))
    monday = datetime(2026, 12, 7, 5, 0)                     # 2026-12-07 is a Monday
    assert CronSchedule('0 5 * * 1').matches(monday) and not CronSchedule('0 5 * * 0').matches(monday)
    assert CronSchedule('0 5 * * 7').matches(datetime(2026, 12, 6, 5, 0))   # 7 = Sunday


@pytest.mark.parametrize('bad', ['* * * *', '60 * * * *', '5-1 * * * *', '*/0 * * * *'])
def test_cron_rejects_bad_expressions(bad):
    with pytest.raises(ValueError):
        CronSchedule(bad)


def test_schedule_matches_the_old_crontab():
    # The crontab lines the worker replaced (2026-12-10), plus jobs added since.
    expected = {'views-all': '1 8 * * *', 'views-popular': '0 0-7,10-23 * * *', 'rankings': '10 * * * *',
                'vocaloid-stats': '20 0 * * *', 'backup': '30 4 * * *',
                'artist-stats': '15 * * * *', 'network-graph': '40 0 * * *',   # added 2026-12-10
                'partitions': '25 3 * * *'}                                       # added 2026-12-11
    assert {j.name: j.cron for j in JOBS if j.enabled} == expected
    assert len(JOBS_BY_NAME) == len(JOBS)
    assert all(j.timeout_s > 0 for j in JOBS)


def test_partition_months():
    import datetime
    from vocarank.jobs.partitions import months
    got = list(months(datetime.date(2027, 11, 17), 3))
    assert got == [(datetime.date(2027, 11, 1), datetime.date(2027, 12, 1)),
                   (datetime.date(2027, 12, 1), datetime.date(2028, 1, 1)),
                   (datetime.date(2028, 1, 1), datetime.date(2028, 2, 1))]
