"""メルカリで「いいね」した商品を監視し、売り切れを検知したら ntfy.sh 経由でスマホに通知する。

watchlist.txt に登録された商品を1件ずつ確認し、前回チェック時のステータスと比較する。
「販売中 -> 販売中以外(売り切れ・取引中など)」に変化した商品があれば通知する。
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from mercapi import Mercapi

ROOT = Path(__file__).resolve().parent.parent
WATCHLIST_PATH = ROOT / "watchlist.txt"
STATE_PATH = ROOT / "state.json"

ITEM_ID_RE = re.compile(r"(m\d{8,})")

# メルカリの内部APIが返す「販売中」を表す値。
# もし通知が想定通りに発火しない場合、state.json に記録された実際の status の値を確認し、
# 必要であればこの定数を実際の値に合わせて修正してください。
ON_SALE_STATUS = "item_status_on_sale"

NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC")

CHECK_INTERVAL_SECONDS = 1.5  # メルカリ側への負荷・レート制限回避のための待機


def load_watchlist() -> list[str]:
    if not WATCHLIST_PATH.exists():
        return []

    item_ids = []
    for line in WATCHLIST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = ITEM_ID_RE.search(line)
        if not match:
            print(f"[WARN] 商品IDを抽出できませんでした: {line}", file=sys.stderr)
            continue
        item_ids.append(match.group(1))
    return item_ids


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def notify(title: str, message: str, url: str | None = None) -> None:
    if not NTFY_TOPIC:
        print("[WARN] NTFY_TOPIC が未設定のため通知をスキップしました。", file=sys.stderr)
        return

    headers = {
        "Title": title.encode("utf-8"),
        "Tags": "shopping_cart",
    }
    if url:
        headers["Click"] = url

    resp = requests.post(
        f"{NTFY_SERVER}/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()


def normalize_status(raw_status) -> str:
    # mercapi の実装によっては Enum で返る場合があるため、両方に対応する。
    return str(getattr(raw_status, "value", raw_status))


async def main() -> int:
    item_ids = load_watchlist()
    if not item_ids:
        print("watchlist.txt に商品が登録されていません。")
        return 0

    state = load_state()
    client = Mercapi()
    now = datetime.now(timezone.utc).isoformat()
    notified = 0
    errors = 0

    for item_id in item_ids:
        item_url = f"https://jp.mercari.com/item/{item_id}"
        prev = state.get(item_id)

        try:
            item = await client.item(item_id)
        except Exception as exc:  # mercapi の例外型が非公開のため広めに捕捉する
            print(f"[ERROR] {item_id} の取得に失敗しました: {exc}", file=sys.stderr)
            errors += 1
            await asyncio.sleep(CHECK_INTERVAL_SECONDS)
            continue

        status = normalize_status(item.status)
        name = item.name

        was_on_sale = bool(prev) and prev.get("status") == ON_SALE_STATUS
        is_on_sale = status == ON_SALE_STATUS

        if was_on_sale and not is_on_sale:
            notify(
                title="メルカリ: 商品が売り切れました",
                message=f"「{name}」が売り切れ(または取引中)になりました。\n{item_url}",
                url=item_url,
            )
            notified += 1
            print(f"[SOLD] {name} ({item_id}): {status}")
        elif prev is None:
            print(f"[NEW] {name} ({item_id}): {status} (初回登録・監視を開始しました)")
        else:
            print(f"[OK] {name} ({item_id}): {status}")

        state[item_id] = {"name": name, "status": status, "last_checked": now}
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)

    save_state(state)
    print(f"チェック完了: {len(item_ids)}件中 通知{notified}件 / エラー{errors}件")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
