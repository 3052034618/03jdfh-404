from __future__ import annotations
import json
import re
from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path

from .models import (
    SoundEffect, SoundType, SilenceWindow, KeyFrame, FrameType,
    JumpScarePoint, AdjustmentCommand, SOUND_TYPE_LABELS, FRAME_TYPE_LABELS
)


class AudioEngine:
    def __init__(self):
        self._sound_type_aliases = self._build_sound_aliases()
        self._frame_type_aliases = self._build_frame_aliases()
        self._command_patterns = self._build_command_patterns()

    def _build_sound_aliases(self) -> Dict[str, SoundType]:
        aliases = {}
        for st in SoundType:
            aliases[st.value] = st
            aliases[st.value.replace('_', '')] = st
        for st, label in SOUND_TYPE_LABELS.items():
            aliases[label] = st
            aliases[label.lower()] = st
        aliases['rumble'] = SoundType.LOW_RUMBLE
        aliases['低频'] = SoundType.LOW_RUMBLE
        aliases['隆隆'] = SoundType.LOW_RUMBLE
        return aliases

    def _build_frame_aliases(self) -> Dict[str, FrameType]:
        aliases = {}
        for ft in FrameType:
            aliases[ft.value] = ft
            aliases[ft.value.replace('_', '')] = ft
        for ft, label in FRAME_TYPE_LABELS.items():
            aliases[label] = ft
            aliases[label.lower()] = ft
        aliases['怪物'] = FrameType.MONSTER_FULL
        aliases['回头'] = FrameType.CHARACTER_TURN
        aliases['门响'] = FrameType.DOOR_CREAK
        return aliases

    def _build_command_patterns(self) -> List[Tuple[re.Pattern, str]]:
        patterns = [
            (re.compile(r'(提前|advance|lead)\s+([\w\u4e00-\u9fa5]+)\s+(-?[\d.]+)\s*s?', re.I), 'advance'),
            (re.compile(r'(延迟|delay|postpone)\s+([\w\u4e00-\u9fa5]+)\s+(-?[\d.]+)\s*s?', re.I), 'delay'),
            (re.compile(
                r'(放在|对齐|align|set)\s+'
                r'([\w\u4e00-\u9fa5]+)\s+'
                r'(?:at|on|到|于)?\s*'
                r'([\w\u4e00-\u9fa5]+)'
                r'\s*(-?[\d.]+)?\s*s?',
                re.I
            ), 'set_offset'),
            (re.compile(r'(静默|silence|mute)\s+([\d.]+)\s*[~-]\s*([\d.]+)\s*s?', re.I), 'silence_range'),
            (re.compile(r'(音量|volume|max)\s+([\w\u4e00-\u9fa5]+)\s+([\d.]+)', re.I), 'max_volume'),
            (re.compile(r'(偏移|offset)\s+([\w\u4e00-\u9fa5]+)\s+(-?[\d.]+)\s*s?', re.I), 'set_offset_value'),
        ]
        return patterns

    @staticmethod
    def _split_anchor_and_direction(raw_anchor: str, raw_value: Optional[str]) -> Tuple[str, float]:
        DIRECTION_WORDS = ['前', 'before', '后', 'after']
        direction = 1.0
        anchor = raw_anchor.strip()
        value = float(raw_value) if raw_value else 0.0

        for dw in DIRECTION_WORDS:
            if anchor.endswith(dw):
                anchor = anchor[:-len(dw)].rstrip()
                if dw in ['前', 'before']:
                    direction = -1.0
                else:
                    direction = 1.0
                break

        value = value * direction
        return anchor, value

    def parse_sound_type(self, type_str: str) -> SoundType:
        type_str = type_str.strip().lower()
        if type_str in self._sound_type_aliases:
            return self._sound_type_aliases[type_str]
        return SoundType.CUSTOM

    def load_sounds_from_file(self, filepath: str) -> List[SoundEffect]:
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"音效清单文件不存在: {filepath}")

        sounds: List[SoundEffect] = []

        if path.suffix == '.json':
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for item in data.get('sounds', data if isinstance(data, list) else []):
                sound = self._dict_to_sound(item)
                if sound:
                    sounds.append(sound)
        elif path.suffix in ['.csv', '.txt']:
            with open(path, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    sound = self._parse_sound_line(line, line_num)
                    if sound:
                        sounds.append(sound)
        else:
            raise ValueError(f"不支持的音效文件格式: {path.suffix}")

        sounds.sort(key=lambda s: s.actual_time)
        return sounds

    def parse_sounds_from_cli(self, sound_strs: List[str]) -> List[SoundEffect]:
        sounds: List[SoundEffect] = []
        for line_num, s_str in enumerate(sound_strs, 1):
            sound = self._parse_sound_line(s_str, line_num)
            if sound:
                sounds.append(sound)
        sounds.sort(key=lambda s: s.actual_time)
        return sounds

    def _parse_sound_line(self, line: str, line_num: int = 0) -> Optional[SoundEffect]:
        parts = [p.strip() for p in line.split('|')]
        if len(parts) < 3:
            parts = [p.strip() for p in line.split(',')]

        try:
            name = parts[0]
            sound_type = self.parse_sound_type(parts[1]) if len(parts) >= 2 else SoundType.CUSTOM
            base_time = float(parts[2]) if len(parts) >= 3 else 0.0

            anchor_frame = None
            if len(parts) >= 4 and parts[3]:
                anchor_frame = self._normalize_frame_type(parts[3])

            offset = 0.0
            if len(parts) >= 5 and parts[4]:
                offset = float(parts[4])

            duration = 1.0
            if len(parts) >= 6 and parts[5]:
                duration = float(parts[5])

            max_volume = 1.0
            if len(parts) >= 7 and parts[6]:
                max_volume = float(parts[6])

            attack_time = 0.05
            if len(parts) >= 8 and parts[7]:
                attack_time = float(parts[7])

            return SoundEffect(
                name=name,
                sound_type=sound_type,
                base_time=base_time,
                anchor_frame=anchor_frame,
                offset=offset,
                duration=duration,
                max_volume=max_volume,
                attack_time=attack_time
            )
        except (ValueError, IndexError) as e:
            print(f"警告: 第 {line_num} 行音效格式错误: {line}, 错误: {e}")
            return None

    def _dict_to_sound(self, data: Dict[str, Any]) -> Optional[SoundEffect]:
        try:
            sound_type_str = str(data.get('sound_type', data.get('type', 'custom')))
            sound_type = self.parse_sound_type(sound_type_str)

            anchor_frame = data.get('anchor_frame', None)
            if anchor_frame:
                anchor_frame = self._normalize_frame_type(anchor_frame)

            return SoundEffect(
                name=str(data.get('name', 'unnamed')),
                sound_type=sound_type,
                base_time=float(data.get('base_time', data.get('time', 0))),
                anchor_frame=anchor_frame,
                offset=float(data.get('offset', 0.0)),
                duration=float(data.get('duration', 1.0)),
                max_volume=float(data.get('max_volume', data.get('volume', 1.0))),
                attack_time=float(data.get('attack_time', 0.05))
            )
        except Exception as e:
            print(f"警告: 解析音效数据失败: {e}")
            return None

    def _normalize_frame_type(self, type_str: str) -> str:
        type_str = type_str.strip().lower()
        if type_str in self._frame_type_aliases:
            return self._frame_type_aliases[type_str].value
        return type_str

    def parse_adjustment_commands(self, commands: List[str]) -> List[AdjustmentCommand]:
        parsed: List[AdjustmentCommand] = []
        for cmd_str in commands:
            cmd = self._parse_single_command(cmd_str)
            if cmd:
                parsed.append(cmd)
        return parsed

    def _parse_single_command(self, cmd_str: str) -> Optional[AdjustmentCommand]:
        cmd_str = cmd_str.strip()
        if not cmd_str:
            return None

        for pattern, action in self._command_patterns:
            match = pattern.match(cmd_str)
            if match:
                if action == 'advance':
                    target = match.group(2)
                    value = -float(match.group(3))
                    return AdjustmentCommand(
                        command=cmd_str,
                        action='advance',
                        target=target,
                        value=value
                    )
                elif action == 'delay':
                    target = match.group(2)
                    value = float(match.group(3))
                    return AdjustmentCommand(
                        command=cmd_str,
                        action='delay',
                        target=target,
                        value=value
                    )
                elif action == 'set_offset':
                    target = match.group(2)
                    raw_anchor = match.group(3)
                    raw_value = match.group(4)
                    anchor, value = self._split_anchor_and_direction(raw_anchor, raw_value)

                    return AdjustmentCommand(
                        command=cmd_str,
                        action='set_offset',
                        target=target,
                        value=value,
                        anchor=anchor
                    )
                elif action == 'silence_range':
                    start = float(match.group(2))
                    end = float(match.group(3))
                    return AdjustmentCommand(
                        command=cmd_str,
                        action='silence',
                        target=f"{start}-{end}",
                        value=end,
                        anchor=str(start)
                    )
                elif action == 'max_volume':
                    target = match.group(2)
                    value = float(match.group(3))
                    return AdjustmentCommand(
                        command=cmd_str,
                        action='max_volume',
                        target=target,
                        value=value
                    )
                elif action == 'set_offset_value':
                    target = match.group(2)
                    value = float(match.group(3))
                    return AdjustmentCommand(
                        command=cmd_str,
                        action='set_offset_value',
                        target=target,
                        value=value
                    )

        print(f"警告: 无法解析命令: {cmd_str}")
        return None

    def apply_adjustments(
        self,
        sounds: List[SoundEffect],
        commands: List[AdjustmentCommand],
        keyframes: List[KeyFrame],
        jumpscares: List[JumpScarePoint]
    ) -> Tuple[List[SoundEffect], List[SilenceWindow]]:
        adjusted_sounds = [s.model_copy() for s in sounds]
        silence_windows: List[SilenceWindow] = []

        frame_time_map = self._build_frame_time_map(keyframes)

        for cmd in commands:
            if cmd.action == 'silence':
                try:
                    start = float(cmd.anchor) if cmd.anchor else 0.0
                    end = cmd.value if cmd.value else start + 1.0
                    silence_windows.append(SilenceWindow(
                        start=start,
                        end=end,
                        reason="用户指定静默窗口",
                        priority=8
                    ))
                except (ValueError, TypeError):
                    pass
                continue

            target_sounds = self._find_target_sounds(adjusted_sounds, cmd.target)
            if not target_sounds:
                target_js = self._find_target_jumpscare(jumpscares, cmd.target)
                if target_js:
                    target_sounds = target_js.sounds
                else:
                    print(f"警告: 未找到目标音效或跳吓点: {cmd.target}")
                    continue

            for sound in target_sounds:
                if cmd.action in ['advance', 'delay', 'set_offset_value']:
                    sound.offset += cmd.value if cmd.value else 0.0
                elif cmd.action == 'set_offset' and cmd.anchor:
                    anchor_norm = self._normalize_frame_type(cmd.anchor)
                    anchor_time = self._get_anchor_time(cmd.anchor, frame_time_map, sound)
                    if anchor_time is not None:
                        sound.base_time = anchor_time
                        sound.offset = cmd.value if cmd.value else 0.0
                        sound.anchor_frame = anchor_norm
                elif cmd.action == 'max_volume' and cmd.value is not None:
                    sound.max_volume = min(1.0, max(0.0, cmd.value))

        silence_windows.sort(key=lambda s: s.start)
        adjusted_sounds.sort(key=lambda s: s.actual_time)

        return adjusted_sounds, silence_windows

    def _build_frame_time_map(self, keyframes: List[KeyFrame]) -> Dict[str, List[float]]:
        frame_map: Dict[str, List[float]] = {}
        for kf in keyframes:
            ft = kf.frame_type.value
            if ft not in frame_map:
                frame_map[ft] = []
            frame_map[ft].append(kf.timestamp)
        for times in frame_map.values():
            times.sort()
        return frame_map

    def _find_target_sounds(self, sounds: List[SoundEffect], target: str) -> List[SoundEffect]:
        target_lower = target.lower()
        matches: List[SoundEffect] = []

        target_type = None
        if target_lower in self._sound_type_aliases:
            target_type = self._sound_type_aliases[target_lower]

        for sound in sounds:
            if sound.name.lower() == target_lower:
                return [sound]
            if target_type and sound.sound_type == target_type:
                matches.append(sound)
            if target_lower in sound.name.lower():
                matches.append(sound)

        return matches

    def _find_target_jumpscare(
        self,
        jumpscares: List[JumpScarePoint],
        target: str
    ) -> Optional[JumpScarePoint]:
        target_lower = target.lower()
        for js in jumpscares:
            if js.id.lower() == target_lower:
                return js
            if target_lower in js.name.lower():
                return js
        return None

    def _get_anchor_time(
        self,
        anchor: str,
        frame_time_map: Dict[str, List[float]],
        sound: SoundEffect
    ) -> Optional[float]:
        anchor_norm = self._normalize_frame_type(anchor)

        if anchor_norm in frame_time_map and frame_time_map[anchor_norm]:
            times = frame_time_map[anchor_norm]
            for t in times:
                if t >= sound.base_time:
                    return t
            return times[-1]

        try:
            return float(anchor)
        except ValueError:
            return None

    def apply_silence_windows(
        self,
        sounds: List[SoundEffect],
        silence_windows: List[SilenceWindow]
    ) -> Tuple[List[SoundEffect], List[str]]:
        warnings: List[str] = []
        adjusted_sounds = []

        for sound in sounds:
            sound_start = sound.actual_time
            sound_end = sound.end_time
            sound_duration = sound_end - sound_start
            muted = False

            for sw in silence_windows:
                overlap_start = max(sound_start, sw.start)
                overlap_end = min(sound_end, sw.end)
                has_overlap = overlap_end > overlap_start

                if has_overlap:
                    overlap_duration = overlap_end - overlap_start

                    if sound_duration > 0 and overlap_duration / sound_duration > 0.5:
                        warnings.append(
                            f"音效 '{sound.name}' ({sound_start:.3f}s-{sound_end:.3f}s) "
                            f"被静默窗口 ({sw.start:.3f}s-{sw.end:.3f}s) 覆盖超过50%，已静音"
                        )
                        muted = True
                        break
                    else:
                        contains_window = (sound_start <= sw.start and sound_end >= sw.end)
                        if contains_window:
                            warnings.append(
                                f"音效 '{sound.name}' ({sound_start:.3f}s-{sound_end:.3f}s) "
                                f"跨越静默窗口 ({sw.start:.3f}s-{sw.end:.3f}s, {sw.reason})，"
                                f"重叠 {overlap_duration:.2f}s/{sound_duration:.2f}s"
                            )
                        else:
                            warnings.append(
                                f"音效 '{sound.name}' 与静默窗口部分重叠 "
                                f"({sw.reason}: {overlap_duration:.2f}s)"
                            )

            if not muted:
                adjusted_sounds.append(sound)

        return adjusted_sounds, warnings

    def associate_sounds_to_jumpscares(
        self,
        jumpscares: List[JumpScarePoint],
        sounds: List[SoundEffect],
        window: float = 5.0
    ) -> List[JumpScarePoint]:
        SOUND_RELEVANCE_WINDOW = {
            SoundType.LOW_RUMBLE: (-3.5, 0.5),
            SoundType.BREATHING: (-2.5, 1.5),
            SoundType.WHISPER: (-2.5, 1.0),
            SoundType.FOOTSTEPS: (-2.5, 1.5),
            SoundType.DOOR_SOUND: (-2.0, 1.0),
            SoundType.SCREAM: (-0.5, 2.0),
            SoundType.STINGER: (-0.8, 1.5),
            SoundType.SILENCE: (-3.0, 3.0),
            SoundType.CUSTOM: (-3.0, 3.0),
        }

        for js in jumpscares:
            js.sounds = []

        for js in jumpscares:
            js_time = js.visual_time
            js_frame_type = js.primary_frame.frame_type.value

            for sound in sounds:
                sound_time = sound.actual_time
                time_diff = sound_time - js_time

                sound_win = SOUND_RELEVANCE_WINDOW.get(
                    sound.sound_type,
                    SOUND_RELEVANCE_WINDOW[SoundType.CUSTOM]
                )
                min_offset, max_offset = sound_win

                if sound.anchor_frame and sound.anchor_frame != js_frame_type:
                    nearest_js = None
                    nearest_diff = float('inf')
                    for other_js in jumpscares:
                        if other_js.primary_frame.frame_type.value == sound.anchor_frame:
                            d = abs(sound.actual_time - other_js.visual_time)
                            if d < nearest_diff:
                                nearest_diff = d
                                nearest_js = other_js
                    if nearest_js and nearest_js.id != js.id:
                        continue

                in_window = min_offset <= time_diff <= max_offset
                if not in_window and abs(time_diff) > window:
                    continue

                if not in_window and sound.anchor_frame != js_frame_type:
                    continue

                if sound not in js.sounds:
                    js.sounds.append(sound)

        for js in jumpscares:
            js.sounds.sort(key=lambda s: s.actual_time)

        return jumpscares

    def print_sound_timeline(
        self,
        sounds: List[SoundEffect],
        silence_windows: List[SilenceWindow]
    ) -> None:
        from rich.console import Console
        from rich.table import Table

        console = Console()

        table = Table(
            title="[bold]音效时间轴[/bold]",
            show_lines=True
        )

        table.add_column("实际时间 (s)", justify="right", style="cyan")
        table.add_column("音效名称", style="magenta")
        table.add_column("类型", style="blue")
        table.add_column("偏移", justify="right", style="yellow")
        table.add_column("持续", justify="right")
        table.add_column("最大音量", justify="center")
        table.add_column("峰值时间", justify="right", style="red")

        for sound in sounds:
            offset_str = f"{sound.offset:+.3f}" if sound.offset != 0 else "0.000"
            volume_bar = "█" * int(sound.max_volume * 10) + "░" * (10 - int(sound.max_volume * 10))

            table.add_row(
                f"{sound.actual_time:7.3f}",
                sound.name,
                SOUND_TYPE_LABELS.get(sound.sound_type, sound.sound_type.value),
                offset_str,
                f"{sound.duration:.2f}s",
                volume_bar,
                f"{sound.max_volume_time:7.3f}"
            )

        console.print(table)

        if silence_windows:
            sw_table = Table(title="[bold]静默窗口[/bold]", show_header=True)
            sw_table.add_column("开始", style="dim")
            sw_table.add_column("结束", style="dim")
            sw_table.add_column("原因", style="yellow")
            sw_table.add_column("优先级", justify="center")
            for sw in silence_windows:
                sw_table.add_row(
                    f"{sw.start:.3f}s",
                    f"{sw.end:.3f}s",
                    sw.reason,
                    str(sw.priority)
                )
            console.print(sw_table)
