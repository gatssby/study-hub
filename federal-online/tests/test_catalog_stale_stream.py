import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
import fo_collect_aulas_index as collector

PREV = "https://a.map.azionedge.net/11111111-1111-1111-1111-111111111111/dlx/prev/master.m3u8?t=1"
PREV_RESIGNED = "https://a.map.azionedge.net/22222222-2222-2222-2222-222222222222/dlx/prev/master.m3u8?t=2"
NEXT = "https://a.map.azionedge.net/33333333-3333-3333-3333-333333333333/dlx/next/master.m3u8?t=3"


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
