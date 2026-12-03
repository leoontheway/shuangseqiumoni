#!/usr/bin/env python3
"""
双色球开奖数据自动更新脚本 (v2.1 - 适配海外服务器环境，支持最近 100 期样本库)
仅使用 Python 标准库，内置四重数据源自动切换与占位数据自动替换。
"""

import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lottery_data.json")
MAX_RECORDS = 100

COMMON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def fetch_from_500_chart(limit=100):
    """数据源 1：500彩票网历史开奖数据表（海外访问稳定）"""
    url = f"https://datachart.500.com/ssq/history/newinc/history.php?limit={limit}"
    headers = {**COMMON_HEADERS, "Referer": "https://datachart.500.com/ssq/history/history.shtml"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_bytes = resp.read()
        try:
            html = raw_bytes.decode("gb18030")
        except UnicodeDecodeError:
            html = raw_bytes.decode("utf-8", errors="ignore")

    tbody_match = re.search(r"<tbody[^>]*id=['\"]tdata['\"][^>]*>(.*?)</tbody>", html, re.S | re.I)
    scope = tbody_match.group(1) if tbody_match else html
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", scope, re.S | re.I)

    results = []
    for row in rows:
        cols = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)
        clean_cols = [re.sub(r"<[^>]+>|&nbsp;", "", c).strip() for c in cols]
        if len(clean_cols) >= 16:
            issue = clean_cols[0]
            if len(issue) == 5 and issue.isdigit():
                issue = "20" + issue
            reds = [x.zfill(2) for x in clean_cols[1:7]]
            blue = clean_cols[7].zfill(2)
            date_str = clean_cols[15]
            if validate_record(issue, date_str, reds, blue):
                results.append({
                    "issue": issue,
                    "date": date_str,
                    "red": sorted(reds),
                    "blue": blue,
                })
    return results


def fetch_from_500_xml(limit=100):
    """数据源 2：500彩票网静态开奖 XML 接口（CDN 加速，极少受限）"""
    url = "https://kaijiang.500.com/static/info/kaijiang/xml/ssq/list.xml"
    req = urllib.request.Request(url, headers=COMMON_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")

    root = ET.fromstring(raw)
    results = []
    for row in root.findall(".//row")[:limit]:
        issue = row.attrib.get("expect", "").strip()
        if len(issue) == 5 and issue.isdigit():
            issue = "20" + issue
        opencode = row.attrib.get("opencode", "").strip()
        opentime = row.attrib.get("opentime", "").strip().split(" ")[0]
        if "|" in opencode:
            red_part, blue_part = opencode.split("|", 1)
            reds = [x.strip().zfill(2) for x in red_part.split(",") if x.strip()]
            blue = blue_part.strip().zfill(2)
            if validate_record(issue, opentime, reds, blue):
                results.append({
                    "issue": issue,
                    "date": opentime,
                    "red": sorted(reds),
                    "blue": blue,
                })
    return results


def fetch_from_zhcw(limit=100):
    """数据源 3：中彩网历史数据 JSON 接口"""
    url = (
        f"https://jc.zhcw.com/port/client_json.php?transactionType=10001001"
        f"&lotteryId=1&issueCount={limit}&startIssue=&endIssue=&startDate=&endDate="
        f"&type=0&pageNum=1&pageSize={limit}"
    )
    headers = {**COMMON_HEADERS, "Referer": "https://www.zhcw.com/"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8", errors="ignore"))

    results = []
    for item in payload.get("data", []):
        issue = str(item.get("issue", "")).strip()
        date_str = str(item.get("openTime", "")).strip().split(" ")[0]
        reds = [x.strip().zfill(2) for x in str(item.get("frontWinningNum", "")).split(" ") if x.strip()]
        blue = str(item.get("backWinningNum", "")).strip().zfill(2)
        if validate_record(issue, date_str, reds, blue):
            results.append({
                "issue": issue,
                "date": date_str,
                "red": sorted(reds),
                "blue": blue,
            })
    return results


def fetch_from_cwl(limit=100):
    """数据源 4：中福彩官方接口（备用）"""
    url = (
        f"https://www.cwl.gov.cn/cwl_admin/front/cwlkj/search/kjxx/findDrawNotice"
        f"?name=ssq&issueCount={limit}&issueStart=&issueEnd=&dayStart=&dayEnd="
    )
    headers = {**COMMON_HEADERS, "Referer": "https://www.cwl.gov.cn/ygkj/wqkjgg/ssq/"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8", errors="ignore"))

    results = []
    for item in payload.get("result", []):
        issue = str(item.get("code", "")).strip()
        date_str = str(item.get("date", "")).split("(")[0].strip()
        reds = [x.strip().zfill(2) for x in str(item.get("red", "")).split(",") if x.strip()]
        blue = str(item.get("blue", "")).strip().zfill(2)
        if validate_record(issue, date_str, reds, blue):
            results.append({
                "issue": issue,
                "date": date_str,
                "red": sorted(reds),
                "blue": blue,
            })
    return results


def validate_record(issue, date_str, reds, blue):
    if not (issue.isdigit() and len(issue) >= 7):
        return False
    if len(reds) != 6 or len(set(reds)) != 6:
        return False
    for r in reds:
        if not (r.isdigit() and 1 <= int(r) <= 33):
            return False
    if not (blue.isdigit() and 1 <= int(blue) <= 16):
        return False
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return False
    return True


def load_existing():
    if not os.path.exists(DATA_FILE):
        return []
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        print(f"[警告] 读取现有数据失败: {e}")
        return []


def main():
    existing = load_existing()
    fetch_limit = MAX_RECORDS if len(existing) < MAX_RECORDS else 20
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 检查双色球开奖数据（拉取窗口: {fetch_limit} 期）...")

    sources = [
        ("500数据历史表", fetch_from_500_chart),
        ("500静态XML源", fetch_from_500_xml),
        ("中彩网JSON源", fetch_from_zhcw),
        ("中福彩官方源", fetch_from_cwl),
    ]

    fetched = []
    for name, fetcher in sources:
        try:
            fetched = fetcher(limit=fetch_limit)
            if fetched:
                print(f"[成功] 从 {name} 获取到 {len(fetched)} 条有效记录。")
                break
            else:
                print(f"[跳过] {name} 未解析到有效记录。")
        except Exception as e:
            print(f"[跳过] {name} 请求异常: {e}")

    if not fetched:
        print("[结束] 所有数据源均未获取到有效数据，保持原文件不变。")
        return

    # 若本地仍是初始的 10 条演示数据，则直接用真实拉取的 100 期数据完整覆盖
    if len(existing) <= 15 and len(fetched) >= 30:
        existing_map = {}
        print("[初始化] 检测到初始演示数据，正在用真实历史数据完整替换...")
    else:
        existing_map = {item["issue"]: item for item in existing}

    added_count = 0
    for item in fetched:
        if item["issue"] not in existing_map:
            added_count += 1
            if added_count <= 5:
                print(f"  + 新增第 {item['issue']} 期 ({item['date']}): 红球 {','.join(item['red'])} | 蓝球 {item['blue']}")
        existing_map[item["issue"]] = item

    merged = sorted(existing_map.values(), key=lambda x: x["issue"], reverse=True)[:MAX_RECORDS]

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    print(f"[完成] 成功更新数据，当前库容 {len(merged)} 期（最新期号: {merged[0]['issue']}）。")


if __name__ == "__main__":
    main()
