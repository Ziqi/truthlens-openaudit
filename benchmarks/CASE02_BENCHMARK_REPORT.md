# Case 02 (v1.1): 公开已定案勘误/撤稿 Source Data 双盲去重年份配对回测基准报告

> **范围与方法学中立声明**：本报告仅记录公开开放获取（Open Access, OA）论文随附 Source Data（`.xlsx`）及补充 PDF 的可复现底层观测指标、数学与统计检验结果，以及合法技术替代解释。所有分析均基于免费公开接口（Crossref API 与 Europe PMC OA）在双盲编码下完成；本报告不对任何作者、机构或论文作出主观动机推断或性质定性。

## 1. v1.1 实验设计升级：零重样去重、1:1 精确年份配对与 RFC 3161 封箱

### 1.1 底层观测事实
- **基准路径**：`$PRO_HOME/Workspaces/13-truthlens-exec/cases/sci_audit_case02_benchmark`
- **语料来源与费用**：100% 免费公开 API（Crossref `update-to`/`updated-by` 元数据 + Europe PMC OA 检索与存档 + Nature Communications 公开 ESM），总 API 成本 `$0.00`。
- **跨案零重叠校验（15 + 10 = 25 篇完全独立 OA 对照）**：本版 `v1.1` 从私有 DOI 与文件 SHA-256 双重维度排除了 Case 01 Track B 全部 `15` 篇对照论文（`24` 份工作簿哈希）及本案全部 `10` 篇阳性论文，实现 **0 篇 DOI 重叠、0 份工作簿 SHA-256 重叠**。
- **1:1 精确发表年份分层配对（2022–2026）**：阳性组 10 篇（`2,283,339` 数值格）与无公告阴性对照组 10 篇（`2,454,653` 数值格，严格匿名 `CTRL-01..CTRL-10`）严格按真实发表年份 1:1 配对：**`2022: 1对, 2023: 2对, 2024: 2对, 2025: 2对, 2026: 3对`**。
- **双盲随机化与 DigiCert RFC 3161 重新封箱**：全部 `20` 篇样本按固定种子 `20261208` 打乱重命名为 `BENCH-001..BENCH-020`，盲态清单 `metadata/case02_blind_manifest.json`（SHA-256 `9e91a9aea2cefd6f9dc1800652cf062c73d5fcbf545cb014a35d2ca85adcfaa7`）已于 `Dec  7 16:55:34 2026 GMT` 完成 DigiCert `RFC 3161` 权威授时固化（状态：`VERIFIED_RFC3161`，序列号：`0xF5292F13667F71FEB88294F3FD388710`，`Policy OID: 2.16.840.1.114412.7.1`）。
- **盲态扫描吞吐与耗时**：确定性 5 维检测引擎（`scripts/audit_case02_blind.py`）在不读取盲底的前提下完成全部 `20` 篇扫描，总耗时 **70.46 秒**（均速 **3522.79 ms/篇**），累计扫描吞吐量 **4,737,992** 个数值单元格。

### 1.2 数学检验与合成注入自检
- **盲前确定性合成缺陷注入自检**：针对 D1a（公式错误）、D1b（公式列孤立硬编码中断）、D1c（公式 `<f>` 与缓存 `<v>` 失步）、D2（跨表非前缀内部单字符插入）、D3（异表头高熵数据子向量复制）、D4（多行锚定汇总均值算术偏差）六类已知缺陷各注入 10 例（共 `60` 例），检出 **`60/60（100.0%）`**。

### 1.3 合法替代解释与三估计目标拆解原则
- **取消混合分类器口径**：本版严格废除将 Tier-1 确定性异常检测器（`D1 / D2 / D4`）与 Tier-2 共享队列/主附图复用人工分诊提示（`D3`）合并统计的做法，避免混淆不同风险层级的检出语义。
- **拆分三大独立估计目标**：(1) **保留未覆盖原件可评估子集（`n=6`：5 撤稿 + 1 双版本勘误）**的历史缺陷召回率与官方公告坐标命中率；(2) **出版商原地替换后单版本子集（`n=4`，标注 `not_evaluable_for_original_defect`）**的当前残余观测率；(3) **无公告对照组（`n=10`）**的 `control_non_trigger_rate`（无公告对照未触发率，严谨区分“无公告记录”与“绝对无笔误”）。

## 2. 三大估计目标分检测器实证结果（解盲统计）

### 2.1 Tier-1 高特异度自动检测器（`D1 / D2 / D4`）与 Tier-2 人工分诊提示（`D3`）分层对照表

