"""The music catalogue check, with made-up replies: the real catalogue is never asked."""
import pytest

import conftest  # noqa: F401  sets up the temporary library
import catalogue
import importer


def song(name, film="", artist="Some Singer", seconds=250, genre="Telugu", **more):
    album = f"{film} (Original Motion Picture Soundtrack)" if film else f"{name} - Single"
    return {"trackName": name, "collectionName": album, "artistName": artist, "trackTimeMillis": seconds * 1000,
            "primaryGenreName": genre, "releaseDate": "2004-09-10T12:00:00Z", **more}


@pytest.fixture()
def shelf(monkeypatch):
    records = []
    monkeypatch.setattr(catalogue, "_fetch", lambda term: records)
    return records


def test_details_are_corrected_when_enough_facts_agree(shelf):
    shelf.append(song("Koyilaa", "Rebel", "Karthik", 251))
    got = importer.suggest({"title": "Koyila Full Video Song | Telugu", "description": "Sung by Karthik", "duration": 250, "upload_date": "20150101"})
    assert got["confirmed"] and got["checked"] == importer.CONFIRMED
    assert (got["title"], got["movie"], got["artist"], got["release_date"]) == ("Koyilaa", "Rebel", "Karthik", "2004-09-10")


def test_same_name_in_two_films_is_left_to_the_user(shelf):
    shelf += [song("Keka", "Rebel", "A Singer", 247), song("Keka", "Pellikani Prasad", "B Singer", 252)]
    info = {"title": "Keka Video Song | Telugu", "duration": 250}
    got = importer.suggest(info)
    assert not got["confirmed"] and got["movie"] == "" and got["checked"] == importer.UNSURE
    assert {o["value"] for o in got["options"]["movie"]} == {"Rebel", "Pellikani Prasad"}
    assert importer.suggest({**info, "description": "Starring X. Singer: B Singer"})["movie"] == "Pellikani Prasad"


def test_one_agreeing_fact_is_not_enough(shelf):
    shelf.append(song("Chal Chal", "Parugu", seconds=900))
    assert importer.suggest({"title": "Chal Chal | Telugu", "duration": 250})["movie"] == ""


def test_a_fact_against_it_rules_a_song_out(shelf):
    shelf.append(song("Ratnamala", "Parasakthi", "GV Prakash", 250, "Tamil"))
    info = {"description": "GV Prakash. Parasakthi", "duration": 250}
    assert not importer.suggest({"title": "Ratnamala (Telugu)", **info})["confirmed"]
    assert not importer.suggest({"title": 'Ratnamala (From "Other Film")', **info})["confirmed"]
    assert importer.suggest({"title": "Ratnamala (Tamil)", **info})["confirmed"]


def test_remixes_are_not_mistaken_for_the_song(shelf):
    shelf.append(song("Garmi (Remix)", "Street Dancer 3D", "Badshah", 250, "Bollywood"))
    assert not importer.suggest({"title": "Garmi | Street Dancer 3D | Badshah", "duration": 250})["confirmed"]


def test_what_the_user_chose_is_kept(shelf):
    shelf.append(song("Koyila", "Rebel", "Karthik", 250))
    info = {"title": "Koyila | Telugu", "description": "Karthik", "duration": 250}
    got = importer.suggest(info, {"title": "My Koyila", "movie": ""})
    assert (got["title"], got["movie"]) == ("My Koyila", "")


def test_a_film_the_user_cleared_stays_empty():
    importer.get_conn.__globals__["init_db"]()
    with importer.get_conn() as conn:
        importer.enqueue("clearedfilm", {"title": "Song", "movie": ""}, reviewed=True)
        importer.enqueue("fromacsvrow", {"title": "Song", "movie": ""})
        kept = [importer.json.loads(r[0]) for r in conn.execute(
            "SELECT details FROM imports WHERE video_id IN ('clearedfilm', 'fromacsvrow') ORDER BY video_id")]
        conn.execute("DELETE FROM imports")
    assert kept == [{"title": "Song", "movie": "", "music_director": "", "singer": ""}, {"title": "Song"}]


def test_a_catalogue_failure_never_stops_a_song(monkeypatch):
    def down(term):
        raise catalogue.CatalogueUnavailable("offline")

    monkeypatch.setattr(catalogue, "_fetch", down)
    got = importer.suggest({"title": "Chakkani Bike Undi || Julayi Movie Song"})
    assert got["movie"] == "Julayi" and got["checked"] == importer.NO_CATALOGUE
    monkeypatch.setattr(catalogue, "_fetch", lambda term: [{"trackName": 5}])
    assert importer.suggest({"title": "Song"})["checked"] == importer.UNSURE


