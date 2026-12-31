"""Files on the page: what a preview shows, and what is never shown."""
import json
import threading
import urllib.parse
import zipfile
from pathlib import Path

import pytest
from stage import Stage
from test_server import Client

from openteam.projects import opening, preview
from openteam.server.http import WEB, Server
from openteam.system import routes
from openteam.system.callers import Principal, Refused

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x03\x08\x02\x00\x00\x00\x00\x00\x00\x00")
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RELS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def package(path: Path, parts: dict) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, body in parts.items():
            out.writestr(name, body)
    return path


def rels(*items) -> str:
    inside = "".join(f'<Relationship Id="{i}" Type="http://x/{kind}" Target="{target}"{" TargetMode=" + chr(34) + "External" + chr(34) if out else ""}/>'
                     for i, kind, target, out in items)
    return f"<Relationships {RELS}>{inside}</Relationships>"


def test_a_word_document_becomes_blocks_and_its_pictures_can_be_fetched(tmp_path):
    w = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' + R +
         ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Methods</w:t></w:r></w:p>'
            '<w:p><w:r><w:t xml:space="preserve">We used </w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>10x</w:t></w:r>'
            '<w:hyperlink r:id="l"><w:r><w:t>site</w:t></w:r></w:hyperlink><w:hyperlink r:id="j"><w:r><w:t>bad</w:t></w:r></w:hyperlink></w:p>'
            '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>one</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '<w:p><w:r><w:drawing><a:blip r:embed="i"/></w:drawing></w:r></w:p>')
    path = package(tmp_path / "d.docx", {
        "word/document.xml": f"<w:document {w}><w:body>{body}</w:body></w:document>",
        "word/numbering.xml": f'<w:numbering {w}><w:abstractNum w:abstractNumId="7"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl>'
                              '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="7"/></w:num></w:numbering>',
        "word/_rels/document.xml.rels": rels(("l", "hyperlink", "https://example.org/", True), ("j", "hyperlink", "javascript:alert(1)", True),
                                             ("i", "image", "media/p.png", False)),
        "word/media/p.png": PNG,
    })
    blocks = preview.view(path, "d.docx", {})["blocks"]
    assert [b["t"] for b in blocks] == ["h", "p", "li", "table", "img"]
    assert blocks[1]["runs"] == [{"text": "We used "}, {"text": "10x", "b": True}, {"text": "site", "href": "https://example.org/"}, {"text": "bad"}]
    assert blocks[2]["ordered"] and blocks[3]["rows"][0][0]["colspan"] == 2
    assert preview.part(path, "d.docx", blocks[4]["part"]) == (PNG, "image/png")
    for name in ("word/document.xml", "../outside", "word/media/none.png"):
        with pytest.raises(Exception, match="cannot be shown"):
            preview.part(path, "d.docx", name)


def test_a_notebook_shows_cells_formulas_and_outputs(tmp_path):
    import base64
    path = tmp_path / "n.ipynb"
    path.write_text(json.dumps({"cells": [{"cell_type": "markdown", "source": ["# A $x$"]}, {"cell_type": "code", "source": "1/0", "outputs": [
        {"output_type": "error", "traceback": ["\x1b[31mBoom\x1b[0m"]},
        {"output_type": "display_data", "data": {"image/png": base64.b64encode(PNG).decode(), "text/html": "<script>"}},
        {"output_type": "execute_result", "data": {"text/latex": "$$x$$"}}]}]}))
    blocks = preview.view(path, "n.ipynb", {})["blocks"]
    assert [b["t"] for b in blocks] == ["md", "code", "out", "img", "math"] and blocks[2]["text"] == "Boom"
    assert preview.part(path, "n.ipynb", blocks[3]["part"])[0] == PNG and "<script>" not in json.dumps(blocks)


def test_hostile_and_damaged_files_are_refused_quietly(tmp_path, monkeypatch):
    bomb = package(tmp_path / "b.xlsx", {"xl/workbook.xml": " " * 3_000_000})
    monkeypatch.setattr(preview, "PART", 1_000_000)
    assert "too large" in preview.view(bomb, "b.xlsx", {})["why"]
    entity = '<?xml version="1.0"?>' + " " * 3000 + '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    for encoding in ("utf-8", "utf-16"):
        path = package(tmp_path / "e.docx", {"word/document.xml": entity.encode(encoding)})
        assert preview.view(path, "e.docx", {})["kind"] == "none"
    (tmp_path / "x.docx").write_bytes(b"PK\x03\x04 not a zip")
    assert preview.view(tmp_path / "x.docx", "x.docx", {})["kind"] == "none"
    (tmp_path / "x.bin").write_bytes(b"\0\1\2" * 100)
    assert preview.view(tmp_path / "x.bin", "x.bin", {})["kind"] == "none"


