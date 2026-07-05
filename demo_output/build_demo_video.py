from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path

from moviepy import AudioFileClip, ImageClip, concatenate_audioclips, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo_output"
SCREENSHOTS = OUT / "screenshots"
AUDIO_DIR = OUT / "audio"
FRAME_DIR = OUT / "frames"
VIDEO_FILE = OUT / "高速公路路基边坡平台_客户汇报演示.mp4"
SRT_FILE = OUT / "高速公路路基边坡平台_客户汇报演示.srt"
SCRIPT_FILE = OUT / "高速公路路基边坡平台_演示流程与汇报文稿.md"


SCENES = [
    {
        "image": "01_overview_map.png",
        "title": "一、平台总览：从巡检到动态研判",
        "text": "各位领导好。这个原型面向高速公路路基边坡安全，把遥感、气象、风险对象和养护决策放在同一张业务地图上，替代过去分散、单点、事后式的巡查工作。",
    },
    {
        "image": "02_realtime_weather_workbench.png",
        "title": "二、实时气象：采集、筛查、留痕",
        "text": "实时气象页接入中央气象台预警，并按杭州高速辖区进行自动筛查。系统支持实时自动采集、实时手动采集和模拟手动采集，采集历史、数据源状态和运行日志都能留痕。",
    },
    {
        "image": "03_weather_waterlogging_map.png",
        "title": "三、气象风险：把暴雨预警叠加到路线空间",
        "text": "点击气象风险图层后，预警地区会以云雨图标叠加在地图上。这样业务人员能直接看到强降雨影响的是哪些高速区域，而不是只阅读一段气象文字。",
    },
    {
        "image": "04_waterlogging_popup.png",
        "title": "四、SAR积水识别：发现路面积水隐患",
        "text": "在暴雨影响区域，系统模拟叠加了SAR识别出的路面积水点。三角形图标区别于边坡风险圆点，点击后可查看SAR积水图、路段桩号、积水面积、水深估计和处置建议。",
    },
    {
        "image": "05_risk_segments.png",
        "title": "五、风险路段：锁定需要优先处置的位置",
        "text": "风险路段页把InSAR形变、历史沉降、地质条件和气象触发统一到同一套风险分值中。养护单位可以快速识别红色和橙色重点路段，并定位到地图。",
    },
    {
        "image": "06_attribution_analysis.png",
        "title": "六、归因分析：解释风险从哪里来",
        "text": "归因分析页展示证据链和因果路径。系统不仅给出风险等级，还解释是暴雨入渗、排水失效、形变加速、软土地质等哪些因素在共同推动风险升高。",
    },
    {
        "image": "07_condition_simulation.png",
        "title": "七、条件推演：比较不同防汛处置效果",
        "text": "条件推演页用于做do运算式的干预模拟。比如调整未来二十四小时降雨，勾选清沟疏排、临时支护或限载封闭，系统会即时估算处置前后的风险变化。",
    },
    {
        "image": "08_ontology_model.png",
        "title": "八、本体模型：把经验沉淀成可迭代知识",
        "text": "本体模型页把道路资产、监测观测、气象预警、风险评估、处置动作和因果关系统一建模。点击概念可查看关联数据库表、字段和值，形成长期可迭代的业务知识底座。",
    },
    {
        "image": "09_decision_qa.png",
        "title": "九、决策问答：面向养护处置的智能助手",
        "text": "最后，决策问答页把大模型和动态本体场景库结合起来。用户可以直接询问优先处置路段、交通管控条件、雨前雨中雨后清单，系统输出可追溯的研判报告。",
    },
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        Path("C:/Windows/Fonts/msyhbd.ttc") if bold else Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def wrap_text(draw: ImageDraw.ImageDraw, text: str, max_width: int, text_font: ImageFont.ImageFont) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        test = current + char
        if draw.textbbox((0, 0), test, font=text_font)[2] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def burn_subtitle(image_path: Path, scene: dict, out_path: Path) -> None:
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image, "RGBA")
    w, h = image.size
    title_font = font(30, bold=True)
    sub_font = font(30)
    small_font = font(18)

    title_text = scene["title"]
    draw.rounded_rectangle((28, 28, min(w - 28, 650), 86), radius=10, fill=(15, 35, 32, 198))
    draw.text((50, 43), title_text, font=title_font, fill=(255, 255, 255, 255))

    subtitle_lines = wrap_text(draw, scene["text"], w - 130, sub_font)
    subtitle_lines = subtitle_lines[:2] if len(subtitle_lines) > 2 else subtitle_lines
    bar_h = 132
    draw.rectangle((0, h - bar_h, w, h), fill=(10, 20, 18, 210))
    y = h - bar_h + 24
    for line in subtitle_lines:
        draw.text((58, y), line, font=sub_font, fill=(255, 255, 255, 255))
        y += 42
    draw.text((58, h - 30), "高速公路路基边坡监测预警与智慧养护一体化决策平台", font=small_font, fill=(190, 218, 210, 255))
    image.save(out_path, quality=95)


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def synthesize_voice(text: str, out_wav: Path, text_file: Path) -> None:
    text_file.write_text(text, encoding="utf-8")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SelectVoice('Microsoft Kangkang'); "
        "$s.Rate=0; $s.Volume=100; "
        f"$txt=Get-Content -Raw -Encoding UTF8 {ps_quote(str(text_file))}; "
        f"$s.SetOutputToWaveFile({ps_quote(str(out_wav))}); "
        "$s.Speak($txt); $s.Dispose();"
    )
    subprocess.run(["pwsh", "-NoProfile", "-Command", script], check=True)


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