def test_only_downloads_wait_while_the_catalogue_is_busy(monkeypatch):
    replies, waits = [catalogue.CatalogueBusy("busy"), [song("A")]], []

    def fetch(term):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(catalogue, "_fetch", fetch)
    monkeypatch.setattr(catalogue.time, "sleep", waits.append)
    assert catalogue._search("A", patient=True) and waits == [20]
    replies.append(catalogue.CatalogueBusy("busy"))
    with pytest.raises(catalogue.CatalogueUnavailable):
        catalogue._search("A", patient=False)
    assert waits == [20]


def test_short_names_inside_other_words_are_not_artists():
    assert importer.guess_artist("Harivarasanam", "") == "Various Artists"
    assert importer.guess_artist("Song | DSP", "") == "Devi Sri Prasad"


def test_language_in_the_title_wins():
    assert importer.describe({"title": "Pesamale | Tamil Indie Pop", "tags": ["telugu"]})["language"] == "Tamil"


def test_composer_and_singer_are_read_separately():
    info = {"title": "Song", "description": "Music Label: Aditya Music\nMusic Director: DSP\nSingers : KARTHIK, Chitra & Mano\nMusic - https://x.y"}
    got = importer.describe(info)
    assert (got["music_director"], got["singer"], got["artist"]) == ("Devi Sri Prasad", "Karthik, Chitra, Mano", "Devi Sri Prasad")
    assert importer.find_people({"title": "Song | Sid Sriram"}) == ("", "Sid Sriram")
    assert importer.find_people({"title": "Song", "description": "Music on: T-Series\nVocals"}) == ("", "")


def test_the_composer_is_not_saved_as_the_singer(shelf):
    shelf.append(song("Muthumani", "Dorothy", "Ilaiyaraaja & Shweta Mohan", 299, "Tamil"))
    got = importer.suggest({"title": "Muthumani (Tamil) | Dorothy", "duration": 300})
    assert (got["music_director"], got["singer"], got["artist"]) == ("Ilaiyaraaja", "Shweta Mohan", "Ilaiyaraaja")


def test_a_composer_who_also_sings_is_kept_as_the_singer(shelf):
    shelf.append(song("Gulabi Sadi", artist="Sanju Rathod & G-Spark", genre="Marathi"))
    info = {"title": "Gulabi Sadi | Sanju Rathod | Marathi", "duration": 250, "description": "Music: Sanju Rathod\nSinger: Sanju Rathod"}
    assert importer.suggest(info)["singer"] == "Sanju Rathod"
    assert importer.suggest({**info, "description": "Music: Sanju Rathod"})["singer"] == "Sanju Rathod, G-Spark"


def test_a_film_songs_only_performer_is_its_singer(shelf):
    shelf.append(song("Ye Mera Jaha", "Kushi", "KK"))
    got = importer.suggest({"title": "Ye Mera Jaha | Kushi Telugu Movie", "duration": 250})
    assert (got["music_director"], got["singer"]) == ("", "KK")


@pytest.mark.parametrize(
    "credit, people",
    [
        ("SS Thaman", ["Thaman S"]), ("Thaman.S", ["Thaman S"]), ("Manisarma", ["Mani Sharma"]), ("MM Keeravani", ["M.M. Keeravani"]),
        ("Produced, Directed, Mixed by", []), ("Performed by Brodha V", ["Brodha V"]), ("Background Score: Sam C S", ["Sam C S"]),
        ("Sid Sriram - Chinmayi Sripada", ["Sid Sriram", "Chinmayi Sripada"]), ("Sachin - Jigar", ["Sachin-Jigar"]),
        ("Mastani & Jobin", ["Mastani", "Jobin"]), ("प्रतीक्षा", ["प्रतीक्षा"]),
    ],
)
def test_names_in_credits_are_tidied(credit, people):
    assert importer._people(credit) == people


def test_a_singer_is_not_mistaken_for_a_composer_with_a_similar_name():
    assert importer.guess_artist("Song | S.P. Balasubrahmanyam", "") == "S.P. Balasubrahmanyam"
    assert importer._performers("S.P. Balasubrahmanyam & K.S. Chithra", "") == ([], ["S.P. Balasubrahmanyam", "K.S. Chithra"])
    assert importer._performers("Ram Miriyala, Kasarla Shyam & Chorus", "Mickey J. Meyer")[1] == ["Ram Miriyala"]


def test_singers_are_read_without_a_colon():
    info = {"title": "Song", "description": "Sung by Shanmukha & Sunayana\nVideo : Edited, Transliterated by Someone"}
    assert importer.find_people(info) == ("", "Shanmukha, Sunayana")
    assert importer._people("Edited, Transliterated by Kuldeep, Maestro Ilaiyaraaja") == ["Edited", "Ilaiyaraaja"][1:]
