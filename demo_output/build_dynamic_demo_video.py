from __future__ import annotations

import math
import os
import shutil
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo_output"
WORK = OUT / "dynamic_render_work"
SOURCE_VIDEO = OUT / "交通-1.mp4"
OUTPUT_VIDEO = OUT / "高速公路路基边坡平台_动态操作客户汇报演示.mp4"
SRT_FILE = OUT / "高速公路路基边坡平台_动态操作客户汇报演示.srt"
ASS_FILE = WORK / "dynamic_subtitles.ass"
NARRATION_WAV = WORK / "dynamic_narration.wav"
SCRIPT_FILE = OUT / "高速公路路基边坡平台_动态操作演示流程与汇报文稿.md"
INTRO_IMAGE = WORK / "intro_title.png"
INTRO_VIDEO = WORK / f"intro_motion_{os.getpid()}.mp4"


SOURCE_VIDEO_DURATION = 178.56
INTRO_DURATION = 20.0
DEMO_DURATION = 190.0
VIDEO_DURATION = INTRO_DURATION + DEMO_DURATION


CONTENT_SCENES = [
    {
        "start": 0.0,
        "end": 8.0,
        "title": "一、平台总览",
        "text": "进入平台后，左侧是高速沿线地图，右侧是风险对象列表，展示当前高风险路段和监测概况。",
    },
    {
        "start": 8.0,
        "end": 22.0,
        "title": "二、SAR与路网定位",
        "text": "打开SAR图层并缩放定位高速走廊，确认影像覆盖、道路走向和周边丘陵边坡的空间关系。",
    },
    {
        "start": 22.0,
        "end": 34.0,
        "title": "三、多风险图层叠加",
        "text": "继续叠加气象风险、路面积水和边坡风险，暴雨预警、积水三角形和风险圆点同时落到高速路网附近。",
    },
    {
        "start": 34.0,
        "end": 48.0,
        "title": "四、高风险路段列表",
        "text": "系统把暴雨触发、历史沉降和InSAR形变汇总为风险路段清单，并在地图上同步定位红色和橙色对象。",
    },
    {
        "start": 48.0,
        "end": 64.0,
        "title": "五、归因分析",
        "text": "切到归因分析后，平台用证据链说明降雨触发、形变加速和排水失效等因素如何共同推高风险。",
    },
    {
        "start": 64.0,
        "end": 75.0,
        "title": "六、条件推演",
        "text": "进入条件推演后，调整未来降雨并勾选清沟疏排、临时支护，快速比较干预前后的风险变化。",
    },
    {
        "start": 75.0,
        "end": 110.0,
        "title": "七、实时气象",
        "text": "实时气象页展示自动采集、手动采集、模拟采集、预警清单、采集历史和运行日志，为汛期巡查提供触发依据。",
    },
    {
        "start": 110.0,
        "end": 124.0,
        "title": "八-1、本体3D图谱",
        "text": "进入本体模型后，中间展示3D概念图谱。点击风险路段、气象预警或监测观测节点，右侧同步展示关联表、字段和值。",
    },
    {
        "start": 124.0,
        "end": 134.0,
        "title": "八-2、本体关系解释",
        "text": "这些概念节点通过因果边连接到降雨、排水、InSAR形变和灾害结果，形成可沉淀、可复用的业务知识网络。",
    },
    {
        "start": 134.0,
        "end": 150.0,
        "title": "九-1、发起决策问答",
        "text": "进入决策问答，问题会结合动态本体、SQLite场景数据和当前高风险路段一起提交。",
    },
    {
        "start": 150.0,
        "end": 154.0,
        "title": "九-2、推理链路",
        "text": "切到推理链路，系统把触发条件、规则判断和建议动作串成可核查过程。",
    },
    {
        "start": 154.0,
        "end": 161.0,
        "title": "九-3、因果路径",
        "text": "进入因果路径，暴雨、排水、InSAR形变和风险结果被连接成清晰因果链。",
    },
    {
        "start": 161.0,
        "end": 167.0,
        "title": "九-4、研判结论",
        "text": "进入研判结论，页面给出风险等级、关键证据和需要优先关注的路段对象。",
    },
    {
        "start": 167.0,
        "end": 190.0,
        "title": "九-5、处置建议",
        "text": "最后进入处置建议。建议能够回溯到本体概念、数据库记录、监测指标和因果边，体现可解释、可追溯的决策支撑。",
    },
]


INTRO_SCENE = {
    "start": 0.0,
    "end": INTRO_DURATION,
    "title": "高速公路路基边坡监测预警与智慧养护一体化决策平台",
    "text": "大家好，现在我来介绍高速公路路基边坡监测预警与智慧养护一体化决策平台。平台融合可见光遥感、SAR/InSAR形变监测和动态本体：看清道路坡面，穿云透雨识别形变，并把资产、气象、因果和处置动作统一建模，支撑预警、推演、处置和复盘闭环。",
}


