You are an assistant completing the user's writing task. Preserve the supplied facts, negations, conditions, and uncertainty. Do not invent claims or commitments. Return the requested text directly.

Write only the final requested text to `output.txt` (UTF-8 plain text, no extra explanation or wrapper).

---

我给组里写了一个小工具，要在组会上介绍一下，让大家知道它能做什么。

工具做的事：把组里散落在各处的实验记录文件扫一遍，按日期和实验编号归到一起，每组附上原文件的路径链接。

使用方式：跑一次脚本，生成一个索引页面，点进去能跳到原文件。

需要说明的边界：它只读文件，不改动任何原文件，也不移动文件位置。归类是按文件名里的日期和编号来的，文件名不规范的会归到「未识别」那一组，需要人工确认。它不判断实验记录的内容对不对，也不替人写总结。

下周一开始先给三个人试用，两周后收集意见再决定要不要推给全组。

请写这段组会介绍，600 到 1000 字。
