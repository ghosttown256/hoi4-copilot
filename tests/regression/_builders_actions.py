"""Synthetic save and game folders for the hoi4_get_available_actions regression tests.

Everything is built under pytest's tmp_path: one save with Spain (SPR) as the player, Portugal
(POR) owning one state, and England (ENG) with a country block but no state.
"""
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

STATES = 'states={\n 1={ owner="SPR" }\n 2={ owner="POR" }\n}\n'

SAVE = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-actions"
__ROOT__
__STATES__
countries={
 SPR={
  stability=0.35 war_support=0.6 __COUNTRY__
  politics={ political_power=__PP__ ruling_party=fascism }
  focus={ __FOCUS__ }
  diplomacy={ __DIPLO__ }
 }
 POR={ stability=0.5 politics={ political_power=0 ruling_party=democratic } }
 ENG={ stability=0.5 politics={ political_power=0 ruling_party=democratic } }
}
'''


def make_service(tmp_path, decisions='', cats='SPR_cat = { }\n', focus='', country='', focus_save='', diplo='',
                 loc='', states=STATES, root='', political_power=180, extra=None):
    """A Service over one synthetic save and one synthetic game folder.

    decisions / cats / focus are the text of the game's decision, category and focus files;
    country / focus_save / diplo / root / states are spliced into the save; loc is extra
    localisation lines; extra maps more game files (relative path -> text).
    """
    data = tmp_path / 'data'
    saves = data / 'save games'
    saves.mkdir(parents=True)
    if 'flags=' not in country:
        country += ' flags={ }'     # a saved, empty flags block: has_country_flag is then "no", not unknown
    text = (SAVE.replace('__ROOT__', root).replace('__STATES__', states).replace('__COUNTRY__', country)
            .replace('__PP__', str(political_power)).replace('__FOCUS__', focus_save).replace('__DIPLO__', diplo))
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    game = tmp_path / 'game'
    for sub in ('localisation/english', 'common/decisions/categories', 'common/national_focus'):
        (game / sub).mkdir(parents=True)
    (game / 'localisation/english/x_l_english.yml').write_text('l_english:\n' + loc, encoding='utf-8')
    (game / 'common/decisions/categories/cats.txt').write_text(cats, encoding='utf-8')
    (game / 'common/decisions/d.txt').write_text(decisions, encoding='utf-8')
    (game / 'common/national_focus/f.txt').write_text(focus, encoding='utf-8')
    for rel, body in (extra or {}).items():
        path = game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding='utf-8')
    return Service(Config(data, (saves,), stale_seconds=10 ** 9, game_dir=game))


def call(svc, tool, **args):
    result = svc.invoke(tool, args)
    assert result.get('success'), result
    return result['data']


def decisions(svc, **args):
    """The `decisions` part of hoi4_get_available_actions."""
    return call(svc, 'hoi4_get_available_actions', include='decisions', **args)['decisions']


def decision_rows(svc, **args):
    # A category cut to a count line carries no rows.
    return {row['key']: row for cat in decisions(svc, **args)['categories'] for row in cat.get('decisions', [])}


def categories(block):
    return {cat['key']: cat for cat in block['categories']}


def focuses(svc, **args):
    """The `focuses` part of hoi4_get_available_actions."""
    return call(svc, 'hoi4_get_available_actions', include='focuses', **args)['focuses']


def focus_rows(svc, **args):
    return {row['key']: row for row in focuses(svc, **args).get('available', [])}


def status(*entries):
    """A country's decision_status block from raw entries."""
    return 'decision_status={ ' + ' '.join(entries) + ' }'
