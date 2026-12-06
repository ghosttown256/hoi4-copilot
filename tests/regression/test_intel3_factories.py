"""Factories, trade and the construction panel (hoi4_get_production, factory_summary): what counts as Owned,
what is left out and said so, and what stays unknown when the save or the game files do not hold it."""
import json

import pytest

from _builders_intel3 import add_map, call, details, factory_summary, game, save, service

CORE_6 = ' 1={ owner="SPR" buildings={ industrial_complex={ level=6 } } }\n'


def panel_owned(svc, tag=''):
    return factory_summary(svc, tag)['factories_owned']['panel_owned']


# finding intel3-01
def test_factories_in_an_owned_state_that_another_country_holds_are_not_owned(tmp_path):
    states = (' 1={ owner="SPR" buildings={ industrial_complex={ level=5 } arms_factory={ level=2 } } }\n'
              ' 2={ owner="SPR" controller="ENG" buildings={ industrial_complex={ level=10 } arms_factory={ level=4 } dockyard={ level=3 } } }')
    eng = ' ENG={ cores={ 9 } politics={ ideas={ civilian_economy } } production={ } }'
    svc = service(tmp_path, save(states, spr='cores={ 1 2 }', others=eng), game(tmp_path))
    held = {'civilian': 10, 'military': 4, 'dockyards': 3}
    assert factory_summary(svc, 'ENG')['factories_owned']['in_occupied_states'] == held   # the holder's view
    fs = factory_summary(svc)
    owned = fs['factories_owned']
    po = owned['panel_owned']
    assert (po['civilian'], po['military'], po['dockyards']) == (5, 2, 0)
    assert (owned['civilian'], owned['military'], owned['dockyards']) == (5, 2, 0)
    assert owned['in_owned_states_held_by_others'] == held
    assert '10 civilian, 4 military, 3 dockyards' in po['not_counted_held_by_others']
    assert fs['construction_panel']['estimate']['owned'] == 5


# finding intel3-02
def test_construction_panel_names_the_occupied_factories_it_leaves_out(tmp_path):
    states = (' 1={ owner="SPR" buildings={ industrial_complex={ level=5 } } }\n'
              ' 2={ owner="FRA" controller="SPR" buildings={ industrial_complex={ level=40 } arms_factory={ level=20 } } resistance={ resistance=10 compliance=60 } }')
    fs = factory_summary(service(tmp_path, save(states, spr='cores={ 1 }', others=' FRA={ }'), game(tmp_path)))
    panel = fs['construction_panel']
    assert panel['estimate']['total'] == 5            # the estimate is built without the occupied state
    assert any('40 civilian, 20 military' in x for x in panel['not_counted'])
    assert 'leave these factories out' in panel['not_counted_note']
    assert panel['not_counted'] == [fs['factories_owned']['panel_owned']['not_counted_occupied']]


# finding intel3-03
def test_queued_province_building_is_not_given_a_state_it_does_not_lie_in(tmp_path):
    def queue(game_dir):
        prod = ('production={ general_lines={ '
                'building={ active_factories=5 produced=20 cost=100 building={ template=supply_node location=104 } } '
                'building={ active_factories=5 produced=20 cost=100 building={ template=arms_factory location=1 } } '
                'building={ active_factories=5 produced=20 cost=100 building={ template=mod_fortress location=7 } } } }')
        svc = service(tmp_path / ('with' if game_dir else 'without'), save(' 1={ owner="SPR" }\n 5={ owner="SPR" }\n 104={ owner="ENG" }', spr='cores={ 1 }', prod=prod), game_dir)
        return call(svc, 'hoi4_get_production', include=['construction_queue'])['data']['sections']['production']['construction_queue']['items']
    # Without the game folder: 104 is a province id, so there is no state for the supply hub.
    hub, factory, modded = queue(None)
    assert hub['province'] == 104 and 'state' not in hub and 'province building' in hub['state_note']
    assert factory['state'] == 1 and 'state_note' not in factory
    assert modded['state'] == 7 and 'province id' in modded['state_note']      # unknown kind: said, not guessed
    # With the game's building rules and map the hub is placed in the state its province lies in.
    hub, factory, modded = queue(add_map(game(tmp_path), {1: [100], 5: [104]}))
    assert (hub['province'], hub['state']) == (104, 5)
    assert factory['state'] == 1 and modded['state'] == 7 and 'state_note' not in modded


