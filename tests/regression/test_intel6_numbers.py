"""Key numbers: the world overview, the rows of hoi4_compare_countries and the metrics of the
campaign briefing."""
import collections

from _builders_intel6 import answer, call, divisions, make_game, make_service, relations, save_text, war

from hoi4_copilot.intelligence import Intelligence
from hoi4_copilot.present import DEFAULT_BUDGET


# finding intel6-20, claims2-10
def test_world_overview_lists_the_countries_that_hold_states_and_the_tension_as_saved(tmp_path):
    # 250 tags without land come first in the save, as releasable countries do in a real one.
    ghosts = [f'{a}{b}{c}' for a in 'XYZ' for b in 'ABCDEFGHIJ' for c in 'ABCDEFGHIJ'][:250]
    countries = {tag: 'politics={ ruling_party=neutrality }' for tag in ghosts}
    countries.update(SPR='capital=1 stability=0.35', POR='capital=2 units={}')
    save = save_text({1: 'owner="SPR"', 2: 'owner="POR"'}, countries,
                     root='threat={ threat={ label="A" threat=80 } threat={ label="B" threat=57 } }')
    svc = make_service(tmp_path, save)
    listed = call(svc, 'hoi4_list_countries', query=ghosts[0])['items'][0]
    assert listed['tag'] == ghosts[0] and listed['exists'] is False
    world = call(svc, 'hoi4_get_world_overview')
    assert world['country_tags']['items'] == ['SPR', 'POR']                       # the player first, no tag without land
    assert world['country_tags_without_states'] == 250
    assert world['world_tension']['sum_of_entries'] == 137
    assert world['world_tension_raw'] == 137 and world['world_tension_pct'] == world['world_tension']['pct']


TAGS = [f'C{i:02d}' for i in range(12)]
ECONOMY_FILES = {
    'common/ideas/i.txt': 'ideas = {\n economy = { law = yes\n  civilian_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.35 } }\n }\n}\n',
    'common/modifiers/m.txt': 'non_core_controller = { local_factories = -0.75 }\ncompliance_effect = { local_factories = 0.65 }\n',
    'common/resources/r.txt': 'resources = { steel = { cic = 0.125 } oil = { cic = 0.125 } }\n',
    'common/buildings/b.txt': 'buildings = {\n arms_factory = { base_cost = 7200 }\n industrial_complex = { base_cost = 10800 }\n dockyard = { base_cost = 6400 }\n}\n',
    'common/defines/00_defines.lua': 'NDefines = {\n\nNCountry = {\n\tSTATE_VALUE_BASE = 10.0,\n},\n}\n',
}


def _twelve_countries(root, non_core=8):
    """Twelve countries, each with three core states, `non_core` more states with compliance, an
    economy law, production lines, a construction queue and trade: all that fills a factory panel."""
    per, states, countries = 3 + non_core, {}, {}
    for i, tag in enumerate(TAGS):
        for k in range(per):
            resistance = f' resistance={{ resistance=5 compliance={30 + k}.5 }}' if k >= 3 else ''
            states[per * i + k + 1] = (f'owner="{tag}" manpower_pool={{ available=100000 total=2000000 }} buildings={{ arms_factory={{ level={2 + k % 3} }} '
                                       f'industrial_complex={{ level={4 + k % 4} }} dockyard={{ level={k % 2} }} }}{resistance}')
        countries[tag] = (
            f'capital={per * i + 1} stability=0.6 war_support=0.55 cores={{ {per * i + 1} {per * i + 2} {per * i + 3} }} '
            'politics={ ruling_party=democratic political_power=200 ideas={ civilian_economy } } fuel_status={ fuel=800 max_fuel=1000 } '
            'experience_status={ army_experience=55.5 navy_experience=10 air_experience=5 } production={ '
            'military_lines={ active_factories=6 requested_factories=8 speed=4 cost=2 produced=1 resources={ { resource=steel amount=4 need=2 } } } '
            'naval_lines={ active_factories=2 requested_factories=2 } '
            'general_lines={ building={ active_factories=5 produced=20 cost=100 amount=1 building={ template=arms_factory location=1 } } } } '
            f'resources={{ produced={{ steel=40 }} exported={{ steel=16 }} imported={{ oil=8 }} '
            f'export={{ receiver="{TAGS[(i + 1) % 12]}" resource=steel delivered=16 required_cic=2 efficiency=1 start_date="1939.1.1.1" }} }}')
    game = make_game(root, [[100, 101]], {}, names={s: f'State{s:03d}' for s in states}, files=ECONOMY_FILES)
    return make_service(root, save_text(states, countries, player=TAGS[0]), game)


def _texts(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)
    elif isinstance(value, str):
        yield value


