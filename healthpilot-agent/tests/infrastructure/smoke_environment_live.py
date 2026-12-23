"""
HealthPilot 环境感知真实接口测试脚本。

功能：
1. 从全国60个城市中随机抽取指定数量的城市。
2. 调用真实和风天气 API。
3. 禁用 Redis 环境数据缓存。
4. 完整打印环境数据及查询进度。
5. 单个城市失败不影响其他城市测试。
6. 不调用大模型，不调用 Tavily。

执行方式：
python -m tests.infrastructure.smoke_environment_live
python -m tests.infrastructure.smoke_environment_live --count 5
"""

import argparse
import json
import random
import time
import traceback

from datetime import datetime


# ============================================================
# 全国城市随机池（60个城市）
# ============================================================

CITIES = [
    # 华北地区
    ("北京", "北京市", "101010100", 39.90, 116.41),
    ("天津", "天津市", "101030100", 39.12, 117.20),
    ("石家庄", "河北省", "101090101", 38.04, 114.51),
    ("张家口", "河北省", "101090301", 40.77, 114.88),
    ("承德", "河北省", "101090402", 40.95, 117.96),
    ("太原", "山西省", "101100101", 37.87, 112.55),
    ("大同", "山西省", "101100201", 40.08, 113.30),
    ("呼和浩特", "内蒙古自治区", "101080101", 40.84, 111.75),
    ("呼伦贝尔", "内蒙古自治区", "101081000", 49.21, 119.76),

    # 东北地区
    ("沈阳", "辽宁省", "101070101", 41.81, 123.43),
    ("大连", "辽宁省", "101070201", 38.91, 121.61),
    ("丹东", "辽宁省", "101070601", 40.13, 124.39),
    ("长春", "吉林省", "101060101", 43.82, 125.32),
    ("吉林", "吉林省", "101060201", 43.84, 126.55),
    ("哈尔滨", "黑龙江省", "101050101", 45.80, 126.53),
    ("齐齐哈尔", "黑龙江省", "101050201", 47.35, 123.92),
    ("漠河", "黑龙江省", "101050703", 52.97, 122.54),

    # 华东地区
    ("上海", "上海市", "101020100", 31.23, 121.47),
    ("南京", "江苏省", "101190101", 32.06, 118.80),
    ("苏州", "江苏省", "101190401", 31.30, 120.59),
    ("徐州", "江苏省", "101190801", 34.20, 117.28),
    ("杭州", "浙江省", "101210101", 30.27, 120.15),
    ("宁波", "浙江省", "101210401", 29.87, 121.55),
    ("温州", "浙江省", "101210701", 27.99, 120.70),
    ("合肥", "安徽省", "101220101", 31.82, 117.23),
    ("黄山", "安徽省", "101221001", 29.71, 118.34),
    ("福州", "福建省", "101230101", 26.08, 119.30),
    ("厦门", "福建省", "101230201", 24.48, 118.09),
    ("南昌", "江西省", "101240101", 28.68, 115.86),
    ("济南", "山东省", "101120101", 36.65, 117.12),
    ("青岛", "山东省", "101120201", 36.07, 120.38),

    # 华中地区
    ("郑州", "河南省", "101180101", 34.75, 113.63),
    ("洛阳", "河南省", "101180901", 34.62, 112.45),
    ("武汉", "湖北省", "101200101", 30.59, 114.30),
    ("宜昌", "湖北省", "101200901", 30.69, 111.29),
    ("恩施", "湖北省", "101201001", 30.27, 109.49),
    ("长沙", "湖南省", "101250101", 28.23, 112.94),
    ("张家界", "湖南省", "101251101", 29.12, 110.48),

    # 华南地区
    ("广州", "广东省", "101280101", 23.13, 113.26),
    ("深圳", "广东省", "101280601", 22.54, 114.06),
    ("珠海", "广东省", "101280701", 22.27, 113.58),
    ("汕头", "广东省", "101280501", 23.35, 116.68),
    ("南宁", "广西壮族自治区", "101300101", 22.82, 108.37),
    ("桂林", "广西壮族自治区", "101300501", 25.27, 110.29),
    ("海口", "海南省", "101310101", 20.04, 110.20),
    ("三亚", "海南省", "101310201", 18.25, 109.51),

    # 西南地区
    ("重庆", "重庆市", "101040100", 29.56, 106.55),
    ("成都", "四川省", "101270101", 30.57, 104.07),
    ("西昌", "四川省", "101271601", 27.89, 102.26),
    ("贵阳", "贵州省", "101260101", 26.65, 106.63),
    ("昆明", "云南省", "101290101", 25.04, 102.71),
    ("丽江", "云南省", "101291401", 26.86, 100.23),
    ("拉萨", "西藏自治区", "101140101", 29.65, 91.14),

    # 西北地区
    ("西安", "陕西省", "101110101", 34.34, 108.94),
    ("兰州", "甘肃省", "101160101", 36.06, 103.83),
    ("敦煌", "甘肃省", "101160808", 40.14, 94.66),
    ("西宁", "青海省", "101150101", 36.62, 101.78),
    ("银川", "宁夏回族自治区", "101170101", 38.49, 106.23),
    ("乌鲁木齐", "新疆维吾尔自治区", "101130101", 43.83, 87.62),
    ("喀什", "新疆维吾尔自治区", "101130901", 39.47, 75.99),
]


