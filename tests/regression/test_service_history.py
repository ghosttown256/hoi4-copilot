"""hoi4_get_campaign_history and the save records inside answers."""
from __future__ import annotations

import gc
import weakref

from hoi4_copilot.intelligence import Intelligence
from hoi4_copilot.service import HISTORY_SCAN_LIMIT, PROVENANCE_ONLY

from _builders_service import ok, save_text, service

BODY = 'stability=0.35 war_support=0.6 politics={ political_power=%d ruling_party=fascism } fuel_status={ fuel=100 max_fuel=1000 } units={ } production={ }'


def one(campaign, month, power, extra=''):
    return save_text({'SPR': BODY % power}, {1: 'SPR'}, date='1940.%d.1.1' % month, campaign=campaign, extra=extra)


def mixed(tmp_path):
    """Oldest to newest: A_1..A_6 (campaign A), B_0..B_3 (another campaign), A_8 (campaign A, the newest file)."""
    files = [('A_%d' % m, one('campaign-A', m, 100 + m)) for m in range(1, 7)]
    files += [('B_%d' % i, one('campaign-B', 3, 50)) for i in range(4)]
    files += [('A_8', one('campaign-A', 8, 108))]
    return service(tmp_path, saves=files)


def single(tmp_path, count):
    """A_1 (oldest) .. A_<count> (newest), all one campaign."""
    return service(tmp_path, saves=[('A_%d' % m, one('campaign-A', m, 100 + m)) for m in range(1, count + 1)])


def trend(result):
    return [row['save']['filename'] for row in result['data']['items'] if 'metrics' in row]


def cached(svc):
    return sorted(path.rsplit('/', 1)[-1].rsplit('\\', 1)[-1] for path, _ in svc.repository._cache)


def keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from keys(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from keys(value)


# finding claims2-01
# finding invariants-04
# finding protocol-07
# finding service-06
def test_limit_counts_saves_of_the_campaign_not_files(tmp_path):
    svc = mixed(tmp_path)
    five = ok(svc, 'hoi4_get_campaign_history', limit=5)
    assert trend(five) == ['A_8.hoi4', 'A_6.hoi4', 'A_5.hoi4', 'A_4.hoi4', 'A_3.hoi4']    # behind four files of another campaign
    assert five['data']['other_campaign_files'] == 4
    assert len(trend(ok(svc, 'hoi4_get_campaign_history', limit=8))) == 7                # every save of the campaign
    two = ok(svc, 'hoi4_get_campaign_history', limit=2)
    assert trend(two) == ['A_8.hoi4', 'A_6.hoi4']


# finding protocol-07
# finding invariants-04
# finding service-06
def test_a_cut_history_says_how_many_files_were_not_examined(tmp_path):
    svc = single(tmp_path, 6)
    cut = ok(svc, 'hoi4_get_campaign_history', limit=2)
    assert trend(cut) == ['A_6.hoi4', 'A_5.hoi4']
    assert cut['data']['not_examined'] == 4 and cut['data']['truncated'] is True
    assert any('4 more save files' in note and 'limit' in note for note in cut['notes'])
    whole = ok(svc, 'hoi4_get_campaign_history', limit=8)
    assert len(trend(whole)) == 6 and 'not_examined' not in whole['data'] and 'truncated' not in whole['data']
    # Eight newer files of another campaign do not hide the campaign's older saves (the scan reaches behind them).
    files = [('a1', one('A', 1, 10)), ('a2', one('A', 2, 20))] + [('b%d' % i, one('B', 3, 50)) for i in range(8)] + [('a3', one('A', 3, 30))]
    hidden = ok(service(tmp_path / 'hidden', saves=files), 'hoi4_get_campaign_history', limit=8)
    assert trend(hidden) == ['a3.hoi4', 'a2.hoi4', 'a1.hoi4'] and HISTORY_SCAN_LIMIT >= 11


# finding protocol-08
# finding claims2-01
# finding invariants-04
def test_the_selected_save_is_a_row_of_its_own_history(tmp_path):
    svc = mixed(tmp_path)
    older = ok(svc, 'hoi4_get_campaign_history', save_name='A_3', limit=5)
    assert older['save']['filename'] == 'A_3.hoi4'
    assert 'A_3.hoi4' in trend(older) and len(trend(older)) == 5


# finding protocol-02
# finding claims2-21
# finding service-07
def test_history_keeps_the_selected_save_cached_and_two_saves_at_most(tmp_path, monkeypatch):
    svc = single(tmp_path, 5)
    assert ok(svc, 'hoi4_get_wars')['save']['filename'] == 'A_5.hoi4' and svc.repository.loads == 1
    refs, alive = [], []
    real_load, real_metrics = svc.repository.load, Intelligence.metrics

    def load(name=None):
        snapshot = real_load(name)
        if all(ref() is not snapshot for ref in refs):
            refs.append(weakref.ref(snapshot))
        return snapshot

    def metrics(self, *args, **kwargs):
        # A quiet point of each round: count the parsed saves that are still alive.
        gc.collect()
        alive.append(sum(1 for ref in refs if ref() is not None))
        return real_metrics(self, *args, **kwargs)

    monkeypatch.setattr(svc.repository, 'load', load)
    monkeypatch.setattr(Intelligence, 'metrics', metrics)
    rows = ok(svc, 'hoi4_get_campaign_history', limit=5)
    assert trend(rows) == ['A_5.hoi4', 'A_4.hoi4', 'A_3.hoi4', 'A_2.hoi4', 'A_1.hoi4']
    assert svc.repository.loads == 5                       # A_5 was a cache hit; four older saves were parsed
    assert max(alive) <= 2
    assert 'A_5.hoi4' in cached(svc)
    assert ok(svc, 'hoi4_get_wars')['save']['filename'] == 'A_5.hoi4'
    assert svc.repository.loads == 5                       # the selected save was not parsed again


# finding protocol-22
def test_rows_that_name_a_save_carry_no_file_fingerprint(tmp_path):
    svc = single(tmp_path, 2)
    for tool, args in (('hoi4_get_campaign_history', {}), ('hoi4_compare_saves', {'before_save': 'A_1'}),
                       ('hoi4_get_campaign_briefing', {'previous_save': 'A_1'})):
        data = ok(svc, tool, **args)['data']
        assert not set(keys(data)) & set(PROVENANCE_ONLY), (tool, sorted(set(keys(data)) & set(PROVENANCE_ONLY)))
    row = ok(svc, 'hoi4_get_campaign_history')['data']['items'][0]['save']
    assert row['filename'] == 'A_2.hoi4' and row['date'] == '1940.2.1.1' and row['player'] == 'SPR' and row['age']
    compared = ok(svc, 'hoi4_compare_saves', before_save='A_1')['data']
    assert compared['before']['filename'] == 'A_1.hoi4' and compared['after']['filename'] == 'A_2.hoi4'
    debug = svc.invoke('hoi4_get_campaign_history', {'debug': True})['data']['items'][0]['save']
    assert len(debug['sha256']) == 64                       # maintainers still get the whole record


# finding regress3-15
def test_history_and_comparison_agree_on_what_one_campaign_is(tmp_path):
    files = [('before', one('same-id', 8, 180, 'dlcs={ "example DLC" }\n')),
             ('after', one('same-id', 9, 200, 'dlcs={ "example DLC" }\nmods={ "Some overhaul mod" }\n'))]
    svc = service(tmp_path, saves=files)
    compared = svc.invoke('hoi4_compare_saves', {'before_save': 'before'})
    history = ok(svc, 'hoi4_get_campaign_history')
    rows = history['data']['items']
    assert len(rows) == 2
    one_campaign_for_history = len(trend(history)) == 2
    assert bool(compared.get('success')) == one_campaign_for_history
    if not one_campaign_for_history:
        assert 'mod or DLC' in rows[1]['skipped']
