"""Alerts of hoi4_get_campaign_briefing: the focus slot, the factory request gap, air wings, and a
country whose values are not in the save."""
from _builders_intel6 import answer, call, make_service, save_text

BASE = 'stability=0.6 war_support=0.6 politics={ political_power=10 ruling_party=fascism } fuel_status={ fuel=900 max_fuel=1000 } manpower={ ratio=50000 } '


def _alerts(data, code):
    return [alert for alert in data['alerts'].get('items', []) if alert['code'] == code]


# finding intel6-14
def test_every_spelling_of_no_focus_reports_the_saved_focus_days(tmp_path):
    # The briefing treats a missing key, "", none and 0 as "no focus selected"; the saved days and
    # the priority must then be the same for all of them.
    for number, current in enumerate(('', 'current=""', 'current=none', 'current=0', 'current="0"')):
        player = BASE + f'focus={{ {current} progress=10 completed="test_completed" }} units={{ }} production={{ }}'
        data = call(make_service(tmp_path / str(number), save_text({1: 'owner="SPR"'}, {'SPR': player})), 'hoi4_get_campaign_briefing')
        (alert,) = _alerts(data, 'FOCUS_SLOT_CHECK')
        assert alert['title'] == 'No focus selected', current
        assert alert['evidence']['saved_progress_days'] == 10 and alert['priority'] == 'medium', (current, alert)
        assert '(10 now)' in alert['suggested_action'], (current, alert['suggested_action'])


# finding intel6-17
def test_factory_request_gap_is_reported_from_the_complete_lines_when_one_line_lacks_a_count(tmp_path):
    for number, extra in enumerate(('', 'military_lines={ requested_factories=1 }', 'military_lines={ active_factories=1 }')):
        player = BASE + ('production={ military_lines={ active_factories=3 requested_factories=40 speed=4 cost=2 } '
                         + extra + ' naval_lines={ active_factories=2 requested_factories=2 } }')
        data = call(make_service(tmp_path / str(number), save_text({1: 'owner="SPR"'}, {'SPR': player})), 'hoi4_get_campaign_briefing')
        if 'active_factories=1' in extra:
            assert data['metrics'].get('requested_military') is None      # the total stays unknown
        assert [a['evidence'] for a in _alerts(data, 'FACTORY_REQUEST_FAR_ABOVE_ACTIVE')] == [{'working': 3, 'requested': 40}], extra


def _wings_service(root, effectiveness):
    wings = ' '.join(
        f'air_wings={{ id={{ id={1000 + i} type=69 }} name="Wing {i}" count=100 '
        f'mission={{ active=yes effectiveness={value} executing_mission=air_superiority strategic_region=18 }} '
        f'equipment={{ equipment={{ id={{ id=80 type=70 }} amount=100 }} }} }}' for i, value in enumerate(effectiveness))
    root_blocks = ('equipments={ small_plane_airframe_1={ id={ id=80 type=70 } name="Test fighter" creator="SPR" } }\n'
                   f'strategic_air={{ SPR={{ air_wing_pool={{ definition=fighter air_base={{ id=1 type=65 }} {wings} }} }} }}')
    player = BASE + 'focus={ current="test_focus" progress=12 } units={ } production={ }'
    return make_service(root, save_text({1: 'owner="SPR"'}, {'SPR': player}, root=root_blocks))


# finding intel6-13
def test_air_alert_looks_at_every_wing_and_its_evidence_keeps_to_the_limit(tmp_path):
    # 200 healthy wings first, then 50 at 10 % effectiveness.
    svc = _wings_service(tmp_path / 'late', [0.9] * 200 + [0.1] * 50)
    (alert,) = _alerts(call(svc, 'hoi4_get_campaign_briefing', limit=20), 'AIR_MISSION_EFFECTIVENESS_LOW')
    assert alert['evidence']['low_wings'] == 50 and len(alert['evidence']['wings']) == 20
    assert alert['evidence']['wings_cut'] == {'total': 50, 'returned': 20, 'truncated': True}
    wire, _ = answer(_wings_service(tmp_path / 'many', [0.1] * 60), 'hoi4_get_campaign_briefing', limit=5)
    (alert,) = _alerts(wire['data'], 'AIR_MISSION_EFFECTIVENESS_LOW')
    assert alert['evidence']['low_wings'] == 60 and len(alert['evidence']['wings']) == 5
    few = _wings_service(tmp_path / 'few', [0.1] * 3 + [0.9] * 3)
    (alert,) = _alerts(call(few, 'hoi4_get_campaign_briefing'), 'AIR_MISSION_EFFECTIVENESS_LOW')
    assert alert['evidence']['low_wings'] == 3 and len(alert['evidence']['wings']) == 3 and 'wings_cut' not in alert['evidence']


# finding invariants-21
def test_briefing_of_a_country_without_saved_values_does_not_claim_there_are_no_alerts(tmp_path):
    player = BASE + 'capital=1 focus={ current="x_focus" progress=3 } units={ } production={ }'
    svc = make_service(tmp_path, save_text({1: 'owner="AAA"'}, {'AAA': player, 'EMP': ''}, player='AAA'))
    checked = call(svc, 'hoi4_get_campaign_briefing')
    assert checked['metrics']['political_power'] == 10 and checked['alerts'].get('none') is True
    empty = call(svc, 'hoi4_get_campaign_briefing', tag='EMP')
    assert set(empty['metrics']) == {'tag'} and empty['focus']['present'] is False
    # None of the checks had a value to look at, so "no alerts" would be a statement about nothing.
    assert empty['alerts'].get('none') is not True, empty['alerts']
    assert {'fuel', 'stability', 'political_power', 'focus'} <= set(empty['alerts']['not_checked'])
