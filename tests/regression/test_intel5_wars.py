"""hoi4_get_wars: side totals, who counts as attacker, enemies without losses, wargoals inside a faction,
and the per-save table behind enemies_of."""
import pytest

from _builders_intel5 import ask, make_service, puppet, save_text, war

from hoi4_copilot import intelligence


def first_war(tmp_path, countries, tail=''):
    return ask(make_service(tmp_path, save_text(countries, tail=tail)), 'hoi4_get_wars')['wars'][0]


def relations(*records):
    return 'diplomacy={ active_relations={ %s } }' % ' '.join(records)


# finding intel5-01
def test_three_way_war_counts_each_loss_for_the_side_that_suffered_it(tmp_path):
    # AAA fights BBB and CCC, and BBB and CCC fight each other: the graph has no clean two sides.
    countries = '\n'.join([
        ' AAA={ %s units={} }' % relations(war('AAA', 'BBB', lost_first=100, lost_second=200, started_by_first=True),
                                           war('AAA', 'CCC', lost_first=1000, lost_second=2000, started_by_first=True)),
        ' BBB={ %s units={} }' % relations(war('BBB', 'CCC', start='1939.9.2.12', lost_first=50000, lost_second=70000, started_by_first=True)),
        ' CCC={ units={} }'])
    conflict = first_war(tmp_path, countries)
    lost = {tuple(sorted(m['tag'] for m in conflict[role]['members'])): conflict[role]['casualties_suffered']
            for role in ('attackers', 'defenders')}
    # AAA lost 100 + 1000. The other side lost 200 + 2000 against AAA and 50000 + 70000 against each other.
    assert lost == {('AAA',): 1100, ('BBB', 'CCC'): 122200}
    assert 'fighting each other' in conflict['note']
    assert conflict['player_summary']['total_casualties_suffered'] == 1100


# finding intel5-13
def test_the_side_that_opened_the_conflict_is_the_attacker_not_the_one_with_more_declarations(tmp_path):
    def conflict(tmp, eee_start):
        # BBB attacks AAA first; later AAA and its puppet EEE each declare on CCC.
        countries = '\n'.join([
            ' AAA={ %s units={} }' % relations(war('AAA', 'BBB', start='1939.9.1.12', started_by_first=False),
                                               war('AAA', 'CCC', start='1939.10.1.12', started_by_first=True), puppet('AAA', 'EEE')),
            ' BBB={ units={} }', ' CCC={ units={} }',
            ' EEE={ %s units={} }' % relations(war('EEE', 'CCC', start=eee_start, started_by_first=True))])
        return first_war(tmp, countries)

    opened_by_bbb = conflict(tmp_path / 'a', '1939.10.2.12')
    assert opened_by_bbb['bilateral_wars'] == 3 and opened_by_bbb['start_date'] == '1939.9.1.12'
    assert [m['tag'] for m in opened_by_bbb['attackers']['members']] == ['BBB', 'CCC']
    assert opened_by_bbb['roles_known'] is True and opened_by_bbb['player_summary']['side'] == 'defenders'

    # Both sides start a war on the opening day: the save does not decide who attacked.
    same_day = conflict(tmp_path / 'b', '1939.9.1.12')
    assert same_day['roles_known'] is False and 'side_note' in same_day['player_summary']


# finding intel5-12
def test_player_started_is_left_out_when_the_save_names_no_instigator(tmp_path):
    countries = '\n'.join([
        ' AAA={ %s units={} }' % relations(war('AAA', 'BBB'), war('AAA', 'CCC', start='1939.10.1.12', started_by_first=True)),
        ' BBB={ units={} }', ' CCC={ units={} }'])
    conflict = first_war(tmp_path, countries)
    rows = {row['tag']: row for row in conflict['player_summary']['enemies']}
    assert rows['CCC']['player_started'] is True and rows['CCC']['started_by'] == 'AAA'
    assert 'player_started' not in rows['BBB'] and 'started_by' not in rows['BBB']


# finding intel5-17
def test_an_enemy_without_losses_keeps_the_start_and_the_instigator_of_its_war(tmp_path):
    # CCC has been fought since 1939; BBB declared war on the save date, nobody has lost anything yet.
    countries = '\n'.join([
        ' AAA={ %s units={} }' % relations(war('AAA', 'BBB', start='1940.8.1.1', lost_first=0, lost_second=0, started_by_first=False),
                                           war('AAA', 'CCC', started_by_first=True)),
        ' BBB={ units={} }', ' CCC={ units={} }'])
    summary = first_war(tmp_path, countries)['player_summary']
    assert [row['tag'] for row in summary['enemies']] == ['CCC']
    assert summary['enemies_without_casualties'] == ['BBB']            # the tags stay as they were
    assert summary['enemies_without_casualties_facts'] == [
        {'tag': 'BBB', 'war_start': '1940.8.1.1', 'player_started': False, 'started_by': 'BBB'}]


