# HealthPilot AI 全球地理基础数据（17.1）

版本 `2026.12.23-1`，Schema `1.0.0`。本目录提供全球地理选择、环境感知和后续区域健康任务调度所需的静态参考数据。坐标是区域代表点，用于估计区域天气、空气质量等环境条件，不提供用户精确定位或动态气象数据。

## 1. 文件与数据规模

四份区域文件均为 UTF-8 JSON 数组，每行一个对象，按照 `country_code`、`region_key` 稳定排序。`metadata.json` 是 JSON 版本清单对象，保存来源、统计、校验与中国区划坐标交叉索引。

| 文件 | 层级 | 记录数 | 中文名称覆盖率 | 有坐标 / 时区 | 可选择 |
| --- | --- | ---: | ---: | ---: | ---: |
| `countries.json` | 国家及地区 | 250 | 100% | 0 / 0 | 0 |
| `provinces.json` | 一级行政区域 | 3,803 | 61.50% | 31 / 31 | 0 |
| `cities.json` | 城市、地级区域及主要聚居地 | 29,770 | 33.27% | 29,770 / 29,770 | 29,768 |
| `districts.json` | 中国大陆县级行政区划名录 | 2,847 | 100% | 2,847 / 2,847 | 2,847 |
| 合计 | | 36,670 | 41.84% | 32,648 / 32,648 | 32,615 |

244 个国家及地区存在可选择的城市或区县。全部 32,615 个可选区域具有合法经纬度和有效 IANA 时区。国家和省级区域主要用于导航，除大陆省级区域外未提供其代表点。

中国大陆按公开行政区划代码名录口径收录 31 省级、333 正式地级、2,847 正式县级，另有 4 个直辖市城市查询节点，实际 `CITY` 文件的大陆记录为 337 条。大陆各级规范中文覆盖率为 100%，所有城市、区县均可选择且具有坐标和时区。

## 2. 字段定义

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `region_key` | string | 全局稳定区域键，后续数据库自然键。 |
| `parent_key` | string/null | 父节点区域键，仅国家或地区根节点为 null。 |
| `level` | string | `COUNTRY`、`PROVINCE`、`CITY`、`DISTRICT`。 |
| `country_code` | string | GeoNames 使用的二位地区编码。保留 ISO alpha-2 现行编码以及用户分配编码 XK（非正式 ISO 编码）。 |
| `admin1_code`、`admin2_code`、`admin3_code` | string/null | GeoNames 源一级、二级、三级行政代码，不保证等于官方代码或及时反映行政变更。 |
| `administrative_code` | string/null | 已确认的官方行政区划代码，中国大陆为六位字符串。 |
| `administrative_type` | string/null | 实际行政类型或地理实体类型，如 `PREFECTURE_LEVEL_CITY`、`AUTONOMOUS_PREFECTURE`、`MUNICIPAL_DISTRICT`、`COUNTY_LEVEL_CITY`、`BANNER`、`POPULATED_PLACE`。 |
| `source`、`source_id` | string、string/null | 主要区域名录来源及其标识。`GEONAMES` 使用 GeoNames ID，`CN_ADMIN` 使用官方行政区划代码。 |
| `name` | string | 原始区域名称，大陆为现行规范中文名。 |
| `name_zh`、`name_en` | string/null | 简体中文、英文名称。缺少英文时可保留来源中的拉丁转写；无可靠名称时为 null。 |
| `aliases` | string[] | 原名、可靠中英文别名、常见简称和拼音搜索词。 |
| `latitude`、`longitude` | number/null | WGS84（EPSG:4326）代表点，纬度 -90~90、经度 -180~180。 |
| `timezone` | string/null | IANA 时区标识。 |
| `population` | integer/null | 数据源人口参考值；缺失或来源不明为 null，来源年份和口径可能不一致。 |
| `feature_code` | string/null | 用于代表点的 GeoNames 要素编码。Wikidata 坐标补充记录为 null。 |
| `selectable` | boolean | 是否能作为用户所在地最终选择。 |
| `enabled` | boolean | 是否启用记录。导航层仅在具有可选择后代时启用。 |

