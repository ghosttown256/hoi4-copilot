"""Laws: which one is held, which ones are offered, and what a row says when something could not be checked."""
import pytest

from _builders_intel1 import WAR_IDEAS, call, make_service, section, war_campaign


# finding intel1-04
def test_held_law_is_found_through_the_game_files_whatever_it_is_called(tmp_path):
    # The game folder defines one more economy law (a mod's, a later patch's, a country's own); the country holds it.
    ideas = WAR_IDEAS.replace('  civilian_economy = { cost = 150 }',
                              '  mefo_economy = { cost = 150 allowed_to_remove = { always = no } }\n  civilian_economy = { cost = 150 }')
    politics = section(war_campaign(tmp_path, relations='', ideas='mefo_economy limited_exports spirit_a', ideas_file=ideas), 'politics')
    assert politics['laws']['economy'] == 'mefo_economy'
    economy = politics['laws_available']['economy']
    assert economy['current'] == 'mefo_economy'
    ready = {option['key']: option['ready'] for option in economy['options']}
    assert 'mefo_economy' not in ready                    # the held law is not offered as a law to switch to
    assert ready and set(ready.values()) == {'no'}        # allowed_to_remove = { always = no } blocks every other option


# finding intel1-22
@pytest.mark.parametrize('saved', ['political_power="abc"', ''], ids=['not_a_number', 'absent'])
def test_unknown_because_of_unreadable_political_power_says_so(tmp_path, saved):
    save = '''HOI4txt
player="GER"
date="1940.8.1.1"
version="1.19.3-test"
character_manager={ database={ character={ id={ id=5 type=71 } country="GER" token="GER_adv" advisors={ advisor={ slot=political_advisor idea_token=GER_adv_pa political_power=150 traits={ silent_workhorse } } } } } }
countries={
 GER={ stability=0.5 war_support=0.5 politics={ %s ruling_party=fascism ideas={ isolation } } characters={ } }
}
''' % saved
    game = {
        'localisation/english/x_l_english.yml': 'l_english:\n',
        'common/ideas/e.txt': 'ideas = { economy = { law = yes civilian_economy = { cost = 150 } isolation = { cost = 150 } } }\n',
        'common/characters/c.txt': 'characters = { GER_adv = { name = GER_adv advisor = { slot = political_advisor idea_token = GER_adv_pa '
                                   'allowed = { original_tag = GER } traits = { silent_workhorse } } } }\n',
    }
    svc = make_service(tmp_path / 'game files', save, game)
    reason = 'political power not readable in the save'
    row = call(svc, 'hoi4_get_available_actions', include='laws')['laws']['economy']['options'][0]
    assert (row['key'], row['ready'], row['unknown']) == ('civilian_economy', 'unknown', [reason])
    row = section(svc, 'advisors')['candidates']['political_advisor'][0]
    assert (row['key'], row['ready'], row['unknown']) == ('GER_adv', 'unknown', [reason])
    # Without game files politics carries no *_names keys, and its evidence does not point to them.
    politics = section(make_service(tmp_path / 'no game files', save), 'politics')
    assert 'law_names' not in politics and 'law_names' not in politics['evidence'] and 'ideas_and_spirits_names' not in politics['evidence']
    politics = section(svc, 'politics')
    assert 'ideas_and_spirits_names' in politics['evidence'] and 'law_names' in politics['evidence']


UNCONDITIONAL_LAWS = '''ideas = {
 economy = { law = yes
  civilian_economy = { cost = 150 removal_cost = -1 }
  low_economic_mobilisation = { cost = 150 removal_cost = -1 available = { always = yes } }
  war_economy = { cost = 150 removal_cost = -1 available = { always = yes } }
 }
 trade_laws = { law = yes
  free_trade = { cost = 150 removal_cost = -1 }
  export_focus = { cost = 150 removal_cost = -1 }
  limited_exports = { cost = 150 removal_cost = -1 }
 }
}
'''


def _laws(tmp_path):
    save = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic"
states={ 1={ owner="SPR" } }
countries={
 SPR={ stability=0.35 war_support=0.6 politics={ political_power=180 ruling_party=fascism ideas={ war_economy limited_exports } } units={ } }
}
'''
    game = {'localisation/english/x_l_english.yml': 'l_english:\n civilian_economy: "Civilian Economy"\n', 'common/ideas/_economic.txt': UNCONDITIONAL_LAWS}
    return call(make_service(tmp_path, save, game), 'hoi4_get_available_actions', include='laws')['laws']


# finding actions-19
def test_laws_left_out_of_the_options_are_named_with_the_reason(tmp_path):
    # Whether the game offers a law that has removal_cost = -1 and no `available` block needs the installed game
    # (see the report). Until that is read, such a law is not offered and not hidden either: it is named.
    economy = _laws(tmp_path)['economy']
    assert economy['current'] == 'war_economy'
    assert [option['key'] for option in economy['options']] == ['low_economic_mobilisation']
    assert economy['not_listed'] == [{'key': 'civilian_economy', 'name': 'Civilian Economy'}]
    assert 'removal_cost = -1' in economy['not_listed_reason'] and 'in game' in economy['not_listed_reason']


# finding claims1-04
def test_a_law_slot_whose_other_laws_are_all_left_out_is_still_reported(tmp_path):
    trade = _laws(tmp_path)['trade']
    assert trade['current'] == 'limited_exports' and 'options' not in trade
    assert [law['key'] for law in trade['not_listed']] == ['free_trade', 'export_focus']
