# cut_video_tools

用于真人口播视频的 Codex 技能：剪辑节奏、校正字幕、自动语音降噪、人声音量校准、轻音乐混音、自然人像 AI 封面，以及 `video/` 目录交付。支持只改封面、字幕或其他局部内容。

显示名称为 **cut_video_tools**；技能标准要求内部标识使用连字符，因此 `SKILL.md` 的名称为 **cut-video-tools**。

## 使用

把本仓库内容放入当前 Codex 环境的技能目录下，文件夹命名为 `cut-video-tools`。例如项目级 `.agents/skills/cut-video-tools/`，或当前环境已经使用的个人技能目录。确认技能列表中出现 `cut_video_tools` 后调用：

> 使用 $cut-video-tools，根据这条原片和稿件制作口播视频。封面文案使用我给的原句，人物自然睁眼闭口，结果放当前工作目录的 video。

完整操作规则见 [SKILL.md](SKILL.md)，视频配置与命令见 [editing.md](references/editing.md)，封面规范见 [cover.md](references/cover.md)。

### 抖音种草视频用词

导出前默认检查成片标题、保留字幕、任务中填写的封面和发布文案、话题，命中本系列的避用词时提示修改。还可用 `check-copy` 单独检查任务和最终文本文件。原声、实拍画面和封面图片仍要人工核对。详见[发布用词检查](references/editing.md#发布用词检查)。

### 选择封面

新做封面时，可以在 Codex 中直接说「封面选 1」。没指定时，助手会先列出三款供选择。默认只做选中的一张，保留原片中的脸和现场背景。

| 款号 | 风格 | 适合的文案 |
| --- | --- | --- |
| 1 | 黑红大数字（B） | 有时间、步骤、数量或醒目关键词 |
| 2 | 黄字手写（A） | 适合分成两列的短句 |
| 3 | 白色大字（C） | 上下两组信息，突出结论 |

> 使用 $cut-video-tools，只换封面，选 2 黄字手写。文案照旧，保留原片人脸。

> 使用 $cut-video-tools，封面用 3 白色大字，只给我提示词。

选款由 Codex 对话处理，不改变字幕样式。[查看每款的提示词和选帧方法](references/cover.md)

### MP4 默认内嵌静态封面

每份正式 MP4 都默认内嵌本条选定的 AI 封面（`attached_pic` / `covr`），另保留一张 PNG 供平台选用。封面占 0 帧、0 秒，播放直接从原首帧开始。只有明确要求在播放中展示图片时才制作片头。

单条和批量导出默认读取任务 JSON 的 `"cover": "cover.png"`，相对路径以任务文件所在目录为准。单条也可传 `--cover`。未指定时，`主题_成片_v1.mp4` 自动匹配同目录的 `主题_封面_v1.png`。缺图时正式导出会提示补齐，`--preview-seconds` 样片仍可先做。明确无需内嵌时设置 `"embed_cover": false`。

给已有 MP4 补封面或换封面，无需重剪或重新编码音画。

```text
python scripts/cut_video.py attach-cover --input "video/主题_成片_v1.mp4" --cover "video/主题_封面_v1.png" --work work/topic-cover-v2 --output "video/主题_成片_v2.mp4"
```

脚本核对内嵌图片、首帧、音视频编码包和时间戳，全量解码通过后将结果写入 `render.check.json`。播放器是否显示缩略图因软件而异。[导出与验收细节](references/editing.md#静态发布封面默认)

## 视频有画面但没有声音？

默认只交付一份 **MP4（H.264 视频＋AAC 音频）**，每次都要有声预览，预览和发布使用同一个文件。VS Code 的 Webview 不支持 AAC 音频，可能使有声音的 MP4 播放时无声（[官方说明](https://code.visualstudio.com/api/extension-guides/webview#supported-media-formats)）。推荐扩展 [Video Player (with Audio)](https://marketplace.visualstudio.com/items?itemName=yutabee.unmute-video)，配合本机 FFmpeg 在 VS Code 播放同一成片的声音；它使用临时音频缓存，无需再交付第二个 MP4。扩展不可用时使用兼容系统播放器，以实际播放结果验收。

操作与验收要求见 [有声预览与音轨排查](references/editing.md#有声预览与音轨排查)。`render` 生成 AAC 正式成片；只有用户明确要求额外的 VS Code 兼容版时才执行该节转换命令。`--preview-seconds` 用于制作阶段的短样片，不是音频兼容开关。

## 低负载顺序执行

默认一次只处理一条视频，字幕测量、音频处理、导出和全量解码按顺序执行，再处理下一条。`render` 自动完成全量解码检查；批量使用 `render-batch --jobs jobs.json`，失败时停止后续任务。FFmpeg 解码/编码各 2 线程，滤镜各 1 线程；进程锁防止两个接入脚本同时处理媒体。不要同时另开后台校验或转写。使用方式见 [低负载顺序执行](references/editing.md#低负载顺序执行)。

## 工具与范围

新视频默认用 `scripts/select_music.py` 从本地素材库随机选曲，避开最近 5 次选择；选中后写入独立任务 JSON，预览与正式导出复用同一首。明确指定曲目或无配乐时以用户要求为准。脚本排除被拒绝或禁用的曲目，验证来源、文件校验和及解码记录，并附带署名；见 [随机选曲](references/editing.md#随机选曲)。

标题和字幕默认使用更大的宽幅排版：标题尽量占画面宽度约 90%，字幕基准字号 140，长句自动收小。`render` 用实际 libass 字形及描边边界检查左右各 5% 安全边距，记录在 `subtitles.layout.json`；字幕文字、时间和高亮保留。实际人物遮挡仍需抽帧检查。只调整成片文字时沿用既有剪辑和已确认音轨。

字幕默认以实际字形和描边为准距底边 120 画布像素，支持任务字段 `subtitle_bottom_margin`。已有成片只移动字幕时，使用 `fit_subtitles.position_subtitles()` 保留字号和标题，再从原片重绘并复制旧成片音轨。局部修订后仍须内嵌本条已确认的封面。操作见 [仅调整字幕位置](references/editing.md#仅调整字幕位置)。

默认自动处理口播音频：环境模式低频清理、短点击修复、本地 RNNoise 语音降噪（无模型时轻度 FFT 降噪）、轻度动态压缩、两遍响度校准至 −16 LUFS，再混入背景音乐。首次运行 `python scripts/setup_audio.py` 准备校验过的模型；后续正常 `render` 即可，无需重复设置。支持 `noise_profile`（默认 environment；balanced 更温和）、`noise_reduction`、`denoise_strength`、`voice_target_lufs` 覆盖，详见 [降噪与人声自动音量](references/editing.md#降噪与人声自动音量)。风声、车声、底噪及突发杂音纳入处理和验收，但不保证一键屏蔽所有噪声；它不提供指定说话人分离，也不保证消除重叠人声、撞击、回声或削波失真。

默认开启 `music_transient_guard`，按实测电平压低配乐突发峰值，再重新校准音量差；可关闭以保留原曲动态。混音默认自动校准：以音乐整段 RMS 平均电平比人声低 **21 dB** 为起点，优先沿用素材库中实际试听通过的曲目目标，保留说话时动态压低和片尾淡出。换曲后重新测量，无需每次手调绝对增益；低频能量不能代替旋律的可闻性，电平达标也不能代替试听。JSON 可用 `music_gap_db` 覆盖，数字越大音乐越轻。`render` 在工作目录保存 `audio_mix.json` 及校准日志；详见 [混音默认规则](references/editing.md#混音默认规则)。

- 配套渲染脚本：Python 3.10+，支持 libass、libx264 和 AAC 的 FFmpeg；中文字体默认 Microsoft YaHei，可按运行环境调整。
- 转写：使用运行环境已有的语音转写工具，例如 faster-whisper；本仓库不包含模型或自动转写服务。
- 封面：需要运行环境提供图像生成工具。技能保存工作方法，不提供额外生图额度或独立的生图服务。
- 脚本读取**已经复核**的剪切区间和字幕JSON，处理字幕时间映射、音画剪切、保持音高的变速、字幕烧录和混音。自动找切点、语音辨识与视觉检查由使用技能的助手结合工具完成。
- 字体、画幅、语速和音乐参数可按任务调整。示例参数不保证适用于所有视频；人像身份一致性与字幕准确性需要实际检查。

仓库仅包含可复用源码、说明与合成素材测试。不包含用户视频、人像、音乐素材、账号凭据、下载模型或工具二进制文件。

## 验证

```text
python -m unittest discover -s tests -v
python tests/smoke_serial.py --ffmpeg /path/to/ffmpeg --work /new/serial-test-output
python tests/smoke_render.py --ffmpeg /path/to/ffmpeg --work /new/test-output
python tests/smoke_audio.py --ffmpeg /path/to/ffmpeg --work /new/audio-test-output
python tests/smoke_transients.py --ffmpeg /path/to/ffmpeg --work /new/transient-test-output
```

实测脚本生成合成视频和音频，检查人声/音乐输出的全量解码、字幕映射、防覆盖和原片不变；验证不同音乐及自定义音量差、样片/成片混音一致，以及拒绝静音音乐。安装 PyAV 时还检查编码、尺寸及音视频时长；没有 PyAV 时会明确提示跳过该项。

`smoke_audio.py` 检查轻声/响声输入的响度校准、FFT 模式和静音拒绝；可加 `--speech /local/source.mp4 --model /local/std.rnnn` 检查真实口播的本地 RNNoise 流程。真实素材及生成音频只保留在指定测试目录，不进入仓库。

`smoke_transients.py` 在相同平均音乐音量差下，验证合成冲击峰值降低及关闭保护的行为；这不能代替真实环境噪声和口播自然度试听。
