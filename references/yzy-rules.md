# yzy 规则（yzy 模式）剪辑规范

当用户在 `/video-roughcut-pr` 启动时选择 **「yzy 规则（yzy 模式）」**，严格按以下整套规范执行，优先复现「极速高密度口播 + 按文档/拍摄顺序铺空镜 + V1 剪辑点对齐与零裸露跳剪」的成片质感。

---

## 1. 目录与文件隔离（`cache/` 统一输出）

1. **原始素材目录保持绝对干净**：所有代理、中间数据与导出工程统一写入 `<PROJECT_DIR>\cache`（即 `--project-dir "<PROJECT_DIR>\cache"`），绝不在原素材根目录生成散落文件，绝不修改任何原片或文稿。
2. **兼容根目录扁平口播结构**：支持口播原片直接放在 `<PROJECT_DIR>` 根目录、空镜在 `<PROJECT_DIR>\Broll`（或常见空镜目录名）、文稿在 `<PROJECT_DIR>` 的布局：
   ```powershell
   New-Item -ItemType Directory -Force -Path "<PROJECT_DIR>\cache" | Out-Null
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\scan_project.py" `
     --project-dir "<PROJECT_DIR>\cache" `
     --aroll-dir "<PROJECT_DIR>" `
     --broll-dir "<PROJECT_DIR>\Broll" `
     --script-file "<SCRIPT_FILE_IF_EXISTS>"
   ```
3. **文稿缺失提醒**：若目录中未扫描到 `.docx` / `.txt` / `.md` 口播文稿，应主动提醒用户确认是否需要补充文稿后再开始剪辑。

---

## 2. 默认剪辑偏好（选中 yzy 模式后自动应用）

- **口播剪辑节奏**：`极速高密度（句间缓冲 0.02–0.05s）`
- **参考文稿策略**：`严格按文稿顺序选条并纠偏`（存在参考文稿时）
- **空镜画面覆盖率**：`高覆盖 + 全跳剪遮挡`（目标约 **75%–82%** 空镜覆盖 + **18%–25%** 精选口播露脸节奏点）
- **导出 `.srt` 字幕**：默认 `否`（仅当用户明确要求时才额外导出）
- **交付节奏**：支持一步到位输出完整粗剪（`*_完整粗剪_pr.xml`）；若用户希望先审口播，可先导出纯口播版（`*_口播精剪_pr.xml`），用户确认后再保留原有 V1 时间线不变、叠加 V2 空镜并另存为 `*_完整粗剪_pr.xml`（双版本互不覆盖）。

---

## 3. 口播精剪规范（V1 轨道）

1. **严格剔除冗余与句内停顿**：
   - 彻底剔除重录、嘴瓢、卡壳、咳嗽、清嗓、滑提词器与长停顿。
   - 不仅句间紧切，**单段内部出现 `>= 0.25s` 的静音/气口也必须切分剔除**；首尾冗余静音不超过 `0.10s`。
2. **10ms RMS 波形防漂移校准（防吞字/防残音核心）**：
   - 不盲信 Whisper 词级时间戳（可能相对真实波形存在 `0.10–0.20s` 偏早漂移）。
   - 口播精剪子代理（`self`）必须结合原生看片（`read_file` 观看代理视频）、`*_audio.wav` 的 **10ms RMS 包络** 与 `quiet_spans_below_42db` 精确校准每段 `in_sec`/`out_sec`。
   - 重点排查 Whisper 未转录的隐藏误起音（半字卡壳、句尾拍手/清嗓等），并对高难句内紧切点做拼接听测核验。
3. **多条重录优选**：
   - 严格按参考文稿逐句核对（零漏句、零重复条、顺次一致），自动校正 Whisper 错别字。
   - 多遍流畅重录并存时，结合代理视频画面优先选择眼神直视镜头、手势自然、收尾语气稳健的一条。

---

## 4. 空镜建库与落位规范（V2 轨道）

