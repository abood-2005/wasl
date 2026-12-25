"""Reports from the app (backend/content_reports.py): who may report, that a review is reported
once per person, the limits, and that hidden people's reviews are left out."""

import unittest
from types import SimpleNamespace
from unittest import mock

from fastapi import HTTPException
from pydantic import ValidationError

from backend import ai, content_reports, customer_reviews
from backend.content_reports import AnswerReport, ReviewReport
from tests.test_admin_moderation import PretendDatabase

CUSTOMER = {"id": "c1", "phone": "+9647700000000", "name": "Ali"}
REQUEST = SimpleNamespace(headers={}, client=SimpleNamespace(host="203.0.113.7"))


def report(database, customer=None, **values):
    request = ReviewReport(productId="p1", reviewId="ORD-1", reason="spam", **values)
    with (
        mock.patch.object(content_reports, "open_database", database.open),
        mock.patch.object(content_reports, "note_report", return_value=[]) as alert,
        mock.patch.object(content_reports, "send_alerts"),
    ):
        return content_reports.report_review(request, REQUEST, customer), alert


class ReviewReportTests(unittest.TestCase):
    def test_a_guest_reports_a_review(self):
        # The store, the writer, reports from this address today, open reports and own ones.
        database = PretendDatabase(one=[("s1",), ("c9",), (0,), (0, 0)])
        result, alert = report(database)
        self.assertEqual(result, {"personHidden": False})
        self.assertTrue(database.ran("INSERT INTO wasl_review_reports"))
        self.assertFalse(database.ran("INSERT INTO wasl_hidden_reviewers"))
        alert.assert_called_once()

    def test_a_guest_cannot_hide_a_person(self):
        database = PretendDatabase()
        with self.assertRaises(HTTPException) as caught:
            report(database, hidePerson=True)
        self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(database.statements, [])

    def test_the_same_person_counts_once_but_can_still_hide(self):
        database = PretendDatabase(one=[("s1",), ("c9",), (1,), (1, 1)])
        result, alert = report(database, CUSTOMER, hidePerson=True)
        self.assertEqual(result, {"personHidden": True})
        self.assertFalse(database.ran("INSERT INTO wasl_review_reports"))
        self.assertTrue(database.ran("INSERT INTO wasl_hidden_reviewers"))
        alert.assert_not_called()

    def test_nobody_hides_themselves_or_a_deleted_account(self):
        for writer in ("c1", None):
            database = PretendDatabase(one=[("s1",), (writer,), (0,), (0, 0)])
            result, _alert = report(database, CUSTOMER, hidePerson=True)
            self.assertEqual(result, {"personHidden": False})
            self.assertFalse(database.ran("INSERT INTO wasl_hidden_reviewers"))

    def test_unknown_reviews_and_too_many_reports_are_refused(self):
        for answers, status in (
            ([("s1",), None], 404),
            ([("s1",), ("c9",), (content_reports.REVIEWS_PER_ADDRESS,)], 429),
        ):
            database = PretendDatabase(one=answers)
            with self.assertRaises(HTTPException) as caught:
                report(database)
            self.assertEqual(caught.exception.status_code, status)
            self.assertFalse(database.ran("INSERT"))


class AnswerReportTests(unittest.TestCase):
    def send(self, database):
        with (
            mock.patch.object(content_reports, "open_database", database.open),
            mock.patch.object(content_reports, "note_report", return_value=[]),
            mock.patch.object(content_reports, "send_alerts"),
        ):
            content_reports.report_answer(AnswerReport(reason="wrong", answer="Hi"), CUSTOMER)

    def test_kept_with_the_answer(self):
        database = PretendDatabase(one=(0,))
        self.send(database)
        sql, values = database.statements[-1]
        self.assertIn("INSERT INTO wasl_answer_reports", sql)
        self.assertEqual(values, ("c1", "wrong", "", "Hi"))

    def test_only_so_many_a_day(self):
        database = PretendDatabase(one=(content_reports.ANSWERS_PER_CUSTOMER,))
        with self.assertRaises(HTTPException) as caught:
            self.send(database)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertFalse(database.ran("INSERT"))

    def test_empty_or_very_long_answers_are_refused(self):
        for answer in ("  ", "a" * 8001):
            with self.assertRaises(ValidationError):
                AnswerReport(reason="wrong", answer=answer)

    def test_both_cleanups_keep_reports_as_long(self):
        self.assertEqual(ai.REPORTS_KEPT_DAYS, content_reports.KEEP_DAYS)


class HiddenPeopleTests(unittest.TestCase):
    def reviews(self, customer):
        database = PretendDatabase(one=[("s1",), (2,)])
        with mock.patch.object(customer_reviews, "open_database", database.open):
            return customer_reviews.list_reviews("p1", None, customer), database

    def test_a_customer_does_not_get_the_reviews_of_people_they_hid(self):
        result, database = self.reviews(CUSTOMER)
        self.assertEqual(result["hiddenPeople"], 2)
        sql, values = database.statements[1]
        self.assertIn("wasl_hidden_reviewers", sql)
        self.assertEqual(values, ("s1", "p1", "c1", 21))

    def test_a_guest_gets_them_all(self):
        result, database = self.reviews(None)
        self.assertEqual(result["hiddenPeople"], 0)
        self.assertFalse(database.ran("wasl_hidden_reviewers"))


if __name__ == "__main__":
    unittest.main()
