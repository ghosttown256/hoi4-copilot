"""World tension: three save layouts, one rule each, and no percentage where the save does not give one."""
import json

from _builders_intel1 import advisor_campaign, make_service, minimal_save, section


def _overview(tmp_path, tension):
    result = make_service(tmp_path, minimal_save(tail=tension)).invoke('hoi4_get_world_overview', {})
    assert result['success'], result
    json.dumps(result, allow_nan=False)      # every answer is valid JSON, as the command line requires
    return result['data']


# finding regress1-14
def test_larger_saved_scalar_never_reports_less_tension(tmp_path):
    # threat = { threat = N } is read as a 0-1 fraction. 1 is 100 %.
    at_one = _overview(tmp_path / 'one', 'threat={threat=1}')
    assert at_one['world_tension_pct'] == 100.0 and at_one['world_tension_raw'] == 1
    # 1.01 cannot be such a fraction. It used to be read as 1.01 %; now no percentage is given and the reason is.
    above = _overview(tmp_path / 'above', 'threat={threat=1.01}')
    assert 'world_tension_pct' not in above and above['world_tension_raw'] == 1.01
    assert 'pct' not in above['world_tension'] and 'above 1' in above['world_tension']['evidence']


# finding intel1-25
def test_world_tension_raw_is_the_number_the_save_holds(tmp_path):
    cases = [('scalar', 'threat={threat=0.4}', 0.4, 40.0),
             ('scalar above 1', 'threat={ threat=37.5 }', 37.5, None),
             ('root key', 'world_tension=0.9', 0.9, 0.9),
             ('entries', 'threat={ threat={ tag="GER" label="Rhineland" threat=0.9 } threat={ tag="ITA" threat=0.2 } threat={ tag="JAP" threat=0.3 } }', 1.4, 1.4),
             ('entries above the cap', 'threat={ threat={ threat=90 label="a" } threat={ threat=60 label="b" } }', 150, 100)]
    for name, tension, saved, pct in cases:
        data = _overview(tmp_path / name, tension)
        assert data['world_tension_raw'] == saved, name
        assert data.get('world_tension_pct') == pct and data['world_tension'].get('pct') == pct, name
    # A save with neither a threat block nor a root world_tension has no world tension at all.
    data = _overview(tmp_path / 'none', '')
    assert 'world_tension' not in data and 'world_tension_raw' not in data and 'world_tension_pct' not in data


# finding regress1-08
def test_number_too_large_to_compute_with_is_unknown_and_the_answer_stays_valid_json(tmp_path):
    assert _overview(tmp_path / 'control', 'threat={threat=0.4}')['world_tension']['pct'] == 40.0
    data = _overview(tmp_path / 'extreme', 'threat={threat=-1e308}')      # times 100 this is minus infinity
    assert 'pct' not in data['world_tension'] and 'world_tension_pct' not in data
    assert data['world_tension_raw'] == -1e308


# finding intel1-09
def test_unreadable_entries_are_unknown_and_a_negative_sum_is_not_a_negative_percentage(tmp_path):
    empty = advisor_campaign(tmp_path / 'empty', threat='threat={ }').intel().world_tension()
    assert empty['pct'] == 0 and empty['entries'] == 0           # a threat block without acts: 0 %
    intel = advisor_campaign(tmp_path / 'negative', threat='threat={ threat={ label="a" threat=5 } threat={ label="b" threat=-20 } }').intel()
    tension = intel.world_tension()
    assert tension['pct'] == 0 and tension['sum_of_entries'] == -15
    assert intel.trigger_context(*intel.country())['threat'] == 0
    assert intel.world()['world_tension_pct'] == 0
    # Two entries, neither with a number: the percentage is unknown, for triggers too, and war support gets no 0 % line.
    svc = advisor_campaign(tmp_path / 'unread', threat='threat={ threat={ tag="GER" amount=5 } threat={ tag="ITA" amount=7 } }')
    intel = svc.intel()
    tension = intel.world_tension()
    assert tension['pct'] is None and tension['entries'] == 2 and tension['entries_without_number'] == 2
    assert intel.trigger_context(*intel.country())['threat'] is None
    estimate = section(svc, 'politics')['war_support_estimate']
    assert not [line for line in estimate['lines'] if line['source'] == 'world_tension']
    assert estimate['not_counted'] == ['world tension: the save holds no readable value']


# finding intel1-05
def test_each_layout_states_how_its_number_was_read(tmp_path):
    # Which unit a real save uses per layout can only be read from a real save (see the report). What is fixed here:
    # the answer says which layout it read and how, so the same saved number is never two percentages unexplained.
    scalar = _overview(tmp_path / 'scalar', 'threat={threat=0.9}')['world_tension']
    entry = _overview(tmp_path / 'entry', 'threat={ threat={ tag="GER" threat=0.9 } }')['world_tension']
    root = _overview(tmp_path / 'root', 'world_tension=0.9')['world_tension']
    assert (scalar['pct'], entry['pct'], root['pct']) == (90.0, 0.9, 0.9)
    assert 'threat/threat' in scalar['evidence'] and '0-1 fraction' in scalar['evidence']
    assert 'threat entries' in entry['evidence']
    assert 'Root world_tension' in root['evidence'] and 'percentage' in root['evidence']
    assert scalar['saved'] == entry['saved'] == root['saved'] == 0.9
