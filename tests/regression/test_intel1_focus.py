""""No focus selected": one test for it in the focus section, the political power estimate and the briefing."""
import pytest

from _builders_intel1 import FIXTURE, advisor_campaign, call, make_service


def _three_places(tmp_path, focus):
    svc = advisor_campaign(tmp_path, focus=focus)
    sections = call(svc, 'hoi4_get_country_details', fields=['focus', 'political_power'])['sections']
    alerts = call(svc, 'hoi4_get_campaign_briefing')['alerts'].get('items', [])
    alert = next((a for a in alerts if a['code'] == 'FOCUS_SLOT_CHECK'), None)
    charged = [line for line in sections['political_power']['lines'] if line['source'] == 'focus in progress']
    return sections['focus'], charged, alert


# finding intel1-10
@pytest.mark.parametrize('current', ['"none"', '"0"', '""', '0', None])
def test_every_spelling_of_no_focus_is_read_the_same_way_in_all_three_places(tmp_path, current):
    focus, charged, alert = _three_places(tmp_path / 'empty slot', 'focus={ %s progress=3 }' % ('' if current is None else 'current=' + current))
    assert focus['saved_progress_days'] == 3 and 'No focus is selected' in focus['current_note'] and 'current_name' not in focus
    assert charged == []                                           # no running focus, so no daily cost for one
    assert alert is not None and alert['evidence']['saved_progress_days'] == 3
    # Control: a focus that is running is charged and raises no alert.
    focus, charged, alert = _three_places(tmp_path / 'running', 'focus={ current="test_focus" progress=3 }')
    assert 'saved_progress_days' not in focus and len(charged) == 1 and alert is None


def _briefing(tmp_path, edit=None):
    text = FIXTURE.read_text(encoding='utf-8')
    if edit:
        old, new = edit
        assert old in text
        text = text.replace(old, new)
    data = call(make_service(tmp_path, text), 'hoi4_get_campaign_briefing', tag='POR')
    return next(a for a in data['alerts']['items'] if a['code'] == 'FOCUS_SLOT_CHECK'), data['focus']


# finding regress1-05
def test_saved_focus_days_are_the_days_the_save_holds_or_absent(tmp_path):
    por_focus = 'focus={completed={POR shared_focus}}'
    # The shipped fixture: no `current` and no `progress`. Nothing says 0 days are saved.
    alert, focus = _briefing(tmp_path / 'no progress')
    assert 'progress_days' not in focus and 'saved_progress_days' not in focus
    assert 'saved_progress_days' not in alert['evidence'] and alert['evidence']['saved_progress_max_days'] == 10
    assert '(0 now)' not in alert['suggested_action'] and 'not in the save' in alert['suggested_action']
    assert 'unknown' in focus['current_note'] and alert['priority'] == 'medium'
    # current="none" with 9 saved days: the 9 are reported, and the cap of 10 is not reached.
    alert, focus = _briefing(tmp_path / 'nine', (por_focus, 'focus={current="none" progress=9 completed={POR shared_focus}}'))
    assert focus['progress_days'] == 9 and alert['evidence']['saved_progress_days'] == 9
    assert '(9 now)' in alert['suggested_action'] and alert['priority'] == 'info'
    # At the cap the alert is raised, whichever way the empty slot is written.
    for name, current in (('none at cap', 'current="none" '), ('absent at cap', '')):
        alert, _ = _briefing(tmp_path / name, (por_focus, 'focus={%sprogress=10 completed={POR shared_focus}}' % current))
        assert alert['priority'] == 'medium' and alert['evidence']['saved_progress_days'] == 10
