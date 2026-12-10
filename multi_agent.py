"""CLI runner for the HAMED AI multi-agent team."""
import argparse
import asyncio
import json
import sys

from core.multi_agent import get_recent_runs, run_team_task

def main() -> int:
    parser = argparse.ArgumentParser(description="HAMED AI parallel multi-agent runner")
    parser.add_argument("request", nargs="*", help="Task for the agent team")
    parser.add_argument("--history", action="store_true", help="Show recent runs")
    args = parser.parse_args()
    if args.history:
        print(json.dumps(get_recent_runs(), ensure_ascii=False, indent=2))
        return 0
    request = " ".join(args.request).strip() or input("درخواست تیم چندایجنتی: ").strip()
    if not request:
        print("درخواست خالی است.", file=sys.stderr)
        return 2
    try:
        result = asyncio.run(run_team_task(request))
    except KeyboardInterrupt:
        print("\nاجرای مأموریت متوقف شد.")
        return 130
    except Exception as exc:
        print(f"خطا: {exc}", file=sys.stderr)
        return 1
    print("\n" + "=" * 58)
    print("گزارش تیم چندایجنتی")
    print("=" * 58)
    print(f"شناسه: {result['run_id']}")
    print(f"وضعیت: {result['status']}")
    print(f"ایجنت‌های موفق: {result['successful_agents']}")
    print(f"ایجنت‌های ناموفق: {result['failed_agents']}")
    print(f"وضعیت جمع‌بندی مدیر مرکزی: {result['synthesis_status']}")
    print(f"تعداد تلاش جمع‌بندی: {result['synthesis_attempts']}")
    repo_info = result.get("repository_context", {})
    print(f"فایل‌های متنی شناسایی‌شده در مخزن: {repo_info.get('file_count', 0)}")
    print(f"فایل‌های ارسال‌شده به ایجنت‌ها: {len(repo_info.get('included_files', []))}")
    if repo_info.get("warning"):
        print(f"محدودیت اسکن: {repo_info['warning']}")
    if result.get("synthesis_error"):
        print(f"علت شکست جمع‌بندی: {result['synthesis_error']}")
    print("\nگزارش نهایی:\n")
    print(result["report"])
    for item in result["results"]:
        if item["status"] == "error":
            print(f"\nخطای {item['agent_id']}: {item['error']}")
    return 0 if result["status"] in {"completed", "completed_with_warnings"} else 1

if __name__ == "__main__":
    raise SystemExit(main())