1. **全量原生看片建库**：
   - 按每批最多 7 条、每波最多 4 个并行 `self` 子代理用原生 `read_file` 观看全部空镜代理，生成 `broll_batch_N.json` 并运行 `merge_broll_index.py` 合并为 `broll_index.json`。
   - 每条空镜必须精确标出干净稳定的 `usable_segments`（避开举机晃动、失焦拉风箱、中途换手/调机位间隙与 NG 段），实际落位时每段 V2 的源素材 `[in, out]` 必须 **100% 落在合并后的可用段内**。
2. **按文档与拍摄先后顺序匹配**：
   - 空镜素材（尤其是主相机按编号递增的素材，以及配套演示动画/外拍素材）通常按照文案前后顺序拍摄；编排 V2 时优先顺应拍摄顺序与文案卖点逐句对应，形成「说到即看到」的动作卡点（如示范动作前后连切、三件套依次快切等）。
3. **剪辑点对齐与「零裸露跳剪」铁律**：
   - **优先对齐 V1 剪辑点**：空镜的开始（口播 → 空镜）、结束（空镜 → 口播）以及空镜间的切换，优先精确吸附到 V1 口播剪辑点（帧级对齐）。
   - **0 处裸露跳剪（Zero Exposed V1 Jump Cuts）**：全片每一处 V1 口播拼接点（尤其是重录跳剪与大幅跨越点），必须满足以下四种遮挡方式之一：
     1. 同一条空镜横跨该 V1 剪辑点；
     2. 在该 V1 剪辑点处由口播切入空镜（A-roll → B-roll）；
     3. 在该 V1 剪辑点处由空镜切回口播（B-roll → A-roll）；
     4. 在该 V1 剪辑点处由空镜 A 切换至空镜 B。
     **严禁在 V2 为空时让两段相邻的 V1 剪切口播直接跳切露脸！**
   - **保留精选口播露脸点**：在单段完整、无内部跳剪且表现力强的位置（开场引入、比划手势、情绪总结、段落转场、温暖结尾）留白给 V1 口播露脸，避免全程铺满空镜导致疏离感。

---

## 5. 混帧率、分辨率缩放与全量校验

1. **导出 Premiere XML（开启自动缩放）**：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\build_premiere_xml.py" `
     --project-dir "<PROJECT_DIR>\cache" `
     --sequence-name "<SEQ_NAME>" `
     --auto-scale
   ```
   - V2 若包含与主序列不同帧率的素材（如 30fps / 60fps 动画或手机素材落入 59.94fps 序列），`<file>` 保留原生帧率与总帧数，`<clipitem>` 自动按序列时基换算入/出点，保证 100% 原速且不截断。
   - `--auto-scale` 会为分辨率低于序列的素材（如 1080p → 4K）自动附加 Premiere 标准 `Basic Motion` `Scale` 滤镜铺满画布。
2. **全量校验（含帧级零裸露跳剪检查）**：
   ```powershell
   python "C:\Users\Admin\.gemini\config\skills\video-roughcut-pr\scripts\validate_xml.py" `
     --project-dir "<PROJECT_DIR>\cache" `
     --media-root "<PROJECT_DIR>" `
     --sequence-name "<SEQ_NAME>" `
     --check-zero-jump-cuts
   ```
   必须退出码为 0、输出 `VALIDATION PASSED` 且 `Exposed V1 jumps : 0 / N`。

---

## 6. 粗剪完成后可选：多幕 BGM 配乐协同（yzy BGM 规则）

若用户在粗剪完成后要求配 BGM，直接读取并执行 `references/yzy-bgm-rules.md`：按成片分 2–3 幕给出 Gemini 网页端纯音乐提示词（不走代码合成）→ 用户生曲放进 `cache\bgm_raw\` → 原生试听并完成毫秒级卡点、Drop 避让、`-14 dB` 动态人声闪避与独立 BGM 音轨 XML 导出。
