# 中文小说 AI 配音系统：MOSS-TTS + MOSS-TTSD 双引擎方案

> 目标：将中文小说自动转化为多人角色有声书。采用独立旁白 +
> 人物对白的配音形式，典型角色数量为 5～10 人，每天处理不超过 10
> 本，个人使用，本地 GPU 部署。

## 1. 需求与总体决策

项目属于小说音频化（Audiobook Generation），而不是单纯的多人对话 TTS。

小说内容主要分为：

  内容类型         示例                           配音要求
  ---------------- ------------------------------ ------------------------
  叙述旁白         夜幕降临，城市陷入沉寂         固定旁白音色、自然叙事
  人物对白         "你为什么要骗我？"             固定角色音色、情绪表达
  叙述与对白交替   他转过身，冷冷地说："出去！"   旁白与对白衔接自然

推荐采用双引擎架构：

-   **MOSS-TTS**：负责独立旁白，包括环境描写、人物动作、心理活动、章节开场和结尾。
-   **MOSS-TTSD**：负责人物对白，包括双人对话、多人交谈和带情绪变化的连续对白。
-   **统一剧本中间层**：管理全书角色
    ID、场景、生成顺序、参考音频和音频时间轴。
-   **FFmpeg**：负责音频拼接、响度统一、停顿处理和最终编码。

不要把旁白和对白简单地逐句拆开生成。应尽量按自然段或完整对话场景组织生成任务，以减少韵律和上下文断裂。

## 2. 模型分工与版本选择

### 2.1 MOSS-TTS：旁白引擎

第一阶段使用 MOSS-TTS Local 1.7B 建立旁白基线。

主要负责：

-   环境与场景描述；
-   人物动作和心理活动；
-   章节开场、章节结尾；
-   独立旁白补录；
-   失败片段的局部重生成。

后续可将 MOSS-TTS Local v1.5 4B
作为质量升级候选。不要一开始就部署所有模型版本。MOSS-TTS
的不同版本可能采用不同架构，不能仅根据参数量将其视为线性升级关系。

官方项目：<https://github.com/OpenMOSS/MOSS-TTS>

### 2.2 MOSS-TTSD：多人对白引擎

使用 MOSS-TTSD v1.0 作为多人对白候选。

主要负责：

-   男女主角对话；
-   2～5 人连续对话；
-   多人物争论；
-   带有情绪变化的对白；
-   同一场景中连续的说话人轮换。

需要注意：MOSS-TTSD 的单次任务说话人数量存在上限，按当前方案应以最多 5
个说话人组织单个生成任务。全书有 5～10
个角色并不意味着要把所有角色同时传入模型。调度系统应根据每个场景实际出现的人物动态选择说话人。

官方项目：<https://github.com/OpenMOSS/MOSS-TTSD>

### 2.3 推荐版本组合

  组件         第一阶段选择          后续候选
  ------------ --------------------- ------------------------
  旁白         MOSS-TTS Local 1.7B   MOSS-TTS Local v1.5 4B
  多人对白     MOSS-TTSD v1.0 8B     根据官方后续版本评估
  音频后处理   FFmpeg                FFmpeg

模型能力、输入格式、说话人上限、最大生成时长和许可证，应以实际部署版本的官方模型卡及代码为准。不要把官方宣称的最长生成时长直接当作生产环境推荐的切块长度。

## 3. 全书角色管理

建议为每本小说建立固定角色档案。示例：

  角色 ID   人物     声音配置       使用模型
  --------- -------- -------------- -----------
  N001      旁白     沉稳、自然     MOSS-TTS
  S001      男主     低沉、磁性     MOSS-TTSD
  S002      女主     清晰、温柔     MOSS-TTSD
  S003      男配     年轻、活泼     MOSS-TTSD
  S004      女配     成熟、冷静     MOSS-TTSD
  S005      反派     低沉、压迫感   MOSS-TTSD
  S006      老者     苍老、沙哑     MOSS-TTSD
  S007      配角 A   中性、平稳     MOSS-TTSD
  S008      配角 B   清亮、急促     MOSS-TTSD

每个角色档案至少保存：

-   全书固定的 `speaker_id`；
-   角色名称和别名；
-   角色描述；
-   参考音频路径；
-   参考音频对应文本；
-   音色生成配置及模型版本；
-   人工校正记录。

旁白使用独立的 `N001`
音色档案。人物对白使用固定角色参考音频，跨章节、跨场景不得随意更换。

