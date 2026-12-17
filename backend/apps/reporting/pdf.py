"""
PDF report (BUILD_SPEC 10.3): 12 sections, English or Urdu, disclaimer in every
page footer. Fonts are Noto Sans and Noto Naskh Arabic (SIL OFL, assets/fonts);
HarfBuzz shapes the Urdu text and lays it out right to left.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from . import queries

FONTS = Path(settings.BASE_DIR) / 'assets' / 'fonts'

T = {
    'en': {
        'title': 'PDPB 2023 compliance report', 'disclaimer':
            'Assessed against the 2023 draft Personal Data Protection Bill. Not legal advice or certification.',
        'sections': ['Cover', 'Executive summary', 'Scope', 'Findings ranked by risk', 'Privacy policy analysis',
                     'Technical checks', 'Remediation roadmap', 'Data inventory (ROPA) summary',
                     'Breaches and data subject requests', 'Evidence index', 'Pending Commission rules',
                     'Disclaimer and drafting notes'],
        'organisation': 'Organisation', 'date': 'Date', 'framework': 'Framework version', 'readiness': 'Readiness',
        'weighted': 'Weighted score', 'mismatches': 'Open mismatches', 'top5': 'Top 5 risks',
        'rules': 'Applicable rules',
        'flags': 'Organisation flags', 'rule': 'Rule', 'status': 'Status', 'band': 'Risk', 'fine': 'Possible fine',
        'none': 'Nothing to report.', 'item': 'Item', 'score': 'Score', 'kind': 'Check type', 'passed': 'Pass',
        'failed': 'Fail', 'other': 'Other', 'priority': 'Priority', 'due': 'Due', 'activities': 'Processing activities',
        'sensitive': 'Using sensitive or critical data', 'transfers': 'Transfers abroad', 'vendors': 'Vendors',
        'breaches': 'Breaches', 'requests': 'Data subject requests', 'met': 'Deadline met', 'missed': 'Deadline missed',
        'open': 'Open', 'evidence': 'Evidence', 'hash': 'SHA-256', 'no_policy': 'No privacy notice has been analysed.',
        'page': 'Page', 'yes': 'Yes', 'no': 'No', 'pending_note':
            'These rules depend on standards the Commission has not yet published. They are never reported as failed.',
    },
    'ur': {
        'title': 'پی ڈی پی بی 2023 تعمیل رپورٹ', 'disclaimer':
            '2023 کے مسودہ ذاتی ڈیٹا تحفظ بل کے تحت جائزہ لیا گیا۔ یہ قانونی مشورہ یا سرٹیفیکیشن نہیں ہے۔',
        'sections': ['سرورق', 'خلاصہ', 'دائرہ کار', 'خطرے کے لحاظ سے نتائج', 'رازداری پالیسی کا تجزیہ',
                     'تکنیکی جانچ', 'اصلاح کا لائحہ عمل', 'ڈیٹا انوینٹری (ROPA) کا خلاصہ',
                     'خلاف ورزیاں اور ڈیٹا سبجیکٹ کی درخواستیں', 'شواہد کی فہرست', 'کمیشن کے زیر التوا قواعد',
                     'اعلانِ دستبرداری اور مسودے کے نوٹس'],
        'organisation': 'ادارہ', 'date': 'تاریخ', 'framework': 'فریم ورک ورژن', 'readiness': 'تیاری',
        'weighted': 'وزنی اسکور', 'mismatches': 'کھلے تضادات', 'top5': '5 بڑے خطرات', 'rules': 'لاگو قواعد',
        'flags': 'ادارے کی خصوصیات', 'rule': 'قاعدہ', 'status': 'حیثیت', 'band': 'خطرہ', 'fine': 'ممکنہ جرمانہ',
        'none': 'رپورٹ کرنے کو کچھ نہیں۔', 'item': 'نکتہ', 'score': 'اسکور', 'kind': 'جانچ کی قسم', 'passed': 'کامیاب',
        'failed': 'ناکام', 'other': 'دیگر', 'priority': 'ترجیح', 'due': 'آخری تاریخ', 'activities': 'پروسیسنگ سرگرمیاں',
        'sensitive': 'حساس یا کریٹیکل ڈیٹا والی سرگرمیاں', 'transfers': 'بیرون ملک منتقلیاں', 'vendors': 'وینڈرز',
        'breaches': 'خلاف ورزیاں', 'requests': 'ڈیٹا سبجیکٹ کی درخواستیں', 'met': 'وقت پر', 'missed': 'تاخیر سے',
        'open': 'کھلی', 'evidence': 'شواہد', 'hash': 'SHA-256', 'no_policy': 'کسی رازداری نوٹس کا تجزیہ نہیں ہوا۔',
        'page': 'صفحہ', 'yes': 'ہاں', 'no': 'نہیں', 'pending_note':
            'یہ قواعد ان معیارات پر منحصر ہیں جو کمیشن نے ابھی شائع نہیں کیے۔ انہیں کبھی ناکام قرار نہیں دیا جاتا۔',
    },
}
STATUS_UR = {'pass': 'کامیاب',  # nosec B105 - result labels, not passwords
             'fail': 'ناکام', 'partial': 'جزوی', 'needs_evidence': 'شواہد درکار',
             'pending_commission': 'کمیشن کے زیر التوا', 'present': 'موجود', 'missing': 'غائب', 'unclear': 'غیر واضح'}
POLICY_ITEMS = ['data_collected', 'legal_basis_and_retention', 'data_source', 'cross_border_transfers',
                'rights_and_contact', 'third_parties', 'restriction_choices', 'obligatory_or_voluntary',
                'refusal_consequences']


class ReportPDF(FPDF):
    def __init__(self, lang: str):
        super().__init__(format='A4')
        self.lang = lang
        self.t = T[lang]
        self.add_font('NotoSans', '', str(FONTS / 'NotoSans-Regular.ttf'))
        self.add_font('NotoSans', 'B', str(FONTS / 'NotoSans-Bold.ttf'))
        self.add_font('Naskh', '', str(FONTS / 'NotoNaskhArabic-Regular.ttf'))
        self.add_font('Naskh', 'B', str(FONTS / 'NotoNaskhArabic-Bold.ttf'))
        self.base = 'Naskh' if lang == 'ur' else 'NotoSans'
        self.set_fallback_fonts(['NotoSans' if lang == 'ur' else 'Naskh'])
        self.set_text_shaping(use_shaping_engine=True)
        self.align = 'R' if lang == 'ur' else 'L'
        self.set_auto_page_break(auto=True, margin=20)
        self.set_margins(15, 15, 15)

    def footer(self):
        self.set_y(-15)
        self.set_font(self.base, '', 7)
        self.set_text_color(90, 90, 90)
        self.multi_cell(0, 4, f"{self.t['disclaimer']}  ·  {self.t['page']} {self.page_no()}", align='C')
        self.set_text_color(0, 0, 0)

    def heading(self, n: int):
        self.ln(3)
        self.set_font(self.base, 'B', 14)
        self.multi_cell(0, 8, f"{n}. {self.t['sections'][n - 1]}", align=self.align,
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font(self.base, '', 9.5)

    def para(self, text: str):
        self.multi_cell(0, 5.5, text, align=self.align, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def table(self, header: list[str], rows: list[list[str]], widths: list[int]):
        if not rows:
            self.para(self.t['none'])
            return
        if self.lang == 'ur':
            header, rows, widths = header[::-1], [r[::-1] for r in rows], widths[::-1]
        with super().table(col_widths=widths, text_align=self.align, line_height=5, first_row_as_headings=True) as tbl:
            tbl.row(header)
            for r in rows:
                tbl.row([str(c) for c in r])


def build(report) -> tuple[bytes, int]:
    """Render the report. Returns (pdf bytes, page count)."""
    from apps.compliance.models import TestResult
    from apps.evidence.models import Evidence
    from apps.inventory.models import CrossBorderTransfer, PolicyAnalysis, ProcessingActivity, Vendor
    from apps.privacy_ops.models import Breach, DataSubjectRequest

    lang, assessment, tenant = report.language, report.assessment, report.tenant
    tid = tenant.pk
    pdf = ReportPDF(lang)
    t = pdf.t
    st = (lambda s: STATUS_UR.get(s, s)) if lang == 'ur' else (lambda s: s.replace('_', ' '))
    now = timezone.now()
    summ = queries.summary(tid, assessment)
    findings = list(queries.ranked_findings(tid, assessment, include_pass=True))
    open_findings = [f for f in findings if f.status != 'pass']

    # 1. Cover
    pdf.add_page()
    pdf.set_font(pdf.base, 'B', 22)
    pdf.ln(30)
    pdf.multi_cell(0, 12, t['title'], align='C', new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.base, 'B', 12)
    pdf.multi_cell(0, 8, f"1. {t['sections'][0]}", align='C', new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.base, '', 12)
    pdf.ln(8)
    for label, value in ((t['organisation'], tenant.name), (t['date'], f'{now:%Y-%m-%d}'),
                         (t['framework'], assessment.framework_version)):
        pdf.multi_cell(0, 8, f'{label}: {value}', align='C', new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(10)
    pdf.set_font(pdf.base, 'B', 11)
    pdf.multi_cell(0, 7, t['disclaimer'], align='C', new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # 2. Executive summary
    pdf.add_page()
    pdf.heading(2)
    pdf.para(f"{t['readiness']}: {summ['readiness_pct'] if summ['readiness_pct'] is not None else '—'}%   "
             f"{t['weighted']}: {summ['weighted_score'] if summ['weighted_score'] is not None else '—'}   "
             f"{t['mismatches']}: {summ['mismatch_count']}")
    pdf.para(t['top5'])
    pdf.table([t['rule'], t['status'], t['band']],
              [[f'{f.requirement_id} ({f.requirement.ref}) {f.requirement.title}', st(f.status), f.risk_band]
               for f in open_findings[:5]], [110, 40, 30])

    # 3. Scope
    pdf.heading(3)
    flags = assessment.scope_snapshot_json or {}
    pdf.para(f"{t['rules']}: {len(findings)}")
    pdf.table([t['flags'], ''], [[k.replace('_', ' '), (t['yes'] if v is True else t['no'] if v is False else str(v))]
                                 for k, v in sorted(flags.items())], [110, 70])

    # 4. Findings
    pdf.heading(4)
    pdf.table([t['rule'], t['status'], t['band'], t['fine']],
              [[f'{f.requirement_id} {f.requirement.ref}\n{f.requirement.title}\n{f.rationale[:300]}',
                st(f.status), f'{f.risk_band} ({f.risk_score})',
                f.requirement.penalty_spec or (f'USD {f.requirement.penalty_amount_usd:,}'
                                               if f.requirement.penalty_amount_usd else '—')]
               for f in open_findings], [100, 25, 25, 30])

    # 5. Privacy policy
    pdf.heading(5)
    analysis = PolicyAnalysis.objects.for_tenant(tid).order_by('-created_at').first()
    if analysis is None:
        pdf.para(t['no_policy'])
    else:
        items = analysis.result_json.get('items', {})
        pdf.para(f"{t['score']}: {round(analysis.score * 9)}/9")
        pdf.table([t['item'], t['status']], [[f"({chr(97 + i)}) {k.replace('_', ' ')}",
                                              st(items.get(k, {}).get('status', 'missing'))]
                                             for i, k in enumerate(POLICY_ITEMS)], [130, 50])

    # 6. Technical checks
    pdf.heading(6)
    latest = {}
    for r in (TestResult.objects.for_tenant(tid).filter(source='automatic')
              .exclude(test__kind__in=('data', 'clock')).select_related('test').order_by('-evaluated_at')):
        latest.setdefault((r.test_id, r.resource_id), r)
    counts: dict[str, Counter] = {}
    for r in latest.values():
        group = 'identity' if r.test.code.startswith('T-IDP') else 'cloud' if r.test.code.startswith(
            ('T-CLD', 'T-XB')) else r.test.kind
        counts.setdefault(group, Counter())[r.status] += 1
    pdf.table([t['kind'], t['passed'], t['failed'], t['other']],
              [[k, c['pass'], c['fail'], sum(c.values()) - c['pass'] - c['fail']] for k, c in sorted(counts.items())],
              [80, 30, 30, 40])

    # 7. Roadmap
    pdf.heading(7)
    recs = sorted((f for f in open_findings if hasattr(f, 'recommendation')),
                  key=lambda f: (f.recommendation.priority, -f.risk_score))
    start = assessment.started_at
    pdf.table([t['priority'], t['rule'], t['due']],
              [[f.recommendation.priority.upper(), f'{f.requirement_id}: {f.recommendation.text}',
                f'{start + timedelta(days=f.recommendation.suggested_due_days):%Y-%m-%d}'] for f in recs],
              [20, 130, 30])

    # 8. ROPA
    pdf.heading(8)
    acts = list(ProcessingActivity.objects.for_tenant(tid).prefetch_related('categories'))
    pdf.table(['', ''], [[t['activities'], len(acts)],
                         [t['sensitive'], sum(a.highest_data_class != 'ordinary' for a in acts)],
                         [t['transfers'], CrossBorderTransfer.objects.for_tenant(tid).count()],
                         [t['vendors'], Vendor.objects.for_tenant(tid).count()]], [130, 50])

    # 9. Breaches and DSRs
    pdf.heading(9)
    clock_latest = {}
    for r in (TestResult.objects.for_tenant(tid).filter(test__kind='clock').select_related('test')
              .order_by('-evaluated_at')):
        clock_latest.setdefault(r.resource_id, r.status)

    def tally(objs):
        c = Counter(clock_latest.get(str(o.pk), 'pass') for o in objs)
        return [c['pass'], c['fail'] + c['partial']]
    breaches = list(Breach.objects.for_tenant(tid))
    dsrs = list(DataSubjectRequest.objects.for_tenant(tid))
    pdf.table(['', t['open'], t['met'], t['missed']],
              [[t['breaches'], sum(b.status != 'closed' for b in breaches), *tally(breaches)],
               [t['requests'], sum(r.status in ('open', 'extended') for r in dsrs), *tally(dsrs)]],
              [80, 30, 35, 35])

    # 10. Evidence index
    pdf.heading(10)
    pdf.set_font(pdf.base, '', 8)
    pdf.table([t['evidence'], t['date'], t['hash']],
              [[e.title or e.file_name, f'{e.captured_at:%Y-%m-%d}', e.hash]
               for e in Evidence.objects.for_tenant(tid).order_by('-captured_at')[:200]], [55, 25, 100])
    pdf.set_font(pdf.base, '', 9.5)

    # 11. Pending Commission rules
    pdf.heading(11)
    pdf.para(t['pending_note'])
    pending = [f for f in findings if f.status == 'pending_commission']
    pdf.table([t['rule'], t['status']], [[f'{f.requirement_id} ({f.requirement.ref}) {f.requirement.title}',
                                          st(f.status)] for f in pending], [140, 40])

    # 12. Disclaimer and drafting notes
    pdf.heading(12)
    pdf.para(t['disclaimer'])
    notes = assessment.framework.drafting_notes_json or []
    for n in notes:
        pdf.para(f"• {n.get('section', '')}: {n.get('text_ur' if lang == 'ur' else 'text_en', '')}")
    return bytes(pdf.output()), pdf.page_no()