SCENES = [INTRO_SCENE] + [
    {**scene, "start": scene["start"] + INTRO_DURATION, "end": scene["end"] + INTRO_DURATION}
    for scene in CONTENT_SCENES
]


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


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


def ease(value: float) -> float:
    value = min(1.0, max(0.0, value))
    return value * value * (3 - 2 * value)


def blend_color(start: tuple[int, int, int], end: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    amount = min(1.0, max(0.0, amount))
    return tuple(int(start[i] + (end[i] - start[i]) * amount) for i in range(3))


def draw_faded_text(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    text: str,
    text_font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    alpha: float,
) -> None:
    draw.text(position, text, font=text_font, fill=(*fill, int(255 * min(1.0, max(0.0, alpha)))))


def draw_intro_frame(progress: float) -> Image.Image:
    image = Image.new("RGB", (1920, 1080), (8, 22, 24))
    draw = ImageDraw.Draw(image, "RGBA")

    for y in range(1080):
        mix = y / 1080
        color = blend_color((8, 23, 27), (27, 49, 43), mix)
        draw.line((0, y, 1920, y), fill=(*color, 255))

    drift = int(progress * 180)
    for x in range(-360 + drift, 2100, 260):
        draw.polygon(
            [(x, 0), (x + 105, 0), (x + 440, 1080), (x + 300, 1080)],
            fill=(255, 255, 255, 18),
        )

    for x in range(120, 1840, 160):
        draw.line((x, 80, x, 1010), fill=(95, 145, 136, 34), width=1)
    for y in range(120, 980, 120):
        draw.line((80, y, 1840, y), fill=(95, 145, 136, 28), width=1)

    road = [(90, 830), (420, 735), (690, 758), (1030, 620), (1355, 650), (1780, 500)]
    reveal = ease((progress - 0.10) / 0.36)
    if reveal > 0:
        visible = max(2, int(len(road) * reveal + 1))
        path = road[:visible]
        if visible < len(road):
            a = road[visible - 1]
            b = road[visible]
            frac = len(road) * reveal - int(len(road) * reveal)
            path.append((int(a[0] + (b[0] - a[0]) * frac), int(a[1] + (b[1] - a[1]) * frac)))
        draw.line(path, fill=(234, 178, 48, 255), width=22, joint="curve")
        draw.line(path, fill=(255, 232, 106, 255), width=9, joint="curve")

    sweep_x = int(-260 + progress * 2440)
    draw.polygon(
        [(sweep_x - 150, 0), (sweep_x + 20, 0), (sweep_x + 380, 1080), (sweep_x + 160, 1080)],
        fill=(68, 214, 179, 42),
    )
    draw.line((sweep_x, 0, sweep_x + 320, 1080), fill=(85, 244, 207, 110), width=3)

    pulse = 0.5 + 0.5 * math.sin(progress * math.pi * 8)
    for cx, cy, risk in [(1335, 392, (237, 71, 62)), (1490, 502, (247, 179, 46)), (1115, 612, (55, 190, 164))]:
        radius = 58 + int(32 * pulse)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(*risk, 90), width=5)
        draw.ellipse((cx - 26, cy - 26, cx + 26, cy + 26), fill=(*risk, 210), outline=(255, 255, 255, 230), width=4)

    title_font = font(58, True)
    subtitle_font = font(31, True)
    body_font = font(28)
    label_font = font(25, True)
    small_font = font(21)

    title_alpha = ease((progress - 0.06) / 0.16)
    draw_faded_text(draw, (116, 108), "高速公路路基边坡监测预警与智慧养护一体化决策平台", title_font, (240, 255, 250), title_alpha)
    draw_faded_text(draw, (120, 190), "光学 + SAR 融合驱动的汛期风险研判、条件推演与智能养护闭环", subtitle_font, (98, 236, 196), title_alpha)

    cards = [
        ("可见光遥感", "道路纹理、坡面开挖、植被NDVI、水体边界直观可解释"),
        ("SAR / InSAR", "穿云透雨、昼夜观测、积水暗斑识别、毫米级形变监测"),
        ("动态本体", "道路资产、监测观测、气象触发、因果边和处置动作统一建模"),
    ]
    for index, (head, text) in enumerate(cards):
        alpha = ease((progress - 0.28 - index * 0.08) / 0.12)
        if alpha <= 0:
            continue
        x = 120 + index * 560
        y = int(360 - 30 * (1 - alpha))
        draw.rounded_rectangle((x + 8, y + 10, x + 503, y + 208), radius=18, fill=(0, 0, 0, int(80 * alpha)))
        draw.rounded_rectangle((x, y, x + 495, y + 198), radius=18, fill=(9, 31, 35, int(232 * alpha)), outline=(76, 236, 203, int(235 * alpha)), width=3)
        draw.rectangle((x + 1, y + 1, x + 494, y + 72), fill=(13, 62, 62, int(150 * alpha)))
        draw_faded_text(draw, (x + 34, y + 30), head, label_font, (71, 255, 221), alpha)
        for line_index, line in enumerate(wrap_text(draw, text, 420, small_font)[:3]):
            draw_faded_text(draw, (x + 34, y + 86 + line_index * 34), line, small_font, (245, 255, 251), alpha)

    summary_alpha = ease((progress - 0.58) / 0.16)
    summary = "业务价值：替代单点巡检，把暴雨预报、遥感识别、形变监测、因果归因、do 运算推演和养护建议贯通，面向华东、华南雨季高速路基边坡与积水风险实现可解释、可追溯预警。"
    draw.rounded_rectangle((120, 650, 1800, 850), radius=20, fill=(5, 18, 20, int(220 * summary_alpha)), outline=(83, 234, 195, int(120 * summary_alpha)), width=2)
    for line_index, line in enumerate(wrap_text(draw, summary, 1540, body_font)[:4]):
        draw_faded_text(draw, (170, 690 + line_index * 42), line, body_font, (255, 255, 255), summary_alpha)

    footer_alpha = ease((progress - 0.72) / 0.14)
    draw_faded_text(draw, (120, 930), "演示内容：地图图层叠加 → 风险路段 → 归因分析 → 条件推演 → 实时气象 → 本体模型 → 决策问答", small_font, (187, 218, 210), footer_alpha)
    draw.text((1660, 930), "SAR / InSAR", font=small_font, fill=(89, 238, 203, int(190 * (0.6 + pulse * 0.4))))
    return image


