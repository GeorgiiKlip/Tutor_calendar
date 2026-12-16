import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ege_import as importer
import ege_answers
import ege11
import ege47
import ege_topics


class ImportTest(unittest.TestCase):
    def test_fano_split_even_when_enough_free_branches(self):
        answer, steps = ege47.fano(27273, 'A 11110 B 10101 C 1110')
        self.assertEqual(answer, '10')
        self.assertIn('2 + 2 + 3 + 3', steps)
        self.assertEqual(ege47.fano(20950, '11 0110 100 0011 101 0101 0010 0100 000')[0], '0111')

    def test_media_rounding_and_units(self):
        self.assertEqual(ege47.media(31114)[0], '13993')
        self.assertEqual(ege47.media(31372)[0], '120')
        self.assertEqual(ege47.media(20185)[0], '68')
        self.assertEqual(ege47.media(22129)[0], '4194305')
        self.assertIsNone(ege47.media(-1))

    def test_analysis_requires_complete_current_selection(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(importer.bank, 'ROOT', Path(temp)):
            root = Path(temp)
            keys = ['KEGE-101', 'KEGE-102']
            (root/'last-import.json').write_text(json.dumps(keys))
            db = importer.bank.connect()
            try:
                for key in keys:
                    (root/key).mkdir()
                    (root/key/'card.png').write_bytes(b'card')
                    db.execute("INSERT INTO tasks(id,exam_number,condition,original_html,card_path,attachments) "
                               "VALUES(?,11,'text','text','card.png','[]')", (key,))
                with patch.object(ege_topics, 'ask', return_value={keys[0]:'Объём памяти'}):
                    with self.assertRaises(ValueError):
                        ege_topics.classify(db,root)
                self.assertFalse((root/'progress-topics.json').exists())
                topics = dict.fromkeys(keys,'Объём памяти')
                with patch.object(ege_topics, 'ask', return_value=topics):
                    ege_topics.classify(db,root)
                self.assertEqual(ege_topics.plan(db,root)[1],topics)
                (root/keys[1]/'card.png').write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    ege_topics.plan(db,root)
            finally:
                db.close()

    def test_latest_answers(self):
        condition = ('Идентификатор из 257 символов содержит цифры семнадцатеричной '
                     'системы и 4080 специальных символов. Сколько Мбайт для 8 388 608 кодов?')
        self.assertEqual(ege11.solve(condition)[0], '3344')
        with tempfile.TemporaryDirectory() as temp, patch.object(importer.bank, 'ROOT', Path(temp)):
            root = Path(temp)
            (root / 'selection.json').write_text('["KEGE-1"]')
            (root / 'last-import.json').write_text('["KEGE-29343"]')
            folder = root / 'KEGE-29343'
            folder.mkdir()
            db = importer.bank.connect()
            try:
                db.execute("INSERT INTO tasks(id,exam_number,condition,answer,content_hash,attachments) "
                           "VALUES('KEGE-29343',11,?,'3344','abc','[]')", (condition,))
                self.assertEqual(ege_answers.process(db, root, '--check'), 1)
                self.assertEqual(ege_answers.process(db, root, '--solve'), 0)
                self.assertEqual(ege_answers.process(db, root, '--check'), 0)
                path = folder / 'progress-solution.txt'
                path.write_text(path.read_text('utf8').replace('3344', '9999'), 'utf8')
                self.assertEqual(ege_answers.process(db, root, '--check'), 1)
                self.assertEqual((root / 'selection.json').read_text(), '["KEGE-1"]')
            finally:
                db.close()

    def test_selection(self):
        self.assertEqual(importer.parse_list('1, 3 19–21, 21'), [1, 3, 19, 20, 21])
        self.assertEqual(importer.parse_list('1-27'), list(importer.ALL))
        self.assertEqual(importer.parse_list('https://kompege.ru/task?id=123, 123 KEGE-456', True),
                         [123, 456])
        for bad in ['0', '28', '', '9-2', '1; 2-99']:
            with self.assertRaises(ValueError):
                importer.parse_list(bad)

    def test_math(self):
        markup = importer.MATH.sub(importer.formula, r'\(x^2 \leq 3\)')
        self.assertIn('<msup>', markup)
        self.assertNotIn(r'\leq', markup)

    def test_import(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(importer.bank, 'ROOT', Path(temp)):
            root = Path(temp)
            (root / 'selection.json').write_text('["pilot"]')
            t = dict(number=19, taskId=111, text='<p>Game</p>', key='5', createdAt='2026',
                     subTask=[dict(number=n, text=f'<p>Part {n}</p>', key=str(n)) for n in (20, 21)])
            doc = dict(number=10, taskId=222, text='Text', key='0', createdAt='2026',
                       files=[dict(name='a.docx', url='/files/a'),dict(name='b.pdf',url='/files/b')])

            def render(page, markup, path, number, ordinal):
                path.write_bytes(b'png')
                return markup

            def fetch(url):
                return {'19':json.dumps([t]), '10':json.dumps([doc]), 'a':b'PK1', 'b':b'%PDF'}[url.split('/')[-1]]

            with patch.object(importer, 'sync_playwright'), patch.object(importer.bank, 'render', render), \
                    patch.object(importer, 'download', fetch):
                self.assertEqual(importer.collect([10, 20, 21], limit=0), 0)
                self.assertEqual(importer.collect([19, 20, 21]), 0)
            db = importer.bank.connect()
            try:
                self.assertEqual(db.execute('SELECT count(*) FROM tasks').fetchone()[0], 4)
                row = db.execute('SELECT * FROM tasks WHERE exam_number=21').fetchone()
                self.assertEqual(row['answer'], '21')
                self.assertIn('Game', row['condition'])
                self.assertIn('Part 21', row['condition'])
                self.assertNotIn('Part 20', row['condition'])
                self.assertEqual((root / 'KEGE-222/KEGE-222_2_b.pdf').read_bytes(), b'%PDF')
                self.assertEqual((root / 'selection.json').read_text(), '["pilot"]')
            finally:
                db.close()


if __name__ == '__main__':
    unittest.main()
