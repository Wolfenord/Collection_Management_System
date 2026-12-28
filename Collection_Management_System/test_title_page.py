"""Tests for finding title, author, publisher … on a photographed title page.

The pages are real ones, as the text recognition read them – with its errors.
"""

import json
import time
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from . import lookup_providers
from .models import Collection, CollectionShare, FieldDefinition, FieldType
from .test_usability import UsabilityTestCase
from .title_page import analyse, compare, fields_for


def page(*lines):
    """Lines of ``(text, height)`` or ``(text, height, confidence)``."""
    return [{'text': line[0], 'height': line[1], 'confidence': (*line, 90)[2]} for line in lines]


THAER = page(
    ('Einleitung', 46), ('zur Kenntniß', 29), ('der', 27), ('engliſchen Landwirthſchaft', 97), ('und', 27),
    ('ihrer neueren', 22), ('practiſchen und theoretiſchen', 37), ('Fortſchritte', 49), ('in Rückſicht', 31),
    ('auf', 32), ('Vervollkommnung', 36), ('teutſcher Landwirthſchaft', 63), ('für', 30),
    ('denkende Landwirthe und Cameraliſten', 33), ('von', 19), ('Albrecht Thaer \\', 39), ('—', 42, 45),
    ('Erſter Band.', 29), ('Dritte verbeſſerte und vermehrte Auflage.', 25), ('Hannover, 1806.', 22),
    ('Bey den Gebrüdern Hahn.', 25))
DUHM = page(
    ('Handkommentar', 37), ('zum', 13), ('ALTEN TESTAMENT', 58), ('In Verbindung mit anderen Fachgelehrten', 21),
    ('herausgegeben von', 22), ('D.W.Nowack,', 23), ('© Prof.d. Theolin Stramsburgi. Ela.', 16, 63),
    ('DasBuchJesaia', 43), ('übersetzt und erklärt', 19), ('D. Bernh. Duhm,', 28), ('Zweite verbesserte Auflage.', 19),
    ('Göttingen', 27), ('Vandenhoeck und Ruprecht', 21), ('1902.', 24))
LANGEN = page(
    ('GESCHICHTE', 41), ('DER', 21), ('RÖMISCHEN KIRCHE', 56), ('BIS ZUM PONTIFIKATE LEO’S I.', 27),
    ('QUELLENMÄSSIG DARGESTELLT', 19), ('vox', 13), ('DR, JOSEPH LANGEN', 26),
    ('PROFESSOR AN DER UNIVERSITÄT ZU BONN,', 12), ('BONN', 25), ('VERLAG VON MAX COHEN & SOHN (FR. COHEN)', 20),
    ('1881.', 18))
GOETHE = page(
    ('Goethes Gedichte', 60), ('Auswahl in zeitlicher Folge', 33), ('herausgegeben von', 23),
    ('Eduard von der Hellen', 25), ("J. G. Cotta'ſche Buchhandlung Nachfolger", 24), ('Stuttgart und Berlin', 18))
MIETHE = page(
    ('DIE', 126), ('TECHNIK', 160), ('IM ZWANZIGSTEN', 81), ('JAHRHUNDERT', 81),
    ('UNTER MITWIRKUNG HERVORRAGENDER VERTRETER DER', 18), ('TECHNISCHEN WISSENSCHAFTEN HERAUSGEGEBEN VON', 17),
    ('GEH. REG.-RAT DR. A. MIETHE', 34), ('VIERTER BAND', 17), ('DAS VERKEHRSWESEN » DIE GROSZFABRIKATION', 26),
    ('BRAUNSCHWEIG 1912. VERLAG VON GEORGE WESTERMANN', 22), ('* M', 9, 43))
HUXLEY = page(
    ('22.', 198, 56), ('ALDOUS HUXLEY', 35), ('WELT-WOHIN?', 60), ('EIN ROMAN', 31), ('DER ZUKUNFT', 31),
    ('ÜBERTRAGEN VON HERBERTH E. HERLITSCHKA', 17), ('IM INSEL-VERLAG ZU LEIPZIG', 28))


