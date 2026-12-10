# Copyright The IETF Trust 2026, All Rights Reserved
"""Reconcile the derived artifacts with the database.

derived.emit() keeps the derived artifacts current as messages and lists change,
but a ref it loses is never applied again: Celery dispatch failing at commit, a
task running out of retries, or a worker killed mid-task. This finds that drift
by comparing each list's messages with the objects built from them, and on
request repairs it. Two kinds are checked:

- the message JSON blobs in ml-messages-json, listed from the StoredObject index,
  so run reconcile_stored_objects first for that index to be trustworthy.
  Repairs go through derived.apply(), which rebuilds or deletes each ref from
  the database as it is at that moment.
- the public month files under ARCHIVE_MBOX_DIR. Repairs go through
  create_mbox_file() under the lock rebuild_touched_months() holds.

A list whose message blobs are still in the bucket of its former visibility is
waiting for an administrator's move (move_list_blobs), as setting
EmailList.private alone moves nothing. Those blobs can't be read through the
list, so its objects can't be judged: the list is skipped and logged as an error.

Not checked: whether R2 holds what blobdb holds, which is replication's concern,
and whether JSON that exists still carries current next/previous links.
"""

import datetime
import hashlib
import os
import re
from collections import Counter, defaultdict

from django.conf import settings
from django.db.models import CharField, F, Func, Value
from django.utils import timezone

from mlarchive.archive import derived
from mlarchive.archive.models import (EmailList, Message, StoredObject, TaskLock, TaskLockHeld,
    Watermark, pad_hashcode, shorten_hashcode)
from mlarchive.archive.storage_utils import remove_from_storage
from mlarchive.archive.stored_object_reconciliation import DriftReport, Progress
from mlarchive.archive.utils import (MONTH_FILES_LOCK, MONTH_FILES_WATERMARK,
    MONTH_FILES_WATERMARK_OVERLAP, create_mbox_file, mbox_entries, mbox_month_messages,
    mbox_month_path)

import logging
logger = logging.getLogger(__name__)


JSON_BUCKET = 'ml-messages-json'
RECONCILE_DERIVED_LOCK = 'reconcile_derived_artifacts'
# Above this many writes or this many deletes of one kind in a run, repair leaves
# them all alone. An index that has lost its rows, or a database that looks empty,
# would otherwise rebuild or delete the whole archive.
RECONCILE_MAX_DERIVED_REPAIRS = 1000
# Messages changed this recently may still have their JSON in flight through
# apply_derived_artifacts_task, whose retries take about half an hour.
RECONCILE_JSON_GRACE = datetime.timedelta(hours=1)
# A watermark older than this means rebuild_touched_months() is failing, so
# months it has not caught up with are checked here rather than left to it.
MONTH_FILES_WATERMARK_STALE = datetime.timedelta(hours=3)
MONTH_FILE_PATTERN = re.compile(r'^(\d{4})-(\d{2})\.mail$')

STAT_KEYS = (
    'lists', 'lists_awaiting_move', 'messages',
    'json_objects', 'json_missing', 'json_orphaned', 'json_private',
    'json_unknown_lists', 'json_malformed', 'json_repaired', 'json_repair_failed',
    'month_files', 'months_checked', 'months_skipped_recent', 'months_missing', 'months_extra',
    'months_miscounted', 'months_mismatched', 'months_private',
    'month_unexpected_files', 'month_unknown_dirs', 'months_repaired', 'months_repair_failed',
    'months_repair_skipped',
)

REBUILD = 'rebuild'
DELETE = 'delete'


class ListState:
    """The messages of one list and where their raw blobs are."""

    def __init__(self, elist):
        self.elist = elist
        self.prefix = f'{elist.name}/'
        # short hashcode -> (hashcode, (year, month), updated)
        self.messages = {}
        for hashcode, date, updated in (
                Message.objects.filter(email_list=elist)
                .values_list('hashcode', 'date', 'updated').iterator(chunk_size=5000)):
            self.messages[shorten_hashcode(hashcode)] = (hashcode, (date.year, date.month), updated)
        self.blobs = self._live_names(elist.blob_bucket) & self.messages.keys()
        self.other_bucket = 'ml-messages' if elist.private else 'ml-messages-private'
        # Only blobs of existing messages count: move_list_blobs moves nothing
        # else, so a leftover blob of a removed message would mark the list as
        # waiting forever.
        self.stranded = self._live_names(self.other_bucket) & self.messages.keys()

    def _live_names(self, store):
        return names_under(store, self.prefix)

    @property
    def awaiting_move(self):
        return bool(self.stranded)