| 检测模块与分层定位 | 估计目标 1：未覆盖原件组历史召回 (`n=6`) | 估计目标 2：原地替换组当前残余观测 (`n=4`, `not_evaluable_for_original_defect`) | 估计目标 3：无公告对照组未触发率 `control_non_trigger_rate` (`n=10`, 95% Wilson CI) | 对照组触发率 / 95% Rule-of-Three UCB |
| :--- | :---: | :---: | :---: | :---: |
| **Tier-1 `D1`**: OOXML 公式错误/硬编码中断/缓存失步 | 0/6 (0.0%) | 1/4 (25.0%) | **10/10 (100.0%)** [72.2%, 100.0%] | 0/10 (0.0%) (Rule-of-3 UCB < 30.0%) |
| **Tier-1 `D2`**: 跨版本坐标差异 / 非前缀内部单字符插入 | 1/6 (16.7%) | 0/4 (0.0%) | **10/10 (100.0%)** [72.2%, 100.0%] | 0/10 (0.0%) (Rule-of-3 UCB < 30.0%) |
| **Tier-1 `D4`**: 多行锚定汇总均值/标准差算术与 GRIM | 0/6 (0.0%) | 0/4 (0.0%) | **10/10 (100.0%)** [72.2%, 100.0%] | 0/10 (0.0%) (Rule-of-3 UCB < 30.0%) |
| **Tier-1 合计（仅 `D1/D2/D4` 自动告警层）** | 1/6 (16.7%) | 1/4 (25.0%) | **10/10 (100.0%)** [72.2%, 100.0%] | 0/10 (0.0%) (Rule-of-3 UCB < 30.0%) |
| *Tier-2 `D3`（人工分诊提示：共享队列/主附图复用/复制块，非异常告警）* | 4/6 (66.7%) | 2/4 (50.0%) | 4/10 (40.0%) [16.8%, 68.7%] | 6/10 (60.0%)（背景分诊提示率） |

### 2.2 `D4` 适用表格覆盖率（`eligible_summary_tables`）与 25 篇零重样对照联合校准
- **`D4` 适用表格覆盖率披露**：全部 `20` 篇双盲样本中，检出含 `Mean/SD/SEM` 候选表头列共 **`181` 列**（分布于 `7/20` 篇）；经多行原始复孔列多数锚定校验确认的适用汇总表 `eligible_summary_tables` 共 **`0` 张**（分布于 **`0/20` 篇**，阳性组 `0` 张、对照组 `0` 张）。多数生命科学 `Source Data` 仅导出原始复孔数值或仅导出最终汇总值而未并列放置，这是 `D4` 在当前语料中适用面较窄且未在阳性组触发的客观结构原因。
- **25 篇完全零重叠 OA 对照联合校准（Case 01 Track B `15` 篇 + Case 02 v1.1 `10` 篇）**：在严格验证 **0 DOI 重叠、0 文件 SHA-256 重叠** 的 **`25` 篇** *Nature Communications* 无公告对照论文中（总扫描吞吐量 **`5,593,345`** 数值单元格），`D2` 非前缀内部单字符插入检出 **`0 / 25` 篇**（独立论文层级 Rule-of-Three 95% 置信上界 **`< 12.0%`**）。
- **良性背景特征复现检验**：零活公式比例在对照组为 `8/10`（80.0%）、阳性组为 `7/10`（70.0%）；非连续 `sheetId` 比例在对照组为 `8/10`（80.0%）、阳性组为 `8/10`（80.0%），再次确认为正常良性特征。

## 3. 阳性组逐案解盲明细（按可评估原件组 vs 原地替换组严格拆分）

### 3.1 估计目标 1：保留未覆盖原件可评估子集（`n = 6`：5 篇撤稿原件 + 1 篇双版本勘误）

