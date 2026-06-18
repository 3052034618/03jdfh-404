from __future__ import annotations
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator


class FrameType(str, Enum):
    DOOR_CREAK = "door_creak"
    CHARACTER_TURN = "character_turn"
    MONSTER_ENTER = "monster_enter"
    MONSTER_FULL = "monster_full"
    SUBTITLE = "subtitle"
    LIGHT_FLICKER = "light_flicker"
    CAMERA_SHAKE = "camera_shake"
    SILENCE_HIT = "silence_hit"
    JUMP_CUT = "jump_cut"
    CUSTOM = "custom"


class SoundType(str, Enum):
    LOW_RUMBLE = "low_rumble"
    SCREAM = "scream"
    STINGER = "stinger"
    DOOR_SOUND = "door_sound"
    FOOTSTEPS = "footsteps"
    BREATHING = "breathing"
    WHISPER = "whisper"
    SILENCE = "silence"
    CUSTOM = "custom"


class KeyFrame(BaseModel):
    timestamp: float = Field(..., ge=0, description="关键帧时间点（秒）")
    frame_type: FrameType = Field(..., description="关键帧类型")
    description: str = Field("", description="关键帧描述")
    intensity: float = Field(1.0, ge=0, le=10, description="画面强度评分 0-10")
    dialogue: Optional[str] = Field(None, description="该时间点的剧情对白")
    is_jump_scare: bool = Field(False, description="是否为跳吓爆点")

    @field_validator('timestamp')
    @classmethod
    def round_timestamp(cls, v: float) -> float:
        return round(v, 3)


class SoundEffect(BaseModel):
    name: str = Field(..., description="音效名称")
    sound_type: SoundType = Field(..., description="音效类型")
    base_time: float = Field(..., ge=0, description="基准时间点（秒），通常对齐某个关键帧")
    anchor_frame: Optional[str] = Field(None, description="锚定的关键帧类型，用于相对定位")
    offset: float = Field(0.0, description="相对于锚点的偏移量（秒），负数为提前，正数为延迟")
    duration: float = Field(1.0, ge=0, description="音效持续时间（秒）")
    max_volume: float = Field(1.0, ge=0, le=1, description="最大音量 0-1")
    volume_curve: str = Field("sudden", description="音量曲线：sudden/attack/decay/sustain")
    attack_time: float = Field(0.05, ge=0, description="音量攻击时间（秒）")
    tags: List[str] = Field(default_factory=list, description="标签，用于分类")

    @property
    def actual_time(self) -> float:
        return round(self.base_time + self.offset, 3)

    @property
    def max_volume_time(self) -> float:
        return round(self.actual_time + self.attack_time, 3)

    @property
    def end_time(self) -> float:
        return round(self.actual_time + self.duration, 3)


class SilenceWindow(BaseModel):
    start: float = Field(..., ge=0, description="静默窗口开始时间（秒）")
    end: float = Field(..., ge=0, description="静默窗口结束时间（秒）")
    reason: str = Field("", description="静默原因，如 '对白保护'、'心理暗示期'")
    priority: int = Field(1, ge=1, le=10, description="优先级，高优先级会覆盖低优先级音效")

    @field_validator('end')
    @classmethod
    def end_after_start(cls, v: float, info) -> float:
        if v <= info.data['start']:
            raise ValueError("结束时间必须大于开始时间")
        return v


class VideoSegment(BaseModel):
    path: str = Field(..., description="视频文件路径")
    shot_id: str = Field(..., description="镜头编号")
    start_time: float = Field(0.0, ge=0, description="片段起始时间（秒）")
    end_time: float = Field(..., gt=0, description="片段结束时间（秒）")
    fps: float = Field(24.0, gt=0, description="帧率")
    keyframes: List[KeyFrame] = Field(default_factory=list)

    @property
    def duration(self) -> float:
        return round(self.end_time - self.start_time, 3)


