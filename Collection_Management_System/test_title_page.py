"""Tests for finding title, author, publisher … on a photographed title page.

The pages are real ones, as the text recognition read them – with its errors.
"""

import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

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

    def test_catalogue_of_a_company(self):
        def lines(company, post_box):
            return page(
                ('Nr. 9.', 30), ('Ausgabe 1927.', 30), ('Wichtiges Handbuch', 79), ('zu', 20), ('Kostenanschlägen', 78),
                ('für', 26), ('Gas-, Wasser-, Dampfleitungen,', 41), ('Abwässeranlagen', 42), (company, 115, 51),
                ('Röhrengroßhändlung', 44), ('Erfurt', 83), (post_box, 27, 75),
                ('Telefon: 5404, 3405, 5406, 3409,', 27, 81))
        for company, post_box in (('H. Otto Spangenberg, Gd. m. h. H.', 'Postfach 247'),
                                  ('fl. Otto Spangenberg,<.m.b.H.', 'Donlach 247'),
                                  ('H. Otto Spangenberg G.m.b.H.', 'Dosttach 247')):
            with self.subTest(company=company):
                self.check(lines(company, post_box), publisher='H. Otto Spangenberg, G.m.b.H.', place='Erfurt', year='1927',
                           edition='Ausgabe 1927', volume='Nr. 9', authors=None, subtitle=None,
                           title='Wichtiges Handbuch zu Kostenanschlägen für Gas-, Wasser-, Dampfleitungen, Abwässeranlagen')

    def test_company_above_its_trade(self):
        self.check(page(('Preisbuch', 80), ('für Installateure', 40), ('fl. Otto Spangenberg, em. u. n.', 115, 51), ('Röhrengroßhändlung', 44), ('Erfurt', 83)),
                   publisher='H. Otto Spangenberg', place='Erfurt', title='Preisbuch für Installateure', authors=None)

    def test_year_of_the_imprint_wins_over_that_of_the_edition(self):
        self.check(page(('Ausgabe 1927', 20), ('Adreßbuch der Stadt', 60), ('Erfurt', 25), ('Verlag von Karl Villaret', 20), ('1926', 20)),
                   year='1926', edition='Ausgabe 1927')

    def test_english(self):
        self.check(page(
            ('THE HISTORY', 51), ('OF THE', 20), ('AMERICAN INDIANS', 60), ('BY', 12), ('JAMES ADAIR, Esq.', 26),
            ('SECOND EDITION, REVISED', 18), ('IN TWO VOLUMES', 18), ('LONDON:', 22),
            ('Printed for JOHN MURRAY, Albemarle Street.', 20), ('MDCCLXXV.', 18)),
            title='The History of the American Indians', authors='James Adair', place='London', publisher='John Murray',
            year='1775', edition='Second edition, revised')
        self.check(page(
            ('THE LETTERS OF JOHN KEATS', 50), ('EDITED BY', 12), ('SIDNEY COLVIN', 26), ('MACMILLAN AND CO.', 20),
            ('NEW YORK', 20), ('1891', 18)), editor='Sidney Colvin', authors=None, place='New York', publisher='Macmillan and Co.')

    def test_french(self):
        self.check(page(
            ("RELATION ABRÉGÉE D'UN VOYAGE", 61), ('Par M. DE LA CONDAMINE, de', 24), ("l'Académie des Sciences,", 23),
            ('NOUVELLE EDITION', 25), ('A PARIS,', 27), ('Chez ROLLIN Fils, Libraire, Quai des Auguſtins,', 22),
            ('M DCC XLIV.', 24)),
            title="Relation Abrégée d'un Voyage", authors='De la Condamine', edition='Nouvelle edition', place='Paris',
            publisher='ROLLIN Fils', year='1744')
        self.check(page(
            ('MADAME BOVARY', 60), ('MŒURS DE PROVINCE', 30), ('PAR', 12), ('GUSTAVE FLAUBERT', 30), ('TOME PREMIER', 18),
            ('PARIS', 22), ('MICHEL LÉVY FRÈRES, LIBRAIRES-ÉDITEURS', 20), ('1857', 20)),
            authors='Gustave Flaubert', volume='Tome Premier', place='Paris', publisher='Michel Lévy Frères', year='1857')

    def test_latin(self):
        self.check(page(
            ('SEXTI POMPEI FESTI', 40), ('DE VERBORUM SIGNIFICATU', 50), ('EDIDIT', 12), ('AEMILIUS THEWREWK', 24),
            ('PARS I', 18), ('LIPSIAE', 20), ('SUMPTIBUS ET TYPIS B. G. TEUBNERI', 20), ('MDCCCLXXXIX', 20)),
            title='De Verborum Significatu', authors='Sexti Pompei Festi', editor='Aemilius Thewrewk', volume='Pars I',
            place='Leipzig', publisher='B. G. Teubneri', year='1889')
        self.check(page(
            ('TITI LUCRETI CARI', 50), ('DE RERUM NATURA', 50), ('WITH A TRANSLATION AND NOTES', 14), ('BY', 12),
            ('H. A. J. MUNRO M.A.', 24), ('FELLOW OF TRINITY COLLEGE CAMBRIDGE', 14), ('CAMBRIDGE', 20), ('1864', 20)),
            year='1864', place='Cambridge', authors='Titi Lucreti Cari')
        self.check(page(('ETHICA', 60), ('AUCTORE', 12), ('BENEDICTO DE SPINOZA', 30), ('LUGDUNI BATAVORUM', 22), ('1677', 20)),
                   title='Ethica', authors='Benedicto de Spinoza', place='Leiden')

    def test_russian(self):
        self.check(page(
            ('ИСТОРІЯ', 50), ('РУССКОЙ СЛОВЕСНОСТИ', 60), ('сочиненіе', 12), ('МИХАИЛА МАКСИМОВИЧА', 24), ('ТОМЪ ПЕРВЫЙ', 18),
            ('ИЗДАНІЕ ВТОРОЕ', 18), ('С.-ПЕТЕРБУРГЪ', 20), ('Въ типографіи Э. Праца', 16), ('1839', 18)),
            title='Исторія Русской Словесности', authors='Михаила Максимовича', volume='Томъ Первый', edition='Изданіе второе',
            place='St. Petersburg', publisher='Типографія Э. Праца', year='1839')

    def test_greek(self):
        self.check(page(
            ('ΤΑ ΚΥΠΡΙΑΚΑ', 60), ('ΥΠΟ', 12), ('ΑΘΑΝΑΣΙΟΥ Α. ΣΑΚΕΛΛΑΡΙΟΥ', 26), ('ΤΟΜΟΣ ΔΕΥΤΕΡΟΣ', 18), ('ΕΝ ΑΘΗΝΑΙΣ', 20),
            ('ΤΥΠΟΙΣ Π. Δ. ΣΑΚΕΛΛΑΡΙΟΥ', 18), ('1891', 18)),
            title='Τα Κυπριακα', authors='Αθανασιου Α. Σακελλαριου', volume='Τομος Δευτερος', place='Athen', year='1891')

    def test_hebrew(self):
        self.check(page(
            ('ספר', 30), ('סדר הדורות', 80), ('מאת', 14), ("ר' יחיאל היילפרין", 26), ('חלק ראשון', 20), ('ווארשא', 30),
            ("בדפוס ר' יצחק גאלדמאן", 20), ('שנת תרל"ה לפ"ק', 20)),
            title='ספר סדר הדורות', authors='יחיאל היילפרין', volume='חלק ראשון', place='Warschau',
            publisher="דפוס ר' יצחק גאלדמאן", year='1875')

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

    def test_names_in_another_case_and_script(self):
        greek = page(('ΤΑ ΚΥΠΡΙΑΚΑ', 60), ('ΥΠΟ', 12), ('ΑΘΑΝΑΣΙΟΥ ΣΑΚΕΛΛΑΡΙΟΥ', 26), ('ΕΝ ΑΘΗΝΑΙΣ', 20), ('1891', 18))
        facts = self.run_on(greek, [record('Τα Κυπριακά', 'Αθανάσιος Α. Σακελλάριος', 1890)])
        self.assertEqual(facts['authors']['value'], 'Αθανάσιος Α. Σακελλάριος')
        self.assertEqual(facts['first_year']['value'], '1890')
        # A record that only has the transcription tells the year, but not the title.
        facts = self.run_on(greek, [record('Ta Kypriaka', 'Athanasios A. Sakellarios', 1890)])
        self.assertEqual(facts['title']['source'], 'page')
        self.assertEqual(facts['first_year']['value'], '1890')

        latin = page(('SEXTI POMPEI FESTI', 40), ('DE VERBORUM SIGNIFICATU', 50), ('LIPSIAE', 20), ('1889', 20))
        facts = self.run_on(latin, [record('De verborum significatu', 'Sextus Pompeius Festus', 1889)])
        self.assertEqual(facts['authors']['value'], 'Sextus Pompeius Festus')

    def test_other_books_change_nothing(self):
        facts = self.run_on(LANGEN, [record('Kochbuch', 'Joseph Langen', 1850), record('Geschichte der römischen Kirche', 'X. Y.', 1850)])
        self.assertEqual({fact['source'] for fact in facts.values()}, {'page'})