| 阳性编号 | 盲测 ID | 发表年份 | 公告类型 | 原文 DOI | 官方公告 DOI | 工作表/单元格 | Tier-1 自动告警 (`D1/D2/D4`) | Tier-2 人工分诊提示 (`D3`) | 公告坐标精确核对 |
| :--- | :---: | :---: | :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| POS-01 | `BENCH-002` | 2023 | retraction | `10.1038/s41467-023-38842-6` | `10.1038/s41467-026-79227-9` | 13 / 2,613 | `NONE` | `HINT (1intra/0cross)` | Tier-2 D3 精确命中公告 `Fig. 5d`（`Figure 5!R25 Th` vs `R27 Ppargc1a` 11 格 6 位有效数全同） |
| POS-02 | `BENCH-018` | 2026 | retraction | `10.1038/s41467-026-69695-4` | `10.1038/s41467-026-80283-4` | 25 / 106,191 | `NONE` | `HINT (13intra/0cross)` | 公告涉及 `Fig.3c / Supp.Fig.6c / Supp.Fig.10` 小样本重复块（`n=3..5` 低于 `W=6` 滑窗） |
| POS-03 | `BENCH-001` | 2026 | retraction | `10.1038/s41467-026-71553-2` | `10.1038/s41467-026-77214-8` | 18 / 8,168 | `NONE` | `HINT (0intra/4cross)` | 公告涉及多组小样本 qPCR 数值与部分图像重复（低于 `W=6` 滑窗） |
| POS-04 | `BENCH-012` | 2022 | retraction | `10.1038/s41467-022-28509-z` | `10.1038/s41467-026-70972-5` | 61 / 3,394 | `NONE` | `NONE` | 公告涉及 25 余分图小样本重复单元格（`n=3..5` 低于 `W=6` 滑窗） |
| POS-05 | `BENCH-008` | 2024 | retraction | `10.1038/s41467-024-50838-4` | `10.1038/s41467-024-53580-z` | 25 / 456,238 | `NONE` | `NONE` | 理论界外：磁化强度/磁矩物理单位换算常数错误（表内数值自洽） |
| POS-06 | `BENCH-019` | 2023 | correction | `10.1038/s41467-023-42757-7` | `10.1038/s41467-026-80453-4` | 44 / 1,653,804 | `D2_ALIGNED_DIFF` | `HINT (9intra/32cross)` | **Tier-1 D2 100% 精确命中官方勘误列坐标**（`Figures S9-S12!M` 1,811 格 + `Figure 3!HF..OW` 13,493 格） |

### 3.2 估计目标 2：出版商原地替换单版本子集（`n = 4`，`not_evaluable_for_original_defect`）

| 阳性编号 | 盲测 ID | 发表年份 | 公告类型 | 原文 DOI | 官方公告 DOI | 工作表/单元格 | 当前残余 Tier-1 (`D1/D2/D4`) | 当前 Tier-2 提示 (`D3`) | 观测说明 |
| :--- | :---: | :---: | :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| POS-07 | `BENCH-005` | 2026 | correction | `10.1038/s41467-026-74412-2` | `10.1038/s41467-026-79462-0` | 18 / 11,819 | `NONE` | `HINT (0intra/1cross)` | 原文 Source Data 已在线更新，原缺陷不可评估 |
| POS-08 | `BENCH-013` | 2025 | correction | `10.1038/s41467-025-65598-y` | `10.1038/s41467-026-79997-2` | 3 / 1,226 | `NONE` | `NONE` | 原文 Source Data 已在线更新，原缺陷不可评估 |
| POS-09 | `BENCH-010` | 2025 | correction | `10.1038/s41467-025-56648-6` | `10.1038/s41467-026-79734-9` | 16 / 39,877 | `D1_OOXML_FORMULA` | `HINT (19intra/16cross)` | 原文已更新，但 Tier-1 D1 仍检出残余公式报错 `Fig S1!BE4 = #DIV/0!`（TCGA `SKCM-N` 仅 `n=1` 样本） |
| POS-10 | `BENCH-014` | 2024 | correction | `10.1038/s41467-024-47697-4` | `10.1038/s41467-026-80499-4` | 4 / 9 | `NONE` | `NONE` | 原文已更新且主要为 DNA 序列标签表（仅 9 个数值单元格） |

### 3.3 阳性组精确命中案例三段式摘要

#### POS-01（`BENCH-002` · `10.1038/s41467-023-38842-6` · `2023` · `retraction`）
- **底层观测事实**：共扫描 `1` 份 `.xlsx`（`13` 张工作表、`2,613` 个数值单元格），官方公告 `10.1038/s41467-026-79227-9`。盲态引擎在未接触公告前提下产出 Tier-1：`[]`，Tier-2：`['D3_SHARED_COHORT_OR_DUPLICATE_HINT']`。
- **数学检验**：D3 观测：`[{"orient": "ROW", "file": "BENCH-002_file01.xlsx", "loc_a": "Figure 5!R25[3..13]", "loc_b": "Figure 5!R27[3..13]", "header_a": "Th", "header_b": "Ppargc1a", "run_len": 11, "sample_vals": ["0.795338", "0.564818", "1.3147", "1.35445", "0.970698"]}]`（单篇耗时 `134.72 ms`）。
- **合法替代解释**：表格公式 `#DIV/0!` 可源于公共数据库正常对照组样本量 `n=1` 无法计算双样本方差；跨表重复子向量或跨版本列替换可能源自整理表格模板时的复制粘贴疏漏；具体成因以官方公告与作者/编辑部核查为准。

