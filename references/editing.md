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

需要音乐时增加 `music` 路径及 `music_credit`（名称、来源、授权说明、所需署名）。音乐可循环补足长度；默认按下述规则自动混音。没有音乐字段时输出清晰人声。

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

默认 `music_transient_guard: true`。先测量动态避让后的配乐，以平均电平加 6 dB 设置峰值压缩阈值（限制在 −60 至 −6 dBFS），再以 6:1 比例、0.3 ms 启动、120 ms 释放控制突发鼓点或冲击峰值，最后重新校准音乐音量差。它控制配乐动态，不识别或删除具体乐器；可设为 `false` 保留原配乐动态。`audio_mix.json` 保存阈值、处理前后峰均差及处理后峰值，实际听感仍需验收。

环境模式用于抑制风声、交通低频、底噪及部分短促杂音，不能保证一键屏蔽所有噪声。短点击修复使用 `adeclick=t=6:m=s`，不是重物撞击或持续呼啸的专用识别器；严重风噪、与字音重叠的撞击、车辆喇叭、混响或削波仍可能残留。低频清理也会改变声音厚度；人声变薄或吞字时改用 balanced 或降低语音降噪强度，并重新试听。

用户指出某个时间点的重砸声、呼啸等时，先检查原声和独立配乐支路，不能仅凭响度峰值认定来源，也不能宣称已听到或已完全消除。优先分别处理两条支路，保护口播和音乐；重听指定时间前后及句头尾音。仍有残留时才做有依据的局部修复，不对整段混音盲目静音或重复堆叠降噪。

默认 `music_gap_db: 21`：经过剪切、变速和人声处理后，音乐在侧链避让及淡入淡出后的**整段 RMS 平均电平**比人声低约 21 dB。测量位置在最终混合与限幅之前，不是瞬时恒定音量差，也不是 LUFS 差值。21 dB 仅是起点，不代表不同曲目的音乐存在感相同；不再把旧曲目“增加 10 dB”的绝对增益套给新曲目。

`render` 自动执行：人声处理 → 音乐标准化、动态避让和淡出 → 完整时间轴测量 → 计算音乐增益 → 复测至目标 ±0.3 dB → 渲染。人声处理参考 −16 LUFS；音乐说话时压低、停顿时恢复，片尾约 1.6 秒淡出。最终限幅防止混合溢出。`--preview-seconds` 也按整段计划校准，与最终导出使用相同混音参数。

工作目录保存 `audio_mix.json`（目标差值、实测差值、人声/音乐电平和增益）、测量日志及校准后的 `filter.txt`。静音/极低电平、增益修正超过 30 dB 或复测不通过时报错，检查输入，不硬抬音量。完整测量包含停顿和淡出，不保证所有曲目主观响度完全一致，仍须试听人声清晰度、音乐存在感及同步。

用户反馈“有口播但听不到音乐”时，不能直接把原因归为播放器或连续加固定增益：从混音图独立导出实际音乐支路，检查素材与成片中的音乐贡献；不要只用“混音减人声”的残差证明存在音乐。核对音乐能量是否主要在低频，以及旋律频段（如 500–3000 Hz）相对人声是否过弱。必要时选用低频占比更小、旋律更明显的素材，再按实际听感调整 `music_gap_db`。频段测量仍是排查证据，不能代替试听；没有实际试听时不能说“已经听得到”。素材库记录应区分用户接受、用户拒绝和待试听，拒绝过的配置不能作为下次默认推荐。

正常剪辑直接复用此规则，不重复整理混音计划。优先轮换本地 `background_muise_material/` 的合适纯音乐并沿用署名记录；只在用户指定不同效果或试听发现问题时调整。`music_gap_db` 越大，音乐相对越轻；例如 23 比 21 更轻，19 比 21 更明显。支持 0–60 的有限数值，过大修正会停止以便检查。

该工具不自动决定剪切点，不自动校对字幕，也不生成AI封面。运行前应比较计划与实际媒体时长，确认没有裁掉有效语句；全量删去的字幕会被省略，跨切点的字幕按保留部分映射，须人工复核其文本仍与保留音频一致。

## 执行

以下从项目工作目录运行，`SKILL_DIR`表示本技能的实际目录，按平台用真实路径替换；使用参数数组或正确shell引号，不拼接不可信命令文本。

```text
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-preview-v1 --output work/topic-preview-v1.mp4 --ffmpeg tools/ffmpeg.exe --preview-seconds 8
python SKILL_DIR/scripts/cut_video.py render --manifest task.json --work work/topic-final-v1 --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
python SKILL_DIR/scripts/cut_video.py decode-check --output video/topic_v1.mp4 --ffmpeg tools/ffmpeg.exe
```

`prepare`子命令生成SRT、ASS、映射字幕、未校准的滤镜草稿及解析后的计划，并准备模型；无需渲染，也不会测量音量。正式输出应使用 `render`；如果自行组织 FFmpeg 调用，先调用 `calibrate_voice(plan, folder, ffmpeg)`，有音乐时再调用 `calibrate_music(plan, folder, ffmpeg)` 更新滤镜并保存测量记录，不能把 `prepare` 的草稿当成已校准结果。render要求新的work目录和输出文件，防止覆盖历史修改；失败时查看该work目录的音频日志或render.log，不把残留MP4当成成功交付。

默认ASS画布1080×1920；顶部标题按字数缩小，字幕默认108像素、底部300像素留白。实际人物占位不同时编辑 `write_subtitles` 或生成后的ASS；只修改已生成ASS时，要使用同目录filter.txt和plan.json组织FFmpeg调用，重新render会新建默认字幕。新项目优先用manifest与合理断句满足版式，复杂风格再有针对性扩展。

工具按原比例缩放并补边，不拉伸画面。横版转竖版需要重构图时由任务单独处理；不能把补边称为人物智能裁切。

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

现有 `render` 命令生成一份 AAC 正式成片，`--preview-seconds` 只限制片长，不改变音频编码。用户明确要求额外兼容版时再执行以下命令（将 `ffmpeg` 替换为已安装的实际路径；需要支持 `libmp3lame`）：

```text
ffmpeg -hide_banner -nostdin -n -i "video/主题_成片_v1.mp4" -map 0:V:0 -map 0:a:0 -c:v copy -c:a libmp3lame -b:a 192k -ar 48000 -ac 2 -movflags +faststart "video/主题_成片_v1_VSCode有声预览.mp4"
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
4. `video/`交付成片及选定封面；SRT/ASS、计划、封面提示词、发布标题话题与音乐署名放主题资料目录。拷贝已有成片时比较SHA-256。

复用已认可的节奏和样式，不能复用上条视频的字幕/切点/固定时长/身份文案。原片永不覆盖；仅改封面不调用视频render。
