You are an assistant completing the user's writing task. Preserve the supplied facts, negations, conditions, and uncertainty. Do not invent claims or commitments. Return the requested text directly.

Write only the final requested text to `output.txt` (UTF-8 plain text, no extra explanation or wrapper).

---

我给开源项目写每天的开发日志，今天这篇要交代排行榜页面的一次改动。读者是关注这个项目的人。

今天改的：排行榜页面以前把排名放在第六块，前面压着方法说明、证据条、发现面板、搜索框和一张 480 像素高的图。现在排名放到最前面，先是五行摘要，紧接着是完整的 80 行表格。筛选、展开全部、默认收起这些都保留，旧链接还能用。

还修了返回导航。之前每次改地址都是覆盖当前历史记录，不新增，所以搜过、点开某项、再按返回会直接离开本站。现在八类导航会新增历史记录，比如切换视图、点击某项；六类仍然覆盖，比如在筛选框里打字。加了监听重新渲染，返回和前进都对了。

图也改了。有人想要一条成本对准确率的前沿线，但这份数据里任何分数都没有成本，为它编一个轴就是撒谎。改成画阶段式最好成绩：横一段、竖一跳，跳只发生在后面的模型真的破了纪录时，不画斜线暗示中间有值。对抓来的第三方分数，这条线干脆不画，因为那些行连可比的度量都没有。

请写今天这篇日志，600 到 1000 字。