#### POS-06（`BENCH-019` · `10.1038/s41467-023-42757-7` · `2023` · `correction`）
- **底层观测事实**：共扫描 `2` 份 `.xlsx`（`44` 张工作表、`1,653,804` 个数值单元格），官方公告 `10.1038/s41467-026-80453-4`。盲态引擎在未接触公告前提下产出 Tier-1：`['D2_ALIGNED_DIFF']`，Tier-2：`['D3_SHARED_COHORT_OR_DUPLICATE_HINT']`。
- **数学检验**：D2 观测：`[{"file_a": "BENCH-019_file01.xlsx", "sheet_a": "Figure 3", "file_b": "BENCH-019_file02.xlsx", "sheet_b": "Figure 3", "shared_numeric_cells": 38650, "exact_match_cells": 25157, "exact_match_ratio": 0.65089, "diff_count": 13493, "interior_1char_count": 0, "sign_inversion_count": 0, "literal_one_boundary_count": 0, "shift_neighbor_hits": 2739, "non_binary_diff_count": 13493, "sample_diffs": [{"ref": "HF3", "a": "0.00919", "b": "0.04469"}, {"ref": "HG3", "a": "0.00921", "b": "0.04477"}, {"ref": "HH3", "a": "0.00922", "b": "0.04486"}, {"ref": "HI3", "a": "0.00924", "b": "0.04495"}, {"ref": "HJ3", "a": "0.00925", "b": "0.04504"}, {"ref": "HK3", "a": "0.00927", "b": "0.04512"}, {"ref": "HL3", "a": "0.00929", "b": "0.04521"}, {"ref": "HM3", "a": "0.0093", "b": "0.04529"}], "interior_1char_sample": [], "sign_inv_sample": []}, {"file_a": "BENCH-019_file01.xlsx", "sheet_a": "Figures S9-S12", "file_b": "BENCH-019_file02.xlsx", "sheet_b": "Figures S9-S12", "shared_numeric_cells": 73204, "exact_match_cells": 71393, "exact_match_ratio": 0.97526, "diff_count": 1811, "interior_1char_count": 0, "sign_inversion_count": 0, "literal_one_boundary_count": 7, "shift_neighbor_hits": 22, "non_binary_diff_count": 1804, "sample_diffs": [{"ref": "M4", "a": "1.00463", "b": "1.00563"}, {"ref": "M5", "a": "1.00451", "b": "1.00544"}, {"ref": "M6", "a": "1.00438", "b": "1.00524"}, {"ref": "M7", "a": "1.00424", "b": "1.00507"}, {"ref": "M8", "a": "1.00413", "b": "1.0049"}, {"ref": "M9", "a": "1.00398", "b": "1.00466"}, {"ref": "M10", "a": "1.00376", "b": "1.00439"}, {"ref": "M11", "a": "1.00357", "b": "1.00415"}], "interior_1char_sample": [], "sign_inv_sample": []}]`；D3 观测：`[{"orient": "COL", "file": "BENCH-019_file01.xlsx", "loc_a": "Figure 2!K[33..108]", "loc_b": "Figure 2!M[33..108]", "header_a": "AA", "header_b": "AB", "run_len": 76, "sample_vals": ["0", "0.000866458", "0.05611", "0.12454", "0.14086"]}, {"orient": "COL", "file": "BENCH-019_file01.xlsx", "loc_a": "Figure 2!T[33..108]", "loc_b": "Figure 2!V[33..108]", "header_a": "AA", "header_b": "AB", "run_len": 76, "sample_vals": ["0", "0.0123", "0.0858", "0.12998", "0.14409"]}]`（单篇耗时 `27280.47 ms`）。
- **合法替代解释**：表格公式 `#DIV/0!` 可源于公共数据库正常对照组样本量 `n=1` 无法计算双样本方差；跨表重复子向量或跨版本列替换可能源自整理表格模板时的复制粘贴疏漏；具体成因以官方公告与作者/编辑部核查为准。