# ============================================================
# 控制台输出工具
# ============================================================

def log(*args):
    """立即输出，不等待缓冲区刷新。"""

    print(*args, flush=True)


def print_header(title: str):

    log()
    log("=" * 80)
    log(title)
    log("=" * 80)


def json_default(value):
    """支持 Pydantic 对象及日期类型的 JSON 序列化。"""

    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")

    if hasattr(value, "isoformat"):
        return value.isoformat()

    return str(value)


def print_json(title: str, data):

    log()
    log("-" * 80)
    log(title)
    log("-" * 80)

    if data is None:
        log("null（数据不可用）")
        return

    log(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=4,
            default=json_default,
        )
    )


# ============================================================
# 命令行参数
# ============================================================

def parse_args():

    parser = argparse.ArgumentParser(
        description="HealthPilot 多区域真实环境数据测试"
    )

    parser.add_argument(
        "-n",
        "--count",
        type=int,
        default=3,
        help="随机查询城市数量，默认3个",
    )

    args = parser.parse_args()

    if not 1 <= args.count <= len(CITIES):
        parser.error(
            f"城市数量必须在 1 至 {len(CITIES)} 之间"
        )

    return args


# ============================================================
# 单个城市测试
# ============================================================

def test_city(service, location, index: int, total: int):

    start = time.perf_counter()

    print_header(
        f"[{index}/{total}] 开始测试："
        f"{location.province} · {location.name}"
    )

    log(f"城市名称：{location.name}")
    log(f"城市 ID：{location.location_id}")
    log(f"所属省份：{location.province}")
    log(f"纬度：{location.latitude}")
    log(f"经度：{location.longitude}")
    log(f"时区：{location.timezone}")

    try:

        # ----------------------------------------------------
        # 1. 地理位置查询
        # ----------------------------------------------------

        log()
        log("[请求中] 正在查询地理位置信息……")

        geo_start = time.perf_counter()

        location_result = service.search_location(
            location.name,
            country_code="CN",
        )

        print_json(
            "1. 地理位置查询结果",
            location_result,
        )

        log(
            "[完成] 地理位置查询耗时："
            f"{time.perf_counter() - geo_start:.2f} 秒"
        )

        # ----------------------------------------------------
        # 2. 环境数据查询
        # ----------------------------------------------------

        log()
        log("[请求中] 正在调用真实环境数据接口……")
        log("    - 实时天气")
        log("    - 七天天气预报")
        log("    - 实时空气质量")
        log("    - 空气质量预报")
        log("    - 日出日落与白昼时长")
        log("    - 气象灾害预警")

        env_start = time.perf_counter()

        result = service.collect(
            location,
            refresh_dynamic=True,
        )

        log()
        log(
            "[完成] 环境数据接口查询耗时："
            f"{time.perf_counter() - env_start:.2f} 秒"
        )

        # ----------------------------------------------------
        # 3. 完整打印所有返回数据
        # ----------------------------------------------------

        print_json(
            "2. 实时天气",
            result.current_weather,
        )

        print_json(
            "3. 七天天气预报",
            result.weather_forecast,
        )

        print_json(
            "4. 实时空气质量",
            result.air_quality,
        )

        print_json(
            "5. 空气质量预报",
            result.air_quality_forecast,
        )

        print_json(
            "6. 日出日落与白昼时长",
            result.sunlight,
        )

        print_json(
            "7. 气象灾害预警",
            result.weather_alerts,
        )

        print_json(
            "8. 不可用数据及失败原因",
            result.unavailable,
        )

        # ----------------------------------------------------
        # 4. 测试结果判断
        # ----------------------------------------------------

        expected_fields = {
            "current_weather": result.current_weather,
            "weather_forecast": result.weather_forecast,
            "air_quality": result.air_quality,
            "air_quality_forecast": result.air_quality_forecast,
            "sunlight": result.sunlight,
            "weather_alerts": result.weather_alerts,
        }

        missing_fields = [
            name
            for name, value in expected_fields.items()
            if value is None
        ]

        if not result.sunlight and "sunlight" not in missing_fields:
            missing_fields.append("sunlight")

        success = (
            bool(location_result)
            and not bool(result.unavailable)
            and not missing_fields
        )

        elapsed = round(
            time.perf_counter() - start,
            2,
        )

        print_header(
            f"{location.name} 测试结果"
        )

        log(f"地理位置查询：{'成功' if location_result else '失败'}")

        for name, value in expected_fields.items():

            available = (
                value is not None
                and name not in missing_fields
                and name not in result.unavailable
            )

            status = "PASS" if available else "FAIL"

            log(f"[{status}] {name}")

        log(f"缺失字段：{missing_fields}")
        log(f"总耗时：{elapsed} 秒")

        if success:
            log(f"[PASS] {location.name} 环境数据查询成功")
        else:
            log(f"[FAIL] {location.name} 存在异常或缺失数据")

        return {
            "city": location.name,
            "province": location.province,
            "success": success,
            "elapsed": elapsed,
            "missing_fields": missing_fields,
            "unavailable": result.unavailable,
        }

    except Exception as exc:

        elapsed = round(
            time.perf_counter() - start,
            2,
        )

        log()
        log(f"[FAIL] {location.name} 查询发生异常")
        log(f"异常类型：{type(exc).__name__}")
        log(f"异常信息：{exc}")
        log(f"耗时：{elapsed} 秒")

        log()
        log("完整异常堆栈：")
        log(traceback.format_exc())

        return {
            "city": location.name,
            "province": location.province,
            "success": False,
            "elapsed": elapsed,
            "error": type(exc).__name__,
            "error_message": str(exc),
        }


