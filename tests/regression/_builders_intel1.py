"""Synthetic saves and game folders for the test_intel1_* regression tests.

Everything is written under pytest's tmp_path; no real save and no installed game is read."""
from pathlib import Path

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

FIXTURE = Path(__file__).resolve().parents[2] / 'tests' / 'fixtures' / 'campaign.hoi4'


def make_service(root, save, game=None):
    """A Service over one synthetic save and, when `game` ({relative path: text}) is given, a synthetic game folder."""
    saves = root / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(save, encoding='utf-8')
    game_dir = None
    if game is not None:
        game_dir = root / 'game'
        game_dir.mkdir()
        for rel, body in game.items():
            path = game_dir / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding='utf-8')
    return Service(Config(root, (saves,), stale_seconds=10 ** 9, game_dir=game_dir))


def call(svc, tool, **args):
    result = svc.invoke(tool, args)
    assert result.get('success'), result
    return result['data']


def section(svc, name, **args):
    """One section of hoi4_get_country_details."""
    return call(svc, 'hoi4_get_country_details', fields=[name], **args)['sections'][name]


def law(data, slot, key):
    """One law row of a hoi4_get_available_actions answer."""
    return next(row for row in data['laws'][slot]['options'] if row['key'] == key)


def minimal_save(tail='', country='stability=0.5 politics={ political_power=10 ruling_party=fascism ideas={ } }', head=''):
    """The smallest text save: player SPR, one state, whatever follows the countries block in `tail`."""
    return ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic"\n' + head +
            '\nstates={\n 1={ owner="SPR" }\n}\ncountries={\n SPR={ ' + country + ' }\n}\n' + tail + '\n')


# --- a country at war, with law, define and idea files -------------------------------------------------------

