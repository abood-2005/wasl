"""Sign-in codes through OTPIQ: the request it gets, WhatsApp or SMS, and what happens when it
refuses. A pretend OTPIQ: no key, no cost."""

import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from fastapi import HTTPException

from backend import customer_auth, otpiq

KEY = "sk_live_" + "a1" * 16
PHONE = "+9647701234567"


class PretendOtpiq:
    def __init__(self, status=200):
        self.status = status
        self.requests = []

    def urlopen(self, request, timeout):
        self.requests.append(request)
        if self.status != 200:
            body = io.BytesIO(json.dumps({"error": "no"}).encode())
            raise urllib.error.HTTPError(request.full_url, self.status, "x", {}, body)
        answer = {"message": "SMS task created successfully", "smsId": "sms-" + "a" * 24}
        return io.BytesIO(json.dumps(answer).encode())


class OtpiqTests(unittest.TestCase):
    def setUp(self):
        values = {
            "OTPIQ_API_KEY": KEY,
            "OTPIQ_WHATSAPP_PROVIDER": "",
            "CUSTOMER_TEST_CODE": "",
            "RAILWAY_ENVIRONMENT_NAME": "production",
        }
        patch = mock.patch.dict(os.environ, values)
        patch.start()
        self.addCleanup(patch.stop)

    def send(self, channel, status=200):
        service = PretendOtpiq(status)
        with (
            mock.patch.object(otpiq.urllib.request, "urlopen", service.urlopen),
            mock.patch.object(customer_auth, "log_event") as logged,
        ):
            customer_auth.send_code(PHONE, channel, "123456")
        return service, logged

    def test_whatsapp_code_request(self):
        service, _ = self.send("whatsapp")
        (request,) = service.requests
        self.assertEqual(request.full_url, "https://api.otpiq.com/api/sms")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertEqual(request.get_header("User-agent"), "Mooda-API/1.0")
        self.assertEqual(
            json.loads(request.data),
            {
                "phoneNumber": "9647701234567",
                "smsType": "verification",
                "verificationCode": "123456",
                "provider": "whatsapp-sms",
            },
        )

    def test_sms_and_whatsapp_only(self):
        service, _ = self.send("sms")
        self.assertEqual(json.loads(service.requests[0].data)["provider"], "sms")
        with mock.patch.dict(os.environ, {"OTPIQ_WHATSAPP_PROVIDER": "whatsapp"}):
            service, _ = self.send("whatsapp")
        self.assertEqual(json.loads(service.requests[0].data)["provider"], "whatsapp")

    def test_a_refusal_is_a_503_and_logs_no_phone(self):
        with self.assertRaises(HTTPException) as refused:
            self.send("whatsapp", status=400)
        self.assertEqual(refused.exception.status_code, 503)

        service = PretendOtpiq(401)
        with (
            mock.patch.object(otpiq.urllib.request, "urlopen", service.urlopen),
            mock.patch.object(customer_auth, "log_event") as logged,
            self.assertRaises(HTTPException),
        ):
            customer_auth.send_code(PHONE, "whatsapp", "123456")
        fields = logged.call_args.kwargs
        self.assertEqual(fields["otpiqStatus"], 401)
        self.assertEqual(fields["sender"], "otpiq")
        self.assertNotIn(PHONE.lstrip("+"), json.dumps(logged.call_args, default=str))

    def test_codes_are_made_for_both_channels(self):
        for channel in ("whatsapp", "sms"):
            code = customer_auth.new_code(PHONE, channel)
            self.assertRegex(code, r"^[0-9]{6}$")

    def test_without_otpiq_sms_is_unavailable(self):
        with mock.patch.dict(os.environ, {"OTPIQ_API_KEY": ""}):
            self.assertFalse(customer_auth.can_send("sms"))

    def test_the_test_code_still_sends_nothing(self):
        with mock.patch.dict(
            os.environ, {"CUSTOMER_TEST_CODE": "111111", "RAILWAY_ENVIRONMENT_NAME": "test"}
        ):
            service, _ = self.send("whatsapp")
        self.assertEqual(service.requests, [])


if __name__ == "__main__":
    unittest.main()
