"""YouTube audio playback controller and M5 skills (yt-dlp + mpv)."""

import asyncio
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

from pydantic import BaseModel, ConfigDict, Field

from clanker_core.skills.models import PermissionLevel, SkillResult

logger = logging.getLogger(__name__)


class PlayMusicArgs(BaseModel):
    """Arguments for PlayMusicSkill."""

    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=120)


class EmptyMusicArgs(BaseModel):
    """Empty argument model for stop/pause music skills."""

    model_config = ConfigDict(extra="forbid")


class VolumeArgs(BaseModel):
    """Arguments for MusicVolumeSkill."""

    model_config = ConfigDict(extra="forbid")
    volume: int = Field(ge=0, le=100)


class MusicPlayer:
    """Manages audio search (yt-dlp) and background playback (mpv) safely."""

    def __init__(
        self,
        ytdlp_bin: str = "yt-dlp",
        mpv_bin: str = "mpv",
        initial_volume: int = 70,
    ) -> None:
        self._ytdlp_bin = ytdlp_bin
        self._mpv_bin = mpv_bin
        self._volume = max(0, min(100, initial_volume))
        self._proc: subprocess.Popen[bytes] | None = None
        self._yt_proc: subprocess.Popen[bytes] | None = None
        self._current_title: str | None = None
        self._ipc_path = (
            rf"\\.\pipe\clanker_mpv_{os.getpid()}"
            if os.name == "nt"
            else f"/tmp/clanker_mpv_{os.getpid()}.sock"
        )

    @property
    def is_playing(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def current_title(self) -> str | None:
        return self._current_title

    @property
    def volume(self) -> int:
        return self._volume

    def set_volume(self, volume: int) -> int:
        self._volume = max(0, min(100, volume))
        if self.is_playing:
            self._send_ipc({"command": ["set_property", "volume", self._volume]})
        return self._volume

    def set_paused(self, paused: bool) -> None:
        """Pause or resume active mpv playback over IPC (best-effort)."""
        if self.is_playing:
            self._send_ipc({"command": ["set_property", "pause", paused]})

    def _send_ipc(self, payload: dict) -> None:
        line = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            if os.name == "nt":
                with open(self._ipc_path, "wb") as pipe:
                    pipe.write(line)
            else:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                    sock.settimeout(0.5)
                    sock.connect(self._ipc_path)
                    sock.sendall(line)
        except OSError:
            pass

    def _resolve_bin(self, name: str) -> str | None:
        if Path(name).exists():
            return name
        if name == "yt-dlp":
            for candidate in ("yt-dlp.exe", "yt-dlp"):
                venv_ytdlp = Path(sys.executable).parent / candidate
                if venv_ytdlp.exists():
                    return str(venv_ytdlp)
        found = shutil.which(name)
        if found is not None:
            return found
        if name == "yt-dlp":
            venv_ytdlp = Path(sys.executable).parent / "yt-dlp.exe"
            if venv_ytdlp.exists():
                return str(venv_ytdlp)
        if name == "mpv":
            win_mpv = Path("C:/Program Files/MPV Player/mpv.exe")
            if win_mpv.exists():
                return str(win_mpv)
        return None

    def _check_binaries(self) -> tuple[str | None, str | None, str | None]:
        ytdlp = self._resolve_bin(self._ytdlp_bin)
        if ytdlp is None:
            return None, None, f"'{self._ytdlp_bin}' not found. Install with `pip install .[music]`."
        mpv = self._resolve_bin(self._mpv_bin)
        if mpv is None:
            return None, None, f"'{self._mpv_bin}' not found on PATH. Install mpv to play audio."
        return ytdlp, mpv, None

    async def play_query(self, query: str) -> tuple[bool, str]:
        """Resolve *query* via yt-dlp and start mpv audio playback."""
        ytdlp, mpv, missing = self._check_binaries()
        if missing is not None or ytdlp is None or mpv is None:
            return False, missing or "Missing music binaries."

        await self.stop()

        search_proc = await asyncio.create_subprocess_exec(
            ytdlp,
            "--no-playlist",
            "--print",
            "title",
            "--print",
            "webpage_url",
            f"ytsearch1:{query}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(search_proc.communicate(), timeout=20.0)
        if search_proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip()
            return False, f"yt-dlp search failed: {err or search_proc.returncode}"

        lines = [ln.strip() for ln in stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        if len(lines) < 2:
            return False, f"No playable audio found for '{query}'."

        title, webpage_url = lines[0], lines[1]
        self._yt_proc = subprocess.Popen(
            [
                ytdlp,
                "--no-playlist",
                "--quiet",
                "--retries",
                "3",
                "-f",
                "bestaudio/best",
                "-o",
                "-",
                webpage_url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._proc = subprocess.Popen(
            [
                mpv,
                "--no-video",
                "--no-terminal",
                "--msg-level=all=error",
                f"--input-ipc-server={self._ipc_path}",
                f"--volume={self._volume}",
                "-",
            ],
            stdin=self._yt_proc.stdout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        if self._yt_proc.stdout is not None:
            self._yt_proc.stdout.close()
        await asyncio.sleep(1.5)
        if not self.is_playing:
            mpv_err = ""
            if self._proc.stderr is not None:
                mpv_err = self._proc.stderr.read().decode("utf-8", errors="replace").strip()
            await self.stop()
            return False, f"mpv exited early: {mpv_err or 'unknown error'}"
        self._current_title = title
        return True, title

    async def stop(self) -> bool:
        """Stop current music playback if active."""
        was_playing = self.is_playing
        for proc in (self._proc, self._yt_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    await asyncio.to_thread(proc.wait, 2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    await asyncio.to_thread(proc.wait, 2.0)
        self._proc = None
        self._yt_proc = None
        self._current_title = None
        return was_playing


class PlayMusicSkill:
    """Plays audio from YouTube matching a search query."""

    name = "play_music"
    description = "Search and play a song or audio from YouTube."
    permission = PermissionLevel.READ_ONLY
    args_model = PlayMusicArgs
    timeout_s = 25.0

    def __init__(self, player: MusicPlayer) -> None:
        self._player = player

    async def execute(self, args: PlayMusicArgs) -> SkillResult:
        ok, info = await self._player.play_query(args.query)
        if not ok:
            return SkillResult(ok=False, error=info)
        return SkillResult(ok=True, output={"playing": info, "volume": self._player.volume})


class StopMusicSkill:
    """Stops currently playing music."""

    name = "stop_music"
    description = "Stop the currently playing music."
    permission = PermissionLevel.READ_ONLY
    args_model = EmptyMusicArgs
    timeout_s = 5.0

    def __init__(self, player: MusicPlayer) -> None:
        self._player = player

    async def execute(self, args: EmptyMusicArgs) -> SkillResult:
        _ = args
        stopped = await self._player.stop()
        return SkillResult(ok=True, output={"stopped": stopped})


class MusicVolumeSkill:
    """Sets the music playback volume (0-100)."""

    name = "set_music_volume"
    description = "Set music volume between 0 and 100."
    permission = PermissionLevel.READ_ONLY
    args_model = VolumeArgs
    timeout_s = 5.0

    def __init__(self, player: MusicPlayer) -> None:
        self._player = player

    async def execute(self, args: VolumeArgs) -> SkillResult:
        new_vol = self._player.set_volume(args.volume)
        return SkillResult(ok=True, output={"volume": new_vol})
