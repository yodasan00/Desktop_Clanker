"""Tests for YouTube music skills (yt-dlp + mpv) using mocks."""

import asyncio
import shutil
import subprocess

from clanker_core.skills.music import (
    MusicPlayer,
    MusicVolumeSkill,
    PlayMusicSkill,
    StopMusicSkill,
)
from clanker_core.skills.registry import SkillRegistry


class _FakePipeProc:
    def __init__(self) -> None:
        self._rc: int | None = None
        self.terminated = False
        self.stdout = None

    def poll(self) -> int | None:
        return self._rc

    def terminate(self) -> None:
        self.terminated = True
        self._rc = 0

    def kill(self) -> None:
        self._rc = -9

    def wait(self, _timeout: float | None = None) -> int:
        return 0


class _FakeYtDlpSearchProc:
    def __init__(self, stdout: bytes, returncode: int = 0) -> None:
        self._stdout = stdout
        self.returncode = returncode

    async def communicate(self):
        return self._stdout, b""


async def test_music_skills_play_volume_and_stop(monkeypatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    mpv_proc = _FakePipeProc()
    yt_pipe_proc = _FakePipeProc()

    async def fake_exec(*_args, **_kwargs):
        return _FakeYtDlpSearchProc(b"Cool Synthwave\nhttps://youtube.com/watch?v=abc\n")

    def fake_popen(cmd, **_kwargs):
        if "yt-dlp" in cmd[0]:
            return yt_pipe_proc
        return mpv_proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    player = MusicPlayer()
    registry = SkillRegistry()
    registry.register(PlayMusicSkill(player))
    registry.register(StopMusicSkill(player))
    registry.register(MusicVolumeSkill(player))

    vol_res = await registry.execute("set_music_volume", {"volume": 55})
    assert vol_res.ok is True
    assert vol_res.output["volume"] == 55

    play_res = await registry.execute("play_music", {"query": "synthwave"})
    assert play_res.ok is True
    assert play_res.output["playing"] == "Cool Synthwave"
    assert player.is_playing is True

    stop_res = await registry.execute("stop_music", {})
    assert stop_res.ok is True
    assert stop_res.output["stopped"] is True
    assert mpv_proc.terminated is True


async def test_music_skill_rejects_invalid_args_and_missing_binaries(monkeypatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    player = MusicPlayer()
    monkeypatch.setattr(player, "_resolve_bin", lambda _name: None)
    registry = SkillRegistry()
    registry.register(PlayMusicSkill(player))
    registry.register(MusicVolumeSkill(player))

    bad_vol = await registry.execute("set_music_volume", {"volume": 150})
    assert bad_vol.ok is False

    missing = await registry.execute("play_music", {"query": "lofi beats"})
    assert missing.ok is False
    assert "not found" in (missing.error or "")


def test_music_player_ipc_pause_resume(monkeypatch) -> None:
    player = MusicPlayer()
    sent: list[dict] = []
    monkeypatch.setattr(player, "_send_ipc", lambda payload: sent.append(payload))
    player._proc = _FakePipeProc()

    player.set_paused(True)
    player.set_volume(40)
    player.set_paused(False)

    assert sent == [
        {"command": ["set_property", "pause", True]},
        {"command": ["set_property", "volume", 40]},
        {"command": ["set_property", "pause", False]},
    ]
