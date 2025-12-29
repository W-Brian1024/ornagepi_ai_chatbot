#!/usr/bin/env python3
import os
import sys
import subprocess
from collections import defaultdict
from datetime import datetime

# =========================
# 1. 分类规则（可自行扩展）
# =========================
CATEGORY_RULES = {
    "🧠 LLM / AI / ML": {
        "keywords": [
            "torch", "transformers", "diffusers", "accelerate",
            "sentencepiece", "tokenizers", "langchain",
            "llama", "qwen", "peft", "trl"
        ],
        "desc": "大模型、深度学习、推理与训练相关库"
    },
    "⚡ 加速 / CUDA / 编译": {
        "keywords": [
            "cuda", "cudnn", "triton", "xformers",
            "ninja", "cmake"
        ],
        "desc": "性能优化、GPU 加速、算子编译相关"
    },
    "📊 数据处理": {
        "keywords": [
            "numpy", "pandas", "scipy", "pyarrow"
        ],
        "desc": "数值计算、数据处理与分析"
    },
    "🌐 Web / API": {
        "keywords": [
            "fastapi", "flask", "uvicorn",
            "requests", "httpx"
        ],
        "desc": "Web 服务、接口与网络通信"
    },
    "🧪 开发 / 测试": {
        "keywords": [
            "pytest", "black", "flake8",
            "isort", "mypy"
        ],
        "desc": "开发、测试、代码质量工具"
    },
    "📦 底层依赖": {
        "keywords": [
            "six", "typing", "typing-extensions",
            "setuptools", "wheel", "packaging"
        ],
        "desc": "Python 基础依赖与兼容性支持"
    },
}


# =========================
# 2. 获取虚拟环境路径
# =========================
def get_venv_path():
    if len(sys.argv) > 1:
        return sys.argv[1]
    return os.environ.get("VIRTUAL_ENV")


# =========================
# 3. 生成 requirements.txt
# =========================
def generate_requirements(python_bin, out_file):
    with open(out_file, "w") as f:
        subprocess.run(
            [python_bin, "-m", "pip", "freeze"],
            stdout=f,
            check=True
        )


# =========================
# 4. 解析 & 分类分析
# =========================
def analyze_requirements(req_file):
    categories = defaultdict(list)
    unknown = []

    with open(req_file) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue

            pkg = line.split("==")[0].lower()
            matched = False

            for cat, rule in CATEGORY_RULES.items():
                if any(k in pkg for k in rule["keywords"]):
                    categories[cat].append(pkg)
                    matched = True
                    break

            if not matched:
                unknown.append(pkg)

    return categories, unknown


# =========================
# 5. 生成 Markdown 报告
# =========================
def generate_markdown_report(
    report_file,
    venv,
    python_bin,
    site_packages,
    categories,
    unknown
):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with open(report_file, "w") as md:
        md.write(f"# Python 虚拟环境 Lib 分析报告\n\n")
        md.write(f"- **生成时间**：{now}\n")
        md.write(f"- **虚拟环境路径**：`{venv}`\n")
        md.write(f"- **Python 解释器**：`{python_bin}`\n\n")

        md.write("## 📂 site-packages 路径\n\n")
        for p in site_packages:
            md.write(f"- `{p}`\n")

        md.write("\n---\n\n")
        md.write("## 📊 库用途分类分析\n\n")

        total = 0
        for cat, pkgs in categories.items():
            total += len(pkgs)
            rule = CATEGORY_RULES[cat]
            md.write(f"### {cat}\n\n")
            md.write(f"- **用途**：{rule['desc']}\n")
            md.write(f"- **数量**：{len(pkgs)}\n")
            md.write(f"- **包含库**：\n")
            for p in sorted(pkgs):
                md.write(f"  - `{p}`\n")
            md.write("\n")

        md.write("### ❓ 未分类库\n\n")
        md.write(f"- **数量**：{len(unknown)}\n")
        if unknown:
            for p in sorted(unknown):
                md.write(f"  - `{p}`\n")
        else:
            md.write("- 无\n")

        md.write("\n---\n\n")
        md.write("## 🧠 环境用途总结（自动生成）\n\n")

        if "🧠 LLM / AI / ML" in categories:
            md.write("- 该环境以 **AI / 大模型相关用途** 为主\n")
        if "⚡ 加速 / CUDA / 编译" in categories:
            md.write("- 明显包含 **GPU / 性能加速组件**\n")
        if "🌐 Web / API" in categories:
            md.write("- 可用于 **Web 服务或 API 部署**\n")

        md.write(f"\n- **总库数量（不含未分类）**：{total}\n")


# =========================
# 6. 主流程
# =========================
def main():
    venv = get_venv_path()
    if not venv:
        print("❌ 未指定虚拟环境，且当前未激活环境")
        sys.exit(1)

    python_bin = os.path.join(venv, "bin", "python")
    if not os.path.isfile(python_bin):
        print(f"❌ 未找到 python: {python_bin}")
        sys.exit(1)

    print(f"🔹 Virtual env : {venv}")
    print(f"🔹 Python bin  : {python_bin}")

    # site-packages
    result = subprocess.check_output(
        [python_bin, "-c", "import site; print('\\n'.join(site.getsitepackages()))"],
        text=True
    )
    site_packages = result.strip().splitlines()

    # 输出文件
    req_file = "requirements.txt"
    report_file = "lib_analysis_report.md"

    print(f"\n🔹 Generating {req_file}")
    generate_requirements(python_bin, req_file)

    print("🔹 Analyzing libraries")
    categories, unknown = analyze_requirements(req_file)

    print(f"🔹 Generating Markdown report -> {report_file}")
    generate_markdown_report(
        report_file,
        venv,
        python_bin,
        site_packages,
        categories,
        unknown
    )

    print("\n✅ 完成")
    print(f"  - requirements.txt")
    print(f"  - lib_analysis_report.md")


if __name__ == "__main__":
    main()
