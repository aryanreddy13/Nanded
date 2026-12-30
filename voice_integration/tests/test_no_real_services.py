import socket

import pytest

import testing_guard
from app.config import Settings
from app.notify.confidential import get_confidential_mailer
from app.notify.emergency import get_mailer


def test_no_real_service_is_set_up_in_tests():
    s = Settings(hmac_secret="t" * 40)
    assert get_confidential_mailer(s) is None and get_mailer(s) is None
    assert not any(getattr(s, k.lower(), None) for k in testing_guard.SERVICES)


def test_other_computers_cannot_be_reached():
    with pytest.raises(OSError):
        socket.getaddrinfo("api.resend.com", 443)
    testing_guard.refused.clear()