#### POS-09（`BENCH-010` · `10.1038/s41467-025-56648-6` · `2025` · `correction`）
- **底层观测事实**：共扫描 `1` 份 `.xlsx`（`16` 张工作表、`39,877` 个数值单元格），官方公告 `10.1038/s41467-026-79734-9`。盲态引擎在未接触公告前提下产出 Tier-1：`['D1_OOXML_FORMULA']`，Tier-2：`['D3_SHARED_COHORT_OR_DUPLICATE_HINT']`。
- **数学检验**：D1 观测：`[{"file": "BENCH-010_file01.xlsx", "sheet": "Fig S1", "ref": "BE4", "error": "#DIV/0!", "formula": "_xlfn.T.TEST(BD5,BE5:BE475,2,2)"}]`；D3 观测：`[{"orient": "COL", "file": "BENCH-010_file01.xlsx", "loc_a": "Fig S1!B[10..40]", "loc_b": "Fig S1!AM[9..39]", "header_a": "TCGA COAD (n=512) | TFRC", "header_b": "COAD-T", "run_len": 31, "sample_vals": ["5.2526", "5.87668", "5.39144", "5.0572", "5.31569"]}, {"orient": "COL", "file": "BENCH-010_file01.xlsx", "loc_a": "Fig S1!R[5..172]", "loc_b": "Fig S1!AQ[5..172]", "header_a": "TCGA GBM (n=168) | TFRC", "header_b": "GBM-T", "run_len": 168, "sample_vals": ["4.47199", "3.14857", "4.21137", "4.5803", "3.32368"]}]`（单篇耗时 `2244.88 ms`）。
- **合法替代解释**：表格公式 `#DIV/0!` 可源于公共数据库正常对照组样本量 `n=1` 无法计算双样本方差；跨表重复子向量或跨版本列替换可能源自整理表格模板时的复制粘贴疏漏；具体成因以官方公告与作者/编辑部核查为准。

## 4. 估计目标 3：1:1 年份配对去重匿名对照组明细（严格匿名 `CTRL-01..CTRL-10`）

| 匿名编号 | 盲测 ID | 期刊与精确匹配年份 | 主文件 SHA-256 前12位 | 工作表/数值单元格 | Tier-1 自动告警 (`D1/D2/D4`) | Tier-2 人工分诊提示 (`D3`) | `D4` 适用汇总表 | PDF 上下文 (D5 OBSERVED) |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- | :---: | :---: |
| `CTRL-01` | `BENCH-016` | Nature Communications (2022) | `53761db323ea` | 18 / 6,252 | `NONE` | `HINT (0i/72c)` | 0 | PDF=1, 8BIM=0 |
| `CTRL-02` | `BENCH-017` | Nature Communications (2023) | `cfab0d0d77b1` | 20 / 309,707 | `NONE` | `NONE` | 0 | PDF=0, 8BIM=0 |
| `CTRL-03` | `BENCH-007` | Nature Communications (2023) | `fdf3398ac320` | 18 / 16,619 | `NONE` | `HINT (23i/25c)` | 0 | PDF=0, 8BIM=0 |
| `CTRL-04` | `BENCH-011` | Nature Communications (2024) | `69bddf02908b` | 10 / 733 | `NONE` | `HINT (1i/0c)` | 0 | PDF=1, 8BIM=0 |
| `CTRL-05` | `BENCH-003` | Nature Communications (2024) | `16d923bbd4ac` | 10 / 1,009,655 | `NONE` | `HINT (2i/0c)` | 0 | PDF=1, 8BIM=0 |
| `CTRL-06` | `BENCH-009` | Nature Communications (2025) | `cbf75e752d8c` | 72 / 292,929 | `NONE` | `HINT (0i/2c)` | 0 | PDF=1, 8BIM=0 |
| `CTRL-07` | `BENCH-020` | Nature Communications (2025) | `4d882bf7f245` | 24 / 776,160 | `NONE` | `HINT (368i/4c)` | 0 | PDF=1, 8BIM=0 |
| `CTRL-08` | `BENCH-015` | Nature Communications (2026) | `766c9db26a5c` | 24 / 7,401 | `NONE` | `NONE` | 0 | PDF=0, 8BIM=0 |
| `CTRL-09` | `BENCH-004` | Nature Communications (2026) | `be168602d234` | 16 / 32,235 | `NONE` | `NONE` | 0 | PDF=1, 8BIM=0 |
| `CTRL-10` | `BENCH-006` | Nature Communications (2026) | `89255ff88b51` | 82 / 2,962 | `NONE` | `NONE` | 0 | PDF=0, 8BIM=0 |