@pytest.mark.parametrize('states,with_game', [
    (CORE_6 + ' 3={ owner="SPR" buildings={ industrial_complex={ level=3 } } }', True),     # non-core compliance not saved
    (' 3={ owner="SPR" buildings={ industrial_complex={ level=3 } } }', True),              # no core factory at all
    (CORE_6 + ' 3={ owner="SPR" resistance={ compliance=0 } buildings={ industrial_complex={ level=8 } } }', False),
], ids=['compliance-not-saved', 'no-core-factory', 'no-game-folder'])
# finding intel3-06
def test_rounding_edge_never_offers_owned_below_the_core_factories(tmp_path, states, with_game):
    fs = factory_summary(service(tmp_path, save(states, spr='cores={ 1 }'), game(tmp_path) if with_game else None))
    po = fs['factories_owned']['panel_owned']
    assert 'owned_either' not in po and 'on_rounding_edge' not in po, po
    if with_game:
        assert '3 civilian' in po['not_counted'] and 'only be higher' in po['not_counted']
        rows = fs['construction_panel']['if_owned']
        assert [r['owned'] for r in rows] == [po['in_core_states']] and all(r['total'] >= 0 for r in rows)


# finding intel3-07
def test_one_trade_deal_is_worth_the_same_factories_for_seller_buyer_and_resources(tmp_path):
    states = (' 1={ owner="SPR" buildings={ industrial_complex={ level=20 } arms_factory={ level=10 } } }\n'
              ' 5={ owner="ENG" buildings={ industrial_complex={ level=30 } } }')
    eng = ' ENG={ cores={ 5 } politics={ ideas={ civilian_economy } } production={ } resources={ exported={ } imported={ steel=72 } } }'
    def panels(deal):
        base = tmp_path / str(len(deal))
        svc = service(base, save(states, spr='cores={ 1 } resources={ produced={ steel=100 } exported={ steel=72 } imported={ } export={ %s } }' % deal, others=eng), game(base))
        return svc, factory_summary(svc)['construction_panel'], factory_summary(svc, 'ENG')['construction_panel']
    # 72 steel for 8 civilian factories: 9 units per factory, not the 8 that units x cic would give.
    svc, seller, buyer = panels('receiver="ENG" resource=steel delivered=72 required_cic=8 lended_cic=8 efficiency=1')
    listed = call(svc, 'hoi4_get_resources', resource='steel')['data']['resources'][0]['exported_to']
    assert sum(d['factories'] for d in listed) == 8
    assert seller['from_trade']['factories'] == 8 and seller['estimate']['total'] == 20 + 8
    assert buyer['from_trade']['import_cost'] == 8 and buyer['estimate']['trade_imports'] == 8
    # A deal without a saved price: unknown on both sides, counted and said, never a plain 0.
    svc, seller, buyer = panels('receiver="ENG" resource=steel delivered=72')
    assert buyer['from_trade'].get('import_cost') is None and buyer['from_trade']['import_cost_unknown_deals'] == 1
    assert '1 import deal' in buyer['imports_note']
    assert seller['from_trade'].get('factories') is None and seller['from_trade']['factories_unknown_deals'] == 1
    assert '1 export deal' in seller['exports_note']


@pytest.mark.parametrize('buildings,ideas,wanted', [
    ('industrial_complex={ level=1 } arms_factory={ level=10 }', 'civilian_economy', 3),   # floor(0.35 x 11) = 3 of 1
    ('arms_factory={ level=2 }', 'war_economy', 1),                                        # the define minimum of 0
], ids=['few-civilian-many-military', 'no-civilian-factory'])
# finding intel3-08
def test_consumer_goods_never_take_more_factories_than_exist(tmp_path, buildings, ideas, wanted):
    svc = service(tmp_path, save(' 1={ owner="SPR" buildings={ %s } }' % buildings, spr='cores={ 1 }', ideas=ideas), game(tmp_path))
    e = factory_summary(svc)['construction_panel']['estimate']
    assert e['consumer_goods'] == e['total'] and e['consumer_goods_wanted'] == wanted
    assert e['for_construction'] == 0 and e['unused'] == 0 and e['in_use'] <= e['total']
    assert 'every civilian factory' in e['note']


