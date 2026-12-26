"""Interactive terminal CLI for testing Clanker M1 text conversation."""

import asyncio
import logging

from clanker_core.bus.event_bus import EventBus
from clanker_core.config.logging import configure_logging
from clanker_core.config.settings import (
    ClankerSettings,
    GeminiTier,
    PrivacyMode,
    ProviderPreference,
)
from clanker_core.memory.sqlite_repo import SQLiteMemoryRepository
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import LLMEventType, LLMProvider, ProviderError
from clanker_core.providers.gemini import GeminiLLMProvider
from clanker_core.providers.ollama import OllamaLLMProvider
from clanker_core.providers.openrouter import OpenRouterLLMProvider
from clanker_core.providers.router import AIRouter
from clanker_core.skills.builtin import ClockSkill, TimerSkill
from clanker_core.skills.music import (
    MusicPlayer,
    MusicVolumeSkill,
    PlayMusicSkill,
    StopMusicSkill,
)
from clanker_core.skills.registry import SkillRegistry

logger = logging.getLogger(__name__)


def build_default_skills(
    event_bus: EventBus,
    music_player: MusicPlayer | None = None,
    settings: ClankerSettings | None = None,
) -> tuple[SkillRegistry, MusicPlayer]:
    """Create the default M5 SkillRegistry with clock, timer, and music skills."""
    player = music_player or MusicPlayer(
        ytdlp_bin=settings.ytdlp_bin if settings else "yt-dlp",
        mpv_bin=settings.mpv_bin if settings else "mpv",
    )
    registry = SkillRegistry(event_bus=event_bus)
    registry.register(ClockSkill())
    registry.register(TimerSkill(event_bus=event_bus))
    registry.register(PlayMusicSkill(player))
    registry.register(StopMusicSkill(player))
    registry.register(MusicVolumeSkill(player))
    return registry, player


def build_orchestrator(
    settings: ClankerSettings,
    memory_repo: SQLiteMemoryRepository | None = None,
    skill_registry: SkillRegistry | None = None,
) -> tuple[ConversationOrchestrator, AIRouter]:
    """Construct providers, router, and orchestrator from *settings*."""
    cloud_providers: list[LLMProvider] = []
    if settings.has_gemini_key() and settings.gemini_api_key is not None:
        key = settings.gemini_api_key.get_secret_value()
        cloud_providers.append(
            GeminiLLMProvider(
                api_key=key,
                model=settings.gemini_model,
                timeout_s=settings.gemini_timeout_s,
                name="gemini",
            )
        )
        if (
            settings.gemini_fallback_model
            and settings.gemini_fallback_model != settings.gemini_model
        ):
            cloud_providers.append(
                GeminiLLMProvider(
                    api_key=key,
                    model=settings.gemini_fallback_model,
                    timeout_s=settings.gemini_timeout_s,
                    name="gemini_fallback",
                )
            )

    if settings.has_openrouter_key() and settings.openrouter_api_key is not None:
        cloud_providers.append(
            OpenRouterLLMProvider(
                api_key=settings.openrouter_api_key.get_secret_value(),
                model=settings.openrouter_model,
                base_url=settings.openrouter_base_url,
                timeout_s=settings.openrouter_timeout_s,
            )
        )

    ollama = OllamaLLMProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_s=settings.ollama_timeout_s,
    )

    router = AIRouter(
        cloud_providers=cloud_providers,
        local_provider=ollama,
        preference=settings.preferred_provider,
        circuit_threshold=settings.circuit_breaker_threshold,
        circuit_cooldown_s=settings.circuit_breaker_cooldown_s,
    )
    bus = EventBus()
    orchestrator = ConversationOrchestrator(
        router=router,
        event_bus=bus,
        privacy_mode=settings.privacy_mode,
        memory_repo=memory_repo,
        auto_memory_enabled=settings.auto_memory_enabled,
        skill_registry=skill_registry,
    )
    return orchestrator, router


def _handle_memory_command(
    text: str,
    repo: SQLiteMemoryRepository,
    orchestrator: ConversationOrchestrator,
) -> None:
    parts = text.split(maxsplit=3)
    sub = parts[1] if len(parts) > 1 else "list"
    if sub == "on":
        orchestrator.auto_memory_enabled = True
        print("[Auto-memory enabled]")
    elif sub == "off":
        orchestrator.auto_memory_enabled = False
        print("[Auto-memory disabled]")
    elif sub == "list":
        items = repo.list_memories(limit=20)
        if not items:
            print("[No stored memories]")
            return
        for item in items:
            print(f"  {item.id[:8]} | {item.category.value} | {item.sensitivity.value} | {item.content}")
    elif sub == "search" and len(parts) >= 3:
        query = " ".join(parts[2:])
        items = repo.search(query, limit=10)
        for item in items:
            print(f"  {item.id[:8]} | {item.content}")
        if not items:
            print("[No matching memories]")
    elif sub == "delete" and len(parts) >= 3:
        target = parts[2]
        matches = [m for m in repo.list_memories(limit=100) if m.id.startswith(target)]
        if len(matches) == 1 and repo.delete_memory(matches[0].id):
            print(f"[Deleted memory {matches[0].id[:8]}]")
        else:
            print("[Memory ID not found or ambiguous]")
    elif sub == "edit" and len(parts) >= 4:
        target, new_content = parts[2], parts[3]
        matches = [m for m in repo.list_memories(limit=100) if m.id.startswith(target)]
        if len(matches) == 1:
            try:
                repo.update_memory(matches[0].id, new_content)
                print(f"[Updated memory {matches[0].id[:8]}]")
            except ValueError as exc:
                print(f"[Rejected: {exc}]")
        else:
            print("[Memory ID not found or ambiguous]")
    else:
        print("[Usage: /memory <list|search <q>|edit <id> <text>|delete <id>|on|off>]")


