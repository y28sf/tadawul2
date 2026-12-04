"""القوانين الثابتة للمشروع — لا تتغير بين النسخ.
Fixed project rules. Strategy parameters that DO change live in versions/*.json.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
AGENTS_DIR = DATA / "agents"
STATE_DIR = DATA / "state"
REPORTS = ROOT / "reports"
VERSIONS = ROOT / "versions"
MARKET_LESSONS = ROOT / "market_lessons.md"

# ---- رأس المال والحساب (XTB, swap-free, حساب بالدولار) ----
START_CAPITAL_USD = 65.0          # = 25 ريال عماني تقريباً
OMR_TO_USD = 2.6
ACCOUNT_CCY = "USD"
FRACTIONAL_ALLOWED = True
MIN_ORDER_USD = 10.0              # أقل أمر لكسور الأسهم في XTB (قابل للتعديل لو تغيّر)
COMMISSION_PCT = 0.0              # XTB: 0% عمولة على الأسهم/ETF الحقيقية حتى حد التداول الشهري
FX_FEE_PCT = 0.005                # 0.5% فتح و 0.5% إغلاق لو الأداة بغير الدولار
SLIPPAGE_PCT = 0.0005             # انزلاق سعري تقديري 0.05%

# ---- الممنوعات ----
ALLOWED_INSTRUMENT_TYPES = {"STOCK", "ETF"}   # "سهم" أو "ETF" فقط — أي CFD مرفوض
LEVERAGE = 1.0                                # بدون رافعة
ALLOW_SHORT = False                           # بدون بيع على المكشوف
ALLOW_FUTURES = False

# ---- وقت السوق (توقيت عمان UTC+4، الشتاء) ----
MARKET_OPEN_OMAN = "18:30"
MARKET_CLOSE_OMAN = "01:00"

# ---- معايير AAOIFI (المعيار الشرعي 21) ----
AAOIFI_MAX_DEBT_TO_MCAP = 0.30
AAOIFI_MAX_INTEREST_SECURITIES_TO_MCAP = 0.30
AAOIFI_MAX_IMPURE_INCOME_TO_REVENUE = 0.05
SHARIA_RESCREEN_DAYS = 91          # إعادة الفحص كل ربع سنة

# صناديق ETF حلال معتمدة شرعياً (أمريكية، بالدولار). المفتي يقبل الـ ETF فقط لو موجود هنا.
CERTIFIED_HALAL_ETFS = {
    "SPUS": "SP Funds S&P 500 Sharia Industry Exclusions",
    "HLAL": "Wahed FTSE USA Shariah",
    "UMMA": "Wahed Dow Jones Islamic World",
    "SPWO": "SP Funds S&P World (ex-US) Sharia",
    "SPRE": "SP Funds S&P Global REIT Sharia",
    "SPTE": "SP Funds S&P Global Technology",
    "SPSK": "SP Funds Dow Jones Global Sukuk",
}
BENCHMARK = "SPUS"

# ---- أهداف التقييم ----
TRADES_PER_VERSION = 100
TARGET_HIT_RATE = 0.80
N_TEAMS_PHASE1 = 10

# اجتماعات الفيدرالي (يوم القرار) — القنّاص يوقف الدخول قبلها
FOMC_DATES = [
    "2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16", "2021-07-28", "2021-09-22", "2021-11-03", "2021-12-15",
    "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15", "2022-07-27", "2022-09-21", "2022-11-02", "2022-12-14",
    "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14", "2023-07-26", "2023-09-20", "2023-11-01", "2023-12-13",
    "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18",
    "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
]
# أسهم نتائجها تحرّك السوق كله — القنّاص يوقف كل الدخول قبل نتائجها
MARKET_MOVING_EARNINGS = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA"]

# SEC يطلب User-Agent فيه اسم عميل — اسم عام بدون بيانات شخصية
SEC_USER_AGENT = "tadawul2-research-bot admin@example.com"
HTTP_USER_AGENT = "Mozilla/5.0 (tadawul2 research bot)"
