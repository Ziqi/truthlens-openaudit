# TruthLens OpenAudit (v0.1.1)：公开源数据跨表数值一致性、OOXML 容器结构与生物物理拟合敏感度核验技术报告（中文导读版）

- **署名与利益冲突声明**：Ziqi Xiao — TruthLens OpenAudit Initiative（`Conflict of Interest: None — independent unfunded methodological audit`）
- **公开仓库与永久学术 DOI**：[https://github.com/Ziqi/truthlens-openaudit](https://github.com/Ziqi/truthlens-openaudit) · Zenodo 版本 DOI [`https://zenodo.org/records/24943547`](https://zenodo.org/records/24943547)（概念 DOI [`10.5281/zenodo.24943546`](https://doi.org/10.5281/zenodo.24943546)）
- **内置旗舰基准案例**：`Case 01: 2026-nature-nav16-source-data`（DOI `10.1038/s41586-026-10661-x`，*Nature* 656, 250–259, 2026）
- **更新日期**：2026 年 12 月 8 日（对应英文全文 `TRUTHLENS_OPENAUDIT_TECHNICAL_NOTE_2026_EN.md` 与 `TruthLens_OpenAudit_Technical_Note_2026_EN.pdf`）
- **精确归因与免背书声明**：`Supplementary PDF container and JPEG 8BIM inspection performed with StarShield Forensics v0.4.1 (MIT, Linux Foundation OpenSSF Silver #16602, DOI: `10.5281/zenodo.24145804`). Spreadsheet consistency, RFC 3161 timestamping, and biophysical curve-fit sensitivity analyses are independently implemented in TruthLens OpenAudit (v0.1.1) by Ziqi Xiao and carry no certification or endorsement from OpenSSF, DigiCert, Zenodo, or external grantmakers.`
- **开源复现脚本**：`reproduce.py`（纯 Python 3 标准库、零第三方依赖、MIT 协议，默认强制核验 `2026-12-07` SHA-256 封存哈希，内置 `--self-test` 合成阳性灵敏度自检，不二次分发期刊受版权保护文件）

---

## 认识论边界、数据来源透明声明与客观中立立场

本技术报告全部计算均基于 100% 公开可获取的期刊源数据表格（`.xlsx`）、补充 PDF 与公共结构生物学数据库（RCSB PDB / EBI EMDB），所列指标均为确定性、可独立复现的客观观测结果。在内置旗舰案例 **Case 01（`2026-nature-nav16-source-data`）** 中，对照所用的 **工作表集合 A（Worksheet Set A**，`MOESM6 Fig1c right` / `MOESM14 FigED5d`）与 **工作表集合 B（Worksheet Set B**，`MOESM14 FigED5e middle and right` / `MOESM14 FigED5f`）**均为 2026 年 12 月 7 日同日从《Nature》官网同一已发表文章页面（`10.1038/s41586-026-10661-x`）公开下载的官方随刊附件工作表**，分组命名仅代表同日附件位置归类，不暗示时间先后或人为编辑顺序。

**本报告不对作者主观动机、因果归因或任何伦理与纪律定性作任何推断**；最终解释与裁定权归属期刊编辑部、独立第三方学术专家委员会及科研管理机构。B 轨 15 篇开放获取（Open Access）对照论文在全文中严格使用匿名编号（`OA-CTRL-01` 至 `OA-CTRL-15`），其 SHA-256 前缀与 `provenance/track_b_anon_manifest.json` 逐位一致。

---

## 一、核心研究背景与双轨设计

近年来国际顶级期刊普遍要求随刊公开图表底层 `Source Data`（Excel `.xlsx`），使得跨表数值一致性核验与下游物理拟合敏感度复算成为可能。但未经校准的自动化脚本极易把正常科研表格特征（如不含实时公式的静态导出、`sheetId` 编号跳跃、或坐标轴末位小数截断）误判为异常。

为此，本研究由 **`TruthLens OpenAudit (v0.1.1)`** 独立实现表格一致性、DigiCert `RFC 3161` 授时与生物物理曲线重拟合分析，并配合 **StarShield Forensics v0.4.1** 完成补充 PDF 容器与 JPEG 8BIM 核查，以零成本（API 费用 `0.00 元`）并行开展双轨实证研究：
- **A 轨（`Case 01` 单篇深度解剖）**：全量核验 `10.1038/s41586-026-10661-x` 全部 10 份公开 `Source Data` 工作簿（28 张工作表、56,471 个数值单元格）、2 份补充 PDF 及 3 组冷冻电镜 PDB/EMDB 公开记录（DigiCert 授时序列号 `0x3443A0F4BF2B09CF2C23720CFB85F3AB`，`Dec  7 13:39:45 2026 GMT`）。
- **B 轨（15 篇免费 OA 顶刊背景校准）**：通过 Europe PMC 免费接口抽取 15 篇近期《Nature Communications》多表开放获取论文（24 个工作簿、558 张工作表，累计扫描吞吐量 **3,138,692 个数值单元格**，包含 **334 对成功对齐的跨表候选数值列**与 **107,208 个配对对齐单元格**，平均耗时 `1.27 秒/篇`；DigiCert 授时序列号 `0x3FB1074B5A2EA269270A922C1E5674AA`），定量标定各类指标的背景发生率。

---

## 二、A 轨核心双向客观发现（`Case 01`）

1. **结构数据库与容器一致性**：
   - 3 组冷冻电镜公共记录（`25IH/EMD-80133` 2.8 A、`25II/EMD-80134` 2.5 A、`25IJ/EMD-80135` 3.1 A）与论文标称分辨率 **100% 一致**；
   - 2 份补充 PDF 经 StarShield Forensics v0.4.1 容器核查均未检出 Photoshop `8BIM` 原始图像标记，其 `Adobe InDesign`（`+05:30` 时区）与 `Microsoft: Print To PDF`（`+01:00` 时区）元数据均符合期刊标准制版流程；
   - 全库 16 组跨表对齐数据集 **100.0% 完全一致（0 差异）**，同表内部分差异列对为 0。
2. **聚类组级符号检验、单元格差分与双向行列平移检验（激活簇 `G1`–`G5`，合计 61 格）**：
   - 跨表差异集中于 `Worksheet Set A`（`Fig1c right / FigED5d`）与 `Worksheet Set B`（`FigED5e / FigED5f`）之间的 5 个激活分组（共 61 格；另在 `G6b` 失活对照共享 6 个细胞 `V=0 mV` 尾端检出 1 格 `0.017977` vs `0` 边界差异）；
   - **主推断统计（以独立实验激活组为聚类单位）**：因 61 个差异格高度聚集于 5 条电压激活曲线内部（非独立伯努利试验），主统计采用**独立实验组级精确符号检验**：**`5 / 5` 个激活分组全部在 Worksheet Set A 中单向更靠近 `1.0`（精确双侧符号检验 `p = 0.0625`，单侧 `p = 0.03125`）**；单元格级 `61 / 61 (100.0%)` 仅作为描述性同向一致率列报（非独立推断 p 值）；
   - **编辑结构拆解**：**`40 / 61 (65.6%)`** 为**非前缀内部单字符插入**（保留 `>=3` 位尾部数字，且全部表现为 Worksheet Set A 比 Set B 精确多 `+1` 位小数，如 `0.903766` vs `0.9903766`、`1.29636` vs `1.029636`）；`16 / 61 (26.2%)` 在 Set A 置为整数 `1`；`2 / 61` 为单字符替换；`2 / 61` 为两字符编辑；`1 / 61` 为精确符号反转（`V = -35 mV` 处 `+0.4303` vs `-0.4303`）；
   - **双向 `±5` 行列平移匹配率（`1e-9` 容差匹配与原始字面精确匹配双口径一致）**：正向剔除 16 格整数 `1` 边界值后，对全部 45 格 Worksheet Set A 非二值浮点于 Set B 相邻 `±5` 行/列检索匹配率为 **`0 / 45 (0.00%)`**；反向对全部 61 格 Set B 多位数浮点原值于 Set A 相邻 `±5` 行/列检索匹配率亦为 **`0 / 61 (0.00%)`**。
3. **生物物理曲线重拟合敏感度（严格锁定共同匹配复孔列 + 均方残差 MSE）**：
   - 61 格中有 **`59 / 61 (96.7%)`** 位于 `V >= -30 mV` 的高去极化平台区；
   - 纯 Python Levenberg-Marquardt 严格基于**已配对复孔列**重拟合（在 `G5` 与工作簿内嵌 Prism 结果 `-64.62 mV / 4.584 mV` 吻合至 4 位有效数字）表明：
     - **4 组（`G1, G3, G4, G5`）半数激活电位 $V_{50}$ 偏移 `< 0.8%`**（`G1` 双 Boltzmann `ΔV502 = +0.34 mV [0.47%]`、`G3` `-0.28 mV [0.75%]`、`G4` `-0.0004 mV [0.001%]`、`G5` `+0.013 mV [0.02%]`）；
     - **`G2`（`Triple-Mutant 10 nM`，`FigED5d` vs `FigED5e`）因 Set A 存在 9 个未配对缺失格（`367` vs `376` 个非空点），匹配列整体 $V_{50}$ 偏移为 `+0.86 mV (2.92%)`**（`MSE` `0.00647` vs `0.00865`，`SS` 比 `1.37x`）；当严格限定于双方均非空的 `367` 个配对格时，其偏移降至 **`-0.0019 mV (0.007%)`**（单细胞均值 `ΔV50 = -0.0248 mV`）；
     - `G6b` 严格锁定共同匹配的 6 列（`162` 格）后，$V_{50}$ 偏移为 `0.00 mV (0.00%)`、`SS` 比 `1.00x`（消除了未匹配列混淆）；
     - **但**在含平台极大离群值的 `G3`（含 `8.58157` 与 `-0.4303`）与 `G5`（含 `2.68338`、`2.07174`、`2.17046`）中，残差平方和 `SS` 分别放大 **15.96 倍**（`MSE` `0.00980` vs `0.15630`）与 **3.55 倍**（`MSE` `0.00703` vs `0.02497`），拟合优度 $R^2$ 分别变化 **`0.9414 -> 0.5342`** 与 **`0.9624 -> 0.8842`**，平台点均值与 `SEM` 误差棒幅度发生显著偏移。

---

## 三、B 轨 15 篇匿名 OA 顶刊基线校准结论（多层级 Rule-of-Three 分母）

- **两项高频正常背景已排除**：`46.7%`（7/15）正常顶刊论文同样为 0 实时公式，`80.0%`（12/15）含非连续 `sheetId`，实证二者属常见静态导出与编辑常态，不可单独作为异常告警依据。
- **严谨分层 Rule-of-Three 置信上限与合成阳性灵敏度自检**：未校准前 B 轨产生 3,387 格原始 `Levenshtein=1` 命中，经核查 100% 为末位有效数字截断（如 `450.21` vs `450.2`）。引入「非前缀内部单字符插入（保留 `>=3` 位尾部数字）」规则后，将 `3,138,692` 格明确作为扫描吞吐规模描述，并按三个实际独立/对齐分母报告零命中 95% 置信上限：
  - **独立论文层级（主聚类分母）**：**`0 / 15` 篇（95% Rule-of-Three 置信上限 `< 20.0%`）**；
  - **跨表成功对齐候选列对层级**：**`0 / 334` 对（`237` 全等 + `97` 局部差异；95% 置信上限 `< 0.90%`）**；
  - **配对对齐单元格层级**：**`0 / 107,208` 格（95% 置信上限 `< 2.80e-5`；在 `11,270` 个对齐差异格中为 `0 / 11,270`）**，跨表符号反转同样为全零；
  - 同时 `reproduce.py --self-test` 对确定性注入的 100 处合成内部单字符插入与 100 处非零符号反转实现 **合成阳性召回率 `100/100 (100.0%)`**（对 100 处合成末位截断触发 `0/100`），排除空探测器疑虑。

---

## 四、一键复现方式

任何研究者均可在空目录直接运行以下命令，自动从官方公开链接拉取 10 份 `.xlsx` 并复算全部指标与严格 SHA-256 封存校验（约 5–10 秒完成；如遇出版商后续覆盖文件导致哈希失配，脚本默认报错退出，需显式加 `--allow-unsealed-inputs` 方可带 `UNSEALED` 标记继续）：

```bash
python3 reproduce.py --self-test
python3 reproduce.py --out-dir ./repro_out
```
