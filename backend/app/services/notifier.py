"""企业微信 / 钉钉 / 飞书群机器人 Webhook 实时告警推送服务。

用于在触发「🚨 紧急安全红线」或「L2 红灯管理员待审批」时向值班群秒推告警；
未配置 ALERT_WEBHOOK_URL 时自动静默跳过，绝不阻塞主业务链路。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


def build_webhook_payload(url: str, *, title: str, content: str) -> dict[str, Any]:
    """根据 Webhook URL 自动识别企业微信 / 钉钉 / 飞书格式并构造标准消息体。"""
    lower = url.lower()
    if "qyapi.weixin.qq.com" in lower:
        return {
            "msgtype": "markdown",
            "markdown": {"content": f"### {title}\n{content}"},
        }
    if "oapi.dingtalk.com" in lower:
        return {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": f"### {title}\n{content}"},
        }
    if "open.feishu.cn" in lower or "larksuite.com" in lower:
        return {
            "msg_type": "text",
            "content": {"text": f"【{title}】\n{content}"},
        }
    return {"title": title, "content": content}


class WebhookNotifier:
    """面向园区消控与物业审批群的非阻塞告警推送器。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return bool(self.settings.alert_webhook_url.strip())

    def send_alert(self, *, title: str, content: str) -> bool:
        url = self.settings.alert_webhook_url.strip()
        if not url:
            return False
        payload = build_webhook_payload(url, title=title, content=content)
        try:
            resp = httpx.post(url, json=payload, timeout=5.0)
            if resp.status_code < 300:
                return True
            logger.warning("Webhook 告警推送返回非 2xx (%s): %s", resp.status_code, resp.text[:160])
            return False
        except Exception as exc:
            logger.warning("Webhook 告警推送失败（不影响主业务）: %s", exc)
            return False
