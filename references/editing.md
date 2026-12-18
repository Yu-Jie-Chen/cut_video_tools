# 剪辑流程与工具

## 环境与原片

先复用工作区已安装的 Python、FFmpeg、字体和转写模型。`scripts/cut_video.py` 仅需 Python 3.10+ 标准库及支持 libass/libx264/AAC 的 FFmpeg；转写可用已安装的 faster-whisper，媒体信息可用 ffprobe 或 PyAV。不要将工具、模型和环境打包到技能或Git。

通过 ffprobe/PyAV 实测原片时长、主视频流、旋转方向、尺寸和音轨。脚本用FFmpeg大写V选择首个非附加图片视频流，并选择首个音轨，避免误选附带缩略图。多机位/多音轨素材先明确要用的流并预处理，不能假定首个流就是目标。没有音轨时不能按真人口播流程假定存在音频。

先转写当前原片并保存原片时间戳；参考稿件复核语音而非覆盖实际表达。对不清楚的局部重新听取/转写。长句分成自然短句，必要时按语义分两行，不拆散专有名词。1080 宽画面字幕基准字号 140，长句根据实际渲染宽度缩小，不硬塞固定字数。

用静音检测生成候选切点，复核字头尾音后记录要**保留**的原片区间。所有caption时间与keep时间都使用原片秒数。脚本将切点对齐到目标fps的最近帧，末尾不超出原片完整帧，并将对齐后的计划保存为plan.json；音频、视频和字幕统一使用这份时间轴，避免每个剪切段舍入不同导致累积漂移。小于一帧的区间报错；检查时以对齐后切点为准。

## 每条视频一份JSON

下面的短任务示例可按素材替换。`source`、`cover` 和 `music` 的相对路径以 JSON 所在目录为准。`source_duration` 必须来自实际探测，`keep` 和 `captions` 必须来自本条原片。

```json
{
  "source": "source.mp4",
  "cover": "cover.png",
  "source_duration": 12.0,
  "keep": [[0.3, 4.0], [4.8, 11.7]],
  "speed": 1.15,
  "width": 1080,
  "height": 1920,
  "fps": 30,
  "title": ["本条视频的标题", "第二行标题"],
  "cover_text": "先看过程，再列公式",
  "release_title": "做题没效果，先学建模",
  "publish_text": "读完题，试试先画出物体的运动过程。",
  "tags": ["#物理建模", "#解题思路"],
  "captions": [
    {"start": 0.5, "end": 2.0, "text": "本条实际口播"},
    {"start": 5.0, "end": 6.5, "text": "本条重点句", "highlight": true}
  ]
}
```

需要音乐时增加 `music` 路径及 `music_credit`（名称、来源、授权说明、所需署名）。音乐可循环补足长度；默认按下述规则自动混音。没有音乐字段时输出清晰人声。

## 发布用词检查

在任务中分别记录视频标题 `title`、封面全文 `cover_text`、贴纸文字 `stickers`、发布标题 `release_title`、正文 `publish_text` 和话题 `tags`。有哪项就填写哪项，封面图片路径仍填 `cover`。封面分行按阅读顺序连起来检查。字幕按实际口播校对，特别留意转写把“提分”写成“题分”等同音错误。

`prepare`、`render`（含样片）、`render-batch` 默认在每条任务写入工作目录前检查公开文案及剪切后保留的字幕。命中时报告字段，字幕附成片秒数。检查忽略空格、常见符号和换行，识别相邻字幕中拆开的词。内部路径、剪掉的整句和配乐来源不作为任务文案。避用词和部分同类表述集中在 [publication_copy.py](../scripts/publication_copy.py)。

只查文案、换封面、手工修改字幕或交付前，都可单独运行下面的命令。可只传任务或只传 UTF-8 的 TXT、SRT、ASS，也可以一次传多个文件。无需安装 FFmpeg 或提供原片。

```text
python SKILL_DIR/scripts/cut_video.py check-copy --manifest task.json
python SKILL_DIR/scripts/cut_video.py check-copy --copy-file subtitles.ass --copy-file subtitles.srt --copy-file 发布文案与配乐署名.txt
```

