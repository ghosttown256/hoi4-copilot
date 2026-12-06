"""Synthetic saves and game folders for the intelligence, commander, character and decision-count tests.

Everything is built in tmp_path. The save has Spain (SPR) as the player and first country; the layouts are the
ones the readers accept, not layouts confirmed against a real save.
"""
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

LOC = 'l_english:\n SPR: "Spain"\n ENG: "United Kingdom"\n POR: "Portugal"\n'

# 25 agency upgrades: the crypto department (strength 1, power 50), a three-level crypto upgrade
# (strength 1 / 1 / 2, power 0 / 25 / 0), 22 plain ones and one whose own rule asks for a war.
UPGRADES = (
    'branch_crypto = {\n'
    ' upgrade_form_department = { level = { modifier = { crypto_department_enabled = 1 crypto_strength = 1 decryption_power = 50 } } modifiers_during_progress = { civilian_factory_use = 5 } }\n'
    ' upgrade_crypto_a = { level = { modifier = { crypto_strength = 1 } } level = { modifier = { crypto_strength = 1 decryption_power = 25 } } level = { modifier = { crypto_strength = 2 } } }\n'
    '}\nbranch_intelligence = {\n'
    + ''.join(' upgrade_u%02d = { level = { modifier = { army_intel_factor = 0.1 } } modifiers_during_progress = { civilian_factory_use = 5 } }\n' % i for i in range(1, 23))
    + ' upgrade_gated = { available = { has_war = yes } level = { modifier = { x = 1 } } }\n}\n')

OPERATIONS = (
    'operation_steal_tech = { days = 60 network_strength = 30 operatives = 2 }\n'
    'operation_coup = { days = 90 network_strength = 50 operatives = 1 required_tokens = { token_embassy } }\n'
    'operation_needs3 = { days = 10 network_strength = 10 operatives = 3 }\n'
    'operation_blocked = { days = 30 network_strength = 20 operatives = 1 available = { always = no } }\n'
    'operation_costly = { days = 30 network_strength = 20 operatives = 1 equipment = { infantry_equipment = 100 } }\n'
    'operation_easy = { days = 30 network_strength = 5 operatives = 1 }\n')

DEFINES = ('NDefines = {\nNIntel = {\n\tCRYPTO_BASE_CRYPTO_POINTS_NEEDED = 20000,\n'
           '\tCRYPTO_POINTS_NEEDED_PER_STRENGTH = 1000,\n},\n}\n')


def game_files(upgrades=UPGRADES, operations=OPERATIONS, defines=DEFINES, extra=None):
    """A game folder as {relative path: text}; pass None to leave a file out, `extra` adds further files."""
    files = {'localisation/english/x_l_english.yml': LOC}
    if upgrades is not None:
        files['common/intelligence_agency_upgrades/upgrades.txt'] = upgrades
    if operations is not None:
        files['common/operations/00_operations.txt'] = operations
    if defines is not None:
        files['common/defines/00_defines.lua'] = defines
    files.update(extra or {})
    return files


def decision_files(body):
    """A game folder with one decision category SPR_cat holding the given decisions."""
    return {'localisation/english/x_l_english.yml': LOC,
            'common/decisions/categories/c.txt': 'SPR_cat = { }\n',
            'common/decisions/SPR.txt': 'SPR_cat = {\n' + body + '\n}\n'}


def save(spr='', others='', tail='', politics='political_power=180 ruling_party=fascism',
         states='1={ owner="SPR" } 2={ owner="ENG" }', stock='equipment={ id={ id=51 type=70 } amount=120 }'):
    """A save text. `spr` goes into Spain's country block, `others` are further country blocks, `tail` further
    root blocks. Spain has 180 political power, 25 command power and 120 infantry equipment unless told otherwise."""
    return ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic"\n'
            'states={ %s }\n'
            'equipments={ infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" } }\n'
            'countries={\n SPR={ stability=0.5 war_support=0.5 command_power=25\n'
            '  politics={ %s }\n'
            '  production={ equipments={ %s } }\n'
            '  %s\n }\n%s\n}\n%s') % (states, politics, stock, spr, others, tail)


def countries(*tags, body='stability=0.7'):
    return ''.join(' %s={ %s }\n' % (t, body) for t in tags)


def make_service(tmp_path, text, game=None):
    data = tmp_path / 'data'
    saves = data / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    folder = None
    if game is not None:
        folder = tmp_path / 'game'
        for rel, body in game.items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding='utf-8')
    return Service(Config(data, (saves,), stale_seconds=10 ** 9, game_dir=folder))


def call(service, tool, **args):
    result = service.invoke(tool, args)
    assert result.get('success'), result
    return result['data']


def wire(service, tool, **args):
    """The answer as a client receives it (with data.lists_cut and notes)."""
    answer, _text, is_error = Presenter(service, tools='all').call(tool, args)
    assert not is_error and answer.get('success'), answer
    return answer


def intelligence(service, **args):
    return call(service, 'hoi4_get_country_details', fields=['intelligence'], **args)['sections']['intelligence']


def decision_rows(service, **args):
    """{decision key: row} of hoi4_get_available_actions(include="decisions")."""
    data = call(service, 'hoi4_get_available_actions', include='decisions', limit=80, **args)
    return {row['key']: row for cat in data['decisions']['categories'] for row in cat['decisions']}