# finding intel5-16
def test_wargoals_between_faction_members_are_listed_whoever_holds_them(tmp_path):
    wargoal = lambda actor, target: ('diplomacy={ wargoals={ take_state={ wargoaldata_actor="%s" wargoaldata_recipient="%s" type=take_state } } }'
                                     % (actor, target))
    faction = 'faction={ name="Bloc" members={ "AAA" "BBB" "CCC" } }'

    def listed(tmp, holder, target):
        blocks = {tag: 'units={}' for tag in ('AAA', 'BBB', 'CCC', 'DDD')}
        blocks[holder] = wargoal(holder, target) + ' units={}'
        countries = '\n'.join(' %s={ %s }' % item for item in blocks.items())
        data = ask(make_service(tmp, save_text(countries, tail=faction)), 'hoi4_get_wars')
        return {key: [(w['actor'], w['target']) for w in data.get(key, [])]
                for key in ('wargoals_within_your_side', 'wargoals_pending_against_your_side', 'your_side_wargoals_pending')}, data

    lists, data = listed(tmp_path / 'member_on_player', 'BBB', 'AAA')
    assert lists['wargoals_within_your_side'] == [('BBB', 'AAA')] and data['wargoals_within_your_side_count'] == 1
    assert 'a member\'s against you' in data['wargoals_within_your_side_note']
    lists, data = listed(tmp_path / 'member_on_member', 'CCC', 'BBB')
    assert lists['wargoals_within_your_side'] == [('CCC', 'BBB')]
    lists, data = listed(tmp_path / 'player_on_member', 'AAA', 'BBB')
    assert lists['wargoals_within_your_side'] == [('AAA', 'BBB')]
    # One end outside the faction: the two other lists, as before.
    lists, data = listed(tmp_path / 'outsider', 'DDD', 'CCC')
    assert lists == {'wargoals_within_your_side': [], 'wargoals_pending_against_your_side': [('DDD', 'CCC')], 'your_side_wargoals_pending': []}
    lists, data = listed(tmp_path / 'ours', 'BBB', 'DDD')
    assert lists == {'wargoals_within_your_side': [], 'wargoals_pending_against_your_side': [], 'your_side_wargoals_pending': [('BBB', 'DDD')]}


@pytest.mark.parametrize('tool', ['hoi4_get_wars', 'hoi4_get_world_overview', 'hoi4_get_campaign_briefing'])
# finding performance-17
def test_enemies_of_reads_the_war_relations_once_however_large_the_faction(tmp_path, monkeypatch, tool):
    walks = [0]
    inside = [0]

    class Counted(list):
        """The list of bilateral wars; counts the times enemies_of walks through it."""

        def __iter__(self):
            walks[0] += 1 if inside[0] else 0
            return super().__iter__()

    war_relations = intelligence.Intelligence.war_relations
    enemies_of = intelligence.Intelligence.enemies_of

    def counted_relations(self):
        found = war_relations(self)
        if not isinstance(found, Counted):
            found = self._war_relations = Counted(found)
        return found

    def watched_enemies_of(self, tag):
        inside[0] += 1
        try:
            return enemies_of(self, tag)
        finally:
            inside[0] -= 1

    monkeypatch.setattr(intelligence.Intelligence, 'war_relations', counted_relations)
    monkeypatch.setattr(intelligence.Intelligence, 'enemies_of', watched_enemies_of)

    def walks_of_a_warm_call(members):
        # The player is at war with 12 countries; only the size of the player's faction differs.
        allies = [f'A{i:02d}' for i in range(members)]
        enemies = [f'E{i:02d}' for i in range(12)]
        countries = [' %s={ stability=0.5 war_support=0.5 politics={ political_power=50 ruling_party=fascism } %s units={ } }'
                     % (tag, relations(*(war(tag, e, started_by_first=False) for e in enemies)) if tag == allies[0] else '') for tag in allies]
        countries += [' %s={ stability=0.5 politics={ political_power=5 ruling_party=democratic } units={ } }' % tag for tag in enemies]
        states = ' '.join('%d={ owner="%s" controller="%s" manpower_pool={ available=1000 total=1000 } }' % (n, tag, tag)
                          for n, tag in enumerate(allies + enemies, 1))
        tail = '\n'.join('faction={ name="%s" members={ %s } }' % (name, ' '.join('"%s"' % t for t in tags))
                         for name, tags in (('Axis', allies), ('Allies', enemies)))
        service = make_service(tmp_path / f'faction-of-{members}', save_text('\n'.join(countries), states=states, player=allies[0], tail=tail))
        ask(service, tool)                   # the save is parsed and the war relations are cached
        walks[0] = 0
        answer = ask(service, tool)
        if tool == 'hoi4_get_wars':
            # The table gives the same enemies as reading every war did.
            assert answer['at_war'] is True and answer['wars'][0]['player_war']['enemies'] == enemies
        return walks[0]

    small, large = walks_of_a_warm_call(5), walks_of_a_warm_call(25)
    assert small == large and large <= 1, (small, large)