def srt_time(seconds: float) -> str:
    ms = int(round((seconds - math.floor(seconds)) * 1000))
    whole = int(seconds)
    h = whole // 3600
    m = (whole % 3600) // 60
    s = whole % 60
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(durations: list[float]) -> None:
    cursor = 0.0
    rows: list[str] = []
    for index, (scene, duration) in enumerate(zip(SCENES, durations), start=1):
        start = cursor
        end = cursor + duration
        rows.append(f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{scene['text']}\n")
        cursor = end
    SRT_FILE.write_text("\n".join(rows), encoding="utf-8")


def write_markdown(durations: list[float]) -> None:
    lines = [
        "# 高速公路路基边坡平台演示流程与汇报文稿",
        "",
        "## 演示定位",
        "",
        "本视频面向客户汇报，展示平台如何支撑“气象触发 - 遥感识别 - 边坡风险研判 - 因果归因 - 条件推演 - 智能决策问答”的闭环业务。",
        "",
        "## 演示流程",
        "",
    ]
    for index, (scene, duration) in enumerate(zip(SCENES, durations), start=1):
        lines.extend([
            f"### {index}. {scene['title']}",
            f"- 建议时长：{duration:.1f} 秒",
            f"- 画面：`{scene['image']}`",
            f"- 旁白：{scene['text']}",
            "",
        ])
    lines.extend([
        "## 展示亮点",
        "",
        "- 多源融合：可见光底图、SAR图层、InSAR形变、气象预警、积水识别和风险对象在同一张地图联动。",
        "- 动态本体：道路资产、观测、风险、预警、处置、因果关系统一建模，支撑长期迭代。",
        "- 可解释研判：风险分值之外，提供证据链、因果路径和主因判断。",
        "- 条件推演：把防汛处置动作转化为风险变化，辅助雨前预案和雨中管控。",
        "- 智能问答：面向养护业务人员，用自然语言生成可追溯决策建议。",
        "",
    ])
    SCRIPT_FILE.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_DIR.mkdir(parents=True, exist_ok=True)

    frame_paths: list[Path] = []
    audio_paths: list[Path] = []
    durations: list[float] = []
    for index, scene in enumerate(SCENES, start=1):
        image_path = SCREENSHOTS / scene["image"]
        frame_path = FRAME_DIR / f"{index:02}_{Path(scene['image']).stem}_subtitled.jpg"
        wav_path = AUDIO_DIR / f"{index:02}_narration.wav"
        text_file = AUDIO_DIR / f"{index:02}_narration.txt"
        burn_subtitle(image_path, scene, frame_path)
        synthesize_voice(scene["text"], wav_path, text_file)
        duration = wav_duration(wav_path)
        frame_paths.append(frame_path)
        audio_paths.append(wav_path)
        durations.append(duration)

    clips = [ImageClip(str(frame)).with_duration(duration) for frame, duration in zip(frame_paths, durations)]
    audio_clips = [AudioFileClip(str(audio)) for audio in audio_paths]
    video = concatenate_videoclips(clips, method="compose")
    audio = concatenate_audioclips(audio_clips)
    video = video.with_audio(audio)
    video.write_videofile(
        str(VIDEO_FILE),
        fps=2,
        codec="libx264",
        audio_codec="aac",
        preset="ultrafast",
        ffmpeg_params=["-pix_fmt", "yuv420p"],
    )
    write_srt(durations)
    write_markdown(durations)
    print(json.dumps({
        "video": str(VIDEO_FILE),
        "srt": str(SRT_FILE),
        "script": str(SCRIPT_FILE),
        "duration_seconds": round(sum(durations), 1),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
