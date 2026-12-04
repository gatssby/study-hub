import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
import fo_collect_aulas_index as collector

PREV = "https://a.map.azionedge.net/11111111-1111-1111-1111-111111111111/dlx/prev/master.m3u8?t=1"
PREV_RESIGNED = "https://a.map.azionedge.net/22222222-2222-2222-2222-222222222222/dlx/prev/master.m3u8?t=2"
NEXT = "https://a.map.azionedge.net/33333333-3333-3333-3333-333333333333/dlx/next/master.m3u8?t=3"


@pytest.fixture(autouse=True)
def offline_playlists(monkeypatch):
    # Never reach a CDN from tests; individual tests declare playlist durations.
    durations = {}
    monkeypatch.setattr(collector, "hls_playlist_seconds",
                        lambda url: durations.get(collector.canonical_media_url(url)))
    return durations


class Log:
    def __init__(self):
        self.lines = []

    def log(self, message):
        self.lines.append(message)


class Page:
    """Player frame keeps the previous lesson's stream for a few polls."""

    def __init__(self, contents):
        self.contents = list(contents)
        self.waits = 0

    @property
    def frames(self):
        body = self.contents[min(self.waits, len(self.contents) - 1)]
        return [SimpleNamespace(url="about:blank", content=lambda body=body: body)]

    def wait_for_timeout(self, value):
        self.waits += 1


def test_stale_previous_stream_is_skipped_until_player_switches():
    page = Page([f"video_url = '{PREV}'", f"video_url = '{PREV_RESIGNED}'", f"video_url = '{NEXT}'"])
    stale = collector.stale_stream_keys([PREV])
    got = collector.extract_video_stream_url(page, Log(), network_urls=[PREV_RESIGNED], stale_keys=stale)
    assert got == NEXT


def test_only_previous_stream_visible_returns_none_instead_of_wrong_lesson():
    page = Page([f"video_url = '{PREV}'"])
    log = Log()
    got = collector.extract_video_stream_url(page, log, network_urls=[PREV_RESIGNED],
                                             stale_keys=collector.stale_stream_keys([PREV]), timeout_s=1)
    assert got is None
    assert any("anterior" in line for line in log.lines)


def test_without_stale_keys_behaviour_is_unchanged():
    page = Page([f"video_url = '{PREV}'"])
    assert collector.extract_video_stream_url(page, Log(), network_urls=[]) == PREV


def test_collect_direct_videos_never_reuses_previous_lessons_stream(monkeypatch):
    items = [
        {"mediaType": "V", "itemId": "1", "dataVideo": "10", "title": "Aula 1"},
        {"mediaType": "V", "itemId": "2", "dataVideo": "20", "title": "Aula 2"},
    ]
    state = {"idVideo": "", "frame": ""}
    clicks = []

    def click(index):
        clicks.append(index)
        state["idVideo"] = items[index]["dataVideo"]
        # The second lesson's player never switches: its frame still holds lesson 1.
        state["frame"] = f"video_url = '{PREV}'"

    page = SimpleNamespace(wait_for_timeout=lambda value: None,
                           frames=[SimpleNamespace(url="", content=lambda: state["frame"])])
    monkeypatch.setattr(collector, "wait_for_video_items_stable", lambda *args: None)
    monkeypatch.setattr(collector, "list_video_item_paths", lambda body: [[0], [1]])
    monkeypatch.setattr(collector, "page_requires_login", lambda page: False)
    monkeypatch.setattr(collector, "resolve_descendant_path",
                        lambda body, path: SimpleNamespace(index=path[0], scroll_into_view_if_needed=lambda: None,
                                                           click=lambda i=path[0]: click(i)))
    monkeypatch.setattr(collector, "extract_item_info", lambda item: items[item.index])
    monkeypatch.setattr(collector, "read_current_video", lambda page: {"idVideo": state["idVideo"]})
    monkeypatch.setattr(collector, "collect_m3u8_urls_from_network", lambda page: ([], []))
    monkeypatch.setattr(collector, "wait_for_selected_video", lambda **kw: {
        "idVideo": state["idVideo"], "controleDuracao": "120", "nomeAula": kw["expected_title"]})
    monkeypatch.setattr(collector, "detach_network_listeners", lambda *args: None)
    monkeypatch.setattr(collector, "STREAM_SWITCH_TIMEOUT_S", 0.2)
    entries = []
    collector.collect_direct_videos(
        page=page, logger=Log(), body=object(), subject_group="Aulas Gerais > Biologia",
        course_url="https://example.invalid/course", captured_at="2026-12-04T00:00:00Z",
        entries=entries, seen_keys=set(), checkpoint_writer=lambda: None, limit=None)
    assert clicks == [0, 1]
    assert entries[0]["video_stream_url"] == PREV
    # Unknown stream is safe (ingest keeps the last known URL); a neighbour's stream is not.
    assert entries[1]["video_stream_url"] is None
    assert entries[1]["media_id"] == "20"


