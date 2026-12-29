"""Tests for text read from title pages: spelling variants, similar hits,
the tolerant database search and the places that offer "Text aus Foto"."""

from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from . import lookup_providers
from .lookup_providers import LookupProvider
from .test_usability import UsabilityTestCase
from .text_match import clean_text, modernise, query_variants, rank_similar, similarity

MARC_PAYLOAD = '''<?xml version="1.0" encoding="UTF-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><records><record><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <controlfield tag="008">810101s1801    gw            00| | ger d</controlfield>
  <datafield tag="100"><subfield code="a">Eschenburg, Johann Joachim</subfield></datafield>
  <datafield tag="245"><subfield code="a">&lt;&lt;Das&gt;&gt; Handbuch der klassischen Literatur :</subfield>
    <subfield code="b">enthaltend Archaeologie /</subfield></datafield>
  <datafield tag="264"><subfield code="a">Berlin</subfield><subfield code="b">[Nicolai]</subfield>
    <subfield code="c">1801</subfield></datafield>
  <datafield tag="300"><subfield code="a">XXIV, 574 S.</subfield></datafield>
</record></recordData></record></records></searchRetrieveResponse>'''


class TextMatchTests(SimpleTestCase):
    def test_historic_letters_and_line_breaks(self):
        self.assertEqual(clean_text('Koͤniglich Preußiſche  An⸗\nfange'), 'Königlich Preußische Anfange')
        self.assertEqual(clean_text('Kirchen⸗\nund Weltgeſchichte'), 'Kirchen- und Weltgeschichte')
        self.assertEqual(clean_text('исто-\nрія'), 'исторія')
        self.assertEqual(clean_text(None), '')

    def test_old_spelling_becomes_modern_but_names_stay(self):
        self.assertEqual(modernise('Zweyter Theil der Alterthümer, Cultur und Verzeichniß'),
                         'Zweiter Teil der Altertümer, Kultur und Verzeichnis')
        for word in ('Goethe', 'Theologie', 'Luther', 'Mathematik', 'Bibliothek', 'Thüringen',
                     'Chronik', 'Meyer', 'Cicero', 'Theorie'):
            self.assertEqual(modernise(word), word)

    def test_variants_start_with_the_query_and_survive_a_misread_word(self):
        variants = query_variants('Handbuch der klaſſiſchen Literatut von Johann Joachim Eſchenburg')
        self.assertEqual(variants[0], 'Handbuch der klassischen Literatut von Johann Joachim Eschenburg')
        self.assertIn('klassischen Eschenburg', variants)
        self.assertLessEqual(len(variants), 6)
        self.assertEqual(query_variants('Faust'), ['Faust'])
        self.assertEqual(query_variants('  '), [])

    def test_similarity_ignores_spelling_and_single_letters(self):
        self.assertGreater(similarity('Gelchichte des evangelilchen Miniſteriums',
                                      'Geschichte des evangelischen Ministeriums'), 0.85)
        self.assertEqual(similarity('Göthe', 'Faust', 'Johann Wolfgang von Goethe'), 1)
        self.assertLess(similarity('Geschichte des Krieges', 'Geschichte der Baukunst'), 0.5)
        self.assertLess(similarity('Handbuch der Literatur', 'Handbuch der Kinderkrankheiten'), 0.5)
        self.assertEqual(similarity('', 'Faust'), 0)
        self.assertEqual(similarity('Faust', ''), 0)

    def test_ranking_puts_the_best_match_first(self):
        records = [(1, 'Weltgeschichte für Kinder', ''), (2, 'Kleine Weltgeschichte', 'Pölitz 1834'), (3, 'Momo', '')]
        self.assertEqual(rank_similar('Weltgeſchichte Politz 1834', records)[0], 2)
        self.assertNotIn(3, rank_similar('Weltgeſchichte Politz 1834', records))