### 3.1 场景级说话人映射

TTSD 的 `[S1]`、`[S2]`
等标记是当前任务内部的说话人槽位，不应直接作为全书永久角色 ID。

调度系统需要维护映射：

`全书 speaker_id → 当前 TTSD 任务 speaker slot`

例如某场景只包含 `S001`、`S004` 和 `S006`，本次任务可以映射为：

  全书角色 ID   当前任务槽位
  ------------- --------------
  S001          S1
  S004          S2
  S006          S3

下一场景可以重新分配槽位，但必须继续绑定各自正确的参考音频和参考文本。

### 3.2 超过 5 个角色的场景

当一个场景涉及 6～10 个角色时：

1.  根据自然对话边界切分任务；
2.  每个任务只传入实际参与的说话人；
3.  相邻任务保留必要的上下文；
4.  任务间保存角色映射；
5.  拼接时检查对话轮次和停顿。

不要在一句话中间切分，也不要为了满足说话人数量上限而改变原文的对话顺序。

## 4. 生产系统架构

``` text
小说导入
  TXT / EPUB / DOCX
       |
       v
LLM 小说解析
  - 人物识别与别名归一
  - 旁白与对白识别
  - 对白说话人归属
  - 情绪与语气标注
  - 场景划分
       |
       v
Audiobook Script IR（统一剧本中间层）
  - 固定角色 ID
  - 文本与生成顺序
  - 场景和上下文
  - 情绪、语速、停顿
  - 模型与参考音频配置
       |
       +------------------------+
       |                        |
       v                        v
Narration Worker          Dialogue Worker
MOSS-TTS                  MOSS-TTSD
旁白生成                  多人对白生成
       |                        |
       +-----------+------------+
                   |
                   v
Audio Segment Manager
  - 片段顺序恢复
  - 音频校验
  - 失败重试
  - 局部重生成
  - 元数据保存
                   |
                   v
FFmpeg 后处理
  - 音量与响度统一
  - 停顿和片段衔接
  - 章节合并
  - 编码
                   |
                   v
MP3 / M4B 有声书
```

## 5. 统一剧本中间层（Audiobook Script IR）

不要让 LLM 直接生成模型调用参数。LLM
应输出结构化剧本，由后端校验后转换成对应模型的输入格式。

示例：

``` json
{
  "book_id": "book_001",
  "chapter_id": "chapter_001",
  "scene_id": "scene_001",
  "segments": [
    {
      "index": 1,
      "type": "narration",
      "speaker_id": "N001",
      "text": "夜幕降临，城市逐渐安静下来。",
      "emotion": "calm",
      "engine": "moss_tts"
    },
    {
      "index": 2,
      "type": "dialogue",
      "speaker_id": "S001",
      "text": "你为什么现在才回来？",
      "emotion": "angry",
      "engine": "moss_ttsd"
    },
    {
      "index": 3,
      "type": "dialogue",
      "speaker_id": "S002",
      "text": "我有自己的理由。",
      "emotion": "sad",
      "engine": "moss_ttsd"
    }
  ]
}
```

生产数据建议增加以下字段：

  字段                          用途
  ----------------------------- ------------------------------------
  `reference_audio`             角色参考音频路径
  `reference_text`              参考音频对应文本
  `generation_status`           生成状态
  `audio_path`                  生成文件路径
  `duration_ms`                 片段时长
  `model_version`               模型版本
  `retry_count`                 重试次数
  `input_hash`                  输入内容与配置哈希，用于缓存和幂等
  `created_at` / `updated_at`   任务时间

建议为每个片段生成稳定
ID，并以输入文本、模型版本、角色参考音频和生成参数计算缓存键。这样模型升级后可以选择性重生成，而不是重复生成整本小说。

## 6. 文本切分与生成策略

### 6.1 旁白

MOSS-TTS 旁白任务建议：

-   按自然段合并文本；
-   同一场景中的连续叙述尽量放在同一任务；
-   不要把每句话都独立生成；
-   对话前后的叙述保留必要上下文；
-   章节之间固定使用同一旁白参考音频；
-   失败时只重生成对应段落或场景。

### 6.2 多人对白

MOSS-TTSD 对白任务建议：

-   按完整对话场景分组；
-   保留原始对话顺序；
-   为当前任务中的每个角色提供正确的参考音频和参考文本；
-   使用任务内部说话人槽位标记；
-   超过说话人上限时，在自然对话边界拆分；
-   任务之间保留上下文，避免情绪和语义断裂。