def names_under(store, prefix):
    """Return the names under prefix in store, with the prefix removed."""
    return {
        name[len(prefix):] for name in
        StoredObject.objects.filter(store=store, name__startswith=prefix)
        .exclude_deleted().values_list('name', flat=True).iterator(chunk_size=5000)}


class Repairs:
    """Collect the repairs of one category.

    Past the cap, items are only counted: the whole category is then skipped,
    so the list is never used.
    """

    def __init__(self, limit):
        self.limit = limit
        self.count = 0
        self.items = []

    def add(self, items):
        self.count += len(items)
        if self.count <= self.limit:
            self.items.extend(items)

    @property
    def over_limit(self):
        return self.count > self.limit


def _check_list_json(state, recent, stats, drift, builds, deletes, orphan_deletes):
    elist = state.elist
    present = names_under(JSON_BUCKET, state.prefix)
    stats['json_objects'] += len(present)

    orphans = [state.prefix + short for short in sorted(present - state.messages.keys())]
    stats['json_orphaned'] += len(orphans)
    drift.add('JSON objects with no message', orphans)
    orphan_deletes.add(orphans)

    if elist.private:
        public = sorted(present & state.messages.keys())
        stats['json_private'] += len(public)
        drift.add('JSON objects of private lists', [state.prefix + short for short in public])
        deletes.add([derived.message_json_ref(elist.name, state.messages[short][0]) for short in public])
        return

    missing = sorted(
        short for short in (state.blobs - present)
        if state.messages[short][2] < recent)
    stats['json_missing'] += len(missing)
    drift.add('messages with no JSON object', [state.prefix + short for short in missing])
    builds.add([derived.message_json_ref(elist.name, state.messages[short][0]) for short in missing])


def _check_unknown_json_lists(stats, drift, orphan_deletes):
    """Find JSON objects that don't belong to a current list and delete"""
    known = set(EmailList.objects.values_list('name', flat=True))
    live = StoredObject.objects.filter(store=JSON_BUCKET).exclude_deleted()
    malformed = list(live.exclude(name__contains='/').values_list('name', flat=True)[:1000])
    if malformed:
        stats['json_malformed'] += live.exclude(name__contains='/').count()
        drift.add('JSON objects named outside any list', malformed)
    name_prefix = Func(F('name'), Value('/'), Value(1), function='split_part', output_field=CharField())
    prefixes = (live.filter(name__contains='/').annotate(prefix=name_prefix)
                .values_list('prefix', flat=True).distinct())
    for list_name in sorted(set(prefixes) - known):
        prefix = f'{list_name}/'
        orphans = [prefix + short for short in sorted(names_under(JSON_BUCKET, prefix))]
        stats['json_unknown_lists'] += 1
        stats['json_orphaned'] += len(orphans)
        drift.add('JSON objects with no message', orphans)
        orphan_deletes.add(orphans)


def _count_entries(path):
    """Return the number of mbox entries in path"""
    with open(path, 'rb') as f:
        return sum(1 for line in f if line.startswith(b'From '))


def _file_digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _build_digest(elist, year, month):
    digest = hashlib.sha256()
    for entry in mbox_entries(mbox_month_messages(elist, year, month)):
        digest.update(entry)
    return digest.hexdigest()


def _month_files(elist):
    """Return the (year, month) of each month file of elist, and its other file names."""
    directory = os.path.join(settings.ARCHIVE_MBOX_DIR, 'public', elist.name)
    months = set()
    others = []
    if not os.path.isdir(directory):
        return months, others
    for name in os.listdir(directory):
        match = MONTH_FILE_PATTERN.match(name)
        if match:
            months.add((int(match[1]), int(match[2])))
        elif not name.startswith('.'):
            # dot files are create_mbox_file()'s temporary files
            others.append(name)
    return months, others


def _label(elist, year, month):
    return f'{elist.name}/{year:04d}-{month:02d}'


