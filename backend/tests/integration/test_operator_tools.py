"""Server-side account commands used while there is no email service."""

import pytest

from app import operator_tools
from app.modules.subscriptions.service import PlanLimitError
from tests.integration.conftest import PASSWORD

pytestmark = pytest.mark.integration
API = "/api/v1"
OWNER = "boss@client.example.com"


def sign_in(new_client, email, password):
    return new_client().post(f"{API}/auth/login", json={"email": email, "password": password})


def test_added_member_can_sign_in_with_the_given_role_and_is_audited(register, new_client, db):
    owner = register(email=OWNER)
    password = operator_tools.add_member(db, OWNER, "Eng@client.example.com", "Ravi Kumar", "engineer")
    db.commit()
    assert len(password) >= 16
    login = sign_in(new_client, "eng@client.example.com", password)
    assert login.status_code == 200, login.text
    me = new_client().get(f"{API}/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"}).json()
    assert me["role"] == "engineer"
    entry = next(a for a in owner.get(f"{API}/audit").json() if a["entity_label"] == "eng@client.example.com")
    assert entry["actor_name"] == "Server operator" and password not in str(entry)


def test_plan_seat_limit_and_bad_input_are_refused(register, db):
    register(email=OWNER)
    for n in range(2):  # starter plan: 3 seats including the owner
        operator_tools.add_member(db, OWNER, f"u{n}@client.example.com", f"User {n}", "viewer")
        db.commit()
    with pytest.raises(PlanLimitError):
        operator_tools.add_member(db, OWNER, "u9@client.example.com", "One Too Many", "viewer")
    db.rollback()
    for args in (
        (OWNER, "x@client.example.com", "Name", "superuser"),
        (OWNER, "not-an-email", "Name", "viewer"),
        (OWNER, "u0@client.example.com", "Name", "viewer"),
        ("u0@client.example.com", "y@client.example.com", "Name", "viewer"),
        ("nobody@client.example.com", "y@client.example.com", "Name", "viewer"),
    ):
        with pytest.raises(operator_tools.OperatorError):
            operator_tools.add_member(db, *args)
        db.rollback()


def test_reset_replaces_the_password_unlocks_and_ends_sessions(register, new_client, db):
    owner = register(email=OWNER)
    for _ in range(6):
        sign_in(new_client, OWNER, "wrong-password-here")
    password = operator_tools.reset_password(db, OWNER)
    db.commit()
    assert sign_in(new_client, OWNER, PASSWORD).status_code == 401
    assert sign_in(new_client, OWNER, password).status_code == 200
    assert owner.client.post(f"{API}/auth/refresh").status_code == 401
    with pytest.raises(operator_tools.OperatorError):
        operator_tools.reset_password(db, "nobody@client.example.com")