async def run_terminal_chat(settings: ClankerSettings) -> None:
    """Run an interactive async terminal chat loop."""
    secrets: list[str] = []
    if settings.has_gemini_key() and settings.gemini_api_key is not None:
        secrets.append(settings.gemini_api_key.get_secret_value())
    if settings.has_openrouter_key() and settings.openrouter_api_key is not None:
        secrets.append(settings.openrouter_api_key.get_secret_value())
    configure_logging(level=settings.log_level, explicit_secrets=secrets)

    memory_repo = SQLiteMemoryRepository(settings.memory_db_path)
    bus = EventBus()
    skills, music_player = build_default_skills(bus, settings=settings)
    orchestrator, router = build_orchestrator(
        settings, memory_repo=memory_repo, skill_registry=skills
    )

    print("Clanker Terminal Chat")
    print(
        "Commands: /provider <auto|gemini|openrouter|ollama>, "
        "/privacy <strict_local|cloud_filtered|cloud_full>, "
        "/memory <list|search|edit|delete|on|off>, /play <song>, /stop, /volume <0-100>, "
        "/mood, /clear, /status, /quit"
    )
    if settings.has_gemini_key() and settings.gemini_tier == GeminiTier.FREE:
        print(
            "[Notice] Gemini is configured on FREE tier. Google may review/train on "
            "free-tier inputs; keep personal data minimal or switch to /privacy strict_local."
        )

    while True:
        try:
            user_input = await asyncio.to_thread(input, "\nYou> ")
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        text = user_input.strip()
        if not text:
            continue
        if text in ("/quit", "/exit"):
            break
        if text == "/clear":
            orchestrator.clear_history()
            print("[History cleared]")
            continue
        if text == "/mood":
            st = orchestrator.mood_manager.state
            print(
                f"[Mood] mood={st.mood.value} intensity={st.intensity:.2f} "
                f"energy={st.energy:.2f}"
            )
            continue
        if text == "/memory" or text.startswith("/memory "):
            _handle_memory_command(text, memory_repo, orchestrator)
            continue
        if text.startswith("/play "):
            query = text.split(maxsplit=1)[1].strip()
            res = await skills.execute("play_music", {"query": query})
            print(f"[Music: {res.output['playing']}]" if res.ok else f"[Music error: {res.error}]")
            continue
        if text == "/stop":
            res = await skills.execute("stop_music", {})
            print("[Music stopped]" if res.ok and res.output.get("stopped") else "[Nothing playing]")
            continue
        if text.startswith("/volume "):
            try:
                vol = int(text.split(maxsplit=1)[1].strip())
                res = await skills.execute("set_music_volume", {"volume": vol})
                print(f"[Volume: {res.output['volume']}]" if res.ok else f"[Volume error: {res.error}]")
            except ValueError:
                print("[Usage: /volume <0-100>]")
            continue
        if text == "/status":
            print(
                f"[Status] provider={router.preference.value} "
                f"privacy={orchestrator.privacy_mode.value} "
                f"history_msgs={len(orchestrator.history)}"
            )
            continue
        if text.startswith("/provider "):
            val = text.split(maxsplit=1)[1].strip()
            try:
                router.preference = ProviderPreference(val)
                print(f"[Provider set to {router.preference.value}]")
            except ValueError:
                print("[Invalid provider: use auto, gemini, openrouter, or ollama]")
            continue
        if text.startswith("/privacy "):
            val = text.split(maxsplit=1)[1].strip()
            try:
                orchestrator.privacy_mode = PrivacyMode(val)
                print(f"[Privacy mode set to {orchestrator.privacy_mode.value}]")
            except ValueError:
                print("[Invalid privacy mode: use strict_local, cloud_filtered, or cloud_full]")
            continue

        print("Clanker> ", end="", flush=True)
        try:
            async for event in orchestrator.handle_user_message(text):
                if event.type == LLMEventType.TOKEN:
                    print(event.text_delta, end="", flush=True)
            print()
        except ProviderError as exc:
            print(f"\n[Provider error: {exc}]")


def main() -> None:
    """CLI entrypoint."""
    settings = ClankerSettings()
    asyncio.run(run_terminal_chat(settings))


if __name__ == "__main__":
    main()
