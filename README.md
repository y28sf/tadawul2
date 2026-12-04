# تداول 2 — بوت أسهم حلال بأربعة وكلاء (طريقة صالح الفرحان على الأسهم الحلال)

## الملفات
| الملف | وش فيه |
|---|---|
| `market_lessons.md` | دراسة السوق 2021→2026 + أهم 10 دروس (كل الوكلاء يقرؤونه) |
| `config.py` | القوانين الثابتة: 65$، بدون رافعة/CFD/بيع مكشوف، معايير AAOIFI، تواريخ الفيدرالي |
| `agents/detective.py` | المحقق: Reddit + StockTwits (بديل X المجاني)، "الهمس" مقابل "الصوت العالي" |
| `agents/sniper.py` | القنّاص: أخبار Google/Yahoo RSS، حجب الفيدرالي والنتائج الكبيرة |
| `agents/professor.py` | البروفيسور: نوع السوق، الزخم الحقيقي، الربح/الخسارة، وقف خسارة إجباري |
| `agents/mufti.py` | المفتي: نسب AAOIFI من قوائم SEC، فيتو، نسبة التطهير، كاش ربع سنوي |
| `core/team.py` | الإجماع الرباعي + سجل الأسباب + دروس بعد كل خسارة |
| `core/broker_sim.py` | محاكي XTB (أسهم/ETF فقط، كسور، رسوم تحويل 0.5% لغير الدولار) |
| `core/blacklist.py` | القائمة السوداء (أسهم + حسابات مروّجة + كشف pump & dump) |
| `backtest.py` | Backtest 2021→اليوم + بطولة 10 فرق + اختبار الأزمات |
| `paper_trade.py` | التداول الوهمي الحي بأسعار حقيقية |
| `evaluate.py` | مقارنة النسخ بـ SPUS، حذف الفرق الخاسرة، تقرير التطهير الشهري |
| `data/agents/<team>/<agent>/` | `thoughts.jsonl` (أفكار) + `lessons.md` (دروس) لكل وكيل، و `decisions.jsonl` لكل فريق |
| `versions/V1.json ...` | إعدادات كل نسخة |

## التشغيل على اللابتوب
```bash
pip install -r requirements.txt
python backtest.py                 # المرحلة صفر: backtest كامل
python backtest.py --tournament    # 10 فرق → V1
python paper_trade.py --prepare    # خارج وقت السوق
python paper_trade.py --cycle      # وقت السوق (6:30م - 1:00ص عمان شتاءً)
python evaluate.py                 # المقارنة مع SPUS
python evaluate.py --purification 2026-12
```

## التشغيل المجاني على GitHub Actions
ارفع المجلد لمستودع GitHub، ثم:
- `Actions → phase0-backtest → Run workflow` يسوي الـ backtest ويحفظ النتائج في `reports/`.
- `paper-trading` يشتغل تلقائياً وقت السوق ويحفظ الحالة في `data/state/`.
- لتشغيل نسخة معينة: `Settings → Variables → TRADING_VERSION = V2`.

## قوانين ما تتغير
- حلال فقط، والمفتي فوق الكل.
- لا CFD ولا رافعة ولا بيع مكشوف ولا عقود آجلة.
- 4/4 إجماع.
- النسخة اللي ما تسبق SPUS ما تنتقل للفلوس الحقيقية.
- **قبل الحساب الحقيقي يوقف ويسألك.**
