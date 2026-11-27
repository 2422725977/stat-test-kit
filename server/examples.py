"""Built-in university teaching and experiment datasets for one-click exploration."""

from __future__ import annotations

from typing import Any

EXAMPLES: list[dict[str, Any]] = [
    {
        "id": "teaching_reform_scores",
        "module": "t_test",
        "mode": "two_sample",
        "title": "教改班 vs 传统班期末成绩对比（含 1 个离群点）",
        "description": "比较教学改革实验班与传统讲授班的期末统计成绩，并包含 1 名缺考/低分异常观测点用于演示稳健性对照。",
        "payload": {
            "mode": "two_sample",
            "name1": "教改班",
            "name2": "传统班",
            "text1": "84, 88, 91, 79, 86, 92, 85, 89, 83, 87, 90, 82, 88, 86, 42",
            "text2": "76, 78, 81, 74, 79, 82, 77, 75, 80, 73, 78, 76, 81, 77, 75",
            "alpha": 0.05,
            "alternative": "two-sided",
            "method": "auto",
        },
    },
    {
        "id": "training_paired_reaction",
        "module": "t_test",
        "mode": "paired",
        "title": "实验课训练前后反应时配对对比 (ms)",
        "description": "同一批 14 名同学接受注意力训练前后的反应时配对测量，适合配对 t 检验与 Wilcoxon 对照。",
        "payload": {
            "mode": "paired",
            "name1": "训练前",
            "name2": "训练后",
            "text1": "312, 298, 340, 325, 289, 355, 318, 305, 332, 310, 328, 295, 344, 320",
            "text2": "288, 280, 310, 302, 275, 326, 296, 291, 308, 294, 301, 282, 315, 299",
            "alpha": 0.05,
            "alternative": "two-sided",
            "method": "auto",
        },
    },
    {
        "id": "physics_lab_one_sample",
        "module": "t_test",
        "mode": "one_sample",
        "title": "大学物理重力加速度测量值 vs 理论值 9.80",
        "description": "单摆实验 12 次重复测得的重力加速度 g (m/s²)，检验是否存在系统偏差。",
        "payload": {
            "mode": "one_sample",
            "name1": "单摆测得 g",
            "mu0": 9.80,
            "text1": "9.76, 9.82, 9.79, 9.85, 9.74, 9.78, 9.81, 9.75, 9.77, 9.80, 9.76, 9.78",
            "alpha": 0.05,
            "alternative": "two-sided",
            "method": "auto",
        },
    },
    {
        "id": "survey_study_habit_chi2",
        "module": "chi_square",
        "mode": "independence",
        "title": "问卷调查：年级 vs 期末复习方式偏好 (3×3 列联表)",
        "description": "校园学习习惯调查列联表，适合演示皮尔逊卡方独立性检验、Cramér's V 与标准化残差热力图。",
        "payload": {
            "mode": "independence",
            "row_labels": ["大一", "大二", "大三及以上"],
            "col_labels": ["图书馆自习", "宿舍刷题", "小组讨论"],
            "observed": [[45, 22, 13], [32, 30, 18], [18, 28, 34]],
            "alpha": 0.05,
            "method": "auto",
        },
    },
    {
        "id": "dosage_three_group_anova",
        "module": "anova",
        "mode": "oneway_anova",
        "title": "生物/化学实验：三种培养液浓度对产率影响 (ANOVA)",
        "description": "三组独立实验条件对照，整体 F 检验显著并自动触发 Tukey HSD 事后两两多重比较。",
        "payload": {
            "groups": {
                "低浓度组": [62.4, 65.1, 63.8, 64.5, 61.9, 66.0, 63.2, 64.8, 62.7, 65.3],
                "中浓度组": [74.2, 76.8, 75.5, 73.9, 77.1, 75.0, 76.4, 74.7, 75.9, 76.2],
                "高浓度组": [68.1, 70.4, 69.2, 67.8, 71.0, 69.5, 68.7, 70.1, 69.0, 68.4],
            },
            "alpha": 0.05,
            "method": "auto",
            "run_post_hoc": "auto",
        },
    },
    {
        "id": "skewed_commute_bootstrap",
        "module": "bootstrap",
        "mode": "mean",
        "title": "右偏分布：研究生每日通勤/实验耗时 (Bootstrap BCa)",
        "description": "明显右偏的小样本数据，直观对比参数 t 置信区间与 BCa Bootstrap 置信区间的差异。",
        "payload": {
            "statistic": "mean",
            "ci_method": "bca",
            "confidence_level": 0.95,
            "n_boot": 2000,
            "seed": 42,
            "text1": "12, 15, 18, 14, 21, 16, 19, 25, 17, 22, 34, 48, 62, 15, 20, 28, 16, 85",
        },
    },
]
