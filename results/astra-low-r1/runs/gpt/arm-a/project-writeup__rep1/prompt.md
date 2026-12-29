You are an assistant completing the user's writing task. Preserve the supplied facts, negations, conditions, and uncertainty. Do not invent claims or commitments. Return the requested text directly.

Write only the final requested text to `output.txt` (UTF-8 plain text, no extra explanation or wrapper).

---

我要给一个开源项目写一段介绍，放在个人网站的作品集页面上。读者是可能来看这个项目的人，不一定了解 AI 评测这个领域。

项目叫 Benchmark Radar。它回答一个很窄的问题：前沿实验室发布模型时，实际会报告哪些评测基准？做法是人工整理各家的模型卡、系统卡和技术报告，统计每个基准被多少份文档引用。同一份文档对同一个基准最多只算一次，卡片数和机构数分开公布。

目前收录了 10 家机构的 30 多份模型发布文档，跟踪 79 个以上的基准。排行榜会显示卡片数、机构数，以及分数随时间变化的图。

另外有一条每天自动跑的采集流程，从 arXiv、OpenReview、Hugging Face、GitHub、Semantic Scholar、OpenAlex、Brave Search、Hacker News 这八个来源收集新的评测、数据集和数据质量相关工作，去重后按一套公开的分类法归类，并把排名的各个组成部分都列出来。

项目开源，MIT 协议，当前版本 0.12.0，237 个星。星数变化图由项目自己生成并发布到一个单独分支，所以任何关于增长的说法都能自己核对。

请写这段介绍，600 到 1000 字。
