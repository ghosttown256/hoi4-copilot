"""One odd value in a save (a number beyond float range, a scalar of an unexpected kind) leaves that value
unknown; it does not fail a whole tool."""
import json

import pytest

from _builders_intel3 import add_map, game, service

HUGE = '1' + '0' * 400
ORDINARY = dict(STABILITY='0.35', GAIN='0.5', EXPORTED='10', IMPORTED='3', THREAT='0.4', VERSION='version=0', IDEA='')
SAVE = """HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="x"
states={
 1={ owner="SPR" }
 2={ owner="POR" }
}
provinces={ 100={ controller="SPR" } 101={ controller="POR" } }
equipments={
 infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" VERSION }
 infantry_equipment_2={ id={ id=52 type=70 } name="Rifle 2" creator="SPR" version=1 }
}
countries={
 SPR={
  capital=1 stability=STABILITY war_support=0.6
  politics={ political_power=180 ruling_party=fascism ideas={ war_economy limited_exports IDEA } }
  units={
   division={ id={ id=1 type=51 } location=100 supply_gain=GAIN }
   division={ id={ id=2 type=51 } location=100 supply_gain=GAIN }
  }
  theatres={ theatre={ id={ id=15 type=67 } orders_group={ id={ id=1 type=53 } name="Army A" member={ unit={ id=1 type=51 } } member={ unit={ id=2 type=51 } } } } }
  resources={ produced={ steel=100 } exported={ steel=EXPORTED } imported={ rubber=IMPORTED } }
  production={ military_lines={ active_factories=3 requested_factories=5 speed=4 cost=2 equipment_variant_index={ id=51 type=70 } } }
 }
 POR={ politics={ political_power=0 } units={} }
}
threat={threat=THREAT}
"""
FILES = {
    'common/resources/00_resources.txt': 'resources = {\n steel = { icon_frame = 1 cic = 0.125 convoys = 0.1 }\n rubber = { icon_frame = 2 cic = 0.125 convoys = 0.1 }\n}\n',
    'common/modifiers/00_static_modifiers.txt': 'stability_good_modifier = { political_power_factor = 0.2 }\nstability_bad_modifier = { political_power_factor = -0.2 }\n',
}
LAWS = {'common/ideas/x.txt': 'ideas = {\n economy = { war_economy = { cost = 150 } }\n trade_laws = { limited_exports = { cost = 150 } }\n}\n'}
TOOLS = [('hoi4_get_campaign_briefing', {}), ('hoi4_get_production', {}), ('hoi4_get_campaign_history', {}),
         ('hoi4_get_country_details', {}), ('hoi4_get_country_details', {'fields': ['political_power']}),
         ('hoi4_get_world_overview', {}), ('hoi4_get_available_actions', {}),
         ('hoi4_get_army_theatres', {}), ('hoi4_get_logistics', {})]


def failures(tmp_path, files=FILES, **changed):
    """{tool: error message} over TOOLS for the save with `changed` values; every answer must also be valid JSON."""
    text = SAVE
    for k, v in {**ORDINARY, **changed}.items():
        text = text.replace(k, v)
    g = add_map(game(tmp_path, files, ' STATE_1: "Castile"\n war_economy: "War Economy"\n', rules=False), {1: [100], 2: [101]})
    svc = service(tmp_path, text, g)
    out = {}
    for name, args in TOOLS:
        r = svc.invoke(name, args)
        if not r.get('success'):
            out[name + json.dumps(args)] = r['error']['message']
        else:
            json.dumps(r, allow_nan=False)
    return out


@pytest.mark.parametrize('changed', [
    {}, dict(EXPORTED=HUGE), dict(IMPORTED=HUGE), dict(STABILITY=HUGE), dict(THREAT='-' + HUGE), dict(GAIN=HUGE),
], ids=['ordinary', 'exported', 'imported', 'stability', 'threat', 'supply_gain'])
# finding regress1-09
def test_a_number_beyond_float_range_does_not_fail_a_whole_tool(tmp_path, changed):
    # No idea files: stability is then read straight from the saved value.
    assert failures(tmp_path, **changed) == {}


@pytest.mark.parametrize('changed', [
    dict(VERSION='version="A"'), dict(VERSION='version=yes'), dict(IDEA='1'), dict(IDEA='1.5'),
], ids=['design-version-text', 'design-version-yes', 'idea-1', 'idea-1.5'])
# finding regress1-10
def test_a_scalar_of_an_unexpected_kind_does_not_fail_the_tools(tmp_path, changed):
    assert failures(tmp_path, files={**FILES, **LAWS}, **changed) == {}
