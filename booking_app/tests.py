from datetime import date, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import User

from .forms import BookingForm
from .models import Booking, Table


class BookingAvailabilityTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username='guest', password='password')
		self.table = Table.objects.create(name='Window View')
		self.other_tables = [
			Table.objects.create(name='Cozy Corner'),
			Table.objects.create(name='Family Booth'),
		]
		self.booking_date = date.today() + timedelta(days=1)

	def test_future_date_returns_half_hour_slots(self):
		response = self.client.get(
			reverse('available-times'),
			{'date': self.booking_date.isoformat()},
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()['times'][0]['value'], '09:00')
		self.assertEqual(response.json()['times'][-1]['value'], '21:30')

	def test_time_is_removed_when_all_tables_are_booked(self):
		for table in Table.objects.all():
			Booking.objects.create(
				table=table,
				user=self.user,
				guest_name='Guest',
				booking_date=self.booking_date,
				booking_time=time(19, 0),
			)

		response = self.client.get(
			reverse('available-times'),
			{'date': self.booking_date.isoformat()},
		)

		self.assertNotIn('19:00', {slot['value'] for slot in response.json()['times']})

	def test_form_rejects_an_existing_table_booking(self):
		Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Guest',
			booking_date=self.booking_date,
			booking_time=time(19, 0),
		)
		form = BookingForm(data={
			'table': self.table.pk,
			'party_size': 2,
			'guest_name': 'Another Guest',
			'booking_date': self.booking_date.isoformat(),
			'booking_time': '19:00',
		})

		self.assertFalse(form.is_valid())
		self.assertIn('booking_time', form.errors)


class ContactPageTests(TestCase):
	def test_contact_page_renders_enquiry_form_information_and_help_sections(self):
		response = self.client.get(reverse('contact_us'))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "WE'D LOVE TO HEAR FROM YOU")
		self.assertContains(response, 'Good hospitality starts with hello.')
		self.assertContains(response, 'A question about reservations, our menu, or something a little special?')
		self.assertContains(response, 'mailto:info@SpiceEnjoyHouse.com')
		self.assertContains(response, 'images/dining-room.jpg')
		self.assertContains(response, 'id="contact-enquiry-form"')
		self.assertContains(response, 'for="contact-name"')
		self.assertContains(response, 'for="contact-email"')
		self.assertContains(response, 'for="contact-topic"')
		self.assertContains(response, 'for="contact-message"')
		self.assertContains(response, 'Spice Enjoy House')
		self.assertContains(response, 'A LITTLE HELP BEFORE YOU WRITE')
		self.assertContains(response, reverse('booking-form'))
		self.assertContains(response, reverse('booking-details'))
		self.assertContains(response, 'mailto:info@SpiceEnjoyHouse.com')
		self.assertContains(response, 'Submitting opens your email app')


class BookingWorkflowTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username='booking-guest', password='password')
		self.table = Table.objects.create(name='Window View')
		self.booking_date = date.today() + timedelta(days=1)
		self.booking_url = reverse('booking-form')

	def test_booking_page_requires_authentication(self):
		response = self.client.get(self.booking_url)

		self.assertEqual(response.status_code, 302)
		self.assertEqual(response.url.split('?')[0], reverse('account_login'))
		self.assertIn(f'next={self.booking_url}', response.url)

	def test_booking_rejects_a_past_date(self):
		self.client.force_login(self.user)
		response = self.client.post(self.booking_url, {
			'table': self.table.pk,
			'party_size': 2,
			'guest_name': 'Guest',
			'booking_date': (date.today() - timedelta(days=1)).isoformat(),
			'booking_time': '19:00',
		})

		self.assertEqual(response.status_code, 200)
		self.assertIn('booking_date', response.context['form'].errors)
		self.assertEqual(Booking.objects.count(), 0)

	def test_successful_booking_saves_and_redirects_to_booking_details(self):
		self.client.force_login(self.user)
		response = self.client.post(self.booking_url, {
			'table': self.table.pk,
			'party_size': 3,
			'guest_name': 'Guest',
			'booking_date': self.booking_date.isoformat(),
			'booking_time': '19:00',
		})

		self.assertRedirects(response, reverse('booking-details'), fetch_redirect_response=False)
		booking = Booking.objects.get()
		self.assertEqual(booking.user, self.user)
		self.assertEqual(booking.table, self.table)
		self.assertEqual(booking.party_size, 3)
		self.assertEqual(booking.booking_date, self.booking_date)
		self.assertEqual(booking.booking_time, time(19, 0))

	def test_reservation_details_only_shows_the_signed_in_users_bookings(self):
		other_user = User.objects.create_user(username='another-guest', password='password')
		own_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='My Reservation',
			booking_date=self.booking_date,
			booking_time=time(18, 30),
		)
		Booking.objects.create(
			table=self.table,
			user=other_user,
			guest_name='Private Reservation',
			booking_date=self.booking_date + timedelta(days=1),
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertEqual(list(response.context['user_bookings']), [own_booking])
		self.assertContains(response, 'My Reservation')
		self.assertNotContains(response, 'Private Reservation')

	def test_cancelling_a_reservation_requires_confirmation(self):
		booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Guest',
			booking_date=self.booking_date,
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)
		cancel_url = reverse('delete-booking', args=[booking.pk])

		confirmation_response = self.client.get(cancel_url)

		self.assertEqual(confirmation_response.status_code, 200)
		self.assertTrue(Booking.objects.filter(pk=booking.pk).exists())

		cancel_response = self.client.post(cancel_url)

		self.assertRedirects(cancel_response, reverse('booking-details'), fetch_redirect_response=False)
		self.assertFalse(Booking.objects.filter(pk=booking.pk).exists())

	def test_reservation_details_renders_layout_and_category_navigation(self):
		Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Layout Guest',
			booking_date=self.booking_date,
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertContains(response, 'Good moments, all in one place.')
		self.assertContains(response, reverse('booking-form'))
		self.assertContains(response, 'aria-label="Reservation categories"')
		self.assertContains(response, 'data-reservation-filter="upcoming"')
		self.assertContains(response, 'class="reservations-sidebar-caption">Something to look forward to.</p>')
		self.assertContains(response, 'aria-label="Reservation help"')
		self.assertContains(response, reverse('contact_us'))

	def test_reservation_details_features_the_earliest_non_cancelled_upcoming_booking(self):
		later_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Later Guest',
			booking_date=self.booking_date + timedelta(days=2),
			booking_time=time(19, 0),
		)
		featured_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Next Guest',
			booking_date=self.booking_date,
			booking_time=time(18, 30),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertEqual(response.context['upcoming_booking'], featured_booking)
		self.assertContains(response, 'Next Guest')
		self.assertContains(response, 'Confirmed')
		self.assertContains(response, 'role="status"')
		self.assertContains(response, 'aria-label="Actions for Next Guest')
		self.assertContains(response, 'TABLE PREFERENCE')
		self.assertContains(response, self.table.name)
		self.assertContains(response, 'Your next visit')
		self.assertContains(response, 'images/dining-room.jpg')
		self.assertContains(response, reverse('edit-booking', args=[featured_booking.pk]))
		self.assertContains(response, reverse('delete-booking', args=[featured_booking.pk]))
		self.assertContains(response, reverse('edit-booking', args=[later_booking.pk]))
		self.assertContains(response, reverse('delete-booking', args=[later_booking.pk]))
		self.assertNotContains(response, 'Rebook this table')

	def test_upcoming_reservation_shows_cancellation_guidance_and_contact_link(self):
		Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Upcoming Guest',
			booking_date=self.booking_date,
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertContains(response, 'Plans change. We understand.')
		self.assertContains(response, 'cancel your upcoming reservation above')
		self.assertContains(response, reverse('delete-booking', args=[Booking.objects.get().pk]))
		self.assertContains(response, reverse('contact_us'))

	def test_cancellation_guidance_is_hidden_without_an_active_upcoming_reservation(self):
		Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Past Guest',
			booking_date=date.today() - timedelta(days=1),
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertNotContains(response, 'Plans change. We understand.')

	def test_cancelled_upcoming_booking_is_not_featured_when_active_booking_exists(self):
		Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Cancelled Guest',
			booking_date=self.booking_date,
			booking_time=time(18, 30),
			is_cancelled=True,
		)
		active_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Active Guest',
			booking_date=self.booking_date + timedelta(days=1),
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertEqual(response.context['upcoming_booking'], active_booking)
		self.assertContains(response, 'Active Guest')
		self.assertContains(response, 'Cancelled Guest')

	def test_past_bookings_are_sorted_oldest_first_and_keep_rebook_only(self):
		older_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Older Guest',
			booking_date=date.today() - timedelta(days=8),
			booking_time=time(18, 30),
		)
		newer_booking = Booking.objects.create(
			table=self.table,
			user=self.user,
			guest_name='Recent Guest',
			booking_date=date.today() - timedelta(days=2),
			booking_time=time(19, 0),
		)
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))
		history = list(response.context['past_bookings'])

		self.assertEqual(history, [older_booking, newer_booking])
		self.assertContains(response, 'A little dining history')
		self.assertContains(response, '<table class="reservation-history-table">', html=False)
		self.assertContains(response, '<th scope="col">Status</th>', html=False)
		self.assertContains(response, '<option value="oldest">Oldest first</option>', html=False)
		self.assertContains(response, 'Past booking')
		self.assertContains(response, 'aria-label="Rebook Window View for Recent Guest"')
		self.assertContains(response, f'?table={self.table.pk}')
		self.assertNotContains(response, reverse('edit-booking', args=[newer_booking.pk]))
		self.assertNotContains(response, reverse('delete-booking', args=[newer_booking.pk]))

	def test_reservation_category_navigation_is_omitted_when_there_are_no_bookings(self):
		self.client.force_login(self.user)

		response = self.client.get(reverse('booking-details'))

		self.assertContains(response, 'No bookings found')
		self.assertNotContains(response, 'aria-label="Reservation categories"')