class AnalyseTests(SimpleTestCase):
    maxDiff = None

    def check(self, lines, **expected):
        found = {key: fact['value'] for key, fact in analyse(lines, latest_year=2027).items()}
        self.assertEqual({key: found.get(key) for key in expected}, expected)

    def test_old_print(self):
        self.check(THAER, authors='Albrecht Thaer', publisher='Gebrüdern Hahn', place='Hannover', year='1806',
                   volume='Erster Band', edition='Dritte verbesserte und vermehrte Auflage', editor=None)
        self.assertTrue(analyse(THAER)['title']['value'].startswith(
            'Einleitung zur Kenntniß der englischen Landwirthschaft'))

    def test_series_with_editor_and_author(self):
        self.check(DUHM, title='Das Buch Jesaia', authors='Bernh. Duhm', editor='D. W. Nowack',
                   publisher='Vandenhoeck und Ruprecht', place='Göttingen', year='1902')

    def test_capitals_and_misread_von(self):
        self.check(LANGEN, title='Geschichte der römischen Kirche', authors='Joseph Langen',
                   publisher='Max Cohen & Sohn', place='Bonn', year='1881')

    def test_editor_without_author(self):
        self.check(GOETHE, title='Goethes Gedichte', editor='Eduard von der Hellen', authors=None,
                   place='Stuttgart und Berlin', publisher="J. G. Cotta'sche Buchhandlung Nachfolger", year=None)

    def test_place_year_and_publisher_in_one_line(self):
        self.check(MIETHE, title='Die Technik im zwanzigsten Jahrhundert', editor='A. Miethe',
                   place='Braunschweig', year='1912', publisher='George Westermann', volume='Vierter Band')

    def test_author_above_the_title_and_translator(self):
        self.check(HUXLEY, title='Welt-Wohin?', authors='Aldous Huxley', editor=None, publisher='Insel-Verlag',
                   place='Leipzig')

    def test_year_forms(self):
        for text, year in (('1 8 2 6', '1826'), ('MDCCCXXVI.', '1826'), ('I806.', '1806'), ('MCMXXIII', '1923')):
            self.check(page(('Faust', 60), ('von', 15), ('Johann Wolfgang Goethe', 30), ('Leipzig', 20), (text, 20)),
                       year=year)
        # The period a book is about is not its year.
        self.check(page(('Geschichte', 60), ('1574 — 1623', 20), ('Pest', 20), ('Verlag von Hartleben', 20)), year=None)

    def test_nothing_useful(self):
        for lines in ([], [{}], ['x'], [{'text': None}], page(('|| :', 20)), [{'text': 'Faust', 'height': 'x'}]):
            self.assertNotIn('authors', analyse(lines))

    def test_long_input_is_quick(self):
        start = time.monotonic()
        for text in ('Dr. ' * 200, 'a' * 900, 'von ' * 200, 'verlag und ' * 80, 'd.d.d. ' * 100, '1 8 ' * 200):
            analyse(page(*[(text, 20)] * 80))
        self.assertLess(time.monotonic() - start, 10)


def record(title, author, year, **more):
    return {'title': title, 'authors': author, 'year': str(year), **more}


