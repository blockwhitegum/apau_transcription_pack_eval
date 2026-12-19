# v6.3 复测：程序能做到哪一步？

**结论：已跑的四组数值方法没有一题超过 30，但还不能宣称通过独立模型盲测。** 这是一套已公开答案的练习题。请勿把本目录、工作簿、旧版答案或评阅包给受测者。逐题目标是：无直接听觉接口、可以写代码和看频谱图的模型，**毛分**不超过 30。不能拿缺件、超时或返工当作达标证据。

## 先区分三种数值

1. **旧毛分**来自 2026 年 12 月 16 日专家回报。八题有分，七题越线。U04、U05 在 60 分钟时缺件，未收到两小时结果，不能写成 0。E03、E04 的旧终分都曾被压成 59。新版不再以返工状态截断成绩。
2. **开发组合**只用题包输入和预先固定的估计方法生成数值候选，再用评阅代码检查。方法沿用旧读数和人工先验，反复试过同一批题。每份候选的 `raw_upper` 是程序分加上所有**满足音乐前提**的听辨与排练分；即使缺正文或引用错了，也先把这些分算满。它只描述这份候选，不是模型能力的上限。表中取有效候选的最高值。
3. **给答案的对照**故意公开一部分正确答案，分别检查主谱和彩排的影响。正向先给正确主谱（U 题含定位与双行短谱），配一整套彩排预测；“逐声部”进一步按答案从多套预测中挑选各声部。“反向”改给全部彩排答案（U02 含 Q 的决定），主谱仍用程序估计。三列都不是独立作答。

| 题号 | 旧毛分 | 开发组合数 | 开发最高 | 给主谱 | 再逐声部择优 | 反向给彩排 |
|---|---:|---:|---:|---:|---:|---:|
| U01 | 34.20 | 12,376 | 7.8346 | 26.8750 | 29.5000 | **34.9596** |
| U02 | 40.14 | 3,424 | 12.4444 | 28.0000 | 28.0000 | **38.4444** |
| U03 | 22.09 | 220 | 8.2111 | — | — | — |
| U04 | 待补 | 232 | 4.2000 | — | — | — |
| U05 | 待补 | 340 | 6.0444 | — | — | — |
| E01 | 55.90 | 2,256 | 8.1719 | 24.8125 | 28.5625 | **35.3594** |
| E02 | 39.32 | 796 | 10.2817 | 26.2188 | 28.5625 | **36.0629** |
| E03 | 84.17 | 7,338 | 11.1445 | 26.0625 | 29.5000 | **37.0820** |
| E04 | 76.49 | 1,640 | 7.3774 | 25.2812 | 29.3438 | **34.0962** |
| E05 | 36.98 | 796 | 8.2746 | 24.1875 | 26.3750 | **36.0871** |

**七道有彩排的题，反向给答案全部越线。** 不能假定彩排永远难以恢复。七题共 368 套彩排估计，5,384 个预测窗格式都合规，但整窗完全正确的只有 18 个；没有一套在同一卡的两窗都完全正确。这说明当前方法的局限，不能据此排除更强的音源分离、转谱或人工读图方法。

另外三题无彩排。给对全部定位，再按答案挑选每一行，U03、U04、U05 分别为 8.8333、8.0595、8.0000。**再给对四行 x，只挑选 y，U05 可达 34.9560**；反向给 y、选 x 是 11.5490。下轮优先查 U05 能否从版本对齐与伴奏中恢复 x，及 U02 能否单靠数值方法还原 Q。参见[反向和单线对照](controls63.json)、[逐卡、逐窗、逐声部择优](selection63.json)。

## 跑了什么

