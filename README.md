# Qafila Systems Architecture | معمارية أنظمة القافلة

**المهندس المعماري:** وسام حاج محمد — Wissam Hajj Mohammad

مستودع لتوثيق معمارية القافلة وعقود البيانات وحدود الحوكمة. يتضمن التنفيذ الحالي بوابة Python محلية للتحقق من أحداث الأدلة ذات المصدر والبصمة، مع fixtures واختبارات قابلة لإعادة التشغيل. المستودع ليس محرك توقع طلب أو نظام تشغيل لسلاسل الإمداد.

## ما يعمل في المستودع

- **مخطط الحدث `qafila-event.v1`:** يعرّف الحقول المطلوبة، والتصنيف، والمصدر، والبصمات، وحقول provenance.
- **بوابة حوكمة محلية:** تتحقق من المخطط والسياسة والمصدر المسموح وصحة بصمة المحتوى ومفتاح منع التكرار. ترفض الحالات غير الصالحة بوضع `hold`.
- **وضع التشغيل:** `experimental_dry_run`. يستخدم الفاحص مكتبة Python القياسية فقط، ولا ينفذ اتصالات شبكية أو إجراءات كتابة أو دمج أو إصدار.
- **أدلة الاختبار:** fixtures إيجابية وسلبية، وملفات benchmark وسجلات hold، ومسار CI يقارن جولتين محليتين.

## حدود التنفيذ

المخطط والبوابة يثبتان سلوك التحقق المحدد في هذا المستودع. لا توجد هنا خدمة تنبؤ أو قياسات تقليل هدر، ولا تكامل سحابي تشغيلي. يظهر «بروتوكول 963» في مواد المشروع كمفهوم تصميمي؛ هذا المستودع لا يقدمه كمعيار منشور أو تنفيذ مكتمل.

مستودع [`AlQFILA`](https://github.com/wissamblue69-dotcom/AlQFILA) يحتوي خدمة FastAPI تأسيسية بنقطة صحة واحدة وبنية Docker وTerraform. واجهة [`alqafila`](https://github.com/wissamblue69-dotcom/alqafila) نموذج ويب تعريفي. لكل مستودع حالة تنفيذ منفصلة.

## خريطة الملفات

| المسار | الغرض |
| --- | --- |
| `qafila/schemas/` | عقد JSON Schema للأحداث |
| `qafila/policy/` | السياسة المحلية، المصادر المسموحة، والعمليات المقيدة |
| `qafila/qafila_gate/` | فاحص الأحداث وواجهة CLI |
| `qafila/fixtures/` | مدخلات اختبار صالحة وحالات ينبغي حجبها |
| `qafila/tests/` | اختبارات وحدات للمخطط، والحتمية، ومنع التكرار |
| `qafila/scripts/` | إعادة توليد fixtures ومقارنة تشغيلين |
| `qafila/coordination/` | سجل تنسيق ومراجعات وإيصالات؛ لا يمنح بذاته صلاحية تنفيذ |

## التشغيل محليًا

يتطلب Python 3.10 أو أحدث. من جذر المستودع:

```bash
python3 qafila/scripts/make_fixtures.py
git diff --exit-code -- qafila/fixtures
PYTHONPATH=qafila python3 -m unittest discover -s qafila/tests -v

PYTHONPATH=qafila python3 -m qafila_gate.cli \
  --policy qafila/policy/governance-policy.v1.json \
  --fixtures qafila/fixtures/positive \
  --artifacts /tmp/qafila-positive \
  --experiment-id LOCAL-01 \
  --run-label positive \
  --expect allow
```

لتشغيل مجموعة الحالات السلبية، استبدل `qafila/fixtures/positive` بـ`qafila/fixtures/negative`، ومجلد المخرجات، ثم استخدم `--expect hold`. تُكتب الأدلة في المسار الذي تحدده عبر `--artifacts`.

## الإسناد

يسند ملف [`ARCHITECTURAL-AUTHORSHIP.md`](ARCHITECTURAL-AUTHORSHIP.md) الرؤية والقرارات والوثائق المعمارية المنشورة في هذا المستودع إلى وسام حاج محمد. الإسناد محدد بمواد هذا المستودع، ولا يصف تلقائيًا كل تنفيذ أو أصل خارجي.

## اللغة

يستخدم المستودع العربية والإنجليزية بحسب الجمهور. أسماء الحقول والحالات التقنية تبقى كما هي في المخطط والسياسة حتى تتطابق الوثائق مع السلوك البرمجي.