@pytest.fixture
def site(tmp_path, monkeypatch):
    home, repo = tmp_path / "home", tmp_path / "repo"
    monkeypatch.setenv("OPENTEAM_HOME", str(home))
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "price.py").write_text("a = 1\nb = 2\n")
    (repo / "src" / "p.png").write_bytes(PNG)
    (repo / "r.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    (repo / ".env").write_text("A=1")
    (repo / ".git").mkdir()
    (repo / ".git" / "config").write_text("x")
    (repo / "server.pem").write_text("x")
    (repo / "settings.py").write_text('DB_PASSWORD = "hunter2hunter2!"\n')
    (tmp_path / "outside.txt").write_text("secret")
    (repo / "way-out").symlink_to(tmp_path / "outside.txt")
    (repo / "plain.txt").symlink_to(repo / ".env")
    stage = Stage(home)
    stage.core.ensure_token_files()
    server = Server(stage.core, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with stage.core.db.tx():
        stage.room = stage.core._new_room("x", str(repo.resolve()), None, "web", "web:x", {}, [{"name": "lead", "harness": "claude"}], lead=True)
    stage.repo, stage.port = repo.resolve(), server.server_port
    stage.owner = Client(server.server_port, (home / "token").read_text().strip())
    stage.get = lambda path, **more: stage.owner.call("GET", f"/api/rooms/{stage.room}/file?path={urllib.parse.quote(path)}"
                                                      + "".join(f"&{k}={v}" for k, v in more.items()))
    yield stage
    server.shutdown()
    server.server_close()


def test_a_file_of_the_folder_opens_by_relative_absolute_and_bare_name(site):
    for name in ("src/price.py", str(site.repo / "src" / "price.py"), "price.py"):
        status, body, _ = site.get(name, preview=1)
        assert status == 200 and body["kind"] == "code" and body["path"] == "src/price.py" and body["language"] == "python"
    status, data, reply = site.get("src/price.py", download="")
    assert data == b"a = 1\nb = 2\n" and reply.getheader("Content-Disposition").startswith("attachment")


def test_nothing_hidden_secret_or_outside_is_shown(site):
    refused = (".env", ".git/config", "server.pem", "way-out", "plain.txt", "../outside.txt", str(site.repo.parent / "outside.txt"),
               "src/../../outside.txt", "/etc/hosts", "")
    for name in refused:
        for more in ({}, {"preview": 1}):
            status, body, _ = site.get(name, **more)
            assert status in (403, 404) and body["error"]["code"] in ("not_shown", "not_found"), name
    status, body, _ = site.get("settings.py", preview=1)
    assert status == 200 and "hunter2" not in body["text"] and body["masked"] and body["held"]
    assert site.get("settings.py")[0] == 403 and site.get("settings.py", download=1)[0] == 403
    assert Client(site.port).call("GET", f"/api/rooms/{site.room}/file?path=src/price.py")[0] == 401


def test_only_documents_are_opened_and_nothing_that_could_start_something(site, monkeypatch):
    started, own = [], []
    monkeypatch.setattr(opening, "OPEN", "open")
    monkeypatch.setattr(opening, "_run", lambda *args: started.append(args) or 0 if args[0] == "open" else int(args[-1] not in own))
    for name, text in (("run.command", "#!/bin/sh"), ("page.html", "<script>"), ("tool.txt", "#!/bin/sh\n"), ("fake.pdf", "MZ"), ("macros.xlsm", "PK\x03\x04"), ("own.md", "# Hello")):
        (site.repo / name).write_text(text)
    own.append(str(site.repo / "own.md"))              # it names the program that opens it
    path, scopes, here, _ = routes.find("POST", "/api/open")
    assert scopes == ("web",) and here

    def asked(name, what="open"):
        call = routes.Call(None, site.core, Principal("web"), {"room": site.room, "path": name, "what": what})
        try:
            return bool(path(call))
        except Refused:
            return False
    assert asked("r.pdf") and asked("src/p.png") and asked("run.command", "finder")
    assert started == [("open", str(site.repo / "r.pdf")), ("open", str(site.repo / "src" / "p.png")), ("open", "-R", str(site.repo / "run.command"))]
    assert not any(asked(name) for name in ("run.command", "page.html", "tool.txt", "fake.pdf", "macros.xlsm", "own.md", "src/price.py", "../outside.txt"))
    assert not any(asked(name, "finder") for name in ("way-out", ".env", "../outside.txt", "/etc/hosts")) and len(started) == 3


def test_only_a_pdf_may_be_framed_and_the_frame_for_previews_cannot_reach_the_server(site):
    _, _, reply = site.get("r.pdf")
    policy = reply.getheader("Content-Security-Policy")
    assert reply.getheader("Content-Type") == "application/pdf" and reply.getheader("Content-Disposition").startswith("inline")
    assert "frame-ancestors 'self'" in policy and "sandbox" not in policy
    _, _, reply = site.get("src/p.png")
    assert reply.getheader("Content-Type") == "image/png" and "sandbox" in reply.getheader("Content-Security-Policy")
    assert site.get("r.pdf", download="")[2].getheader("Content-Disposition").startswith("attachment")
    client = Client(site.port)
    status, _, reply = client.call("GET", "/frame.html")
    policy = reply.getheader("Content-Security-Policy")
    assert status == 200 and "sandbox allow-scripts;" in policy and "allow-same-origin" not in policy
    assert "default-src 'none'" in policy and "connect-src 'none'" in policy and "form-action 'none'" in policy and "http" not in policy
    assert "setAttribute('sandbox', 'allow-scripts')" in (WEB / "parts" / "diagram.js").read_text()
    # Without an origin of its own, anything it still sent would arrive as "null" and without the cookie.
    assert site.owner.call("GET", "/api/state", Origin="null")[1]["error"]["code"] == "bad_origin"
    assert client.call("GET", "/api/state")[0] == 401 and client.call("GET", "/assets/../../server/http.py")[0] == 404
