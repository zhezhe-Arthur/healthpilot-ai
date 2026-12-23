import argparse
import time
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_DATA_DIR = Path(r"D:\AI\geonames-data")

REQUIRED_FILES = (
    "countryInfo.txt",
    "admin1CodesASCII.txt",
    "cities15000.txt",
    "alternateNamesV2.txt",
)


def read_rows(path):
    """逐行读取 GeoNames TSV 文件。"""
    with path.open("r", encoding="utf-8-sig") as file:
        for line in file:
            line = line.rstrip("\r\n")

            if not line or line.startswith("#"):
                continue

            yield line.split("\t")


def load_countries(path):
    countries = {}

    for row in read_rows(path):
        if len(row) < 19:
            continue

        countries[row[0]] = {
            "code": row[0],
            "name": row[4],
            "geoname_id": row[16],
        }

    return countries


def load_provinces(path):
    provinces = {}

    for row in read_rows(path):
        if len(row) < 4:
            continue

        code = row[0]

        provinces[code] = {
            "code": code,
            "country_code": code.split(".")[0],
            "name": row[1],
            "ascii_name": row[2],
            "geoname_id": row[3],
        }

    return provinces


def load_cities(path):
    cities = {}

    for row in read_rows(path):
        if len(row) < 19:
            continue

        cities[row[0]] = {
            "geoname_id": row[0],
            "name": row[1],
            "ascii_name": row[2],
            "latitude": row[4],
            "longitude": row[5],
            "feature_class": row[6],
            "feature_code": row[7],
            "country_code": row[8],
            "admin1_code": row[10],
            "population": int(row[14] or 0),
            "timezone": row[17],
        }

    return cities


def load_alternate_names(path, target_ids):
    """
    流式扫描多语言文件。

    只提取目标地理 ID 对应的中英文名称，
    不将整个文件加载到内存。
    """
    names = defaultdict(dict)
    priorities = {}
    matched_rows = 0

    languages = {
        "zh",
        "zh-CN",
        "zh-Hans",
        "zh-Hant",
        "zh-TW",
        "en",
    }

    for index, row in enumerate(read_rows(path), 1):
        if index % 1_000_000 == 0:
            print(f"  已扫描 {index:,} 行", flush=True)

        if len(row) < 8:
            continue

        geoname_id = row[1]
        language = row[2]
        name = row[3]

        if geoname_id not in target_ids:
            continue

        if language not in languages or not name:
            continue

        is_preferred = row[4] == "1"
        is_short = row[5] == "1"
        is_colloquial = row[6] == "1"
        is_historic = row[7] == "1"

        if is_historic or is_colloquial:
            continue

        priority = (
            int(is_preferred),
            int(not is_short),
        )

        key = (geoname_id, language)

        if key not in priorities or priority > priorities[key]:
            names[geoname_id][language] = name
            priorities[key] = priority

        matched_rows += 1

    print(f"  匹配有效名称记录：{matched_rows:,}")

    return names


def chinese_name(region, names):
    translations = names.get(region["geoname_id"], {})

    for language in (
        "zh-Hans",
        "zh-CN",
        "zh",
        "zh-Hant",
        "zh-TW",
    ):
        if translations.get(language):
            return translations[language]

    return None


def display_name(region, names):
    return chinese_name(region, names) or region["name"]


def print_section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def analyze_relationships(countries, provinces, cities):
    print_section("行政区划关联关系检查")

    missing_country = []
    missing_province = []
    orphan_provinces = []

    for province in provinces.values():
        if province["country_code"] not in countries:
            orphan_provinces.append(province)

    for city in cities.values():
        country_code = city["country_code"]

        province_code = (
            f"{country_code}.{city['admin1_code']}"
        )

        if country_code not in countries:
            missing_country.append(city)

        if province_code not in provinces:
            missing_province.append(city)

    print(f"无法关联国家的省级区域：{len(orphan_provinces):,}")
    print(f"无法关联国家的城市：{len(missing_country):,}")
    print(f"无法关联省级区域的城市：{len(missing_province):,}")

    if missing_province:
        print("\n无法关联省级区域的城市示例：")

        for city in missing_province[:15]:
            print(
                f"  {city['name']} | "
                f"{city['country_code']} | "
                f"{city['admin1_code']}"
            )


def analyze_coordinates(cities):
    print_section("城市坐标与时区检查")

    invalid_coordinates = []
    missing_timezone = []
    timezone_counts = Counter()

    for city in cities.values():
        try:
            latitude = float(city["latitude"])
            longitude = float(city["longitude"])

            if not (
                -90 <= latitude <= 90
                and -180 <= longitude <= 180
            ):
                invalid_coordinates.append(city)

        except ValueError:
            invalid_coordinates.append(city)

        if not city["timezone"]:
            missing_timezone.append(city)
        else:
            timezone_counts[city["timezone"]] += 1

    print(f"无效坐标：{len(invalid_coordinates):,}")
    print(f"缺失时区：{len(missing_timezone):,}")
    print(f"不同的时区数量：{len(timezone_counts):,}")

    # Windows 可能未安装 IANA 时区数据库。
    try:
        ZoneInfo("Asia/Shanghai")
    except ZoneInfoNotFoundError:
        print("本机缺少 IANA 时区数据，跳过时区有效性验证。")
        return

    invalid_timezones = []

    for timezone in timezone_counts:
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            invalid_timezones.append(timezone)

    print(f"无法识别的时区：{len(invalid_timezones):,}")

    for timezone in invalid_timezones:
        print(f"  {timezone}")


