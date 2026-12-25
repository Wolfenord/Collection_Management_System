"""Tests for the shortcuts, lists and defaults that make everyday use simple:
readable titles, quick add, scanning, loans overview, undo, filters and views."""

import datetime

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import translation

from .forms import SiteSettingsForm
from .models import Collection, CollectionShare, FieldType, Item, ItemAsset, Loan
from .rendering import item_summary, render_cell
from .tests import MEDIA, TestCase, add_field, make_png

User = get_user_model()


@override_settings(MEDIA_ROOT=MEDIA)
class UsabilityTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ada', 'ada@example.org', 'Pw-12345-x')
        self.other = User.objects.create_user('bob', 'bob@example.org', 'Pw-12345-x')
        self.books = self.make_collection(self.user, 'Bücher')
        self.client.force_login(self.user)
        self.url = reverse('collection_detail', args=[self.books.pk])

    def make_collection(self, owner, name):
        collection = Collection.objects.create(owner=owner, name=name)
        add_field(collection, 'titel', 'Titel', FieldType.TEXT, 0, required=True)
        add_field(collection, 'autor', 'Autor', FieldType.TEXT, 1)
        add_field(collection, 'isbn', 'ISBN', FieldType.TEXT, 2, config={'scan': True})
        add_field(collection, 'preis', 'Preis', FieldType.PRICE, 3, config={'currency': 'EUR'})
        add_field(collection, 'ort', 'Ort', FieldType.TEXT, 4)
        add_field(collection, 'bild', 'Bild', FieldType.IMAGE, 5)
        return collection

    def add_item(self, collection=None, **values):
        return Item.objects.create(collection=collection or self.books, created_by=self.user, values=values)

    def lend(self, item, borrower='Paula', due_at=None, **extra):
        return Loan.objects.create(item=item, borrower=borrower, due_at=due_at,
                                   lent_at=datetime.date(2026, 1, 1), **extra)


class TitleTests(UsabilityTestCase):
    def test_item_is_named_by_its_title_field(self):
        self.assertEqual(str(self.add_item(titel='Momo')), 'Momo')

    def test_custom_schema_uses_first_text_field(self):
        tools = Collection.objects.create(owner=self.user, name='Werkzeug')
        add_field(tools, 'marke', 'Marke', FieldType.TEXT)
        self.assertEqual(str(self.add_item(tools, marke='Bosch')), 'Bosch')

    def test_summary_collects_the_key_facts(self):
        item = self.add_item(titel='Momo', autor='Michael Ende', preis=1234.5, ort='Regal 2')
        with translation.override('de'):
            summary = item_summary(item, list(self.books.fields.all()))
        self.assertEqual(summary, {'title': 'Momo', 'subtitle': 'Michael Ende', 'image': '',
                                   'place': 'Regal 2', 'price': '1.234,50 €'})

    def test_dates_follow_the_language_and_broken_ones_stay(self):
        field = add_field(self.books, 'kauf', 'Kauf', FieldType.DATE)
        with translation.override('de'):
            self.assertEqual(render_cell(field, '2026-02-01').value, '01.02.2026')
            self.assertEqual(render_cell(field, '2026-02-31').value, '2026-02-31')


class QuickAddTests(UsabilityTestCase):
    def test_goes_to_the_current_collection_and_keeps_the_code(self):
        second = self.make_collection(self.user, 'Zweite')
        resp = self.client.get(reverse('quick_add'), {'collection': str(second.pk), 'code': '4006381333931'})
        self.assertRedirects(resp, reverse('item_create', args=[second.pk]) + '?code=4006381333931')

    def test_defaults_to_the_collection_used_last(self):
        self.make_collection(self.user, 'Zweite')
        self.add_item(titel='Momo')
        self.assertRedirects(self.client.get(reverse('quick_add')), reverse('item_create', args=[self.books.pk]))

    def test_ignores_collections_that_cannot_be_edited(self):
        foreign = self.make_collection(self.other, 'Fremd')
        CollectionShare.objects.create(collection=foreign, user=self.user, permission='view')
        for value in (str(foreign.pk), 'kaputt'):
            resp = self.client.get(reverse('quick_add'), {'collection': value})
            self.assertRedirects(resp, reverse('item_create', args=[self.books.pk]))

    def test_without_a_collection_one_is_created_first(self):
        self.client.force_login(self.other)
        self.assertRedirects(self.client.get(reverse('quick_add')), reverse('collection_create'))

    def test_save_and_next_keeps_the_location(self):
        resp = self.client.post(reverse('item_create', args=[self.books.pk]),
                                {'titel': 'Momo', 'ort': 'Regal 9', 'save_and_new': '1'}, follow=True)
        self.assertEqual(resp.context['form'].initial.get('ort'), 'Regal 9')
        self.assertFalse(resp.context['form'].initial.get('titel'))

    def test_form_suggests_earlier_values(self):
        self.add_item(titel='Momo', autor='Michael Ende')
        self.add_item(titel='Jim Knopf', autor='Michael Ende')
        resp = self.client.get(reverse('item_create', args=[self.books.pk]))
        self.assertContains(resp, '<datalist id="suggest-autor">')
        self.assertContains(resp, 'value="Michael Ende"', count=1)