WAR_SAVE = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-campaign"
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }
}
countries={
 SPR={
  @FLAGS@ stability=0.35 war_support=0.6 command_power=25
  politics={ political_power=180 ruling_party=fascism ideas={ @IDEAS@ } parties={ fascism={ popularity=60 } democratic={ popularity=40 } } }
  @CHARACTERS@
  diplomacy={ active_relations={ @RELATIONS@ } }
 }
 ENG={ stability=0.5 war_support=0.5 politics={ political_power=0 ruling_party=democratic } }
 FRA={ stability=0.5 war_support=0.5 politics={ political_power=0 ruling_party=democratic } }
}
@TAIL@
'''
WAR_DEFINES = '''NDefines = {
NCountry = {
	WAR_SUPPORT_TENSION_IMPACT = 0.4,
	WAR_SUPPORT_OFFNSIVE_WAR = -0.2,
	WAR_SUPPORT_DEFENSIVE_WAR = @DEFENSIVE@,
	BASE_STABILITY_WAR_FACTOR = -0.3,
	BASE_STABILITY_PARTY_POPULARITY_FACTOR = 0.15,
},
}
'''
WAR_IDEAS = '''ideas = {
 economy = { law = yes
  civilian_economy = { cost = 150 }
  war_economy = { cost = 150 }
  tot_economic_mobilisation = { cost = 150 available = { has_war_support > 0.8 } }
 }
 trade_laws = { law = yes
  free_trade = { cost = 150 } export_focus = { cost = 150 } limited_exports = { cost = 150 }
 }
 mobilization_laws = { law = yes
  volunteer_only = { cost = 150 } limited_conscription = { cost = 150 }
 }
 country = {
  spirit_a = { modifier = { @SPIRIT@ } }
 }
}
'''
IDEA_TAGS = 'idea_categories = { economy = { cost = 150 } trade_laws = { cost = 150 } mobilization_laws = { cost = 150 } }\n'
# A war of SPR against ENG; @ROLE@ is where first_was_instigator goes (left out: the save does not say who started it).
WAR_WITH_ENG = 'ENG={ war_relation={ first="SPR" second="ENG" @ROLE@ first_casualties=10 second_casualties=20 } }'
WAR_WITH_FRA = 'FRA={ war_relation={ first="SPR" second="FRA" @ROLE@ } }'
ROLE_NOT_SAVED = WAR_WITH_ENG.replace('@ROLE@', '')
ATTACKER = 'first_was_instigator=yes'
DEFENDER = 'first_was_instigator=no'


def war_campaign(root, ideas='war_economy limited_exports spirit_a', relations=ROLE_NOT_SAVED, tail='threat={threat=0.4}',
                 flags='', characters='', spirit='political_power_factor = 0.1', defensive='0.2', ideas_file=None, game=None):
    """SPR: base stability 35 %, base war support 60 %, ruling party at 60 %, 180 political power; world tension 40 %.
    With the defaults SPR is at war with ENG and the save does not record who started it."""
    text = (WAR_SAVE.replace('@IDEAS@', ideas).replace('@RELATIONS@', relations).replace('@TAIL@', tail)
            .replace('@FLAGS@', flags).replace('@CHARACTERS@', characters))
    files = {'common/defines/00_defines.lua': WAR_DEFINES.replace('@DEFENSIVE@', defensive),
             'common/ideas/laws.txt': (ideas_file or WAR_IDEAS).replace('@SPIRIT@', spirit),
             'common/idea_tags/tags.txt': IDEA_TAGS}
    files.update(game or {})
    return make_service(root, text, files)


# --- a country with advisors, a running focus and the files the political power estimate reads -----------------

ADVISOR_SAVE = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-campaign"
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }
}
countries={
 SPR={
  stability=0.35 war_support=0.6
  politics={ political_power=180 ruling_party=fascism ideas={ war_economy limited_exports @IDEAS@ } parties={ fascism={ popularity=60 } democratic={ popularity=40 } } }
  characters={ appointed_advisors={ { slot=political_advisor character={ id=901 type=71 } } } }
  @FOCUS@
  units={ }
 }
 POR={ stability=0.5 politics={ political_power=0 } units={ } }
}
@THREAT@
character_manager={ database={
 character={ id={ id=901 type=71 } token="SPR_adv" country="SPR" advisors={ advisor={ slot=political_advisor idea_token=SPR_adv_idea political_power=150 traits={ silent_workhorse } } } }
 @CHARS@
} }
'''
ADVISOR_GAME = {
    'common/defines/00_defines.lua': '''NDefines = {
NCountry = {
	BASE_STABILITY_WAR_FACTOR = -0.3,
	BASE_STABILITY_PARTY_POPULARITY_FACTOR = 0.15,
},
NPolitics = {
	BASE_POLITICAL_POWER_INCREASE = 2,
},
NFocus = {
	FOCUS_POINT_DAYS = 7,
	MAX_SAVED_FOCUS_PROGRESS = 10,
},
}
''',
    'common/ideas/laws.txt': '''ideas = {
 economy = { law = yes
  civilian_economy = { cost = 150 }
  war_economy = { cost = 150 }
 }
 trade_laws = { law = yes
  free_trade = { cost = 150 } limited_exports = { cost = 150 }
 }
 country = {
@SPIRITS@
 }
}
''',
    'common/modifiers/static.txt': 'gain_focus = { political_power_gain = -1 }\n',
    'common/country_leader/traits.txt': 'leader_traits = {\n silent_workhorse = { political_power_factor = 0.15 }\n}\n',
    'common/characters/SPR.txt': '''characters = {
 SPR_adv = { name = SPR_adv advisor = { slot = political_advisor idea_token = SPR_adv_idea traits = { silent_workhorse } } }
@CHARDEFS@
}
''',
    'common/idea_tags/tags.txt': 'idea_categories = { economy = { cost = 150 } trade_laws = { cost = 150 } }\n',
    'common/national_focus/spain.txt': 'focus_tree = { id = spanish_focus focus = { id = test_focus cost = 10 } }\n',
}


def advisor_campaign(root, ideas='', spirits='', focus='focus={ current="test_focus" progress=12 }', threat='threat={threat=0.4}',
                     chars='', chardefs='', game=True):
    """SPR with one hired political advisor (silent_workhorse, +15 % political power) and the focus test_focus running."""
    text = ADVISOR_SAVE.replace('@IDEAS@', ideas).replace('@FOCUS@', focus).replace('@THREAT@', threat).replace('@CHARS@', chars)
    files = None
    if game:
        files = {rel: body.replace('@SPIRITS@', spirits).replace('@CHARDEFS@', chardefs) for rel, body in ADVISOR_GAME.items()}
    return make_service(root, text, files)
