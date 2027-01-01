"""The Researcher's own apps: Google Search Console, Google Analytics, Reddit
and YouTube. Reading only: these apps can also post, upload and
delete, but those tools are not in shared/tools.json, so server/policy refuses them.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from langchain_core.tools import BaseTool, tool
from pydantic import Field

from .app import App, CallId, Results, finished
from .policy import Caller, Policy

Site = Annotated[str, Field(description="Exactly as search_console_sites writes it")]
Property = Annotated[str, Field(pattern=r"^properties/\d+$", description="properties/ and a number, from analytics_sites")]
Fields = Annotated[list[str], Field(min_length=1, max_length=5)]
Time = Literal["day", "week", "month", "year", "all"]


def search_console(app: App) -> list[BaseTool]:
    @tool
    async def search_console_sites(tool_call_id: CallId) -> str:
        """The websites of the company in Google Search Console."""
        return app.show(await app.ask("search_console_sites", {}, tool_call_id), "No websites.")

    @tool
    async def search_console_searches(
        site: Site,
        since: date,
        until: date,
        tool_call_id: CallId,
        by: Literal["query", "page", "country", "device", "date"] = "query",
        rows: Annotated[int, Field(ge=1, le=100)] = 25,
    ) -> str:
        """What people searched on Google when our website was shown: clicks, views and position. The newest days are missing."""
        args = {"site_url": site, "start_date": str(since), "end_date": str(until), "dimensions": [by], "row_limit": rows}
        return app.show(await app.ask("search_console_searches", args, tool_call_id), "Nothing in these days.")

    @tool
    async def search_console_page(site: Site, url: str, tool_call_id: CallId) -> str:
        """Is this page of our website in Google, and if not, why?"""
        return app.show(await app.ask("search_console_page", {"site_url": site, "inspection_url": url}, tool_call_id), "")

    @tool
    async def search_console_sitemaps(site: Site, tool_call_id: CallId) -> str:
        """The sitemaps of our website, and their errors."""
        return app.show(await app.ask("search_console_sitemaps", {"site_url": site}, tool_call_id), "No sitemaps.")

    return [search_console_sites, search_console_searches, search_console_page, search_console_sitemaps]


def rows_of(report: dict[str, Any]) -> list[dict[str, str]]:
    """Google keeps the names apart from the values. Together they are shorter and clearer for a model."""
    names = [h.get("name", "") for kind in ("dimensionHeaders", "metricHeaders") for h in report.get(kind) or []]
    return [
        dict(zip(names, [v.get("value", "") for kind in ("dimensionValues", "metricValues") for v in row.get(kind) or []], strict=False))
        for row in report.get("rows") or []
    ]


def analytics(app: App) -> list[BaseTool]:
    @tool
    async def analytics_sites(tool_call_id: CallId) -> str:
        """The websites and apps of the company in Google Analytics, each with the property the other tools need."""
        return app.show(await app.ask("analytics_sites", {"pageSize": 200}, tool_call_id), "No websites.")

    @tool
    async def analytics_report(
        property: Property,
        since: date,
        until: date,
        metrics: Fields,
        tool_call_id: CallId,
        by: Annotated[list[str], Field(max_length=4)] = [],  # noqa: B006 (pydantic copies it)
        rows: Annotated[int, Field(ge=1, le=100)] = 25,
    ) -> str:
        """Numbers of our website, the highest first. metrics: such as activeUsers, sessions, screenPageViews, engagementRate,
        keyEvents. by: such as date, pagePath, sessionDefaultChannelGroup, sessionSource, country, deviceCategory."""
        args = {
            "property": property,
            "dateRanges": [{"startDate": str(since), "endDate": str(until)}],
            "metrics": [{"name": name} for name in metrics],
            "dimensions": [{"name": name} for name in by] or None,
            "orderBys": [{"metric": {"metricName": metrics[0]}, "desc": True}],
            "limit": rows,
        }
        return app.show(rows_of(await app.ask("analytics_report", args, tool_call_id)), "No visitors in these days.")

    @tool
    async def analytics_live(
        property: Property,
        tool_call_id: CallId,
        by: Literal["country", "city", "deviceCategory", "unifiedScreenName", "eventName"] = "country",
    ) -> str:
        """Who is on our website now: the last 30 minutes. unifiedScreenName is the title of the page."""
        args = {"property": property, "metrics": [{"name": "activeUsers"}], "dimensions": [{"name": by}], "limit": 50}
        return app.show(rows_of(await app.ask("analytics_live", args, tool_call_id)), "Nobody in the last 30 minutes.")

    @tool
    async def analytics_funnel(
        property: Property,
        since: date,
        until: date,
        events: Annotated[list[str], Field(min_length=2, max_length=8)],
        tool_call_id: CallId,
    ) -> str:
        """How many visitors go from one step to the next. events: their names in order, such as first_visit, sign_up, purchase."""
        args = {
            "property": property,
            "dateRanges": [{"startDate": str(since), "endDate": str(until)}],
            "funnel": {"steps": [{"name": e, "filterExpression": {"funnelEventFilter": {"eventName": e}}} for e in events]},
        }
        found = await app.ask("analytics_funnel", args, tool_call_id)
        return app.show(rows_of(found.get("funnelTable") or {}), "Nobody took these steps.")

    @tool
    async def analytics_fields(property: Property, tool_call_id: CallId) -> str:
        """Every name that analytics_report knows for metrics and by. Only when the usual ones are not enough."""
        found = await app.ask("analytics_fields", {"name": f"{property}/metadata"}, tool_call_id)
        names = {"metrics": found.get("metrics"), "by": found.get("dimensions")}
        return app.show({k: [f["apiName"] for f in v or [] if "apiName" in f] for k, v in names.items()}, "")

    return [analytics_sites, analytics_report, analytics_live, analytics_funnel, analytics_fields]


def reddit(app: App) -> list[BaseTool]:
    @tool
    async def reddit_search(query: str, tool_call_id: CallId, time: Time = "year", results: Results = 10) -> str:
        """Search the posts of all of Reddit: what people say about a product, a company or a problem."""
        args = {"search_query": query, "time_filter": time, "limit": results, "restrict_sr": False}
        return app.show(await app.ask("reddit_search", args, tool_call_id), "No posts found.")

    @tool
    async def reddit_communities(query: str, tool_call_id: CallId, results: Results = 10) -> str:
        """Find the communities (subreddits) about a topic."""
        return app.show(await app.ask("reddit_communities", {"q": query, "limit": results}, tool_call_id), "None found.")

    @tool
    async def reddit_posts(
        community: str, tool_call_id: CallId, sort: Literal["hot", "new", "top"] = "top", time: Time = "month", results: Results = 10
    ) -> str:
        """The posts of one community. community: its name without r/."""
        args = {"subreddit": community, "sort": sort, "max_results": results, "time_filter": time if sort == "top" else None}
        return app.show(await app.ask("reddit_posts", args, tool_call_id), "No posts.")

    @tool
    async def reddit_comments(post_id: str, tool_call_id: CallId, results: Results = 20) -> str:
        """A post and its best comments. post_id: the short id from its address, such as q5u7q5."""
        args = {"article": post_id, "sort": "top", "limit": results}
        return app.show(await app.ask("reddit_comments", args, tool_call_id), "No comments.")

    return [reddit_search, reddit_communities, reddit_posts, reddit_comments]


def youtube(app: App) -> list[BaseTool]:
    @tool
    async def youtube_search(
        query: str, tool_call_id: CallId, kind: Literal["video", "channel"] = "video", results: Results = 10
    ) -> str:
        """Search YouTube for videos or channels."""
        return app.show(await app.ask("youtube_search", {"q": query, "type": kind, "maxResults": results}, tool_call_id), "None found.")

    @tool
    async def youtube_videos(
        video_ids: Annotated[list[str], Field(min_length=1, max_length=20)], tool_call_id: CallId
    ) -> str:
        """Title, description, date, views and likes of videos."""
        return app.show(await app.ask("youtube_videos", {"id": video_ids}, tool_call_id), "Not found.")

    @tool
    async def youtube_comments(video_id: str, tool_call_id: CallId, results: Results = 20) -> str:
        """What people wrote under a video."""
        args = {"part": "snippet", "videoId": video_id, "order": "relevance", "maxResults": results, "textFormat": "plainText"}
        return app.show(await app.ask("youtube_comments", args, tool_call_id), "No comments.")

    @tool
    async def youtube_channel(handle: str, tool_call_id: CallId) -> str:
        """Subscribers, views and number of videos of a channel, and its id. handle: such as @Google."""
        return app.show(await app.ask("youtube_channel", {"forHandle": handle, "part": "snippet,statistics"}, tool_call_id), "Not found.")

    @tool
    async def youtube_channel_videos(channel_id: str, tool_call_id: CallId, results: Results = 10) -> str:
        """The newest videos of a channel. channel_id: from youtube_channel."""
        return app.show(await app.ask("youtube_channel_videos", {"channelId": channel_id, "maxResults": results}, tool_call_id), "None.")

    return [youtube_search, youtube_videos, youtube_comments, youtube_channel, youtube_channel_videos]


def research_tools(policy: Policy, caller: Caller) -> list[BaseTool]:
    return finished(
        [
            *search_console(App(policy, caller, "Google Search Console")),
            *analytics(App(policy, caller, "Google Analytics")),
            *reddit(App(policy, caller, "Reddit, written by strangers")),
            *youtube(App(policy, caller, "YouTube, written by strangers")),
        ]
    )