class ScanTests(UsabilityTestCase):
    def scan(self, code):
        return self.client.get(reverse('scan'), {'code': code})

    def test_known_code_opens_the_item(self):
        item = self.add_item(titel='Momo', isbn='978-3-522-20210-3')
        target = reverse('item_detail', args=[self.books.pk, item.pk])
        self.assertRedirects(self.scan('9783522202103'), target)
        self.assertRedirects(self.scan(f'https://example.org{target}'), target)

    def test_several_matches_are_listed(self):
        for title in ('Exemplar A', 'Exemplar B'):
            self.add_item(titel=title, isbn='9783522202103')
        resp = self.scan('9783522202103')
        self.assertContains(resp, 'Exemplar A')
        self.assertContains(resp, 'Exemplar B')

    def test_unknown_code_can_be_added(self):
        self.assertContains(self.scan('4006381333931'),
                            reverse('quick_add') + f'?collection={self.books.pk}&code=4006381333931')

    def test_foreign_items_stay_hidden(self):
        foreign = self.make_collection(self.other, 'Fremd')
        item = self.add_item(foreign, titel='Geheim', isbn='9783522202103')
        for code in ('9783522202103', f'/items/{item.pk}/'):
            resp = self.scan(code)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.context['matches'], [])


class LoansOverviewTests(UsabilityTestCase):
    def test_overdue_first_and_only_accessible_collections(self):
        later = self.lend(self.add_item(titel='Später'), due_at=datetime.date(2999, 1, 1))
        overdue = self.lend(self.add_item(titel='Überfällig'), due_at=datetime.date(2026, 1, 2))
        self.lend(self.add_item(self.make_collection(self.other, 'Fremd'), titel='Geheim'))
        resp = self.client.get(reverse('loans_overview'))
        self.assertEqual(resp.context['open_loans'], [overdue, later])
        self.assertNotContains(resp, 'Geheim')

    def test_return_stays_in_the_list_but_never_leaves_the_site(self):
        for next_url, target in ((reverse('loans_overview'), reverse('loans_overview')),
                                 ('https://evil.example/', None)):
            item = self.add_item(titel='Momo')
            loan = self.lend(item)
            resp = self.client.post(reverse('item_return', args=[self.books.pk, item.pk]), {'next': next_url})
            self.assertRedirects(resp, target or reverse('item_detail', args=[self.books.pk, item.pk]))
            loan.refresh_from_db()
            self.assertIsNotNone(loan.returned_at)

    def test_view_only_users_cannot_return(self):
        foreign = self.make_collection(self.other, 'Fremd')
        CollectionShare.objects.create(collection=foreign, user=self.user, permission='view')
        item = self.add_item(foreign, titel='Azul')
        self.lend(item)
        return_url = reverse('item_return', args=[foreign.pk, item.pk])
        self.assertNotContains(self.client.get(reverse('loans_overview')), return_url)
        self.assertIn(self.client.post(return_url).status_code, (403, 404))


