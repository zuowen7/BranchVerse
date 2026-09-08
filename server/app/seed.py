from __future__ import annotations

from .repository import Repository
from .schemas import NodeCreate, StoryCreate
from .services.auth import now_iso
from .services.stories import StoryService


def seed_demo(repository: Repository) -> None:
    """Populate an empty database once, as one transaction after migrations."""
    service = StoryService(repository)
    with repository.db.transaction() as conn:
        if repository.stories.has_stories(conn):
            return
        timestamp = now_iso()
        if repository.accounts.get_user(conn, "branchverse-demo") is None:
            repository.accounts.insert_user(conn, {
                "id": "branchverse-demo", "handle": "branchverse",
                "display_name": "BranchVerse Demo", "bio": "Built-in demo creator",
                "created_at": timestamp, "updated_at": timestamp,
            })

        for story in [
            StoryCreate(
                id="last-train",
                title="最后一班列车",
                subtitle="离开、留下与错过",
                description="暴雨中的末班车站，每个选择都可能长出另一条路线。",
                tags=["都市", "互动剧情", "多结局"],
            ),
            StoryCreate(
                id="lunar-echo",
                title="月面回声",
                subtitle="来自月背的失真求救信号",
                description="月面基地收到一个理论上不可能存在的求救信号。",
                tags=["科幻", "悬疑", "互动剧情"],
            ),
        ]:
            service.insert_story(conn, story, "branchverse-demo")

        for story_id, node in [
            ("last-train", NodeCreate(id="station", title="雨夜站台", choice_label="故事开始", body="广播第三次提醒末班车即将发车。她站在安全线外，只说了一句：你还是来了。", kind="canon")),
            ("last-train", NodeCreate(id="board-train", parent_id="station", title="她登上列车", choice_label="让她走", body="车门合拢。你第一次意识到，有些告别不会给第二次机会。", kind="canon", ending=True)),
            ("last-train", NodeCreate(id="ask-stay", parent_id="station", title="你叫住了她", choice_label="告诉她：别走", body="她停在车门前：给我一个留下来的理由。", kind="community")),
            ("lunar-echo", NodeCreate(id="lunar-signal", title="凌晨 03:17 的信号", choice_label="开始接收", body="月面基地失联六小时后，备用天线突然发出一段二十年前协议编码的语音：不要回答我们。", kind="canon")),
            ("lunar-echo", NodeCreate(id="decode-packet", parent_id="lunar-signal", title="继续解码", choice_label="把原始包导入解码器", body="所有数据包都带着明天凌晨 03:17 的时间戳。最后一段是一张基地舱内照片，值班席上坐着一个和你一模一样的人。", kind="canon", ending=True)),
            ("lunar-echo", NodeCreate(id="reply-signal", parent_id="lunar-signal", title="违背警告", choice_label="向信号回复：你们是谁？", body="频道安静了七秒。随后所有离线终端同时弹出一行文字：现在我们知道你是谁了。", kind="community")),
        ]:
            service.insert_node(conn, story_id, node, "branchverse-demo")