class OriginalScriptTests(SimpleTestCase):
    RECORD = '''<r xmlns:m="http://www.loc.gov/MARC21/slim"><m:record>
      <m:datafield tag="100"><m:subfield code="6">880-01</m:subfield><m:subfield code="a">Pypin, Aleksandr</m:subfield></m:datafield>
      <m:datafield tag="245"><m:subfield code="6">880-02</m:subfield><m:subfield code="a">Istorija literatury</m:subfield></m:datafield>
      <m:datafield tag="264"><m:subfield code="b">Tip. Stasjuleviča</m:subfield><m:subfield code="c">1879</m:subfield></m:datafield>
      <m:datafield tag="880"><m:subfield code="6">100-01/(N</m:subfield><m:subfield code="a">Пыпин, Александр</m:subfield></m:datafield>
      <m:datafield tag="880"><m:subfield code="6">245-02/(N</m:subfield><m:subfield code="a">История литературы</m:subfield></m:datafield>
      </m:record></r>'''

    def test_catalogue_answers_in_the_script_of_the_question(self):
        with mock.patch.object(lookup_providers, '_http_get_text', return_value=self.RECORD) as get:
            found = lookup_providers.oldest_editions(['Исторія', 'литературъ'], 'Пыпина')[0]
            self.assertEqual((found['title'], found['authors'], found['year']), ('История литературы', 'Александр Пыпин', '1879'))
            asked = parse_qs(urlparse(get.call_args.args[0]).query)['query'][0]
            self.assertIn('alma.title=История and alma.title=литератур and', asked)
            self.assertIn('(alma.creator=Пыпина or alma.creator=Пыпин)', asked)
            found = lookup_providers.oldest_editions(['Istorija'], 'Pypin')[0]
            self.assertEqual((found['title'], found['authors']), ('Istorija literatury', 'Aleksandr Pypin'))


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