def _check_list_months(state, touched_since, check_content, stats, drift, rebuilds, deletes):
    elist = state.elist
    files, others = _month_files(elist)
    stats['month_files'] += len(files)
    if others:
        stats['month_unexpected_files'] += len(others)
        drift.add('unexpected files in month directories', [f'{elist.name}/{name}' for name in sorted(others)])

    if elist.private:
        stats['months_private'] += len(files)
        drift.add('month files of private lists', [_label(elist, *ym) for ym in sorted(files)])
        deletes.add([(elist.pk, DELETE, ym) for ym in sorted(files)])
        return

    # A file holds an entry per message with a readable blob. Its count must
    # lie between the messages with an indexed blob and all the messages: an
    # exact count would rebuild a month with an unreadable blob on every run.
    expected = Counter()
    with_blob = Counter()
    touched = set()
    for short, (_, ym, updated) in state.messages.items():
        expected[ym] += 1
        with_blob[ym] += short in state.blobs
        if updated >= touched_since:
            touched.add(ym)
    stats['months_skipped_recent'] += len((expected.keys() | files) & touched)

    missing = sorted(expected.keys() - files - touched)
    stats['months_missing'] += len(missing)
    drift.add('months with no month file', [_label(elist, *ym) for ym in missing])
    rebuilds.add([(elist.pk, REBUILD, ym) for ym in missing])

    extra = sorted(files - expected.keys() - touched)
    stats['months_extra'] += len(extra)
    drift.add('month files with no messages', [_label(elist, *ym) for ym in extra])
    # create_mbox_file removes the file of a month with no messages
    deletes.add([(elist.pk, REBUILD, ym) for ym in extra])

    wrong = []
    for ym in sorted((files & expected.keys()) - touched):
        stats['months_checked'] += 1
        path = mbox_month_path(elist, *ym)
        if not with_blob[ym] <= _count_entries(path) <= expected[ym]:
            stats['months_miscounted'] += 1
            drift.add('month files with the wrong number of messages', [_label(elist, *ym)])
            wrong.append(ym)
        elif check_content and _file_digest(path) != _build_digest(elist, *ym):
            stats['months_mismatched'] += 1
            drift.add('month files that differ from a fresh build', [_label(elist, *ym)])
            wrong.append(ym)
    rebuilds.add([(elist.pk, REBUILD, ym) for ym in wrong])


def _check_unknown_month_dirs(stats, drift):
    """Report month directories of no list. A renamed list's files are a person's call."""
    root = os.path.join(settings.ARCHIVE_MBOX_DIR, 'public')
    if not os.path.isdir(root):
        return
    known = set(EmailList.objects.values_list('name', flat=True))
    unknown = sorted(name for name in os.listdir(root)
                     if name not in known and os.path.isdir(os.path.join(root, name)))
    stats['month_unknown_dirs'] += len(unknown)
    drift.add('month directories of no list', unknown)


def _within_limit(repairs, label):
    if repairs.over_limit:
        logger.error(
            f'reconcile derived artifacts: {repairs.count} {label} exceeds '
            f'max_repairs={repairs.limit}; left for investigation')
        return []
    return repairs.items


def _delete_orphan_json(name):
    """Delete the JSON object name unless it is now the JSON of a message.

    Not through derived.apply(): its builder derives the object name from the
    hashcode, so it can't remove an object whose name keeps the '=' padding.
    """
    list_name, short = name.split('/', 1)
    if short == shorten_hashcode(short) and Message.objects.filter(
            email_list__name=list_name, hashcode=pad_hashcode(short)).exists():
        return
    remove_from_storage(kind=JSON_BUCKET, name=name, warn_if_missing=False)


def _repair_json(builds, deletes, orphan_deletes, stats):
    refs = set(_within_limit(builds, 'JSON writes')) | set(_within_limit(deletes, 'JSON deletes'))
    failures = derived.apply(refs)
    stats['json_repaired'] += len(refs) - len(failures)
    stats['json_repair_failed'] += len(failures)
    for name in _within_limit(orphan_deletes, 'orphaned JSON deletes'):
        try:
            _delete_orphan_json(name)
        except Exception as err:
            logger.error(f'reconcile derived artifacts: failed to delete {JSON_BUCKET}:{name}: {repr(err)}')
            stats['json_repair_failed'] += 1
        else:
            stats['json_repaired'] += 1


def _repair_months(rebuilds, deletes, stats):
    by_list = defaultdict(list)
    for label, repairs in (('month file rebuilds', rebuilds), ('month file deletes', deletes)):
        for list_id, action, ym in _within_limit(repairs, label):
            by_list[list_id].append((action, ym))
    lists = EmailList.objects.in_bulk(by_list.keys())
    for list_id, actions in sorted(by_list.items()):
        elist = lists.get(list_id)
        if elist is None:
            continue
        try:
            # rebuild_touched_months() writes the same files; whichever writes
            # last must have read the database last, or an older build wins
            with TaskLock.get_lock(MONTH_FILES_LOCK):
                _repair_list_months(elist, actions, stats)
        except TaskLockHeld:
            logger.warning(f'reconcile derived artifacts: month files of {elist.name} '
                           f'left for the next run, rebuild_touched_months is running')
            stats['months_repair_skipped'] += len(actions)


def _repair_list_months(elist, actions, stats):
    elist.refresh_from_db()
    for action, (year, month) in sorted(actions):
        try:
            if action == DELETE:
                # create_mbox_file leaves a private list's files alone
                if not elist.private:
                    continue
                os.remove(mbox_month_path(elist, year, month))
            else:
                create_mbox_file(month=month, year=year, elist=elist)
        except FileNotFoundError:
            pass
        except Exception:
            logger.exception(f'reconcile derived artifacts: failed to repair {_label(elist, year, month)}')
            stats['months_repair_failed'] += 1
        else:
            stats['months_repaired'] += 1


