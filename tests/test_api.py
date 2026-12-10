"""Tests for the re-login logic against a fake Schluter server."""
import asyncio, importlib.util, pathlib, sys
import aiohttp
from aiohttp import web
import pytest

spec = importlib.util.spec_from_file_location(
    "dh_api", pathlib.Path(__file__).parents[1] / "custom_components/ditra_heat/api.py")
api_mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(api_mod)

THERMO = {"Groups": [{"Thermostats": [{"SerialNumber": "123", "Room": "Bathroom",
    "Temperature": 2050, "SetPointTemp": 2800, "Heating": True, "Online": True}]}]}

class Fake:
    def __init__(self): self.logins = 0; self.valid = set(); self.fail_mode = None; self.bad_pw = False; self.set_calls = []
    async def auth(self, req):
        body = await req.json(); self.logins += 1
        if self.bad_pw: return web.json_response({"ErrorCode": 2, "SessionId": None})
        sid = f"S{self.logins}"; self.valid.add(sid)
        return web.json_response({"ErrorCode": 0, "SessionId": sid})
    async def thermostats(self, req):
        if self.fail_mode == "timeout": await asyncio.sleep(30)
        if self.fail_mode == "500": return web.Response(status=500)
        if req.query.get("sessionId") not in self.valid: return web.Response(status=401)
        return web.json_response(THERMO)
    async def thermostat(self, req):
        if req.query.get("sessionId") not in self.valid: return web.Response(status=401)
        self.set_calls.append((req.query["serialnumber"], await req.json()))
        return web.json_response({"Success": True})

@pytest.fixture
async def env(monkeypatch):
    fake = Fake(); app = web.Application()
    app.router.add_post("/api/authenticate/user", fake.auth)
    app.router.add_get("/api/thermostats", fake.thermostats)
    app.router.add_post("/api/thermostat", fake.thermostat)
    runner = web.AppRunner(app); await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0); await site.start()
    base = f"http://127.0.0.1:{runner.addresses[0][1]}"
    monkeypatch.setattr(api_mod, "API_AUTH_URL", base + "/api/authenticate/user")
    monkeypatch.setattr(api_mod, "API_THERMOSTATS_URL", base + "/api/thermostats")
    monkeypatch.setattr(api_mod, "API_THERMOSTAT_URL", base + "/api/thermostat")
    monkeypatch.setattr(api_mod, "REQUEST_TIMEOUT", aiohttp.ClientTimeout(total=1))
    session = aiohttp.ClientSession()
    yield fake, api_mod.DitraHeatApi(session, "a@b.com", "pw")
    await session.close(); await runner.cleanup()

async def test_normal_poll(env):
    fake, api = env
    data = await api.async_get_thermostats()
    assert data["123"]["Room"] == "Bathroom" and fake.logins == 1

async def test_expired_session_relogs_and_retries(env):
    """Yesterday's failure: cloud invalidates the session -> 401."""
    fake, api = env
    await api.async_get_thermostats()
    fake.valid.clear()                      # Schluter expires the session
    data = await api.async_get_thermostats()  # must recover without restart
    assert data["123"]["Temperature"] == 2050
    assert fake.logins == 2 and api.session_id == "S2"

async def test_concurrent_401s_single_login(env):
    fake, api = env
    await api.async_get_thermostats(); fake.valid.clear()
    await asyncio.gather(api.async_get_thermostats(), api.async_set_temperature("123", 27.5))
    assert fake.logins == 2
    assert fake.set_calls == [("123", {"ManualTemperature": 2750, "RegulationMode": 3, "VacationEnabled": False})]

async def test_still_401_after_relogin_is_auth_error(env, monkeypatch):
    fake, api = env
    await api.async_get_thermostats()
    fake.valid.clear()
    async def login_dead():          # login "works" but the new session is rejected too
        api._session_id = "dead"; return "dead"
    monkeypatch.setattr(api, "async_login", login_dead)
    with pytest.raises(api_mod.DitraHeatAuthError):
        await api.async_get_thermostats()

async def test_bad_password(env):
    fake, api = env
    fake.bad_pw = True
    with pytest.raises(api_mod.DitraHeatAuthError):
        await api.async_login()

async def test_timeout_and_500_are_connection_errors(env):
    fake, api = env
    await api.async_get_thermostats()
    for mode in ("timeout", "500"):
        fake.fail_mode = mode
        with pytest.raises(api_mod.DitraHeatConnectionError):
            await api.async_get_thermostats()
    fake.fail_mode = None
    assert (await api.async_get_thermostats())["123"]