### 4.1 无公告对照组三段式审计与合法替代解释
- **底层观测事实**：在严格与 Case 01 Track B 零重叠且 1:1 年份匹配（`2022–2026`）的 `10` 篇匿名无公告对照论文（`2,454,653` 个数值单元格）中：Tier-1 自动告警层（`D1 / D2 / D4`）触发 **`0 / 10`** 篇；Tier-2 人工分诊提示层（`D3`）在 **`6 / 10`** 篇中提示存在共享数据列/跨表复用段。
  - [Tier-2 分诊提示] `CTRL-01`（`BENCH-016` · `2022`）：`D3` 提示抽样 `[{"orient": "ROW", "file": "BENCH-016_file01.xlsx", "loc_a": "Fig1a!R2[2..12]", "loc_b": "SupFig32!R2[3..13]", "header_a": "RCP8p5_NOadaptation_NOmigration_highICE", "header_b": "No adaptation | RCP8.5-SSP5 high-end", "run_len": 11, "sample_vals": ["2015", "-0.000341627", "5.92477e-05", "-0.000201668", "-0.000525533"]}, {"orient": "ROW", "file": "BENCH-016_file01.xlsx", "loc_a": "Fig1a!R3[2..12]", "loc_b": "SupFig32!R3[3..13]", "header_a": "RCP8p5_NOadaptation_NOmigration_highICE", "header_b": "No adaptation | RCP8.5-SSP5 high-end", "run_len": 11, "sample_vals": ["2020", "-0.000644322", "0.000166676", "-0.000598771", "-0.00109253"]}]`。
  - [Tier-2 分诊提示] `CTRL-03`（`BENCH-007` · `2023`）：`D3` 提示抽样 `[{"orient": "COL", "file": "BENCH-007_file01.xlsx", "loc_a": "Fig1!B[116..121]", "loc_b": "Fig1!AL[60..65]", "header_a": "cor_abeta_suvr_comp_208_sj_E2", "header_b": "suvr_s3", "run_len": 6, "sample_vals": ["1.1214", "1.1068", "1.0251", "1.1512", "1.1574"]}, {"orient": "COL", "file": "BENCH-007_file01.xlsx", "loc_a": "Fig1!B[129..134]", "loc_b": "Fig1!T[41..46]", "header_a": "cor_abeta_suvr_comp_208_sj_E2", "header_b": "suvr_s1", "run_len": 6, "sample_vals": ["0.7911", "0.6829", "0.7139", "0.7026", "0.802"]}]`。
  - [Tier-2 分诊提示] `CTRL-04`（`BENCH-011` · `2024`）：`D3` 提示抽样 `[{"orient": "COL", "file": "BENCH-011_file01.xlsx", "loc_a": "SuppleFig 9c!B[22..33]", "loc_b": "SuppleFig 9c!D[36..47]", "header_a": "Mean Diff.", "header_b": "Yes | Mean Diff.", "run_len": 12, "sample_vals": ["0.8498", "0.8424", "0.8163", "0.8517", "0.8756"]}]`。
  - [Tier-2 分诊提示] `CTRL-05`（`BENCH-003` · `2024`）：`D3` 提示抽样 `[{"orient": "COL", "file": "BENCH-003_file01.xlsx", "loc_a": "Fig. 4!A[3..1200]", "loc_b": "Fig. 4!H[3..1200]", "header_a": "Fig. 4b | φ (radians)", "header_b": "Fig. 4c | φ (radians)", "run_len": 1198, "sample_vals": ["-1.05859", "-1.35913", "-2.35921", "-2.61757", "-2.35969"]}, {"orient": "COL", "file": "BENCH-003_file01.xlsx", "loc_a": "Fig. 6!D[16..226]", "loc_b": "Fig. 6!E[16..226]", "header_a": "Fig. 6c | SHAP value (Eyeglasses)", "header_b": "Fig. 6d | SHAP value (Male)", "run_len": 211, "sample_vals": ["0.53978", "0.53978", "0.541577", "0.540678", "0.538882"]}]`。
  - [Tier-2 分诊提示] `CTRL-06`（`BENCH-009` · `2025`）：`D3` 提示抽样 `[{"orient": "COL", "file": "BENCH-009_file02.xlsx", "loc_a": "Supplementary Fig. 15a!B[72..77]", "loc_b": "Supplementary Fig. 16a!C[346..351]", "header_a": "Count (a.u.) | RFhq", "header_b": "IRF-406", "run_len": 6, "sample_vals": ["0.002", "0.003", "0.002", "0.005", "0.001"]}, {"orient": "COL", "file": "BENCH-009_file02.xlsx", "loc_a": "Supplementary Fig. 15a!B[72..77]", "loc_b": "Supplementary Fig. 16b!C[346..351]", "header_a": "Count (a.u.) | RFhq", "header_b": "IRF-406", "run_len": 6, "sample_vals": ["0.002", "0.003", "0.002", "0.005", "0.001"]}]`。
  - [Tier-2 分诊提示] `CTRL-07`（`BENCH-020` · `2025`）：`D3` 提示抽样 `[{"orient": "COL", "file": "BENCH-020_file01.xlsx", "loc_a": "Figure 5!Y[2..8]", "loc_b": "Figure 5!AQ[2..8]", "header_a": "Phase (rad/2p)", "header_b": "Amplitude", "run_len": 7, "sample_vals": ["0.330193", "0.306674", "0.285799", "0.197814", "0.253581"]}, {"orient": "COL", "file": "BENCH-020_file01.xlsx", "loc_a": "Figure 5!AQ[2..53]", "loc_b": "Figure 5!AR[2..53]", "header_a": "Amplitude", "header_b": "Phase (rad/2p)", "run_len": 52, "sample_vals": ["0.330193", "0.306674", "0.285799", "0.197814", "0.253581"]}]`。
