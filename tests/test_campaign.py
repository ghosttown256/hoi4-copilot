"""Campaign advice regressions using only the public save fixture and temporary rules."""
from pathlib import Path
import tempfile
import unittest

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service


FIXTURE = (Path(__file__).parent / 'fixtures' / 'campaign.hoi4').read_text(encoding='utf-8')
WAR = 'war_relation={ first="SPR" second="ENG" first_casualties=10 second_casualties=20 }'
DECLARATION = 'active_war={ name="Test war" original_attacker="SPR" attackers={"SPR"} defenders={"ENG"} }'


class CampaignTests(unittest.TestCase):
    def service(self, save=FIXTURE, files=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        saves = data / 'saves'
        saves.mkdir()
        (saves / 'campaign.hoi4').write_text(save, encoding='utf-8')
        game = None
        if files:
            game = data / 'game'
            (game / 'localisation').mkdir(parents=True)
            for relative, content in files.items():
                target = game / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding='utf-8')
        return Service(Config(data, (saves,), game_dir=game))

    def call(self, service, tool, **args):
        result = service.invoke('hoi4_' + tool, args)
        self.assertTrue(result['success'], result)
        return result['data']

    def test_focus_branch_visibility(self):
        save = FIXTURE.replace('current="test_focus"', 'tree="sample" current="test_focus"')
        files = {'common/national_focus/sample.txt': """
            focus_tree = {
                id = sample
                focus = { id = open_focus }
                focus = { id = hidden_focus allow_branch = { always = no } }
            }
        """}
        result = self.call(self.service(save, files), 'get_available_actions', include='focuses')['focuses']
        self.assertEqual(1, result['available_total'])
        self.assertEqual([('open_focus', 'yes')], [(r['key'], r['ready']) for r in result['available']])

    def test_dynamic_and_inherited_focus_branches(self):
        save = FIXTURE.replace('current="test_focus"', 'tree="sample" current="test_focus" completed=hidden_root completed=unknown_root completed=open_root')
        files = {'common/national_focus/sample.txt': """
            focus_tree = { id = sample
                focus = { id = hidden_root allow_branch = { always = no } }
                focus = { id = unknown_root allow_branch = { unsupported = yes } }
                focus = { id = open_root }
                focus = { id = hidden_child prerequisite = { focus = hidden_root } }
                focus = { id = uncertain_child prerequisite = { focus = unknown_root } }
                focus = { id = alternate_parent prerequisite = { focus = hidden_root focus = open_root } }
                focus = { id = own_gate prerequisite = { focus = hidden_root } allow_branch = { always = yes } }
            }
        """}
        result = self.call(self.service(save, files), 'get_available_actions', include='focuses')['focuses']
        choices = {r['key']: r['ready'] for r in result['available']}
        self.assertEqual({'alternate_parent': 'yes', 'own_gate': 'yes', 'uncertain_child': 'unknown'}, choices)

    def test_dlc_gates_follow_the_save(self):
        files = {
            'dlc/test/test.dlc': 'name="Installed DLC"',
            'common/decisions/categories/sample.txt': 'SPR_choices={}',
            'common/decisions/sample.txt': 'SPR_choices={ SPR_use_dlc={ available={ has_dlc="Installed DLC" } } }',
        }
        for metadata, ready in [('dlcs={"Installed DLC"}', 'yes'), ('dlcs={"example DLC"}', 'no'),
                                ('dlcs={}', 'no'), ('', 'unknown'), ('dlcs={unrecognised={}}', 'unknown')]:
            with self.subTest(metadata=metadata):
                service = self.service(FIXTURE.replace('dlcs={ "example DLC" }', metadata), files)
                decisions = self.call(service, 'get_available_actions', include='decisions', category='SPR_choices')
                self.assertEqual(ready, decisions['decisions']['categories'][0]['decisions'][0]['ready'])

    def test_unreadable_shared_parent_leaves_other_focuses_available(self):
        save = FIXTURE.replace('current="test_focus"', 'tree="sample" current="test_focus" completed=broken')
        files = {'common/national_focus/sample.txt': """
            shared_focus = { id = broken completion_reward = { bad = = } }
            focus_tree = { id = sample shared_focus = broken
                focus = { id = child prerequisite = { focus = broken } }
                focus = { id = good }
            }
        """}
        result = self.call(self.service(save, files), 'get_available_actions', include='focuses')['focuses']
        self.assertEqual({'child': 'unknown', 'good': 'yes'}, {row['key']: row['ready'] for row in result['available']})

    def test_war_instigator(self):
        for flag, expected in [('', None), ('first_was_instigator=yes', True), ('first_was_instigator=no', False)]:
            with self.subTest(flag=flag):
                service = self.service(FIXTURE.replace(WAR, WAR[:-1] + flag + ' }'))
                war = self.call(service, 'get_wars')['wars'][0]
                enemy = war['player_summary']['enemies'][0]
                self.assertIs(expected, enemy.get('player_started'))
                self.assertEqual(expected is not None, war['roles_known'])

    def test_active_war_reaches_all_campaign_views(self):
        for enclosing in [DECLARATION, 'diplomacy={' + DECLARATION + '}']:
            with self.subTest(enclosing=enclosing):
                service = self.service(FIXTURE.replace(WAR, '') + '\n' + enclosing)
                war_data = self.call(service, 'get_wars')
                self.assertTrue(war_data['at_war'])
                war = war_data['wars'][0]
                self.assertEqual('Test war', war['name'])
                self.assertEqual('attackers', war['player_summary']['side'])
                self.assertNotIn('total_casualties_suffered', war['player_summary'])
                world = self.call(service, 'get_world_overview')['active_wars']['items']
                self.assertEqual(['SPR'], world[0]['attackers'])
                self.assertEqual(['ENG'], world[0]['defenders'])
                self.assertTrue(self.call(service, 'get_country_details', fields=['overview'])['overview']['at_war'])
                self.assertEqual('Test war', self.call(service, 'get_campaign_briefing')['war_summary']['war'])

    def test_declared_wars_preserve_separate_conflicts_and_bilateral_losses(self):
        second = 'active_war={ name="Second war" attackers={SPR} defenders={FRA} }'
        service = self.service(FIXTURE + '\n' + DECLARATION + '\n' + second)
        wars = self.call(service, 'get_wars')['wars']
        self.assertEqual(['Test war', 'Second war'], [w['name'] for w in wars])
        self.assertEqual(20, wars[0]['player_summary']['total_casualties_inflicted'])
        self.assertNotIn('total_casualties_inflicted', wars[1]['player_summary'])
        self.assertEqual('FRA', wars[1]['player_summary']['enemies'][0]['tag'])

    def test_world_war_roster_does_not_depend_on_parsing_army_details(self):
        save = FIXTURE.replace(WAR, '').replace('countries={', 'countries={ ENG={units={bad = =}}', 1)
        world = self.call(self.service(save + '\n' + DECLARATION), 'get_world_overview')
        war, = world['active_wars']['items']
        self.assertEqual(('Test war', ['SPR'], ['ENG']), (war['name'], war['attackers'], war['defenders']))

    def test_bilateral_losses_cannot_be_attributed_across_two_declared_wars(self):
        second = 'active_war={ name="Second war" attackers={SPR} defenders={ENG FRA} }'
        wars = self.call(self.service(FIXTURE + '\n' + DECLARATION + '\n' + second), 'get_wars')['wars']
        self.assertEqual(2, len(wars))
        for war in wars:
            self.assertNotIn('total_casualties_inflicted', war['player_summary'])

    def test_subject_factory_totals_require_building_data_for_every_state(self):
        base = 'owner="POR" controller="SPR"'
        for replacement, expected in [
            (base, None),
            (base + ' buildings={}', {'mil': 0, 'civ': 0, 'dock': 0}),
            (base + ' buildings={ arms_factory={ level=0 } industrial_complex={ level=3 } }', {'mil': 0, 'civ': 3, 'dock': 0}),
            (base + ' buildings={ arms_factory={} industrial_complex={ level=3 } }', {'civ': 3, 'dock': 0}),
        ]:
            with self.subTest(replacement=replacement):
                service = self.service(FIXTURE.replace(base, replacement))
                subject = self.call(service, 'get_subjects')['subjects']['items'][0]
                self.assertEqual(expected, subject.get('factories_in_states'))
        save = FIXTURE.replace('states={\n', 'states={\n 3={ owner="POR" buildings={ arms_factory={ level=5 } } }\n', 1)
        subject = self.call(self.service(save), 'get_subjects')['subjects']['items'][0]
        self.assertEqual(2, subject['state_count'])
        self.assertNotIn('factories_in_states', subject)
