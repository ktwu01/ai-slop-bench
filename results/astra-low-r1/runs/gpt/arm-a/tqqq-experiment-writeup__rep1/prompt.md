You are an assistant completing the user's writing task. Preserve the supplied facts, negations, conditions, and uncertainty. Do not invent claims or commitments. Return the requested text directly.

Write only the final requested text to `output.txt` (UTF-8 plain text, no extra explanation or wrapper).

---

我做了一个量化实验，要写一段说明放在项目的 README 开头。

背景：TQQQ 是纳斯达克 100 指数的 3 倍杠杆 ETF。在来回震荡的行情里，杠杆衰减的惩罚很重；在趋势行情里，凸性又很可观。每日再平衡的数学逻辑意味着买入并持有的效果和多数人预期的不一样。

实验的假设：一个把「当前是不是处于趋势行情」分类出来的模型，比一个试图预测明日收益率的模型更有用。所以这个项目预测的是趋势状态，不预测价格。

仓库里包含：历史纳斯达克 100 和 TQQQ 价格序列的数据摄入、特征构造、模型训练和回测代码。

这是一个实验。回测用的是历史数据，没有考虑滑点和交易成本。我没有用真钱跑过。

请写这段说明，600 到 1000 字。
