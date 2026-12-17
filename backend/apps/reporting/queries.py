"""
Shared queries for the findings list, the dashboard and the PDF report, so the
three always show the same numbers (BUILD_SPEC 10.2).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from django.utils import timezone

DEVICE_STALE_DAYS = 14


def ranked_findings(tenant_id, assessment, include_pass=False):
    from apps.compliance.models import Finding
    qs = (Finding.objects.for_tenant(tenant_id).filter(assessment=assessment)
          .select_related('requirement', 'recommendation').order_by('-risk_score', 'requirement__order'))
    return qs if include_pass else qs.exclude(status='pass')


def latest_assessment(tenant_id):
    from apps.compliance.models import Assessment
    qs = Assessment.objects.for_tenant(tenant_id)
    return (qs.filter(findings__isnull=False).distinct().order_by('-started_at').first()
            or qs.order_by('-started_at').first())


def summary(tenant_id, assessment) -> dict:
    """Scores, status counts, top risks, chapters and mismatches of one assessment."""
    from apps.compliance.models import Mismatch
    if assessment is None:
        return {'assessment_id': None, 'readiness_pct': None, 'weighted_score': None, 'status_counts': {},
                'top_risks': [], 'by_chapter': [], 'mismatch_count': 0, 'open_findings': 0}
    findings = list(ranked_findings(tenant_id, assessment, include_pass=True))
    open_findings = [f for f in findings if f.status != 'pass']
    chapters: dict[str, Counter] = defaultdict(Counter)
    for f in findings:
        chapters[f.requirement.area][f.status] += 1
    return {
        'assessment_id': str(assessment.pk),
        'framework_version': assessment.framework_version,
        'readiness_pct': float(assessment.readiness_pct) if assessment.readiness_pct is not None else None,
        'weighted_score': float(assessment.weighted_score) if assessment.weighted_score is not None else None,
        'status_counts': dict(Counter(f.status for f in findings)),
        'open_findings': len(open_findings),
        'top_risks': [{
            'requirement_id': f.requirement_id, 'ref': f.requirement.ref, 'title': f.requirement.title,
            'status': f.status, 'risk_band': f.risk_band, 'risk_score': float(f.risk_score),
        } for f in open_findings[:10]],
        'by_chapter': [{'area': area, 'counts': dict(c)} for area, c in sorted(chapters.items())],
        'mismatch_count': Mismatch.objects.for_tenant(tenant_id).filter(assessment=assessment,
                                                                        resolved_at__isnull=True).count(),
    }


def trend(tenant_id) -> list[dict]:
    from apps.compliance.models import Assessment
    return [{'assessment_id': str(a.pk), 'started_at': a.started_at,
             'readiness_pct': float(a.readiness_pct), 'weighted_score': float(a.weighted_score or 0)}
            for a in Assessment.objects.for_tenant(tenant_id).exclude(readiness_pct=None).order_by('started_at')]


def integrations(tenant_id) -> list[dict]:
    from apps.integrations.models import Integration
    return [{'id': str(i.pk), 'type': i.type, 'status': i.status, 'last_sync_at': i.last_sync_at,
             'last_error': i.last_error[:200]} for i in Integration.objects.for_tenant(tenant_id)]


def devices(tenant_id, now=None) -> dict:
    from apps.inventory.models import Device
    now = now or timezone.now()
    cutoff = now - timedelta(days=DEVICE_STALE_DAYS)
    rows = list(Device.objects.for_tenant(tenant_id).values('disk_encrypted', 'agent_last_check'))
    return {'total': len(rows), 'encrypted': sum(r['disk_encrypted'] for r in rows),
            'not_encrypted': sum(not r['disk_encrypted'] for r in rows),
            'stale': sum(1 for r in rows if r['agent_last_check'] is None or r['agent_last_check'] < cutoff)}


def privacy_ops(tenant_id) -> dict:
    from apps.privacy_ops import clocks
    from apps.privacy_ops.models import Breach, DataSubjectRequest
    breaches = Breach.objects.for_tenant(tenant_id).exclude(status='closed')
    requests = DataSubjectRequest.objects.for_tenant(tenant_id).filter(status__in=('open', 'extended'))
    return {
        'open_breaches': [{'id': str(b.pk), 'reference': b.reference, 'status': b.status,
                           'clock': clocks.breach_state(b).as_dict(),
                           'notified': b.commission_notified_at is not None} for b in breaches],
        'open_requests': [{'id': str(r.pk), 'reference': r.reference, 'type': r.type, 'status': r.status,
                           'clock': clocks.request_state(r).as_dict()} for r in requests],
    }
