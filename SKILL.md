---
name: video-roughcut-pr
description: >-
  仅当用户明确点名使用「video-roughcut-pr」「粗剪skill」「剪辑skill」或主动要求调用本技能时才启用：
  为本地视频素材目录执行口播精剪、原生看片空镜落位、可选校对版 SRT 字幕生成与 Adobe Premiere Pro FCP7 XML 导出工作流（支持交互式选择口播节奏、空镜覆盖率与参考口播文稿对齐，不生成花字与动效）。
  对于平时的常规工作对话、一般视频讨论或未明确调用本技能的请求，严禁自动触发或加载本技能。
---

# Video Rough-Cut to Premiere Pro XML (`video-roughcut-pr`)

将本地拍摄的口播（A-roll）与空镜（B-roll）素材，通过**本地代理压制 + 原生看片理解 + 词级时间戳精剪 + 语义空镜落位**，直接导出为可导入 Adobe Premiere Pro 的 FCP7 XML 工程（及可选精剪 `.srt` 字幕）。

## 核心规则

1. **所有产出严格留在目标工程目录内**：只在用户指定的 `--project-dir` 下创建 `proxies/`、`work/`、`output/`，绝不修改原始素材文件或无关工程。
2. **默认粗剪不生成花字、动效或音效**：粗剪阶段专注“口播精剪 + 空镜落位 + 可选字幕”，花字动效与调色留给用户在 Premiere/AE 中后期精修；仅当用户在粗剪完成后主动要求配 BGM 时，按可选 Step 7（`references/yzy-bgm-rules.md`）执行多幕配乐协同工作流。
3. **仅用原生 `read_file` 看代理视频**：严禁调用任何外部视觉模型或插件；通过并行的 `self` 子代理（每批不超过 7 条空镜）观看 `<100 MB` 代理视频，避免主会话上下文溢出。

---

## 执行流程

