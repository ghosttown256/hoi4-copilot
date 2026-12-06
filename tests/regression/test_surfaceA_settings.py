"""Settings: a value that cannot be used as written is reported, and the status tool shows what is in force."""
import pytest

from _builders_surfaceA import TINY, make_service
from hoi4_copilot.catalog import CORE, TOOLS
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.present import DEFAULT_BUDGET, MIN_BUDGET, Presenter, enabled_tools, read_budget
from hoi4_copilot.server import create_server


@pytest.fixture
def service(tmp_path, monkeypatch):
    for name in ('HOI4_TOOLS', 'HOI4_MAX_RESPONSE_CHARS', 'HOI4_STRUCTURED_CONTENT'):
        monkeypatch.delenv(name, raising=False)
    return make_service(tmp_path, TINY)


def status(presenter):
    wire, text, is_error = presenter.call('hoi4_get_server_status', {})
    assert not is_error, wire
    return wire['data']['tools'], text


# finding protocol-19
@pytest.mark.parametrize('value, used', [('abc', DEFAULT_BUDGET), ('16k', DEFAULT_BUDGET), ('100', MIN_BUDGET)])
def test_unusable_budget_is_reported_at_start_and_in_the_status(service, monkeypatch, capsys, value, used):
    monkeypatch.setenv('HOI4_MAX_RESPONSE_CHARS', value)
    presenter = Presenter(service)
    assert presenter.budget == used and read_budget(value)[0] == used
    create_server(service, presenter)
    printed = capsys.readouterr().err
    assert 'HOI4_MAX_RESPONSE_CHARS' in printed and value in printed
    tools, _text = status(presenter)
    assert tools['response_budget_chars'] == used and value in tools['problems'][0]
    assert read_budget('5000') == (5000, None) and read_budget('') == (DEFAULT_BUDGET, None)


# finding security-16
def test_tool_list_never_widens_to_everything(service):
    everything = {t.name for t in TOOLS}
    for spec in ('cor', 'none', '-hoi4_read_logs'):
        with pytest.raises(CopilotError) as refused:              # no recognised name: the server does not start
            enabled_tools(spec)
        assert refused.value.code == 'INVALID_TOOL_SELECTION'
    names, unknown = enabled_tools('hoi4_get_server_status,hoi4_get_wars,cor')
    assert set(names) == {'hoi4_get_server_status', 'hoi4_get_wars'} and unknown == ('cor',)
    presenter = Presenter(service, tools='hoi4_get_server_status,hoi4_get_wars,cor')
    tools, text = status(presenter)
    assert tools['not_recognised'] == ['cor'] and tools['enabled'] == ['hoi4_get_wars', 'hoi4_get_server_status']
    assert tools['enabled_count'] == 2 < len(everything) and 'cor' in tools['problems'][0] and 'not_recognised' in text


# finding surface-20
def test_status_shows_the_budget_and_the_tool_set_in_force(service, monkeypatch):
    monkeypatch.setenv('HOI4_MAX_RESPONSE_CHARS', '5123')
    monkeypatch.setenv('HOI4_TOOLS', 'core hoi4_get_server_status;hoi4_get_navy')       # a space and a semicolon for commas
    presenter = Presenter(service)
    assert presenter.budget == 5123 and presenter.unknown_tools == () and presenter.problems == []
    tools, _text = status(presenter)
    assert tools['response_budget_chars'] == 5123 and tools['structured_content'] is False
    assert set(tools['enabled']) == set(CORE) | {'hoi4_get_server_status', 'hoi4_get_navy'} and 'problems' not in tools
    assert 'HOI4_TOOLS' in tools['environment']                                         # what the service reported stays
    # "all" inside a list means all, as "core" inside a list means core.
    assert enabled_tools('all,hoi4_get_navy') == (tuple(t.name for t in TOOLS), ())
    monkeypatch.setenv('HOI4_STRUCTURED_CONTENT', 'maybe')
    assert Presenter(service).structured is False and 'HOI4_STRUCTURED_CONTENT' in Presenter(service).problems[0]
