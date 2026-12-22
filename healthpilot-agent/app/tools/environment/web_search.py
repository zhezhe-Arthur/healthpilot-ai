from datetime import datetime, timezone

from pydantic import ValidationError

from app.config import settings

from app.infrastructure.tavily_client import (
    TavilyClient,
    TavilyConfigurationError,
    TavilyResponseError,
)

from app.schemas.environment import (
    SourceInfo,
    WebSearchResult,
    WebSearchResponse,
)


class WebSearchTool:
    """互联网信息搜索工具。"""

    # 1. 健康信息可信来源白名单
    HEALTH_DOMAINS = (
        "who.int",
        "cdc.gov",
        "nih.gov",
        "nhs.uk",
        "nhc.gov.cn",
        "chinacdc.cn",
    )

    # 搜索参数边界
    MAX_QUERY_LENGTH = 400

    MAX_CONTENT_LENGTH = 6000

    MAX_RESULTS_LIMIT = 10

    # 2. 初始化
    def __init__(
        self,
        client: TavilyClient,
        config=None,
    ) -> None:

        config = settings if config is None else config

        self._client = client

        self._default_max_results = (
            config.tavily_max_results
        )

        if (
            type(self._default_max_results) is not int
            or not 1 <= self._default_max_results
            <= self.MAX_RESULTS_LIMIT
        ):
            raise TavilyConfigurationError(
                "Tavily 最大搜索结果数量不合法"
            )

    # 3. 执行互联网搜索
    def search(
        self,
        query: str,
        *,
        authoritative_only: bool = True,
        max_results: int | None = None,
    ) -> WebSearchResponse:

        query = self._validate_query(query)

        if type(authoritative_only) is not bool:
            raise ValueError(
                "搜索模式参数不合法"
            )

        limit = (
            self._default_max_results
            if max_results is None
            else max_results
        )

        if (
            type(limit) is not int
            or not 1 <= limit <= self.MAX_RESULTS_LIMIT
        ):
            raise ValueError(
                "搜索结果数量必须在1至10之间"
            )

        # 4. 构建搜索请求
        payload = {
            "query": query,

            "topic": "general",

            "search_depth": "basic",

            "max_results": limit,

            "auto_parameters": False,

            "include_answer": False,

            "include_raw_content": False,

            "include_images": False,
        }

        # 健康信息限制搜索来源
        if authoritative_only:

            payload["include_domains"] = list(
                self.HEALTH_DOMAINS
            )

            payload["include_domains_mode"] = (
                "restrict"
            )

        # 5. 执行搜索
        response = self._client.search(payload)

        fetched_at = datetime.now(timezone.utc)

        # 6. 解析搜索结果
        results = self._parse_results(
            response,
            limit,
            authoritative_only,
        )

        # 7. 构建统一响应对象
        return WebSearchResponse(

            results=results,

            source=SourceInfo(
                provider="tavily",
                fetched_at=fetched_at,
                attributions=["Tavily"],
                licenses=[],
            ),
        )

    # 8. 校验搜索词
    @classmethod
    def _validate_query(
        cls,
        query: object,
    ) -> str:

        if not isinstance(query, str):
            raise ValueError(
                "搜索关键词必须为字符串"
            )

        query = query.strip()

        if not query:
            raise ValueError(
                "搜索关键词不能为空"
            )

        if len(query) > cls.MAX_QUERY_LENGTH:
            raise ValueError(
                "搜索关键词长度超过限制"
            )

        return query

    # 9. 解析搜索结果列表
    @classmethod
    def _parse_results(
        cls,
        response: dict,
        limit: int,
        authoritative_only: bool,
    ) -> list[WebSearchResult]:

        raw_results = response.get("results")

        if not isinstance(raw_results, list):

            raise TavilyResponseError(
                "Tavily 搜索结果格式不合法"
            )

        results: list[WebSearchResult] = []

        seen_urls: set[str] = set()

        for raw in raw_results:

            if not isinstance(raw, dict):
                raise TavilyResponseError(
                    "Tavily 搜索结果项不合法"
                )

            result = cls._parse_result(raw)

            # 二次验证健康信息来源
            if authoritative_only:

                if not cls._is_health_domain(
                    result.url.host or ""
                ):
                    continue

            # URL 去重
            url = str(result.url)

            if url in seen_urls:
                continue

            seen_urls.add(url)

            results.append(result)

            if len(results) >= limit:
                break

        return results

    # 10. 解析单条搜索结果
    @classmethod
    def _parse_result(
        cls,
        raw: dict,
    ) -> WebSearchResult:

        title = raw.get("title")
        url = raw.get("url")
        content = raw.get("content")
        score = raw.get("score")

        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(url, str)
            or not isinstance(content, str)
            or not content.strip()
        ):
            raise TavilyResponseError(
                "Tavily 搜索结果缺少必要字段"
            )

        if (
            score is not None
            and type(score) not in (int, float)
        ):
            raise TavilyResponseError(
                "Tavily 相关性评分格式不合法"
            )

        try:
            result = WebSearchResult(
                title=title.strip(),
                url=url,
                content=content.strip()[
                    :cls.MAX_CONTENT_LENGTH
                ],
                score=score,
            )

        except ValidationError:
            raise TavilyResponseError(
                "Tavily 搜索结果校验失败"
            ) from None

        # 不允许结果 URL 包含身份凭证
        if (
            result.url.username is not None
            or result.url.password is not None
        ):
            raise TavilyResponseError(
                "Tavily 搜索结果URL不合法"
            )

        return result

    # 11. 校验健康信息来源域名
    @classmethod
    def _is_health_domain(
        cls,
        host: str,
    ) -> bool:

        host = host.lower().rstrip(".")

        return any(
            host == domain
            or host.endswith("." + domain)
            for domain in cls.HEALTH_DOMAINS
        )