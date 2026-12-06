"""Mechanical checks of the Agent Skill against the tool catalog.

The skill is what a model reads before it advises the player, so every tool, argument, section
and lookup kind it names must exist. These tests read the skill files and docs/tool-catalog.json
only; test_skill_results.py checks result fields on synthetic data.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / 'skills' / 'hoi4-play-advisor'
CATALOG = json.loads((ROOT / 'docs' / 'tool-catalog.json').read_text(encoding='utf-8'))
TOOLS = {tool['name']: tool['inputSchema']['properties'] for tool in CATALOG['tools']}
FILES = sorted(SKILL.rglob('*.md'))
TEXT = {path.relative_to(SKILL).as_posix(): path.read_text(encoding='utf-8') for path in FILES}
CORE = TEXT['SKILL.md']


def enum_of(tool, argument):
    schema = TOOLS[tool][argument]
    return set(schema.get('enum') or schema['items']['enum'])


# include of hoi4_get_available_actions is free text in the schema (a comma list of these words).
ACTION_PARTS = {'all', 'decisions', 'focuses', 'laws'}


def squeezed(text):
    return ' '.join(text.split())


# finding skill-20
def test_every_tool_name_in_the_skill_exists():
    assert len(TOOLS) == 27
    for name, text in TEXT.items():
        unknown = set(re.findall(r'hoi4_[a-z0-9_]+', text)) - set(TOOLS)
        assert not unknown, f'{name} names tools the server does not have: {sorted(unknown)}'


def test_the_routing_table_names_all_tools():
    table = '\n'.join(line for line in CORE.splitlines() if line.startswith('|'))
    missing = [name for name in TOOLS if f'`{name}' not in table]
    assert not missing, f'SKILL.md routing table does not name: {missing}'


def test_arguments_and_choices_in_the_skill_exist():
    every_argument = {argument for properties in TOOLS.values() for argument in properties}
    choices = dict(kind=enum_of('hoi4_lookup_game_data', 'kind'), match=enum_of('hoi4_lookup_game_data', 'match'),
                   fields=enum_of('hoi4_get_country_details', 'fields'),
                   include=ACTION_PARTS | enum_of('hoi4_get_production', 'include'))
    for name, text in TEXT.items():
        # hoi4_tool(argument=...) and hoi4_tool(argument, argument): the tool has each argument.
        for tool, inside in re.findall(r'(hoi4_[a-z0-9_]+)\(([^)]*)\)', text):
            named = re.findall(r'([a-z_]+)\s*=', inside) or ([] if '"' in inside else re.findall(r'[a-z_]+', inside))
            unknown = set(named) - set(TOOLS[tool])
            assert not unknown, f'{name}: {tool} has no argument {sorted(unknown)}'
        # `argument=value` anywhere in backticks: a real argument, and a valid choice where the catalog lists choices.
        for argument, value in re.findall(r'`([a-z_]+)=\[?"([a-z_]+)"', text):
            assert argument in every_argument, f'{name}: no tool has an argument {argument}'
            if argument in choices:
                assert value in choices[argument], f'{name}: {argument}="{value}" is not a valid choice'
        for value in re.findall(r'^\s*`?\["([a-z_]+)"\]', text, re.M) + re.findall(r'[,;] `\["([a-z_]+)"\]`', text):
            assert value in choices['fields'], f'{name}: ["{value}"] is not a section'


# finding skill-16
# finding regress3-14
def test_section_list_matches_the_catalog():
    listed = set(re.findall(r'[`"]([a-z_]+)[`"]', TEXT['references/tool-routing.md'].split('## Sections of a country')[1].split('## ')[0]))
    sections = enum_of('hoi4_get_country_details', 'fields')
    assert sections - listed == set(), f'tool-routing.md does not list the sections {sorted(sections - listed)}'
    assert '`data.sections_omitted`' in TEXT['references/tool-routing.md']


# finding skill-15
def test_lookup_kinds_table_matches_the_catalog():
    table = TEXT['references/game-rules.md'].split('## What can be looked up')[1].split('## ')[0]
    rows = [line.split('|')[1] for line in table.splitlines() if line.startswith('| `') and not line.startswith('| `kind` |')]
    listed = {kind for cell in rows for kind in re.findall(r'`([a-z_]+)`', cell)}
    assert listed == enum_of('hoi4_lookup_game_data', 'kind')
    any_row = next(line for line in table.splitlines() if line.startswith('| `any`'))
    assert '`define`' in any_row and '`wiki`' in any_row
    assert '`text_next_offset`' in TEXT['references/game-rules.md']


# finding skill-09
def test_reduced_tool_set_matches_the_catalog():
    section = TEXT['references/tool-routing.md'].split('## The reduced tool set')[1]
    core_part, rest = section.split('\n- ', 1)
    assert set(re.findall(r'hoi4_[a-z0-9_]+', core_part)) == set(CATALOG['core_tools'])
    single_section = {'hoi4_get_production', 'hoi4_get_navy', 'hoi4_get_air_force', 'hoi4_get_research', 'hoi4_get_division_templates'}
    without_substitute = set(re.findall(r'hoi4_[a-z0-9_]+', rest)) - {'hoi4_get_country_details'}
    assert without_substitute == set(TOOLS) - set(CATALOG['core_tools']) - single_section
    assert 'HOI4_TOOLS' in CORE and all(f'`{name}`' in CORE.split('## Mistakes to avoid')[0].split('reduced set')[1] for name in single_section)


def test_every_relative_link_resolves_and_every_reference_is_linked_from_the_skill():
    for path in FILES:
        for target in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', path.read_text(encoding='utf-8')):
            if '://' not in target:
                assert (path.parent / target).is_file(), f'{path.name}: link to {target} does not resolve'
    linked = set(re.findall(r'\]\((references/[^)#]+)\)', CORE))
    assert linked == {name for name in TEXT if name != 'SKILL.md'}


# finding skill-17
# finding skill-18
def test_the_skill_is_a_short_core_with_bounded_references():
    assert len(CORE.splitlines()) <= 200
    assert 'Broad question' in CORE and 'A narrow question goes straight to its tool' in squeezed(CORE)
    for name, text in TEXT.items():
        lines = text.splitlines()
        assert len(lines) <= 200, f'{name} has {len(lines)} lines'
        if name != 'SKILL.md':
            assert '(../SKILL.md)' in '\n'.join(lines[:4]), f'{name} does not link back to the skill at the top'
            if len(lines) > 100:
                assert any(line.startswith('Contents:') for line in lines[:10]), f'{name} is over 100 lines and has no contents list at the top'


# finding skill-19
def test_front_matter_has_exactly_name_and_description():
    head = CORE.split('---\n')[1]
    keys = dict(line.split(': ', 1) for line in head.strip().splitlines())
    assert list(keys) == ['name', 'description']
    assert keys['name'] == SKILL.name
    assert 0 < len(keys['description']) <= 1024
    assert not re.search(r'\b(I|you|your)\b', keys['description']), 'the description is written in the third person'
    # The body, not the front matter, says which licence and which server version the text belongs to.
    assert '`LICENSE`' in CORE and '`hoi4_get_server_status`' in CORE


def test_no_private_details_in_the_skill():
    for path in sorted(p for p in SKILL.rglob('*') if p.is_file() and not p.name.startswith('.')):
        text = path.read_text(encoding='utf-8')
        assert not re.search(r'[\w.+-]+@[\w-]+\.[a-z]{2,}', text), f'{path.name} holds an e-mail address'
        assert not re.search(r'(/Users/|/home/|[A-Za-z]:\\Users\\)', text), f'{path.name} holds a home-directory path'


# Sentences earlier versions of the skill stated and that were false for the tools; each must stay out.
STALE = [
    ('skill-24', 'SKILL.md', 'Every result starts with `save`'),
    ('skill-14', 'SKILL.md', 'Do not fall back to an older save, guess'),
    ('skill-12', 'references/game-rules.md', 'is what must be researched first'),
    ('skill-02', 'references/territory-and-building.md', 'does not record exports per buyer'),
    ('intel5-07', 'references/territory-and-building.md', 'Say so instead of guessing'),
    ('skill-03', 'references/territory-and-building.md', 'has no known core decision'),
    ('skill-08', 'references/war-and-fronts.md', 'are not parsed from saves'),
    ('skill-22', 'references/navy-air-subjects.md', 'The exact threshold is an engine calculation'),
    ('skill-23', 'references/navy-air-subjects.md', 'closes any naval passage warning'),
    ('hygiene-24', 'references/peace-conference.md', 'compete with theirs'),
    ('skill-25', 'references/peace-conference.md', '(F5)'),
    ('skill-13', 'references/peace-conference.md', 'core_of_ally'),
    ('skill-11', 'references/peace-conference.md', 'Score has no use outside the conference.'),
    ('tolerance-20', 'references/tool-routing.md', 'are matched regardless of case and plural'),
]


@pytest.mark.parametrize('finding,name,sentence', STALE, ids=[row[0] for row in STALE])
def test_a_corrected_sentence_stays_out(finding, name, sentence):
    assert squeezed(sentence) not in squeezed(TEXT[name]), f'{name} states again: {sentence}'
    assert all(squeezed(sentence) not in squeezed(text) for text in TEXT.values())


def test_the_corrected_statements_are_present():
    # finding skill-24: results without a save block are named.
    assert 'have no `save`' in squeezed(CORE)
    # finding skill-14: an older save needs the player's agreement.
    assert 'use it only when they agree' in squeezed(CORE)
    territory, war = TEXT['references/territory-and-building.md'], TEXT['references/war-and-fronts.md']
    # finding skill-02, finding intel5-07: trade partners are in the result.
    assert '`imported_from`' in territory and '`exported_to`' in territory
    # finding skill-03: state-targeted coring decisions are checked before "no core path".
    assert 'hoi4_get_available_actions(include="decisions")' in territory
    # finding skill-08: the field the diplomacy section returns is named.
    assert '`active_justifications`' in war
    # finding skill-22: the autonomy points the tool computes are named.
    autonomy = TEXT['references/navy-air-subjects.md']
    assert all(f'`{key}`' in autonomy for key in ('points_in_level', 'points_needed_for_next', 'points_to_next',
                                                    'current_min_freedom_level', 'next_min_freedom_level'))
    # finding skill-23, finding hygiene-24: the two repaired sentences.
    assert 'adds a warning line to `summary`' in squeezed(autonomy)
    assert "compete with the player's" in squeezed(TEXT['references/peace-conference.md'])