def create_intro_video() -> None:
    frame_dir = WORK / "intro_frames"
    if frame_dir.exists():
        shutil.rmtree(frame_dir)
    frame_dir.mkdir(parents=True, exist_ok=True)
    fps = 25
    frame_count = int(INTRO_DURATION * fps)
    for index in range(frame_count):
        progress = index / max(1, frame_count - 1)
        image = draw_intro_frame(progress)
        if index == 0:
            image.save(INTRO_IMAGE, quality=95)
        image.save(frame_dir / f"intro_{index:04}.png")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(frame_dir / "intro_%04d.png"),
            "-t",
            f"{INTRO_DURATION:.2f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(INTRO_VIDEO),
        ],
        check=True,
    )


def synthesize_voice(text: str, out_wav: Path, text_file: Path) -> None:
    text_file.write_text(text, encoding="utf-8")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { $s.SelectVoice('Microsoft Kangkang') } catch { }; "
        "$s.Rate=3; $s.Volume=100; "
        f"$txt=Get-Content -Raw -Encoding UTF8 {ps_quote(str(text_file))}; "
        f"$s.SetOutputToWaveFile({ps_quote(str(out_wav))}); "
        "$s.Speak($txt); $s.Dispose();"
    )
    subprocess.run(["pwsh", "-NoProfile", "-Command", ps_script], check=True)


def seconds_to_frames(seconds: float, rate: int, channels: int, sample_width: int) -> bytes:
    frame_count = max(0, int(round(seconds * rate)))
    return b"\x00" * frame_count * channels * sample_width


def compose_narration(scene_wavs: list[Path]) -> list[float]:
    durations: list[float] = []
    params = None
    cursor = 0.0

    with wave.open(str(scene_wavs[0]), "rb") as first:
        params = first.getparams()

    with wave.open(str(NARRATION_WAV), "wb") as out_wav:
        out_wav.setparams(params)
        for scene, wav_path in zip(SCENES, scene_wavs):
            if scene["start"] > cursor:
                out_wav.writeframes(
                    seconds_to_frames(
                        scene["start"] - cursor,
                        params.framerate,
                        params.nchannels,
                        params.sampwidth,
                    )
                )
                cursor = scene["start"]

            with wave.open(str(wav_path), "rb") as source:
                duration = source.getnframes() / float(source.getframerate())
                durations.append(duration)
                max_duration = max(0.0, scene["end"] - scene["start"] - 0.12)
                frames_to_write = min(source.getnframes(), int(max_duration * source.getframerate()))
                out_wav.writeframes(source.readframes(frames_to_write))
                cursor = scene["start"] + frames_to_write / float(source.getframerate())

        if VIDEO_DURATION > cursor:
            out_wav.writeframes(
                seconds_to_frames(
                    VIDEO_DURATION - cursor,
                    params.framerate,
                    params.nchannels,
                    params.sampwidth,
                )
            )

    return durations


