#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

import click
from rich.console import Console

from .models import KeyFrame, SoundEffect, JumpScarePoint
from .video_analyzer import VideoAnalyzer
from .audio_engine import AudioEngine
from .report_generator import ReportGenerator

console = Console()


def _load_keyframes(
    analyzer: VideoAnalyzer,
    keyframe_files: List[str],
    keyframe_args: List[str]
) -> List[KeyFrame]:
    keyframes = []

    for kf_file in keyframe_files:
        try:
            kfs = analyzer.load_keyframes_from_file(kf_file)
            keyframes.extend(kfs)
            console.print(f"[dim]✓ 已加载关键帧文件: {kf_file} ({len(kfs)} 个)[/dim]")
        except Exception as e:
            console.print(f"[red]✗ 加载关键帧文件失败: {kf_file} - {e}[/red]")
            sys.exit(1)

    if keyframe_args:
        kfs = analyzer.parse_keyframes_from_cli(keyframe_args)
        keyframes.extend(kfs)
        console.print(f"[dim]✓ 已解析命令行关键帧: {len(kfs)} 个[/dim]")

    keyframes.sort(key=lambda k: k.timestamp)
    return keyframes


def _load_sounds(
    engine: AudioEngine,
    sound_files: List[str],
    sound_args: List[str]
) -> List[SoundEffect]:
    sounds = []

    for s_file in sound_files:
        try:
            ss = engine.load_sounds_from_file(s_file)
            sounds.extend(ss)
            console.print(f"[dim]✓ 已加载音效文件: {s_file} ({len(ss)} 个)[/dim]")
        except Exception as e:
            console.print(f"[red]✗ 加载音效文件失败: {s_file} - {e}[/red]")
            sys.exit(1)

    if sound_args:
        ss = engine.parse_sounds_from_cli(sound_args)
        sounds.extend(ss)
        console.print(f"[dim]✓ 已解析命令行音效: {len(ss)} 个[/dim]")

    sounds.sort(key=lambda s: s.actual_time)
    return sounds


@click.group()
@click.version_option(version='1.0.0', prog_name='jumpsync')
def cli():
    """🎬 跳吓音画对点工具 - 叙事恐怖游戏音频设计辅助工具

    用于快速校准跳吓爆点的音画同步，帮助音频设计师在版本迭代中判断：
    这次跳吓到底是画面吓人，还是声音把玩家硬推了一下。
    """
    pass


@cli.command()
@click.option('--shot', '-s', required=True, help='镜头编号，如 SC01_03')
@click.option('--video', '-v', 'video_path', required=True, help='视频片段路径')
@click.option('--keyframe', '-k', 'keyframe_files', multiple=True,
              help='关键帧文件路径 (.json/.csv/.txt)，可多次指定')
@click.option('--key', '-K', 'keyframe_args', multiple=True,
              help='直接传入关键帧: "时间|类型|描述|强度|对白|是否爆点"')
@click.option('--sound', '-S', 'sound_files', multiple=True,
              help='音效清单文件路径 (.json/.csv/.txt)，可多次指定')
@click.option('--add-sound', '-A', 'sound_args', multiple=True,
              help='直接传入音效: "名称|类型|基准时间|锚点|偏移|持续|音量|攻击时间"')
@click.option('--adjust', '-a', 'adjustments', multiple=True,
              help='调整指令，如 "提前 低频 1.5"、"放在 尖叫 怪物完全入画后 0.2"、"静默 3.0-5.0"')
@click.option('--start', 'start_time', type=float, default=0.0, help='片段起始时间（秒）')
@click.option('--end', 'end_time', type=float, default=None, help='片段结束时间（秒）')
@click.option('--fps', type=float, default=None, help='手动指定帧率')
@click.option('--show-timeline', is_flag=True, help='显示完整时间轴')
@click.option('--show-sounds', is_flag=True, help='显示音效时间轴')
@click.option('--detailed', '-d', is_flag=True, help='显示详细报告')
@click.option('--export-json', 'export_json', type=str, default=None,
              help='导出JSON报告到指定路径')
@click.option('--export-text', 'export_text', type=str, default=None,
              help='导出文本报告到指定路径')
@click.option('--export-timeline', 'export_timeline', type=str, default=None,
              help='导出时间轴JSON到指定路径')