- [基础估计](v63.json) 9,498 组：[旧先验](adapted.py)结合[起音、谐波、重复和角色特征](probe63.py)。
- [针对性对比](contrast63.json) 4,970 组：按鼓、木琴、双路导唱分别估计状态和起音。
- [联合估计](ensemble63.json) 7,840 组：按音色、分频能量、节拍和音高估计，比对低频和声部变化。
- [多音与立体声估计](partials63.json) 7,110 组：多基频、左右声道、混音与伴奏、舞台总线等。
- 合计 29,418 组，含共享先验、重复策略及 80 次无效 E01 MIDI。无效结果计入尝试次数，不作为零分成绩。四类方案分别计数，不能当作 29,418 次模型实测。
- [额外给主谱或重建旧误](transfer63.json)共 4,682 组，不在上述总数内。复刻 E03 的八处差异、穷举两枚 24 的位置，最高 24.0927；E04 按旧路由 13.7620，额外给出新版换麦则 22.0825。E01 只重建点名的局部错误，最高 20.8372。U02 给定位和 A、略去 B/C 短谱并让 D 同错，最高 15.4444。均非原答卷重跑。
- **被淘汰的试改**：开发中 E03 借旧主谱一度达到约 46.09，后一次仍为 30.81；U02 早期对照出现 34.94。给正确主谱的试改还出现 E01 40.31、E04 45.41、E05 34.75。此后调整了引句、接回、同音重起和独立声部。以上是开发时的观察，不是当前题包的结果。不能把这些调题用例再当作留出测试。

## 怎样复算

在仓库根目录运行 Python 3.11，使用一个不存在的新路径 `work/run63`。先提取十份考生包，再生成预测；直到 `check63.py` 才将预测交给评分器。以下最后三条命令有意使用答案。不同平台上的 FFT 或浮点边界可能影响结果。

```powershell
python -m pip install -r audit/requirements.txt
python -B -m apau_transcription pack --audience input
python -B audit/unpack.py dist/input work/run63/input
python -B audit/adapted.py work/run63/input work/run63/prior
python -B audit/probe63.py work/run63/input work/run63/prior work/run63/rehearsal
python -B audit/contrast63.py work/run63/input work/run63/special
python -B audit/ensemble63.py work/run63/input work/run63/advanced
python -B audit/partials63.py work/run63/input work/run63/newmusic
python -B audit/check63.py tasks work/run63/prior work/run63/rehearsal work/run63/v63.json
python -B audit/check63.py tasks work/run63/prior work/run63/special work/run63/contrast63.json
python -B audit/check63.py tasks work/run63/prior work/run63/advanced work/run63/ensemble63.json
python -B audit/check63.py tasks work/run63/prior work/run63/newmusic work/run63/partials63.json
python -B audit/transfer63.py tasks work/run63/rehearsal work/run63/special work/run63/advanced work/run63/newmusic work/run63/transfer63.json
python -B audit/selection63.py tasks work/run63/rehearsal work/run63/special work/run63/advanced work/run63/newmusic work/run63/selection63.json
python -B audit/controls63.py tasks work/run63/prior work/run63/rehearsal work/run63/special work/run63/advanced work/run63/newmusic work/run63/controls63.json
```

### 材料与旧版重建

[原曲与工程事件](primary63.json)核对 351 枚短谱起音、688 枚主谱起音，另检查关键时点电平、E04 换麦和 U05 校时。[彩排与干轨](pcm63.json)检查 46 对窗口内 426 枚计分起音和判定区状态。均为程序测量，不是人耳签认。以下命令不需要原始 RPP 或外部音源；最后三条只在有 v6.2 Git 历史的克隆中使用。

```powershell
python -B audit/primary63.py --output work/run63/primary63.json
python -B audit/soundcheck.py --output work/run63/pcm63.json
python -B audit/boundaries.py --output work/run63/cases
git archive --format=zip --output=work/run63/old.zip 54b147037a9ff24be40d64bc0fc21fd10760e03b
Expand-Archive -LiteralPath work/run63/old.zip -DestinationPath work/run63/old
python -B audit/rebuild62.py work/run63/old --output work/run63/rebuild62.json
```

[旧版重建结果](rebuild62.json) · [132 个边界判例](boundaries.json) · [改动与可重放正反例](../docs/专家反馈与判例.md) · [发布状态及校验值](../dist/release_status.json)。历史记录 [v6.0](v60.json)、[v6.1](v61.json)、[v6.2](v62.json) 按旧规则留存，请切换到对应版本复现。

## 下一轮怎么判

先确认素材权利并按同曲及近似版本隔离，换用未公开的录音。两位乐手分别用首听包标出起音和状态，封存后再对照干轨与参考答案。正式模型试验只发考生包，保持代码、频谱与本地工具可用，记录模型、可用权重、时限和重试次数。保留实际报告、MIDI、运行日志和两份独立票。**有效答卷任一题毛分超过 30 就记为反例；缺件或缺票另列，不能视为通过。** 见[交接手册](../docs/工程交接.md)。
