from __future__ import annotations

import html
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from .config import Settings
from .models import Notice

FILTER_BAR = """
<div id="notice-filter" style="margin:12px 0;padding:8px 10px;border:1px solid #ccc;background:#f7f7f7;font-size:14px">
  <label>单位 <input id="filter-org" type="search" placeholder="模糊匹配，如 沙角" style="width:220px;padding:4px 6px"></label>
  &nbsp;
  <label>项目名称 <input id="filter-title" type="search" placeholder="模糊匹配，如 阀门" style="width:280px;padding:4px 6px"></label>
  <button type="button" id="filter-clear" style="margin-left:8px;padding:4px 10px">清除</button>
  <span id="filter-count" style="margin-left:12px;color:#555"></span>
</div>
"""

FILTER_SCRIPT = """
<script>
(function () {
  var orgInput = document.getElementById("filter-org");
  var titleInput = document.getElementById("filter-title");
  var clearBtn = document.getElementById("filter-clear");
  var countEl = document.getElementById("filter-count");
  var table = document.getElementById("notice-table");
  if (!orgInput || !titleInput || !table || !table.tBodies.length) return;
  var rows = table.tBodies[0].rows;
  function norm(s) { return (s || "").replace(/\\s+/g, "").toLowerCase(); }
  function apply() {
    var orgQ = norm(orgInput.value);
    var titleQ = norm(titleInput.value);
    var shown = 0;
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      if (!row.cells || row.cells.length < 3) continue;
      var org = norm(row.cells[1].textContent);
      var title = norm(row.cells[2].textContent);
      var ok = (!orgQ || org.indexOf(orgQ) >= 0) && (!titleQ || title.indexOf(titleQ) >= 0);
      row.style.display = ok ? "" : "none";
      if (ok) shown++;
    }
    if (countEl) {
      countEl.textContent = (orgQ || titleQ) ? ("显示 " + shown + " / " + rows.length + " 条") : "";
    }
  }
  ["input", "change", "search"].forEach(function (evt) {
    orgInput.addEventListener(evt, apply);
    titleInput.addEventListener(evt, apply);
  });
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      orgInput.value = "";
      titleInput.value = "";
      apply();
      orgInput.focus();
    });
  }
})();
</script>
"""