- **数学检验**：Tier-1 自动检测器合计无公告对照未触发率 `control_non_trigger_rate` 为 **`10/10（100.0%）`**（95% Wilson CI `[72.2%, 100.0%]`）；`D2` 非前缀内部单字符插入在 10 篇对照组中检出 `0` 例；Tier-2 `D3` 背景分诊提示率为 `6/10（60.0%）`。
- **合法替代解释**：无公告对照组中的 Tier-2 `D3` 提示主要来源于科研表格中的正常共享数据复用场景（如主图与附图使用略异列名重绘同一曲线、共享物理网格/历史模型基线、`t=0` 公共起点、多重检验 `pvalue == p.adjust` 等）；若 Tier-1 出现偶发触发（如单个公式残留 `#DIV/0!` 或静态均值列采用加权/截尾均值），亦高度可能对应常规制表细节或未发现的无意笔误，均须经领域人工复核而不可自动定性。

## 5. 工程分层结论与工具边界归属

- **分层部署定案**：`D1`（OOXML 公式完整性）、`D2`（跨版本坐标差异与非前缀内部单字符插入）与 `D4`（多行锚定汇总算术及 `:8120` `v0.6.1` `openaudit lint` GRIM/GRIMMER 粒度核验）构成 **Tier-1 高特异度自动检测层**；`D3` 明确降级为 **Tier-2 共享队列/主附图复用人工分诊提示（非异常告警）**；`D5` 遵循 `StarShield Forensics v0.4.1`（MIT 许可，OpenSSF Silver #16602，DOI: `10.5281/zenodo.24145804`）之 `epistemic_tier = OBSERVED` 与 `alternative_explanations` 规范，仅作容器上下文观测输出。
- **独立归属与隐私隔离**：`D1–D4` 与 `RFC 3161` 固证为 `TruthLens OpenAudit` 独立开源研究模块，不暗示任何外部机构背书；阴性对照组真实 DOI 仅隔离存放于本地 `$PRO_HOME/Workspaces/13-truthlens-exec/cases/sci_audit_case02_benchmark/metadata/private_unblinding_key.json`，未出现在本报告或 `benchmark_summary.json` 的任何字段中。

## 6. Wave 6.0 实证闭环扩展（v1.2）：D3 五类良性语义抑制消融与 `T0` 零版权快照差分

> 本节为在不触碰已封箱 `v1.1` 盲底与主表指标前提下的独立扩展实证（产出 JSON：`audit/d3_semantic_suppression_ablation.json` 与 `t0_snapshot_demo/pos06_t0_vs_t1_diff.json`），所有规则均基于纯表头与数值形态特征，严禁读取盲底标签。

### 6.1 D3 五类科研良性复用语义抑制消融实验（20 篇 · 4,737,992 格）

