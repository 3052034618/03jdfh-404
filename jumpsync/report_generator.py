from __future__ import annotations
import json
from typing import List, Dict, Any
from pathlib import Path

from .models import (
    VideoSegment, JumpScarePoint, SoundEffect,
    SilenceWindow, PreviewReport, KeyFrame,
    FRAME_TYPE_LABELS, SOUND_TYPE_LABELS
)


class ReportGenerator:
    def __init__(self):
        pass

    def generate_preview_report(
        self,
        segment: VideoSegment,
        jumpscares: List[JumpScarePoint],
        sounds: List[SoundEffect],
        silence_windows: List[SilenceWindow],
        adjustment_warnings: List[str]
    ) -> PreviewReport:
        timeline_summary = self._build_timeline_summary(segment, sounds, silence_windows)
        jumpscare_analysis = self._analyze_jumpscares(jumpscares)
        all_warnings = adjustment_warnings + self._collect_warnings(segment, jumpscares, sounds)
        overall_assessment = self._generate_overall_assessment(jumpscares, segment)

        return PreviewReport(
            shot_id=segment.shot_id,
            video_path=segment.path,
            duration=segment.duration,
            total_keyframes=len(segment.keyframes),
            total_jumpscares=len(jumpscares),
            total_sounds=len(sounds),
            jumpscare_analysis=jumpscare_analysis,
            timeline_summary=timeline_summary,
            warnings=all_warnings,
            overall_assessment=overall_assessment
        )

    def _build_timeline_summary(
        self,
        segment: VideoSegment,
        sounds: List[SoundEffect],
        silence_windows: List[SilenceWindow]
    ) -> List[Dict[str, Any]]:
        summary = []
        current_time = segment.start_time

        while current_time < segment.end_time:
            next_time = round(current_time + 1.0, 3)
            window_end = min(next_time, segment.end_time)

            frames_in_window = [
                kf for kf in segment.keyframes
                if current_time <= kf.timestamp < window_end
            ]
            sounds_in_window = [
                s for s in sounds
                if current_time <= s.actual_time < window_end
            ]
            silence_in_window = [
                sw for sw in silence_windows
                if sw.start < window_end and sw.end > current_time
            ]

            if frames_in_window or sounds_in_window or silence_in_window:
                entry = {
                    "time_window": f"{current_time:.1f}s - {window_end:.1f}s",
                    "keyframes": [
                        {
                            "time": kf.timestamp,
                            "type": FRAME_TYPE_LABELS.get(kf.frame_type, kf.frame_type.value),
                            "intensity": kf.intensity,
                            "description": kf.description
                        }
                        for kf in frames_in_window
                    ],
                    "sounds": [
                        {
                            "time": s.actual_time,
                            "name": s.name,
                            "type": SOUND_TYPE_LABELS.get(s.sound_type, s.sound_type.value),
                            "volume": s.max_volume
                        }
                        for s in sounds_in_window
                    ],
                    "silence": [
                        {"start": sw.start, "end": sw.end, "reason": sw.reason}
                        for sw in silence_in_window
                    ]
                }
                summary.append(entry)

            current_time = next_time

        return summary

    def _analyze_jumpscares(self, jumpscares: List[JumpScarePoint]) -> List[Dict[str, Any]]:
        analysis = []

        for js in jumpscares:
            visual_intensity = js.primary_frame.intensity
            sound_details = []
            max_lead_time = 0.0
            max_volume = 0.0
            has_dialogue_cover = False
            all_dialogues = js.get_all_dialogue_texts()
            dialogue_text = "\n".join(all_dialogues) if all_dialogues else None

            for sound in js.sounds:
                lead_time = js.get_sound_lead_time(sound)
                dialogue_conflict = js.has_dialogue_conflict(sound)
                if dialogue_conflict:
                    has_dialogue_cover = True
                max_lead_time = max(max_lead_time, abs(lead_time))
                max_volume = max(max_volume, sound.max_volume)

                sound_details.append({
                    "name": sound.name,
                    "type": SOUND_TYPE_LABELS.get(sound.sound_type, sound.sound_type.value),
                    "sound_time": sound.actual_time,
                    "visual_time": js.visual_time,
                    "lead_time": lead_time,
                    "max_volume": sound.max_volume,
                    "max_volume_time": sound.max_volume_time,
                    "duration": sound.duration,
                    "dialogue_cover": dialogue_conflict,
                    "anchor": sound.anchor_frame,
                    "offset": sound.offset
                })

            sound_count = len(js.sounds)
            sound_push_score = self._calculate_sound_push_score(
                sound_count, max_volume, max_lead_time
            )
            visual_score = visual_intensity
            dominant_type = self._determine_dominant_type(visual_score, sound_push_score)
            balance_ratio = self._calculate_balance_ratio(visual_score, sound_push_score)

            analysis.append({
                "id": js.id,
                "name": js.name,
                "visual_time": js.visual_time,
                "frame_type": FRAME_TYPE_LABELS.get(
                    js.primary_frame.frame_type,
                    js.primary_frame.frame_type.value
                ),
                "visual_intensity": visual_intensity,
                "visual_description": js.primary_frame.description,
                "dialogue": dialogue_text,
                "nearby_dialogues": js.nearby_dialogues,
                "sound_count": sound_count,
                "max_volume": max_volume,
                "max_lead_time": max_lead_time,
                "has_dialogue_cover": has_dialogue_cover,
                "sound_push_score": sound_push_score,
                "visual_score": visual_score,
                "dominant_type": dominant_type,
                "balance_ratio": balance_ratio,
                "sounds": sound_details,
                "context": js.context
            })

        return analysis

    def _calculate_sound_push_score(
        self,
        sound_count: int,
        max_volume: float,
        max_lead_time: float
    ) -> float:
        count_score = min(sound_count * 2.0, 10.0)
        volume_score = max_volume * 10.0
        lead_score = min(max_lead_time * 3.0, 10.0) if max_lead_time > 0.1 else 0

        total = (count_score * 0.3 + volume_score * 0.5 + lead_score * 0.2)
        return round(total, 2)

    def _determine_dominant_type(self, visual_score: float, sound_score: float) -> str:
        diff = abs(visual_score - sound_score)
        if diff < 1.5:
            return "balanced"
        elif sound_score > visual_score:
            return "sound_driven"
        else:
            return "visual_driven"

    def _calculate_balance_ratio(self, visual_score: float, sound_score: float) -> float:
        if sound_score == 0 and visual_score == 0:
            return 1.0
        if visual_score == 0:
            return 0.0
        if sound_score == 0:
            return float('inf')
        return round(sound_score / visual_score, 2)

    def _collect_warnings(
        self,
        segment: VideoSegment,
        jumpscares: List[JumpScarePoint],
        sounds: List[SoundEffect]
    ) -> List[str]:
        warnings = []

        if not jumpscares:
            warnings.append("未识别到跳吓点，请检查关键帧强度设置")

        if not sounds:
            warnings.append("未添加任何音效")

        for js in jumpscares:
            if not js.sounds:
                warnings.append(
                    f"跳吓点 {js.id} ({js.name}) 没有关联任何音效，"
                    f"可能是音效超出了 ±5s 关联窗口"
                )

            all_dialogues = js.get_all_dialogue_texts()
            if all_dialogues:
                for sound in js.sounds:
                    if js.has_dialogue_conflict(sound):
                        dlg_display = "' / '".join(all_dialogues)
                        warnings.append(
                            f"跳吓点 {js.id} 的音效 '{sound.name}' "
                            f"(峰值 {sound.max_volume_time:.3f}s) 可能覆盖对白: '{dlg_display}'"
                        )

        for i, js in enumerate(jumpscares):
            if i > 0:
                prev_js = jumpscares[i - 1]
                interval = js.visual_time - prev_js.visual_time
                if interval < 3.0:
                    warnings.append(
                        f"跳吓点 {prev_js.id} 和 {js.id} 间隔过短 "
                        f"({interval:.2f}s)，可能导致疲劳"
                    )

        sound_times = [s.actual_time for s in sounds]
        for i, t1 in enumerate(sound_times):
            for j, t2 in enumerate(sound_times[i + 1:], i + 1):
                if abs(t1 - t2) < 0.05:
                    warnings.append(
                        f"音效 '{sounds[i].name}' 和 '{sounds[j].name}' "
                        f"几乎同时触发 (差 {abs(t1 - t2):.3f}s)，可能相位抵消"
                    )

        return warnings

    def _generate_overall_assessment(
        self,
        jumpscares: List[JumpScarePoint],
        segment: VideoSegment
    ) -> str:
        if not jumpscares:
            return "本片段未检测到跳吓点"

        sound_driven = 0
        visual_driven = 0
        balanced = 0
        total_sound_push = 0.0
        total_visual = 0.0

        for js_analysis in self._analyze_jumpscares(jumpscares):
            dt = js_analysis["dominant_type"]
            if dt == "sound_driven":
                sound_driven += 1
            elif dt == "visual_driven":
                visual_driven += 1
            else:
                balanced += 1
            total_sound_push += js_analysis["sound_push_score"]
            total_visual += js_analysis["visual_score"]

        avg_sound = total_sound_push / len(jumpscares)
        avg_visual = total_visual / len(jumpscares)
        overall_ratio = total_sound_push / total_visual if total_visual > 0 else 0

        if overall_ratio > 1.5:
            overall_type = "声音主导"
            recommendation = "建议增强画面表现力，减少对声音硬推的依赖"
        elif overall_ratio < 0.7:
            overall_type = "画面主导"
            recommendation = "可适当增加声音设计，提升跳吓冲击感"
        else:
            overall_type = "音画平衡"
            recommendation = "音画配合良好，保持当前设计方向"

        density = len(jumpscares) / segment.duration * 60 if segment.duration > 0 else 0

        assessment = (
            f"镜头 {segment.shot_id} 共 {len(jumpscares)} 个跳吓点，"
            f"密度 {density:.1f} 次/分钟。\n"
            f"  类型分布: 声音主导 {sound_driven} 个，画面主导 {visual_driven} 个，"
            f"平衡 {balanced} 个\n"
            f"  平均画面强度: {avg_visual:.2f}/10\n"
            f"  平均声音推力: {avg_sound:.2f}/10\n"
            f"  整体倾向: {overall_type} (音画比 {overall_ratio:.2f})\n"
            f"  建议: {recommendation}"
        )

        return assessment

    def print_report(self, report: PreviewReport, detailed: bool = False) -> None:
        from rich.console import Console
        from rich.table import Table
        from rich.panel import Panel
        from rich.text import Text
        from rich import box

        console = Console()

        console.print()
        console.print(Panel.fit(
            Text.assemble(
                ("🎬 跳吓音画对点预演报告", "bold magenta"),
                "\n",
                (f"镜头 {report.shot_id}  |  时长 {report.duration:.2f}s", "dim")
            ),
            border_style="magenta"
        ))

        if report.warnings:
            warning_table = Table(
                title="[bold yellow]⚠️  警告[/bold yellow]",
                show_header=False,
                box=box.SIMPLE,
                border_style="yellow"
            )
            warning_table.add_column("warning", style="yellow")
            for w in report.warnings:
                warning_table.add_row(f"  • {w}")
            console.print(warning_table)

        console.print()
        console.print(Panel.fit(
            Text.assemble(
                ("📊 跳吓点分析", "bold cyan")
            ),
            border_style="cyan"
        ))

        for js in report.jumpscare_analysis:
            self._print_jumpscare_analysis(console, js, detailed)

        timeline_title = "⏱️  按秒时间轴摘要"
        if not detailed:
            timeline_title += " (仅显示有关键帧的秒)"

        console.print()
        console.print(Panel.fit(
            Text.assemble((timeline_title, "bold blue")),
            border_style="blue"
        ))

        self._print_timeline_summary(console, report.timeline_summary, detailed)

        console.print()
        console.print(Panel.fit(
            Text.assemble(
                ("🎯 整体评估", "bold green"),
                "\n",
                (report.overall_assessment, "white")
            ),
            border_style="green"
        ))

        console.print()
        summary_table = Table(show_header=False, box=box.HORIZONTALS)
        summary_table.add_column("key", style="dim")
        summary_table.add_column("value")
        summary_table.add_row("关键帧总数", str(report.total_keyframes))
        summary_table.add_row("跳吓点总数", str(report.total_jumpscares))
        summary_table.add_row("音效总数", str(report.total_sounds))
        summary_table.add_row("警告数量", str(len(report.warnings)))
        console.print(summary_table)

    def _print_jumpscare_analysis(
        self,
        console,
        js: Dict[str, Any],
        detailed: bool
    ) -> None:
        from rich.table import Table
        from rich.text import Text
        from rich import box

        dominant_colors = {
            "sound_driven": ("red", "🔊 声音主导"),
            "visual_driven": ("blue", "👁️  画面主导"),
            "balanced": ("green", "⚖️  音画平衡")
        }
        color, label = dominant_colors.get(js["dominant_type"], ("white", "未知"))

        header = Table(show_header=False, box=None, expand=True)
        header.add_column("a", width=12)
        header.add_column("b", ratio=1)

        header.add_row(
            Text(f"[{js['id']}]", style="bold magenta"),
            Text.assemble(
                (js['name'], "bold"),
                " @ ",
                (f"{js['visual_time']:.3f}s", "cyan")
            )
        )
        header.add_row(
            "",
            Text.assemble(
                (label, f"bold {color}"),
                "  音画比: ",
                (f"{js['balance_ratio']:.2f}", "yellow"),
                "  ",
                (f"画面{js['visual_score']:.1f}", "blue"),
                " / ",
                (f"声音{js['sound_push_score']:.1f}", "red")
            )
        )
        if js['dialogue']:
            header.add_row(
                "",
                Text.assemble(
                    ("💬 对白: ", "dim"),
                    (js['dialogue'], "italic yellow")
                )
            )
        if js.get('nearby_dialogues'):
            for nd in js['nearby_dialogues']:
                offset = nd.get('offset', 0)
                offset_str = f"{offset:+.3f}s"
                header.add_row(
                    "",
                    Text.assemble(
                        (f"  附近对白({offset_str}): ", "dim"),
                        (f"{nd.get('text', '')}", "italic bright_yellow")
                    )
                )

        console.print(header)

        if js['sounds']:
            sound_table = Table(
                show_lines=False,
                box=box.SIMPLE,
                pad_edge=False,
                padding=(0, 1)
            )
            sound_table.add_column("音效", style="magenta")
            sound_table.add_column("类型", style="dim")
            sound_table.add_column("触发时间", justify="right", style="cyan")
            sound_table.add_column("提前量", justify="right", style="yellow")
            sound_table.add_column("峰值时间", justify="right", style="red")
            sound_table.add_column("音量", justify="center")
            sound_table.add_column("覆盖对白", justify="center")

            for s in js['sounds']:
                lead_time = s['lead_time']
                if lead_time > 0:
                    lead_str = f"[green]+{lead_time:.3f}s[/green]"
                elif lead_time < 0:
                    lead_str = f"[red]{lead_time:.3f}s[/red]"
                else:
                    lead_str = "0.000s"

                volume_bar = "█" * int(s['max_volume'] * 10) + "░" * (10 - int(s['max_volume'] * 10))
                dialogue_cover = "⚠️" if s['dialogue_cover'] else ""

                anchor_info = f" → {s['anchor']}" if s['anchor'] and s['offset'] != 0 else ""

                sound_table.add_row(
                    s['name'] + anchor_info,
                    s['type'],
                    f"{s['sound_time']:.3f}s",
                    lead_str,
                    f"{s['max_volume_time']:.3f}s",
                    volume_bar,
                    dialogue_cover
                )

            console.print(sound_table)

        if detailed and js['context']:
            console.print(Text(f"  上下文: {js['context']}", style="dim"))

        console.print()

    def _print_timeline_summary(
        self,
        console,
        timeline: List[Dict[str, Any]],
        detailed: bool
    ) -> None:
        from rich.table import Table
        from rich.text import Text
        from rich import box

        table = Table(
            show_lines=False,
            box=box.SIMPLE,
            expand=True
        )
        table.add_column("时间窗口", style="cyan", no_wrap=True)
        table.add_column("画面", style="blue")
        table.add_column("声音", style="magenta")
        table.add_column("静默", style="yellow")

        for entry in timeline:
            has_content = bool(
                entry['keyframes'] or entry['sounds'] or entry['silence']
            )
            if not has_content and not detailed:
                continue

            frames_text = []
            for kf in entry['keyframes']:
                intensity_bar = "█" * int(kf['intensity']) + "░" * (10 - int(kf['intensity']))
                desc = f" - {kf['description']}" if kf['description'] else ""
                frames_text.append(
                    f"  [{kf['time']:.3f}s] {kf['type']}{desc} {intensity_bar}"
                )
            frames_str = "\n".join(frames_text) if frames_text else "—"

            sounds_text = []
            for s in entry['sounds']:
                volume_bar = "█" * int(s['volume'] * 10)
                sounds_text.append(
                    f"  [{s['time']:.3f}s] {s['name']} ({s['type']}) {volume_bar}"
                )
            sounds_str = "\n".join(sounds_text) if sounds_text else "—"

            silence_text = []
            for sw in entry['silence']:
                silence_text.append(
                    f"  [{sw['start']:.2f}-{sw['end']:.2f}s] {sw['reason']}"
                )
            silence_str = "\n".join(silence_text) if silence_text else "—"

            table.add_row(
                entry['time_window'],
                frames_str,
                sounds_str,
                silence_str
            )

        console.print(table)

    def export_report_json(
        self,
        report: PreviewReport,
        output_path: str
    ) -> None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, 'w', encoding='utf-8') as f:
            json.dump(report.model_dump(), f, ensure_ascii=False, indent=2)

    def export_report_text(
        self,
        report: PreviewReport,
        output_path: str,
        detailed: bool = False
    ) -> None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        lines = []

        lines.append("=" * 70)
        lines.append("跳吓音画对点预演报告")
        lines.append("=" * 70)
        lines.append(f"镜头: {report.shot_id}")
        lines.append(f"视频: {report.video_path}")
        lines.append(f"时长: {report.duration:.2f}s")
        lines.append(f"关键帧: {report.total_keyframes} 个")
        lines.append(f"跳吓点: {report.total_jumpscares} 个")
        lines.append(f"音效: {report.total_sounds} 个")
        lines.append("")

        if report.warnings:
            lines.append("[警告]")
            for w in report.warnings:
                lines.append(f"  - {w}")
            lines.append("")

        lines.append("-" * 70)
        lines.append("跳吓点详细分析")
        lines.append("-" * 70)

        for js in report.jumpscare_analysis:
            lines.append(f"\n[{js['id']}] {js['name']} @ {js['visual_time']:.3f}s")
            lines.append(f"  画面类型: {js['frame_type']}")
            lines.append(f"  画面强度: {js['visual_intensity']}/10")
            lines.append(f"  声音推力: {js['sound_push_score']:.2f}/10")
            lines.append(f"  主导类型: {js['dominant_type']}")
            lines.append(f"  音画比: {js['balance_ratio']:.2f}")
            if js['dialogue']:
                lines.append(f"  对白: {js['dialogue']}")

            if js['sounds']:
                lines.append(f"  音效列表 ({len(js['sounds'])} 个):")
                for s in js['sounds']:
                    lead_sign = "+" if s['lead_time'] > 0 else ""
                    dlg_cover = " [覆盖对白]" if s['dialogue_cover'] else ""
                    lines.append(
                        f"    - {s['name']} ({s['type']}): "
                        f"{s['sound_time']:.3f}s "
                        f"(提前{lead_sign}{s['lead_time']:.3f}s, "
                        f"峰值 {s['max_volume_time']:.3f}s, "
                        f"音量 {s['max_volume']:.1f}){dlg_cover}"
                    )

            if detailed and js['context']:
                lines.append(f"  上下文: {js['context']}")

        lines.append("\n" + "-" * 70)
        lines.append("整体评估")
        lines.append("-" * 70)
        lines.append(report.overall_assessment)

        with open(path, 'w', encoding='utf-8') as f:
            f.write("\n".join(lines))