# finding intel3-12
def test_without_the_non_core_rule_owned_is_a_range_not_a_number(tmp_path):
    states = CORE_6 + ' 3={ owner="SPR" resistance={ compliance=0 } buildings={ industrial_complex={ level=8 } } }'
    text = save(states, spr='cores={ 1 }')
    # No game folder: the raw building counts stay, the game's Owned is between 6 and 14.
    owned = factory_summary(service(tmp_path / 'a', text, None))['factories_owned']
    po = owned['panel_owned']
    assert owned['civilian'] == 14 and owned['in_non_core_states']['civilian'] == 8
    assert po.get('civilian') is None and po['owned_between'] == {'civilian': [6, 14]}
    assert po['military'] == 0                                  # no non-core military factory: that kind is known
    assert 'counted_share' not in owned['non_core_states'][0]
    assert 'on_rounding_edge' not in po and 'owned_either' not in po
    # A game folder whose files give no rule: no single estimate, one row for each end of the range.
    no_rule = game(tmp_path / 'b', files={'common/modifiers/m.txt': 'some_other_modifier = { stability_factor = 0.1 }\n'})
    panel = factory_summary(service(tmp_path / 'b', text, no_rule))['construction_panel']
    assert 'estimate' not in panel and [r['owned'] for r in panel['if_owned']] == [6, 14]
    assert 'between 6' in panel['note'] and '14' in panel['note']


@pytest.mark.parametrize('compliance,share,counted', [(0, 0.25, 2), (30, 0.445, 3), (50, 0.675, 5), (100, 1.0, 8)])
# finding intel3-13
def test_owned_follows_the_non_core_rule_and_the_panel_follows_owned(tmp_path, compliance, share, counted):
    # 6 civilian factories in a core state, 8 civilian and 4 military in an owned non-core state, a subject's
    # overlord share of 25 % and one export deal worth 2 factories.
    states = CORE_6 + ' 3={ owner="SPR" resistance={ compliance=%s } buildings={ industrial_complex={ level=8 } arms_factory={ level=4 } } }' % compliance
    spr = 'cores={ 1 } resources={ exported={ steel=16 } imported={ } export={ receiver="ENG" resource=steel delivered=16 required_cic=2 } }'
    fs = factory_summary(service(tmp_path, save(states, spr=spr, others=' ENG={ }', ideas='war_economy puppet_idea'), game(tmp_path)))
    owned = fs['factories_owned']
    po = owned['panel_owned']
    assert owned['non_core_states'][0]['counted_share'] == share
    assert (po['in_core_states'], po['non_core_counted'], po['civilian']) == (6, counted, 6 + counted)
    military = int(4 * share + 1e-9)
    assert po['military'] == military
    e = fs['construction_panel']['estimate']
    total = 6 + counted + 2
    given = int(0.25 * total + 0.5)
    goods = max(int(0.2 * (total - given + military) + 1e-9), 1)
    assert (e['owned'], e['from_trade'], e['total'], e['given_to_overlord'], e['consumer_goods']) == (6 + counted, 2, total, given, goods)
    assert e['for_construction'] == total - given - goods == e['unused']
    assert fs['consumer_goods']['share'] == 0.2 and fs['construction_panel']['overlord_factor'] == 0.25


