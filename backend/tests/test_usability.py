"""Behaviour the web app depends on."""

from services.retrieval import _memory_details


def test_model_sees_all_evidence_not_only_the_matched_passage():
    details = _memory_details(
        {
            "source_evidence": [{"excerpt": "I grew up in a village."}, {"excerpt": "In 1975 I came to Jaipur."}],
            "time_period": {"label": None, "start_year": 1975, "end_year": None},
        },
        [{"description": "Moved to Jaipur"}],
    )
    assert "In 1975 I came to Jaipur." in details
    assert "Moved to Jaipur" in details and "1975" in details


def test_recordings_and_voices_can_be_listed(test_env):
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    recs = client.get(f"/api/v1/recordings?profile_id={pid}", headers=auth_headers("user-1"))
    assert [r["recording_id"] for r in recs.json()["data"]] == [rid]
    assert client.get(f"/api/v1/voices?profile_id={pid}", headers=auth_headers("user-1")).json()["data"] == []
    denied = client.get(f"/api/v1/recordings?profile_id={pid}", headers=auth_headers("stranger"))
    assert denied.status_code == 403


def test_bare_year_from_the_model_does_not_reject_the_extraction():
    from schemas.common import ExtractedEventSchema

    assert ExtractedEventSchema(description="moved", date="1975").date is None
    assert str(ExtractedEventSchema(description="moved", date="1975-03-02").date) == "1975-03-02"


def test_year_comes_only_from_the_persons_own_words():
    from services.memory_extraction import stated_year

    assert stated_year([{"excerpt": "1975 में मैं जयपुर आया"}]) == 1975
    assert stated_year([{"excerpt": "from 1975 to 1980"}]) is None
    assert stated_year([{"excerpt": "a village"}]) is None


def test_quotation_does_not_include_the_memory_title():
    from services.retrieval import _spoken_words

    assert _spoken_words("First job. I sold books.", {"title": "First job"}) == "I sold books."


def test_a_spoken_question_is_transcribed_and_not_archived(test_env):
    from tests.conftest import auth_headers, create_profile_with_consent

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    url = f"/api/v1/chat/{pid}/transcribe"
    wav = _silent_wav()
    headers = {**auth_headers("user-1"), "Content-Type": "audio/wav"}
    assert client.post(url, content=b"not audio at all", headers=headers).status_code == 400
    assert client.post(url, content=wav, headers={**auth_headers("stranger"), "Content-Type": "audio/wav"}).status_code == 403
    res = client.post(url, content=wav, headers=headers)
    assert res.status_code == 200, res.text
    assert "text" in res.json()["data"]
    assert client.get(f"/api/v1/recordings?profile_id={pid}", headers=auth_headers("user-1")).json()["data"] == []


def test_portrait_is_private_and_removed_with_the_profile(test_env):
    from tests.conftest import auth_headers, create_profile_with_consent

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    url = f"/api/v1/profiles/{pid}/photo"
    owner = auth_headers("user-1")
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 64
    assert client.get(url, headers=owner).json()["data"]["photo_url"] is None
    assert client.post(url, content=b"<svg/>", headers={**owner, "Content-Type": "image/jpeg"}).status_code == 400
    assert client.post(url, content=jpeg, headers={**owner, "Content-Type": "image/jpeg"}).status_code == 200
    assert client.get(url, headers=owner).json()["data"]["photo_url"]
    assert client.get(url, headers=auth_headers("stranger")).status_code == 403
    assert client.delete(f"/api/v1/profiles/{pid}", headers=owner).status_code == 202
    storage = test_env["storage"]
    bucket = test_env["settings"].supabase_storage_bucket_recordings
    assert storage.object_exists(bucket, f"portraits/{pid}.jpg") is None


def _silent_wav() -> bytes:
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x00" * 16000)
    return buffer.getvalue()


def test_only_real_follow_ups_reuse_the_previous_question():
    from services.chat import _is_follow_up

    assert _is_follow_up("And then?")
    assert _is_follow_up("Why?")
    assert _is_follow_up("फिर क्या हुआ?")
    assert not _is_follow_up("zzzz qqqq mars spaceship")
    assert not _is_follow_up("Android phones, did he own one?")


def test_correcting_a_transcript_keeps_the_original(test_env):
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    headers = auth_headers("user-1")
    client.post(f"/api/v1/recordings/{rid}/transcribe", headers=headers, json={})
    url = f"/api/v1/recordings/{rid}/transcript"
    before = client.get(url, headers=headers).json()["data"]
    assert client.post(url, headers=headers, json={"text": "Corrected words."}).status_code == 201
    after = client.get(url, headers=headers).json()["data"]
    assert after["verbatim_transcript"] == "Corrected words."
    original = test_env["repo"].get_transcript(before["transcript_id"])
    assert original["verbatim_transcript"] == before["verbatim_transcript"]


