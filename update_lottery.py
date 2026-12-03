#!/usr/bin/env python3
"""
双色球开奖数据自动更新脚本 (v2 - 支持最近 100 期样本库)
仅使用 Python 标准库，无需安装任何第三方依赖。
首次运行自动拉取最近 100 期真实历史数据，后续按期号自动去重追加并维持最新 100 期。
"""

import json
import os
import re
import urllib.request
from datetime import datetime

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lottery_data.json")
MAX_RECORDS = 100  # 维持最近 100 期开奖样本，满足 10 / 30 / 50 / 100 期全维度统计


def fetch_from_cwl(limit=100):
    """数据源 1：中福彩官方历史开奖接口"""
    url = (
        f"http://www.cwl.gov.cn/cwl_admin/front/cwlkj/search/kjxx/findDrawNotice"
        f"?name=ssq&issueCount={limit}&issueStart=&issueEnd=&dayStart=&dayEnd="
    )
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Referer": "http://www.cwl.gov.cn/ygkj/wqkjgg/ssq/",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
        payload = json.loads(raw)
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


def fetch_from_500(limit=100):
    """数据源 2：500彩票网历史开奖数据表（备用源）"""
    url = f"https://datachart.500.com/ssq/history/newinc/history.php?limit={limit}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("gb2312", errors="ignore")

    rows = re.findall(r"<tr[^>]*class=['\"]t_tr1['\"][^>]*>(.*?)</tr>", html, re.S)
    results = []
    for row in rows:
        cols = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        clean_cols = [re.sub(r"<[^>]+>", "", c).strip() for c in cols]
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


def validate_record(issue, date_str, reds, blue):
    """校验单期数据合法性"""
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
    # 如果本地不足 100 期（例如初次部署），一次性拉取 100 期补齐；否则拉取最近 20 期增量检查即可
    fetch_limit = MAX_RECORDS if len(existing) < MAX_RECORDS else 20
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 检查双色球开奖数据（拉取窗口: {fetch_limit} 期）...")

    fetched = []
    for name, fetcher in [("中福彩官方源", fetch_from_cwl), ("500数据备用源", fetch_from_500)]:
        try:
            fetched = fetcher(limit=fetch_limit)
            if fetched:
                print(f"[成功] 从 {name} 获取到 {len(fetched)} 条有效记录。")
                break
        except Exception as e:
            print(f"[跳过] {name} 请求异常: {e}")

    if not fetched:
        print("[结束] 未获取到有效新数据，保持原文件不变。")
        return

    # 识别初始演示占位数据（若期号超出真实最新期号范围，则用真实拉取结果平滑替换）
    latest_real_issue = max(item["issue"] for item in fetched)
    valid_existing = [item for item in existing if item["issue"] <= latest_real_issue]
    existing_map = {item["issue"]: item for item in valid_existing}

    added_count = 0
    for item in fetched:
        if item["issue"] not in existing_map:
            existing_map[item["issue"]] = item
            added_count += 1
            print(f"  + 新增第 {item['issue']} 期 ({item['date']}): 红球 {','.join(item['red'])} | 蓝球 {item['blue']}")

    merged = sorted(existing_map.values(), key=lambda x: x["issue"], reverse=True)[:MAX_RECORDS]

    if added_count == 0 and len(merged) == len(existing):
        print("[完成] 当前已是最新 100 期数据，无需更新文件。")
        return

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    print(f"[完成] 成功更新数据，当前库容 {len(merged)} 期（最新期号: {merged[0]['issue']}）。")


if __name__ == "__main__":
    main()
