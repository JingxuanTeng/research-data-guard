#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验四：数据治理对 ML 效果影响。

目的：
    量化「数据治理」对下游机器学习模型效果的提升，证明治理后数据能显著改善
    Accuracy 与 F1(macro)。

方法：
    1. 使用真实分类数据集 iris（150 样本 × 4 特征 × 3 类）。
    2. 构造三个数据版本：
       - V1.0 原始：在特征上注入高斯噪声 + 20% 标签随机翻转（脏数据）
       - V1.1 清理：恢复原始特征（清理了特征/格式问题），但标签错误仍在
       - V1.2 修复标签：进一步纠正标签错误（= 干净数据）
    3. 用「随机森林 / 决策树」两个模型，相同超参 + 固定随机种子，
       对三个版本分别训练并对比 Accuracy、F1(macro)、训练耗时。

复现：
    pip install -r experiments/requirements.txt
    python experiments/04_ml_impact/run.py

产出：
    - 控制台指标对比表
    - experiments/04_ml_impact/04_results.csv（三版本 × 两模型 明细）
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.datasets import load_iris
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier

# ---------------------------------------------------------------------------
# 可复现性配置：随机种子、划分比例、超参全部固定
# ---------------------------------------------------------------------------
RANDOM_SEED = 42
TEST_SIZE = 0.30
NOISE_STD = 0.6          # 特征高斯噪声标准差
LABEL_FLIP_RATIO = 0.20  # 标签翻转比例

# 两模型共享的「相同超参」
MODEL_PARAMS = {
    "RandomForest": dict(
        n_estimators=100,
        max_depth=5,
        random_state=RANDOM_SEED,
        n_jobs=1,
    ),
    "DecisionTree": dict(
        max_depth=5,
        random_state=RANDOM_SEED,
    ),
}


@dataclass
class Version:
    """一个数据版本：特征 X、标签 y、名称。"""
    name: str
    X: np.ndarray
    y: np.ndarray


def _flip_labels(y: np.ndarray, ratio: float, rng: np.random.Generator) -> np.ndarray:
    """按 ratio 随机翻转标签（翻成除自身外的任一其它类别），模拟脏标签。"""
    y_out = y.copy()
    n = len(y)
    idx = rng.choice(n, size=int(n * ratio), replace=False)
    n_classes = len(np.unique(y))
    for i in idx:
        others = [c for c in range(n_classes) if c != y[i]]
        y_out[i] = int(rng.choice(others))
    return y_out


def build_versions() -> list[Version]:
    """构造 V1.0 / V1.1 / V1.2 三个版本。"""
    data = load_iris()
    X, y = data.data, data.target
    rng = np.random.default_rng(RANDOM_SEED)

    # V1.0 原始：特征加噪 + 标签翻转（最脏）
    noise = rng.normal(loc=0.0, scale=NOISE_STD, size=X.shape)
    X_dirty = X + noise
    y_flipped = _flip_labels(y, LABEL_FLIP_RATIO, rng)

    # V1.1 清理：恢复特征（清理特征/格式问题），标签错误仍未修复
    X_clean_feat = X.copy()
    y_still_wrong = y_flipped.copy()

    # V1.2 修复标签：特征干净 + 标签纠正（= 原始干净数据）
    X_clean = X.copy()
    y_fixed = y.copy()

    return [
        Version("V1.0原始(脏特征+错标签)", X_dirty, y_flipped),
        Version("V1.1清理(净特征+错标签)", X_clean_feat, y_still_wrong),
        Version("V1.2修复标签(全净)", X_clean, y_fixed),
    ]


def train_and_eval(name: str, model_label: str, model, X_train, X_test, y_train, y_test) -> dict:
    """训练并评估单个模型，返回指标 dict。"""
    t0 = time.perf_counter()
    model.fit(X_train, y_train)
    train_elapsed_ms = (time.perf_counter() - t0) * 1000.0

    y_pred = model.predict(X_test)

    return {
        "version": name,
        "model": model_label,
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "f1_macro": round(float(f1_score(y_test, y_pred, average="macro")), 4),
        "train_elapsed_ms": round(train_elapsed_ms, 2),
        "test_size": len(y_test),
        "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
    }


def main() -> None:
    versions = build_versions()

    # 关键：三个版本共享同一份 train/test 划分（按干净标签 stratify），保证公平可比
    y_ref = versions[2].y
    indices = np.arange(len(y_ref))
    train_idx, test_idx = train_test_split(
        indices, test_size=TEST_SIZE, random_state=RANDOM_SEED, stratify=y_ref
    )

    rows: list[dict] = []
    print("=" * 100)
    print("实验四：数据治理对 ML 效果影响（iris，固定种子 42，相同超参）")
    print("=" * 100)
    for ver in versions:
        X_train, X_test = ver.X[train_idx], ver.X[test_idx]
        y_train, y_test = ver.y[train_idx], ver.y[test_idx]
        for mname, mparams in MODEL_PARAMS.items():
            if mname == "RandomForest":
                model = RandomForestClassifier(**mparams)
            else:
                model = DecisionTreeClassifier(**mparams)
            row = train_and_eval(ver.name, mname, model, X_train, X_test, y_train, y_test)
            rows.append(row)
            print(
                f"{row['version']:<26} | {row['model']:<18} | "
                f"Accuracy={row['accuracy']:.4f} | F1(macro)={row['f1_macro']:.4f} | "
                f"训练耗时={row['train_elapsed_ms']:>8.2f} ms"
            )

    df = pd.DataFrame(rows)
    print("\n" + "-" * 100)
    print("三版本 × 两模型 指标对比表")
    print("-" * 100)
    pivot = df.pivot_table(
        index="version",
        columns="model",
        values=["accuracy", "f1_macro", "train_elapsed_ms"],
    )
    print(pivot.round(4))

    # 治理对 F1 的提升幅度（以 V1.0 为基线，RF 与 DT 取均值）
    print("\n" + "-" * 100)
    print("治理提升幅度（相对 V1.0 原始）")
    print("-" * 100)
    for ver in ("V1.1清理(净特征+错标签)", "V1.2修复标签(全净)"):
        base = df[df["version"] == "V1.0原始(脏特征+错标签)"]
        cur = df[df["version"] == ver]
        for model in ("RandomForest", "DecisionTree"):
            f1_base = base.loc[base["model"] == model, "f1_macro"].values[0]
            f1_cur = cur.loc[cur["model"] == model, "f1_macro"].values[0]
            print(f"{ver:<26} | {model:<18} | F1 提升 {f1_cur - f1_base:+.4f}")

    out_csv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "04_results.csv")
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"\n明细已写入：{out_csv}")


if __name__ == "__main__":
    main()
