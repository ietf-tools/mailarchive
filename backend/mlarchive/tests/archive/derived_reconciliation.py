# Copyright The IETF Trust 2026, All Rights Reserved
import datetime
import logging
import os

import pytest
from unittest.mock import patch

from django.utils import timezone

from mlarchive.archive.derived_reconciliation import (
    MONTH_FILES_LOCK, RECONCILE_DERIVED_LOCK, STAT_KEYS, reconcile_derived_artifacts)
from mlarchive.archive.models import Message, StoredObject, TaskLock, TaskLockHeld, Watermark
from mlarchive.archive.storage_utils import exists_in_storage, store_bytes, store_str
from mlarchive.archive.tasks import reconcile_derived_artifacts_task
from mlarchive.archive.utils import MONTH_FILES_WATERMARK, create_mbox_file, mbox_month_path
from factories import EmailListFactory, MessageFactory, store_message_blob


JSON = 'ml-messages-json'
MARCH = datetime.datetime(2024, 3, 4, 10, 30, tzinfo=datetime.UTC)
APRIL = datetime.datetime(2024, 4, 4, 10, 30, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def mbox_dir(tmpdir, settings):
    settings.ARCHIVE_MBOX_DIR = str(tmpdir)


def make_message(elist, date=MARCH, blob=True, **kwargs):
    """Create a message with a blob, changed long enough ago to be past every grace period."""
    message = MessageFactory.create(email_list=elist, date=date, **kwargs)
    if blob:
        store_message_blob(
            message,
            f'Subject: {message.subject}\nMessage-ID: <{message.msgid}>\n\nbody\n'.encode())
    Message.objects.filter(pk=message.pk).update(updated=timezone.now() - datetime.timedelta(days=30))
    message.refresh_from_db()
    return message


def store_json(message):
    store_str(JSON, message.get_blob_name(), content='{}')


def json_exists(name):
    return exists_in_storage(JSON, name)


def counts(stats, *keys):
    return {key: stats[key] for key in keys}


@pytest.mark.django_db(transaction=True)
def test_clean_archive_finds_no_drift():
    elist = EmailListFactory.create(name='acme')
    message = make_message(elist)
    store_json(message)
    create_mbox_file(month=3, year=2024, elist=elist)

    stats = reconcile_derived_artifacts(repair=True)

    assert set(stats) == set(STAT_KEYS)
    assert {key: value for key, value in stats.items() if value} == {
        'lists': 1, 'messages': 1, 'json_objects': 1, 'month_files': 1, 'months_checked': 1}


@pytest.mark.django_db(transaction=True)
def test_missing_json_is_reported_and_built():
    elist = EmailListFactory.create(name='acme')
    message = make_message(elist)

    assert reconcile_derived_artifacts()['json_missing'] == 1
    assert not json_exists(message.get_blob_name())

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'json_missing', 'json_repaired') == {'json_missing': 1, 'json_repaired': 1}
    assert json_exists(message.get_blob_name())
    assert reconcile_derived_artifacts()['json_missing'] == 0


@pytest.mark.django_db(transaction=True)
def test_missing_json_skips_recent_messages_and_messages_without_blobs():
    elist = EmailListFactory.create(name='acme')
    make_message(elist, blob=False)
    recent = make_message(elist)
    Message.objects.filter(pk=recent.pk).update(updated=timezone.now())

    assert reconcile_derived_artifacts(repair=True)['json_missing'] == 0
    assert not StoredObject.objects.filter(store=JSON).exists()


@pytest.mark.django_db(transaction=True)
def test_orphaned_json_is_deleted_and_message_json_kept():
    """The orphan's name has no padding; the kept message's hashcode does."""
    elist = EmailListFactory.create(name='acme')
    message = make_message(elist)
    assert message.hashcode.endswith('=')
    store_json(message)
    store_str(JSON, 'acme/orphanhashxxxxxxxxxxxxxx', content='{}')

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'json_orphaned', 'json_repaired') == {'json_orphaned': 1, 'json_repaired': 1}
    assert not json_exists('acme/orphanhashxxxxxxxxxxxxxx')
    assert json_exists(message.get_blob_name())