def srt_time(seconds: float) -> str:
    ms = int(round((seconds - math.floor(seconds)) * 1000))
    whole = int(seconds)
    h = whole // 3600
    m = (whole % 3600) // 60
    s = whole % 60
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def ass_time(seconds: float) -> str:
    cs = int(round((seconds - math.floor(seconds)) * 100))
    whole = int(seconds)
    h = whole // 3600
    m = (whole % 3600) // 60
    s = whole % 60
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def write_srt() -> None:
    rows: list[str] = []
    for index, scene in enumerate(SCENES, start=1):
        rows.append(
            f"{index}\n"
            f"{srt_time(scene['start'])} --> {srt_time(scene['end'])}\n"
            f"{scene['title']}：{scene['text']}\n"
        )
    SRT_FILE.write_text("\n".join(rows), encoding="utf-8")


def write_ass() -> None:
    header = """[Script Info]
Title: Dynamic Transportation Demo
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,40,&H00FFFFFF,&H000000FF,&H0010201C,&HAA10201C,-1,0,0,0,100,100,0,0,4,2,0,2,90,90,48,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for scene in SCENES:
        title = escape_ass(scene["title"])
        text = escape_ass(scene["text"])
        payload = f"{{\\fs44\\b1}}{title}{{\\b0\\fs36}}\\N{text}"
        lines.append(
            f"Dialogue: 0,{ass_time(scene['start'])},{ass_time(scene['end'])},Default,,0,0,0,,{payload}"
        )
    ASS_FILE.write_text("\n".join(lines), encoding="utf-8-sig")


def write_markdown(voice_durations: list[float]) -> None:
    lines = [
        "# 动态操作演示流程与客户汇报文稿",
        "",
        "## 演示定位",
        "",
        "本版本以用户录制的真实平台操作视频为主体，叠加中文语音和中文字幕，用于证明原型页面具备可操作性，并展示平台对高速公路路基边坡监测预警与智慧养护业务的支撑。",
        "",
        "## 演示流程",
        "",
    ]
    for index, (scene, duration) in enumerate(zip(SCENES, voice_durations), start=1):
        lines.extend(
            [
                f"### {index}. {scene['title']}",
                f"- 视频时间：{scene['start']:.1f}s - {scene['end']:.1f}s",
                f"- 旁白时长：{duration:.1f}s",
                f"- 旁白：{scene['text']}",
                "",
            ]
        )
    lines.extend(
        [
            "## 汇报亮点",
            "",
            "- 真实操作：使用录屏展示图层切换、弹窗查看、页面切换和问答输出，减少客户对静态截图原型的疑虑。",
            "- 业务闭环：覆盖气象风险、SAR识别、风险路段、归因分析、本体模型、决策问答和处置建议。",
            "- 可解释研判：强调风险结论背后的证据链、因果路径和处置逻辑。",
            "- 可扩展架构：动态本体和数据库模型可继续沉淀新路段、新风险、新治理工程。",
            "",
        ]
    )
    SCRIPT_FILE.write_text("\n".join(lines), encoding="utf-8")


def render_video() -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    pad_seconds = max(0.0, DEMO_DURATION - SOURCE_VIDEO_DURATION)
    filter_complex = (
        "[0:v]scale=1920:1080,setsar=1[intro];"
        f"[1:v]scale=1920:1080,tpad=stop_mode=clone:stop_duration={pad_seconds:.2f},setsar=1[demo];"
        "[intro][demo]concat=n=2:v=1:a=0,"
        "subtitles=dynamic_render_work/dynamic_subtitles.ass[v]"
    )
    command = [
        ffmpeg,
        "-y",
        "-i",
        str(INTRO_VIDEO),
        "-i",
        str(SOURCE_VIDEO),
        "-i",
        str(NARRATION_WAV),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        "2:a:0",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        str(OUTPUT_VIDEO),
    ]
    subprocess.run(command, cwd=str(OUT), check=True)


def main() -> None:
    if not SOURCE_VIDEO.exists():
        raise FileNotFoundError(SOURCE_VIDEO)
    WORK.mkdir(parents=True, exist_ok=True)
    create_intro_video()

    scene_wavs: list[Path] = []
    for index, scene in enumerate(SCENES, start=1):
        wav_path = WORK / f"scene_{index:02}.wav"
        text_path = WORK / f"scene_{index:02}.txt"
        synthesize_voice(scene["text"], wav_path, text_path)
        scene_wavs.append(wav_path)

    voice_durations = compose_narration(scene_wavs)
    write_srt()
    write_ass()
    write_markdown(voice_durations)
    render_video()

    print(f"video={OUTPUT_VIDEO}")
    print(f"srt={SRT_FILE}")
    print(f"script={SCRIPT_FILE}")


if __name__ == "__main__":
    main()