def preview(
    shot, video_path, keyframe_files, keyframe_args,
    sound_files, sound_args, adjustments,
    start_time, end_time, fps,
    show_timeline, show_sounds, detailed,
    export_json, export_text, export_timeline
):
    """🎯 预演跳吓音画对点效果，生成分析报告

    指令语法:
    \b
      提前/延迟 <目标> <秒数>
          例: 提前 低频 1.5   # 低频隆隆声提前1.5秒
          例: delay scream 0.5
    \b
      放在/对齐 <目标> <锚点> [后 <秒数>]
          例: 放在 尖叫 怪物完全入画后 0.2   # 尖叫放在怪物完全入画后0.2秒
          例: align stinger monster_enter
    \b
      偏移 <目标> <秒数>
          例: 偏移 脚步声 -0.3
    \b
      静默 <开始>-<结束>
          例: 静默 2.0-4.5   # 2.0到4.5秒为静默窗口
    \b
      音量 <目标> <0-1>
          例: 音量 低频 0.8

    关键帧格式 (文本/命令行):
      时间|类型|描述|强度|对白|是否爆点
      例: 3.25|door_creak|门缓缓打开|6||true
          5.8|monster_full|怪物完全入画|9||true
          6.0|subtitle||5|"它在你身后..."|

    音效格式 (文本/命令行):
      名称|类型|基准时间|锚点|偏移|持续|音量|攻击时间
      例: 低频隆隆|low_rumble|5.0|monster_enter|-1.5|2.0|0.9|0.3
          尖叫|scream|5.8|monster_full|0.2|1.5|1.0|0.05
    """

    analyzer = VideoAnalyzer()
    engine = AudioEngine()
    reporter = ReportGenerator()

    console.print()
    console.print("[bold magenta]🎬 跳吓音画对点工具[/bold magenta]")
    console.print("[dim]====================================[/dim]")
    console.print()

    keyframes = _load_keyframes(analyzer, list(keyframe_files), list(keyframe_args))
    if not keyframes:
        console.print("[yellow]⚠️  未加载任何关键帧，将无法识别跳吓点[/yellow]")

    sounds = _load_sounds(engine, list(sound_files), list(sound_args))
    if not sounds:
        console.print("[yellow]⚠️  未加载任何音效，报告将只显示画面分析[/yellow]")

    console.print()

    segment = analyzer.build_video_segment(
        shot_id=shot,
        video_path=video_path,
        keyframes=keyframes,
        start_time=start_time,
        end_time=end_time,
        fps=fps
    )

    console.print(f"[cyan]📹 镜头 {segment.shot_id}[/cyan]")
    console.print(f"  视频: {segment.path}")
    console.print(f"  时长: {segment.duration:.2f}s, 帧率: {segment.fps:.1f}fps")
    console.print(f"  关键帧: {len(segment.keyframes)} 个")
    console.print()

    if show_timeline:
        analyzer.print_timeline(segment)
        console.print()

    jumpscares = analyzer.identify_jumpscares(segment)
    console.print(f"[cyan]👻 识别跳吓点: {len(jumpscares)} 个[/cyan]")
    for js in jumpscares:
        console.print(f"  {js.id}: {js.name}")
    console.print()

    parsed_commands = engine.parse_adjustment_commands(list(adjustments))
    if parsed_commands:
        console.print(f"[cyan]🎛️  应用调整指令: {len(parsed_commands)} 条[/cyan]")
        for cmd in parsed_commands:
            console.print(f"  → {cmd.command}")
        console.print()

        adjusted_sounds, silence_windows = engine.apply_adjustments(
            sounds, parsed_commands, segment.keyframes, jumpscares
        )
        sounds = adjusted_sounds
    else:
        silence_windows = []

    if show_sounds:
        engine.print_sound_timeline(sounds, silence_windows)
        console.print()

    final_sounds, adjustment_warnings = engine.apply_silence_windows(
        sounds, silence_windows
    )

    jumpscares = engine.associate_sounds_to_jumpscares(
        jumpscares, final_sounds, window=5.0
    )

    report = reporter.generate_preview_report(
        segment=segment,
        jumpscares=jumpscares,
        sounds=final_sounds,
        silence_windows=silence_windows,
        adjustment_warnings=adjustment_warnings
    )

    reporter.print_report(report, detailed=detailed)

    if export_timeline:
        try:
            analyzer.export_timeline_json(segment, export_timeline)
            console.print(f"[green]✓ 时间轴已导出: {export_timeline}[/green]")
        except Exception as e:
            console.print(f"[red]✗ 导出时间轴失败: {e}[/red]")

    if export_json:
        try:
            reporter.export_report_json(report, export_json)
            console.print(f"[green]✓ JSON报告已导出: {export_json}[/green]")
        except Exception as e:
            console.print(f"[red]✗ 导出JSON报告失败: {e}[/red]")

    if export_text:
        try:
            reporter.export_report_text(report, export_text, detailed=detailed)
            console.print(f"[green]✓ 文本报告已导出: {export_text}[/green]")
        except Exception as e:
            console.print(f"[red]✗ 导出文本报告失败: {e}[/red]")