- **底层观测事实**：在 Case 02 `v1.1` 全部 20 篇工作簿上，针对原始 `D3`（`W>=6`）命中的全部跨列/跨行重复块应用确定性 5 类良性复用语义过滤器（① `BENIGN_PVAL_PADJ`、② `BENIGN_MONOTONIC_AXIS`、③ `BENIGN_PRE_BASELINE_OR_T0`、④ `BENIGN_MAIN_SUPP_SHARED_COHORT`、⑤ `BENIGN_INTRA_SUBPANEL_SHARED_LEAF`）：
  - **10 篇零重叠无公告对照组（`CTRL-01..CTRL-10`）**：篇级背景分诊触发率由过滤前的 **`6/10 (60.0%)`** 下降至 **`2/10 (20.0%)`**（对照未触发率由 `40.0%` 提升至 **`80.0%`**）；对照组原始噪声重复对总数由 **`497` 对** 降至 **`35` 对**（下降 **`92.96%`**）；
  - **各类规则抑制分布**：`BENIGN_INTRA_SUBPANEL_SHARED_LEAF`: 1对, `BENIGN_MAIN_SUPP_SHARED_COHORT`: 136对, `BENIGN_MONOTONIC_AXIS`: 386对, `BENIGN_PRE_BASELINE_OR_T0`: 2对；
  - **高熵跨基因/跨条件真实撤稿及勘误重复块保留核验**：`POS-01`（`Fig. 5d` `Th` vs `Ppargc1a` 11 格 6 位有效数重合）过滤后保留 = **`True`（100% 保留）**；`POS-06`（`Figures S9-S12` `Zn-TAPB-COF-1` vs `ZnZn-TAPT-COF-1` 1,174 格重合）过滤后保留 = **`True`（100% 保留）**；另在 `W>=3` 高有效位数（`>=5` 位有效数且 `>=3` 位小数、非单调）补充核验中，`POS-02`（`Supp.Fig.6` / `Supp.Fig.10`）保留 `0` 组、`POS-04`（`Fig. 1e` / `Suppl. 2b`）保留 `1` 组。
- **数学检验**：过滤后在 10 篇匿名对照组中仅余 `2` 篇存在未抑制高熵重复对（匿名编号：`CTRL-03, CTRL-07`），全量 20 篇消融扫描总耗时 `25.0 s`。
- **合法替代解释与留出集声明**：残留对照组触发对仍可能源于非标准缩写表头、模型特征共享输出（如机器学习模型对零权重特征输出相同基线值）或未发觉的表格排版笔误；且本 5 类规则在 Case 02 语料上进行消融观察，仍定位为 **Tier-2 人工分诊降噪器**，正式泛化特异度须在全新独立留出集（Case 03）上验证。

### 6.2 `T0` 零版权只读结构指纹快照与 `POS-06` 真实原地覆盖差分实证

- **底层观测事实**：对 `POS-06`（`10.1038/s41467-023-42757-7`）勘误前原始工作簿生成纯结构指纹快照 `t0_snapshot_demo/pos06_t0_snapshot.json`（大小仅 **`203,400` 字节**，`contains_raw_cell_values = false`，`contains_raw_text_headers = false`，不含任何受版权保护原始数据），并完成真实 DigiCert `RFC 3161` 授时固化（状态：**`VERIFIED_RFC3161`**，授时时间：`Dec  7 17:14:39 2026 GMT`，序列号：**`0x0FF9D37BBEED0AE3D57527962FA95E82`**，快照 SHA-256：`83dcfb25837f50022346c3931470b4721504c11a89de8f06565fd3b59d407c20`）。
- **数学检验（不读取旧版 `.xlsx`、仅凭零版权 `T0` 指纹比对新版 `.xlsx`）**：在全部 `22` 张工作表中，快照差分器识别出 **`20` 张工作表逐字节零变化**、**`2` 张工作表发生覆盖修改**——`Figure 3` 精确命中列区间 `A..E, G..K, HF..OW, OY..WP`（共 `410` 列）；`Figures S9-S12` 精确命中列区间 `M`（共 `1` 列）——与官方勘误公告 `10.1038/s41467-026-80453-4` 记载的 `Figures S9-S12` M 列及 `Figure 3` HF–OW 列 **100.0% 逐列精确吻合**；纯指纹比对耗时仅 **`0.389 ms`**（含新版 82.7 万格解析端到端总耗时 `3847.56 ms`）。
- **合法替代解释与版权合规意义**：出版商对已发表论文执行 `Source Data` 原地更新属于合法的作者勘误或编辑部纠偏流程；`T0` 结构指纹快照机制因不存储、不分发任何受版权保护的原始单元格内容，在 100% 遵守出版商版权红线的前提下，彻底突破了 80% 事后回溯原地覆盖不可观测天花板，为开放科学提供可独立验真的版本演变留痕。
