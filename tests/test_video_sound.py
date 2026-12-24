"""Music that is asked for can be heard; any other video starts silent."""

import pytest

from actions.video_player import video_player


@pytest.mark.parametrize(
    ("asked", "muted"), [({}, True), ({"sound": True}, False), ({"sound": "no"}, True)]
)
def test_sound_only_when_it_is_asked_for(tmp_path, asked, muted):
    clip = tmp_path / "song.mp4"
    clip.write_bytes(b"x")
    shown = []

    class Player:
        def show_video(self, source, title, muted):
            shown.append(muted)

    answer = video_player({"source": str(clip), **asked}, player=Player())
    assert shown == [muted]
    assert ("muted" in answer) is muted
