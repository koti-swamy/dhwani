"""Finding out which song a file is, with made-up singing and made-up answers from the sites."""
import pytest

from test_catalogue import song
from test_scan import mp3

import catalogue
import identify
import importer
import lyrics
import soundmatch
import websearch

PREVIEW = soundmatch.preview
VERSE = [
    "nuvvu leni lokam lo nenu undalenu", "gaali paata padutunte gunde aagipoye", "vennela raani chirunavvu chudu",
    "mabbulanni karigi vaana kurisindi", "dooram ga unna daggara ayyavu", "kalalanni nijamai kanula mundu nilichayi",
]
CHORUS = "vennela vaana"
LENGTH = 200.0


def sing(*lines):
    words, at = [], 5.0
    for line in lines:
        for word in line.split():
            words.append((at, at + 0.3, word, 0.9))
            at += 0.4
        at += 2
    return words


WORDS = sing(CHORUS, *VERSE[:3], CHORUS, *VERSE[3:], CHORUS, CHORUS)


@pytest.fixture()
def sites(monkeypatch):
    """What each site answers; nothing real is asked."""
    answers = {"lyrics": [], "videos": [], "apple": [], "asked": []}

    def ask(term, *_):
        answers["asked"].append(term)
        return answers["lyrics"]

    monkeypatch.delenv("DHWANI_SEARCH_KEY", raising=False)
    monkeypatch.setattr(lyrics, "search", ask)
    monkeypatch.setattr(identify, "_videos", lambda term, most=5: answers["videos"])
    monkeypatch.setattr(soundmatch, "find", lambda path, videos: ([], []))
    monkeypatch.setattr(soundmatch, "fingerprint", lambda path: None)
    monkeypatch.setattr(soundmatch, "preview", lambda ours, url: 0.5)
    monkeypatch.setattr(catalogue, "_fetch", lambda term: answers["apple"])
    monkeypatch.setattr(importer, "_look_up", lambda vid: {**answers["videos"][0], "description": "Music: Mani Sharma\nSinger: Karthik"})
    return answers


def record(lines, title="Vennela Vaana"):
    return {"id": 1, "trackName": title, "artistName": "Karthik", "albumName": "Raghavendra", "duration": LENGTH, "plainLyrics": "\n".join(lines)}


def test_what_is_sung_again_is_the_likeliest_title():
    assert identify.phrases(WORDS)[0] == CHORUS
    assert identify.phrases(sing(*VERSE[:1])) == []


def test_lyrics_that_are_sung_prove_the_song(sites):
    sites["lyrics"] = [record([CHORUS, *VERSE])]
    group, sure = identify.decide(identify.by_singing(WORDS, LENGTH)[0])
    assert (sure, group[0].title, group[0].movie) == (identify.SURE, "Vennela Vaana", "Raghavendra")
    assert len(sites["asked"]) == 1  # no need to look further


def test_another_song_with_the_same_title_is_refused(sites):
    other = ["choopulu kalisina subhavela emito", "manasu palike mouna geetham", "sirimalle puvva needhi",
             "telusa manasa idi enati bandham", "priyatama neevachata kusalama", "yedalo gaanam pedave mounam"]
    sites["lyrics"] = [record(other)]
    matches, _ = identify.by_singing(WORDS, LENGTH)
    assert identify.decide(matches) == ([], identify.UNSURE)


def test_two_sources_that_agree_are_likely_and_one_is_unsure(sites):
    sites["videos"] = [{"id": "abcdefghij1", "title": "Vennela Vaana Video Song | Raghavendra", "duration": LENGTH}]
    assert identify.decide(identify.by_singing(WORDS, LENGTH)[0])[1] == identify.UNSURE
    sites["apple"] = [song("Vennela Vaana", "Raghavendra", "Karthik", LENGTH)]
    assert identify.decide(identify.by_singing(WORDS, LENGTH)[0])[1] == identify.LIKELY


def test_a_wrong_length_or_an_unsung_title_is_no_match(sites):
    sites["videos"] = [{"id": "abcdefghij1", "title": "Vennela Vaana", "duration": LENGTH + 60}, {"id": "abcdefghij2", "title": "Something Else", "duration": LENGTH}]
    assert identify.by_singing(WORDS, LENGTH)[0] == []


def test_two_equally_good_songs_are_never_sure():
    one, two = (identify.Match(t, "LRCLIB", facts={"words"}) for t in ("Vennela", "Gaali Paata"))
    assert identify.decide([one, two])[1] == identify.UNSURE