def test_companion_chats_without_writing_to_the_archive_and_drops_unknown_sources(test_env):
    from services.sarvam_llm import LLMCompletionResult
    from tests.conftest import auth_headers, create_profile_with_consent

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    test_env["llm"].complete = lambda **_: LLMCompletionResult(
        content='{"answer": "Hello, have you eaten?", "evidence_ids": ["not-a-real-memory"]}', model="fake"
    )
    url = f"/api/v1/chat/{pid}/companion"
    body = {"message": "Hello", "generate_audio": False}
    reply = client.post(url, json=body, headers=auth_headers("user-1")).json()["data"]
    assert reply["answer"] == "Hello, have you eaten?"
    assert reply["from_memories"] is False and reply["memory_ids"] == []
    assert client.get(f"/api/v1/chat/{pid}/conversations", headers=auth_headers("user-1")).json()["data"] == []
    assert client.post(url, json=body, headers=auth_headers("stranger")).status_code == 403

    # A cloned voice is never used without permission to clone it.
    refused = client.post(url, json={"message": "Hello", "voice_profile_id": "v1"}, headers=auth_headers("user-1"))
    assert refused.status_code == 403


def test_the_family_list_carries_what_the_cards_show(test_env):
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    upload_test_recording(test_env, pid, "user-1")
    [card] = client.get("/api/v1/profiles", headers=auth_headers("user-1")).json()["data"]
    assert card["recording_count"] == 1 and card["last_recorded_at"]
    assert "description" in card


def test_companion_is_shown_how_the_person_talks(test_env):
    from services.sarvam_llm import LLMCompletionResult
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    test_env["repo"].create_transcript(
        {"recording_id": rid, "profile_id": pid, "version": 1, "verbatim_transcript": "अरे बेटा, सुनो तो ज़रा"}
    )
    prompts = []

    def reply(**kwargs):
        prompts.append(kwargs["user_prompt"])
        return LLMCompletionResult(content='{"answer": "हाँ बेटा", "evidence_ids": []}', model="fake")

    test_env["llm"].complete = reply
    client.post(f"/api/v1/chat/{pid}/companion", json={"message": "Hello", "generate_audio": False}, headers=auth_headers("user-1"))
    assert "अरे बेटा, सुनो तो ज़रा" in prompts[0].split("HOW_THEY_TALK:")[1]


def test_a_reply_is_spoken_only_to_the_person_who_asked(test_env):
    from services.sarvam_llm import LLMCompletionResult
    from tests.conftest import auth_headers, create_profile_with_consent

    client = test_env["client"]
    pid = create_profile_with_consent(client, "user-1")
    test_env["llm"].complete = lambda **_: LLMCompletionResult(content='{"answer": "Hello"}', model="fake")
    reply = client.post(f"/api/v1/chat/{pid}/companion", json={"message": "Hi"}, headers=auth_headers("user-1")).json()["data"]
    url = f"/api/v1/chat/{pid}/speech/{reply['speech_id']}"
    heard = client.get(url, headers=auth_headers("user-1"))
    assert heard.status_code == 200 and heard.content == (200).to_bytes(4, "little") + b"\x02\x00" * 100
    assert client.get(url, headers=auth_headers("stranger")).status_code == 403
    assert client.get(f"/api/v1/chat/{pid}/speech/nothing", headers=auth_headers("user-1")).status_code == 404


