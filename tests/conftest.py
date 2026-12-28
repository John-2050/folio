import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from cryptography.fernet import Fernet
from werkzeug.serving import make_server

from folio.app import create_app

PASSWORD = "local-testing-password"
HEADERS = {"X-Folio": "1"}


@pytest.fixture
def app(tmp_path):
    app = create_app(
        tmp_path / "folio.db", Fernet.generate_key().decode(), PASSWORD, "http://127.0.0.1"
    )
    app.config["TESTING"] = True
    return app


@pytest.fixture
def client(app):
    client = app.test_client()
    assert (
        client.post("/admin/login", headers=HEADERS, json={"password": PASSWORD}).status_code == 200
    )
    return client


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setenv("FOLIO_ALLOW_HOSTS", "127.0.0.1")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in (
                "/webhook/calendar?token=private-calendar",
                "/webhook/calendar?token=private-calendar&json=1",
            ):
                self.send_error(403)
                return
            day = date.today().strftime("%Y%m%d")
            body = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:fall\r\nDTSTART:{day}T180000\r\nDTEND:{day}T193000\r\nSUMMARY:Evening meetup\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n".encode()
            if self.path.endswith("json=1"):
                body = (
                    '{"events":[{"title":"Evening meetup","start":"'
                    + str(date.today())
                    + 'T18:00","end":"'
                    + str(date.today())
                    + 'T19:30"}]}'
                ).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/webhook/calendar?token=private-calendar"
    server.shutdown()
    server.server_close()


@pytest.fixture
def live(app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