@pytest.mark.django_db(transaction=True)
def test_orphaned_json_with_padded_name_is_deleted():
    """Names written before padding was stripped everywhere are not the builder's names."""
    elist = EmailListFactory.create(name='acme')
    message = make_message(elist)
    store_json(message)
    padded = f'acme/{message.hashcode}'
    store_str(JSON, padded, content='{}')
    store_str(JSON, 'acme/orphanhashxxxxxxxxxxxxxx=', content='{}')

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'json_orphaned', 'json_repaired') == {'json_orphaned': 2, 'json_repaired': 2}
    assert not json_exists(padded)
    assert not json_exists('acme/orphanhashxxxxxxxxxxxxxx=')
    assert json_exists(message.get_blob_name())
    assert reconcile_derived_artifacts()['json_orphaned'] == 0


@pytest.mark.django_db(transaction=True)
def test_json_of_unknown_list_is_deleted():
    EmailListFactory.create(name='acme')
    store_str(JSON, 'renamed/orphanhashxxxxxxxxxxxxxx', content='{}')

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'json_unknown_lists', 'json_orphaned') == {
        'json_unknown_lists': 1, 'json_orphaned': 1}
    assert not json_exists('renamed/orphanhashxxxxxxxxxxxxxx')


@pytest.mark.django_db(transaction=True)
def test_unknown_lists_are_not_checked_for_one_list():
    EmailListFactory.create(name='acme')
    store_str(JSON, 'renamed/orphanhashxxxxxxxxxxxxxx', content='{}')

    stats = reconcile_derived_artifacts(list_name='acme', repair=True)

    assert stats['json_orphaned'] == 0
    assert json_exists('renamed/orphanhashxxxxxxxxxxxxxx')


@pytest.mark.django_db(transaction=True)
def test_json_of_private_list_is_deleted():
    elist = EmailListFactory.create(name='secret', private=True)
    message = make_message(elist)
    store_json(message)

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'json_private', 'json_repaired') == {'json_private': 1, 'json_repaired': 1}
    assert not json_exists(message.get_blob_name())


@pytest.mark.django_db(transaction=True)
def test_private_list_awaiting_blob_move_is_skipped(caplog):
    elist = EmailListFactory.create(name='secret', private=True)
    stranded = make_message(elist, blob=False)
    store_bytes('ml-messages', stranded.get_blob_name(), b'Subject: old\n\nbody\n')
    store_json(stranded)
    store_str(JSON, 'secret/orphanhashxxxxxxxxxxxxxx', content='{}')
    os.makedirs(os.path.dirname(mbox_month_path(elist, 2024, 3)))
    with open(mbox_month_path(elist, 2024, 3), 'wb') as f:
        f.write(b'From x\n\nbody\n\n')

    with caplog.at_level(logging.ERROR):
        stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'lists_awaiting_move', 'json_objects', 'json_private', 'json_orphaned',
                  'month_files', 'months_private') == {
        'lists_awaiting_move': 1, 'json_objects': 0, 'json_private': 0, 'json_orphaned': 0,
        'month_files': 0, 'months_private': 0}
    assert json_exists(stranded.get_blob_name())
    assert json_exists('secret/orphanhashxxxxxxxxxxxxxx')
    assert os.path.exists(mbox_month_path(elist, 2024, 3))
    assert [r.getMessage() for r in caplog.records
            if r.name == 'mlarchive.archive.derived_reconciliation' and r.levelno == logging.ERROR] == [
        'reconcile derived artifacts: secret skipped, 1 message blob(s) still in '
        'ml-messages; run move_list_blobs for it']


@pytest.mark.django_db(transaction=True)
def test_leftover_blob_of_removed_message_does_not_mean_awaiting_move():
    elist = EmailListFactory.create(name='secret', private=True)
    message = make_message(elist)
    store_json(message)
    store_bytes('ml-messages', 'secret/removedhashxxxxxxxxxxxxx', b'Subject: removed\n\nbody\n')

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'lists_awaiting_move', 'json_private') == {
        'lists_awaiting_move': 0, 'json_private': 1}
    assert not json_exists(message.get_blob_name())


@pytest.mark.django_db(transaction=True)
def test_public_list_awaiting_blob_move_is_skipped(caplog):
    elist = EmailListFactory.create(name='acme')
    stranded = make_message(elist, blob=False)
    store_bytes('ml-messages-private', stranded.get_blob_name(), b'Subject: old\n\nbody\n')

    with caplog.at_level(logging.ERROR):
        stats = reconcile_derived_artifacts(repair=True)

    assert 'acme skipped, 1 message blob(s) still in ml-messages-private' in caplog.text

    assert counts(stats, 'lists_awaiting_move', 'json_missing', 'months_missing') == {
        'lists_awaiting_move': 1, 'json_missing': 0, 'months_missing': 0}
    assert not json_exists(stranded.get_blob_name())
    assert not os.path.exists(mbox_month_path(elist, 2024, 3))


