# 剪辑流程与工具

## 环境与原片

先复用工作区已安装的 Python、FFmpeg、字体和转写模型。`scripts/cut_video.py` 仅需 Python 3.10+ 标准库及支持 libass/libx264/AAC 的 FFmpeg；转写可用已安装的 faster-whisper，媒体信息可用 ffprobe 或 PyAV。不要将工具、模型和环境打包到技能或Git。

通过 ffprobe/PyAV 实测原片时长、主视频流、旋转方向、尺寸和音轨。脚本用FFmpeg大写V选择首个非附加图片视频流，并选择首个音轨，避免误选附带缩略图。多机位/多音轨素材先明确要用的流并预处理，不能假定首个流就是目标。没有音轨时不能按真人口播流程假定存在音频。

先转写当前原片并保存原片时间戳；参考稿件复核语音而非覆盖实际表达。对不清楚的局部重新听取/转写。长句分成自然短句，1080宽画面通常每行约10—11个汉字，可两行；不要拆散专有名词。

用静音检测生成候选切点，复核字头尾音后记录要**保留**的原片区间。所有caption时间与keep时间都使用原片秒数。脚本将切点对齐到目标fps的最近帧，末尾不超出原片完整帧，并将对齐后的计划保存为plan.json；音频、视频和字幕统一使用这份时间轴，避免每个剪切段舍入不同导致累积漂移。小于一帧的区间报错；检查时以对齐后切点为准。

## 每条视频一份JSON

以下是可替换的短任务示例，不包含本机路径。source和music相对JSON文件目录解析；source_duration必须来自实际探测，keep/captions必须来自本条原片。

```json
{
  "source": "source.mp4",
  "source_duration": 12.0,
  "keep": [[0.3, 4.0], [4.8, 11.7]],
  "speed": 1.15,
  "width": 1080,
  "height": 1920,
  "fps": 30,
  "title": ["本条视频的标题", "第二行标题"],
  "captions": [
    {"start": 0.5, "end": 2.0, "text": "本条实际口播"},
    {"start": 5.0, "end": 6.5, "text": "本条重点句", "highlight": true}
  ]
}
```

需要音乐时增加 `music` 路径及 `music_credit`（名称、来源、授权说明、所需署名）。音乐可循环补足长度；以实际听感调整滤镜参数。没有音乐字段时输出清晰人声。

该工具不自动决定剪切点，不自动校对字幕，也不生成AI封面。运行前应比较计划与实际媒体时长，确认没有裁掉有效语句；全量删去的字幕会被省略，跨切点的字幕按保留部分映射，须人工复核其文本仍与保留音频一致。

## 执行

以下从项目工作目录运行，`SKILL_DIR`表示本技能的实际目录，按平台用真实路径替换；使用参数数组或正确shell引号，不拼接不可信命令文本。

```text
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-preview-v1 --output work/topic-preview-v1.mp4 --ffmpeg tools/ffmpeg.exe --preview-seconds 8
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-final-v1 --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
python SKILL_DIR/scripts/cut_video.py decode-check --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
```

`prepare`子命令生成SRT、ASS、映射字幕、滤镜及解析后的计划，无需渲染。render要求新的work目录和输出文件，防止覆盖历史修改；失败时查看该work目录的render.log，不把残留MP4当成成功交付。

默认ASS画布1080×1920；顶部标题按字数缩小，字幕默认108像素、底部300像素留白。实际人物占位不同时编辑 `write_subtitles` 或生成后的ASS；只修改已生成ASS时，要使用同目录filter.txt和plan.json组织FFmpeg调用，重新render会新建默认字幕。新项目优先用manifest与合理断句满足版式，复杂风格再有针对性扩展。

工具按原比例缩放并补边，不拉伸画面。横版转竖版需要重构图时由任务单独处理；不能把补边称为人物智能裁切。

## 验证与交付

1. 查看样片的字幕字体、标题换行、人物遮挡、首尾剪切，听人声与背景音乐。
2. 全量解码成片；实测尺寸、帧率、编码和时长，与计划对照，允许至多约1—2个视频帧的封装/舍入差异。
3. 验证字幕start < end、不重叠、在成片时长内；抽看切点以及开头/中间/结尾的音画同步。
4. `video/`交付成片及选定封面；SRT/ASS、计划、封面提示词、发布标题话题与音乐署名放主题资料目录。拷贝已有成片时比较SHA-256。

复用已认可的节奏和样式，不能复用上条视频的字幕/切点/固定时长/身份文案。原片永不覆盖；仅改封面不调用视频render。
