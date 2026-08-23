from fastapi.testclient import TestClient

from app.services.auth_service import seed_demo_users

DEMO_CREDENTIALS = {
    "demo_pm": "demo-pm-pass",
    "demo_trader": "demo-trader-pass",
}


def authorize(test_client: TestClient, app, username: str) -> None:
    with app.state.database.session() as session, session.begin():
        seed_demo_users(session)
    response = test_client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": DEMO_CREDENTIALS[username]},
    )
    assert response.status_code == 200, response.text
    test_client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