def test_transcripts_are_facts_once_approved_and_search_works_by_meaning(test_env):
    from services.stories import approved_stories
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client, repo = test_env["client"], test_env["repo"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    headers = auth_headers("user-1")
    client.post(f"/api/v1/recordings/{rid}/transcribe", headers=headers, json={})
    assert approved_stories(repo, pid) == []  # transcribed, not yet approved

    client.post(f"/api/v1/recordings/{rid}/extract-memories", headers=headers, json={})
    assert len(approved_stories(repo, pid)) == 1
    assert approved_stories(repo, pid, reviewed_only=True) == []

    memory = repo.list_memories(pid)[0][0]
    repo.update_memory(memory["memory_id"], {"verification_status": "verified"})
    test_env["embeddings"].vectors = lambda text: [1.0, 0.0]
    found = test_env["container"].retrieval.retrieve(profile_id=pid, query="no shared words at all")
    assert found.semantic and [c.memory_id for c in found.candidates] == [memory["memory_id"]]

    repo.update_memory(memory["memory_id"], {"verification_status": "rejected"})
    assert approved_stories(repo, pid) == []


def test_the_companion_mentions_being_an_ai_only_when_asked():
    from services.chat import _without_unasked_ai_talk

    reply = "मैं तुम्हारा दादा हूँ। मैं एक AI हूँ जिसे तुम्हारी रिकॉर्ड की गई यादों से बनाया गया है। तुम कैसे हो?"
    assert _without_unasked_ai_talk(reply, "आप कौन हो?") == "मैं तुम्हारा दादा हूँ। तुम कैसे हो?"
    for asked in ("क्या आप सच में दादा हो?", "Are you an AI?", "Are you really alive?"):
        assert _without_unasked_ai_talk(reply, asked) == reply


def test_small_talk_is_answered_but_real_questions_are_not():
    from services.small_talk import small_talk_reply

    for line in ["aap thik to hona?", "Hello!", "namaste ji", "kaise ho aap", "आप कैसे हैं?", "thank you so much", "who are you?", "good morning"]:
        assert small_talk_reply(line, "en-IN", "Dada"), line
    for line in ["how are you related to Ramesh?", "aapka bachpan kaisa tha", "what was your hometown", "who was your mother", "hello, where did they work?", "आपका बचपन कैसा था"]:
        assert small_talk_reply(line, "en-IN", "Dada") is None, line
    assert "ठीक" in small_talk_reply("kaise ho", "hi-IN", "दादा")


def test_canned_chat_replies_cover_all_10_languages():
    from services.chat import _insufficient_reply
    from services.small_talk import small_talk_reply

    codes = ["hi-IN", "en-IN", "bn-IN", "ta-IN", "te-IN", "mr-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN"]
    insufficient = {_insufficient_reply(code) for code in codes}
    greetings = {small_talk_reply("hello", code, "Dada") for code in codes}
    assert len(insufficient) == 10
    assert len(greetings) == 10
    assert all(greetings)


def test_chat_translates_when_llm_mirrors_wrong_script(test_env):
    from services.mayura import TranslationResult
    from services.sarvam_llm import LLMCompletionResult
    from tests.conftest import auth_headers, create_profile_with_consent, upload_test_recording

    client, repo = test_env["client"], test_env["repo"]
    pid = create_profile_with_consent(client, "user-1")
    rid = upload_test_recording(test_env, pid, "user-1")
    hdrs = auth_headers("user-1")
    client.post(f"/api/v1/recordings/{rid}/transcribe", headers=hdrs, json={})
    client.post(f"/api/v1/recordings/{rid}/extract-memories", headers=hdrs, json={})
    mem = repo.list_memories(pid)[0][0]
    repo.update_memory(mem["memory_id"], {"verification_status": "verified"})

    conv_id = client.post(
        f"/api/v1/chat/{pid}/conversations",
        headers=hdrs,
        json={"title": "Test", "response_language": "hi-IN"},
    ).json()["data"]["conversation_id"]

    # Simulate LLM echoing Bengali script despite response_language="hi-IN"
    test_env["llm"].complete = lambda **_: LLMCompletionResult(
        content=f'{{"answer": "দাদা ছোটবেলায় ক্রিকেট খেলতেন।", "language": "hi-IN", "evidence_ids": ["{mem["memory_id"]}"], "answer_status": "answered"}}',
        model="fake",
    )
    calls = []

    def fake_translate(text, **kwargs):
        calls.append((text, kwargs.get("target_language_code")))
        return TranslationResult(
            translated_text="दादा बचपन में क्रिकेट खेलते थे।",
            source_language_code=kwargs.get("source_language_code", "bn-IN"),
            target_language_code=kwargs.get("target_language_code", "hi-IN"),
            model="fake",
        )

    test_env["container"].retrieval.mayura.translate = fake_translate

    res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        headers=hdrs,
        json={"message": "দাদা ছোটবেলায় কী খেলতেন?", "response_language": "hi-IN", "generate_audio": False},
    )
    assert res.status_code == 200
    assert res.json()["data"]["answer"] == "दादा बचपन में क्रिकेट खेलते थे।"
    assert calls and calls[-1][1] == "hi-IN"

    # Dominant-script check: short Hindi quote inside an English answer must stay English.
    from services.chat import _dominant_script_language

    assert (
        _dominant_script_language(
            'DADA played cricket and football. As DADA recalled, "हम बचपन में क्रिकेट खेलते थे।"',
            default="en-IN",
        )
        == "en-IN"
    )
    assert _dominant_script_language("DADA ছোটবেলায় ক্রিকেট এবং ফুটবল খেলতেন।", default="hi-IN") == "bn-IN"


def test_companion_reply_never_carries_model_markup():
    from services.chat import _companion_payload

    good = '{"answer": "All well, child.", "evidence_ids": ["m1"]}'
    leaked = 'All well, child. ' + good + ' </arg_value> <|start_of_turn|> ' + good
    assert _companion_payload(leaked) == {"answer": "All well, child.", "evidence_ids": ["m1"]}
    assert _companion_payload("All well, child. <|start_of_turn|>")["answer"] == "All well, child."
    assert _companion_payload('{"answer": "All well, ch')["answer"] == "All well, ch"
    assert _companion_payload("All well, child.")["answer"] == "All well, child."
