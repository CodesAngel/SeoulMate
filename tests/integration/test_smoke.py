"""The test base itself: migrations apply, a signed token works, the API answers."""


def test_health_and_a_real_token(api):
    assert api.client.get("/health").json()["status"] == "ok"
    user = api.new_user("Mina")
    assert api.client.get("/me/profile").status_code == 401
    answer = api.client.get("/me/profile", headers=api.auth(user))
    assert answer.status_code == 200, answer.text
    assert answer.json()["profile"]["display_name"] == "Mina"
