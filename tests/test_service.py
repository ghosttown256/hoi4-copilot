import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from hoi4_copilot.catalog import CORE, TOOLS
from hoi4_copilot.cli import text_save_settings
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import HISTORY_SCAN_LIMIT, Service


FIXTURE = Path(__file__).parent / 'fixtures' / 'campaign.hoi4'


class ServiceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.saves = self.root / 'save games'
        self.saves.mkdir()
        self.game = self.root / 'game'
        self.service = Service(Config(self.root, (self.saves,), game_dir=self.game))
        self.fixture = FIXTURE.read_text(encoding='utf-8')

    def save(self, name, sequence, campaign='selected', content=None):
        path = self.saves / (name + '.hoi4')
        text = self.fixture.replace('synthetic-campaign', campaign) if content is None else content
        path.write_text(text, encoding='utf-8')
        timestamp = 1700000000 + sequence
        os.utime(path, (timestamp, timestamp))
        return path

    def history(self, anchor, limit):
        result = self.service.invoke('hoi4_get_campaign_history', {'save_name': anchor, 'limit': limit})
        self.assertTrue(result['success'], result)
        return result['data']

    def test_select_text_save_explicitly_when_newest_is_binary(self):
        readable = self.save('Earlier campaign', 1)
        self.save('Latest ironman', 2, content='HOI4bin')
        newest = self.service.invoke('hoi4_get_campaign_briefing')
        self.assertEqual(newest['error']['code'], 'BINARY_SAVE')
        for name in (readable.name, str(readable.resolve())):
            with self.subTest(name=name):
                result = self.service.invoke('hoi4_get_campaign_briefing', {'save_name': name})
                self.assertTrue(result['success'], result)
                self.assertEqual(result['save']['filename'], readable.name)
                self.assertEqual(result['data']['tag'], 'SPR')
        outside = self.root / 'not-listed.hoi4'
        outside.write_text(self.fixture, encoding='utf-8')
        result = self.service.invoke('hoi4_get_campaign_briefing', {'save_name': str(outside.resolve())})
        self.assertEqual(result['error']['code'], 'INVALID_SAVE')

    def test_history_counts_matches_after_filter_and_reports_bad_saves(self):
        self.save('early', 0)
        self.save('anchor', 1)
        for i in range(5):
            self.save(f'other-{i}', 2+i, campaign='other')
        self.save('binary', 8, content='HOI4bin')
        result = self.history('anchor.hoi4', 2)
        matched = [row['save']['filename'] for row in result['items'] if 'metrics' in row]
        self.assertEqual(matched, ['anchor.hoi4', 'early.hoi4'])
        self.assertEqual(result['matched'], 2)
        self.assertFalse(result['scan_limited'])
        self.assertTrue(any(row.get('error', {}).get('code') == 'BINARY_SAVE' for row in result['items']))

    def test_history_includes_selected_save_outside_scan_window_and_discloses_bound(self):
        self.save('old', 0)
        self.save('selected', 1)
        for i in range(HISTORY_SCAN_LIMIT + 1):
            self.save(f'unrelated-{i}', 2+i, campaign='other')
        result = self.history('selected.hoi4', 2)
        matched = [row['save']['filename'] for row in result['items'] if 'metrics' in row]
        self.assertEqual(matched, ['selected.hoi4'])
        self.assertEqual(result['scanned'], HISTORY_SCAN_LIMIT)
        self.assertTrue(result['scan_limited'])
        self.assertIn('scan limit', result['note'])

    def test_history_skips_unidentified_campaigns(self):
        no_id = '\n'.join(line for line in self.fixture.splitlines() if not line.startswith('game_unique_id'))
        self.save('first', 0, content=no_id)
        self.save('second', 1, content=no_id)
        result = self.history('second.hoi4', 2)
        self.assertEqual(result['matched'], 1)
        self.assertEqual(result['items'][1]['skipped'], 'campaign identity unavailable')

    def test_history_limit_of_one_always_returns_selected(self):
        self.save('first', 0)
        self.save('newer', 1)
        result = self.history('first.hoi4', 1)
        self.assertEqual([row['save']['filename'] for row in result['items']], ['first.hoi4'])
        self.assertEqual(result['scanned'], 1)

    def test_tool_selection_defaults_core_and_mixed_list(self):
        names = tuple(tool.name for tool in TOOLS)
        for selection in ('', ' ', 'all'):
            self.assertEqual(Presenter(self.service, tools=selection).enabled, names)
        self.assertEqual(Presenter(self.service, tools='core').enabled, CORE)
        presenter = Presenter(self.service, tools='hoi4_get_wars,croe')
        self.assertEqual(presenter.enabled, ('hoi4_get_wars',))
        self.assertEqual(presenter.unknown_tools, ('croe',))

    def test_invalid_only_tool_selection_fails_with_actionable_configuration_error(self):
        for selection in ('croe', ', ,', 'invalid,wrong'):
            with self.subTest(selection=selection), self.assertRaises(CopilotError) as error:
                Presenter(self.service, tools=selection)
            self.assertEqual(error.exception.code, 'INVALID_TOOL_SELECTION')
            self.assertIn('core', error.exception.help)
            self.assertIn('HOI4_TOOLS', error.exception.help)

    def test_status_and_preview_agree_on_settings(self):
        path = self.root / 'settings.txt'
        cases = [('save_as_binary="no"', 'no', False), ('save_as_binary=no', 'no', False),
                 ('SAVE_AS_BINARY = "YES"', 'yes', True), ('# save_as_binary=no', 'not explicitly set', True),
                 ('label="say \\"save_as_binary=no\\"" save_as_binary=yes', 'yes', True)]
        for text, value, would_change in cases:
            with self.subTest(text=text):
                path.write_bytes(text.encode())
                self.assertEqual(self.service.status()['save_as_binary'], value)
                self.assertEqual(text_save_settings(path)['would_change'], would_change)
                self.assertEqual(path.read_bytes(), text.encode())

    def test_quoted_setting_apply_preserves_surrounding_text_and_backup(self):
        path = self.root / 'settings.txt'
        original = b'\xef\xbb\xbf# save_as_binary=no\r\nsave_as_binary = "YES" # comment\r\n'
        path.write_bytes(original)
        self.assertEqual(self.service.status()['save_as_binary'], 'yes')
        result = text_save_settings(path, apply=True)
        self.assertEqual(Path(result['backup']).read_bytes(), original)
        self.assertEqual(path.read_bytes(), original.replace(b'"YES"', b'"no"'))
        self.assertEqual(self.service.status()['save_as_binary'], 'no')

    def test_ambiguous_settings_are_reported_and_left_untouched(self):
        path = self.root / 'settings.txt'
        for text in ('save_as_binary=no\nsave_as_binary=yes', 'save_as_binary="no', 'save_as_binary=yesish'):
            with self.subTest(text=text):
                path.write_bytes(text.encode())
                self.assertEqual(self.service.status()['save_as_binary'], 'ambiguous')
                with self.assertRaises(CopilotError) as error:
                    text_save_settings(path, apply=True)
                self.assertEqual(error.exception.code, 'AMBIGUOUS_SETTINGS')
                self.assertEqual(path.read_bytes(), text.encode())
                self.assertEqual(list(self.root.glob('settings.txt.copilot-backup-*')), [])

    def test_game_lookup_only_reports_relative_source_paths(self):
        self.save('player', 1)
        script = self.game / 'common' / 'national_focus' / 'demo.txt'
        script.parent.mkdir(parents=True)
        script.write_text('focus_tree = { id = demo focus = { id = test_focus } }', encoding='utf-8')
        wire, _, is_error = Presenter(self.service, tools='all').call(
            'hoi4_lookup_game_data', {'kind': 'focus', 'query': 'test_focus'})
        self.assertFalse(is_error, wire)
        self.assertEqual(wire['data']['items'][0]['key'], 'test_focus')
        self.assertNotIn('game_dir', wire['data'])
        row = wire['data']['items'][0]
        self.assertEqual(Path(row['file']), script.relative_to(self.game))
        self.assertNotIn(json.dumps(str(self.game))[1:-1], json.dumps(wire))
        debug = self.service.invoke('hoi4_lookup_game_data', {'kind': 'focus', 'query': 'test_focus', 'debug': True})
        self.assertEqual(debug['data']['game_dir'], str(self.game))
        self.assertEqual(self.service.status()['game_dir'], str(self.game))

    def test_cli_preserves_unicode_save_names_on_legacy_and_utf8_streams(self):
        name = '東京'
        self.save(name, 0)
        base_env = dict(os.environ, HOI4_DATA_DIR=str(self.root), HOI4_SAVE_DIRS=str(self.saves),
                        HOI4_GAME_DIR=str(self.game))
        for encoding in ('cp1252', 'utf-8'):
            with self.subTest(encoding=encoding):
                result = subprocess.run(
                    [sys.executable, '-m', 'hoi4_copilot.cli', 'call', 'hoi4_list_saves'],
                    env=dict(base_env, PYTHONIOENCODING=encoding), capture_output=True, check=True,
                )
                response = json.loads(result.stdout.decode(encoding))
                self.assertEqual(response['data']['items'][0]['filename'], name + '.hoi4')
                if encoding == 'utf-8':
                    self.assertIn(name.encode('utf-8'), result.stdout)
                else:
                    self.assertTrue(result.stdout.isascii())

    def test_multiple_save_roots_use_native_path_separator(self):
        cloud = self.root / 'cloud save games'
        cloud.mkdir()
        fixture = cloud / 'campaign.hoi4'
        fixture.write_text(self.fixture, encoding='utf-8')
        env = dict(HOI4_DATA_DIR=str(self.root), HOI4_GAME_DIR=str(self.game),
                   HOI4_SAVE_DIRS=os.pathsep.join(map(str, (self.saves, cloud))))
        with patch.dict(os.environ, env):
            config = Config.from_env()
        self.assertEqual(config.save_dirs, (self.saves.resolve(), cloud.resolve()))
        service = Service(config)
        self.assertEqual(service.intel('1:campaign.hoi4').snapshot.path, fixture.resolve())


if __name__ == '__main__':
    unittest.main()