# ============================================================
# 最终结果汇总
# ============================================================

def print_summary(summaries, total_elapsed: float):

    print_header("环境感知真实接口测试汇总")

    success_count = sum(
        1
        for item in summaries
        if item["success"]
    )

    failed_count = len(summaries) - success_count

    for index, item in enumerate(summaries, start=1):

        status = "PASS" if item["success"] else "FAIL"

        log(
            f"{index:02d}. "
            f"[{status}] "
            f"{item['province']} · {item['city']} "
            f"耗时：{item['elapsed']:.2f} 秒"
        )

        if not item["success"]:

            log(
                "    缺失字段：",
                item.get("missing_fields", []),
            )

            log(
                "    不可用数据：",
                item.get("unavailable", {}),
            )

            if item.get("error"):
                log(
                    "    异常类型：",
                    item["error"],
                )

    log("-" * 80)

    log(f"测试城市数量：{len(summaries)}")
    log(f"成功城市数量：{success_count}")
    log(f"失败城市数量：{failed_count}")

    if summaries:

        success_rate = (
            success_count / len(summaries) * 100
        )

        log(f"测试成功率：{success_rate:.2f}%")

    log(f"总耗时：{total_elapsed:.2f} 秒")

    log("-" * 80)

    if failed_count == 0 and summaries:
        log("[PASS] 所有城市环境数据查询成功")
        return 0

    log("[FAIL] 部分城市环境数据查询失败")

    return 1