class DeleteAndUndoTests(UsabilityTestCase):
    def test_undo_is_offered_once_and_keeps_the_filter(self):
        item = self.add_item(titel='Momo')
        resp = self.client.post(reverse('items_bulk', args=[self.books.pk]),
                                {'action': 'delete', 'items': [str(item.pk)], 'return_qs': 'q=momo'})
        self.assertRedirects(resp, self.url + '?q=momo', fetch_redirect_response=False)
        undo_url = reverse('items_undo_delete', args=[self.books.pk])
        self.assertContains(self.client.get(self.url), undo_url)
        self.assertNotContains(self.client.get(self.url), undo_url)
        self.client.post(undo_url, {'items': [str(item.pk), 'kaputt']})
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())

    def test_undo_only_touches_the_own_collection(self):
        foreign = self.make_collection(self.other, 'Fremd')
        item = self.add_item(foreign, titel='Geheim')
        item.soft_delete()
        self.client.post(reverse('items_undo_delete', args=[self.books.pk]), {'items': [str(item.pk)]})
        self.assertFalse(Item.objects.filter(pk=item.pk).exists())
        resp = self.client.post(reverse('items_undo_delete', args=[foreign.pk]), {'items': [str(item.pk)]})
        self.assertIn(resp.status_code, (403, 404))


class ListTests(UsabilityTestCase):
    def test_cards_once_there_are_pictures_until_the_user_chooses(self):
        item = self.add_item(titel='Momo')
        self.assertEqual(self.client.get(self.url).context['view_mode'], 'table')
        ItemAsset.objects.create(item=item, field_key='bild', original_name='a.png',
                                 file=SimpleUploadedFile('a.png', make_png()))
        self.assertEqual(self.client.get(self.url).context['view_mode'], 'cards')
        self.client.get(self.url, {'view': 'table'})
        self.assertEqual(self.client.get(self.url).context['view_mode'], 'table')

    def test_each_active_filter_can_be_removed(self):
        self.add_item(titel='Momo', autor='Ende')
        resp = self.client.get(self.url, {'q': 'momo', 'min_preis': '5'})
        urls = [chip['url'] for chip in resp.context['filter_chips']]
        self.assertCountEqual(urls, ['?min_preis=5', '?q=momo'])

    def test_range_filter_skips_items_without_a_value(self):
        self.add_item(titel='Teuer', preis=12.5)
        self.add_item(titel='Billig', preis=2)
        self.add_item(titel='Geleert', preis=None)
        self.add_item(titel='Fehlt')
        for bounds in ({'min_preis': '10'}, {'min_preis': '10', 'max_preis': '20'}):
            resp = self.client.get(self.url, bounds)
            self.assertEqual([str(item) for item in resp.context['page_obj']], ['Teuer'])

    def test_new_field_returns_to_the_field_list(self):
        resp = self.client.post(reverse('field_create', args=[self.books.pk]),
                                {'label': 'Zustand', 'field_type': 'text', 'order': 9})
        self.assertRedirects(resp, self.url + '#fields')


class UploadInputTests(UsabilityTestCase):
    def test_stored_picture_shows_its_name_and_can_be_removed(self):
        self.client.post(reverse('item_create', args=[self.books.pk]),
                         {'titel': 'Momo', 'bild': SimpleUploadedFile('momo.png', make_png())})
        item = Item.objects.get()
        edit_url = reverse('item_edit', args=[self.books.pk, item.pk])
        page = self.client.get(edit_url).content.decode()
        self.assertIn('bild-clear', page)
        self.assertNotIn('>collections/', page)
        self.client.post(edit_url, {'titel': 'Momo', 'bild-clear': 'on'})
        item.refresh_from_db()
        self.assertFalse(item.values.get('bild'))
        self.assertFalse(item.assets.exists())


class SafetyTests(UsabilityTestCase):
    def test_notifications_never_redirect_to_other_sites(self):
        resp = self.client.post(reverse('notifications_read_all'), {'next': 'https://evil.example/'})
        self.assertRedirects(resp, reverse('dashboard'))

    def test_first_superuser_can_sign_in(self):
        root = User.objects.create_superuser('root', 'root@example.org', 'Pw-12345-x')
        User.objects.filter(pk=root.pk).update(approval_status=User.APPROVAL_PENDING)
        self.client.logout()
        resp = self.client.post(reverse('login'), {'username': 'root', 'password': 'Pw-12345-x'})
        self.assertRedirects(resp, reverse('dashboard'))

    def test_every_setting_appears_in_exactly_one_section(self):
        form = SiteSettingsForm()
        shown = [field.name for group in form.groups() for field in group['fields']]
        self.assertCountEqual(shown, form.fields)