### 6.3 上下文与情绪

LLM
不应只负责判断谁在说话，还应维护场景和人物状态。例如角色从愤怒转为悲伤，后续语气应符合上下文。

情绪标签需要先映射到模型实际支持的控制方式。模型不支持的标签不能直接假设会生效，应在适配层转换或忽略，并保留原始标注供后续优化。

## 7. RTX 4090 单 GPU 部署方案

### 7.1 推荐硬件

  组件         建议
  ------------ -----------------------
  GPU          RTX 4090 24GB
  CPU          8 核以上
  内存         64GB
  系统         Ubuntu
  存储         NVMe SSD
  音频处理     FFmpeg
  任务管理     Redis + Python Worker
  元数据存储   PostgreSQL 或 SQLite

第一阶段不需要 Kubernetes，也不需要多 GPU 并行。

### 7.2 权重显存理论值

以 BF16 计算，仅模型参数权重大致为：

  模型                    参数量   BF16 权重理论大小
  --------------------- -------- -------------------
  MOSS-TTS Local            1.7B            约 3.4GB
  MOSS-TTS Local v1.5         4B              约 8GB
  MOSS-TTSD                   8B             约 16GB

这些数字不包含音频 Tokenizer、KV Cache、CUDA
工作区和推理框架开销。实际峰值显存必须通过完整推理测试测量。

4090 24GB 不应被视为一定能稳定运行 TTSD 8B BF16
的保证。需要根据官方推理实现、精度、静态显存预算和输入长度验证。

### 7.3 第一阶段：模型互斥加载

先采用单 GPU、模型互斥加载：

``` text
旁白任务
  -> 加载 MOSS-TTS
  -> 批量生成旁白片段
  -> 保存结果
  -> 释放模型

对白任务
  -> 加载 MOSS-TTSD
  -> 批量生成对白片段
  -> 保存结果
  -> 释放模型
```

模型切换会带来加载延迟，但显存管理更简单，适合先建立稳定生产系统。

如果实测两个模型可以同时常驻且显存峰值有足够余量，再考虑双模型常驻。不要在没有测量的情况下同时加载
4B 和 8B 模型。

### 7.4 TTSD 推理路径

优先按照官方仓库当前版本的安装说明和示例部署。官方提供 Transformers 和
SGLang 相关推理路径；批量生产可以优先评估官方 SGLang 分支。

仓库：

-   <https://github.com/OpenMOSS/MOSS-TTSD>
-   <https://github.com/OpenMOSS/sglang>

示例命令（以仓库当前版本文档为准，执行前核对分支和参数）：

``` bash
git clone https://github.com/OpenMOSS/sglang \
  -b moss-ttsd-v1.0-with-cat

hf download OpenMOSS-Team/MOSS-TTSD-v1.0 \
  --local-dir ./models/MOSS-TTSD-v1.0

hf download OpenMOSS-Team/MOSS-Audio-Tokenizer \
  --local-dir ./models/MOSS-Audio-Tokenizer

python scripts/fuse_moss_tts_delay_with_codec.py \
  --model-path ./models/MOSS-TTSD-v1.0 \
  --codec-model-path ./models/MOSS-Audio-Tokenizer \
  --save-path ./models/MOSS-TTSD-Fused

sglang serve \
  --model-path ./models/MOSS-TTSD-Fused \
  --delay-pattern \
  --trust-remote-code \
  --port 30000 \
  --host 127.0.0.1
```

显存紧张时，按官方文档评估 `--mem-fraction-static`
等参数。不要直接照搬未经本机验证的显存比例。

### 7.5 MOSS-TTS 推理路径

先根据 MOSS-TTS 官方仓库部署 Local
1.7B，验证旁白质量、音色稳定性和显存占用。再评估 Local v1.5 4B
是否值得升级。

官方仓库：<https://github.com/OpenMOSS/MOSS-TTS>

不同版本的模型结构和推理接口可能不同，部署脚本应以所选模型版本对应的官方示例为准，不要将其他版本的启动命令直接套用。

## 8. 任务队列与 GPU 调度

建议使用 Redis 管理任务，GPU Worker 通过独占锁控制模型加载和推理。

  队列                任务               优先级
  ------------------- ---------------- --------
  `tts:narration`     旁白生成                2
  `tts:dialogue`      多人对白生成            1
  `tts:retry`         失败片段重生成          3
  `tts:postprocess`   音频后处理              4

