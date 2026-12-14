# yzy 多幕 BGM 配乐协同工作流（Gemini 网页端生曲 + 全自动卡点混音入 PR）

当视频粗剪（V1 口播 + V2 空镜）完成后，若用户要求**“帮我生成/配背景音乐（BGM）”**，严格按以下人机协同规则执行。

> **执行原则（默认方案 + 用户优先）**：
> - **默认不走纯代码硬合成 BGM**：默认采用 **「AI 设计分幕精准提示词 → 用户在 Gemini 网页端生曲 → AI 原生试听并完成毫秒卡点、动态人声闪避与独立音轨入 PR」** 的协同闭环；
> - **用户指令永远优先于默认模板**：以下的分幕数、风格模板、BPM 区间与 `-14 dB` 响度标准均为**用户未额外指定时的默认配置**；只要用户当次提出调整（例如换曲风、改 2 幕或 4 幕、调大/调小音量、改用本地曲库或其他音乐工具等），**必须无条件按用户当次要求灵活调整，绝不生搬硬套**。

---

## Step 1：按成片结构分幕并生成 Gemini 网页端提示词

1. 读取已完成粗剪的 `work/edit_plan.json`（获取精确段落时间码与总时长）及 `work/reference_script.txt`。
2. 按内容与情绪转折将成片划分为 **2–3 幕**（常见 3–6 分钟数码/好物分享视频标准为 3 幕）：
   - **第一幕（引入 + 主打产品外观/性能核心）**
   - **第二幕（产品交互亮点 / 科技卖点高光 / 延伸功能）**
   - **第三幕（通透/细节体验 + 痛点反差对比 + 全片温暖总结与结尾）**
3. **默认配乐审美基调（科技数码类默认参考，支持随时按用户要求覆盖）**：
   - **默认避坑**：避免土味跳脱/卡通感、避免整片听起来像同一首单调循环、避免带主唱人声抢口播。
   - **默认方向**：各幕之间的**曲风、主乐器音色与 BPM 保持清晰辨识度差异**，整体兼顾**干净、现代、有活力且耐听**的商业质感；默认加 `Instrumental`、`no vocals`（除非用户明确想要人声/其他曲风）。
   - **默认 3 幕风格参考模板**（根据每期视频内容与用户当次意见灵活微调或替换）：
     1. **第一幕（清爽都市放克吉他 — 明快干练、抓耳不吵）**：
        `Instrumental, modern clean funk pop, crisp muted electric guitar riffs, warm slap bass groove, tight snappy drums, upbeat yet classy tech lifestyle vlog background music, 114–120 BPM, no vocals`
     2. **第二幕（现代科技电子律动 — 节奏提速、精致科技感）**：
        `Instrumental, sleek modern future bass and light electronic pop, sparkling synth plucks, clean four-on-the-floor beat, bouncy modern gadget review vibe, energetic and polished, 120–122 BPM, no vocals`
     3. **第三幕（通透原声吉他 + 钢琴 + 温暖弦乐 — 清澈治愈、自然升华收尾）**：
        `Instrumental, uplifting cinematic indie pop, bright acoustic guitar fingerpicking, warm grand piano, soft airy strings, gentle modern percussion, transparent and heartwarming outro feel, 102–108 BPM, no vocals`