编码字段均为字符串；名称与坐标不能充当唯一键。未取得的信息用 JSON null 表达。

## 3. 层级与稳定编码

常规关系是 COUNTRY → PROVINCE → CITY → DISTRICT。无一级行政区的地区可由 COUNTRY 直接关联 CITY；中国省直辖县级单位允许 PROVINCE → DISTRICT。关系使用 `parent_key`，后续导入必须按父级优先顺序，或先导入节点再关联父节点。禁止用 GeoNames 行政编码替代父键。

| 区域 | 键规则 | 示例 |
| --- | --- | --- |
| 国家及地区 | `COUNTRY:<地区码>` | `COUNTRY:CN` |
| 境外一级区域 | `PROVINCE:<地区码>.<GeoNames admin1>` | `PROVINCE:US.CA` |
| 境外城市 | `CITY:<GeoNames ID>` | `CITY:5368361` |
| 大陆省、地级、县级 | `<LEVEL>:CN:<官方六位代码>` | `PROVINCE:CN:440000`、`CITY:CN:440300`、`DISTRICT:CN:440307` |
| 直辖市城市查询节点 | `CITY:CN:<省级代码>` | `CITY:CN:110000` |

直辖市保留真实省级节点和有 GeoNames 城市代表点的城市查询节点，查询节点的 `administrative_code` 为 null，不作为额外法定行政区。自治州、地区、盟均归入 CITY；县级市、自治县、旗、自治旗、林区、特区归 DISTRICT，且用实际类型区分。

中国大陆名录按官方代码确定层级，避免把乡镇、功能区、街道或居民点升级为行政城市。香港、澳门、台湾使用 GeoNames 的 HK、MO、TW 地理记录分别归组，中文根名称为中国香港、中国澳门、中国台湾。澳门堂区及填海区域作为地理导航分类，香港对应地区作为地理分区；两者均不混入大陆省市。金门县按大陆公开名录的福建泉州归属保留，TW 的 GeoNames 地名独立保留，应用应依据完整区域编码和路径消歧。

澳门和毛里塔尼亚首都努瓦克肖特属于跨局部行政分区的城市级整体，直接关联其地区或国家；马耳他城市的一级归属依据官方地方议会名录纠正。境外仍有少数源行政编码无法可靠关联的记录，按停用处理。

## 4. 清洗、名称与搜索

- 排除 `AN`、`CS` 历史地区码。世界城市选择 GeoNames 首都、行政驻地和人口不少于 15,000 的普通聚居点，排除废弃、历史、城区附属要素和明确村庄等。保留全球不同国家实际存在的同名城市。
- 大陆正式层级以行政代码为准，补齐温州、绍兴、衢州、舟山、大连、鞍山、丹东、锦州、扬州、泰州、淮安、烟台、潍坊、淄博、岳阳、常德等地级节点，并按行政名录纠正所有省份的层级。县级市不再在 CITY 重复收录。
- 规范 Unicode NFC、空白和繁简。GeoNames 多语言表流式筛出中文、英文、拼音；显式标记为历史的别名和已结束别名排除，保留有限的当前搜索候选。大陆优先官方全称及简称，拼音作为搜索转写，常见多音地名按已知读音补充。缺失中文使用 `name` 兜底，不批量猜译。
- 搜索时对别名、原名、中文和英文统一作 Unicode 规范化、不区分大小写。名称匹配不等于唯一命中，返回完整父级链。深圳、深圳市、Shenzhen、shenzhen、龙岗、龙岗区、Longgang、武汉、Wuhan 均已验证。
- GeoNames 别名是协作数据，可能仍有未标记的旧名称或转写差异。拼音及英文译名未逐条人工审校。

