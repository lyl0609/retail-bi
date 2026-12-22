# 原始数据下载指引

数据集:**UCI Machine Learning Repository — Online Retail**

- 数据集页面:<https://archive.ics.uci.edu/dataset/352/online+retail>
- 内容:英国一家在线零售批发商 2010-12-01 ~ 2011-12-09 的真实交易记录
- 规模:541,909 行 × 8 列,约 23 MB

## 下载与放置

1. 打开上面的数据集页面,下载 `Online Retail`(xlsx 压缩包);
2. 解压后把 **`Online Retail.xlsx`** 放到本目录(`data/raw/`);
3. 回到项目根目录,按 README 的「构建数据仓库」步骤运行 ETL 即可。

> 该文件较大,已通过 `.gitignore` 排除,不纳入代码仓库;ETL 也支持同名 `.csv` 文件。