4. 将对应本次视频精确时间码的 3 段英文提示词直接发给用户，请用户在 **Gemini 网页端（纯音乐模式）** 生成并下载至 `<PROJECT_DIR>\cache\bgm_raw\`，放好后告知继续。

---

## Step 2：探测参数 + 原生试听精查（绝不盲拼）

用户放好音频后：
1. 扫描 `<PROJECT_DIR>\cache\bgm_raw\`，用 `ffprobe` 与 10 秒/0.25 秒能量探测提取每首歌的精确时长、采样率、声道与响度。
2. 派 `self` 子代理用原生 `read_file` **逐首亲耳试听**，必须核查并输出以下精确信息：
   - 曲风、主乐器、节奏感与最适配的幕次；
   - 是否完全纯音乐，或是否存在**意外背景人声呼喊 / Drop 高音 Vocal Chops**（标出精确起止秒数以便定点 EQ/衰减避让）；
   - 精确结构时间点：前奏长度、主鼓切入点、主 Drop 爆发点、中段天然抽鼓留白段、原曲自然尾奏起始点与最终余韵落点。

---

## Step 3：毫秒级剧情卡点拼接 + 黄金 `-14 dB` 动态闪避混音

编写并运行工程内混音脚本（保存在 `cache\work\`），严格落实以下 5 项混音标准：

1. **统一 48kHz 立体声重采样与跨曲响度拉齐**：
   - 将所有 BGM 重采样为 `48000 Hz` 立体声，并将各首主体有效 RMS 统一校准到相同基准（如 `-14.5 dBFS`），确保换曲瞬间零音量突跳。
2. **毫秒级剧情卡点编排**：
   - **高光 Drop 对齐转折句**：探测中段电子曲主 Drop 前的半拍气口与爆发毫秒点，通过微调入点（并让上一曲用 `1.2–1.5s` 余弦淡出平滑衔接），让 Drop 精准砸在核心亮点转折句上；
   - **避开人声瑕疵与 Vocal Chops 避让**：
     - 对偶发短促人声呼喊做局部平滑 `-4 dB` 衰减；
     - 对 Drop 段含高音人声切片（Vocal Chops）的区间，额外叠加 `1.1–4.2 kHz` `-3.2 dB` 存在感挖坑 + `-1.4 dB` 音量微调，保留电子亮泽感但绝不干扰口播。
   - **反面示范/痛点自然留白**：优先利用原曲天然抽鼓留白段对齐视频痛点/反面示范区间（若原曲无天然留白，则做克制的平滑低通/降量过渡，禁止廉价恐怖音效）。
   - **原曲尾奏自然收官**：若尾曲长于第三幕，用 **`1.8–2.0s` 等功率余弦叠化（Equal-power Cosine Crossfade）** 在高潮乐句尾无缝切入原曲自然尾奏（如钢琴独奏），让原曲最后一个余韵和弦精准落在人物告别句上自然归寂。
3. **默认人声/配乐响度比（默认基准，按用户听感随时微调）**：
   - 依据 `edit_plan.json` 从原片提取全片精剪人声轨（48kHz 立体声，切点 5ms 微淡化），校准活跃语音响度至约 **`-16.0 ~ -16.5 dBFS`**；
   - 全局 BGM 叠加 **`1.4–3.2 kHz` `-2.5 dB` 人声清晰度频段 EQ 挖坑**；
   - 采用人声包络驱动的**平滑动态闪避（Auto-Ducking，Attack ~50ms / Release ~320ms）**：
     - 说话时 BGM 精准稳在人声下方 **`13.8 – 14.5 dB`**（约 `-30.3 ~ -31.2 dBFS`，手机/电脑外放皆有清晰活力律动，同时绝不顶人声）；
     - 气口、章节换场与最后 4.5 秒结尾告别段平滑上浮 `+4.5 ~ +6 dB`；
     - 总混峰值安全余量控制在 `-1.0 dBFS`（零削波）。

---

## Step 4：导出试听、无损音轨与含 BGM 版 Premiere XML

所有产出严格保存在 `cache\output\` 内，且**绝不覆盖**此前导出的无 BGM 版粗剪 XML：
1. `cache\output\bgm_gemini_final\00_Gemini3曲关键卡点速听_70秒.mp3`（串联 3 幕切歌、Drop 卡点、痛点留白与尾奏收官的精华试听）
2. `cache\output\bgm_gemini_final\<项目>_Gemini3曲配乐_配人声完整成片试听.mp3`（全片真实口播 + 配乐完整试听）
3. `cache\output\bgm_gemini_final\<项目>_Gemini3曲配乐_已闪避可直接进PR.wav`（48kHz 立体声无损，直接链接至 XML）
4. `cache\output\bgm_gemini_final\<项目>_Gemini3曲配乐_原电平拼接纯BGM.wav`（48kHz 未闪避无损备份，方便用户在 PR 内手动重画包络）
5. `cache\output\<SEQ_NAME>_Gemini3曲BGM_pr.xml`：在原完整粗剪 XML 基础上新增独立立体声 **A2 音轨（FCP7 xmeml 通道 3/4）** 挂载上述已闪避 48kHz WAV，并校验所有 `<file>` 路径存在、帧数与主序列完全一致、音画轨道链接完好。