class CompareTests(SimpleTestCase):
    def run_on(self, lines, records):
        text = ' '.join(line['text'] for line in lines)
        return compare(analyse(lines), text, records, [])

    def test_misread_letters_and_full_name_are_corrected(self):
        lines = page(('Handbuch', 40), ('der', 20), ('Raturgeſchichte', 90), ('von', 15), ('Joh. Fried. Blumenbach.', 30),
                     ('Neunte Ausgabe.', 20), ('Göttingen, 1814.', 20), ('Bei Heinrich Dieterich.', 20))
        facts = self.run_on(lines, [
            record('Handbuch der Naturgeschichte', 'Johann Friedrich Blumenbach', 1779),
            record('Handbuch der Naturgeschichte', 'Johann Friedrich Blumenbach', 1814, language='Deutsch', isbn='1'),
            record('Beyträge zur Naturgeschichte', 'Johann Friedrich Blumenbach', 1770),
            record('Handbuch der Naturgeschichte', 'Gotthilf Heinrich Schubert', 1750)])
        self.assertEqual(facts['title']['value'], 'Handbuch der Naturgeschichte')
        self.assertEqual(facts['title']['read'], 'Handbuch der Raturgeschichte')
        self.assertEqual(facts['authors']['value'], 'Johann Friedrich Blumenbach')
        self.assertEqual(facts['year'], {**facts['year'], 'value': '1814', 'source': 'page'})
        self.assertEqual(facts['first_year']['value'], '1779')
        self.assertEqual(facts['language']['value'], 'Deutsch')
        self.assertNotIn('isbn', facts)      # a reprint's, the book is of 1814

    def test_wrong_years_give_no_first_year(self):
        author = 'Joseph Langen'
        title = 'Geschichte der römischen Kirche'
        born = self.run_on(LANGEN, [record(title, author, 1801, author_born='1837'), record(title, author, 1881)])
        self.assertEqual(born['first_year']['value'], '1881')
        self.assertNotIn('first_year', self.run_on(LANGEN, [record(title, author, 1893)]))   # only a later one
        # A second edition cannot be the first one, even if no other is known.
        self.assertNotIn('first_year', self.run_on(DUHM, [record('Das Buch Jesaia', 'Bernhard Duhm', 1902)]))

    def test_author_who_is_only_named_in_the_title(self):
        facts = self.run_on(GOETHE, [record('Goethes Gedichte', 'Johann Wolfgang von Goethe', 1902)])
        self.assertEqual(facts['authors']['value'], 'Johann Wolfgang von Goethe')
        self.assertNotIn('first_year', facts)

    def test_other_books_change_nothing(self):
        facts = self.run_on(LANGEN, [record('Kochbuch', 'Joseph Langen', 1850), record('Geschichte der römischen Kirche', 'X. Y.', 1850)])
        self.assertEqual({fact['source'] for fact in facts.values()}, {'page'})


