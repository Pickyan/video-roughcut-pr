# video-roughcut-pr

一个用于 **Antigravity** 的视频粗剪工作流 Skill：通过**本地代理压制 + 原生看片理解 + 词级时间戳精剪 + 语义空镜落位**，将本地口播（A-roll）与空镜（B-roll）素材自动编排并导出为可导入 **Adobe Premiere Pro** 的 **FCP7 XML** 工程（及可选校对版 `.srt` 字幕）。

## 核心特性

- **双模式工作流**
  - **标准自定义模式**：交互式选择口播剪辑节奏、空镜覆盖率、`.srt` 字幕导出与参考文稿对齐策略。
  - **`yzy` 规则模式**：`cache` 隔离输出、极速高密度波形精剪、严格按文稿顺序选条、顺拍摄顺序铺空镜与帧级零裸露跳剪校验。
- **原生看片建库**：通过并行子代理直接观看 `<100 MB` 的本地代理视频，无需依赖外部视觉 API。
- **精准口播精剪**：结合 `faster-whisper` 词级时间戳与 RMS 静音区间分析，支持对照参考文稿（`.docx` / `.txt` / `.md`）自动剔除重录、嘴瓢与长停顿。
- **自动导出与全量校验**：一键导出适配异分辨率自动缩放（`--auto-scale`）的 FCP7 XML 与可选 `.srt` 字幕，并通过 `validate_xml.py` 执行完整工程校验。
- **可选 BGM 配乐协同**：粗剪完成后可按需启用多幕配乐协同工作流（详见 `references/yzy-bgm-rules.md`）。

## 目录结构

```text
video-roughcut-pr/
├── SKILL.md                      # Skill 主入口与执行工作流定义
├── references/
│   ├── yzy-rules.md              # yzy 模式专属剪辑与校验规则
│   └── yzy-bgm-rules.md          # 可选多幕 BGM 配乐协同规范
└── scripts/
    ├── scan_project.py           # 扫描工程素材目录与参考文稿
    ├── make_proxies.py           # 压制 <100 MB 代理视频（支持 h264_nvenc / libx264）
    ├── transcribe_aroll.py       # faster-whisper 口播转写与静音区间提取
    ├── merge_broll_index.py      # 合并多批次空镜视觉索引
    ├── build_premiere_xml.py     # 生成 Premiere Pro FCP7 XML 与剪辑说明表
    ├── generate_srt.py           # 生成对齐校对版 .srt 字幕
    └── validate_xml.py           # XML、媒体引用、字幕与零跳剪全量校验
```

## 环境要求

- **Python**：3.10+（推荐 3.12）
- **FFmpeg / ffprobe**：已加入系统 `PATH`（支持 `h264_nvenc` 硬件编码，失败自动回退 `libx264`）
- **Python 第三方依赖**：
  ```bash
  pip install faster-whisper numpy
  ```
- **剪辑软件**：Adobe Premiere Pro（用于导入生成的 FCP7 XML 工程）

## 安装与使用

1. 将本仓库克隆到本地 Antigravity 的 Skills 目录（例如 `~/.gemini/config/skills/video-roughcut-pr`）：
   ```bash
   git clone https://github.com/Pickyan/video-roughcut-pr.git
   ```
2. **路径提示**：如果你本机的用户名或技能安装目录不同，请将 `SKILL.md` 与 `references/yzy-rules.md` 中的脚本路径调整为你的本机实际路径。
3. **触发方式**：在 Antigravity 对话中明确调用 `/video-roughcut-pr`（或提及 `video-roughcut-pr`、`粗剪skill`、`剪辑skill`），并指定需要处理的本地视频素材目录。

## 工作边界说明

- **不修改原始素材**：所有代理文件、中间索引与导出产物均严格输出在目标工程目录内。
- **专注粗剪阶段**：默认粗剪阶段不生成花字与动效，保留简洁干净的 Premiere 时间线供后续精修。
