import datetime
import json
import pytest
from datetime import timezone

from factories import EmailListFactory, ThreadFactory, MessageFactory

from mlarchive.archive import derived
from mlarchive.archive.derived import MessageAdded
from mlarchive.archive.month_index import (STORAGE_KIND, build_month_index, month_index_name,
    store_month_index)
from mlarchive.archive.storage_utils import exists_in_storage, retrieve_str


def dt(year, month, day, hour=0):
    return datetime.datetime(year, month, day, hour, tzinfo=timezone.utc)


@pytest.fixture()
def spanning():
    """A thread started in Jan 2017 with a reply in Feb, and a second thread in Feb.

    Returns (first, reply, other), all in list 'public'.
    """
    public = EmailListFactory.create(name='public', private=False)
    athread = ThreadFactory.create(date=dt(2017, 1, 31), email_list=public)
    bthread = ThreadFactory.create(date=dt(2017, 2, 1), email_list=public)
    first = MessageFactory.create(email_list=public, thread=athread, thread_order=0,
                                  date=dt(2017, 1, 31), subject='First',
                                  frm='Ann Author <ann@example.com>')
    reply = MessageFactory.create(email_list=public, thread=athread, thread_order=1,
                                  thread_depth=1, date=dt(2017, 2, 15), subject='Re: First',
                                  frm='bob@example.com')
    other = MessageFactory.create(email_list=public, thread=bthread, thread_order=0,
                                  date=dt(2017, 2, 1), subject='Other')
    return first, reply, other


def hashcodes(entries):
    return [entry['hashcode'] for entry in entries]


@pytest.mark.django_db
def test_build_month_index_thread_start_month(spanning):
    first, reply, other = spanning
    data = build_month_index(first.email_list, '2017-01')
    assert data['version'] == 1
    assert data['list'] == 'public'
    assert data['month'] == '2017-01'
    assert hashcodes(data['messages']) == [first.short_hashcode]
    # the thread lists all of its messages, including the one dated in February
    assert [thread['id'] for thread in data['threads']] == [first.thread_id]
    assert hashcodes(data['threads'][0]['messages']) == [first.short_hashcode, reply.short_hashcode]
    assert data['messages'][0] == {
        'hashcode': first.short_hashcode,
        'subject': 'First',
        'from': 'Ann Author',
        'date': '2017-01-31T00:00:00+00:00',
        'depth': 0,
        'thread': first.thread_id,
        'thread_month': '2017-01',
    }


@pytest.mark.django_db
def test_build_month_index_later_month(spanning):
    first, reply, other = spanning
    data = build_month_index(first.email_list, '2017-02')
    assert hashcodes(data['messages']) == [other.short_hashcode, reply.short_hashcode]
    # the reply's thread is listed under January
    assert data['messages'][1]['thread_month'] == '2017-01'
    assert data['messages'][1]['from'] == 'bob'
    assert data['messages'][1]['depth'] == 1
    assert [thread['id'] for thread in data['threads']] == [other.thread_id]


@pytest.mark.django_db
def test_build_month_index_month_boundaries():
    public = EmailListFactory.create(name='public', private=False)
    thread = ThreadFactory.create(date=dt(2016, 12, 31, 23), email_list=public)
    last = MessageFactory.create(email_list=public, thread=thread, thread_order=0,
                                 date=dt(2016, 12, 31, 23))
    MessageFactory.create(email_list=public, thread=thread, thread_order=1, date=dt(2017, 1, 1))
    data = build_month_index(public, '2016-12')
    assert hashcodes(data['messages']) == [last.short_hashcode]
    assert len(data['threads'][0]['messages']) == 2


@pytest.mark.django_db
def test_build_month_index_other_list_excluded(spanning):
    first, reply, other = spanning
    elsewhere = EmailListFactory.create(name='elsewhere', private=False)
    thread = ThreadFactory.create(date=dt(2017, 1, 5), email_list=elsewhere)
    MessageFactory.create(email_list=elsewhere, thread=thread, thread_order=0, date=dt(2017, 1, 5))
    data = build_month_index(first.email_list, '2017-01')
    assert hashcodes(data['messages']) == [first.short_hashcode]
    assert len(data['threads']) == 1


@pytest.mark.django_db
def test_store_month_index_writes_and_deletes(spanning):
    first, reply, other = spanning
    email_list = first.email_list
    name = month_index_name('public', '2017-01')
    store_month_index(email_list, '2017-01')
    assert json.loads(retrieve_str(STORAGE_KIND, name)) == build_month_index(email_list, '2017-01')

    email_list.private = True
    email_list.save()
    store_month_index(email_list, '2017-01')
    assert not exists_in_storage(STORAGE_KIND, name)


@pytest.mark.django_db
def test_store_month_index_deletes_emptied_month(spanning):
    first, reply, other = spanning
    name = month_index_name('public', '2017-02')
    store_month_index(first.email_list, '2017-02')
    assert exists_in_storage(STORAGE_KIND, name)
    reply.delete()
    other.delete()
    store_month_index(first.email_list, '2017-02')
    assert not exists_in_storage(STORAGE_KIND, name)


@pytest.mark.django_db
def test_apply_writes_every_month_a_message_touches(spanning):
    first, reply, other = spanning
    assert derived.apply(derived.touched_refs(MessageAdded(reply.pk))) == []
    january = json.loads(retrieve_str(STORAGE_KIND, month_index_name('public', '2017-01')))
    february = json.loads(retrieve_str(STORAGE_KIND, month_index_name('public', '2017-02')))
    assert reply.short_hashcode in hashcodes(january['threads'][0]['messages'])
    assert reply.short_hashcode in hashcodes(february['messages'])
