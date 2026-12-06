"""hoi4_compare_saves and the briefing's change_since_previous: which saves count as one campaign,
which numbers are compared, and how much of each save's provenance is sent."""
from _builders_intel6 import answer, call, make_service, save_text

from hoi4_copilot.intelligence import compare_snapshots


def _campaign_save(date, lists='dlcs={ "example DLC" }', uid='synthetic-campaign', political_power=180):
    player = (f'stability=0.35 war_support=0.6 politics={{ political_power={political_power} ruling_party=fascism }} '
              'focus={ current="f" progress=1 completed="done_a" } units={ }')
    return save_text({1: 'owner="SPR"'}, {'SPR': player}, date=date, uid=uid, root=lists)


def _pair(root, before, after):
    return make_service(root, after, earlier={'before.hoi4': before})


def _history_lists_before(svc):
    return any((item.get('save') or {}).get('filename') == 'before.hoi4' and 'metrics' in item
               for item in call(svc, 'hoi4_get_campaign_history')['items'])


# finding intel6-08, claims2-11
def test_saves_of_one_campaign_compare_when_the_dlc_or_mod_list_changed(tmp_path):
    one = 'dlcs={ "example DLC" }'
    cases = {
        'reordered': ('dlcs={ "example DLC" "Second DLC" }', 'dlcs={ "Second DLC" "example DLC" }', False),
        'dlc-added': (one, 'dlcs={ "example DLC" "Music Pack" }', True),
        'mod-added': (one, one + '\nmods={ "mod/cosmetic.mod" }', True),
    }
    for name, (before, after, warned) in cases.items():
        svc = _pair(tmp_path / name, _campaign_save('1940.7.1.1', before), _campaign_save('1940.8.1.1', after))
        assert _history_lists_before(svc), name                    # the history tool calls it one campaign
        data = call(svc, 'hoi4_compare_saves', before_save='before.hoi4')
        # A reordered list is no difference; a changed one is said, not refused.
        assert bool(data.get('warnings')) is warned, (name, data.get('warnings'))
        assert 'alerts' in call(svc, 'hoi4_get_campaign_briefing', previous_save='before.hoi4')
    other = _pair(tmp_path / 'other', _campaign_save('1940.7.1.1', uid='other-campaign'), _campaign_save('1940.8.1.1'))
    assert other.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['error']['code'] == 'CAMPAIGN_MISMATCH'
    # Without a campaign id in the earlier save nothing proves it is the same campaign: equal lists
    # compare with a warning, different lists are refused.
    no_id = _pair(tmp_path / 'no-id', _campaign_save('1940.7.1.1', uid=None, political_power=5), _campaign_save('1940.8.1.1'))
    assert not _history_lists_before(no_id)
    assert call(no_id, 'hoi4_compare_saves', before_save='before.hoi4')['warnings']
    no_id_other_lists = _pair(tmp_path / 'no-id-lists', _campaign_save('1940.7.1.1', 'dlcs={ }', uid=None), _campaign_save('1940.8.1.1'))
    assert no_id_other_lists.invoke('hoi4_compare_saves', {'before_save': 'before.hoi4'})['error']['code'] == 'CAMPAIGN_MISMATCH'


def _economy_save(date, civilian, military, dockyards, steel_need):
    state = (f'owner="SPR" buildings={{ industrial_complex={{ level={civilian} }} arms_factory={{ level={military} }} '
             f'dockyard={{ level={dockyards} }} }}')
    player = ('capital=1 cores={ 1 } stability=0.35 war_support=0.6 politics={ political_power=180 ruling_party=fascism } '
              'fuel_status={ fuel=100 max_fuel=1000 } focus={ current="test_focus" progress=12 } units={ } production={ '
              f'military_lines={{ active_factories=3 requested_factories=5 speed=4 cost=2 resources={{ {{ resource=steel amount=4 need={steel_need} }} }} }} '
              'naval_lines={ active_factories=2 requested_factories=2 } }')
    return save_text({1: state}, {'SPR': player}, date=date)


# finding intel6-05, claims2-02, invariants-25
def test_compare_saves_shows_owned_factories_and_resource_deficits_and_no_empty_row(tmp_path):
    svc = _pair(tmp_path, _economy_save('1940.7.1.1', 10, 5, 3, 0), _economy_save('1940.8.1.1', 14, 9, 6, 2))
    now = call(svc, 'hoi4_compare_countries', tags=['SPR'])['comparison'][0]
    assert now['factories_owned'] == {'civilian': 14, 'military': 9, 'dockyards': 6} and now['resource_deficits'] == {'steel': 2}
    data = call(svc, 'hoi4_compare_saves', before_save='before.hoi4')
    rows = {row['metric']: row for row in data['metrics']}
    assert rows['factories_owned.civilian'] == {'metric': 'factories_owned.civilian', 'before': 10, 'after': 14, 'delta': 4}
    assert (rows['factories_owned.military']['delta'], rows['factories_owned.dockyards']['delta']) == (4, 3)
    # The earlier save's production was read and holds no steel deficit: that is a known 0, not unknown.
    assert rows['resource_deficits.steel'] == {'metric': 'resource_deficits.steel', 'before': 0, 'after': 2, 'delta': 2}
    # A row unknown in both saves would be a bare name after serialization: none is sent.
    wire, _ = answer(svc, 'hoi4_compare_saves', before_save='before.hoi4')
    assert [row for row in wire['data']['metrics'] if set(row) == {'metric'}] == []
    changed = {row['metric']: (row['before'], row['after'])
               for row in call(svc, 'hoi4_get_campaign_briefing', previous_save='before.hoi4')['change_since_previous']['metrics']}
    assert changed['factories_owned.civilian'] == (10, 14)


def _keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


# finding claims2-22
def test_compare_saves_sends_the_full_provenance_only_for_debug(tmp_path):
    svc = _pair(tmp_path, _campaign_save('1940.7.1.1'), _campaign_save('1940.8.1.1'))
    wire, _ = answer(svc, 'hoi4_compare_saves', before_save='before.hoi4')
    debug_only = {'sha256', 'mtime_epoch', 'modified_utc', 'bytes', 'campaign_id', 'storage_format', 'information_scope', 'game_version'}
    assert not set(_keys(wire['data'])) & debug_only, wire['data']['before']
    assert wire['data']['before']['filename'] == 'before.hoi4' and wire['data']['before']['date'] == '1940.7.1.1'
    assert wire['data']['after']['filename'] == 'current.hoi4' and wire['data']['after']['age']   # as text: "40 s", "3 days"
    full = compare_snapshots(svc.repository.load('before.hoi4'), svc.repository.load('current.hoi4'), 'SPR', debug=True)
    assert 'sha256' in full['before'] and 'sha256' in full['after']