命中后按原意修改，优先讲方法和具体卡点，避免成绩或升学承诺。先试听原声再决定剪切点，音画同步修订并检查字幕映射。若原声已改，按本条原有曲目和混音设置重新导出，核对剪切点、口型、字幕和尾音。仅改画面文字且原声已通过时才复制旧音轨。

脚本只检查提供的文字。逐字看实拍背景、贴纸和封面，回听原声及最终混音。单独使用 `attach-cover` 会保留原有音画，封装前要另查原片和图片。检查通过只表明没有命中当前词表。

## 降噪与人声自动音量

正常使用技能剪辑时默认开启，不需要用户每次另行提出。首次使用当前工作区时，优先复用已安装模型；缺少模型则运行：

```text
python SKILL_DIR/scripts/setup_audio.py
```

模型及授权记录保存在当前工作区 `models/rnnoise/`，从固定来源下载并核对 SHA-256；已有匹配文件直接复用，不重复下载，不上传音视频。模型留在本地，不提交 Git。默认 `render` 自动查找任务 JSON 所在目录或当前工作目录下的 `models/rnnoise/std.rnnn`；其他位置用 `denoise_model` 指定。安装失败或离线且无模型时，自动模式使用轻度 FFT 降噪，记录实际方法，不能声称使用了神经网络。

已有模型损坏、明确指定的模型路径错误，或 FFmpeg 缺少所选滤镜时停止并报告日志，不静默替换处理方式。RNNoise 模式需要 `arnndn`，FFT 模式需要 `afftdn`；当前工作区已验证的 FFmpeg 可直接复用。

以下字段都可省略，省略即使用默认值：

```json
{
  "noise_reduction": "auto",
  "noise_profile": "environment",
  "denoise_strength": 1.0,
  "voice_target_lufs": -16
}
```

| 字段 | 行为 |
| --- | --- |
| `noise_reduction` | `auto` 自动选本地 RNNoise / FFT；`off` 关闭降噪；`fft` 轻度频谱降噪；`rnnoise` 明确要求模型，缺少 `denoise_model` 报错 |
| `noise_profile` | 默认 `environment`：100 Hz 低频清理、保守的短点击修复及语音降噪；`balanced` 使用 65 Hz 低频清理，不做点击修复 |
| `denoise_strength` | 0–1，environment 默认 1，balanced 默认 0.85；0 关闭降噪及点击修复，降低数值保留更多原声。不同算法的数值不代表相同降噪分贝数 |
| `denoise_model` | RNNoise 模型路径，相对 JSON 目录解析；复制到工作目录固定文件名，兼容 Windows 路径和特殊字符 |
| `voice_target_lufs` | 默认 −16，支持 −24 至 −12；是人声单独的整体响度目标，不是音乐差值 |

处理顺序：剪切保留段 → 48 kHz / 低频清理 → 短点击修复（environment）→ 语音降噪 → 保持音高的变速 → 轻度动态压缩 → 两遍响度校准 → 音乐避让、突发峰值控制与混合 → 限幅。轻度压缩抑制过响片段，响度校准统一不同录音的整体音量，不逐字硬拉成同一音量。人声先在整条编辑时间轴上测量，再应用测量参数并复测；短样片与正式成片使用相同的全片参数。目标误差超过 1 LUFS、输入无有效响度或需超过 30 dB 校正时停止检查，避免把几乎静音的录音放大为噪声。

降噪缓冲会产生算法延迟；脚本在 48 kHz 下补齐尾部并补偿 RNNoise 的 10 ms / FFT 的 25 ms 延迟，然后再变速。验收仍须检查口型、切点和尾音；不能只看总时长相同就认为同步已通过。

工作目录生成 `voice_processing.json`、`voice_measure.log`、`voice_verify.log` 和更新后的 `plan.json` / `filter.txt`。记录实际降噪方法、强度、响度目标和复测结果；之后背景音乐再按处理后的人声校准。`noise_reduction: off` 只关闭降噪，人声压缩和响度校准仍然执行。

