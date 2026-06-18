from __future__ import annotations
import os
import json
import csv
from typing import List, Optional, Dict, Tuple, Any
from pathlib import Path

from .models import (
    KeyFrame, FrameType, VideoSegment, JumpScarePoint,
    FRAME_TYPE_LABELS
)


class VideoAnalyzer:
    def __init__(self):
        self._frame_type_aliases = self._build_aliases()

    def _build_aliases(self) -> Dict[str, FrameType]:
        aliases = {}
        for ft in FrameType:
            aliases[ft.value] = ft
            aliases[ft.value.replace('_', '')] = ft
        for ft, label in FRAME_TYPE_LABELS.items():
            aliases[label] = ft
            aliases[label.lower()] = ft
        return aliases

    def parse_frame_type(self, type_str: str) -> FrameType:
        type_str = type_str.strip().lower()
        if type_str in self._frame_type_aliases:
            return self._frame_type_aliases[type_str]
        return FrameType.CUSTOM

    def get_video_duration(self, video_path: str) -> Tuple[float, float]:
        try:
            import ffmpeg
            probe = ffmpeg.probe(video_path)
            video_stream = next(
                (stream for stream in probe['streams'] if stream['codec_type'] == 'video'),
                None
            )
            if video_stream:
                duration = float(video_stream.get('duration', probe.get('format', {}).get('duration', 0)))
                fps_str = video_stream.get('r_frame_rate', '24/1')
                if '/' in fps_str:
                    num, den = fps_str.split('/')
                    fps = float(num) / float(den) if float(den) != 0 else 24.0
                else:
                    fps = float(fps_str)
                return duration, fps
        except Exception:
            pass
        return 0.0, 24.0

    def load_keyframes_from_file(self, filepath: str) -> List[KeyFrame]:
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"关键帧文件不存在: {filepath}")

        keyframes: List[KeyFrame] = []

        if path.suffix == '.json':
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for item in data.get('keyframes', data if isinstance(data, list) else []):
                kf = self._dict_to_keyframe(item)
                if kf:
                    keyframes.append(kf)
        elif path.suffix in ['.csv', '.txt']:
            with open(path, 'r', encoding='utf-8') as f:
                if path.suffix == '.csv':
                    reader = csv.DictReader(f)
                    for row in reader:
                        kf = self._dict_to_keyframe(row)
                        if kf:
                            keyframes.append(kf)
                else:
                    for line_num, line in enumerate(f, 1):
                        line = line.strip()
                        if not line or line.startswith('#'):
                            continue
                        kf = self._parse_text_line(line, line_num)
                        if kf:
                            keyframes.append(kf)
        else:
            raise ValueError(f"不支持的关键帧文件格式: {path.suffix}")

        keyframes.sort(key=lambda k: k.timestamp)
        return keyframes

    def parse_keyframes_from_cli(self, keyframe_strs: List[str]) -> List[KeyFrame]:
        keyframes: List[KeyFrame] = []
        for line_num, kf_str in enumerate(keyframe_strs, 1):
            kf = self._parse_text_line(kf_str, line_num)
            if kf:
                keyframes.append(kf)
        keyframes.sort(key=lambda k: k.timestamp)
        return keyframes

    def _parse_text_line(self, line: str, line_num: int = 0) -> Optional[KeyFrame]:
        line = line.strip()
        if not line:
            return None

        parts = [p.strip() for p in line.split('|')]
        if len(parts) < 2:
            parts = [p.strip() for p in line.split(',')]

        try:
            timestamp = float(parts[0])
        except (ValueError, IndexError):
            print(f"警告: 第 {line_num} 行时间格式错误: {line}")
            return None

        frame_type = FrameType.CUSTOM
        description = ""
        intensity = 5.0
        dialogue = None
        is_jump_scare = False

        if len(parts) >= 2:
            frame_type = self.parse_frame_type(parts[1])
        if len(parts) >= 3:
            description = parts[2]
        if len(parts) >= 4:
            try:
                intensity = float(parts[3])
            except ValueError:
                pass
        if len(parts) >= 5:
            dialogue = parts[4] if parts[4] else None
        if len(parts) >= 6:
            is_jump_scare = parts[5].lower() in ['true', '1', 'yes', '是', '爆']

        return KeyFrame(
            timestamp=timestamp,
            frame_type=frame_type,
            description=description,
            intensity=intensity,
            dialogue=dialogue,
            is_jump_scare=is_jump_scare
        )

    def _dict_to_keyframe(self, data: Dict[str, Any]) -> Optional[KeyFrame]:
        try:
            timestamp = float(data.get('timestamp', data.get('time', 0)))
            frame_type_str = str(data.get('frame_type', data.get('type', 'custom')))
            frame_type = self.parse_frame_type(frame_type_str)

            return KeyFrame(
                timestamp=timestamp,
                frame_type=frame_type,
                description=str(data.get('description', data.get('desc', ''))),
                intensity=float(data.get('intensity', data.get('int', 5.0))),
                dialogue=data.get('dialogue', data.get('dlg', None)),
                is_jump_scare=bool(data.get('is_jump_scare', data.get('jumpscare', False)))
            )
        except Exception as e:
            print(f"警告: 解析关键帧数据失败: {e}")
            return None

    def build_video_segment(
        self,
        shot_id: str,
        video_path: str,
        keyframes: List[KeyFrame],
        start_time: float = 0.0,
        end_time: Optional[float] = None,
        fps: Optional[float] = None
    ) -> VideoSegment:
        video_duration, detected_fps = 0.0, 24.0

        if os.path.exists(video_path):
            video_duration, detected_fps = self.get_video_duration(video_path)

        actual_fps = fps if fps else detected_fps

        if end_time is None:
            if video_duration > 0:
                end_time = video_duration
            elif keyframes:
                end_time = max(kf.timestamp for kf in keyframes) + 2.0
            else:
                end_time = 10.0

        filtered_keyframes = [
            kf for kf in keyframes
            if start_time <= kf.timestamp <= end_time
        ]

        return VideoSegment(
            path=video_path,
            shot_id=shot_id,
            start_time=start_time,
            end_time=end_time,
            fps=actual_fps,
            keyframes=filtered_keyframes
        )

    def identify_jumpscares(self, segment: VideoSegment) -> List[JumpScarePoint]:
        jumpscares: List[JumpScarePoint] = []
        intensity_threshold = 7.0
        dialogue_window = 1.5

        for i, kf in enumerate(segment.keyframes):
            if kf.is_jump_scare or kf.intensity >= intensity_threshold:
                js_id = f"JS{len(jumpscares) + 1:03d}"

                nearby_frames = self._get_nearby_frames(segment.keyframes, kf, window=3.0)
                context_parts = [FRAME_TYPE_LABELS.get(nf.frame_type, nf.frame_type.value)
                                 for nf in nearby_frames if nf != kf]
                context = f"前后关键帧: {', '.join(context_parts)}" if context_parts else ""

                nearby_dialogues = []
                seen_dialogues = set()
                for nf in nearby_frames:
                    if abs(nf.timestamp - kf.timestamp) <= dialogue_window:
                        dlg_text = None
                        if nf.dialogue and nf != kf:
                            dlg_text = nf.dialogue
                        elif nf.frame_type == FrameType.SUBTITLE and nf != kf:
                            dlg_text = nf.dialogue or nf.description or "(字幕)"

                        if dlg_text:
                            dedupe_key = (round(nf.timestamp, 3), dlg_text)
                            if dedupe_key not in seen_dialogues:
                                seen_dialogues.add(dedupe_key)
                                nearby_dialogues.append({
                                    "time": nf.timestamp,
                                    "text": dlg_text,
                                    "frame_type": nf.frame_type.value,
                                    "offset": round(nf.timestamp - kf.timestamp, 3)
                                })

                jumpscares.append(JumpScarePoint(
                    id=js_id,
                    name=f"{FRAME_TYPE_LABELS.get(kf.frame_type, kf.frame_type.value)}@{kf.timestamp}s",
                    primary_frame=kf,
                    context=context,
                    nearby_dialogues=nearby_dialogues
                ))

        if not jumpscares:
            for i, kf in enumerate(segment.keyframes):
                if kf.frame_type in [FrameType.MONSTER_ENTER, FrameType.JUMP_CUT, FrameType.SILENCE_HIT]:
                    js_id = f"JS{len(jumpscares) + 1:03d}"

                    nearby_frames = self._get_nearby_frames(segment.keyframes, kf, window=3.0)
                    nearby_dialogues = []
                    seen_dialogues = set()
                    for nf in nearby_frames:
                        if abs(nf.timestamp - kf.timestamp) <= dialogue_window:
                            dlg_text = None
                            if nf.dialogue and nf != kf:
                                dlg_text = nf.dialogue
                            elif nf.frame_type == FrameType.SUBTITLE and nf != kf:
                                dlg_text = nf.dialogue or nf.description or "(字幕)"

                            if dlg_text:
                                dedupe_key = (round(nf.timestamp, 3), dlg_text)
                                if dedupe_key not in seen_dialogues:
                                    seen_dialogues.add(dedupe_key)
                                    nearby_dialogues.append({
                                        "time": nf.timestamp,
                                        "text": dlg_text,
                                        "frame_type": nf.frame_type.value,
                                        "offset": round(nf.timestamp - kf.timestamp, 3)
                                    })

                    jumpscares.append(JumpScarePoint(
                        id=js_id,
                        name=f"{FRAME_TYPE_LABELS.get(kf.frame_type, kf.frame_type.value)}@{kf.timestamp}s",
                        primary_frame=kf,
                        context="自动识别的潜在跳吓点",
                        nearby_dialogues=nearby_dialogues
                    ))

        return jumpscares

    def _get_nearby_frames(
        self,
        keyframes: List[KeyFrame],
        target: KeyFrame,
        window: float = 2.0
    ) -> List[KeyFrame]:
        return [
            kf for kf in keyframes
            if abs(kf.timestamp - target.timestamp) <= window and kf != target
        ]

    def print_timeline(self, segment: VideoSegment) -> None:
        from rich.console import Console
        from rich.table import Table

        console = Console()

        table = Table(
            title=f"[bold]镜头 {segment.shot_id} 时间轴[/bold] "
                  f"(时长: {segment.duration:.2f}s, 帧率: {segment.fps:.1f}fps)",
            show_lines=True
        )

        table.add_column("时间 (s)", justify="right", style="cyan", no_wrap=True)
        table.add_column("帧号", justify="right", style="dim")
        table.add_column("类型", style="magenta")
        table.add_column("描述", style="white")
        table.add_column("强度", justify="center")
        table.add_column("对白", style="yellow")
        table.add_column("爆点", justify="center", style="red")

        for kf in segment.keyframes:
            frame_num = int(kf.timestamp * segment.fps)
            intensity_bar = "█" * int(kf.intensity) + "░" * (10 - int(kf.intensity))
            frame_label = FRAME_TYPE_LABELS.get(kf.frame_type, kf.frame_type.value)
            is_js = "✓" if kf.is_jump_scare or kf.intensity >= 8 else ""

            table.add_row(
                f"{kf.timestamp:7.3f}",
                f"{frame_num}",
                frame_label,
                kf.description,
                intensity_bar,
                kf.dialogue or "",
                is_js
            )

        console.print(table)

    def export_timeline_json(self, segment: VideoSegment, output_path: str) -> None:
        data = {
            "shot_id": segment.shot_id,
            "video_path": segment.path,
            "duration": segment.duration,
            "fps": segment.fps,
            "keyframes": [kf.model_dump() for kf in segment.keyframes]
        }
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