### 现行区划变更

2025 年重庆撤销江北区（500105）、渝北区（500112），新增两江新区（500157），北碚区的部分辖区也有调整。本版本采用现行代码两江新区，且其坐标由 Wikidata 当前代码、名称和上级一致的记录补足。2026 年核实新疆新增岑岭县（653132）、草湖市（659013），已纳入。公开基准中的其他历史撤销、改名记录不作为现行节点导入。

## 5. 坐标和时区来源

GeoNames 代表点使用 WGS84，保留来源精度。中国正式区划先按省、上级行政码和现行名称匹配行政点，必要时核对行政地名转写或唯一终止历史承继单位的代表点。`metadata.json` 的 `cn_coordinate_sources` 按官方代码记录实际坐标来源标识与匹配方法，可定位 GeoNames 原始 ID 或 Wikidata QID。行政点代表整个区域，不要求位于政府办公楼；使用历史承继点的 23 条仍建议在有权威边界数据时复核。

68 个 GeoNames 缺可靠匹配的区县通过 Wikidata 补充坐标，结构化查询同时校验行政编码、规范中文名和上级行政区域。GeoNames 缺有效时区的大陆点与 Wikidata 补充点使用中国标准时间的 IANA 区域名 `Asia/Shanghai`，有效 GeoNames 时区包括 `Asia/Urumqi`。备用时区对应编码记录在 metadata。

城市与区县坐标独立获取，没有将父级城市坐标复制给区县。所有可选区域已完成数值范围、有限值与 IANA 时区校验；没有加载行政边界多边形逐点实测，代表点与实际气象站、区域面积或用户位置存在差异。海岛、跨地级大区域和省直辖县距父级中心可能较远，42 个距离超过 300 km 的记录列入 metadata 警告清单，作为后续边界复核队列。

## 6. 来源及许可