class TolerantDatabaseSearchTests(SimpleTestCase):
    def search(self, query, answers):
        """Run the chain against one source that knows ``{query: results}``."""
        asked = []

        def source(text):
            asked.append(text)
            return answers.get(text, [])

        provider = LookupProvider(key='x', label='x', description='', search=source)
        with mock.patch.object(lookup_providers, '_http_timeout', return_value=5):
            return lookup_providers._search_chain([provider], query), asked

    def test_enough_fitting_results_need_no_variants(self):
        hits = [{'title': 'Kleine Weltgeschichte', 'authors': 'Pölitz', 'year': year} for year in (1808, 1825, 1834)]
        found, asked = self.search('Kleine Weltgeschichte Pölitz', {'Kleine Weltgeschichte Pölitz': hits})
        self.assertEqual(asked, ['Kleine Weltgeschichte Pölitz'])
        self.assertEqual(found, hits)  # editions stay separate results

    def test_variants_find_the_book_and_unrelated_results_are_dropped(self):
        book = {'title': 'Handbuch der klassischen Literatur', 'authors': 'Johann Joachim Eschenburg'}
        found, asked = self.search('Handbuch der klaſſiſchen Literatut Eſchenburg', {
            'klassischen Eschenburg': [{'title': 'Kochen für Anfänger'}, book]})
        self.assertGreater(len(asked), 1)
        self.assertEqual(found, [book])

    def test_a_failing_source_does_not_break_the_search(self):
        def broken(text):
            raise ValueError

        good = LookupProvider(key='g', label='g', description='', search=lambda text: [{'title': 'Faust'}])
        bad = LookupProvider(key='b', label='b', description='', search=broken)
        with mock.patch.object(lookup_providers, '_http_timeout', return_value=5):
            self.assertEqual(lookup_providers._search_chain([bad, good], 'Faust'), [{'title': 'Faust'}])

    def test_swisscovery_record(self):
        with mock.patch.object(lookup_providers, '_http_get_text', return_value=MARC_PAYLOAD) as get:
            [book] = lookup_providers.get_provider('swisscovery').search('Handbuch Eschenburg')
        self.assertIn('alma.all_for_ui%3DHandbuch+and+alma.all_for_ui%3DEschenburg', get.call_args.args[0])
        self.assertEqual(book, {
            'title': 'Das Handbuch der klassischen Literatur. enthaltend Archaeologie',
            'authors': 'Johann Joachim Eschenburg', 'publisher': 'Nicolai', 'place': 'Berlin', 'published': '1801',
            'year': '1801', 'pages': 574, 'language': 'Deutsch'})

    def test_swisscovery_failure_is_empty(self):
        for body in (None, 'no xml'):
            with mock.patch.object(lookup_providers, '_http_get_text', return_value=body):
                self.assertEqual(lookup_providers.get_provider('swisscovery').search('Faust'), [])


class SimilarHitsTests(UsabilityTestCase):
    def find(self, query):
        return self.client.get(reverse('global_search'), {'q': query})

    def test_words_from_several_fields_and_old_letters(self):
        faust = self.add_item(titel='Faust', autor='Johann Wolfgang von Goethe')
        self.add_item(titel='Momo', autor='Michael Ende')
        resp = self.find('Göthe Fauſt')
        self.assertEqual(resp.context['item_hits'], [])
        self.assertEqual(resp.context['similar_hits'], [faust])
        self.assertContains(resp, 'Ähnliche Treffer')

    def test_exact_hits_are_not_repeated(self):
        faust = self.add_item(titel='Faust')
        resp = self.find('Fauſt')
        self.assertEqual(resp.context['item_hits'], [faust])
        self.assertEqual(resp.context['similar_hits'], [])

    def test_other_users_items_stay_hidden(self):
        self.add_item(self.make_collection(self.other, 'Fremd'), titel='Faust', autor='Goethe')
        self.assertEqual(self.find('Göthe Faust').context['similar_hits'], [])

    def test_unknown_title_can_be_added_right_away(self):
        resp = self.find('Lethaea geognostica')
        self.assertContains(resp, f'{reverse("quick_add")}?collection={self.books.pk}&code=Lethaea%20geognostica')


class PhotoTextTests(UsabilityTestCase):
    def test_pages_offer_the_dialog(self):
        for url in (reverse('global_search'), reverse('scan'), reverse('price_search'),
                    reverse('item_create', args=[self.books.pk])):
            resp = self.client.get(url)
            self.assertContains(resp, 'id="ocrModal"', count=1)
            self.assertContains(resp, 'data-ocr=')
            self.assertContains(resp, 'js/ocr.js')
            self.assertNotContains(resp, '{#')

    def test_csp_allows_webassembly_but_not_eval(self):
        policy = self.client.get(reverse('global_search')).headers['Content-Security-Policy']
        self.assertIn("'wasm-unsafe-eval'", policy)
        self.assertNotIn("'unsafe-eval'", policy)