推荐调度逻辑：

1.  小说解析完成后生成场景任务；
2.  旁白和对白任务分别入队；
3.  GPU Worker 根据当前模型状态执行任务；
4.  同模型任务尽量批量处理，减少模型切换；
5.  每个音频片段生成后立即持久化；
6.  失败任务进入重试队列，不重新生成整本小说；
7.  生成完成后由后处理 Worker 按原始顺序恢复音频。

初期将模型推理 `batch_size` 设置为
1，先验证显存、稳定性和输出质量，再逐步增加并发或批处理规模。CPU
音频后处理可以与 GPU 推理并行。

## 9. 性能与质量评估

不要直接使用模型 Demo 的 RTF 推算整本小说的生产时间。

定义：

``` text
RTF = 音频生成耗时 / 生成音频时长
```

例如 RTF = 0.1，表示生成 1 小时音频理论上需要约 6 分钟推理时间。

完整生产时间还包括：

``` text
T_total =
  T_parse
  + T_narration
  + T_dialogue
  + T_model_switch
  + T_postprocess
```

建议建立统一测试集：

  测试项目     测试内容
  ------------ -----------------------------
  旁白         500 字连续叙述
  男女对话     10 轮对话
  多人对话     5 个角色连续切换
  情绪         愤怒、悲伤、兴奋、低声表达
  长文本       5000 字连续章节
  音色一致性   同一人物跨 10 个片段
  推理性能     生成 1 小时最终音频所需时间

需要记录：

-   旁白和对白各自的 RTF；
-   中文 CER 或人工校对错误率；
-   角色归属准确率；
-   音色相似度及人工听感评分；
-   长文本音色漂移；
-   GPU 峰值显存；
-   模型切换耗时；
-   片段失败率和重试次数；
-   章节间响度差异。

## 10. 开发计划

### 阶段一：模型验证

-   部署 MOSS-TTS Local 1.7B；
-   部署 MOSS-TTSD 8B；
-   制作 8 个角色的参考音频；
-   测试旁白、双人对白和五人对白；
-   记录音质、RTF、峰值显存和模型切换耗时。

### 阶段二：小说解析系统

-   TXT / EPUB 导入；
-   人物识别和别名归一；
-   旁白与对白识别；
-   对白说话人归属；
-   情绪识别；
-   场景划分；
-   人物声音档案；
-   人工校正界面或校正数据格式。

### 阶段三：自动配音生产

-   建立 MOSS-TTS 和 MOSS-TTSD 两类 Worker；
-   Redis 任务调度；
-   GPU 模型加载与显存管理；
-   失败重试和断点续跑；
-   音频片段校验；
-   FFmpeg 音频拼接；
-   MP3 / M4B 输出。

### 阶段四：质量优化

-   旁白和对白衔接优化；
-   情绪与语速优化；
-   音色一致性检测；
-   ASR 自动语音识别校验；
-   局部片段重新生成；
-   章节音量与响度统一。

## 11. 第一版最终配置

  项目           选择
  -------------- --------------------------
  旁白模型       MOSS-TTS Local 1.7B
  旁白升级候选   MOSS-TTS Local v1.5 4B
  多人对白模型   MOSS-TTSD v1.0 8B
  GPU            RTX 4090 24GB
  内存           64GB
  推理方式       单 GPU、模型互斥加载起步
  任务调度       Python + Redis
  元数据         PostgreSQL 或 SQLite
  音频处理       FFmpeg
  输出           章节 MP3 / 完整 M4B

第一版暂不引入 Kubernetes，也不做多 GPU
并行。优先把剧本解析、角色档案、两套推理引擎、任务调度和音频生产流水线跑通。

## 12. 官方项目与资料

-   MOSS-TTS：<https://github.com/OpenMOSS/MOSS-TTS>
-   MOSS-TTSD：<https://github.com/OpenMOSS/MOSS-TTSD>
-   MOSS-TTS 文档：<https://github.com/OpenMOSS/MOSS-TTS/tree/main/docs>
-   MOSS-TTSD
    模型卡：<https://github.com/OpenMOSS/MOSS-TTS/blob/main/docs/moss_ttsd_model_card.md>
-   OpenMOSS SGLang：<https://github.com/OpenMOSS/sglang>

> 部署前应重新核对官方仓库中的模型版本、权重许可、说话人数量限制、最大生成时长、推理参数和安装命令。本文中的显存数字是权重理论估算，不是完整推理显存保证。