def test_a_site_that_is_down_does_not_stop_the_others(sites, monkeypatch):
    def down(*_):
        raise lyrics.LyricsUnavailable("offline")

    monkeypatch.setattr(lyrics, "search", down)
    sites["apple"] = [song("Vennela Vaana", "Raghavendra", "Karthik", LENGTH)]
    matches, problems = identify.by_singing(WORDS, LENGTH)
    assert matches and any("LRCLIB" in p for p in problems)


def test_a_file_with_no_name_is_found_and_left_as_it_is(sites, tmp_path, monkeypatch):
    path = mp3(tmp_path / "track 01.mp3", frames=7656)  # 200 s
    before = path.read_bytes()
    monkeypatch.setattr(identify, "listen", lambda *a: (WORDS, "Telugu"))
    sites["lyrics"] = [record([CHORUS, *VERSE])]
    sites["videos"] = [{"id": "abcdefghij1", "title": "Vennela Vaana Video Song | Raghavendra", "duration": LENGTH}]
    got = identify.identify(path)
    assert (got["how"], got["sure"]) == ("singing", identify.SURE)
    assert (got["details"]["title"], got["details"]["movie"], got["details"]["singer"]) == ("Vennela Vaana", "Raghavendra", "Karthik")
    assert path.read_bytes() == before


