import httpx

from app.api.settings import clean_sites


def test_clean_sites() -> None:
    assert clean_sites([" byjus.com ", "", "  ", "ncert.nic.in", "BYJUS.com", "ncert.nic.in"]) == [
        "byjus.com",
        "ncert.nic.in",
    ]


async def test_settings_start_empty(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/settings")
    assert response.status_code == 200
    assert response.json() == {"preferredSites": []}


async def test_put_then_get_returns_cleaned_list(auth_client: httpx.AsyncClient) -> None:
    sites = [" chem.libretexts.org", "", "ncert.nic.in ", "chem.libretexts.org"]
    response = await auth_client.put("/settings", json={"preferredSites": sites})
    assert response.status_code == 200
    expected = {"preferredSites": ["chem.libretexts.org", "ncert.nic.in"]}
    assert response.json() == expected
    assert (await auth_client.get("/settings")).json() == expected
