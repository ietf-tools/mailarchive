# Copyright The IETF Trust 2026, All Rights Reserved

"""Build the ml-indexes month objects read by the Cloudflare workers.

One object per public list per month, named "<list name>/<YYYY-MM>.json". It
holds everything about that month that changes as messages arrive, so a
message's own JSON blob never has to: the date index, the thread index, and
the next/previous links and thread snippet of every message page.

    {
      "version": 1,
      "list": "<list name>",
      "month": "<YYYY-MM>",
      "messages": [<entry>, ...],
      "threads": [{"id": <thread id>, "date": <ISO 8601>, "messages": [<entry>, ...]}, ...]
    }

"messages" is every message dated in the month, oldest first. "threads" is
every thread whose first message is dated in the month, oldest first, each
with all of its messages in thread order, including the ones dated in later
months. An entry is

    {"hashcode", "subject", "from", "date", "depth", "thread", "thread_month"}

where "thread_month" names the month object whose "threads" lists the
message's thread. Next and previous are positions in these arrays, not stored
links, so adding a message changes no other entry.

Which objects to write, and when, is decided by archive.derived.
"""

import datetime
import json

from mlarchive.archive.models import Message, Thread
from mlarchive.archive.storage_utils import remove_from_storage, store_bytes

INDEX_VERSION = 1
STORAGE_KIND = 'ml-indexes'


def month_key(date):
    return f'{date.year:04d}-{date.month:02d}'


def month_index_name(list_name, year_month):
    return f'{list_name}/{year_month}.json'


def _month_bounds(year_month):
    year, month = (int(part) for part in year_month.split('-'))
    start = datetime.datetime(year, month, 1, tzinfo=datetime.timezone.utc)
    if month == 12:
        end = start.replace(year=year + 1, month=1)
    else:
        end = start.replace(month=month + 1)
    return start, end


def _entry(message):
    return {
        'hashcode': message.short_hashcode,
        'subject': message.subject,
        'from': message.frm_name,
        'date': message.date.isoformat(),
        # uncapped: the reader applies MAX_THREAD_DEPTH when it renders
        'depth': message.thread_depth,
        'thread': message.thread_id,
        'thread_month': month_key(message.thread.date),
    }


def _entries(messages):
    messages = messages.select_related('thread').only(
        'hashcode', 'subject', 'frm', 'date', 'thread_depth', 'thread_order', 'thread__date')
    return [_entry(message) for message in messages]


def build_month_index(email_list, year_month):
    """Returns the list's month object as a dict, or None for an empty month."""
    start, end = _month_bounds(year_month)
    # id breaks ties between messages with the same date, so the order is total
    messages = _entries(
        Message.objects.filter(email_list=email_list, date__gte=start, date__lt=end)
        .order_by('date', 'id'))
    threads = []
    started = Thread.objects.filter(
        email_list=email_list, date__gte=start, date__lt=end).order_by('date', 'id')
    by_thread = {}
    thread_messages = Message.objects.filter(
        thread__in=[thread.pk for thread in started]).order_by('thread_order', 'id')
    for entry in _entries(thread_messages):
        by_thread.setdefault(entry['thread'], []).append(entry)
    for thread in started:
        # a thread whose messages are all gone is about to be deleted
        if thread.pk in by_thread:
            threads.append({
                'id': thread.pk,
                'date': thread.date.isoformat(),
                'messages': by_thread[thread.pk],
            })
    if not messages and not threads:
        return None
    return {
        'version': INDEX_VERSION,
        'list': email_list.name,
        'month': year_month,
        'messages': messages,
        'threads': threads,
    }


def store_month_index(email_list, year_month):
    """Write the list's month object, or delete it for a private list or an empty month."""
    name = month_index_name(email_list.name, year_month)
    data = None if email_list.private else build_month_index(email_list, year_month)
    if data is None:
        remove_from_storage(kind=STORAGE_KIND, name=name, warn_if_missing=False)
        return
    store_bytes(
        kind=STORAGE_KIND,
        name=name,
        content=json.dumps(data, separators=(',', ':')).encode('utf-8'),
        allow_overwrite=True,
        content_type='application/json')