def _fmt(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "-"


def _has_reason(notices: list[Notice]) -> bool:
    return any(notice.extra.get("qualification") or notice.extra.get("reason") for notice in notices)


def _rows(notices: list[Notice], show_reason: bool) -> str:
    parts: list[str] = []
    for notice in notices:
        org = html.escape(notice.org or "-")
        title = html.escape(notice.title or "-")
        number = html.escape(notice.number or "-")
        category = html.escape(notice.category or "-")
        url = html.escape(notice.url)
        login = html.escape(notice.login_url or notice.url)
        reason_cells = ""
        if show_reason:
            qualification = html.escape(str(notice.extra.get("qualification") or "-"))
            reason = html.escape(str(notice.extra.get("reason") or "-"))
            reason_cells = f"<td>{qualification}</td><td>{reason}</td>"
        parts.append(
            "<tr>"
            f"<td>{html.escape(notice.kind_label)}</td>"
            f"<td><b>{org}</b></td>"
            f"<td><b>{title}</b></td>"
            f"<td>{number}</td>"
            f"<td>{category}</td>"
            f"<td>{_fmt(notice.published_at)}</td>"
            f"<td>{_fmt(notice.deadline)}</td>"
            f"<td><a href=\"{url}\" target=\"_blank\" rel=\"noopener\">打开详情</a>"
            f" · <a href=\"{login}\" target=\"_blank\" rel=\"noopener\">登录后台</a></td>"
            f"{reason_cells}"
            "</tr>"
        )
    return "\n".join(parts)


def build_email(settings: Settings, notices: list[Notice], now: datetime) -> tuple[str, str]:
    date_label = now.strftime("%Y-%m-%d")
    semantic = settings.match_mode == "semantic"
    if notices:
        subject = f"粤电商务网提醒 {date_label}：{len(notices)} 条{'推荐' if semantic else '匹配'}公告"
        if semantic:
            intro = (
                f"按资质说明，从近 {settings.lookback_days} 天的招标公告和询价公告中推荐 {len(notices)} 条。"
                "有正文时看标题和正文，没有正文时按标题判断。维护、保养、检修一并推荐。本期不含附件。"
            )
        else:
            intro = f"共 {len(notices)} 条近 {settings.lookback_days} 天招标/询价公告命中关注条件。本期不含附件。"
    else:
        subject = f"粤电商务网提醒 {date_label}：无{'推荐' if semantic else '匹配'}公告"
        intro = (
            "本次窗口内没有判断为资质可承接的公告。"
            if semantic
            else "本次窗口内没有命中关注单位或项目名称的新公告。"
        )

    org_text = "、".join(settings.org_keywords) or "不限"
    exclude_text = "、".join(settings.exclude_title_keywords) or "无"
    kind_text = "、".join(settings.notice_kinds) or "不限"
    category_text = "、".join(settings.category_keywords) or "不限"
    show_reason = _has_reason(notices)
    colspan = 10 if show_reason else 8
    table = _rows(notices, show_reason) if notices else f"<tr><td colspan='{colspan}'>无</td></tr>"
    if semantic:
        focus = f"判断方式：按 {html.escape(settings.profile_path.name)} 理解标题和正文<br>"
    else:
        title_text = "、".join(settings.title_keywords) or "不限"
        focus = f"项目名称：{html.escape(title_text)}<br>"
    reason_heads = "<th>对应资质</th><th>推荐理由</th>" if show_reason else ""

    body = f"""
    <p>{html.escape(intro)}</p>
    <p>
      近几天：{settings.lookback_days} 天<br>
      关注单位：{html.escape(org_text)}<br>
      {focus}
      排除项目名称：{html.escape(exclude_text)}<br>
      公告类型：{html.escape(kind_text)}<br>
      项目类型：{html.escape(category_text)}
    </p>
    <table id="notice-table" border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-size:14px">
      <thead>
        <tr>
          <th>类型</th>
          <th>单位</th>
          <th>项目名称</th>
          <th>单号</th>
          <th>项目类型</th>
          <th>发布时间</th>
          <th>截止时间</th>
          <th>链接</th>
          {reason_heads}
        </tr>
      </thead>
      <tbody>
        {table}
      </tbody>
    </table>
    """
    return subject, body


def send_mail(settings: Settings, subject: str, html_body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = ", ".join(settings.mail_to)
    message.set_content("请使用支持 HTML 的邮箱查看。")
    message.add_alternative(html_body, subtype="html")

    try:
        if settings.mail_use_ssl:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=context) as smtp:
                smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(message)
            return

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except smtplib.SMTPException as exc:
        raise SystemExit(
            "QQ 邮箱 SMTP 登录失败。请把 .env 里的 SMTP_PASSWORD 改成授权码，"
            "不是 QQ 密码。路径：QQ 邮箱 -> 设置 -> 账户 -> POP3/SMTP 服务 -> 生成授权码。"
            f" 原始错误：{exc}"
        ) from exc


def write_preview(path, subject: str, html_body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = html_body
    marker = '<table id="notice-table"'
    if marker in body:
        body = body.replace(marker, FILTER_BAR + marker, 1)
    else:
        body = body.replace("<table ", FILTER_BAR + '<table id="notice-table" ', 1)
    path.write_text(
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(subject)}</title>"
        "<style>"
        "body{color:#222;background:#fff}"
        "table{background:#fff;color:#222}"
        "#notice-filter{white-space:nowrap}"
        "#filter-count{display:inline-block;margin-left:12px;color:#555;white-space:nowrap}"
        "</style>"
        "</head><body>"
        f"<p><b>主题：</b>{html.escape(subject)}</p>{body}"
        f"{FILTER_SCRIPT}</body></html>",
        encoding="utf-8",
    )


def format_email_preview(subject: str, notices: list[Notice]) -> str:
    lines = [f"主题：{subject}", "-" * 60]
    if not notices:
        lines.append("（无匹配招标公告）")
        return "\n".join(lines)
    for notice in notices:
        qualification = notice.extra.get("qualification") or ""
        reason = notice.extra.get("reason") or ""
        extra = ""
        if qualification or reason:
            extra = f"  资质：{qualification}\n  理由：{reason}\n"
        lines.append(
            f"[{notice.kind_label}] {notice.org}\n"
            f"  项目：{notice.title}\n"
            f"{extra}"
            f"  单号：{notice.number}  类型：{notice.category or '-'}\n"
            f"  发布：{_fmt(notice.published_at)}  截止：{_fmt(notice.deadline)}\n"
            f"  打开详情：{notice.url}\n"
            f"  登录后台：{notice.login_url or notice.url}"
        )
    return "\n".join(lines)


def format_console(notices: list[Notice]) -> str:
    if not notices:
        return "无匹配公告。"
    lines = []
    for notice in notices:
        lines.append(
            f"[{notice.kind_label}] {notice.org} | {notice.title} | "
            f"{notice.number} | 发布 {_fmt(notice.published_at)} | 截止 {_fmt(notice.deadline)}"
        )
    return "\n".join(lines)