### Step 1：扫描工程并确认剪辑模式 / 偏好
1. 先用 `--dry-run` 预览扫描工程目录（避免在用户选择 `yzy` 模式前在原素材根目录提前创建 `work/`），自动识别口播目录（或根目录口播文件）、空镜目录以及工程内的参考文稿（`.docx` / `.txt` / `.md`）：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\scan_project.py" --project-dir "<PROJECT_DIR>" --dry-run
   ```
2. 调用 `ask_question` 首先让用户选择剪辑模式，再按模式落地扫描文件并处理偏好：
   - **剪辑模式（必选第一题）**：
     - `标准自定义模式（自由选择口播节奏、空镜覆盖率、字幕与文稿策略）`
     - `yzy 规则（yzy 模式：cache 隔离输出 + 极速高密度波形精剪 + 按文稿拍摄顺序铺空镜 + V1 剪辑点对齐与零裸露跳剪）`
   - **当用户选择「yzy 规则（yzy 模式）」时**：
     - 立即用 `read_file` 读取 `C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\references\yzy-rules.md` 并严格按该文档全流程执行（将所有产物写入 `<PROJECT_DIR>\cache`，自动采用极速高密度 0.02–0.05s + 10ms RMS 校准、严格按文稿顺序选条、高覆盖顺拍摄顺序空镜落位、帧级 0 裸露跳剪、默认不出 SRT、`--auto-scale` 混帧率导出与 `--check-zero-jump-cuts` 校验），无需再重复询问标准模式里的冗余选项（仅在未检测到参考文稿时提醒用户确认是否补充文稿）。
   - **当用户选择「标准自定义模式」时**（完全保持原有功能不变），运行不带 `--dry-run` 的 `scan_project.py` 写出 `<PROJECT_DIR>\work\project_scan.json`（及 `reference_script.txt`），并继续确认以下偏好：
     - **口播剪辑节奏**：
       - `紧凑干练（推荐，句间缓冲 0.05–0.08s）`
       - `自然舒缓（句间缓冲 0.12–0.20s）`
       - `极速高密度（句间缓冲 0.02–0.05s）`
     - **空镜画面覆盖率**：
       - `适中平衡 55%–70%（推荐）`
       - `高覆盖 75%–85%`
       - `轻点缀 30%–45%`
       - `仅剪口播 0%（不铺空镜）`
     - **导出校对版 .srt 字幕**：`是（推荐）` / `否`
     - **（当检测到参考文稿或用户提供文稿时）口播参考文稿用法**：
       - `严格按文稿顺序选条并纠偏（推荐）`
       - `仅用文稿校正专有名词，保留即兴发挥`
       - `忽略文稿，纯按录音顺畅度剪辑`

### Step 2：提取元数据并压制代理视频
```powershell
python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\make_proxies.py" --project-dir "<PROJECT_DIR>"
```
（若用户选择“仅剪口播 0%”，附加 `--skip-broll` 参数。）
- 自动适配任意分辨率与帧率（`23.976 / 24 / 25 / 29.97 / 30 / 50 / 59.94 / 60`），保留原始 Timecode，使用 CPU 解码 + `-pix_fmt yuv420p` + `h264_nvenc`（失败自动回退 `libx264`），保证所有代理 `<100 MB`。

### Step 3：提取口播词级时间戳与静音区间
```powershell
python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\transcribe_aroll.py" --project-dir "<PROJECT_DIR>"
```
- 支持单条或多条口播素材，使用本地缓存的 `faster-whisper` 输出 `work/<id>_transcript.json`（含词级时间戳与 20ms RMS 静音区间）及 `work/<id>_transcript_readable.txt`。

### Step 4：并行 `self` 子代理原生看片与建库
1. **口播精剪子代理（`self`）**：
   - 用 `read_file` 原生观看 `proxies/aroll/*_proxy.mp4`（兼容旧目录 `proxies/口播/*_proxy.mp4`）。
   - 读取 `work/*_transcript.json`、`work/*_transcript_readable.txt` 及（若启用）`work/reference_script.txt`。
   - 剔除重录、嘴瓢、咳嗽、清嗓子、滑提词器与长停顿，按用户选择的**口播节奏缓冲**与**文稿策略**输出 `work/aroll_cuts.json`（每段含 `source_id`、`in_sec`、`out_sec`、`text`、`section`、`visual_note`、`broll_hint`）。
2. **空镜视觉索引子代理（若覆盖率 > 0%）**：
   - 将空镜按每批最多 7 条分组，分波次（每波最多 4 个并行 `self` 子代理）用 `read_file` 观看代理视频并写出 `work/broll_batch_N.json`（含 `id`、`duration_sec`、`summary`、`subject`、`tags`、`usable_segments: [{start_sec, end_sec, shot_type, action, quality, notes}]`）。
   - 运行合并校验脚本：
     ```powershell
     python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\merge_broll_index.py" --project-dir "<PROJECT_DIR>"
     ```

### Step 5：全局剪辑编排（`work/edit_plan.json`）
- 核对 `work/aroll_cuts.json` 与字幕/参考文稿，确认无漏句、无重复条、无吞字。
- 结合 `work/broll_index.json` 与用户选定的**空镜覆盖率目标**编写 `work/edit_plan.json`（包含 `project_name`、`aroll_source`、`v1_aroll`、`v2_broll`），优先用空镜跨接 V1 跳剪点、交替景别与机位，并严格保证 `source_in_sec + duration <= source_duration_sec - 0.1` 且 V2 无重叠。

### Step 6：导出 Premiere XML、可选 SRT 与全量校验
1. 导出 Premiere XML 与剪辑说明表（若含 1080p→4K 等异分辨率空镜或使用 `yzy` 模式，附加 `--auto-scale`）：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\build_premiere_xml.py" --project-dir "<PROJECT_DIR>" --sequence-name "<SEQ_NAME>"
   ```
2. （若用户需要字幕）生成对齐校对版 `.srt`：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\generate_srt.py" --project-dir "<PROJECT_DIR>" --sequence-name "<SEQ_NAME>"
   ```
3. 运行全量校验（必须退出码为 0 且输出 `VALIDATION PASSED`；若生成文件位于独立 `cache/` 目录，附加 `--media-root "<RAW_MEDIA_DIR>"`；若为 `yzy` 模式，附加 `--check-zero-jump-cuts`）：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\validate_xml.py" --project-dir "<PROJECT_DIR>" --sequence-name "<SEQ_NAME>" --check-srt
   ```

### Step 7（可选）：多幕 BGM 配乐协同工作流（仅用户要求配 BGM 时启用）
- 当粗剪完成后用户要求生成/配背景音乐时，立即用 `read_file` 读取 `C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\references\yzy-bgm-rules.md` 并严格按该规范执行：
  1. 根据成片时间线拆分为 2–3 幕并输出定制纯音乐英文提示词（严禁代码硬合成 BGM），由用户在 Gemini 网页端生曲后放入 `cache\bgm_raw\`；
  2. 原生试听每首成品曲，精准标定 Drop、留白与自然尾奏；
  3. 完成 48kHz 响度拉齐、毫秒级剧情卡点拼接、人声频段 EQ 避让与 **`-14 dB` 黄金比动态闪避混音**，另存挂载独立 BGM 音轨的 `*_Gemini3曲BGM_pr.xml` 与完整试听文件。