@cli.command(name='list-frames')
def list_frame_types():
    """📋 列出支持的关键帧类型"""
    from .models import FRAME_TYPE_LABELS, FrameType

    console.print()
    console.print("[bold]支持的关键帧类型:[/bold]")
    console.print()

    for ft in FrameType:
        label = FRAME_TYPE_LABELS.get(ft, ft.value)
        console.print(f"  [cyan]{ft.value:15s}[/cyan]  {label}")

    console.print()
    console.print("[dim]可使用英文标识或中文标签，不区分大小写[/dim]")


@cli.command(name='list-sounds')
def list_sound_types():
    """🎵 列出支持的音效类型"""
    from .models import SOUND_TYPE_LABELS, SoundType

    console.print()
    console.print("[bold]支持的音效类型:[/bold]")
    console.print()

    for st in SoundType:
        label = SOUND_TYPE_LABELS.get(st, st.value)
        console.print(f"  [magenta]{st.value:15s}[/magenta]  {label}")

    console.print()
    console.print("[dim]可使用英文标识或中文标签，不区分大小写[/dim]")


@cli.command()
@click.option('--shot', '-s', default='SC01_01', help='镜头编号')
@click.option('--output-dir', '-o', default='examples', help='输出目录')
def generate_examples(shot, output_dir):
    """📝 生成示例配置文件"""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    kf_txt = out_path / f'{shot}_keyframes.txt'
    with open(kf_txt, 'w', encoding='utf-8') as f:
        f.write(f"# 镜头 {shot} 关键帧\n")
        f.write("# 格式: 时间|类型|描述|强度|对白|是否爆点\n")
        f.write("0.0|silence_hit|开场静默|3||\n")
        f.write("1.5|light_flicker|灯光闪烁|5||\n")
        f.write("2.3|door_creak|走廊尽头门响|6||\n")
        f.write("3.1|character_turn|主角回头|7||\n")
        f.write("3.8|monster_enter|怪物从阴影中出现|8||\n")
        f.write("4.5|monster_full|怪物完全入画|9||true\n")
        f.write("4.5|subtitle||5|\"它一直在这里...\"|\n")
        f.write("5.2|camera_shake|镜头剧烈震动|8||\n")
        f.write("6.0|jump_cut|跳切到空房间|7||true\n")

    sound_txt = out_path / f'{shot}_sounds.txt'
    with open(sound_txt, 'w', encoding='utf-8') as f:
        f.write(f"# 镜头 {shot} 音效清单\n")
        f.write("# 格式: 名称|类型|基准时间|锚点|偏移|持续|音量|攻击时间\n")
        f.write("环境低频|low_rumble|2.3|door_creak|-1.5|3.0|0.85|0.5\n")
        f.write("门轴响|door_sound|2.3||0|0.8|0.7|0.05\n")
        f.write("呼吸加速|breathing|3.1|character_turn|0|2.0|0.6|0.1\n")
        f.write("怪物嘶吼|stinger|4.5|monster_full|0|1.2|1.0|0.02\n")
        f.write("主角尖叫|scream|4.5|monster_full|0.2|1.5|0.95|0.05\n")
        f.write("镜头冲击|stinger|5.2|camera_shake|-0.1|0.5|0.8|0.01\n")
        f.write("瞬爆音|stinger|6.0|jump_cut|0|0.3|1.0|0.005\n")

    console.print(f"[green]✓ 已生成示例文件到 {out_path}[/green]")
    console.print(f"  关键帧: {kf_txt}")
    console.print(f"  音效: {sound_txt}")
    console.print()
    console.print("[cyan]使用示例:[/cyan]")
    console.print(f"  jumpsync preview -s {shot} -v path/to/video.mp4 \\")
    console.print(f"    -k {kf_txt} -S {sound_txt} \\")
    console.print(f'    -a "提前 低频 1.5" -a "放在 尖叫 怪物完全入画后 0.2" \\')
    console.print(f"    --show-timeline --detailed")


def main():
    try:
        cli()
    except KeyboardInterrupt:
        console.print("\n[yellow]操作已取消[/yellow]")
        sys.exit(130)
    except Exception as e:
        console.print(f"\n[red]错误: {e}[/red]")
        sys.exit(1)


if __name__ == '__main__':
    main()