# finding skill-05
def test_tooltip_lines_say_how_the_civilian_count_is_split(tmp_path):
    # 3 civilian factories in a core state, 4 in an owned non-core state at compliance 45 (2 counted), 2 offsite.
    states = (' 1={ owner="SPR" buildings={ industrial_complex={ level=3 } } }\n'
              ' 5={ owner="SPR" resistance={ compliance=45 } buildings={ industrial_complex={ level=4 } } }')
    po = panel_owned(service(tmp_path, save(states, spr='cores={ 1 } buildings={ industrial_complex={ level=2 } }'), game(tmp_path)))
    assert (po['in_core_states'], po['non_core_counted'], po['offsite'], po['civilian']) == (3, 2, 2, 7)
    lines = po['tooltip_lines']
    # One statement about the split in the answer, next to the numbers it is made of, and marked as unchecked.
    assert lines == {'Owned': po['in_core_states'] + po['non_core_counted'], 'From occupation': po['offsite']}
    assert sum(lines.values()) == po['civilian']
    note = po['tooltip_lines_note']
    assert 'Owned = in_core_states + non_core_counted' in note and 'From occupation = offsite' in note and 'not been checked' in note


# finding ingredients-03
def test_held_modifiers_the_save_holds_no_value_for_are_named_not_taken_as_zero(tmp_path):
    files = {
        'common/defines/00_defines.lua': ('NDefines = {\n\nNPolitics = {\n\tBASE_POLITICAL_POWER_INCREASE = 2,\n},\n\nNCountry = {\n'
                                          '\tBASE_STABILITY_PARTY_POPULARITY_FACTOR = 0.15,\n\tWAR_SUPPORT_TENSION_IMPACT = 0.4,\n},\n}\n'),
        'common/modifiers/00_static.txt': 'stability_good_modifier = { political_power_factor = 0.2 }\nstability_bad_modifier = { political_power_factor = -0.2 }\n',
        'common/ideas/t.txt': 'ideas = { economy = { war_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.2 } } } }\n',
        # Every value is a variable the save below does not hold.
        'common/dynamic_modifiers/dm.txt': ('dm_tribute = { cic_to_overlord_factor = tribute_var consumer_goods_factor = cg_var '
                                            'political_advisor_cost_factor = adv_var party_popularity_stability_factor = pps_var }\n'),
        # A faction manifest scales with progress the save does not hold.
        'common/factions/goals/g.txt': 'manifest_x = { modifier = { consumer_goods_factor = -0.1 political_power_factor = 0.1 } }\n',
    }
    factories = 'buildings={ industrial_complex={ level=20 } arms_factory={ level=10 } }'
    por = (' POR={ stability=0.5 cores={ 2 } dynamic_modifier={ modifier={ modifier=dm_tribute } } characters={ } '
           'politics={ political_power=200 ruling_party=democratic parties={ democratic={ popularity=60 } } ideas={ war_economy } } }')
    advisor = ('character_manager={ database={\n character={ id={ id=9 type=67 } token="POR_adv" country="POR" '
               'advisors={ advisor={ slot=political_advisor idea_token=por_adv political_power=150 traits={ } } } }\n} }\n')
    text = save(' 1={ owner="SPR" %s }\n 2={ owner="POR" %s }' % (factories, factories), spr='cores={ 1 }', others=por,
                root=advisor + 'faction={ name="F" members={ "SPR" } goal_status={ manifest=manifest_x } }\nthreat={threat=0.4}')
    svc = service(tmp_path, text, game(tmp_path, files=files, rules=False))
    fs = factory_summary(svc, 'POR')
    # The numbers are still built without the unread values; each answer now names the source that is missing.
    assert fs['construction_panel']['overlord_factor'] == 0
    assert any('dm_tribute' in x for x in fs['construction_panel']['overlord_factor_not_counted'])
    assert fs['consumer_goods']['factor'] == 0.0 and any('dm_tribute' in x for x in fs['consumer_goods']['not_counted'])
    advisors = details(svc, 'advisors', tag='POR')
    assert advisors['candidates']['political_advisor'][0]['cost'] == 150
    assert any('dm_tribute' in x for x in advisors['cost_factor_not_counted'])
    stability = details(svc, 'politics', tag='POR')['stability_estimate']
    assert any('dm_tribute' in x and 'party_popularity_stability_factor' in x for x in stability['not_counted'])
    # A detected faction manifest is named for consumer goods as it is for political power.
    assert any('manifest_x' in x for x in details(svc, 'political_power')['not_counted'])
    assert 'manifest_x' in json.dumps(factory_summary(svc)['consumer_goods']['not_counted'])
