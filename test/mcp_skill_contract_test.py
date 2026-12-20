"""Contract between the live MCP catalogue and the instructions delivered to agents.

One canonical section per tool. The heading is its signature, a fenced JSON
object is the example call, with instructions above and a check below it.
Mentions in free text, descriptions and user-installed skills do not count.
"""
import json
import re
import unittest


HEADER = re.compile(r'^### `([a-zA-Z0-9_.-]+)\(([^()\n]*)\)`[ \t]*$', re.M)
EXAMPLE = re.compile(r'^```json\n(.+?)\n```[ \t]*$', re.M | re.S)


def check_example(test, value, schema, path):
    """Validate the schema subset emitted by Fugavia. bool is not a JSON number."""
    kind = schema['type']
    types = {'string': (str,), 'number': (float, int), 'integer': (int,),
             'boolean': (bool,), 'object': (dict,), 'array': (list,)}
    test.assertIn(type(value), types[kind], path)
    if 'enum' in schema:
        test.assertIn(value, schema['enum'], path)
    if kind == 'object':
        fields = schema['properties']
        test.assertFalse(set(schema['required']) - value.keys(), path + ' missing fields')
        test.assertFalse(value.keys() - fields.keys(), path + ' unknown fields')
        for key, item in value.items():
            check_example(test, item, fields[key], path + '.' + key)
    elif kind == 'array':
        test.assertGreaterEqual(len(value), schema.get('minItems', 0), path)
        test.assertLessEqual(len(value), schema.get('maxItems', len(value)), path)
        for i, item in enumerate(value):
            check_example(test, item, schema['items'], f'{path}[{i}]')
    elif kind == 'string':
        test.assertLessEqual(len(value), schema.get('maxLength', len(value)), path)
    elif kind in ('integer', 'number') and 'minimum' in schema:
        test.assertGreaterEqual(value, schema['minimum'], path)


def check_procedures(test, tools, skills):
    specs = {tool['name']: tool['inputSchema'] for tool in tools}
    test.assertEqual(len(tools), len(specs), 'duplicate MCP tool')
    test.assertTrue(specs, 'empty MCP catalogue')
    owners = {}
    for skill, text in skills.items():
        text = text.replace('\r\n', '\n')
        for heading in HEADER.finditer(text):
            name, signature = heading.groups()
            test.assertNotIn(name, owners, f'{skill} duplicates {owners.get(name)}')
            owners[name] = skill
            test.assertIn(name, specs, f'{skill} documents retired tool {name}')
            schema = specs[name]
            expected = {key if key in schema['required'] else key + '?'
                        for key in schema['properties']}
            args = [s.strip() for s in signature.split(',')] if signature else []
            test.assertCountEqual(args, expected, name + ' signature differs from tools/list')
            body = re.split(r'^#{1,3} ', text[heading.end():], maxsplit=1, flags=re.M)[0]
            block = EXAMPLE.search(body)
            test.assertIsNotNone(block, name + ' needs a JSON example')
            test.assertTrue(body[:block.start()].strip(), name + ' needs instructions')
            test.assertTrue(body[block.end():].strip(), name + ' needs a result check')
            try:
                example = json.loads(block.group(1))
            except ValueError as err:
                test.fail(f'{name} example is invalid JSON: {err}')
            check_example(test, example, schema, name)
            if 'version' in schema['properties']:
                test.assertIn('version', example, name + ' needs the current version')
            for field in schema['properties'].values():
                for choice in field.get('enum', []):
                    test.assertRegex(body, r'(?<![A-Za-z0-9_])' + re.escape(choice) +
                                     r'(?![A-Za-z0-9_])', f'{name} missing mode {choice}')
    test.assertFalse(specs.keys() - owners.keys(), 'missing Skills over MCP instructions')
    return owners


class ProcedureValidationTest(unittest.TestCase):
    sample = '### `demo(mode)`\nUse it.\n```json\n{"mode":"once"}\n```\nConfirm the result.'
    tools = [dict(name='demo', inputSchema=dict(type='object', required=['mode'],
                  properties=dict(mode=dict(type='string', enum=['once']))))]

    def test_tool_addition_cannot_be_satisfied_by_a_mention(self):
        new_tool = dict(self.tools[0], name='later')
        with self.assertRaisesRegex(AssertionError, 'later'):
            check_procedures(self, self.tools + [new_tool], {'demo': self.sample + '\nSee later.'})

    def test_missing_or_invalid_procedure_is_rejected(self):
        for old, new in [('mode)', 'mode?)'), ('Use it.', ''), ('Confirm the result.', ''),
                         ('"once"', '"bad"'), ('"mode"', '"other"'), ('json', 'text'),
                         ('"once"', '2'), ('demo(', 'retired(')]:
            with self.subTest(change=old), self.assertRaises(AssertionError):
                check_procedures(self, self.tools, {'demo': self.sample.replace(old, new)})
        with self.assertRaises(AssertionError):
            check_procedures(self, self.tools, {'first': self.sample, 'second': self.sample})
