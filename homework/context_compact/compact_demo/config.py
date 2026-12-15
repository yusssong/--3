"""所有阈值集中在这里。

作业里最忌讳的事情：把 200_000 这种数字散落在代码各处，调一次要改十个地方。
"""

from __future__ import annotations

from dataclasses import dataclass

# compact 工具返回的标记字符串。中间件靠它判断"模型主动要求压缩"。
# 为什么用标记而不是直接压？见 middleware.py 头部注释第 3 条。
COMPACT_MARKER = "[compact-requested]"


@dataclass(frozen=True)
class CompactConfig:
    """四步压缩的阈值，单位全部是"字符数"（不是 token，见 README 已知限制）。"""

    # ① tool_result_budget：只处理"最新一批"工具结果
    batch_char_limit: int = 200_000        # 最新一批 tool_result 总字符上限
    large_result_char_limit: int = 30_000  # 单条超过这个值才值得落盘
    preview_chars: int = 2_000             # 落盘后留多少字预览

    # ② snip：消息条数触发
    snip_trigger: int = 50                 # 超过 50 条就剪
    snip_target: int = 30                  # 剪到 30 条左右
    snip_head: int = 3                     # 永远保留开头 3 条（任务起点）

    # ③ micro_compact / fit_tool_results：按总字符数触发
    context_char_limit: int = 50_000       # 整段上下文的上限
    target_ratio: float = 0.8              # 压到上限的 80%，留余量
    keep_recent_results: int = 3           # 最近 3 条工具结果不动（模型还要用）

    # ④ compact_history / reactive_compact
    summary_input_char_limit: int = 80_000 # 喂给摘要模型的原文上限
    keep_recent_messages: int = 5          # reactive 时保留最近几条
    reactive_max_retries: int = 1          # prompt_too_long 只重试一次

    @property
    def target_chars(self) -> int:
        """压缩目标：50_000 * 0.8 = 40_000。"""
        return int(self.context_char_limit * self.target_ratio)

    def validate(self) -> None:
        """启动时校验，避免阈值写反导致死循环压缩。"""
        if self.snip_head + 1 >= self.snip_target:
            raise ValueError("snip_target 必须明显大于 snip_head，否则剪不动")
        if not 0 < self.target_ratio <= 1:
            raise ValueError("target_ratio 应在 (0, 1] 区间")
        if self.keep_recent_results < 1:
            raise ValueError("keep_recent_results 至少为 1")