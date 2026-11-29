"""Speaker and microphone control through WirePlumber's wpctl."""

import asyncio
import re

SPEAKER = "@DEFAULT_AUDIO_SINK@"
MICROPHONE = "@DEFAULT_AUDIO_SOURCE@"

_VOLUME = re.compile(r"Volume:\s*(\d+(?:\.\d+)?)(\s*\[MUTED\])?")


def parse_volume(output):
    match = _VOLUME.search(output)
    if not match:
        raise ValueError(f"unexpected wpctl output: {output!r}")
    return float(match.group(1)), match.group(2) is not None


async def _wpctl(*args):
    process = await asyncio.create_subprocess_exec(
        "wpctl", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    output, error = await process.communicate()
    if process.returncode:
        raise OSError(f"wpctl {args[0]} failed: {error.decode().strip()}")
    return output.decode()


class Audio:
    async def state(self):
        volume, muted = parse_volume(await _wpctl("get-volume", SPEAKER))
        try:
            _, mic_muted = parse_volume(await _wpctl("get-volume", MICROPHONE))
        except OSError:
            mic_muted = None  # no microphone connected
        return {"volume": volume, "muted": muted, "mic_muted": mic_muted}

    async def set_volume(self, level):
        level = min(max(float(level), 0.0), 1.0)
        await _wpctl("set-volume", SPEAKER, f"{level:.2f}")
        # Raising the slider on a muted laptop should be audible, as on a phone.
        if level > 0:
            await _wpctl("set-mute", SPEAKER, "0")

    async def toggle_mute(self):
        await _wpctl("set-mute", SPEAKER, "toggle")

    async def toggle_mic_mute(self):
        await _wpctl("set-mute", MICROPHONE, "toggle")