# finding intel6-03, regress1-13, invariants-03, claims1-16
def test_key_number_rows_hold_numbers_and_twelve_countries_fit_the_default_budget(tmp_path):
    svc = _twelve_countries(tmp_path)
    # The country's own production answer still carries the whole panel; only the rows are slim.
    panel = call(svc, 'hoi4_get_country_details', tag='C01', fields=['production'])['sections']['production']['factory_summary']
    assert len(panel['factories_owned']['non_core_states']) == 8 and panel['consumer_goods']['share'] == 0.35
    wire, text = answer(svc, 'hoi4_compare_countries', budget=DEFAULT_BUDGET, tags=TAGS)
    rows = wire['data']['comparison']
    assert [row['tag'] for row in rows] == TAGS and len(text) < DEFAULT_BUDGET / 2
    row = rows[1]
    assert row['political_power'] == 200 and row['active_military'] == 6
    assert set(row['factories_owned']) == {'civilian', 'military', 'dockyards'}
    assert row['factories_owned']['civilian'] == panel['factories_owned']['civilian']
    for dropped in ('consumer_goods', 'construction_panel'):
        assert dropped not in row
    # No explanation rides in every row of a table of key numbers.
    assert [t for t in _texts(rows) if len(t) > 80] == []


BRIEFING_SAVE_ROOT = ('equipments={ infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="A00" } '
                      'small_plane_airframe_1={ id={ id=80 type=70 } name="Test fighter" creator="A00" } }\n'
                      'faction={ name="First Pact" members={ "A00" "A01" } }\nfaction={ name="Second Pact" members={ "E00" "E01" } }\n'
                      'strategic_air={ A00={ air_wing_pool={ definition=fighter air_base={ id=1 type=65 } air_wings={ id={ id=5 type=69 } name="Wing" count=20 '
                      'mission={ active=yes effectiveness=0.9 executing_mission=air_superiority } equipment={ equipment={ id={ id=80 type=70 } amount=20 } } } } } }')


def _counted_briefing(root, monkeypatch, files=None):
    """One briefing of a country with production, divisions, an air wing, a subject and a war; returns
    its data and how often each section builder ran for it."""
    player = ('cores={ 1 } stability=0.5 war_support=0.5 politics={ political_power=50 ruling_party=fascism ideas={ civilian_economy } } '
              'fuel_status={ fuel=500 max_fuel=1000 } '
              + relations(war('A00', 'E00'), war('A00', 'E01'), 'S00={ puppet={ first="A00" second="S00" autonomy_state="autonomy_puppet" freedom_level=0 } }')
              + f' units={{ {divisions([100, 101])} }} production={{ military_lines={{ active_factories=3 requested_factories=5 speed=4 cost=2 '
              'equipment_variant_index={ id=51 type=70 } } equipments={ equipment={ id={ id=51 type=70 } amount=120 } } }')
    states = {1: 'owner="A00" buildings={ industrial_complex={ level=4 } arms_factory={ level=3 } }', 2: 'owner="A01"', 3: 'owner="E00"', 4: 'owner="E01"', 5: 'owner="S00"'}
    other = 'stability=0.5 politics={ political_power=5 } units={ }'
    save = save_text(states, {'A00': player, 'A01': other, 'E00': other, 'E01': other, 'S00': other}, player='A00', root=BRIEFING_SAVE_ROOT)
    game = make_game(root, [[100, 101]], {1: [100, 101]}, names={1: 'Home'}, files=files) if files else None
    svc = make_service(root, save, game)
    calls = collections.Counter()
    for name in ('production', 'army', 'air'):
        original = getattr(Intelligence, name)

        def counted(self, *args, _original=original, _name=name, **kwargs):
            calls[_name] += 1
            return _original(self, *args, **kwargs)
        monkeypatch.setattr(Intelligence, name, counted)
    call(svc, 'hoi4_get_campaign_briefing')       # the first call also parses the save
    calls.clear()
    return call(svc, 'hoi4_get_campaign_briefing'), dict(calls)


# finding performance-18
def test_briefing_builds_production_army_and_air_once(tmp_path, monkeypatch):
    data, calls = _counted_briefing(tmp_path, monkeypatch)
    assert data['tag'] == 'A00' and data['metrics']['fielded_divisions'] == 2
    assert calls == {'production': 1, 'army': 1, 'air': 1}


# finding intel6-10
def test_briefing_metrics_do_not_repeat_the_factory_panel(tmp_path, monkeypatch):
    data, calls = _counted_briefing(tmp_path, monkeypatch, files=ECONOMY_FILES)
    panel = data['summary']['factory_summary']
    assert 'consumer_goods' in panel and 'how_the_game_counts' in panel['factories_owned']
    metrics = data['metrics']
    # The panel is sent once, under summary; the briefing's metrics point at it instead of repeating its counts.
    assert 'consumer_goods' not in metrics and 'construction_panel' not in metrics
    assert 'factories_owned' not in metrics and metrics['factories_in'] == 'summary.factory_summary'
    assert {k: panel['factories_owned'][k] for k in ('civilian', 'military', 'dockyards')} == {'civilian': 4, 'military': 3, 'dockyards': 0}
    assert [t for t in _texts(metrics) if len(t) > 80] == []
    assert calls['production'] == 1 and calls['air'] == 1
