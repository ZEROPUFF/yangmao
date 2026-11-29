"""处理流水线：一条 Item 依次经过 steps 里的各个步骤，最后发到群里。

步骤顺序在 runner.py 的 DEFAULT_STEPS 里，加功能 = 写一个新步骤插进去。
"""

from .runner import DEFAULT_STEPS, Outcome, Pipeline

__all__ = ["DEFAULT_STEPS", "Outcome", "Pipeline"]
