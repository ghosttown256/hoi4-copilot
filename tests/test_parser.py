"""Small save fragments that exercise the documented Clausewitz reader behavior."""
import unittest

from hoi4_copilot.clausewitz import parse
from hoi4_copilot.errors import CopilotError


class ParserTests(unittest.TestCase):
    def test_direct_and_nested_spans_preserve_order_and_duplicates(self):
        text = '\ufeffHOI4txt\ncountry={ score=1 inner={ score=99 } score=2 }'
        country = parse(text).block('country')
        self.assertIs(country.text, text)
        self.assertEqual(country.values('score'), [1, 2])
        inner = country.block('inner')
        self.assertIs(inner.text, text)
        self.assertEqual(inner.raw(), ' score=99 ')
        self.assertEqual(inner.get('score'), 99)

    def test_scalar_and_shared_focus_completions_keep_their_shapes(self):
        focus = parse('focus={completed=solo completed={ "SPR" shared_focus } completed=again}').block('focus')
        solo, shared, again = focus.values('completed')
        self.assertEqual((solo, again), ('solo', 'again'))
        self.assertEqual(shared.bare(), ['SPR', 'shared_focus'])

    def test_crlf_indentation_and_empty_enum_do_not_consume_the_next_key(self):
        block = parse('deployment={\r\n\trole=\r\n   closed=no\r\n training=\r\n 0.5\r\n}').block('deployment')
        self.assertEqual(block.values('role'), [None])
        self.assertEqual(block.get('closed'), 'no')
        self.assertEqual(block.get('training'), 0.5)

    def test_escaped_quotes_and_comment_braces_do_not_change_block_structure(self):
        text = (r'unit={name="Escaped \"Class\" {A} # marker" path="a\\b\q"'
                '\r\n# } fake=1 {\r\n id=17 } other=ok')
        root = parse(text)
        unit = root.block('unit')
        self.assertEqual(unit.get('name'), 'Escaped "Class" {A} # marker')
        self.assertEqual(unit.get('path'), r'a\b\q')
        self.assertEqual(unit.get('id'), 17)
        self.assertEqual(root.get('other'), 'ok')

    def test_finite_scientific_values_and_numeric_key_identity(self):
        root = parse('01=1E+3 1=-.75e-2 quoted="3e2" threshold>=+2.5e1')
        self.assertEqual(root.get('01'), 1000)
        self.assertAlmostEqual(root.get('1'), -0.0075)
        self.assertEqual(root.get('quoted'), '3e2')
        comparison = root.entries()[-1]
        self.assertEqual((comparison.key, comparison.operator, comparison.value), ('threshold', '>=', 25.0))

    def test_malformed_input_yields_actionable_errors(self):
        for text, code in [('outer={inner={x=2}', 'SAVE_INCOMPLETE'),
                           ('outer={message="unfinished}', 'SAVE_INCOMPLETE'),
                           ('date=some_date }', 'SAVE_SYNTAX'),
                           ('amount=2e999', 'SAVE_NUMBER')]:
            with self.subTest(text=text), self.assertRaises(CopilotError) as error:
                parse(text)
            self.assertEqual(error.exception.code, code)
            self.assertTrue(error.exception.help)


if __name__ == '__main__':
    unittest.main()