@pytest.mark.django_db(transaction=True)
def test_repairs_above_the_cap_are_only_reported(caplog):
    elist = EmailListFactory.create(name='acme')
    for i in range(3):
        store_str(JSON, f'acme/orphanhash{i}xxxxxxxxxxxxx', content='{}')
    make_message(elist)

    stats = reconcile_derived_artifacts(repair=True, max_repairs=2)

    assert counts(stats, 'json_orphaned', 'json_missing', 'json_repaired') == {
        'json_orphaned': 3, 'json_missing': 1, 'json_repaired': 1}
    assert all(json_exists(f'acme/orphanhash{i}xxxxxxxxxxxxx') for i in range(3))
    assert '3 orphaned JSON deletes exceeds max_repairs=2' in caplog.text


@pytest.mark.django_db(transaction=True)
def test_missing_month_file_is_rebuilt():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)

    assert reconcile_derived_artifacts()['months_missing'] == 1
    assert not os.path.exists(mbox_month_path(elist, 2024, 3))

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_missing', 'months_repaired') == {'months_missing': 1, 'months_repaired': 1}
    assert os.path.exists(mbox_month_path(elist, 2024, 3))


@pytest.mark.django_db(transaction=True)
def test_month_file_with_no_messages_is_deleted():
    elist = EmailListFactory.create(name='acme')
    message = make_message(elist)
    create_mbox_file(month=3, year=2024, elist=elist)
    # a delete outside remove_selected() rebuilds no month file
    message.delete()

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_extra', 'months_repaired') == {'months_extra': 1, 'months_repaired': 1}
    assert not os.path.exists(mbox_month_path(elist, 2024, 3))


@pytest.mark.django_db(transaction=True)
def test_month_file_missing_a_removed_message_is_rebuilt():
    elist = EmailListFactory.create(name='acme')
    make_message(elist, subject='kept')
    removed = make_message(elist, subject='removed', date=MARCH + datetime.timedelta(days=1))
    create_mbox_file(month=3, year=2024, elist=elist)
    removed.delete()

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_miscounted', 'months_repaired') == {
        'months_miscounted': 1, 'months_repaired': 1}
    with open(mbox_month_path(elist, 2024, 3), 'rb') as f:
        data = f.read()
    assert b'Subject: kept' in data
    assert b'Subject: removed' not in data


@pytest.mark.django_db(transaction=True)
def test_month_file_missing_an_added_message_is_rebuilt():
    elist = EmailListFactory.create(name='acme')
    make_message(elist, subject='first')
    create_mbox_file(month=3, year=2024, elist=elist)
    make_message(elist, subject='second', date=MARCH + datetime.timedelta(days=1))

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_miscounted', 'months_repaired') == {
        'months_miscounted': 1, 'months_repaired': 1}
    with open(mbox_month_path(elist, 2024, 3), 'rb') as f:
        assert b'Subject: second' in f.read()


@pytest.mark.django_db(transaction=True)
def test_unindexed_blobs_do_not_make_a_month_file_miscounted():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    create_mbox_file(month=3, year=2024, elist=elist)
    StoredObject.objects.filter(store='ml-messages').delete()

    assert reconcile_derived_artifacts(repair=True)['months_miscounted'] == 0


@pytest.mark.django_db(transaction=True)
def test_message_without_blob_is_not_counted_against_its_month_file():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    make_message(elist, blob=False)
    create_mbox_file(month=3, year=2024, elist=elist)

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_checked', 'months_miscounted') == {
        'months_checked': 1, 'months_miscounted': 0}


@pytest.mark.django_db(transaction=True)
def test_content_check_finds_a_file_that_differs_from_a_fresh_build():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    create_mbox_file(month=3, year=2024, elist=elist)
    path = mbox_month_path(elist, 2024, 3)
    with open(path, 'rb') as f:
        good = f.read()
    with open(path, 'wb') as f:
        f.write(good.replace(b'body', b'tampered'))

    assert reconcile_derived_artifacts()['months_mismatched'] == 0
    stats = reconcile_derived_artifacts(repair=True, check_content=True)

    assert counts(stats, 'months_mismatched', 'months_repaired') == {
        'months_mismatched': 1, 'months_repaired': 1}
    with open(path, 'rb') as f:
        assert f.read() == good
    assert reconcile_derived_artifacts(check_content=True)['months_mismatched'] == 0


