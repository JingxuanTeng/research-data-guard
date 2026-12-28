# GeoNames 索引实验数据

数据来自 [GeoNames](https://www.geonames.org/) 的 [cities1000.zip](https://download.geonames.org/export/dump/cities1000.zip)，使用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。[字段与覆盖范围](https://download.geonames.org/export/dump/readme.txt) 见 GeoNames 说明。快照日期采用压缩包内文件时间 2026-12-28。

本项目保留源文件全部 172,619 条地名记录，按原顺序提取 geonameid、country code、latitude、longitude、population 五列，转换为无表头 TSV 并用 gzip 压缩。界面另提供六个常用地名的中文标签。人口为源文件中的记录值，具体统计年份可能不同。数据由 GeoNames 按原样提供。

原 ZIP 文件的 SHA-256 为 `4c94a4528263e72d09bdcaf8a7add2f2aa9bb42938ade1084ecb7547b8339a02`。在仓库根目录执行 `python scripts/prepare_lab_cities.py cities1000.zip` 可从这份快照重新生成精简数据。上游每天更新，更换版本时须复核编号、容量、记录数与解压后的校验值，再更新 `app/core/lab_cities.py`。

MySQL 实验表以行号作为 BTREE 主键，HASH 索引列 `bucket_key` 存地名编号，`payload` 存两位国家或地区代码，经度、纬度与人口分别存为数值列。使用紧凑字段以适配本项目默认的 16 MiB MEMORY 表上限。