def test_previous_stream_under_a_new_locator_is_rejected_by_playlist_duration(offline_playlists):
    # The stale stream reappears with a different asset path, so URL keys miss it.
    other = "https://a.map.azionedge.net/44444444-4444-4444-4444-444444444444/dlx/prev-copy/master.m3u8?t=4"
    offline_playlists[collector.canonical_media_url(other)] = 2106.3
    offline_playlists[collector.canonical_media_url(NEXT)] = 1996.2
    page = Page([f"video_url = '{other}'", f"video_url = '{other}'", f"video_url = '{NEXT}'"])
    log = Log()
    got = collector.extract_video_stream_url(page, log, stale_keys=collector.stale_stream_keys([PREV]),
                                             expected_s=1996)
    assert got == NEXT
    assert any("duracao divergente" in line for line in log.lines)


def test_mismatched_stream_without_stale_keys_still_waits_and_then_returns_none(offline_playlists):
    offline_playlists[collector.canonical_media_url(PREV)] = 1690.8
    page = Page([f"video_url = '{PREV}'"])
    got = collector.extract_video_stream_url(page, Log(), expected_s=2224, timeout_s=0.2)
    assert got is None


def test_unreadable_playlist_or_unknown_duration_never_blocks_a_legitimate_stream(offline_playlists):
    page = Page([f"video_url = '{NEXT}'"])
    assert collector.extract_video_stream_url(page, Log(), expected_s=1996) == NEXT
    offline_playlists[collector.canonical_media_url(NEXT)] = 1997.9
    assert collector.extract_video_stream_url(page, Log(), expected_s=1996) == NEXT
    offline_playlists[collector.canonical_media_url(NEXT)] = 1700.0
    assert collector.extract_video_stream_url(page, Log(), expected_s=None) == NEXT


def test_replaced_video_with_new_duration_is_accepted(offline_playlists):
    # A legitimate re-upload changes both the player duration and the playlist.
    offline_playlists[collector.canonical_media_url(NEXT)] = 2400.4
    page = Page([f"video_url = '{NEXT}'"])
    assert collector.extract_video_stream_url(page, Log(), expected_s=2400) == NEXT


def test_hls_playlist_seconds_follows_master_to_variant(monkeypatch):
    bodies = {"https://cdn.invalid/a/master.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nlow/index.m3u8\n",
              "https://cdn.invalid/a/low/index.m3u8": "#EXTM3U\n#EXTINF:10.5,\na.ts\n#EXTINF:4.25,\nb.ts\n"}

    class Response:
        def __init__(self, body): self.body = body.encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return self.body[:n]

    def opener(url, timeout):
        if url not in bodies:
            raise OSError("404")
        return Response(bodies[url])
    monkeypatch.undo()  # restore the real probe replaced by the autouse fixture
    monkeypatch.setattr(collector, "urlopen", opener)
    assert collector.hls_playlist_seconds("https://cdn.invalid/a/master.m3u8") == 14.75
    assert collector.hls_playlist_seconds("https://cdn.invalid/missing.m3u8") is None