@pytest.mark.django_db(transaction=True)
def test_month_files_of_private_list_are_deleted():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    create_mbox_file(month=3, year=2024, elist=elist)
    elist.private = True
    elist.save()

    stats = reconcile_derived_artifacts(repair=True)

    # its blob is now in the public bucket, but the move has nothing to wait for
    # once it is gone, so move it as an administrator would
    assert counts(stats, 'lists_awaiting_move', 'months_private') == {
        'lists_awaiting_move': 1, 'months_private': 0}
    message = Message.objects.get()
    store_bytes('ml-messages-private', message.get_blob_name(), b'Subject: x\n\nbody\n')
    StoredObject.objects.filter(store='ml-messages').delete()

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_private', 'months_repaired') == {
        'months_private': 1, 'months_repaired': 1}
    assert not os.path.exists(mbox_month_path(elist, 2024, 3))


@pytest.mark.django_db(transaction=True)
def test_months_the_hourly_task_will_rebuild_are_skipped():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    recent = make_message(elist, date=APRIL)
    Message.objects.filter(pk=recent.pk).update(updated=timezone.now())
    Watermark.objects.create(name=MONTH_FILES_WATERMARK, value=timezone.now() - datetime.timedelta(hours=1))

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_missing', 'months_skipped_recent') == {
        'months_missing': 1, 'months_skipped_recent': 1}
    assert os.path.exists(mbox_month_path(elist, 2024, 3))
    assert not os.path.exists(mbox_month_path(elist, 2024, 4))


@pytest.mark.django_db(transaction=True)
def test_no_months_are_skipped_while_the_hourly_task_is_failing():
    elist = EmailListFactory.create(name='acme')
    recent = make_message(elist)
    Message.objects.filter(pk=recent.pk).update(updated=timezone.now())
    Watermark.objects.create(name=MONTH_FILES_WATERMARK, value=timezone.now() - datetime.timedelta(days=1))

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_missing', 'months_skipped_recent') == {
        'months_missing': 1, 'months_skipped_recent': 0}
    assert os.path.exists(mbox_month_path(elist, 2024, 3))


@pytest.mark.django_db(transaction=True)
def test_month_repairs_wait_while_the_hourly_task_runs(caplog):
    caplog.set_level(logging.WARNING, logger='mlarchive.archive.derived_reconciliation')
    elist = EmailListFactory.create(name='acme')
    make_message(elist)

    with TaskLock.get_lock(MONTH_FILES_LOCK):
        stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'months_missing', 'months_repair_skipped', 'months_repaired') == {
        'months_missing': 1, 'months_repair_skipped': 1, 'months_repaired': 0}
    assert not os.path.exists(mbox_month_path(elist, 2024, 3))
    assert 'rebuild_touched_months is running' in caplog.text


@pytest.mark.django_db(transaction=True)
def test_unexpected_month_files_and_directories_are_reported():
    elist = EmailListFactory.create(name='acme')
    make_message(elist)
    create_mbox_file(month=3, year=2024, elist=elist)
    directory = os.path.dirname(mbox_month_path(elist, 2024, 3))
    open(os.path.join(directory, 'notes.txt'), 'w').close()
    os.makedirs(os.path.join(os.path.dirname(directory), 'renamed'))

    stats = reconcile_derived_artifacts(repair=True)

    assert counts(stats, 'month_unexpected_files', 'month_unknown_dirs') == {
        'month_unexpected_files': 1, 'month_unknown_dirs': 1}
    assert os.path.exists(os.path.join(directory, 'notes.txt'))


@pytest.mark.django_db(transaction=True)
def test_only_one_run_at_a_time():
    with TaskLock.get_lock(RECONCILE_DERIVED_LOCK):
        with pytest.raises(TaskLockHeld):
            reconcile_derived_artifacts()


@pytest.mark.django_db(transaction=True)
def test_reconcile_task_logs_errors(caplog):
    with patch('mlarchive.archive.tasks.reconcile_derived_artifacts', side_effect=Exception('boom')):
        reconcile_derived_artifacts_task(repair=True)
    assert 'Error in reconcile_derived_artifacts_task: boom' in caplog.text


def test_reconcile_task_forwards_every_parameter():
    with patch('mlarchive.archive.tasks.reconcile_derived_artifacts') as reconcile:
        reconcile_derived_artifacts_task(list_name='acme', repair=True, check_content=True, max_repairs=3)
    reconcile.assert_called_once_with(list_name='acme', repair=True, check_content=True, max_repairs=3)