# ============================================================
# 主程序
# ============================================================

def main():

    print_header("HealthPilot AI 环境感知真实接口测试")

    log("测试脚本已启动")
    log(f"启动时间：{datetime.now().isoformat()}")
    log("测试模式：真实第三方 API")
    log("Redis 环境缓存：禁用")
    log("大模型调用：禁用")
    log("Tavily 调用：禁用")
    log(f"随机城市池大小：{len(CITIES)}")

    args = parse_args()

    selected_cities = random.sample(
        CITIES,
        args.count,
    )

    log(f"本次测试数量：{args.count}")

    log()
    log("本次随机抽取的城市：")

    for index, city in enumerate(
        selected_cities,
        start=1,
    ):
        log(f"    {index}. {city[1]} · {city[0]}")

    # 延迟导入项目模块。
    # 即使配置加载失败，也能看到前面的启动信息。

    log()
    log("[初始化] 正在加载项目配置及环境服务……")

    from app.config import settings
    from app.infrastructure.qweather_client import QWeatherClient
    from app.services.environment_service import EnvironmentService
    from app.schemas.environment import LocationInfo

    log("[完成] 项目模块加载成功")

    if not settings.qweather_enabled:
        raise RuntimeError("和风天气服务未启用")

    config = settings.model_copy(
        update={
            "environment_cache_enabled": False,
            "tavily_enabled": False,
        }
    )

    log(f"和风天气 API Host：{config.qweather_api_host}")
    log("和风天气服务：已启用")

    locations = [
        LocationInfo(
            location_id=location_id,
            name=city,
            country="中国",
            country_code="CN",
            province=province,
            administrative_area=city,
            latitude=latitude,
            longitude=longitude,
            timezone="Asia/Shanghai",
        )
        for city, province, location_id, latitude, longitude
        in selected_cities
    ]

    total_start = time.perf_counter()

    summaries = []

    log()
    log("[初始化] 正在创建和风天气客户端……")

    client = QWeatherClient(config=config)

    log("[完成] 和风天气客户端创建成功")

    service = None

    try:

        log("[初始化] 正在创建 EnvironmentService……")

        service = EnvironmentService(
            qweather_client=client,
            tavily_client=None,
            config=config,
        )

        log("[完成] EnvironmentService 创建成功")

        for index, location in enumerate(
            locations,
            start=1,
        ):

            summary = test_city(
                service=service,
                location=location,
                index=index,
                total=len(locations),
            )

            summaries.append(summary)

    finally:

        log()
        log("[清理] 正在关闭环境服务及 HTTP 客户端……")

        if service is not None:
            service.close()
        else:
            client.close()

        log("[完成] 资源清理完成")

    total_elapsed = time.perf_counter() - total_start

    return print_summary(
        summaries,
        total_elapsed,
    )


# ============================================================
# 程序入口
# ============================================================

if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except KeyboardInterrupt:

        log()
        log("[STOP] 用户主动终止测试")

        raise SystemExit(130)

    except Exception as exc:

        print_header("测试脚本执行失败")

        log(f"异常类型：{type(exc).__name__}")
        log(f"异常信息：{exc}")

        log()
        log(traceback.format_exc())

        raise SystemExit(1)