class JumpScarePoint(BaseModel):
    id: str = Field(..., description="跳吓点编号")
    name: str = Field(..., description="跳吓点名称")
    primary_frame: KeyFrame = Field(..., description="主跳吓关键帧")
    sounds: List[SoundEffect] = Field(default_factory=list)
    silence_windows: List[SilenceWindow] = Field(default_factory=list)
    context: str = Field("", description="跳吓点上下文描述")
    nearby_dialogues: List[Dict[str, Any]] = Field(default_factory=list)

    @property
    def visual_time(self) -> float:
        return self.primary_frame.timestamp

    def get_sound_lead_time(self, sound: SoundEffect) -> float:
        return round(self.visual_time - sound.actual_time, 3)

    def has_dialogue_conflict(self, sound: SoundEffect) -> bool:
        DIALOGUE_PROXIMITY = 1.0
        LOUD_SOUND_TYPES = {SoundType.SCREAM, SoundType.STINGER, SoundType.LOW_RUMBLE}

        sound_start = sound.actual_time
        sound_end = sound.end_time

        if self.primary_frame.dialogue:
            if sound_start - DIALOGUE_PROXIMITY <= self.visual_time <= sound_end + DIALOGUE_PROXIMITY:
                if sound.sound_type in LOUD_SOUND_TYPES or sound.max_volume >= 0.7:
                    return True
            if sound_start <= self.visual_time <= sound_end:
                return True

        for dlg in self.nearby_dialogues:
            dlg_time = dlg.get('time', 0)
            if sound.sound_type in LOUD_SOUND_TYPES or sound.max_volume >= 0.7:
                if sound_start - DIALOGUE_PROXIMITY <= dlg_time <= sound_end + DIALOGUE_PROXIMITY:
                    return True
            if sound_start <= dlg_time <= sound_end:
                return True

        return False

    def get_all_dialogue_texts(self) -> List[str]:
        texts = []
        seen = set()
        if self.primary_frame.dialogue:
            t = self.primary_frame.dialogue
            texts.append(t)
            seen.add(t)
        for dlg in self.nearby_dialogues:
            t = dlg.get('text')
            if t and t not in seen:
                texts.append(t)
                seen.add(t)
        return texts


class AdjustmentCommand(BaseModel):
    command: str = Field(..., description="原始命令文本")
    action: str = Field(..., description="动作类型：advance/delay/set_offset/silence/max_volume")
    target: str = Field(..., description="目标音效或关键帧")
    value: Optional[float] = Field(None, description="调整数值")
    anchor: Optional[str] = Field(None, description="锚点关键帧类型")


class PreviewReport(BaseModel):
    shot_id: str
    video_path: str
    duration: float
    total_keyframes: int
    total_jumpscares: int
    total_sounds: int
    jumpscare_analysis: List[Dict[str, Any]]
    timeline_summary: List[Dict[str, Any]]
    warnings: List[str]
    overall_assessment: str


FRAME_TYPE_LABELS: Dict[FrameType, str] = {
    FrameType.DOOR_CREAK: "门锁响",
    FrameType.CHARACTER_TURN: "角色回头",
    FrameType.MONSTER_ENTER: "怪物入画",
    FrameType.MONSTER_FULL: "怪物完全入画",
    FrameType.SUBTITLE: "字幕出现",
    FrameType.LIGHT_FLICKER: "灯光闪烁",
    FrameType.CAMERA_SHAKE: "镜头震动",
    FrameType.SILENCE_HIT: "静默点",
    FrameType.JUMP_CUT: "跳切",
    FrameType.CUSTOM: "自定义",
}

SOUND_TYPE_LABELS: Dict[SoundType, str] = {
    SoundType.LOW_RUMBLE: "低频隆隆",
    SoundType.SCREAM: "尖叫",
    SoundType.STINGER: "音效爆点",
    SoundType.DOOR_SOUND: "门响",
    SoundType.FOOTSTEPS: "脚步声",
    SoundType.BREATHING: "呼吸声",
    SoundType.WHISPER: "低语",
    SoundType.SILENCE: "静默",
    SoundType.CUSTOM: "自定义",
}