def reconcile_derived_artifacts(list_name=None, repair=False, check_content=False,
                                max_repairs=RECONCILE_MAX_DERIVED_REPAIRS):
    """Find derived artifacts that no longer match the database, and optionally fix them.

    Only reports unless repair is True. Checks every list, or just list_name;
    the checks for artifacts of lists that no longer exist only run when every
    list is checked. A list still waiting for move_list_blobs is skipped and
    logged as an error.

    Message JSON (ml-messages-json), reported as drift:
      - an object whose message is gone (repair: delete it)
      - an object of a private list (repair: delete it)
      - a public message with a blob but no object (repair: build it); messages
        changed within RECONCILE_JSON_GRACE are skipped, their JSON may still
        be on its way

    Month files (ARCHIVE_MBOX_DIR/public), reported as drift:
      - a file of a private list (repair: delete it)
      - a file for a month with no messages (repair: delete it)
      - a month with messages but no file (repair: build it)
      - a file whose entry count is outside the range from "messages with an
        indexed blob" up to "all messages" (repair: rebuild it)
      - with check_content, a file that differs from a fresh build (repair:
        rebuild it); this reads every message blob, so it is slow
      Months that rebuild_touched_months() is about to rebuild are skipped,
      unless its watermark is older than MONTH_FILES_WATERMARK_STALE.

    Each kind of repair (JSON builds, JSON deletes, orphan JSON deletes, month
    rebuilds, month deletes) is all-or-nothing: if it has more than max_repairs
    items, none of them are done and an error is logged. This protects against
    a bad index or empty database wiping the archive. Month repairs for a list
    are left for the next run if rebuild_touched_months() holds its lock.

    Returns a dict of counts keyed by STAT_KEYS. Raises TaskLockHeld if
    another run is in progress.
    """
    with TaskLock.get_lock(RECONCILE_DERIVED_LOCK):
        return _reconcile_derived_artifacts(list_name, repair, check_content, max_repairs)


def _reconcile_derived_artifacts(list_name, repair, check_content, max_repairs):
    start = timezone.now()
    recent = start - RECONCILE_JSON_GRACE
    watermark = Watermark.objects.filter(name=MONTH_FILES_WATERMARK).first()
    if watermark and watermark.value >= start - MONTH_FILES_WATERMARK_STALE:
        touched_since = watermark.value - MONTH_FILES_WATERMARK_OVERLAP
    else:
        if watermark:
            logger.warning(f'reconcile derived artifacts: {watermark} is stale, '
                           f'checking every month')
        touched_since = start
    lists = EmailList.objects.order_by('name')
    if list_name is not None:
        lists = lists.filter(name=list_name)
    logger.info(f'reconcile derived artifacts: starting, list={list_name}, repair={repair}, '
                f'check_content={check_content}')

    stats = Counter(dict.fromkeys(STAT_KEYS, 0))
    json_drift = DriftReport('message JSON')
    month_drift = DriftReport('month files')
    json_builds, json_deletes, json_orphans = Repairs(max_repairs), Repairs(max_repairs), Repairs(max_repairs)
    month_rebuilds, month_deletes = Repairs(max_repairs), Repairs(max_repairs)

    progress = Progress('derived artifacts')
    for elist in lists.iterator():
        state = ListState(elist)
        stats['lists'] += 1
        stats['messages'] += len(state.messages)
        if state.awaiting_move:
            # a rebuild would drop the messages whose blobs can't be read, and
            # a private list's public objects are the move's to delete
            stats['lists_awaiting_move'] += 1
            logger.error(
                f'reconcile derived artifacts: {elist.name} skipped, {len(state.stranded)} '
                f'message blob(s) still in {state.other_bucket}; run move_list_blobs for it')
            progress.update(stats['lists'], elist.name)
            continue
        _check_list_json(state, recent, stats, json_drift, json_builds, json_deletes, json_orphans)
        _check_list_months(state, touched_since, check_content, stats, month_drift,
                           month_rebuilds, month_deletes)
        progress.update(stats['lists'], elist.name)
    progress.done(stats['lists'])
    if list_name is None:
        _check_unknown_json_lists(stats, json_drift, json_orphans)
        _check_unknown_month_dirs(stats, month_drift)

    for drift in (json_drift, month_drift):
        drift.log()
    if repair:
        _repair_json(json_builds, json_deletes, json_orphans, stats)
        _repair_months(month_rebuilds, month_deletes, stats)
    logger.info(f'reconcile derived artifacts: {dict(stats)}')
    return dict(stats)