def test_a_song_nobody_knows_stays_unknown(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(identify, "listen", lambda *a: (WORDS, "Telugu"))
    got = identify.identify(mp3(tmp_path / "track 01.mp3"))
    assert (got["how"], got["sure"], got["details"]) == ("", identify.UNSURE, {})


def test_laughing_and_humming_are_no_titles():
    words = sing("ha ha ha", *VERSE[:2], "ha ha ha", "la la la", CHORUS, "la la la", CHORUS)
    assert identify.phrases(words) == [CHORUS]
    assert not identify.is_sung("Ha Ha Ha", "hahahahaha")


def test_a_guess_is_mentioned_but_not_given_as_the_answer(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(identify, "listen", lambda *a: (WORDS, "Telugu"))
    sites["apple"] = [song("Vennela Vaana", "Raghavendra", "Karthik", LENGTH)]
    got = identify.identify(mp3(tmp_path / "track 01.mp3", frames=7656))
    assert (got["sure"], got["details"], got["others"]) == (identify.UNSURE, {}, ["Vennela Vaana (Raghavendra, Apple)"])


def test_tamil_and_telugu_are_both_tried(monkeypatch, tmp_path):
    import faster_whisper
    import voice

    tried = []

    def hear(audio, code, model):
        tried.append(code)
        return [(0.0, 1.0, code, 0.8 if code == "te" else 0.5)]

    monkeypatch.setattr(faster_whisper, "decode_audio", lambda p: [])
    monkeypatch.setattr(voice, "get_model", lambda **k: None)
    monkeypatch.setattr(identify.align, "likely_languages", lambda a, m: ["ta"])
    monkeypatch.setattr(identify.hear, "listen", hear)
    assert identify.listen(tmp_path / "x.mp3", light=True)[1] == "Telugu" and tried == ["ta", "te"]
    assert identify.listen(tmp_path / "x.mp3", "Tamil", True)[1] == "Tamil" and tried[2:] == ["ta"]  # what the tags say is kept


def test_a_singles_own_name_is_not_its_film(sites):
    sites["lyrics"] = [{**record([CHORUS, *VERSE]), "albumName": "Vennela Vaana (Telugu)"}]
    assert identify.by_singing(WORDS, LENGTH)[0][0].movie == ""


@pytest.fixture()
def web(sites, monkeypatch):
    """A search service with one page."""
    page = {"title": "Vennela Vaana Lyrics | Raghavendra", "text": "\n".join(["Home", "Contact", CHORUS, *VERSE]), "asked": []}
    monkeypatch.setenv("DHWANI_SEARCH_KEY", "test")
    monkeypatch.setattr(websearch, "search", lambda line, language: page["asked"].append(line) or [{"title": page["title"], "url": "https://lyrics.example/1"}])
    monkeypatch.setattr(websearch, "read", lambda url: page["text"])
    return page


def test_a_page_with_the_lyrics_proves_the_song(web):
    group, sure = identify.decide(identify.by_singing(WORDS, LENGTH)[0])
    assert (sure, group[0].title, group[0].source) == (identify.SURE, "Vennela Vaana", "Web")
    assert len(web["asked"]) == 1


def test_a_page_whose_title_is_not_sung_is_only_likely(web):
    web["title"] = "Raghavendra All Songs Lyrics"
    assert identify.decide(identify.by_singing(WORDS, LENGTH)[0])[1] == identify.LIKELY


def test_a_page_with_other_lyrics_is_refused(web):
    web["text"] = "\n".join(["choopulu kalisina subhavela emito", "manasu palike mouna geetham", "sirimalle puvva needhi",
                             "telusa manasa idi enati bandham", "priyatama neevachata kusalama", "yedalo gaanam pedave mounam"] * 3)
    assert identify.by_singing(WORDS, LENGTH)[0] == [] and 1 < len(web["asked"]) <= identify.WEB_LINES


def test_the_web_is_not_searched_without_a_key_or_a_need(sites, web, monkeypatch):
    sites["lyrics"] = [record([CHORUS, *VERSE])]
    identify.by_singing(WORDS, LENGTH)
    monkeypatch.delenv("DHWANI_SEARCH_KEY")
    sites["lyrics"] = []
    assert any("DHWANI_SEARCH_KEY" in p for p in identify.by_singing(WORDS, LENGTH)[1]) and web["asked"] == []


def test_pages_at_home_are_never_opened(monkeypatch):
    import httpx

    monkeypatch.setattr(httpx.Client, "stream", lambda *a, **k: pytest.fail("a private page was opened"))
    for url in ("http://127.0.0.1:8000/", "http://192.168.1.1/", "http://localhost/", "http://[::1]/", "file:///C:/x.html"):
        assert websearch.read(url) == ""


def test_a_refused_key_is_explained(monkeypatch):
    import httpx

    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(401, request=httpx.Request("GET", websearch.API)))
    with pytest.raises(websearch.SearchUnavailable, match="DHWANI_SEARCH_KEY"):
        websearch.search("a line")


def test_the_text_of_a_page_keeps_its_lines_and_leaves_out_scripts():
    page = websearch._Text()
    page.feed("<head><title>x</title></head><script>var a</script><p>One <b>two</b><br>three</p>")
    assert [line for line in "".join(page.parts).split("\n") if line] == ["One two", "three"]


def tone(path, *notes, quality="128k"):
    """A song of notes, 1 s each, so that every part sounds different."""
    import os
    import subprocess

    import numpy as np

    at = np.arange(16000) / 16000
    sound = np.concatenate([sum(np.sin(2 * np.pi * at * note * k) / k for k in (1, 2, 3)) for note in notes])
    subprocess.run(
        [os.path.join(importer.ffmpeg_dir(), "ffmpeg"), "-v", "error", "-y", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", "-b:a", quality, str(path)],
        input=(sound * 8000).astype("<i2").tobytes(), check=True, timeout=60,
    )
    return path


def test_the_same_recording_is_told_from_another_one(tmp_path):
    import random

    notes = random.Random(2).choices(range(200, 2000, 37), k=120)
    ours = soundmatch.fingerprint(tone(tmp_path / "a.mp3", *notes))
    cut = soundmatch.fingerprint(tone(tmp_path / "b.mp3", *notes[4:], quality="32k"))
    other = soundmatch.fingerprint(tone(tmp_path / "c.mp3", *random.Random(3).choices(range(200, 2000, 37), k=120)))
    assert soundmatch.alike(ours, cut) > 0.9 and soundmatch.alike(ours, other) < 0.7  # plain notes are more alike than songs
    assert soundmatch.alike(ours, ours[:50]) == 0.0  # too short to tell


def test_downloads_are_deleted_and_stop_at_the_same_recording(tmp_path, monkeypatch):
    import numpy as np

    made = []

    def sound(video, folder):
        if video == "v1":
            raise RuntimeError("private video")
        file = folder / f"{video}.webm"
        file.write_bytes(b"x")
        made.append(file)
        return file

    monkeypatch.setattr(soundmatch, "_sound", sound)
    monkeypatch.setattr(soundmatch, "fingerprint", lambda p: np.zeros(1, "<u4"))
    monkeypatch.setattr(soundmatch, "alike", lambda a, b: 0.9)
    found, problems = soundmatch.find(tmp_path / "x.mp3", [{"id": f"v{n}"} for n in range(9)])
    assert [v["id"] for _, v in found] == ["v0", "v2"] and "private video" in problems[0]
    assert len(made) == 2 and not any(p.exists() or p.parent.exists() for p in made)


@pytest.mark.parametrize("score, sure", [(0.9, identify.SURE), (0.7, identify.LIKELY), (0.55, identify.UNSURE)])
def test_the_sound_decides_even_if_the_title_is_not_sung(sites, tmp_path, monkeypatch, score, sure):
    video = {"id": "abcdefghij1", "title": "Something Else | Raghavendra", "duration": LENGTH + 40}
    sites["videos"] = [video, {"id": "abcdefghij2", "title": "Whole film", "duration": 9000}]
    compared = []
    monkeypatch.setattr(soundmatch, "find", lambda path, videos: compared.extend(videos) or ([(score, video)], []))
    matches, problems = identify.by_singing(WORDS, LENGTH, "Telugu", tmp_path / "x.mp3")
    group, how = identify.decide(matches)
    assert how == sure and compared == [video]
    assert [m.title for m in group] == (["Something Else"] if score > 0.65 else []) and any("Sound" in p for p in problems) == (score < 0.65)


def test_sound_is_not_compared_if_lyrics_proved_the_song(sites, tmp_path, monkeypatch):
    monkeypatch.setattr(soundmatch, "find", lambda *a: pytest.fail("nothing left to find out"))
    sites["lyrics"] = [record([CHORUS, *VERSE])]
    assert identify.by_singing(WORDS, LENGTH, "Telugu", tmp_path / "x.mp3")[0]


SECRET = sing("cheppu naaku ee rahasyame", *VERSE, "cheppu naaku ee rahasyame")


def test_single_words_are_searched_without_their_telugu_ending():
    assert "rahasyam" in identify.title_words(SECRET, "Telugu") and "rahasyame" in identify.title_words(SECRET, "Tamil")
    assert len(identify.title_words(SECRET, "Telugu")) <= identify.MOST_WORDS


def test_a_title_of_one_word_is_proven_by_apples_preview(sites, tmp_path, monkeypatch):
    right = {**song("Rahasyam", "", "Kavin Lavari", LENGTH), "previewUrl": "right"}
    wrong = {**song("Rahasyam", "Old Film", "Someone", LENGTH + 1), "previewUrl": "wrong"}
    monkeypatch.setattr(catalogue, "_fetch", lambda term: [wrong, right] if term == "rahasyam" else [])
    monkeypatch.setattr(soundmatch, "preview", lambda ours, url: 0.98 if url == "right" else 0.55)
    monkeypatch.setattr(soundmatch, "find", lambda *a: pytest.fail("nothing needs to be downloaded"))
    sites["videos"] = [{"id": "abcdefghij1", "title": "Kavin Lavari - Rahasyam (Official Lyric Video)", "duration": LENGTH}]
    group, sure = identify.decide(identify.by_singing(SECRET, LENGTH, "Telugu", tmp_path / "x.mp3")[0])
    assert (sure, group[0].title, group[0].singer) == (identify.SURE, "Rahasyam", "Kavin Lavari")
    assert any(m.video == "abcdefghij1" for m in group)


def test_a_preview_of_another_recording_proves_nothing(sites, tmp_path):
    sites["apple"] = [{**song("Rahasyam", "", "Someone", LENGTH + 20), "previewUrl": "other"}]
    assert identify.decide(identify.by_singing(SECRET, LENGTH, "Telugu", tmp_path / "x.mp3")[0]) == ([], identify.UNSURE)


def test_only_apples_own_previews_are_opened(monkeypatch):
    import httpx

    monkeypatch.setattr(httpx, "get", lambda *a, **k: pytest.fail("another address was opened"))
    for url in ("", "http://a.apple.com/x", "https://apple.com.example/x", "https://192.168.1.1/x"):
        assert PREVIEW(None, url) == 0.0


def test_credits_of_small_releases():
    video = {"title": "Kavin Lavari, ozzie - Rahasyam (Official Lyric Video)", "description": "Vocals - Kavin Lavari & Sathvik\nMusic Production - ozzie & sathvik"}
    found = importer.describe(video)
    assert (found["title"], found["singer"], found["music_director"]) == ("Rahasyam", "Kavin Lavari, Sathvik", "ozzie, sathvik")
    assert importer.describe({"title": "x", "description": "Composition: Bhanu, Dhyan Dinesh"})["music_director"] == "Bhanu, Dhyan Dinesh"
    assert importer.describe({"title": "Orange - Nenu Nuvvantu", "description": "Singer: Karthik"})["title"] == "Orange - Nenu Nuvvantu"


def test_a_short_word_that_starts_its_lines_comes_before_longer_ones():
    words = sing("vedam veda vedanthanadam edo", "danartham ade manthram manthrartha", "eppudu marade edemaina gadipela") * 2
    assert identify.title_words(words, "Telugu")[0] in ("vedam", "danartham", "eppudu") and "vedam" in identify.title_words(words, "Telugu")[:3]


@pytest.mark.parametrize("first, second, expected", [
    ({"language": "ur", "words": []}, {"language": "hi", "words": VERSE}, "Hindi"),
    ({"language": "ur", "words": []}, {"language": "hi", "words": []}, "Urdu"),
    ({"language": "te", "words": VERSE}, None, "Telugu"),
])
def test_hindi_taken_for_urdu_is_heard_again(monkeypatch, tmp_path, first, second, expected):
    import joint

    monkeypatch.setattr(joint, "available", lambda: True)
    monkeypatch.setattr(joint, "listen", lambda path, language="": second if language == "Hindi" else first)
    assert identify.listen(tmp_path / "x.mp3")[1] == expected


def test_lyrical_is_no_part_of_a_title():
    assert importer.describe({"title": "FOMO – Lyrical | Kaaka | Thaman S", "description": ""})["title"] == "FOMO"


def test_an_album_that_is_no_film_is_not_given_as_one():
    video = {"title": "#GulabiSadi | Sanju Rathod", "channel": "Sanju Rathod SR", "description": "From Padigapulo Days"}
    match = lambda film, **more: identify.Match("Gulabi Sadi", "LRCLIB", film, "Sanju Rathod", album=True, facts={"words"}, **more)
    assert identify._film_of([match("Sanju Rathod SR")], video) == "" and identify._film_of([match("Best of 2024")], video) == ""
    assert identify._film_of([match("Padigapulo Days")], video) == "Padigapulo Days"
    named = identify.Match("Gulabi Sadi", "Apple", "Some Film", facts={"title"})
    assert identify._film_of([match("Sanju Rathod SR"), named], video) == "Some Film"


def test_a_hashtag_is_written_as_words():
    video = {"title": "#GulabiSadi ( गुलाबी साडी ) | Official #video", "description": "Singer/Lyrics/Composer - Sanju Rathod\nMusic Produced By - G-Spark"}
    found = importer.describe(video)
    assert (found["title"], found["singer"], found["music_director"]) == ("Gulabi Sadi", "Sanju Rathod", "Sanju Rathod")
    assert catalogue.names(video, "")[0] == "Gulabi Sadi"
    assert importer._clean_title("Vaasivaadi Tassadiyya (From Bangarraju)") == "Vaasivaadi Tassadiyya (From Bangarraju)"


def test_guests_named_in_the_title_are_singers():
    record = {**song("Vedam (feat. Anurag Kulkarni, Nutana Mohan & Anantha Sriram)", "", "Amit N Dasani", LENGTH)}
    details = catalogue._details(record)
    assert details["title"] == "Vedam" and importer.singers_in(details["artist"]) == ["Amit N Dasani", "Anurag Kulkarni", "Nutana Mohan"]


def test_the_composer_is_named_before_the_singers():
    entry = lambda artist, film="Aashiqui 2": {"title": "Tum Hi Ho", "movie": film, "artist": artist}
    find = lambda *entries: importer._first_named(list(entries), "Aashiqui 2", "Tum Hi Ho", "Arijit Singh")
    assert find(entry("Arijit Singh"), entry("Mithoon & Arijit Singh")) == "Mithoon"
    assert find(entry("Arijit Singh")) == find(entry("Arijit Singh & Mithoon")) == find(entry("Someone & Arijit Singh", "Other Film")) == ""


def test_the_title_is_spelled_as_apple_or_the_video_has_it(monkeypatch):
    monkeypatch.setattr(importer, "suggest", lambda info, chosen, patient: {**chosen, "singer": ""})
    title = lambda *found: identify.describe([identify.Match(t, source) for t, source in found], LENGTH, "Telugu")["title"]
    assert title(("Padigaapulo", "LRCLIB"), ("Padigapulo", "YouTube")) == "Padigapulo"
    assert title(("GulabiSadi", "YouTube"), ("Gulabi Sadi", "Apple")) == "Gulabi Sadi"