def analyze_languages(countries, provinces, cities, names):
    print_section("中文名称覆盖率")

    groups = (
        ("国家及地区", countries),
        ("省级行政区", provinces),
        ("城市", cities),
    )

    for label, records in groups:
        total = len(records)

        matched = sum(
            chinese_name(region, names) is not None
            for region in records.values()
        )

        rate = matched / total * 100 if total else 0

        print(
            f"{label}："
            f"{matched:,}/{total:,} "
            f"({rate:.2f}%)"
        )


def analyze_global(countries, provinces, cities, names):
    print_section("全球地理数据统计")

    print(f"国家及地区：{len(countries):,}")
    print(f"省级行政区：{len(provinces):,}")
    print(f"城市及人口聚居地：{len(cities):,}")

    city_counts = Counter(
        city["country_code"]
        for city in cities.values()
    )

    province_counts = Counter(
        province["country_code"]
        for province in provinces.values()
    )

    print(f"具有城市记录的国家及地区：{len(city_counts):,}")

    print("\n城市记录数量前20的国家及地区：")

    for code, count in city_counts.most_common(20):
        country = countries.get(code)

        name = (
            display_name(country, names)
            if country else code
        )

        print(
            f"  {name:<20} "
            f"省级区域：{province_counts[code]:>4} "
            f"城市记录：{count:>6,}"
        )

    print("\n城市地理要素类型统计：")

    feature_counts = Counter(
        city["feature_code"]
        for city in cities.values()
    )

    for code, count in feature_counts.most_common():
        print(f"  {code:<10} {count:>8,}")


def analyze_china(provinces, cities, names):
    print_section("中国大陆地理数据专项分析（CN）")

    china_provinces = [
        province
        for province in provinces.values()
        if province["country_code"] == "CN"
    ]

    china_cities = [
        city
        for city in cities.values()
        if city["country_code"] == "CN"
    ]

    print(f"省级区域记录：{len(china_provinces):,}")
    print(f"城市及人口聚居地记录：{len(china_cities):,}")

    chinese_count = sum(
        chinese_name(city, names) is not None
        for city in china_cities
    )

    print(f"具有中文名称的城市记录：{chinese_count:,}")

    province_city_counts = Counter(
        f"CN.{city['admin1_code']}"
        for city in china_cities
    )

    print("\n各省级区域下的城市记录数量：")

    for province in china_provinces:
        name = display_name(province, names)
        count = province_city_counts[province["code"]]

        print(
            f"  {name:<16} "
            f"{province['code']:<10} "
            f"{count:>5,}"
        )

    print("\n重点城市数据检查：")

    targets = (
        "北京",
        "上海",
        "天津",
        "重庆",
        "深圳",
        "广州",
        "武汉",
        "长沙",
        "宜昌",
        "张家界",
        "成都",
        "杭州",
        "南京",
        "西安",
        "哈尔滨",
    )

    for target in targets:
        matches = [
            city for city in china_cities
            if chinese_name(city, names) in (
                target,
                target + "市",
            )
        ]

        if not matches:
            print(f"\n  {target}：未找到精确中文名称")
            continue

        for city in matches:
            province_code = (
                f"CN.{city['admin1_code']}"
            )

            province = provinces.get(province_code)

            province_name = (
                display_name(province, names)
                if province else "未知"
            )

            print(f"\n  {target}")
            print(f"    ID：{city['geoname_id']}")
            print(f"    原始名称：{city['name']}")
            print(f"    所属省级区域：{province_name}")
            print(f"    地理类型：{city['feature_code']}")
            print(f"    人口：{city['population']:,}")
            print(f"    纬度：{city['latitude']}")
            print(f"    经度：{city['longitude']}")
            print(f"    时区：{city['timezone']}")


def main():
    parser = argparse.ArgumentParser(
        description="GeoNames 全球地理数据质量分析"
    )

    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
    )

    args = parser.parse_args()
    data_dir = args.data_dir
    start_time = time.perf_counter()

    print_section("HealthPilot AI 全球地理数据分析")

    print(f"数据目录：{data_dir}")

    for filename in REQUIRED_FILES:
        path = data_dir / filename

        if not path.is_file():
            raise FileNotFoundError(f"缺少文件：{path}")

        size_mb = path.stat().st_size / 1024 / 1024

        print(f"  {filename:<28} {size_mb:>10.2f} MB")

    print("\n[1/4] 读取国家数据...")
    countries = load_countries(
        data_dir / "countryInfo.txt"
    )

    print("[2/4] 读取省级行政区数据...")
    provinces = load_provinces(
        data_dir / "admin1CodesASCII.txt"
    )

    print("[3/4] 读取城市数据...")
    cities = load_cities(
        data_dir / "cities15000.txt"
    )

    target_ids = {
        region["geoname_id"]
        for records in (countries, provinces, cities)
        for region in records.values()
        if region["geoname_id"]
    }

    print(f"需要匹配的地理 ID：{len(target_ids):,}")

    print("[4/4] 扫描多语言名称文件...")

    names = load_alternate_names(
        data_dir / "alternateNamesV2.txt",
        target_ids,
    )

    analyze_global(
        countries, provinces, cities, names
    )

    analyze_relationships(
        countries, provinces, cities
    )

    analyze_coordinates(cities)

    analyze_languages(
        countries, provinces, cities, names
    )

    analyze_china(
        provinces, cities, names
    )

    elapsed = time.perf_counter() - start_time

    print_section("分析完成")

    print(f"总耗时：{elapsed:.2f} 秒")
    print("未修改任何原始文件。")
    print("未连接或修改数据库。")


if __name__ == "__main__":
    main()