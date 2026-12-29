"""Documents become part of the story without being mistaken for the person's own speech."""
from __future__ import annotations

from core.cache import TTLCache
from tests.conftest import auth_headers, create_profile_with_consent
from services.document_ai import DocumentText, text_from_results
from services.redaction import HIDDEN, hide_numbers
from services.stories import approved_stories, stories_block

PNG = b"\x89PNG\r\n\x1a\n" + b"scan" * 20


class FakeDocumentAI:
    def __init__(self, text: str) -> None:
        self.text = text

    def read(self, data, **_):
        return DocumentText(text=self.text, pages=1, partial=False)


def test_numbers_are_hidden_but_years_and_dates_stay():
    text = "Born 14-03-1951, joined 1972. Aadhaar 1234 5678 9012, PAN ABCDE1234F, phone +91 98765 43210, A/C १२३४५६७८९०१."
    cleaned, count = hide_numbers(text)
    assert count == 4 or count == 5
    assert "14-03-1951" in cleaned and "1972" in cleaned
    for secret in ("9012", "ABCDE1234F", "43210", "१२३४५६७८९०१"):
        assert secret not in cleaned
    assert HIDDEN in cleaned


def test_reading_order_tables_and_pictures():
    result = text_from_results({"documents": [{"pages": [{"page_num": 1, "blocks": [
        {"text": "second", "reading_order": 2, "layout_tag": "paragraph"},
        {"text": "first", "reading_order": 1, "layout_tag": "section-title"},
        {"text": "a photo of a man", "reading_order": 3, "layout_tag": "image"},
        {"text": "<table><tr><td>Year</td><td>1972</td></tr></table>", "reading_order": 4, "layout_tag": "table"},
    ]}]}]})
    assert result.text == "first\nsecond\nYear  1972"


def test_document_is_read_reviewed_added_and_deleted(test_env):
    client, container = test_env["client"], test_env["container"]
    letter = "I joined the railway in 1972. My account is 123456789012."
    reader = FakeDocumentAI(letter)
    from workers.handlers import register_job_handlers

    register_job_handlers(
        runner=container.job_runner, repo=container.repo, storage=container.storage, saaras=container.saaras,
        document_ai=reader, llm=container.llm, extraction=container.extraction, voice_cloning=container.voice_cloning,
        bulbul=container.bulbul, deletion=container.deletion, settings=container.settings,
        cache=TTLCache(),
    )
    pid = create_profile_with_consent(client)
    headers = auth_headers("user-owner", {"Content-Type": "image/png"})
    url = f"/api/v1/documents?profile_id={pid}&author=about&language=en-IN&title=Old%20letter"

    assert client.post(url, content=b"GIF89a....", headers=headers).status_code == 415
    added = client.post(url, content=PNG, headers=headers)
    assert added.status_code == 202, added.text
    document = added.json()["data"]["document_id"]
    assert client.post(url, content=PNG, headers=headers).status_code == 409  # same file again

    text = client.get(f"/api/v1/recordings/{document}/transcript", headers=auth_headers("user-owner")).json()["data"]["verbatim_transcript"]
    assert "1972" in text and "123456789012" not in text

    # It is not audio: it stays out of the recordings list, the counts and the audio routes.
    assert client.get(f"/api/v1/recordings?profile_id={pid}", headers=auth_headers("user-owner")).json()["data"] == []
    assert client.get(f"/api/v1/recordings/{document}/audio-url", headers=auth_headers("user-owner")).status_code == 400
    assert container.repo.count_profile_recordings(pid) == 0
    assert client.get(f"/api/v1/documents?profile_id={pid}", headers=auth_headers("stranger")).status_code == 403

    made = client.post(f"/api/v1/recordings/{document}/extract-memories", json={}, headers=auth_headers("user-owner"))
    assert made.status_code == 202, made.text
    memories = client.get(f"/api/v1/memories?profile_id={pid}", headers=auth_headers("user-owner")).json()["data"]
    assert memories and all(m["verification_status"] == "needs_review" for m in memories)
    detail = client.get(f"/api/v1/memories/{memories[0]['memory_id']}", headers=auth_headers("user-owner")).json()["data"]
    assert detail["source_document"]["author"] == "about"
    sources = client.get(f"/api/v1/memories/{memories[0]['memory_id']}/sources", headers=auth_headers("user-owner")).json()["data"]
    assert sources["audio_url"] is None

    block = stories_block(approved_stories(container.repo, pid))
    assert "FROM A DOCUMENT" in block and "NOT their words" in block
    assert container.chat._their_own_words(pid) == ""

    # Its words are fixed once they are part of the story.
    changed = client.post(f"/api/v1/recordings/{document}/transcript", json={"text": "other"}, headers=auth_headers("user-owner"))
    assert changed.status_code == 409

    removed = client.delete(f"/api/v1/documents/{document}", headers=auth_headers("user-owner"))
    assert removed.status_code == 202, removed.text
    assert client.get(f"/api/v1/memories?profile_id={pid}", headers=auth_headers("user-owner")).json()["data"] == []


def test_lines_a_first_pass_missed_are_found():
    from types import SimpleNamespace as NS

    from services.memory_extraction import unused_sentences

    items = [NS(source_evidence=[NS(excerpt="I joined the railway in 1972.")])]
    text = "Dear child,\nI joined the railway in 1972. Our home was then in Jaipur.\nNana"
    assert unused_sentences(text, items) == "Our home was then in Jaipur."