[FFmpeg arnndn](https://www.ffmpeg.org/ffmpeg-filters.html#arnndn) 是语音降噪，不是按声纹选定说话人的分离工具。旁人说话重叠、混响和爆音不保证能消除。只处理原始口播支路，保留独立音乐支路；用户只给出已混音成片时先寻找工程原声，不能无提示地连背景音乐一起降噪。试听确认没有吞字、尾音损伤、金属声及抽动后才认可效果；数值复测不能替代听感。

## 混音默认规则

### 随机选曲

新视频未指定音乐且未要求无配乐时，默认从本地 `background_muise_material/来源记录.json` 随机选择。先准备无 music 的任务 JSON，再执行一次：

```text
python SKILL_DIR/scripts/select_music.py --manifest task.json --output task-with-music.json --library background_muise_material
```

后续预览、render 和局部修改都用 `task-with-music.json`，不重新抽签。原任务不覆盖；已存在的输出或任务已指定曲目时脚本拒绝改写。它只选 `random_enabled: true`、完整解码通过、CC BY 4.0 来源与许可齐全的文件，排除记录中被用户拒绝的曲目，并校验所选文件 SHA-256。新增其他许可时先人工核实并扩展许可处理，不默认纳入。使用历史保存在素材库 `使用历史.json`；默认避开最近 5 次选择，小素材池从最早的一次开始放宽排除。批量任务顺序选曲，避免同时改写历史。

输出任务保存实际曲目路径、署名、哈希与选择方式。只有同曲目已有 `user accepted` 的音量差设置且本次未指定目标时才复用该设置，否则继续使用默认混音校准。素材清单的分类来自来源描述，不等于逐首试听；首次用于口播时仍须检查旋律存在感、冲击峰值、字音清晰度及尾部。用户明确拒绝某首后将其 `random_enabled` 设为 false。选曲历史记录的是选择，不宣称视频已发布。音乐文件和本机历史均留在工作区，不上传 Git。

生成的 `music_credit` 是发布署名依据，随任务资料交付；实际使用的曲目、来源和许可链接必须保留，修改说明与节选、混音等实际操作一致。

默认 `music_transient_guard: true`。先测量动态避让后的配乐，以平均电平加 6 dB 设置峰值压缩阈值（限制在 −60 至 −6 dBFS），再以 6:1 比例、0.3 ms 启动、120 ms 释放控制突发鼓点或冲击峰值，最后重新校准音乐音量差。它控制配乐动态，不识别或删除具体乐器；可设为 `false` 保留原配乐动态。`audio_mix.json` 保存阈值、处理前后峰均差及处理后峰值，实际听感仍需验收。

环境模式用于抑制风声、交通低频、底噪及部分短促杂音，不能保证一键屏蔽所有噪声。短点击修复使用 `adeclick=t=6:m=s`，不是重物撞击或持续呼啸的专用识别器；严重风噪、与字音重叠的撞击、车辆喇叭、混响或削波仍可能残留。低频清理也会改变声音厚度；人声变薄或吞字时改用 balanced 或降低语音降噪强度，并重新试听。

用户指出某个时间点的重砸声、呼啸等时，先检查原声和独立配乐支路，不能仅凭响度峰值认定来源，也不能宣称已听到或已完全消除。优先分别处理两条支路，保护口播和音乐；重听指定时间前后及句头尾音。仍有残留时才做有依据的局部修复，不对整段混音盲目静音或重复堆叠降噪。

默认 `music_gap_db: 21`：经过剪切、变速和人声处理后，音乐在侧链避让及淡入淡出后的**整段 RMS 平均电平**比人声低约 21 dB。测量位置在最终混合与限幅之前，不是瞬时恒定音量差，也不是 LUFS 差值。21 dB 仅是起点，不代表不同曲目的音乐存在感相同；不再把旧曲目“增加 10 dB”的绝对增益套给新曲目。

`render` 自动执行：人声处理 → 音乐标准化、动态避让和淡出 → 完整时间轴测量 → 计算音乐增益 → 复测至目标 ±0.3 dB → 渲染。人声处理参考 −16 LUFS；音乐说话时压低、停顿时恢复，片尾约 1.6 秒淡出。最终限幅防止混合溢出。`--preview-seconds` 也按整段计划校准，与最终导出使用相同混音参数。

工作目录保存 `audio_mix.json`（目标差值、实测差值、人声/音乐电平和增益）、测量日志及校准后的 `filter.txt`。静音/极低电平、增益修正超过 30 dB 或复测不通过时报错，检查输入，不硬抬音量。完整测量包含停顿和淡出，不保证所有曲目主观响度完全一致，仍须试听人声清晰度、音乐存在感及同步。

用户反馈“有口播但听不到音乐”时，不能直接把原因归为播放器或连续加固定增益：从混音图独立导出实际音乐支路，检查素材与成片中的音乐贡献；不要只用“混音减人声”的残差证明存在音乐。核对音乐能量是否主要在低频，以及旋律频段（如 500–3000 Hz）相对人声是否过弱。必要时选用低频占比更小、旋律更明显的素材，再按实际听感调整 `music_gap_db`。频段测量仍是排查证据，不能代替试听；没有实际试听时不能说“已经听得到”。素材库记录应区分用户接受、用户拒绝和待试听，拒绝过的配置不能作为下次默认推荐。

正常剪辑直接复用此规则，不重复整理混音计划。优先轮换本地 `background_muise_material/` 的合适纯音乐并沿用署名记录；只在用户指定不同效果或试听发现问题时调整。`music_gap_db` 越大，音乐相对越轻；例如 23 比 21 更轻，19 比 21 更明显。支持 0–60 的有限数值，过大修正会停止以便检查。

该工具不自动决定剪切点，不自动校对字幕，也不生成AI封面。运行前应比较计划与实际媒体时长，确认没有裁掉有效语句；全量删去的字幕会被省略，跨切点的字幕按保留部分映射，须人工复核其文本仍与保留音频一致。

## 低负载顺序执行

默认并发视频数为 1。每条正式成片按“字幕测量 → 人声处理与混音 → 导出 → 内嵌静态封面并核验 → 全量解码 → 本条其他检查”执行，本条结束后才开始下一条。不同时启动渲染队列、转写或独立的后台校验。`render` 和样片导出都自动完成全量解码，通过后才生成 `render.check.json`。独立 `decode-check` 用于检查已有文件。

批量任务保存为一份 JSON 数组，路径相对该清单所在目录：

```json
[
  {"manifest": "topic-a.json", "work": "work/topic-a-v1", "output": "video/topic-a-v1.mp4"},
  {"manifest": "topic-b.json", "work": "work/topic-b-v1", "output": "video/topic-b-v1.mp4"}
]
```

```text
python SKILL_DIR/scripts/cut_video.py render-batch --jobs jobs.json --ffmpeg tools/ffmpeg.exe
```

任务按清单顺序执行，每条导出并全量解码通过后才开始下一条；任何一条失败即停止，检查日志并修正后用剩余任务生成新的清单。已存在的输出或工作目录不覆盖。不要启动多个批量命令来加速。

共享运行器 `scripts/media_runtime.py` 将每个输入的解码线程和输出编码线程设置为 2，将 `-filter_threads` 与 `-filter_complex_threads` 设置为 1；旧的线程参数会被替换。它支持本技能使用的单输出 FFmpeg 命令，不是通用的多输出命令解析器。线程设置作用于各编解码器/滤镜，不代表整个进程只有两个系统线程，也不保证固定 CPU 占用率。

同一用户、同一系统临时目录下，安装版和项目版共享 `cut-video-tools-media.lock`。`media_job()` 持锁覆盖整条视频的处理和检查，允许同一线程嵌套；其他接入进程等待，进程退出后系统释放锁，无需删除锁文件。自定义批量/修订脚本用顺序循环，在每条任务的 `with media_runtime.media_job():` 内完成渲染及检查；FFmpeg 改用该模块的 `run()`、`check_output()`，或 `with open_process(...)` 流式读取。不要在持锁时启动同样要抢锁的 Python 子进程并等待它；应直接调用导入的函数。

本地转写使用 `cpu_threads=2, num_workers=1`，模型加载和转写持有同一任务锁；PyAV 全量解码在解码前将视频/音频 `codec_context.thread_count` 设为 2。锁只约束接入运行器的任务，不能限制其他软件手动启动的媒体进程。素材探测、短样片及校验同样遵守资源限制。

## 执行

以下从项目工作目录运行，`SKILL_DIR`表示本技能的实际目录，按平台用真实路径替换；使用参数数组或正确shell引号，不拼接不可信命令文本。

```text
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-preview-v1 --output work/topic-preview-v1.mp4 --ffmpeg tools/ffmpeg.exe --preview-seconds 8
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-final-v1 --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
python SKILL_DIR/scripts/cut_video.py decode-check --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
```

`prepare`子命令生成SRT、ASS、映射字幕、未校准的滤镜草稿及解析后的计划，并准备模型；无需渲染，也不会测量音量。正式输出应使用 `render`；如果自行组织 FFmpeg 调用，先调用 `calibrate_voice(plan, folder, ffmpeg)`，有音乐时再调用 `calibrate_music(plan, folder, ffmpeg)` 更新滤镜并保存测量记录，不能把 `prepare` 的草稿当成已校准结果。render要求新的work目录和输出文件，防止覆盖历史修改；失败时查看该work目录的音频日志或render.log，不把残留MP4当成成功交付。

默认 ASS 画布 1080×1920。`render` 在草稿 ASS 之后自动调用 `fit_subtitles.py`：用当前 FFmpeg/libass 实际渲染每条文本，测量字形和描边边界；标题按约 90% 画面宽度适配（字号上限 240），字幕基准 140，长句缩小，短句不强行拉满整屏。两侧各留至少 54 画布像素，字幕字形与描边距底边默认 120 像素；任务 JSON 的 `subtitle_bottom_margin` 可设为 0–960，按人物位置及发布平台界面合理取值。标题行间避免描边相碰。生成 `subtitles.layout.json` 保存实际字号和边界，测量未通过则停止，不能交付越界文本。实际输出分辨率不同时，画布整体等比映射。

`prepare` 只写初稿；自行组织 FFmpeg 渲染时，也应先调用 `fit_subtitles.fit_ass(ass_path, ffmpeg_path)`（从技能 scripts 目录导入）。它保留文案、时间、高亮及已有换行，调整字号和位置。仍需抽看长句、双行字幕、开头中间结尾，检查人物遮挡和实际排版。复杂版式可针对性编辑 ASS；重新 `render` 会生成默认版式。只改标题字幕时，从原片按既有时间轴重新渲染画面，并优先 stream-copy 已确认成片的音轨、比较音频流哈希；不能在旧烧录字幕上直接叠字。

工具按原比例缩放并补边，不拉伸画面。横版转竖版需要重构图时由任务单独处理；不能把补边称为人物智能裁切。

### 仅调整字幕位置

在新的版本工作目录复制既有 ASS，再从技能 `scripts` 目录导入 `fit_subtitles`，调用 `fit_subtitles.position_subtitles(ass_path, ffmpeg_path, bottom_margin=120)`。它仅移动 `Subtitle` 事件，保留标题、字号、文案、时间、高亮和换行，以实际字形及描边底边测量位置；支持 1080×1920 ASS 画布，输出 `subtitles.position.json`。先检查原画布和样片，再用于批量任务。运动字幕须单独处理。

从原片沿已确认的视频滤镜/时间轴重绘画面，把新 ASS 放在滤镜引用的位置。原 `filter.txt` 同时含音频支路时，仅提取视频支路到 `[vout]`，去掉原音频/配乐输入及 `[aout]`，不能直接复用整张混音图。用旧成片作第二输入，`-n -map '[vout]' -map 1:a:0 -c:v libx264 -c:a copy` 复制原音轨并防止覆盖。沿用旧版帧数、帧率、时长和标题；不要调用会重新校准人声/音乐的完整 `render` 来执行纯位置修订。检查音频编码流 SHA-256 一致、字幕时序及内容一致，并全量解码、抽查人脸遮挡和播放效果。原片、旧成片及既有工程留存。

### 静态发布封面（默认）

正式 MP4 默认内嵌选定的静态 AI 封面，同时交付独立 PNG。静态封面写入 MP4 的 `covr` 元数据，FFmpeg 读取为 `attached_pic`，不占用播放时间。“开头的静态封面”也按此处理。原首帧、画面、字幕、声音、时间戳和总时长保持不变。不得加 1 秒片头或替换首帧。只有用户明确要求播放时展示封面才另行剪入时间轴。

#### 新片与批量导出

1. 先按 [封面规范](cover.md) 准备本条 PNG，优先复用已确认的版本。`prepare` 与 `--preview-seconds` 允许先做样片，封面准备好后再正式导出。
2. `render` 和 `render-batch` 默认开启 `embed_cover`。在每条任务 JSON 写入 `"cover": "cover.png"`，路径相对该 JSON，也支持绝对路径。单条 `render` 可以用 `--cover` 指定相对当前工作目录的图片，优先于 JSON。
3. 未指定路径时，`主题_成片_v1.mp4` 只匹配同目录的 `主题_封面_v1.png`，主题与版本必须完全一致。复用旧版封面时明确填写其路径。无法匹配或指定图片缺失时，补齐图片后重试，不混用其他条目的封面。仅在用户明确要求跳过内嵌时，才在正式任务中写 `"embed_cover": false`。
4. 工作目录的 `playback.mp4` 只用于核验封装前的音画。交付 `--output` 指定的已核验 MP4。短样片、工作文件及未通过核验的输出不能作为正式成片。

#### 已有 MP4、换封面和局部修改

对已有成片补图或换图时，直接运行以下命令。只改标题、字幕、音乐或节奏时，若用自定义脚本导出了新版，最后也用该命令重新挂回本条已确认的图片。若只剩旧 MP4 中的内嵌图片，先从旧成片提取并核对。保留旧版，使用新的工作目录和输出名。

```text
python SKILL_DIR/scripts/cut_video.py attach-cover --input "video/主题_成片_v1.mp4" --cover "video/主题_封面_v1.png" --work work/topic-cover-v2 --output "video/主题_成片_v2.mp4" --ffmpeg tools/ffmpeg.exe
```

`attach-cover` 面向本技能的一路主视频、一路音频 MP4，支持 PNG 或 JPEG。它用 `-map 0:V:0 -map 0:a:0 -map 1:v:0 -c copy -disposition:v:1 attached_pic` 排除旧封面，复制原音画并写入选定图片，不重新编码。手动处理同样使用 `media_job()` 和受限线程的运行器。

#### 交付核验

`render`、`render-batch` 和 `attach-cover` 在写入正式输出前核对图片 SHA-256、解码后的首帧及音视频编码包与时间戳，并全量解码。交付前确认 `render.check.json` 中 `cover_embedded` 和 `playback_unchanged` 均为 `true`、`full_decode` 为 `passed`，核对 `cover_sha256` 与 `output_sha256`。`decode-check` 单独通过只能说明音画可解码。

在资料中保存配对关系和检查记录。播放器是否显示缩略图取决于其对 MP4 封面的支持。上传时平台仍可能要求另选 PNG。仅在已获授权、设置并核验后报告平台封面已设置。

## 有声预览与音轨排查

MP4 是容器，扩展名相同不代表音频编码相同。[VS Code 官方媒体说明](https://code.visualstudio.com/api/extension-guides/webview#supported-media-formats) 指出，Webview 可播放 H.264 画面，但不支持 AAC 音频，需要使用 MP3 音轨。不要把编辑器播放无声直接当成源文件无声，也不要为此重新剪辑或重做字幕。

默认只交付一份 H.264/AAC MP4，供预览和发布共同使用；每次都必须有声预览。优先在 VS Code 使用已配置的 [Video Player (with Audio)](https://marketplace.visualstudio.com/items?itemName=yutabee.unmute-video)（扩展 ID `yutabee.unmute-video`）。它用本机 FFmpeg 提取临时音频并与同一份视频同步播放；临时音频缓存不属于交付文件，不需要第二个 MP4。其用户设置 `unmuteVideo.ffmpegPath` 指向已安装 FFmpeg 的绝对路径（machine 级设置，不能放工作区配置）；工作区 `workbench.editorAssociations` 可把 `*.mp4`、`*.MP4` 映射到 `unmuteVideo.viewer`。首次配置后重新打开成片；不要自动更改工作区信任设置。

扩展还会拒绝位于工作区内的 FFmpeg 路径；使用安装在用户工具目录或系统目录的可信 FFmpeg，保留原有权限边界。配置已完成时直接复用，不重复安装或询问。

扩展不可用时，使用支持 AAC 的系统播放器或浏览器播放同一成片，检查人声、背景音乐、音画同步及尾音，以实际播放结果确认兼容性。制作中的短样片留在 `work/主题/`，不作为第二份成片交付。仅在用户明确要求额外的 VS Code 内置播放器兼容版时，才使用下述转换命令。

文件用途区分如下：

| 文件 | 编码 | 用途 |
| --- | --- | --- |
| `主题_成片_v1.mp4` | H.264 + AAC | 默认唯一成片，在 VS Code 有声扩展或兼容播放器预览，然后用同一文件发布 |
| `主题_成片_v1_VSCode有声预览.mp4` | H.264 + MP3 | 仅用户明确要求时额外生成，不是默认交付物 |

现有 `render` 命令生成并全量解码检查一份 AAC 正式成片，`--preview-seconds` 只限制片长，不改变音频编码。用户明确要求额外兼容版时再执行以下命令（将 `ffmpeg` 替换为已安装的实际路径；需要支持 `libmp3lame`）：

```text
ffmpeg -hide_banner -nostdin -n -i "video/主题_成片_v1.mp4" -map 0:V:0 -map 0:a:0 -map "0:v:1?" -c:v copy -c:a libmp3lame -b:a 192k -ar 48000 -ac 2 -movflags +faststart "video/主题_成片_v1_VSCode有声预览.mp4"
```

`-c:v copy` 保留已完成的画面、字幕和剪切，不重新编码视频；只有音频转成 MP3，因此不能称为整文件无损转换。`-map 0:a:0` 要求音轨存在，不能加 `?` 把缺音轨悄悄忽略，也不能用 `-an` 禁用音频。`-n` 防止覆盖，已有合格预览版直接复用；需修改时递增版本号，不覆盖旧版。

用户反馈无声时依次检查：

1. 用 ffprobe/PyAV 或 FFmpeg 输入信息查看音轨是否存在、编码、声道和时长。缺音轨时回查原片与混音输入；编码转换不能补回不存在的口播。
2. 全量解码音轨并检查电平，例如下面的 `volumedetect` 命令。无音轨、解码失败或全程静音均不能作为合格口播成片；有非零电平也不能单独证明人声清晰或音画同步。
3. 若 AAC 音轨解码正常且有实际信号，但 VS Code 无声，检查是否用 Video Player (with Audio) 打开、其 FFmpeg 路径、工作区信任状态、播放器静音与系统音量。仍无法播放时用支持 AAC 的播放器打开同一份正式成片，不反复重剪视频，也不自动增加第二份成片。用户明确要求在 VS Code 内置播放器预览并接受额外文件时，再生成或复用 MP3 兼容版。
4. 对正式成片执行 `decode-check`，核对时长、音画同步与尾音，在兼容播放器试听。若额外生成了兼容版，对该文件也执行检查；可比较视频流数据的 SHA-256 确认画面未变。音频转换后的两份整文件 SHA-256 无需相同。

```text
ffmpeg -hide_banner -nostdin -i "video/主题_成片_v1.mp4" -map 0:a:0 -af volumedetect -vn -sn -dn -f null -
python SKILL_DIR/scripts/cut_video.py decode-check --output "video/主题_成片_v1.mp4" --ffmpeg tools/ffmpeg.exe
```

交付时默认只给出一份正式成片链接，说明实际编码及已完成的检查；用户额外要求兼容版时才补充该链接和用途。全量解码和电平检测不能代替实际试听，未完成目标播放器试听时明确注明尚未完成有声预览，不能声称预览已通过。

## 验证与交付

1. 查看样片的字幕字体、标题换行、人物遮挡、首尾剪切，听人声与背景音乐。
2. 全量解码成片；实测尺寸、帧率、编码和时长，与计划对照，允许至多约1—2个视频帧的封装/舍入差异。
3. 验证字幕start < end、不重叠、在成片时长内；抽看切点以及开头/中间/结尾的音画同步。
4. `video/` 交付内嵌静态封面的 MP4 和配对 PNG。SRT/ASS、计划、封面核验记录、提示词、发布标题话题与音乐署名放主题资料目录。拷贝已有成片时比较 SHA-256。

复用已认可的节奏和样式，不能复用上条视频的字幕/切点/固定时长/身份文案。原片永不覆盖；仅改封面不调用视频render。