class TitlePageViewTests(UsabilityTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('item_title_page', args=[self.books.pk])
        self.fields_url = reverse('title_page_fields', args=[self.books.pk])

    def post(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_rules_only_ask_no_database(self):
        with mock.patch.object(lookup_providers, 'records_for_title_page') as search:
            answer = self.post(self.url, {'lines': DUHM}).json()
        search.assert_not_called()
        found = {s['attribute']: s for s in answer['suggestions']}
        self.assertEqual((found['title']['value'], found['title']['field']), ('Das Buch Jesaia', 'titel'))
        self.assertEqual((found['editor']['value'], found['editor']['field']), ('D. W. Nowack', ''))
        self.assertEqual(found['year']['lines'], [13])

    def test_catalogue(self):
        records = [record('Das Buch Jesaia', 'Bernhard Duhm', 1892), record('Das Buch Jesaia', 'Bernhard Duhm', 1902)]
        with mock.patch.object(lookup_providers, 'records_for_title_page', return_value=(records, [])) as search:
            answer = self.post(self.url, {'lines': DUHM, 'catalogue': True}).json()
        self.assertEqual(search.call_args.args[1:], ('Das Buch Jesaia', ['Jesaia', 'Buch'], 'Bernh. Duhm', 'Duhm', '1902'))
        found = {s['attribute']: s for s in answer['suggestions']}
        self.assertEqual((found['authors']['value'], found['authors']['read']), ('Bernhard Duhm', 'Bernh. Duhm'))
        self.assertEqual(found['first_year']['value'], '1892')

    def test_bad_requests_and_permissions(self):
        for body in ('', '[]', '{"lines": 3}', '{"lines": null}', '{}'):
            self.assertEqual(self.client.post(self.url, body, content_type='application/json').status_code, 400)
            self.assertEqual(self.client.post(self.fields_url, body, content_type='application/json').status_code, 400)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        foreign = self.make_collection(self.other, 'Fremd')
        for name in ('item_title_page', 'title_page_fields'):
            url = reverse(name, args=[foreign.pk])
            self.assertIn(self.post(url, {'lines': [], 'attributes': ['editor']}).status_code, (403, 404))
        CollectionShare.objects.create(collection=foreign, user=self.user, permission='view')
        self.assertEqual(self.post(reverse('title_page_fields', args=[foreign.pk]), {'attributes': ['editor']}).status_code, 403)
        self.assertNotIn('herausgeber', foreign.fields.values_list('key', flat=True))

    def test_create_fields_next_to_related_ones(self):
        before = list(self.books.fields.values_list('key', flat=True))
        data = {'attributes': ['editor', 'place', 'first_year', 'title', 'nonsense']}
        answer = self.post(self.fields_url, data).json()
        self.assertEqual(answer['fields'], {'editor': 'herausgeber', 'place': 'erscheinungsort',
                                            'first_year': 'ersterscheinungsjahr'})
        keys = list(self.books.fields.values_list('key', flat=True))
        self.assertEqual([k for k in keys if k in before], before)
        self.assertEqual(keys[keys.index('autor') + 1], 'herausgeber')
        self.assertEqual(self.books.fields.get(key='ersterscheinungsjahr').field_type, FieldType.YEAR)
        self.assertEqual(self.post(self.fields_url, data).json(), answer)     # not twice
        self.assertEqual(self.books.fields.count(), len(keys))

    def test_unmapped_fields_are_found_by_label_but_never_the_shelf(self):
        collection = Collection.objects.create(owner=self.user, name='Alt')
        for key, label in (('ort', 'Erscheinungsort'), ('hg', 'Herausgeber(in)'), ('vo', 'Verlagsort'), ('n', 'Name / Bezeichnung')):
            FieldDefinition.objects.create(collection=collection, key=key, label=label, field_type=FieldType.TEXT)
        self.assertEqual({a: fd.key for a, fd in fields_for(collection.fields.all()).items()},
                         {'editor': 'hg', 'place': 'vo', 'title': 'n'})


class OldestEditionsTests(SimpleTestCase):
    def test_query_and_record(self):
        payload = '''<r xmlns="http://www.loc.gov/MARC21/slim"><record>
          <datafield tag="100"><subfield code="a">Duhm, Bernhard</subfield><subfield code="d">1847-1928</subfield></datafield>
          <datafield tag="245"><subfield code="a">Das Buch Jesaia</subfield></datafield>
          <datafield tag="250"><subfield code="a">2. Aufl.</subfield></datafield>
          <datafield tag="264"><subfield code="a">Göttingen [etc.]</subfield><subfield code="b">V&amp;R</subfield><subfield code="c">1902</subfield></datafield>
          <datafield tag="700"><subfield code="a">Nowack, Wilhelm</subfield><subfield code="4">edt</subfield></datafield>
        </record></r>'''
        with mock.patch.object(lookup_providers, '_http_get_text', return_value=payload) as get:
            found = lookup_providers.oldest_editions(['Jesaia', 'Buch'], 'Duhm', '1902')
        self.assertEqual(found, [{'title': 'Das Buch Jesaia', 'authors': 'Bernhard Duhm', 'editor': 'Wilhelm Nowack',
                                  'publisher': 'V&R', 'place': 'Göttingen', 'edition': '2. Aufl.', 'year': '1902',
                                  'published': '1902', 'author_born': '1847'}])
        url = get.call_args.args[0]
        self.assertIn('alma.title%3DJesaia+and+alma.title%3DBuch+and+alma.creator%3DDuhm+and+alma.main_pub_date%3D1902', url)
        self.assertIn('sortBy', url)
