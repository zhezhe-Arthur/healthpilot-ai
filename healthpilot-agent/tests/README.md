# Agent 测试目录

按功能组织测试；文件保留原名称，便于查找。

| 目录 | 内容 |
|---|---|
| `guardrails/` | 安全模型配置、响应解析、中间件、降级回复及真实安全模型用例 |
| `intent/` | 意图规则、分类器模拟测试和真实小模型用例 |
| `planning/` | 周计划规则、生成及 Python / Java 保存契约 |
| `runtime/` | Runtime 编排、同周草稿调整契约及真实双 Agent 验收 |
| `skills/` | Skills 元数据和内部引用路径检查 |
| `shared/` | 共享计划数据工厂与项目路径常量，不放测试用例 |
| `manual/` | 手工调用脚本，不由 pytest 自动执行 |

从 `healthpilot-agent` 目录使用对应虚拟环境的 Python 执行：

```powershell
# 默认离线测试，pytest.ini 排除 live 标记
python -m pytest -q

# 按功能运行离线测试
python -m pytest tests/guardrails -q
python -m pytest tests/intent -q
python -m pytest tests/planning tests/runtime -q

# 仅检查全部用例能否被收集，不执行模型调用
python -m pytest --collect-only -q -m ''
```

真实服务用例使用 `@pytest.mark.live`。运行以下命令前，先配置实际模型服务；调用可能产生费用：

```powershell
$env:RUN_LLM_TESTS = '1'
try {
    python -m pytest tests/runtime/test_runtime_live.py -m live -q
    # 其他功能可指定 tests/intent、tests/guardrails 或 tests/planning
} finally {
    Remove-Item Env:RUN_LLM_TESTS -ErrorAction SilentlyContinue
}
```

`-m live` 覆盖默认的 `not live` 选择；仅设置环境变量不会改变默认选择。计划生成和 Runtime 真实测试保留了原有的 `RUN_LLM_TESTS=1` 检查。

手工查看 Skills 调用：

```powershell
python -m tests.manual.inspect_skills
```

该脚本会直接调用模型，不受 pytest 标记控制。

新增测试放入对应功能目录。真实网络调用必须标记 `live`；混合文件只标记真实调用函数，不排除同文件中的离线用例。共享数据从 `tests.shared.plan_fixtures` 导入，共享路径从 `tests.shared.paths` 导入，不从其他测试文件借用辅助函数。

2026-12-01 意图/路由审查修复：默认离线运行324项通过、27项真实服务用例排除。新增非健康计划、否定后咨询和同周草稿调整边界回归；未调用真实模型或 Java 服务。此前分目录时235项收集、208项通过为历史结果。