| 数据 | 来源及许可 |
| --- | --- |
| 国家、一级行政区、主要城市、多语言、中国全量地名坐标 | [GeoNames 数据下载](https://download.geonames.org/export/dump/)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。署名 GeoNames（https://www.geonames.org/），经 HealthPilot AI 清洗及合并修改。本机 2026-12-22/23 快照，中国 CN.zip 于 2026-12-23 获取。 |
| 中国行政代码及历史变更 | [yescallop/areacodes](https://github.com/yescallop/areacodes)，[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)，采用 2025 年末基准；其原始来源为[民政部国家地名信息库](https://dmfw.mca.gov.cn/XzqhVersionPublish.html)。 |
| 68 个区县代表点 | [Wikidata 查询服务](https://query.wikidata.org/sparql)，[CC0 1.0](https://www.wikidata.org/wiki/Wikidata:Licensing)，2026-12-23 按行政代码查询，QID 详见 metadata。 |
| 已核实行政事实 | [重庆市民政局 2025 区划代码公告](https://mzj.cq.gov.cn/zwgk_218/zfxxgkml/tzgg/202512/t20251205_15215632.html)、[新疆岑岭县公告](https://www.xinjiang.gov.cn/xinjiang/tzgg/202603/285e5d25b8ad4eae8df6b0f0efe847f6.shtml)、[草湖市公告](https://www.xinjiang.gov.cn/xinjiang/tzgg/202604/3691350b13064945947d8f78933ccb3e.shtml)、[World Insight Lab 2025 基准与 2026 变更说明](https://huggingface.co/datasets/WorldInsightLab/china-admin-divisions)、[行政区划网 2026 统计](https://xzqh.org/show/china/2026/index.html)、[马耳他地方议会清单](https://address.gov.mt/local-council/)。仅用于核对公开代码、名称、变更及归属事实。 |

GeoNames 数据允许按 CC BY 4.0 再分发，应保持署名、许可链接及修改说明。结合的 CC0 数据不增加署名义务，仍保留出处便于维护。项目整体许可证不覆盖第三方资料的原始许可。原始文件与版本指纹保存在 metadata 清单，未将原始压缩包、商业地图或中间数据纳入仓库。

## 7. 集中数据质量验收（2026-12-23）

36,670 条逐条通过 UTF-8 JSON、22 字段结构、字段类型、唯一键、非有限数值、父节点存在、层级、国家归属、循环检查和稳定排序校验。32,615 个可选区域坐标、时区及父节点启用状态全部通过。大陆 3,211 个官方代码、规范中文与父级与基准及两项新增完全一致，所有坐标均与 GeoNames 或 Wikidata 对应来源一致。全部境外城市的经纬度、时区、国家码与原始 GeoNames 行一致。区县之间以及区县与父级坐标完全重复数为 0。

重点样本全部通过（十三组）：深圳龙岗、南山、广州天河、武汉洪山、宜昌西陵、张家界永定、温州鹿城、大连中山、北京朝阳、上海浦东、重庆两江新区、日本大阪市、美国洛杉矶。渝北区根据现行变更替换为两江新区。另用固定随机种子 1701 抽取 20 个不同国家的城市，核对父链、源坐标和时区。具体经纬度、完整路径和源 ID 可在 metadata 中复查。

**警告及遗留项**

- 1,050 条记录停用。其中 6 个国家/地区、1,042 个一级行政区没有可选后代；2 条境外城市（Şabat、Quận Đức Thịnh）一级行政码未匹配。保留记录以待修复，不影响可选区域质量。
- 992 组同名城市和 28 组同名区县保留各自 ID 及父链；城市及聚居地不是全球各国法定市级建制的完整名单，全球县级覆盖留待后续增量建设。
- 2026 年新增代码已按可核对资料增补，未取得 2026 年末全量官方表；后续需继续核对最新公告、非代码边界调整、历史承继点和行政中心迁移。没有行政边界多边形验证，也没有逐条人工核验中文译名、英文和人口。
- 42 个区县距其父级代表点超过 300 km，含新疆省直辖、三沙海域及较大地级区域。距离警告用于复核，不直接推导行政归属错误。

验收状态为 `PASS_WITH_WARNINGS`，可以开始第 17.2 阶段 MySQL 数据库设计；数据库导入、查询接口、地图/环境 API 联调及用户位置选择仍待后续实现。

## 8. 后续更新与维护

1. 从上述开放数据源获取新快照，固定下载日期、版本、许可及 SHA-256，保留旧版本区域键清单供迁移比对。
2. 先更新官方行政区名录与变更，确认新增、撤销、合并、同码改名和跨层级关系。区域代码保持字符串，旧码迁移需明确承继关系；多对多调整不能自动迁移用户所在地。
3. 使用同一省级/父级约束和名称匹配更新代表点，补充可靠的公开数据。既有坐标变更应审查来源与位置；时区使用 IANA 版本更新。
4. 规范字段、别名、启用条件及排序，重新验证完整层级、坐标范围、来源交叉索引、同名与覆盖率，并更新 metadata 的版本、统计及四个区域 JSON 的 SHA-256。暂时不具备可靠归属或坐标的区域停用。
5. 在后续 Java 导入服务中使用 `region_key` 幂等更新、父级关联和版本审计。筛选最终选择时同时要求 `enabled && selectable`。入口应处理无可选后代、直辖县、城市国家等特殊路径，避免用名称做外键。

PowerShell 可核对版本及文件摘要（从项目根目录执行）：

```powershell
$meta = Get-Content data/geonames/metadata.json -Raw -Encoding UTF8 | ConvertFrom-Json
$meta.dataset_version
Get-FileHash data/geonames/countries.json,data/geonames/provinces.json,data/geonames/cities.json,data/geonames/districts.json -Algorithm SHA256
$meta.data_files | ConvertTo-Json -Depth 4
```
