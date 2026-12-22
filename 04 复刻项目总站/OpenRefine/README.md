# OpenRefine 本方复刻

[本次上传与验收情况](本次上传.md)


## 本方名称与版本
OpenRefine 本机复刻 · 0.1.0-local（对照原版公开 3.10.1 文档口径）

## 用途与本方范围
本机数据清洗：导入脏表、分面/聚类/表达式变换、导出文件与项目包。数据留在本机工作区。不含未授权云端与付费服务。

## 参考链接
- 原版 https://openrefine.org/
- 手册 https://openrefine.org/docs/
- 上游 https://github.com/OpenRefine/OpenRefine

## 样例与预期结果
合成 CSV `city,score,when,note`：建项目后文本分面可选 NYC，导出 JSON/SQL/模板文件非空。详见 `05 测试与验收/` 回执。

## 进度与对照（2026-12-19）
- 功能对照总表：[原版与复刻版功能对比表](原版与复刻版功能对比表.md)
- 当前进度：`00 项目管理/当前进度.md`
- 交付说明：`07 成品与交付/交付说明.md`
- 用户口径：需向第三方申请授权/凭据的能力不计入复刻缺口 → 计入验收缺口 0。


<!-- RAE project sections -->
## 项目目录

- **00 项目管理** · [AI接手说明.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/AI%E6%8E%A5%E6%89%8B%E8%AF%B4%E6%98%8E.md)、[人工介入事项.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/%E4%BA%BA%E5%B7%A5%E4%BB%8B%E5%85%A5%E4%BA%8B%E9%A1%B9.md)、[任务分配.md](00%20%E9%A1%B9%E7%9B%AE%E7%AE%A1%E7%90%86/%E4%BB%BB%E5%8A%A1%E5%88%86%E9%85%8D.md)
- **01 产品需求** · [功能清单.json](01%20%E4%BA%A7%E5%93%81%E9%9C%80%E6%B1%82/%E5%8A%9F%E8%83%BD%E6%B8%85%E5%8D%95.json)、[项目现有信息汇总.md](01%20%E4%BA%A7%E5%93%81%E9%9C%80%E6%B1%82/%E9%A1%B9%E7%9B%AE%E7%8E%B0%E6%9C%89%E4%BF%A1%E6%81%AF%E6%B1%87%E6%80%BB.md)
- **02 技术设计** · [probe.py](02%20%E6%8A%80%E6%9C%AF%E8%AE%BE%E8%AE%A1/probe.py)、[__init__.py](02%20%E6%8A%80%E6%9C%AF%E8%AE%BE%E8%AE%A1/%E6%8E%A2%E9%92%88%E4%BE%9D%E8%B5%96/__init__.py)、[engine.py](02%20%E6%8A%80%E6%9C%AF%E8%AE%BE%E8%AE%A1/%E6%8E%A2%E9%92%88%E4%BE%9D%E8%B5%96/engine.py)
- **03 功能开发** · [功能卡.md](03%20%E5%8A%9F%E8%83%BD%E5%BC%80%E5%8F%91/%E5%8A%9F%E8%83%BD%E5%8D%A1.md)
- **04 程序源码** · [app.py](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/app.py)、[catalog.json](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/catalog.json)、[index.html](04%20%E7%A8%8B%E5%BA%8F%E6%BA%90%E7%A0%81/index.html)
- **05 测试与验收** · [F001-原版.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F001-%E5%8E%9F%E7%89%88.json)、[F001-本方.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F001-%E6%9C%AC%E6%96%B9.json)、[F002-原版.json](05%20%E6%B5%8B%E8%AF%95%E4%B8%8E%E9%AA%8C%E6%94%B6/F002-%E5%8E%9F%E7%89%88.json)
- **06 部署与运行** · [GoogleSheets接入说明.md](06%20%E9%83%A8%E7%BD%B2%E4%B8%8E%E8%BF%90%E8%A1%8C/GoogleSheets%E6%8E%A5%E5%85%A5%E8%AF%B4%E6%98%8E.md)、[使用说明.md](06%20%E9%83%A8%E7%BD%B2%E4%B8%8E%E8%BF%90%E8%A1%8C/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E.md)
- **07 成品与交付** · [交付说明.md](07%20%E6%88%90%E5%93%81%E4%B8%8E%E4%BA%A4%E4%BB%98/%E4%BA%A4%E4%BB%98%E8%AF%B4%E6%98%8E.md)、[版本记录.md](07%20%E6%88%90%E5%93%81%E4%B8%8E%E4%BA%A4%E4%BB%98/%E7%89%88%E6%9C%AC%E8%AE%B0%E5%BD%95.md)
<!-- /RAE project sections -->
